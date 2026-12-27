//! Native Input adapter. YouTube parsing stays in the PHP provider; neither
//! the parser nor the format selector needs (or receives) a network socket.
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::json;
use sha2::{Digest, Sha256};
use stashd_sdk::input::*;
use std::io::Write;
use std::process::{Command, Stdio};

const CHANNEL: &str = "https://www.youtube.com/channel/";
const WATCH: &str = "https://www.youtube.com/watch?v=";
const OBSERVATION: &str = "urn:stashd:youtube:atom:1";
const PROVENANCE: &str = "urn:stashd:youtube:capture:1";
const SELECTOR: &str = "64dc23fcd1838b1c085d20b4e60c63add7d8847f93348f58f28dc91ddf9a07cf";

mod playback;
use playback::Track;

struct YouTube;

#[derive(Deserialize, Serialize)]
struct Entry {
    id: String,
    channel: String,
    title: String,
    published: String,
}

#[derive(Deserialize)]
struct Player {
    title: String,
    description: String,
    formats: Vec<Format>,
}

#[derive(Deserialize, Serialize)]
struct Format {
    format_id: String,
    height: u32,
    ext: String,
    url: String,
    size: u64,
    modified: String,
}

#[derive(Deserialize)]
struct Embed {
    title: String,
    author_name: String,
}

fn invalid(message: &str) -> PluginError {
    PluginError::InvalidData(PluginErrorDetail {
        message: message.into(),
        retryable: false,
    })
}

fn identifier(value: &str, length: usize) -> bool {
    value.len() == length
        && value
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"_-".contains(&c))
}

fn channel(reference: &str) -> Option<&str> {
    reference
        .strip_prefix(CHANNEL)
        .filter(|id| id.starts_with("UC") && identifier(id, 24))
}

fn parse<T: DeserializeOwned>(args: &[&str], document: &[u8]) -> Result<T> {
    let unavailable = |_| invalid("YouTube parser unavailable");
    let mut child = Command::new("/usr/bin/php")
        .args(["-n", "parse.php"])
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(unavailable)?;
    let sent = child.stdin.take().expect("piped stdin").write_all(document);
    let output = child.wait_with_output().map_err(unavailable)?;
    if output.status.code() == Some(3) {
        return Err(PluginError::Authentication(PluginErrorDetail {
            message: "YouTube requires sign-in".into(),
            retryable: false,
        }));
    }
    if !output.status.success() || sent.is_err() {
        return Err(invalid("Invalid YouTube document"));
    }
    serde_json::from_slice(&output.stdout).map_err(|_| invalid("Invalid parser output"))
}

impl Input for YouTube {
    fn can_resolve(&self, source: Source) -> bool {
        source.values.is_empty() && source.reference.as_deref().and_then(channel).is_some()
    }

    fn resolve(&self, params: ResolveParams, _: &mut Host<'_, '_>) -> Result<ResolvedInput> {
        let source = params.source;
        let id = source
            .reference
            .as_deref()
            .and_then(channel)
            .filter(|_| source.values.is_empty())
            .ok_or_else(|| invalid("Expected a canonical YouTube channel URL"))?;
        Ok(ResolvedInput {
            id: id.into(),
            canonical_reference: source.reference,
            estimated_item_count: None,
            size_bytes: None,
            size_estimated: false,
            metadata: vec![],
        })
    }

    fn discover(&self, params: DiscoverParams, host: &mut Host<'_, '_>) -> Result<()> {
        let request = params.request;
        let id = request.input_id;
        if !id.starts_with("UC")
            || !identifier(&id, 24)
            || request.continuation.is_some()
            || !request.options.is_empty()
        {
            return Err(invalid("Unsupported channel selection"));
        }
        let feed = host.get(
            format!("https://www.youtube.com/feeds/videos.xml?channel_id={id}"),
            2 << 20,
        )?;
        let entries: Vec<Entry> = parse(&["feed", &id], &feed)?;
        if entries.len() > request.maximum_items_per_batch as usize {
            return Err(invalid("Feed exceeds a single discovery batch"));
        }
        let items = entries
            .into_iter()
            .map(|entry| DiscoveredItem {
                reference: format!("{WATCH}{}", entry.id),
                source: None,
                size_bytes: None,
                size_estimated: false,
                metadata: vec![PluginMetadata {
                    schema: OBSERVATION.into(),
                    json: json!(entry).to_string(),
                }],
                id: entry.id,
            })
            .collect();
        // Atom is a rolling window, never evidence that the channel is exhausted.
        let coverage = DiscoveryFinish::Indeterminate(diagnostic(
            "Recent Atom entries only; not a channel enumeration",
        ));
        host.commit(DiscoveryBatch {
            items,
            expectations: vec![],
            progress: DiscoveryProgress::Finished(coverage),
        })
    }

