#!/usr/bin/env bash
# Defensive comparison of two binaries only. Do not execute, distribute, modify or whitelist either.
set -euo pipefail
shopt -s nullglob
input="$(realpath "${1:?input required}")"
output="$(realpath -m "${2:?output required}")"
mkdir -p "$output"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
version=42.11.18
stock="electron-v$version-win32-x64.zip"
stock_sha=95db2e9cdbe61d292f28ba42e863518b605115a79e6aebb3c21d5a99b28f35ba
build_commit=7a26ab9bf302755d789d89372b0334f8ce072762
zips=("$input"/creative-studio-windows-test-*.zip)
[[ ${#zips[@]} -eq 1 && "$(basename "${zips[0]}")" == "creative-studio-windows-test-${build_commit:0:12}.zip" ]]
(cd "$input"; sha256sum --strict --check SHA256SUMS.txt)
mkdir -p "$work/installer" "$work/nsis" "$work/payload" "$work/upstream"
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
packaged="$work/payload/AI Video Production Editor.exe"
[[ -s "$packaged" ]]
# The digest is the published release-asset SHA-256 from electron/electron, v42.11.18.
curl --fail --location --silent --show-error --proto '=https' --tlsv1.2 --max-time 600 \
  "https://github.com/electron/electron/releases/download/v$version/$stock" -o "$work/$stock"
printf '%s  %s\n' "$stock_sha" "$work/$stock" | sha256sum --strict --check
unzip -q "$work/$stock" electron.exe -d "$work/upstream"
original="$work/upstream/electron.exe"
[[ -s "$original" ]]
report="$output/comparison.txt"
{
    echo "Quarantined commit: $build_commit"
    echo "Upstream: electron/electron v$version win32-x64, official release archive checked against SHA-256"
    clamscan --version
    echo 'Only the two main executable files are compared; this is not a full security audit or distribution approval.'
    echo 'No binaries were executed.'
    sha256sum "$original" "$packaged"
    python3 scripts/compare-pe-sections.py "$original" "$packaged"
} | tee "$report"
declare -a statuses=()
for label in upstream packaged; do
    if [[ "$label" == upstream ]]; then file="$original"; else file="$packaged"; fi
    set +e
    clamscan --infected --alert-encrypted=yes --alert-exceeds-max=yes --max-filesize=2048M --max-scansize=2048M --max-scantime=600000 "$file" 2>&1 | tee "$output/$label-scan.txt"
    status=${PIPESTATUS[0]}
    set -e
    echo "$label exit code: $status" | tee -a "$report"
    statuses+=("$status")
done
echo 'The application ASAR limit warning from the original full scan is unresolved. A clean comparison would not clear that failure.' | tee -a "$report"
if [[ "${statuses[0]}" != 0 || "${statuses[1]}" != 0 ]]; then
    echo 'At least one comparison scan alerted or failed. Continue quarantine.' | tee -a "$report"
    exit 1
fi
echo 'Neither main executable alerted in this comparison. Distribution remains on hold pending full scan and review.' | tee -a "$report"
