# YouTube channel Input for native RPC v1

This is a **bounded public-channel port** for `stashd:plugin@0.20.0`, not a release of the Composer plugin. The Rust guest uses `stashd-sdk` and the released `stashd-protocol` 0.1.0. PHP 8.5 parses the provider documents inside the guest sandbox. No PHP SDK, Core implementation or local repository is part of the installed package.

## Implemented profile and next direction

The current native package is a bounded interoperability proof, not the intended
complete YouTube downloader. See [the PHP/native behavioural reconciliation](RECONCILIATION.md)
for the accepted direction: reuse the existing PHP provider behaviour, delegate
actual download and extraction to yt-dlp through host-approved helpers, and preserve
v0.20 custody. The table and instructions in that document distinguish the integrated
implementation from experimental branch work. This README describes the integrated
proof until that implementation changes.

## Behaviour and live gate

- Select `https://www.youtube.com/channel/UC…` with the canonical channel ID, component `input` and producer namespace `youtube.com/channel-uploads-v1`. The probe and resolution are local. Discovery commits one bounded Atom window; **indeterminate** coverage is intentional. Neither Complete nor Refresh proves the feed contains the whole channel. No enumeration beyond that window, handle resolution, filtering, captions, artwork, authentication, live streams or segmented/adaptive formats are promised.
- The Input checks the Atom and watch-page channel/video identities. It takes direct progressive AVC/AAC MP4 candidates with explicit length and modification stamp from `ytInitialPlayerResponse`. The host-approved `/usr/bin/yt-dlp` selects the best such format up to 1080p via `--load-info-json - --simulate --no-check-formats`. It reads real format records from a temporary staged stream. It **does not download**, solve player challenges or get a network namespace with connectivity. The guest checks the executable's SHA-256 against `SELECTOR` before requesting it; that is a version check, not protection against a privileged host changing the file during launch.
- All requests use Core HTTP. Only Core connects. The primary pinned HTTPS grant serves Atom, watch and oEmbed. For the selected `https://<subdomain>.googlevideo.com/videoplayback?...` the operator must separately grant that **exact** CDN HTTPS origin and address under `downloads` for this revision/component. See Core `docs/storage.md` for policy and budgets. No plugin networking, wildcard, ambient proxy, redirect following or credentials. Core spools the response under its allocation and returns a byte stream; the guest checks HTTP status, media type and MP4 signature and writes bounded chunks under the exact reservation before checkpointing. This is not a full decoder or assurance that any particular live channel exposes this representation.
- The two semantic Assets are `media` and `metadata`. Canonical video reference, channel, format, size, modification stamp and selector pin accompany both receipts. The JSON Asset includes the discovery observation, player title and description, and oEmbed author. Do not archive expiring playback URLs. After interruption the guest re-reads the player and reselects, compares its representation and metadata basis, pages outstanding state, confirms compatibility and skips accepted components. It cannot mix a changed basis into the saved capture. Core owns custody, settlement, publication and release.
- For this bounded direct-download profile, a **supervised feasibility trial** uses a selected suitable channel and the actual Core revision's supported deployment/storage, capacity, helper and exact grant requirements. CDN hosts and IPs may change. If a matching direct format or a permitted origin is unavailable, stop or review a new exact grant; do not broaden sandbox access. Neither live availability nor whole-channel completeness follows from this proof. The replacement yt-dlp acquisition direction is recorded in the [reconciliation](RECONCILIATION.md); its completed behaviour must be verified independently.

## Historical fixture result (pre-release SDK)

On 27 December 2026 the local run `run9` passed with provider `5b790365e0dbf618e0c73b6317ef1e9130390089` and the Core and SDK commits below. Core installed package revision `83e8c512907c174e8ae00f88067cea1d3f58fe7b1488c8588c94c7fbc0ca9fbe`. This identifies those package bytes, not a release tag or a promise that another toolchain will produce an identical binary.

The verifier checked two Items and four Assets, including historical exports after a title correction. After worker death, two Attempts shared one media download and the same custody receipt. Cancellation drained the guest and helper processes. A missing grant, mismatched video identity, disguised HTML and short media each failed without publication. All upstream responses came from loopback, not YouTube.

## Build the native 0.1.0 candidate

