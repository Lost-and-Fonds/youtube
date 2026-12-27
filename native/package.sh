#!/bin/sh
# Stage an unpacked development package; never upload or tag it.
set -eu
if [ "$#" -ne 1 ]; then
    echo 'usage: package.sh NEW_OUTPUT_DIRECTORY' >&2
    exit 2
fi
out=$(realpath -m "$1")
cd "$(dirname "$0")"
cargo build --release --locked
metadata=$(cargo metadata --locked --format-version=1)
# Record the resolved Git commit, not a caller-supplied version or path.
revision=$(printf '%s' "$metadata" | jq -er '
    .packages[] | select(.name == "stashd-sdk") | .source
    | capture("^git\\+https://github.com/Lost-and-Fonds/stashd-rust-sdk\\.git\\?rev=(?<pin>[a-f0-9]{40})#(?<commit>[a-f0-9]{40})$")
    | select(.pin == .commit) | .commit')
target=$(printf '%s' "$metadata" | jq -er '.target_directory')
mkdir -m 700 "$out"
install -m 700 "$target/release/youtube-input" "$out/"
install -m 600 parse.php YouTubeParser.php stashd-plugin.json "$out/"
printf '%s\n' "$revision" > "$out/sdk.commit"
(cd "$out" && sha256sum *)