    fn acquire(&self, params: AcquireParams, host: &mut Host<'_, '_>) -> Result<AcquisitionResult> {
        if !params.options.options.is_empty()
            || params.request.maximum_changes_per_update < 4
            || params.request.maximum_entries_per_page == 0
        {
            return Err(invalid("Unsupported acquisition selection"));
        }
        let item = params.item;
        let [facet] = item.metadata.as_slice() else {
            return Err(invalid("Missing feed provenance"));
        };
        let entry: Entry =
            serde_json::from_str(&facet.json).map_err(|_| invalid("Invalid feed provenance"))?;
        if facet.schema != OBSERVATION
            || entry.id != item.id
            || !identifier(&entry.id, 11)
            || item.reference != format!("{WATCH}{}", entry.id)
        {
            return Err(invalid("Video identity changed"));
        }
        let page = host.get(item.reference.clone(), 8 << 20)?;
        let watch: Player = parse(&["player", &entry.id, &entry.channel], &page)?;
        let adaptive = watch.formats.is_empty();
        let player = if adaptive {
            playback::adaptive(host, &entry, &watch)?
        } else {
            watch
        };
        let tracks = select(host, &entry.id, &player, adaptive)?;
        let declarations = declarations(&tracks)?;
        if declarations.len() > params.request.maximum_changes_per_update as usize {
            return Err(invalid("Capture exceeds the update bound"));
        }
        let provenance = playback::provenance(&entry, &item.reference, &tracks);
        // Never persist expiring, potentially signed CDN URLs. Identify the
        // representation by video, itag, modification stamp and exact length.
        let edition = json!([provenance, entry, player.title, player.description]);
        let basis = format!("youtube/1/{:x}", Sha256::digest(edition.to_string()));
        let mut position = params.request.position;
        let accepted = match params.request.intent {
            AcquisitionIntent::New => {
                position = host.update(ExpectationUpdate {
                    base_revision: position.scope_revision,
                    capture_basis: Some(basis),
                    changes: declarations,
                    continuation: ContinuationUpdate::Keep,
                })?;
                Vec::new()
            }
            AcquisitionIntent::Resume => resume(host, &position, &basis)?,
            AcquisitionIntent::RetryMissing => return Err(invalid("No published gaps")),
        };
        let part = |name: &str, media_type: &str, size| Component {
            key: key(name),
            media_type: media_type.into(),
            size,
            metadata: vec![PluginMetadata {
                schema: PROVENANCE.into(),
                json: provenance.to_string(),
            }],
        };
        for track in tracks {
            if accepted.contains(&key(track.name)) {
                continue;
            }
            host.checkpoint_get(
                part(track.name, track.mime, track.format.size),
                track.format.url.clone(),
                |mime, bytes| {
                    mime.is_some_and(|v| v.split(';').next() == Some(track.mime))
                        && bytes.get(4..8) == Some(b"ftyp")
                },
            )?;
        }
        if !accepted.contains(&key("metadata")) {
            let embed_url = format!(
                "https://www.youtube.com/oembed?format=json&url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D{}",
                entry.id
            );
            let response = host.get(embed_url, 128 << 10)?;
            let embed: Embed = serde_json::from_slice(&response)
                .map_err(|_| invalid("Invalid oEmbed metadata"))?;
            if embed.title != player.title || embed.author_name.trim().is_empty() {
                return Err(invalid("Inconsistent video metadata"));
            }
            let bytes = json!({
                "source": provenance, "feed": entry, "title": player.title,
                "description": player.description, "author": embed.author_name,
            })
            .to_string();
            host.checkpoint(
                part("metadata", "application/json", bytes.len() as u64),
                bytes.as_bytes(),
            )?;
        }
        if position.coverage.is_none() {
            let mut changes: Vec<_> = ["media", "metadata"]
                .into_iter()
                .map(|name| {
                    ExpectationChange::SealAsset(AssetCoverage {
                        asset_key: name.into(),
                        coverage: ScopeCoverage::Complete,
                    })
                })
                .collect();
            changes.push(ExpectationChange::SealScope(ScopeCoverage::Complete));
            position = host.update(ExpectationUpdate {
                base_revision: position.scope_revision,
                capture_basis: None,
                changes,
                continuation: ContinuationUpdate::Clear,
            })?;
        }
        if position.coverage != Some(ScopeCoverage::Complete) {
            return Err(invalid("Capture not sealed"));
        }
        Ok(AcquisitionResult {
            scope_revision: position.scope_revision,
            outcome: ScopeCoverage::Complete,
        })
    }
}

