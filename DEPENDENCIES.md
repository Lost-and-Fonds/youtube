# Dependency decisions

The PHP-host plugin uses PHP JSON/XML/URL facilities and direct brokered REST calls. A Google API client is unnecessary for the small batched endpoint surface; a yt-dlp PHP wrapper would only duplicate the generic helper capability. yt-dlp and ffmpeg are pinned release inputs embedded in the plugin artifact.

The [native Input](native/README.md) depends on `stashd-sdk =0.1.0` and,
through it, `stashd-protocol =0.1.0`. Both are crates.io releases pinned by
`native/Cargo.lock`. No Git dependency, local SDK checkout or Cargo patch is
needed. `native/package.sh` records the SDK archive's source revision. The
host supplies PHP and the approved offline yt-dlp selector; Core mediates HTTP.
The native workflow uses `stashd-packaging` for local OCI layouts. It does not
use or modify the PHP OCI publishing job.

## Native acquisition direction

The offline selector and direct-download route described above are the bounded
interoperability proof. The [behavioural reconciliation](native/RECONCILIATION.md)
records the decision to reuse the maintained PHP provider's yt-dlp acquisition,
including established helper pins, extraction, format selection and output handling.
Use the canonical helper and staging interfaces, retaining the v0.20 custody model.
Generic host capability gaps belong in Core or SDK; avoid maintaining a separate
YouTube extractor or competing packaging workflow. This is an implementation
direction, not a claim that the native network-capable helper is already supported.
