"""自备音效的拳师必须连起手和命中一起替换，不能在自带 WAV 上叠加游戏原音。"""
import importlib.util
import wave
from collections import Counter
from pathlib import Path

from gfmod_sdk.extract import read_declarations


def test_private_brawler_has_only_local_audio_and_uppercut_whiff(tmp_path):
    path = Path(__file__).resolve().parents[2] / "examples/example_brawler/tools/prepare_audio.py"
    spec = importlib.util.spec_from_file_location("brawler_audio", path)
    profile = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(profile)
    wavs = tmp_path / "wavs"
    wavs.mkdir()
    for group in profile.CUES.values():
        for filename, _, _ in group:
            with wave.open(str(wavs / filename), "wb") as f:
                f.setparams((1, 2, 24000, 0, "NONE", ""))
                f.writeframes(bytes(48))
    dest = tmp_path / "private"
    profile.prepare(wavs, dest)
    sounds = {}
    for skill in read_declarations(str(dest / "logic/brawler.py")):
        if skill["kind"] != "skill":
            continue
        for name, show in [("skill", skill["show"])] + [(n["name"], n["show"]) for n in skill["nodes"]]:
            for event, steps in show.items():
                for step in steps:
                    if step["do"] != "sound":
                        continue
                    assert "wav" in step and "path" not in step
                    assert (dest / step["wav"]).is_file()
                    sounds.setdefault((skill["sid"], name, event), []).append(step)
    upper, = sounds[9083, "Uppercut", "start"]
    assert (upper["wav"], upper["at"], upper["space"]) == ("sounds/uppercut.wav", "self", "2d")
    assert not any(sid == 9083 and event == "hit" for sid, _, event in sounds)
    assert [st["loop"] for st in sounds[9081, "skill", "hold"]] == ["hold"]
    assert Counter(st["wav"] for steps in sounds.values() for st in steps) == {
        "sounds/" + name + ".wav": 1 for name in ("cannon", "charge", "punch", "slam_start", "slam_land", "rise", "call", "impact", "uppercut")
    }
