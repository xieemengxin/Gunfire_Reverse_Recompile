#!/bin/bash
# 平台改动的离线验收（不碰测试机）。依次：runtime / sdk 的 pytest、运行时与 skills 游戏脚本的 3.6 pyc 编译、
# 加载器构建（0 Error(s)）、loader.tests（末行 ALL PASSED）、全部示例 gfmod build（输出到临时目录，不写 modkit/examples/build/）。
# 用法：verify_all.sh [--skip-dotnet] [--quick]（--quick 只跑 pytest 与 pyc 编译）
# 退出码：0 全过；否则是第一处失败的步骤号。
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MODKIT="${GFMOD_MODKIT:-$(cd "$HERE/../../.." && pwd)}"
ROOT="$(cd "$MODKIT/.." && pwd)"
SKIP_DOTNET=0 QUICK=0
for a in "$@"; do case "$a" in --skip-dotnet) SKIP_DOTNET=1 ;; --quick) QUICK=1; SKIP_DOTNET=1 ;; esac; done
TMP="$(mktemp -d "${TMPDIR:-/tmp}/gfmod_verify.XXXXXX")"
step=0
fail() { echo "FAIL [$step] $1"; exit $step; }
run() { step=$((step + 1)); echo "== [$step] $1"; }

run "runtime pytest"
(cd "$ROOT" && python3 -m pytest modkit/runtime/tests -q 2>&1 | tail -2) | tee "$TMP/rt.txt"
grep -qE "passed" "$TMP/rt.txt" && ! grep -qE "failed|error" "$TMP/rt.txt" || fail "runtime pytest"

run "sdk pytest"
(cd "$MODKIT/sdk" && python3 -m pytest tests -q 2>&1 | tail -2) | tee "$TMP/sdk.txt"
grep -qE "passed" "$TMP/sdk.txt" && ! grep -qE "failed|error" "$TMP/sdk.txt" || fail "sdk pytest"

run "运行时 pyc 编译（3.6）"
python3 "$ROOT/tools/m1logic_compile_custom_pyc.py" --src "$MODKIT/runtime/gfmod" --out "$TMP/pyc_rt" --quiet 2>&1 | tail -1 | tee "$TMP/pyc1.txt"
grep -q "failed=0" "$TMP/pyc1.txt" || fail "运行时 pyc"

run "skills 游戏脚本 pyc 编译（3.6）"
mkdir -p "$TMP/game_scripts"
for f in "$MODKIT"/skills/*/scripts/*.py; do
  head -1 "$f" | grep -q '^#!' && continue          # 带 shebang 的是开发机工具，不在游戏里跑
  cp "$f" "$TMP/game_scripts/$(basename "$(dirname "$(dirname "$f")")")__$(basename "$f")"
done
python3 "$ROOT/tools/m1logic_compile_custom_pyc.py" --src "$TMP/game_scripts" --out "$TMP/pyc_gs" --quiet 2>&1 | tail -1 | tee "$TMP/pyc2.txt"
grep -q "failed=0" "$TMP/pyc2.txt" || fail "skills 脚本 pyc"

if [ $QUICK = 0 ]; then
  run "全部示例 gfmod build（→ $TMP/build）"
  for d in "$MODKIT"/examples/*/; do
    [ -f "$d/mod.json" ] || continue
    for proj in "$d"plugin/*.csproj; do          # 带 C# 插件的示例：先 dotnet build（产物进 csharp/，gfmod build 再复制）
      [ -f "$proj" ] || continue
      if [ $SKIP_DOTNET = 1 ] && [ ! -d "${d}csharp" ]; then echo "  skip $(basename "$d")（--skip-dotnet 且没有 csharp/）"; continue 2; fi
      [ $SKIP_DOTNET = 1 ] && continue
      dotnet build "$proj" -c Release -v q 2>&1 | tee "$TMP/cs_build.txt" | grep -E "rror\(s\)"
      grep -q " 0 Error(s)" "$TMP/cs_build.txt" || fail "dotnet build $proj"
    done
    "$MODKIT/sdk/gfmod" build "$d" -o "$TMP/build" >/dev/null 2>"$TMP/build_err.txt" || { cat "$TMP/build_err.txt"; fail "gfmod build $d"; }
    echo "  ok $(basename "$d")"
  done
fi

if [ $SKIP_DOTNET = 0 ]; then
  run "加载器构建"
  "$MODKIT/loader/build.sh" 2>&1 | tee "$TMP/loader.txt" | grep -E "rror\(s\)"
  grep -q " 0 Error(s)" "$TMP/loader.txt" || fail "loader build"
  run "loader.tests"
  (cd "$MODKIT/loader.tests" && dotnet run 2>&1 | tail -1) | tee "$TMP/lt.txt"
  grep -q "ALL PASSED" "$TMP/lt.txt" || fail "loader.tests"
fi
echo "ALL OK（中间产物在 ${TMP}）"
