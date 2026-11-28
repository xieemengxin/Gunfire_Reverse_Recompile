#!/bin/bash
# 构建探针并打成可直接部署的目录 out/（plugins/GFMod.Probe 与 gfmod/probe_rt）。
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd ../.. && pwd)"
rm -rf out && mkdir -p out/plugins/GFMod.Probe/payloads out/gfmod/probe_rt/probemod/logic work/probemod
dotnet build -c Release -v q -o out/plugins/GFMod.Probe 2>&1 | grep -E " error |rror\(s\)|Elapsed" || true
rm -f out/plugins/GFMod.Probe/*.pdb out/plugins/GFMod.Probe/*.deps.json
python3 "$ROOT/tools/make_exec_payload.py" --src probe_payload.py --dfile gfmod_probe.py --out out/plugins/GFMod.Probe/payloads/00_probe.b64 >/dev/null
# 尺寸测试：带一个大字符串常量的 payload，执行后落一个标记文件
for kb in 16; do
  python3 - "$kb" > work/size_$kb.py <<'PY'
import sys
kb = int(sys.argv[1])
print("import os as _os\n_pad = %r\nopen(_os.path.join(_os.getcwd(), 'BepInEx', 'gfmod', 'size_%d.ok'), 'w').write(str(len(_pad)))" % ('x' * (kb * 1024), kb))
PY
  python3 "$ROOT/tools/make_exec_payload.py" --src work/size_$kb.py --dfile gfmod_size.py --out out/plugins/GFMod.Probe/payloads/1_size_$(printf %05d $kb).b64 >/dev/null
done
python3 "$ROOT/tools/m1logic_compile_custom_pyc.py" --src ../runtime/gfmod/_finder.py --out out/gfmod/probe_rt/gfmod/_finder.pyc --quiet
printf 'def Hello(x):\n    return x * 2\n' > work/probemod/hello.py
python3 "$ROOT/tools/m1logic_compile_custom_pyc.py" --src work/probemod/hello.py --out out/gfmod/probe_rt/probemod/logic/hello.pyc --quiet
find out -type f | sort
