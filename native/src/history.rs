//! Complete discovery. Each acknowledged cursor belongs to one strategy and channel.
use super::{Entry, diagnostic, identifier, invalid, parse};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use stashd_sdk::input::*;
use std::collections::BTreeSet;

pub(super) const API: &str = "urn:stashd:youtube:uploads-api:1";
pub(super) const FLAT: &str = "urn:stashd:youtube:uploads-yt-dlp:1";
const GOOGLE: &str = "https://www.googleapis.com/youtube/v3";
const BROWSE: &str = "https://www.youtube.com/youtubei/v1/browse?prettyPrint=false";
const MAX_PAGE: usize = 4 << 20;

#[derive(Serialize, Deserialize, Default)]
#[serde(deny_unknown_fields)]
struct Cursor {
    channel: String,
    uploads: Option<String>,
    token: Option<String>,
    seen: BTreeSet<String>,
    count: usize,
    total: Option<usize>,
    gap: bool,
    // For hosts advertising less than one provider page. Refuse to skip
    // entries if the page has changed when resuming within it.
    split: Option<(usize, String)>,
}

#[derive(Deserialize, Serialize)]
struct Page {
    entries: Vec<Entry>,
    count: usize,
    gap: bool,
    next: Option<String>,
    total: Option<usize>,
}

fn malformed() -> PluginError {
    invalid("Invalid YouTube uploads listing or continuation")
}

fn api_get(host: &mut Host<'_, '_>, key: &str, path: String) -> Result<Value> {
    let bytes = host.get_with_credential(
        format!("{GOOGLE}/{path}"),
        MAX_PAGE,
        CredentialReference { id: key.into() },
    )?;
    let value: Value = serde_json::from_slice(&bytes).map_err(|_| malformed())?;
    if value.get("error").is_some() || !value["items"].is_array() {
        return Err(malformed());
    }
    Ok(value)
}

fn uploads(host: &mut Host<'_, '_>, key: &str, channel: &str) -> Result<String> {
    let value = api_get(
        host,
        key,
        format!("channels?part=contentDetails&id={channel}"),
    )?;
    let [item] = value["items"].as_array().ok_or_else(malformed)?.as_slice() else {
        return Err(malformed());
    };
    if item["id"] != channel {
        return Err(malformed());
    }
    item["contentDetails"]["relatedPlaylists"]["uploads"]
        .as_str()
        .filter(|id| (1..=128).contains(&id.len()) && identifier(id, id.len()))
        .map(str::to_owned)
        .ok_or_else(malformed)
}

fn api_page(host: &mut Host<'_, '_>, key: &str, cursor: &Cursor, playlist: &str) -> Result<Page> {
    let mut query = format!(
        "playlistItems?part=snippet,contentDetails,status&playlistId={playlist}&maxResults=50"
    );
    if let Some(token) = &cursor.token {
        query.push_str("&pageToken=");
        for byte in token.bytes() {
            if byte.is_ascii_alphanumeric() || b"-._~".contains(&byte) {
                query.push(byte as char);
            } else {
                use std::fmt::Write;
                write!(query, "%{byte:02X}").expect("String write");
            }
        }
    }
    let data = api_get(host, key, query)?;
    decode_api(&data, &cursor.channel, playlist)
}

