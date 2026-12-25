#!/usr/bin/env bash
# Scan only; never execute Windows installer or contained binaries.
set -euo pipefail
shopt -s nullglob
input="$(realpath "${1:?input directory required}")"
output="$(realpath -m "${2:?output directory required}")"
: "${GITHUB_SHA:?build commit required}"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
zips=("$input"/creative-studio-windows-test-*.zip)
[[ ${#zips[@]} -eq 1 && -s "${zips[0]}" ]] || { echo 'Expected exactly one staged ZIP.' >&2; exit 1; }
zip="${zips[0]}"
[[ "$(basename "$zip")" == "creative-studio-windows-test-${GITHUB_SHA:0:12}.zip" ]] || { echo 'Unexpected staged ZIP name.' >&2; exit 1; }
(cd "$input"; sha256sum --strict --check SHA256SUMS.txt)
mkdir -p "$work/installer" "$work/nsis" "$work/payload"
unzip -q "$zip" -d "$work/installer"
installers=("$work"/installer/*.exe)
[[ ${#installers[@]} -eq 1 && -s "${installers[0]}" ]] || { echo 'Expected one installer.' >&2; exit 1; }
installer="${installers[0]}"
(cd "$work/installer"; sha256sum --strict --check SHA256SUMS.txt)
grep -Fx "Commit: $GITHUB_SHA" "$work/installer/BUILD-INFO.txt" >/dev/null || \
grep -Fx "$(printf 'Commit: %s\r' "$GITHUB_SHA")" "$work/installer/BUILD-INFO.txt" >/dev/null
# Scan the raw installer as well as an explicitly expanded NSIS payload.
7z x -y "-o$work/nsis" "$installer"
mapfile -d '' -t payloads < <(find "$work/nsis" -type f -iname 'app-*.7z' -print0)
[[ ${#payloads[@]} -ge 1 ]] || { echo 'No expected embedded Electron payload found; cannot certify scan coverage.' >&2; exit 1; }
for i in "${!payloads[@]}"; do
    mkdir -p "$work/payload/$i"
    7z x -y "-o$work/payload/$i" "${payloads[$i]}"
done
[[ -n "$(find "$work/payload" -type f -name '*.exe' -print -quit)" ]] || { echo 'Expanded payload contains no Windows executable.' >&2; exit 1; }
report="$work/SECURITY-SCAN.txt"
{
    printf 'Commit: %s\nScan UTC: %s\n' "$GITHUB_SHA" "$(date -u +%FT%TZ)"
    clamscan --version
    echo 'Scope: raw ZIP, raw installer, extracted NSIS and Electron app payload.'
    echo 'Unsigned Windows integration test. A clean signature scan does not guarantee safety or remove browser warnings.'
} > "$report"
# Nonzero exit (malware, scanning error, or resource-limit alert) fails the gate.
clamscan --recursive --infected --alert-encrypted=yes --alert-exceeds-max=yes \
    --max-filesize=2048M --max-scansize=2048M --max-recursion=32 --max-files=100000 \
    --max-scantime=600000 "$zip" "$work/installer" "$work/nsis" "$work/payload" | tee -a "$report"
grep -Eq 'Infected files:[[:space:]]+0$' "$report"
grep -Eq 'Scanned files:[[:space:]]+[1-9][0-9]*$' "$report"
# Check again after scanning; publish identical ZIP only after all checks pass.
(cd "$input"; sha256sum --strict --check SHA256SUMS.txt)
mkdir -p "$output"
cp -- "$zip" "$input/SHA256SUMS.txt" "$report" "$output/"
