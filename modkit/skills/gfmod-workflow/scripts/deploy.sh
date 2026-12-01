#!/bin/bash
# 装机助手：构建 → 等游戏退出 → 安装 mod →（可选）部署加载器 / 开发控制台 → 删回报 → 启动 → 等回报 → 查日志判据。
# 只做这些安全动作：只往游戏目录的 BepInEx/ 下写（mods/<id>/、plugins/GFMod.*、gfmod/report.json）；游戏只用 modkit/dev/win.sh kill / launch 启停。
#
# 用法：
#   deploy.sh [选项] <mod 源码目录>...
# 选项：
#   --game <目录>     开发机上看到的游戏目录（SMB 挂载）；缺省取 GFMOD_GAME_SMB，再缺省同 win.sh
#   --modkit <目录>   modkit 目录（缺省按本脚本位置推算 ../../..；装到别的项目里时要给，或设 GFMOD_MODKIT）
#   --out <目录>      构建输出目录（缺省 <modkit>/dev/build/deploy_out，已被 git 忽略）
#   --loader          同时重建并部署加载器（modkit/loader/build.sh → BepInEx/plugins/GFMod.Loader）
#   --devtools        同时安装开发控制台插件（gfmod install-devtools；要先 modkit/devconsole/build.sh）
#   --no-launch       装完不启动
#   --wait <秒>       等 report.json 的最长时间（缺省 240；游戏会自己重启一次）
#   --keep <目录>     取回的日志放这里（缺省临时目录）
# 退出码：0 通过；1 判据不过（看输出）；2 没等到回报；3 构建 / 安装失败。
# 启动后游戏停在公告页，要用户手动点"确认"进大厅；局内的实机检查交给用户。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
MODKIT="${GFMOD_MODKIT:-$(cd "$HERE/../../.." 2>/dev/null && pwd)}"
GAME="${GFMOD_GAME_SMB:-/Volumes/192.168.100.249/SteamLibrary/steamapps/common/Gunfire Reborn}"
OUT="" LOADER=0 DEVTOOLS=0 LAUNCH=1 WAIT=240 KEEP=""
MODS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --game) GAME="$2"; shift 2 ;;
    --modkit) MODKIT="$(cd "$2" && pwd)"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --loader) LOADER=1; shift ;;
    --devtools) DEVTOOLS=1; shift ;;
    --no-launch) LAUNCH=0; shift ;;
    --wait) WAIT="$2"; shift 2 ;;
    --keep) KEEP="$2"; shift 2 ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    -*) echo "未知选项 $1" >&2; exit 3 ;;
    *) MODS+=("$1"); shift ;;
  esac
done
[ ${#MODS[@]} -gt 0 ] || { sed -n '2,19p' "$0"; exit 3; }
GFMOD="$MODKIT/sdk/gfmod"
WINSH="$MODKIT/dev/win.sh"
[ -x "$GFMOD" ] && [ -f "$WINSH" ] || { echo "找不到 ${GFMOD} 或 ${WINSH}（用 --modkit 指定 modkit 目录）" >&2; exit 3; }
[ -d "$GAME/BepInEx" ] || { echo "找不到 $GAME/BepInEx（游戏目录没挂载？用 --game 指定）" >&2; exit 3; }
export GFMOD_GAME_SMB="$GAME"
OUT="${OUT:-$MODKIT/dev/build/deploy_out}"
mkdir -p "$OUT"

echo "== 构建"
IDS=()
for src in "${MODS[@]}"; do
  id="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["id"])' "$src/mod.json")" || exit 3
  "$GFMOD" build "$src" -o "$OUT" || { echo "构建失败：$src" >&2; exit 3; }
  IDS+=("$id")
done
if [ $LOADER = 1 ]; then
  "$MODKIT/loader/build.sh" || { echo "加载器构建失败，未关游戏" >&2; exit 3; }
  test -f "$MODKIT/loader/out/plugins/GFMod.Loader/GFMod.Loader.dll" || { echo "加载器构建失败" >&2; exit 3; }
fi

echo "== 等游戏退出"
bash "$WINSH" kill || true
if bash "$WINSH" running >/dev/null 2>&1; then echo "游戏还在运行，停止" >&2; exit 3; fi

echo "== 安装"
for id in "${IDS[@]}"; do "$GFMOD" install "$OUT/$id" "$GAME" || exit 3; done
if [ $LOADER = 1 ]; then bash "$WINSH" deploy "$MODKIT/loader/out/plugins/GFMod.Loader" "BepInEx/plugins/GFMod.Loader"; fi
if [ $DEVTOOLS = 1 ]; then "$GFMOD" install-devtools "$GAME" || exit 3; fi
rm -f "$GAME/BepInEx/gfmod/report.json"

[ $LAUNCH = 1 ] || { echo "已安装（--no-launch：没有启动）"; exit 0; }
echo "== 启动（等 report.json，最多 ${WAIT} 秒）"
bash "$WINSH" launch >/dev/null
for ((i = 0; i < WAIT; i += 5)); do
  sleep 5
  if bash "$WINSH" exists "BepInEx/gfmod/report.json" >/dev/null 2>&1; then break; fi
done
sleep 3
DIR="${KEEP:-$(mktemp -d "${TMPDIR:-/tmp}/gfmod_logs.XXXXXX")}"
mkdir -p "$DIR"
bash "$WINSH" cat "BepInEx/gfmod/report.json" > "$DIR/report.json" 2>/dev/null || rm -f "$DIR/report.json"
bash "$WINSH" cat "BepInEx/LogOutput.log" > "$DIR/LogOutput.log" 2>/dev/null || true
bash "$WINSH" cat "BepInEx/gfmod/runtime.log" > "$DIR/runtime.log" 2>/dev/null || true
echo "== 判据（日志在 ${DIR}）"
IFS=,; MODLIST="${IDS[*]}"; unset IFS
python3 "$HERE/check_log.py" --dir "$DIR" --mods "$MODLIST"
