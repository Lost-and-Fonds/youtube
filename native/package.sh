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
# Reuse the PHP release pin. Only packaging may fetch an artifact.
[ "$(uname -sm)" = 'Linux x86_64' ] || { echo 'Expected Linux amd64' >&2; exit 1; }
lock=../stashd-plugin/helpers.lock.json
platform=$(jq -ec '.helpers.deno.platforms["linux-amd64"] |
    select(.archive_format == "zip" and .archive_binary == "deno")' "$lock")
url=$(printf '%s' "$platform" | jq -er .url)
checksum=$(printf '%s' "$platform" | jq -er '.sha256 | select(test("^[a-f0-9]{64}$"))')
version=$(jq -er .helpers.deno.version "$lock")
archive=${STASHD_DENO_ARCHIVE:-}
if [ -z "$archive" ]; then
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    [ "$url" = "https://github.com/denoland/deno/releases/download/v$version/${url##*/}" ]
    archive=$tmp/${url##*/}
    gh release download "v$version" -R denoland/deno -p "${url##*/}" -O "$archive"
fi
[ "$(sha256sum < "$archive" | cut -d' ' -f1)" = "$checksum" ] || {
    echo 'Deno archive checksum mismatch' >&2; exit 1;
}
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
install -m 600 parse.php YouTubeParser.php acquire.py history.py stashd-plugin.json deno.LICENSE "$out/"
unzip -p "$archive" deno > "$out/deno"
chmod 700 "$out/deno"
printf '%s\n' "$revision" > "$out/sdk.commit"
(cd "$out" && sha256sum *)
