#!/usr/bin/env bash
# Inspect unpacked application data on a temporary runner. Do not execute it.
set -euo pipefail
shopt -s nullglob
input="$(realpath "${1:?input required}")"
output="$(realpath -m "${2:?output required}")"
mkdir -p "$output"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
build_commit=7a26ab9bf302755d789d89372b0334f8ce072762
zips=("$input"/creative-studio-windows-test-*.zip)
[[ ${#zips[@]} -eq 1 && "$(basename "${zips[0]}")" == "creative-studio-windows-test-${build_commit:0:12}.zip" ]] || { echo 'Unexpected staged ZIP.'; exit 1; }
(cd "$input"; sha256sum --strict --check SHA256SUMS.txt)
mkdir -p "$work/installer" "$work/nsis" "$work/payload" "$work/extracted"
unzip -q "${zips[0]}" -d "$work/installer"
(cd "$work/installer"; sha256sum --strict --check SHA256SUMS.txt)
grep -Fx "Commit: $build_commit" "$work/installer/BUILD-INFO.txt" >/dev/null || \
grep -Fx "$(printf 'Commit: %s\r' "$build_commit")" "$work/installer/BUILD-INFO.txt" >/dev/null
installers=("$work"/installer/*.exe)
[[ ${#installers[@]} -eq 1 ]]
7z x -y "-o$work/nsis" "${installers[0]}"
mapfile -d '' -t payloads < <(find "$work/nsis" -type f -iname 'app-64.7z' -print0)
[[ ${#payloads[@]} -eq 1 ]]
7z x -y "-o$work/payload" "${payloads[0]}"
asar="$work/payload/resources/app.asar"
[[ -s "$asar" ]] || { echo 'Expected app.asar not found.'; exit 1; }
report="$output/asar-report.txt"
{
    echo "Quarantined commit: $build_commit"
    clamscan --version
    sha256sum "$asar"
    echo 'Scope: extracted ASAR application content and adjacent unpacked ASAR files, if present.'
    echo 'The original raw executable alert remains unresolved by this scan; no distribution.'
} | tee "$report"
# This runs the locked tool, not any code inside the archive.
node -e "const a=require('@electron/asar'); a.extractAll(process.argv[1],process.argv[2])" "$asar" "$work/extracted"
targets=("$work/extracted")
if [[ -d "$asar.unpacked" ]]; then targets+=("$asar.unpacked"); fi
# Prevent confusing incomplete coverage via symlinks or special files.
if [[ -n "$(find "${targets[@]}" ! -type d ! -type f -print -quit)" ]]; then
    echo 'Special files or symlinks found; require manual review.' | tee -a "$report"
    exit 1
fi
expected="$(find "${targets[@]}" -type f -size +0c -printf . | wc -c)"
[[ "$expected" -gt 0 ]]
echo "Nonempty extracted files: $expected" | tee -a "$report"
# Each extracted file remains subject to resource limits; an alert or error fails the gate.
clamscan --recursive --infected --alert-encrypted=yes --alert-exceeds-max=yes \
    --max-filesize=2048M --max-scansize=2048M --max-recursion=32 --max-files=100000 \
    --max-scantime=600000 "${targets[@]}" | tee -a "$report"
grep -Eq 'Infected files:[[:space:]]+0$' "$report"
count="$(awk '/^Scanned files:/ {print $3}' "$report" | tail -1)"
[[ "$count" =~ ^[0-9]+$ && "$count" -ge "$expected" ]] || { echo 'Scan coverage count does not meet the inventory.' | tee -a "$report"; exit 1; }
echo 'Extracted ASAR scan completed with no detections. This does not certify the raw installer or solve the executable detection.' | tee -a "$report"
