# Native YouTube Input — behavioural reconciliation

**Status:** accepted provider direction and feature inventory; reviewed 28 December 2026 (NZDT). Implementation status in the table is a pinned source snapshot, not a claim about every subsequent release. Maintain this inventory as the native implementation evolves.

## Decision

Use the maintained PHP YouTube Input as the behavioural reference, and retain the native Input's proven v0.20 identity, discovery and custody lifecycle. Delegate YouTube extraction, format selection and media transfer to yt-dlp; use FFmpeg where appropriate. Do not continue extending the bespoke watch-page/player/CDN downloader. The successful controlled campaigns established Stashd interoperability, not the merits of maintaining a replacement YouTube extractor.

The immediate milestone is still one verified live single-video preservation on the isolated experimental deployment. The feature inventory below is a reconciliation and backlog, **not** a request to implement every legacy feature before that experiment.

## Reviewed evidence and scope

- PHP reference and integrated native baseline: [YouTube main, 8cb6b817](https://github.com/Lost-and-Fonds/youtube/tree/8cb6b81780c1b977e9a9acf1a321fe93c0ee2fec). PHP manifest declares 0.3.53 / legacy API 0.2.
- PHP [implementation](https://github.com/Lost-and-Fonds/youtube/blob/8cb6b81780c1b977e9a9acf1a321fe93c0ee2fec/src/YouTubeInput.php), [manifest and options](https://github.com/Lost-and-Fonds/youtube/blob/8cb6b81780c1b977e9a9acf1a321fe93c0ee2fec/stashd-plugin/plugin.json), [helper lock](https://github.com/Lost-and-Fonds/youtube/blob/8cb6b81780c1b977e9a9acf1a321fe93c0ee2fec/stashd-plugin/helpers.lock.json), [contract test](https://github.com/Lost-and-Fonds/youtube/blob/8cb6b81780c1b977e9a9acf1a321fe93c0ee2fec/tests/Feature/ContractTest.php), README and DEPENDENCIES.md.
- Native live-trial branch: [13fd8e0](https://github.com/Lost-and-Fonds/youtube/tree/13fd8e0d65a32fabb220581433ad0077718b998c/native), including [main](https://github.com/Lost-and-Fonds/youtube/blob/13fd8e0d65a32fabb220581433ad0077718b998c/native/src/main.rs), [playback](https://github.com/Lost-and-Fonds/youtube/blob/13fd8e0d65a32fabb220581433ad0077718b998c/native/src/playback.rs), parser, manifest and tests. This is an unmerged branch, not the published SDK or integrated release candidate.
- Core [9fbec88](https://github.com/Lost-and-Fonds/stashd/commit/9fbec88); [HTTP host](https://github.com/Lost-and-Fonds/stashd/blob/9fbec88/src/plugins/http.rs), [helper host](https://github.com/Lost-and-Fonds/stashd/blob/9fbec88/src/plugins/helper.rs), [acquisition host profile](https://github.com/Lost-and-Fonds/stashd/blob/9fbec88/docs/acquisition-v020.md). SDK [b31c68a](https://github.com/Lost-and-Fonds/stashd-rust-sdk/blob/b31c68a/src/input.rs).
- Canonical contract [Plugin API v0.20.0](https://github.com/Lost-and-Fonds/plugin-api/tree/b33c7d9cc9ec0c7cd609aff2900c3652f379d323), especially [discovery](https://github.com/Lost-and-Fonds/plugin-api/blob/b33c7d9cc9ec0c7cd609aff2900c3652f379d323/protocol/input-discovery.md), [helper process](https://github.com/Lost-and-Fonds/plugin-api/blob/b33c7d9cc9ec0c7cd609aff2900c3652f379d323/protocol/helper-process.md), [package and credential slots](https://github.com/Lost-and-Fonds/plugin-api/blob/b33c7d9cc9ec0c7cd609aff2900c3652f379d323/protocol/plugin-package.md), [io.wit](https://github.com/Lost-and-Fonds/plugin-api/blob/b33c7d9cc9ec0c7cd609aff2900c3652f379d323/wit/io.wit).

Reviewed source and tests on GitHub. A prior live trial reported successful discovery and an authentication refusal during acquisition; the controlled native test results are separately reported evidence. This review did not rerun them or inspect the deployed PHP instance, its credential configuration, installed package version or recent acquisition success. The PHP contract test uses fake HTTP, helper, staging and progress interfaces; source coverage is not contemporary live compatibility. No repository, host, credentials or archive changed during this review.

## Behaviour reconciliation

### P0 implementation update (28 December 2026 NZDT)

The rows below retain the original comparison where work is still outstanding. The native branch now uses the pinned yt-dlp Python library for extraction, selection and downloading (`native/acquire.py`), not the former direct player route. Core's acquisition-only helper HTTP adapter shares its existing grant and staging limits; the SDK transfers a reservation writer and checks its return. No plugin networking, raw credential access by the Rust guest or new WIT methods. Host Python and the existing pinned zipapp are required: the PHP standalone executable in `helpers.lock.json` is not an importable Python library. Deno and FFmpeg are not runtime requirements for this deliberately bounded direct-HTTPS originals profile. No claim of parity on JS-dependent formats, token support, helper-based discovery or interactive progress.

On the deployed PHP reference, read-only checks identified active 0.3.53, yt-dlp matching the Linux amd64 helper lock, Deno and FFmpeg present, recent ready original video Assets and recent failed supplementary jobs. Optional API, session and token configuration had recent use timestamps. No secret values were inspected, exported or reused. The deployed source digest differs from the repository's PHP reference; the inspected acquisition options agree on helper selection, optional credentials and format policy. These observations do not establish which credentials any successful download required.

| Capability | PHP reference | Native live-trial branch | Decision |
|---|---|---|---|
| Canonical channels | Resolves channel URL and metadata; can resolve handle and legacy aliases | Strict canonical channel ID, local resolve; no source metadata | Keep strict validation; port canonicalisation and title/artwork when needed |
| Other source forms | Playlist, direct video, Shorts, short/mobile/Music URLs, legacy /c, /user and supported /show aliases | Channel URL only | Preserve source semantics in provider; defer beyond channel milestone |
| Complete channel enumeration | Uploads playlist via API, paged 50 at a time; alternative yt-dlp flat listing | Complete and refresh both Atom | Port existing API/flat enumeration algorithm using durable discovery batches |
| Playlist/direct-video discovery | API or helper for playlists; oEmbed for single video | Not supported | Reuse behaviours, not bespoke extractor; later |
| Incremental discovery | Channel or playlist Atom; metadata includes title, publication date, description, artwork reference | Channel Atom; title/date/channel/video ID; indeterminate coverage | Keep truthful coverage and add useful existing fields; no deep queries on every poll |
| Reconciliation | Complete intent can rerun enumeration; no explicit scheduled mode in source | Rolling feed only | Reuse complete enumeration; scheduling policy is separate; no third protocol intent needed |
| Discovery errors | Some incomplete items recorded from helper; distinct region-unavailable observation | Typed authentication errors; strict identity checks | Keep typed errors; preserve known missing items; never label partial inventory exhaustive |
| Selection | Filters Shorts/live; role-selective acquisition | Rejects options; Core branch adds exact --source-id selection | Preserve exact single-video selection, add legacy filters via native options |
| Credential | Optional Data API key; named query-injected credential against Google API | No API slot; HTTP host currently one bearer policy | Implement equivalent named optional API slot using scoped host credential injection |
| Download authentication | Optional authenticated session configuration exposed by legacy host | Optional `youtube-cookies` slot, exact extraction helper only. Sign-in denial maps to nonretryable authentication | Synthetic validation only; no PO token, browser integration or bearer/API-key substitution |
| Actual acquisition | yt-dlp helper; FFmpeg for mux/extraction | yt-dlp `extract_info` and `dl`, mediated HTTPS, separate reserved stdout writers | Replaced custom route; controlled real-helper tests, not evidence of live access |
| Dependencies | Packaged/pinned yt-dlp, Deno, FFmpeg across linux/amd64 and arm64 | Host PHP Atom parser, approved python3, SHA-256-pinned yt-dlp zipapp 2026.12.12 | Deliberate amd64 trial pin; release packaging and JS runtime deferred |
| Primary media | yt-dlp video, merged container; selectable audio mode | Prefer separate AVC ≤720p and AAC originals, otherwise combined MP4 ≤1080p | Preserve original bytes without muxing; configurable choices later |
| Metadata | yt-dlp info JSON | Curated yt-dlp title, description, duration, Atom and oEmbed, `capture:2` tool and representation provenance | No raw info dump or ephemeral URLs; revalidate `youtube/2/` basis on Resume |
| Artwork | Thumbnail file; discovery artwork references | Absent | Reuse artwork extraction/role and validation |
| Captions | Creator captions, optional automatic captions; default language en; VTT; language mapping | Absent | Port requested-language and role semantics; optional later |
| Acquisition gaps | Can acquire specific missing roles and return unavailable roles | Resume existing receipts works; RetryMissing explicitly rejects | Preserve newer receipt semantics; port role-specific gap handling to Retry Missing |
| Progress and size | Bytes, estimated-byte flag, percent callbacks; duration/definition/thumbnail-based size estimates; SQLite learns median bitrate of recent observations | Exact yt-dlp selection sizes, cumulative helper stdout activity and Core reservation/receipt accounting; discovery size unknown | Reuse relevant provider estimates and yt-dlp progress; label estimates, preserve actual Core byte accounting; don't copy local SQLite without need |
| Failed acquisition | Nonzero helper exit fails; absent required media fails | Strong typed failure and no false custody receipts | Preserve newer host/journal protections; test helper failures and missing output |
| Output validation | Parse reported artifacts, reject outside staging/traversal, dedupe paths, MIME/role/language mapping | Core staged writer/checkpoint verification, MIME/signature/identity checks | Translate legacy output handling to bounded owned staging; never publish directly from helper |
| History/resume | Legacy result and staging model; no v0.20 checkpoint receipt model | Durable expectation/basis, receipts, exact pins, accepted-component resume | Keep native v0.20 model; must not discard or fetch already accepted components again solely to satisfy helper API |
| Installation | OCI helper lock, package verified/materialised by PHP host | Verified OCI transport/unpacked native package; standalone crates | Reuse existing packaging, retain contract distinction; don't build competing distribution |
| Metadata / progress UI | Source and option metadata in PHP manifest | CLI only, minimal native manifest | First CLI config; UI later. Use canonical v0.20 fields, not legacy manifest extensions |

### Legacy defaults and potential drift to resolve (not copy blindly)

1. **Quality cap:** PHP README says 1080p; the acquisition code selects `bestvideo+bestaudio/best` without a height filter. Native selects progressive <=1080 and adaptive <=720. Decide one explicit configurable preservation quality policy and test the actual selection. Do not call the README the implemented cap.
2. **Shorts:** PHP defaults exclude Shorts and live/premieres, but it also treats any known duration <=180 s as a Short. That can exclude ordinary short videos; feed items often lack duration/status, so this filter is not reliable on all discovery paths.
3. **Completeness:** PHP API loop collects the list before delivery; helper aggregates a JSON result and accepts some nonzero exits with entries. v0.20 requires bounded acknowledged batches, durable opaque continuations and truthful exhaustive/partial/indeterminate claims. Port enumeration, **not** the old all-at-once callback behaviour. Retain partial observations, never advance an exhaustive baseline on failure.
4. **Legacy metadata is broader, not automatically safer:** raw tool info may include temporary playback references or sensitive request details. Review the fields and preserve non-secret source metadata plus representation/tool provenance; do not copy everything blindly.
5. **Code/documentation mismatch is not a reason to rewrite stable features.** Preserve observed intended behaviours, test the corrected semantics and record deliberate differences. Do not remove existing PHP tests or change its installation.

## What genuinely belongs to Rust Core / SDK (original gap analysis)

The generic acquisition broker and owned-writer convenience API described above address the anonymous P0 subset. The following bullets describe the pre-change baseline and remaining design constraints.

The obstacle is a host capability gap, not an unsolved YouTube download algorithm.

- Legacy manifest declares yt-dlp network-capable, while Deno and FFmpeg are offline helpers. Rust's current helper host is allowlisted and sandboxed, accepts bounded stdin/stdout and one transferred staged writer, and now supports narrowly scoped host-mediated HTTPS and one approved extraction credential. It is dispatched for progressive acquisition only, so it cannot currently execute yt-dlp for discovery either.
- The canonical API already has helper execution, output events, cancellation, writer ownership and credential references/bindings. Use those primitives to the extent possible. Read the actual contract before proposing an extension; do not edit the released v0.20 identity in place.
- Legacy Data API calls use the named `youtube-data-api` slot with API-key query placement at the Google API origin. Native manifest has no API-key slot, and Core's current HTTP grant supports a primary exact origin and bearer credential with additional anonymous acquisition-only origins. Historical discovery needs scoped API-key mediation and operation-specific origins alongside Atom. Never put keys in source arguments, continuations or archived data.
- Extend helper policy generically and explicitly for host-approved executable/dependency identities, permitted egress, invocation lifetime, transfer/scratch capacity and authorised credential bindings. Keep the guest offline, prevent ambient network access to private services, retain cgroup/descendant cleanup and use-time authorization. Do not simply enable global network access. Investigate existing host/protocol facilities before changes; if a contract gap is real, make the smallest explicit proposal.
- Helper output currently has one owned writer, whereas yt-dlp can emit several files and run post-processing. Reconcile this with the canonical owned staging/stream contract using a minimal adapter or bounded transport as appropriate. Any scratch data must be host-controlled and budgeted, isolated from the Vault, with validated file identities and cleanup. Do not expose Vault or arbitrary host paths, adopt an unverified file manifest, or accumulate large media in memory.
- Maintain native SDK lifecycle and progressive custody. Detect expected components from selected capture, checkpoint completed bytes, retain receipts, map cancellation/failed output correctly. Revalidate stable representation/metadata basis before resuming; skip accepted work. Use actual helper activity, transfer and custody metrics.
- Preserve established Item identity and semantic Asset keys. Existing native channel namespace and video IDs have already been used by the experimental deployment. When playlist/direct-video sources are added, explicitly reconcile namespace/reference semantics to avoid duplicate logical videos. Do not change old archived Item identifiers or migrate the PHP archive as part of this trial.

### Trial evidence and remaining access gap

With Core `b7e9b66`, SDK `55a7ba2` and installed native revision `9020b1e0829912621d1c68453818e3ed0941e05f0d2fc79efff3cbedec5dec54`, three supervised Atom Runs observed the same 15 identities. Only `pZECNuPgiSA` was admitted per Run. Two attempts reached matching yt-dlp capture bases and exact video/audio declarations, not receipts. The first grant lacked a CDN; the second used one previously observed origin with fresh resolution. The actual second request target and failure reason were not established. A final diagnostic worker (same access checks, hostname/status logging only) observed sign-in refusal during extraction, before media. No accepted component, settlement, new OCFL Object, live export or successful unchanged repeat. All three Assignments were cancelled after recording failure. This is neither proof that every request requires credentials nor evidence that credentials alone would suffice.

The legacy optional slots are `youtube-cookies` (Netscape session) and `youtube-po-token` (optional); `youtube-data-api` is discovery only. The native package now declares only `youtube-cookies`. The SDK passes the opaque reference using `wit/io.wit`; Core restricts the value to an approved filter with exact arguments. See [operator requirements](README.md#optional-dedicated-playback-session). Unlike PHP's encrypted persistent store, the trial uses a private temporary host file, a read-only session loaded in memory by yt-dlp, no token and no session persistence. The helper is trusted with raw material; the guest, anonymous media writer and feed/metadata requests are not. Controlled HTTPS tests exercise synthetic credentials, not live access. Do **not** use the production session or place cookies in a bearer file, helper arguments, plugin directory, chat or discovery options. A supervised retry must also establish the actual fresh media origins before granting them individually.

## Implementation order (not a new broad goal)

**P0 — get the live trial working**
- Where a PHP deployment is available, inspect its actual configured plugin revision and evidence of recent acquisition without accessing or exporting credentials or changing production. Reuse the existing supported helper path and tool packaging decisions.
- Implement the smallest generic helper-host and SDK support needed for real yt-dlp acquisition. Use ordinary supported access; report authentication failures accurately. Port the PHP invocation/output semantics rather than extending the native player parser.
- On controlled responses, prove helper output enters existing staged custody, exact verification, one cancelled/failed helper produces no false receipt, and resume retains already accepted work. Then retry one selected existing video Item on the isolated experimental deployment. Leave existing production installations and all other discovered Items unaffected.
- Merge or retire live-trial experimental branches deliberately; retain evidence. Keep generic POST/single-item selection if independently useful. Remove or clearly retire the bespoke playback path only once replacement works; do not maintain two normal paths.
- If an account or operator credential is needed, use the established scoped configuration and do not expose or distribute it. Do not assert that a Data API key authorizes playback. If the provider continues refusing, report the actual blocker.

**P1 — restore the already designed discovery behaviours**
- Optional CLI-managed API key, uploads playlist retrieval and bounded paginated discovery; credentials scoped to the Google API request.
- Flat helper enumeration for an uncredentialed configuration where appropriate; metadata-only, no media transfer. Avoid accumulating an unbounded JSON listing. Correctly classify partial/unavailable results.
- Atom incremental refresh and periodic complete reconciliation, same video IDs. Verify page interruption/recovery, overlapping pages, feed rollover, unchanged discoveries and unavailable records. Separate discovery from acquisition; never delete preserved items because upstream disappears.

**P2 — port remaining source and Asset capabilities by need**
- Handles, aliases, playlist and single-video sources; reconcile identities.
- Rich metadata, thumbnail and caption acquisition, language and role configuration, retries for missing roles.
- Filtering, quality choices, progress/size estimates, arm64 distribution and later interface work. Record explicit differences rather than promising PHP parity prematurely.

Do not hold P0 hostage to P2. Do not introduce scheduler, UI, release pipelines, hardware changes, whole-channel downloads or another durability campaign for this task.

## Contributor workflow

Use this comparison as the YouTube provider behavioural inventory. Before adding a feature, locate the equivalent in the PHP reference and decide whether to reuse, port, intentionally replace or defer it. Record that decision in the owning provider documentation, with a test for actual behaviour. Keep Core generic and apply the v0.20 contract instead of copying legacy runtime internals.

For the current P0 milestone, yt-dlp needs to do the actual acquisition. Complete one verified live preservation through the installed native Input, or demonstrate a concrete remaining external access constraint. Keep the existing successful native fixture and live discovery evidence; never claim a successful archive without verified receipts and exports. P1 follows, and P2 is tracked work, not a release blocker for the experiment.
