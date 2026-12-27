#!/bin/sh
# Build from an explicit, clean, locally pinned SDK until its first release.
set -eu
sdk=$(realpath "$1")
revision=$2
out=$(realpath -m "$3")
cd "$(dirname "$0")"
test "$(git -C "$sdk" rev-parse HEAD)" = "$revision"
test -z "$(git -C "$sdk" status --porcelain)"
cargo --config "patch.crates-io.stashd-sdk.path='$sdk'" build --release --locked
mkdir -m 700 "$out"
install -m 700 target/release/youtube-input "$out/"
install -m 600 parse.php YouTubeParser.php stashd-plugin.json "$out/"
printf '%s\n' "$revision" > "$out/sdk.commit"
(cd "$out" && sha256sum *)
