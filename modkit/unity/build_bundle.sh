#!/bin/bash
# Usage: build_bundle.sh <dir under Assets> <output dir> <bundle name>
set -u
[ $# -eq 3 ] || { echo "usage: $0 <Assets-relative dir> <output dir> <bundle name>" >&2; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
UNITY="${UNITY_PATH:-/Applications/Unity/Hub/Editor/2018.4.36f1/Unity.app/Contents/MacOS/Unity}"
mkdir -p "$2" "$HERE/logs" || exit 1
OUT="$(cd "$2" && pwd)"
LOG="$HERE/logs/build_$3.log"
"$UNITY" -batchmode -nographics -quit -projectPath "$HERE/GFModAssets" \
  -executeMethod GFModBuild.BuildFromCommandLine \
  -gfmodSrc "$1" -gfmodOut "$OUT" -gfmodName "$3" -logFile "$LOG"
rc=$?
if [ $rc -ne 0 ] || [ ! -f "$OUT/$3" ] || ! grep -q "GFModBuild OK" "$LOG"; then
  echo "build failed (rc=$rc), log tail ($LOG):" >&2
  tail -40 "$LOG" >&2
  exit 1
fi
echo "OK: $OUT/$3"
