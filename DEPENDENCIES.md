# Dependency decisions

YouTube uses PHP JSON/XML/URL facilities and direct brokered REST calls. A Google API client is unnecessary for the small batched endpoint surface; a yt-dlp PHP wrapper would only duplicate the generic helper capability.

The provider uses the legacy `0.2` host contract with PHP SDK `0.3.x` and Plugin API `0.2.x`. PHP SDK `0.4.0` uses RPC v1 and Plugin API `0.19.1`; adopting it requires a host and provider protocol migration.

The artifact embeds pinned yt-dlp, Deno, and FFmpeg helpers. Keep the source bundle and notices tied to the exact helper builds when updating the lock.
