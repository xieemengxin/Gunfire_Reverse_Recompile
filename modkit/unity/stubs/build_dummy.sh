#!/usr/bin/env bash
# 从游戏的 GameAssembly.dll + BepInEx 缓存的 global-metadata.dat 生成 dummy 程序集与类型 JSON。
# 产物在 modkit/dev/build/stubs/work/：dump/dump.cs、dump/DummyDll/、types_all.json
# 之后：python3 gen_stubs.py  ->  modkit/dev/build/stubs/out/*.cs
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BUILD="$HERE/../../dev/build/stubs"
GAME="${GAME_DIR:-/Volumes/192.168.100.249/SteamLibrary/steamapps/common/Gunfire Reborn}"
WORK="$BUILD/work"; TOOLS="$BUILD/tools"
mkdir -p "$WORK" "$TOOLS"

if [ ! -f "$TOOLS/il2cppdumper/Il2CppDumper.dll" ]; then   # Perfare/Il2CppDumper v6.7.46（net7 版，需要 DOTNET_ROLL_FORWARD=Major）
  curl -sL -o "$TOOLS/d.zip" https://github.com/Perfare/Il2CppDumper/releases/download/v6.7.46/Il2CppDumper-net7-v6.7.46.zip
  mkdir -p "$TOOLS/il2cppdumper" && unzip -oq "$TOOLS/d.zip" -d "$TOOLS/il2cppdumper" && rm "$TOOLS/d.zip"
  python3 - "$TOOLS/il2cppdumper/config.json" <<'P'
import sys, re
p = sys.argv[1]; s = open(p).read().replace('"RequireAnyKey": true', '"RequireAnyKey": false'); open(p, "w").write(s)
P
fi
[ -f "$WORK/GameAssembly.dll" ] || cp "$GAME/GameAssembly.dll" "$WORK/"          # 网络盘上 122MB，先拷到本地
[ -f "$WORK/global-metadata.dat" ] || cp "$GAME/BepInEx/cache/global-metadata.dat" "$WORK/"
mkdir -p "$WORK/dump"
DOTNET_ROLL_FORWARD=Major dotnet "$TOOLS/il2cppdumper/Il2CppDumper.dll" "$WORK/GameAssembly.dll" "$WORK/global-metadata.dat" "$WORK/dump" </dev/null
dotnet build "$HERE/typedump" -c Release -o "$WORK/typedump-bin" >/dev/null
rm -rf "$HERE/typedump/obj" "$HERE/typedump/bin"
dotnet "$WORK/typedump-bin/typedump.dll" "$WORK/dump/DummyDll" "$WORK/types_all.json" --all
