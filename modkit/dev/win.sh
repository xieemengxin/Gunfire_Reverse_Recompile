#!/bin/bash
# 远程 Windows 游戏机上的部署 / 启动 / 取日志。
#   win.sh deploy <本地目录或文件> <游戏目录内的相对路径>
#   win.sh launch            在交互会话里启动游戏（游戏会自己重启一次）
#   win.sh running           游戏进程是否在
#   win.sh kill              结束游戏进程
#   win.sh log [文件]        打印 BepInEx/LogOutput.log（或游戏目录内的其它文件）
#   win.sh wait <正则> [秒]   等日志里出现某行，超时返回 1
#   win.sh cat <相对路径>     经 ssh 读游戏目录内的文件（不经 SMB 缓存，读刚写出的日志 / 回报用）
#   win.sh exists <相对路径>  经 ssh 看文件是否存在（是：输出 yes、返回 0）
set -euo pipefail

HOST="${GFMOD_SSH_HOST:-CFT-Win}"
SMB="${GFMOD_GAME_SMB:-/Volumes/192.168.100.249/SteamLibrary/steamapps/common/Gunfire Reborn}"
WIN="${GFMOD_GAME_WIN:-G:\\SteamLibrary\\steamapps\\common\\Gunfire Reborn}"
EXE="Gunfire Reborn.exe"
TASK="GFModLaunch"

rsh() { ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST" "chcp 65001 >nul & $1"; }

case "${1:-}" in
  deploy)
    src="$2"; dst="$SMB/$3"
    mkdir -p "$dst"
    if [ -d "$src" ]; then cp -R "$src"/. "$dst"/; else cp "$src" "$dst"/; fi
    echo "deployed -> $dst"
    ;;
  launch)
    rsh "schtasks /create /tn $TASK /tr \"\\\"$WIN\\\\$EXE\\\"\" /sc once /st 00:00 /it /f >nul & schtasks /run /tn $TASK"
    ;;
  running)
    rsh "tasklist /fi \"imagename eq $EXE\" /fo csv /nh" | grep -qi "gunfire" && echo yes || { echo no; exit 1; }
    ;;
  kill)
    # 先正常关闭（发 WM_CLOSE），让 Steam 云同步走完；10 秒后还在才强制结束。
    # 连续强杀会让 Steam 停在"云同步失败"的确认框上，之后的启动都会被它挡住。
    rsh "taskkill /im \"$EXE\" 2>nul" || true
    for _ in 1 2 3 4 5; do
      sleep 2
      rsh "tasklist /fi \"imagename eq $EXE\" /fo csv /nh" | grep -qi "gunfire" || break
    done
    rsh "taskkill /f /im \"$EXE\" 2>nul & schtasks /delete /tn $TASK /f 2>nul" || true
    ;;
  log)
    cat "$SMB/${2:-BepInEx/LogOutput.log}"
    ;;
  wait)
    pat="$2"; limit="${3:-300}"; f="$SMB/${4:-BepInEx/LogOutput.log}"
    for ((i = 0; i < limit; i += 5)); do
      if [ -f "$f" ] && grep -qE "$pat" "$f"; then grep -E "$pat" "$f" | tail -3; exit 0; fi
      sleep 5
    done
    echo "timeout waiting for: $pat" >&2; exit 1
    ;;
  cat)
    rel="${2//\//\\}"
    ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST" "type \"$WIN\\$rel\""
    ;;
  exists)
    rel="${2//\//\\}"
    rsh "if exist \"$WIN\\$rel\" (echo yes) else (echo no)" | tr -d '\r' | grep -q yes && echo yes || { echo no; exit 1; }
    ;;
  *)
    sed -n '2,11p' "$0"; exit 2
    ;;
esac
