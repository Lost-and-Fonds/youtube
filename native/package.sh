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
# Cargo verifies the registry archive against Cargo.lock. Preserve its source
# revision for the install witness, without relying on a local Git checkout.
metadata=$(cargo metadata --locked --format-version=1)
sdk=$(printf '%s' "$metadata" | jq -er '
    .packages[] | select(.name == "stashd-sdk" and .version == "0.1.0"
        and .source == "registry+https://github.com/rust-lang/crates.io-index")
    | .manifest_path')
revision=$(jq -er '.git | select(.dirty != true) | .sha1 | select(test("^[a-f0-9]{40}$"))' \
    "$(dirname "$sdk")/.cargo_vcs_info.json")
build=$(cargo build --release --locked --message-format=json-render-diagnostics)
executable=$(printf '%s' "$build" | jq -er '
    select(.reason == "compiler-artifact" and .target.name == "youtube-input") | .executable')
mkdir -m 700 "$out"
install -m 700 "$executable" "$out/"
install -m 600 parse.php YouTubeParser.php stashd-plugin.json "$out/"
printf '%s\n' "$revision" > "$out/sdk.commit"
(cd "$out" && sha256sum *)
