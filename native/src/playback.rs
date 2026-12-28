//! yt-dlp selects ephemeral transfer records. Only the allowlisted stable
//! fields below enter provenance, metadata or the recovery basis.
use super::{Entry, Host, PluginError, PluginErrorDetail, Result, invalid};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

const TOOL: &str = "64dc23fcd1838b1c085d20b4e60c63add7d8847f93348f58f28dc91ddf9a07cf";
pub(super) const DOWNLOAD: &[&str] = &["-ISB", "/plugin/acquire.py", "download"];

#[derive(Deserialize)]
pub(super) struct Selection {
    id: String,
    channel: String,
    pub title: String,
    pub description: String,
    pub duration: Option<u64>,
    pub tracks: Vec<Track>,
}

#[derive(Deserialize, Serialize)]
pub(super) struct Track {
    pub name: String,
    pub mime: String,
    pub bytes: u64,
    format: String,
    modified: String,
    height: Option<u32>,
    url: String,
}

pub(super) fn select(
    host: &mut Host<'_, '_>,
    entry: &Entry,
    mut credentials: Vec<stashd_sdk::input::CredentialBinding>,
) -> Result<Selection> {
    match credentials.as_mut_slice() {
        [] => (),
        [binding] if binding.name == "youtube-cookies" => {
            binding.name = "STASHD_CREDENTIAL_YOUTUBE_COOKIES".into();
        }
        _ => return Err(invalid("Unexpected playback credential binding")),
    }
    let request =
        json!({"id":entry.id, "channel":entry.channel, "session":!credentials.is_empty()});
    let output = host.filter_with_credentials(
        "python3",
        &["-ISB", "/plugin/acquire.py", "extract"],
        request.to_string().as_bytes(),
        256 << 10,
        credentials,
    )?;
    let response: Value =
        serde_json::from_slice(&output).map_err(|_| invalid("Invalid helper output"))?;
    if let Some(error) = response.get("error") {
        return Err(match error.as_str() {
            Some("credential-denied") => PluginError::CredentialDenied(PluginErrorDetail {
                message: "Playback session not authorised".into(),
                retryable: false,
            }),
            Some("credential-unavailable") => {
                PluginError::CredentialUnavailable(PluginErrorDetail {
                    message: "Playback session unavailable".into(),
                    retryable: false,
                })
            }
            Some("authentication") => PluginError::Authentication(PluginErrorDetail {
                message: "YouTube playback session missing or rejected".into(),
                retryable: false,
            }),
            Some("rate-limited") => PluginError::RateLimited(PluginErrorDetail {
                message: "YouTube rate limited".into(),
                retryable: true,
            }),
            _ => invalid("YouTube extraction unavailable"),
        });
    }
    let selection: Selection =
        serde_json::from_value(response).map_err(|_| invalid("Invalid yt-dlp selection"))?;
    let valid = match selection.tracks.as_slice() {
        [media] => media.name == "media" && media.height.is_some_and(|h| (1..=1080).contains(&h)),
        [video, audio] => {
            video.name == "video"
                && video.height.is_some_and(|h| (1..=720).contains(&h))
                && audio.name == "audio"
        }
        _ => false,
    };
    if !valid
        || selection.id != entry.id
        || selection.channel != entry.channel
        || selection.title.trim().is_empty()
        || selection.tracks.iter().any(|t| {
            t.bytes == 0
                || t.format.is_empty()
                || t.modified.parse::<u64>().is_err()
                || t.mime
                    != if t.name == "audio" {
                        "audio/mp4"
                    } else {
                        "video/mp4"
                    }
        })
    {
        return Err(invalid("Unsupported yt-dlp selection"));
    }
    Ok(selection)
}

pub(super) fn provenance(entry: &Entry, reference: &str, tracks: &[Track]) -> Value {
    let mut source = json!({
        "channel":entry.channel, "video":entry.id, "reference":reference, "yt_dlp_sha256":TOOL,
    });
    for track in tracks {
        let target = &mut source["tracks"][&track.name];
        target["format"] = json!(track.format);
        target["last_modified"] = json!(track.modified);
        target["bytes"] = json!(track.bytes);
        if let Some(height) = track.height {
            target["height"] = json!(height);
        }
    }
    source
}
