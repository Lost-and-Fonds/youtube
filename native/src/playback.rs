use super::{Entry, Format, Host, Player, Result, SELECTOR, invalid, parse};
use serde_json::{Value, json};

// The web response may describe tracks without offering direct URLs. Ask the
// public, anonymous non-JS player profile used by the pinned yt-dlp release.
// No credentials, access challenges, scripts or signature transformations.
pub(super) fn adaptive(host: &mut Host<'_, '_>, entry: &Entry, watch: &Player) -> Result<Player> {
    let document = host.post_json(
        "https://www.youtube.com/youtubei/v1/player?prettyPrint=false".into(),
        &json!({"videoId":entry.id, "context":{"client":{
            "clientName":"VISIONOS", "clientVersion":"1.02",
            "deviceMake":"Apple", "deviceModel":"RealityDevice17,1",
            "osName":"visionOS", "osVersion":"26.5.23O471"
        }}}),
        2 << 20,
    )?;
    let player: Player = parse(&["adaptive", &entry.id, &entry.channel], &document)?;
    if player.title != watch.title || player.description != watch.description {
        return Err(invalid("Inconsistent player metadata"));
    }
    Ok(player)
}

pub(super) struct Track<'a> {
    pub name: &'static str,
    pub mime: &'static str,
    pub format: &'a Format,
}

pub(super) fn provenance(entry: &Entry, reference: &str, tracks: &[Track<'_>]) -> Value {
    let mut source = json!({
        "channel":entry.channel, "video":entry.id, "reference":reference, "selector_sha256":SELECTOR,
    });
    for track in tracks {
        // Preserve the original progressive representation's capture basis.
        let target = if track.name == "media" {
            &mut source
        } else {
            &mut source["tracks"][track.name]
        };
        let f = track.format;
        target["format"] = json!(f.format_id);
        target["last_modified"] = json!(f.modified);
        target["bytes"] = json!(f.size);
        if f.height > 0 {
            target["height"] = json!(f.height);
        }
    }
    source
}

pub(super) fn formats(player: &Player, adaptive: bool) -> Vec<Value> {
    player
        .formats
        .iter()
        .map(|format| {
            let mut record = json!(format);
            if adaptive {
                let (video, audio) = if format.ext == "m4a" {
                    ("none", "mp4a.40.2")
                } else {
                    ("avc1", "none")
                };
                record["vcodec"] = json!(video);
                record["acodec"] = json!(audio);
            }
            record
        })
        .collect()
}

pub(super) fn tracks<'a>(
    player: &'a Player,
    adaptive: bool,
    selected: &str,
) -> Result<Vec<Track<'a>>> {
    let lookup = |id: &str, ext: &str, maximum| {
        player
            .formats
            .iter()
            .find(|f| f.format_id == id && f.ext == ext && f.height <= maximum && f.size > 0)
            .ok_or_else(|| invalid("No supported MP4 representation"))
    };
    if adaptive {
        let (video, audio) = selected
            .split_once('+')
            .ok_or_else(|| invalid("Expected both tracks"))?;
        Ok(vec![
            Track {
                name: "video",
                mime: "video/mp4",
                format: lookup(video, "mp4", 720)?,
            },
            Track {
                name: "audio",
                mime: "audio/mp4",
                format: lookup(audio, "m4a", 0)?,
            },
        ])
    } else {
        Ok(vec![Track {
            name: "media",
            mime: "video/mp4",
            format: lookup(selected, "mp4", 1080)?,
        }])
    }
}