This build uses the [released SDK 0.1.0](https://crates.io/crates/stashd-sdk/0.1.0) from crates.io, **not** the earlier Git dependency. `Cargo.lock` fixes the crate checksum at `a5b8457f648a08ed1eb73c1457a01cd11f7de65160f65bd7e3adde312b9b0095`. No sibling repository is required to build. On Linux amd64, use Rust 1.100.1 (`rust-toolchain.toml`), `jq` and GNU coreutils. Run from `native/` with `WORK` set to an absolute, new private working directory outside the checkout:

```sh
set -eu
mkdir -m 700 "$WORK"
cargo fetch --locked
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
CARGO_NET_OFFLINE=true ./package.sh "$WORK/package" > "$WORK/package.sha256"
```

The script records the registry archive's source revision `dc235b65f446ee0642b920f61a515bdbfa911389` in `sdk.commit`. It stages only the executable, manifest, two PHP files and that provenance record. The file is not authority to grant capabilities.

## Pack, transport and install

Use [stashd-packaging at `9976c13`](https://github.com/Lost-and-Fonds/stashd-packaging/tree/9976c13a4b1a101a97792b927c32a509a6a3f4bc), not the PHP OCI builder. Set `PACK` to its absolute `stashd-pack` path. Use umoci 0.6.0 and ORAS 1.3.3 on `PATH` (see [CI](../.github/workflows/ci.yml) for verified downloads). These commands transfer a **local** layout by digest without publishing. For a third-party layout use an independently trusted digest and file checksums, not values supplied by an untrusted image.

```sh
digest=$("$PACK" "$WORK/package" linux-amd64 "$WORK/layout")
oras cp --from-oci-layout --to-oci-layout "$WORK/layout@$digest" "$WORK/checked:stashd"
test "$(oras resolve --oci-layout "$WORK/checked:stashd")" = "$digest"
umoci unpack --rootless --image "$WORK/checked:stashd" "$WORK/bundle"
root="$WORK/bundle/rootfs"
(cd "$root" && sha256sum -c "$WORK/package.sha256")
diff -qr "$WORK/package" "$root"
test -x "$root/youtube-input"
```

Rust Core installs the **unpacked directory**, not an OCI reference. For a local probe, set `STASHD` to the absolute Core executable and use an empty private store. The campaign below creates its own store and does not need this probe.

```sh
mkdir -m 700 "$WORK/store"
export STASHD_PLUGIN_ROOT="$WORK/store"
"$STASHD" plugin:install "$root" > "$WORK/install.json"
revision=$(jq -er 'select(.id == "youtube" and .components == ["input"]) | .revision' "$WORK/install.json")
"$STASHD" input:external youtube "$revision" input can-resolve https://www.youtube.com/channel/UC0123456789abcdefghijKL
```

The OCI manifest digest and Core revision are different identities. Bind configuration and operator-approved grants to the exact Core revision and component **after** installing. Do not ship grants or credentials in the image.

## Reproduce the controlled channel run

For the integration test only, set `CORE` to an absolute checkout of merged Core `4ce226b4a8df12369a783aebb6183c3a750e7a69` (PR #29). Use the verified, unpacked layout above and a private disposable directory on supported local storage. Requirements: Linux, user-systemd delegated cgroups, Bubblewrap ≥0.10, `psql`, Podman with `docker.io/library/postgres:19.0-alpine` already present, Python 3, OpenSSL, `/usr/bin/php` 8.5 with DOM and libxml ≥2.13 under `-n`, and yt-dlp 2026.12.12 SHA-256 `64dc23fcd1838b1c085d20b4e60c63add7d8847f93348f58f28dc91ddf9a07cf`. The fixture binds **only** `127.0.0.42:443` and `127.0.0.43:443`; both need to be available to the unprivileged test account. It generates a private TLS certificate per run; no system trust or DNS changes. Do not run as root or change host settings for the test.

```sh
(cd "$CORE" && cargo build --locked --features custody-fault-injection)
/usr/bin/php -n parser_test.php
systemd-run --user --unit "stashd-capacity-channel-$RANDOM" --wait --pipe --collect \
  --property=Delegate=yes --property=DelegateSubgroup=supervisor --working-directory="$PWD" \
  /usr/bin/python3 -B tests/channel.py "$CORE" "$root" "$WORK/proof"
```

`tests/channel.py` uses explicit Core test infrastructure for a disposable PostgreSQL 19.0 database, kernel cgroup limits and a process-crash proof authority. It runs `plugin:install`, independently computes the revision, then drives `input:create-external`, `input:discover`, `input:acquire` and `operations:work`. Only the upstream HTTP responses are fixtures. The two tiny MP4s are synthetic red and blue half-second frames with silent audio, generated with FFmpeg's `color` and `anullsrc` sources, `libx264` and AAC. They contain no downloaded material.

The database is removed on exit. Keep the new proof directory private: it contains a disposable plugin store, grants, proof Vault, independent `asset:export` copies and witnesses. `install.json` records the exact artifact identity. `initial`, `repeat`, `edited` JSON record receipts and pins. Fresh v0.20 captures have distinct transactions and v1/v2/v3 pins even when the content is unchanged; unchanged file digests reuse physical OCFL payloads. Reconciliation of the same transaction is idempotent. The harness verifies both historical versions and corrected metadata, and computes the source and producer bindings independently.

`cancel.json` observes guest and helper descendants at the Core helper-start fault barrier, then normal Operations cancellation and cgroup drain. `denied.json` withholds the CDN grant, `wrong-video.json` changes the player identity, `not-media.json` returns HTML with the expected MIME type and length, and `short.json` serves one byte less than the player declared. All four must fail without an acceptance, settlement, result or inventory change. Failed Assignments are explicitly cancelled **after** the failed state is recorded to permit the next Run. For `recovery.json` the harness kills the actual worker when the post-checkpoint oEmbed request arrives. It asks the custody authority to collect abandoned staging allocations, verifies that accepted bytes and receipt survive, waits out both real leases, then checks the original media receipt, single media request, replacement Attempt and v4 export. `requests.json` records loopback activity. This is a process-death proof only; not an abrupt restart, live archive, deployment qualification or throughput test.

## Distribution boundary

This process stages and verifies a Linux amd64 candidate only. Before distribution, preserve licences and build inputs, check platform and host requirements (including PHP extensions under `-n` and the approved selector), and review the transport digest and exact install receipt. The existing `v*` publishing workflow targets the PHP package; do not use it to tag a native build.
