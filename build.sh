#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
archive=sing-box-1.14.11-linux-amd64.tar.gz
if [[ -n "${SING_BOX_ARCHIVE:-}" ]]; then
  cp "$SING_BOX_ARCHIVE" "$tmp/$archive"
else
  curl --fail --location --proto '=https' --proto-redir '=https' "https://github.com/SagerNet/sing-box/releases/download/v1.14.11/$archive" -o "$tmp/$archive"
fi
echo "4ee312005becc6cdb9315508f42238d2908eac62cde895d2000aa278ec7feeec  $tmp/$archive" | sha256sum -c -
mkdir "$tmp/mobilewatch"
cp -R app config cmd manifest ICON.PNG ICON_256.PNG "$tmp/mobilewatch/"
tar -xzf "$tmp/$archive" -C "$tmp/mobilewatch/app" --strip-components=1 sing-box-1.14.11-linux-amd64/sing-box
chmod +x "$tmp/mobilewatch/app/sing-box" "$tmp/mobilewatch/cmd/"*
(cd "$tmp/mobilewatch"; fnpack build "$@")
mkdir -p out
cp "$tmp/mobilewatch/mobilewatch.fpk" out/
