#!/bin/bash
# 把地图目录同步到装了 Unity 的 Windows 机、跑 GFModMapGen、把两个包取回 maps/temple/client/。
# 约定（开发机）：Windows 机 ssh 主机名 CFT-Win，G 盘共享挂载在 /Volumes/192.168.100.249，Unity 在 G:\Program Files\Unity\Editor\Unity.exe（2018.4.36f1）。
# 其它环境：改下面几个变量，或手工照 modkit/unity/README.md「地图」一节操作。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MODKIT="$(cd "$HERE/../../.." && pwd)"
HOST="${GFMOD_UNITY_HOST:-CFT-Win}"
SMB="${GFMOD_UNITY_SMB:-/Volumes/192.168.100.249/gfmod_unity}"
WIN="${GFMOD_UNITY_WIN:-G:\\gfmod_unity}"
UNITY_EXE="${GFMOD_UNITY_EXE:-G:\\Program Files\\Unity\\Editor\\Unity.exe}"
MAPDIR="$HERE/../maps/temple"
rsync -a --exclude Library --exclude Temp --exclude Logs --exclude obj "$MODKIT/unity/GFModAssets/" "$SMB/GFModAssets/"
mkdir -p "$SMB/maps_in/temple"
rsync -a --delete --exclude client --exclude logic "$MAPDIR/" "$SMB/maps_in/temple/"
ssh -o BatchMode=yes "$HOST" "\"$UNITY_EXE\" -batchmode -nographics -quit -projectPath $WIN\\GFModAssets -executeMethod GFModMapGen.Run -gfmodMapJson $WIN\\maps_in\\temple\\map.json -gfmodMapId 8000201 -gfmodOut $WIN\\out_temple -logFile $WIN\\temple.log" || true
ssh -o BatchMode=yes "$HOST" "type $WIN\\temple.log" | grep -E "GFModMapGen OK|GFModMapGen FAILED|error CS" || { echo "Unity 打包失败，看 $WIN\\temple.log"; exit 1; }
sleep 2
mkdir -p "$MAPDIR/client"
cp "$SMB/out_temple/scene.bundle" "$SMB/out_temple/assets.bundle" "$SMB/out_temple/map_client.json" "$MAPDIR/client/"
ls -la "$MAPDIR/client"
