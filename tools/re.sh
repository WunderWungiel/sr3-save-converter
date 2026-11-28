#!/usr/bin/env bash
# Run a Ghidra script against an edition's analyzed exe; import and analyze it first if needed.
# Usage: tools/re.sh <srtt|srttr> <Script.java> [script args...]
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
edition="$1"; script="$2"; shift 2
case "$edition" in
  srtt)  exe="$HOME/Downloads/Saints Row 3/SaintsRowTheThird_DX11.exe" ;;
  srttr) exe="$HOME/.local/share/Steam/steamapps/common/Saints Row The Third Remastered/SRTTR.exe" ;;
  *) echo "edition must be srtt or srttr" >&2; exit 2 ;;
esac
headless="${GHIDRA_HEADLESS:-/opt/ghidra/support/analyzeHeadless}"
# The 64-bit SRTTR exe exhausts the 2G default heap during auto-analysis.
export GHIDRA_HEADLESS_MAXMEM="${GHIDRA_HEADLESS_MAXMEM:-8G}"
project="$repo/examples/re/ghidra/$edition"
log="$repo/examples/re/out/$edition-headless.log"
mkdir -p "$project" "$repo/examples/re/out"
if [ ! -e "$project/$edition.gpr" ]; then
  "$headless" "$project" "$edition" -import "$exe" -max-cpu 8 > "$repo/examples/re/out/$edition-analyze.log" 2>&1 \
    || { rm -rf "$project/$edition.gpr" "$project/$edition.rep"; tail -5 "$repo/examples/re/out/$edition-analyze.log" >&2; exit 1; }
fi
"$headless" "$project" "$edition" -process -noanalysis -readOnly \
  -scriptPath "$repo/tools/ghidra" -postScript "$(basename "$script")" "$@" < /dev/null > "$log" 2>&1 \
  || { tail -20 "$log" >&2; exit 1; }
grep -E '^INFO .*(FindRefs|FindRange|Decompile|Dump)[A-Za-z]*:|SCRIPT ERROR' "$log" | sed 's/^INFO  //' || true
