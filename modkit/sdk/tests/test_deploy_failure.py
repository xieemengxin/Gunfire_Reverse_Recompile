"""DLL 已经生成、运行时打包随后失败时，不许停游戏或部署半成品。"""
from pathlib import Path
import subprocess


def test_failed_loader_stops_before_kill(tmp_path):
    script = Path(__file__).resolve().parents[2] / 'skills/gfmod-workflow/scripts/deploy.sh'
    for d in ('sdk','loader','dev','game/BepInEx','mod'):
        (tmp_path/d).mkdir(parents=True)
    (tmp_path/'mod/mod.json').write_text('{"id":"sample"}', encoding='utf-8')
    for name, code in {
        'sdk/gfmod':'exit 0',
        'loader/build.sh':'cd "$(dirname "$0")"; mkdir -p out/plugins/GFMod.Loader; touch out/plugins/GFMod.Loader/GFMod.Loader.dll; exit 17',
        'dev/win.sh':'touch "$(dirname "$0")/touched"; exit 0',
    }.items():
        f=tmp_path/name; f.write_text('#!/bin/bash\n'+code+'\n', encoding='utf-8'); f.chmod(0o755)
    p=subprocess.run([str(script),'--modkit',str(tmp_path),'--game',str(tmp_path/'game'),'--loader',str(tmp_path/'mod')],capture_output=True)
    assert p.returncode == 3
    assert not (tmp_path/'dev/touched').exists()