fn decode_api(data: &Value, channel: &str, playlist: &str) -> Result<Page> {
    let rows = data["items"].as_array().ok_or_else(malformed)?;
    let total = usize::try_from(
        data["pageInfo"]["totalResults"]
            .as_u64()
            .ok_or_else(malformed)?,
    )
    .map_err(|_| malformed())?;
    let next = data
        .get("nextPageToken")
        .map(|t| t.as_str().map(str::to_owned).ok_or_else(malformed))
        .transpose()?;
    if rows.len() > 50 || (rows.is_empty() && (next.is_some() || total != 0)) {
        return Err(malformed());
    }
    let mut page = Page {
        entries: vec![],
        count: rows.len(),
        next,
        gap: false,
        total: Some(total),
    };
    for row in rows {
        let snippet = &row["snippet"];
        if snippet["playlistId"] != playlist {
            return Err(malformed());
        }
        let title = snippet["title"].as_str().ok_or_else(malformed)?;
        if matches!(title, "Private video" | "Deleted video")
            || row["status"]["privacyStatus"] == "private"
        {
            page.gap = true;
            continue;
        }
        let details = &row["contentDetails"];
        let id = details["videoId"].as_str().ok_or_else(malformed)?;
        if snippet["videoOwnerChannelId"] != channel || snippet["resourceId"]["videoId"] != id {
            return Err(malformed());
        }
        page.entries.push(Entry {
            id: id.into(),
            channel: channel.into(),
            title: title.into(),
            published: details["videoPublishedAt"].as_str().map(str::to_owned),
        });
    }
    Ok(page)
}

fn flat_page(
    host: &mut Host<'_, '_>,
    context: &Value,
    cursor: &Cursor,
    playlist: &str,
) -> Result<Page> {
    let (mode, query) = match &cursor.token {
        None => (
            "first",
            json!({"context":context,"browseId":format!("VL{playlist}")}),
        ),
        Some(token) => ("next", json!({"context":context,"continuation":token})),
    };
    let bytes = host.post_json(BROWSE.into(), &query, MAX_PAGE)?;
    parse(
        "/usr/bin/python3",
        &["-ISB", "history.py", mode, &cursor.channel],
        &bytes,
    )
}

impl Cursor {
    fn more(&self) -> Result<DiscoveryProgress> {
        let value = serde_json::to_string(self).map_err(|_| malformed())?;
        Ok(DiscoveryProgress::More(DiscoveryContinuation { value }))
    }

    fn advance(&mut self, page: Page, maximum: usize, schema: &str) -> Result<DiscoveryBatch> {
        let mut ids = BTreeSet::new();
        if page.entries.iter().any(|e| {
            e.channel != self.channel
                || !identifier(&e.id, 11)
                || e.title.trim().is_empty()
                || e.title.len() > 1024
                || !ids.insert(&e.id)
        }) {
            return Err(malformed());
        }
        let digest = format!(
            "{:x}",
            Sha256::digest(serde_json::to_vec(&page).map_err(|_| malformed())?)
        );
        let offset = match self.split.take() {
            Some((n, hash)) if hash == digest && n < page.entries.len() => n,
            Some(_) => return Err(malformed()),
            None => 0,
        };
        let end = (offset + maximum).min(page.entries.len());
        let progress = if end < page.entries.len() {
            self.split = Some((end, digest));
            self.more()?
        } else {
            self.gap |= page.gap || (self.total.is_some() && self.total != page.total);
            self.total = page.total;
            self.count += page.count;
            if let Some(token) = page.next {
                if token.is_empty()
                    || token.len() > 8192
                    || self.seen.len() >= 512
                    || !self.seen.insert(format!("{:x}", Sha256::digest(&token)))
                {
                    return Err(malformed());
                }
                self.token = Some(token);
                self.more()?
            } else if self.gap || self.total.is_some_and(|n| n != self.count) {
                DiscoveryProgress::Finished(DiscoveryFinish::Partial(vec![Deficiency {
                    disposition: DeficiencyDisposition::Unknown,
                    diagnostic: diagnostic("Unavailable uploads or inconsistent playlist count"),
                }]))
            } else {
                DiscoveryProgress::Finished(DiscoveryFinish::Exhaustive(None))
            }
        };
        let items = page
            .entries
            .into_iter()
            .skip(offset)
            .take(maximum)
            .map(|e| e.item(schema))
            .collect();
        Ok(DiscoveryBatch {
            items,
            expectations: vec![],
            progress,
        })
    }
}

