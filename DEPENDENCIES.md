# Dependency decisions

The PHP-host plugin uses PHP JSON/XML/URL facilities and direct brokered REST calls. A Google API client is unnecessary for the small batched endpoint surface; a yt-dlp PHP wrapper would only duplicate the generic helper capability. yt-dlp and ffmpeg are pinned release inputs embedded in the plugin artifact.

The [native Input](native/README.md) is a separate development package. It uses
released `stashd-protocol` 0.1.0 through an **unpublished** `stashd-sdk` checkout.
The SDK version in `native/Cargo.toml` identifies that local build, not a registry
release. `native/package.sh` checks the SDK commit and supplies a build-only Cargo
patch. The host supplies PHP and the approved offline yt-dlp selector; Core
mediates HTTP. The PHP OCI release workflow does not release this native package.
