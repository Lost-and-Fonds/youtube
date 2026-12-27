#!/bin/sh
# Stage a native package for Core or stashd-pack. Never upload or tag it.
set -eu
if [ "$#" -ne 1 ]; then
    echo 'usage: package.sh NEW_OUTPUT_DIRECTORY' >&2
    exit 2
fi
out=$(realpath -m "$1")
cd "$(dirname "$0")"
umask 077
# Record the exact SDK source resolved by Cargo, never a sibling checkout.
revision=$(cargo metadata --locked --format-version=1 | jq -er '
    .packages[] | select(.name == "stashd-sdk") | .source
    | select(startswith("git+https://github.com/Lost-and-Fonds/stashd-rust-sdk.git?rev="))
    | split("#")[1] | select(test("^[a-f0-9]{40}$"))')
build=$(cargo build --release --locked --message-format=json-render-diagnostics)
executable=$(printf '%s' "$build" | jq -er '
    select(.reason == "compiler-artifact" and .target.name == "youtube-input") | .executable')
mkdir -m 700 "$out"
install -m 700 "$executable" "$out/"
install -m 600 parse.php YouTubeParser.php acquire.py stashd-plugin.json "$out/"
printf '%s\n' "$revision" > "$out/sdk.commit"
(cd "$out" && sha256sum *)
