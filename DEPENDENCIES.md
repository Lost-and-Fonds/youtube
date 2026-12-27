# Dependency decisions

The PHP-host plugin uses PHP JSON/XML/URL facilities and direct brokered REST calls. A Google API client is unnecessary for the small batched endpoint surface; a yt-dlp PHP wrapper would only duplicate the generic helper capability. yt-dlp and ffmpeg are pinned release inputs embedded in the plugin artifact.

The [native Input](native/README.md) depends on `stashd-sdk =0.1.0` and,
through it, `stashd-protocol =0.1.0`. Both are crates.io releases pinned by
`native/Cargo.lock`. No Git dependency, local SDK checkout or Cargo patch is
needed. `native/package.sh` records the SDK archive's source revision. The
host supplies PHP and the approved offline yt-dlp selector; Core mediates HTTP.
The native workflow uses `stashd-packaging` for local OCI layouts. It does not
use or modify the PHP OCI publishing job.
