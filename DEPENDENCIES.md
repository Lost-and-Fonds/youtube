# Dependency decisions

The PHP-host plugin uses PHP JSON/XML/URL facilities and direct brokered REST calls. A Google API client is unnecessary for the small batched endpoint surface; a yt-dlp PHP wrapper would only duplicate the generic helper capability. yt-dlp and ffmpeg are pinned release inputs embedded in the plugin artifact.

The [native Input](native/README.md) pins `stashd-sdk` to the upstream Git
revision providing mediated JSON POST; the released SDK 0.1.0 lacks that
operation. `stashd-protocol =0.1.0` still comes from crates.io. `native/Cargo.lock`
and `native/package.sh` bind the SDK revision without a sibling checkout. The
host supplies PHP and the approved offline yt-dlp selector; Core mediates HTTP.
The native workflow uses `stashd-packaging` for local OCI layouts. It does not
use or modify the PHP OCI publishing job.