pub(super) fn discover(
    host: &mut Host<'_, '_>,
    channel: &str,
    saved: Option<DiscoveryContinuation>,
    maximum: u32,
    credentials: Vec<CredentialBinding>,
) -> Result<()> {
    let key = match credentials.as_slice() {
        [] => None,
        [binding] if binding.name == "youtube-data-api" => Some(binding.reference.id.as_str()),
        _ => return Err(invalid("Unexpected discovery credential")),
    };
    let mut cursor = match saved {
        None => Cursor {
            channel: channel.into(),
            uploads: key.map(|key| uploads(host, key, channel)).transpose()?,
            ..Cursor::default()
        },
        Some(saved) => serde_json::from_str(&saved.value).map_err(|_| malformed())?,
    };
    if cursor.channel != channel
        || cursor.uploads.is_some() != key.is_some()
        || cursor
            .uploads
            .as_deref()
            .is_some_and(|id| !(1..=128).contains(&id.len()) || !identifier(id, id.len()))
    {
        return Err(malformed());
    }
    let playlist = cursor
        .uploads
        .clone()
        .unwrap_or_else(|| format!("UU{}", &channel[2..]));
    let context = if key.is_none() {
        parse("/usr/bin/python3", &["-ISB", "history.py", "context"], b"")?
    } else {
        Value::Null
    };
    loop {
        let (page, schema) = match key {
            Some(key) => (api_page(host, key, &cursor, &playlist)?, API),
            None => (flat_page(host, &context, &cursor, &playlist)?, FLAT),
        };
        let batch = cursor.advance(page, maximum as usize, schema)?;
        let terminal = matches!(batch.progress, DiscoveryProgress::Finished(_));
        host.commit(batch)?;
        if terminal {
            return Ok(());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn page() -> Page {
        Page {
            entries: ["abcdefghijk", "abcdefghijl"]
                .map(|id| Entry {
                    channel: "channel".into(),
                    id: id.into(),
                    title: "Example".into(),
                    published: None,
                })
                .into(),
            count: 2,
            gap: false,
            next: None,
            total: Some(2),
        }
    }

    #[test]
    fn small_host_batch_resumes_inside_the_same_page_only() {
        let mut cursor = Cursor {
            channel: "channel".into(),
            ..Cursor::default()
        };
        let first = cursor.advance(page(), 1, FLAT).unwrap();
        assert_eq!(first.items[0].id, "abcdefghijk");
        let DiscoveryProgress::More(saved) = first.progress else {
            panic!("missing cursor")
        };
        let mut changed = page();
        changed.entries.reverse();
        assert!(cursor.advance(changed, 1, FLAT).is_err());
        let mut resumed: Cursor = serde_json::from_str(&saved.value).unwrap();
        let last = resumed.advance(page(), 1, FLAT).unwrap();
        assert_eq!(last.items.len(), 1);
        assert_eq!(last.items[0].id, "abcdefghijl");
        assert!(matches!(
            last.progress,
            DiscoveryProgress::Finished(DiscoveryFinish::Exhaustive(None))
        ));
    }

    #[test]
    fn inconsistent_count_is_partial_and_duplicates_fail() {
        let mut cursor = Cursor {
            channel: "channel".into(),
            ..Cursor::default()
        };
        let mut duplicate = page();
        duplicate.entries[1].id = "abcdefghijk".into();
        assert!(cursor.advance(duplicate, 100, API).is_err());
        let incomplete = Page {
            total: Some(3),
            ..page()
        };
        assert!(matches!(
            cursor.advance(incomplete, 100, API).unwrap().progress,
            DiscoveryProgress::Finished(DiscoveryFinish::Partial(_))
        ));
    }

    #[test]
    fn empty_api_listing_requires_explicit_zero_and_no_continuation() {
        let mut data = json!({"items":[],"pageInfo":{"totalResults":0}});
        assert!(
            decode_api(&data, "channel", "uploads")
                .unwrap()
                .entries
                .is_empty()
        );
        data["nextPageToken"] = json!("more");
        assert!(decode_api(&data, "channel", "uploads").is_err());
        assert!(decode_api(&json!({"items":[]}), "channel", "uploads").is_err());
    }
}
