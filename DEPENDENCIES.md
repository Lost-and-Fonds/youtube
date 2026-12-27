# Dependency decisions

The PHP-host plugin uses PHP JSON/XML/URL facilities and direct brokered REST calls. A Google API client is unnecessary for the small batched endpoint surface; a yt-dlp PHP wrapper would only duplicate the generic helper capability. yt-dlp and ffmpeg are pinned release inputs embedded in the plugin artifact.

The [native Input](native/README.md) is a separate development package. It uses
released `stashd-protocol` 0.1.0 through an **unreleased** `stashd-sdk` pinned
by full Git revision in `native/Cargo.toml` and `native/Cargo.lock`. No local
SDK checkout or Cargo patch is needed. `native/package.sh` records the resolved
commit. Switch to a registry dependency only after an SDK release and review.
The host supplies PHP and the approved offline yt-dlp selector; Core mediates
HTTP. The PHP OCI release workflow does not release this native package.
