#!/bin/bash
# 把宿主验证需要的东西放到 Windows 测试机的 G:\gfmod_build\recompiler_lib\（经挂载盘）。只动这个目录。
# 用法：hosttest/stage.sh [挂载点，缺省 /Volumes/192.168.100.249/gfmod_build/recompiler_lib]
set -euo pipefail
cd "$(dirname "$0")"
W="${1:-/Volumes/192.168.100.249/gfmod_build/recompiler_lib}"
SDK="$(cd ../../sdk && pwd)"
mkdir -p "$W/hostsrc" "$W/cases"
(cd "$SDK" && python3 -m gfmod_sdk.devtools --stage "$W")          # python36.dll、vcruntime140.dll、pylib/（最小标准库）
rm -rf "$W/lib" && mv "$W/pylib" "$W/lib"                          # run.bat 里叫 lib
cp ../Recompiler.cs Host.cs "$W/hostsrc/"
cp cases/*.py "$W/cases/"
cp run.bat "$W/run.bat"
echo "已放好。运行： ssh -o BatchMode=yes CFT-Win 'G:\\gfmod_build\\recompiler_lib\\run.bat'"
echo "然后： python3 compare.py $W/out   （无控制台进程的结果在 outgui/）"