fn select<'a>(
    host: &mut Host<'_, '_>,
    id: &str,
    player: &'a Player,
    adaptive: bool,
) -> Result<Vec<Track<'a>>> {
    let binary = std::fs::read("/usr/bin/yt-dlp").map_err(|_| invalid("Missing selector"))?;
    if format!("{:x}", Sha256::digest(binary)) != SELECTOR {
        return Err(invalid("Unexpected selector build"));
    }
    let info = json!({
        "id": id, "title": player.title, "extractor": "youtube", "formats": playback::formats(player, adaptive),
    });
    let selected = host.filter(
        "yt-dlp",
        &[
            "--ignore-config",
            "--no-plugin-dirs",
            "--load-info-json",
            "-",
            "--simulate",
            "--no-check-formats",
            "--print",
            "format_id",
            "-f",
            if adaptive {
                "bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]"
            } else {
                "best[ext=mp4][height<=1080]"
            },
        ],
        info.to_string().as_bytes(),
        128,
    )?;
    let selected = std::str::from_utf8(&selected)
        .map_err(|_| invalid("Invalid format selection"))?
        .trim();
    playback::tracks(player, adaptive, selected)
}

fn diagnostic(message: &str) -> OutcomeDiagnostic {
    OutcomeDiagnostic {
        message: message.into(),
        evidence: vec![],
    }
}

fn key(name: &str) -> ComponentKey {
    ComponentKey {
        asset_key: if name == "metadata" {
            "metadata"
        } else {
            "media"
        }
        .into(),
        component_key: name.into(),
    }
}

fn declarations(tracks: &[Track<'_>]) -> Result<Vec<ExpectationChange>> {
    use ExpectationChange::*;
    let size = tracks
        .iter()
        .try_fold(0u64, |sum, track| sum.checked_add(track.format.size))
        .ok_or_else(|| invalid("Media size overflow"))?;
    let mut changes = vec![DeclareAsset(AssetExpectation {
        asset_key: "media".into(),
        size: ExpectedSize::Exact(DecimalU64(size)),
    })];
    changes.extend(tracks.iter().map(|track| {
        DeclareComponent(ComponentExpectation {
            key: key(track.name),
            exact_bytes: Some(DecimalU64(track.format.size)),
        })
    }));
    changes.extend([
        DeclareAsset(AssetExpectation {
            asset_key: "metadata".into(),
            size: ExpectedSize::Unknown(diagnostic("oEmbed not yet observed")),
        }),
        DeclareComponent(ComponentExpectation {
            key: key("metadata"),
            exact_bytes: None,
        }),
    ]);
    Ok(changes)
}

fn resume(
    host: &mut Host<'_, '_>,
    position: &AcquisitionPosition,
    basis: &str,
) -> Result<Vec<ComponentKey>> {
    let saved = position
        .capture_basis
        .as_ref()
        .ok_or_else(|| invalid("No saved basis"))?;
    if saved != basis {
        host.confirm(
            saved.clone(),
            SourceCompatibility::Changed(diagnostic("Player or format changed")),
        )?;
        return Err(invalid("Incompatible representation"));
    }
    let mut cursor = None;
    let mut accepted = Vec::new();
    // Two assets, one or two media components and the metadata component.
    for _ in 0..5 {
        let page = host.state(cursor, 1)?;
        if &page.position != position || page.entries.len() != 1 {
            return Err(invalid("Stale recovery snapshot"));
        }
        for entry in page.entries {
            if let AcquisitionEntry::Component(state) = entry
                && let Some(receipt) = state.receipt
            {
                if receipt.key != state.expectation.key {
                    return Err(invalid("Unexpected receipt"));
                }
                accepted.push(receipt.key);
            }
        }
        cursor = page.next;
        if cursor.is_none() {
            break;
        }
    }
    if cursor.is_some() {
        return Err(invalid("Unexpected recovery state"));
    }
    host.confirm(
        saved.clone(),
        SourceCompatibility::Compatible(diagnostic("Video, format and metadata revalidated")),
    )?;
    Ok(accepted)
}

fn main() -> std::io::Result<()> {
    run(1 << 20, YouTube)
}
