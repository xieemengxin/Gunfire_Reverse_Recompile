"""将个人选定的九段 WAV 装入一份新的拳师源码副本，供 gfmod build（素材不入库）。"""
import argparse
import ast
import json
from pathlib import Path
from pprint import pformat
import shutil


# 左边是试听文件，包内只用中性相对路径。技能时间点由 logic/brawler.py 独自定义。
CUES = {
    "cannon": [("01_开火.wav", "cannon", "weapon")],
    "cannon_hit": [], "punch_hit": [], "uppercut_hit": [],  # 不在自备声音之上再播原版命中声
    "uppercut_start": [("05_上勾拳.wav", "uppercut", "skill")],
    "charge": [("04_蓄力.wav", "charge", "skill")],
    "punch": [("04_出拳.wav", "punch", "skill")],
    "slam_start": [("03_技能启动.wav", "slam_start", "skill")],
    "slam_land": [("03_落地冲击波.wav", "slam_land", "skill")],
    "ultimate_start": [("02_大招启动.wav", "rise", "skill"), ("02_释放语音_毁天灭地.wav", "call", "voice")],
    "ultimate_land": [("02_落地打击.wav", "impact", "skill")],
}


def prepare(wavs, dest):
    source = Path(__file__).resolve().parents[1]
    if dest.resolve().is_relative_to(source):
        raise ValueError("请把副本放在示例源码目录外")
    model = source / "assets" / "pugilist"
    bundles = {model / b["file"] for b in json.loads((model / "model.json").read_text(encoding="utf-8"))["bundles"]}

    def ignore(directory, names):
        return [n for n in names if n in ("__pycache__", "tools") or
                (n.endswith(".bundle") and Path(directory) / n not in bundles)]

    shutil.copytree(source, dest, ignore=ignore)
    sounds = dest / "sounds"
    sounds.mkdir()
    cues = {}
    for key, group in CUES.items():
        cues[key] = []
        for filename, stem, bus in group:
            name = stem + ".wav"
            shutil.copyfile(wavs / filename, sounds / name)
            step = {"do": "sound", "path": "mod:sounds/" + name, "at": "self", "space": "2d", "bus": bus}
            if key == "charge":
                step["loop"] = "hold"
            cues[key].append(step)
    script = dest / "logic" / "brawler.py"
    lines = script.read_text(encoding="utf-8").splitlines(keepends=True)
    table, = (n for n in ast.parse("".join(lines)).body if isinstance(n, ast.Assign)
              and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "AUDIO_CUES")
    if set(ast.literal_eval(table.value)) != set(cues):
        raise ValueError("输入声音与拳师的 AUDIO_CUES 键不一致")
    lines[table.lineno - 1:table.end_lineno] = ["AUDIO_CUES = " + pformat(cues, sort_dicts=False) + "\n"]
    script.write_text("".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wavs", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    prepare(args.wavs, args.dest)
