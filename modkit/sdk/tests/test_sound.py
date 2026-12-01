"""mod 自带的声音（sound 步骤 path="mod:<相对路径>.wav"，加载器 0.8.0）：规范化（wav / bus / space / volume / pitch 与缺省）、原版写法不变、
WAV 构建期核对（与加载器 WavDecode 同一组样本 data/wav_vectors.json）、产物带上文件与 min_loader、总量上限。"""
import json
import os
import struct
import sys

import pytest

from gfmod_sdk import features
from gfmod_sdk import skillspec as S
from gfmod_sdk import wav
from gfmod_sdk.build import BuildError, build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "data"))
import make_wav_vectors as V  # noqa: E402

VECTORS_PATH = os.path.join(HERE, "data", "wav_vectors.json")


def tone_wav(seconds=0.1, rate=22050, channels=1):
    frames = int(rate * seconds)
    data = struct.pack("<%dh" % (frames * channels), *([1000] * (frames * channels)))
    fmt = struct.pack("<HHIIHH", 1, channels, rate, rate * channels * 2, channels * 2, 16)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def show(steps, events=S.SHOW_EVENTS_SKILL, host="hero", kind="active"):
    return S.check_show("t", {events[0]: steps}, events, host, None, kind)[events[0]]


# ---- 两层同一组样本 ----

def test_vectors_file_is_fresh():
    with open(VECTORS_PATH, encoding="utf-8") as f:
        assert f.read() == V.text(), "wav_vectors.json 落后于 make_wav_vectors.py：运行 python3 modkit/sdk/tests/data/make_wav_vectors.py"


def test_vectors_match_sdk_check():
    with open(VECTORS_PATH, encoding="utf-8") as f:
        doc = json.load(f)
    assert len(doc["vectors"]) >= 20
    for v in doc["vectors"]:
        exp = v["expect"]
        if "error" in exp:
            with pytest.raises(wav.WavError) as e:
                wav.parse(V.bytes_of(v))
            assert e.value.code == exp["error"], v["name"]
            assert str(e.value).startswith(wav.ERRORS[exp["error"]])
        else:
            info = wav.parse(V.bytes_of(v))
            assert {k: info[k] for k in ("channels", "rate", "bits", "float", "frames")} == {k: exp[k] for k in ("channels", "rate", "bits", "float", "frames")}, v["name"]
            assert info["decoded_bytes"] == info["frames"] * info["channels"] * 4
    for p in doc["paths"]:
        assert (S.mod_wav_of("mod:" + p["rel"]) is not None) == p["ok"], p


def test_parse_agrees_with_stdlib_wave(tmp_path):
    import wave
    for channels, rate in ((1, 8000), (2, 44100), (1, 48000)):
        path = tmp_path / ("w%d_%d.wav" % (channels, rate))
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(b"\x01\x00" * channels * 300)
        info = wav.parse(path.read_bytes())
        assert (info["channels"], info["rate"], info["bits"], info["frames"]) == (channels, rate, 16, 300)


# ---- 规范化 ----

def test_mod_sound_normalized_with_defaults():
    st = show([{"do": "sound", "path": "mod:sounds/a.wav", "at": "self"}])[0]
    assert st == {"do": "sound", "at": "self", "delay": 0.0, "wav": "sounds/a.wav", "bus": "skill", "space": "2d", "volume": 1.0, "pitch": [1.0, 1.0]}
    # 英雄技能缺省只有自己听：at=self -> 2d；落点 -> 3d；for=all 时别人也听 -> 3d
    assert show([{"do": "sound", "path": "mod:a.wav"}])[0]["space"] == "3d"
    assert show([{"do": "sound", "path": "mod:a.wav", "at": "self", "for": "all"}])[0]["space"] == "3d"
    # 武器技能：bus weapon，for 缺省 all -> 枪口也是 3d；for=self 在枪口 -> 2d
    w = show([{"do": "sound", "path": "mod:a.wav", "at": "muzzle"}], kind="shoot")[0]
    assert (w["bus"], w["space"]) == ("weapon", "3d")
    assert show([{"do": "sound", "path": "mod:a.wav", "at": "muzzle", "for": "self"}], kind="charge")[0]["space"] == "2d"
    # 怪物技能：bus monster、for 固定 all -> 3d
    m = show([{"do": "sound", "path": "mod:a.wav", "at": "self"}], host="monster")[0]
    assert (m["bus"], m["space"], m["for"]) == ("monster", "3d", "all")
    # 写了就用写的；pitch 一个数 -> [p, p]
    e = show([{"do": "sound", "path": "mod:x/b.wav", "bus": "voice", "space": "2d", "volume": 0.4, "pitch": 1.2, "delay": 0.1}])[0]
    assert (e["bus"], e["space"], e["volume"], e["pitch"], e["delay"]) == ("voice", "2d", 0.4, [1.2, 1.2], 0.1) and "path" not in e
    assert show([{"do": "sound", "path": "mod:a.wav", "pitch": [0.9, 1.1]}])[0]["pitch"] == [0.9, 1.1]


def test_vanilla_sound_steps_unchanged():
    # 原版写法（别名 / Res/）的产物与加了 mod 声音之前逐字相同：键与顺序都不变
    assert show([{"do": "sound"}]) == [{"do": "sound", "at": "end", "path": "sound_explosion", "delay": 0.0}]
    assert show([{"do": "sound", "path": "Res/Sound/x", "for": "all"}]) == [{"do": "sound", "for": "all", "path": "Res/Sound/x", "at": "end", "delay": 0.0}]
    assert show([{"do": "sound", "path": "sound_hit"}], host="monster") == [{"do": "sound", "path": "sound_hit", "at": "end", "for": "all", "delay": 0.0}]


@pytest.mark.parametrize("step, words", [
    ({"path": "mod:fx.bundle#boom"}, "暂不支持资源包"),
    ({"path": "mod:../a.wav"}, "mod:<相对路径>.wav"),
    ({"path": "mod:/abs/a.wav"}, "mod:<相对路径>.wav"),
    ({"path": "mod:sounds/a.ogg"}, "mod:<相对路径>.wav"),
    ({"path": "Res/Sound/x", "volume": 0.5}, "只用于 mod 自带的声音"),
    ({"path": "sound_hit", "bus": "skill"}, "只用于 mod 自带的声音"),
    ({"path": "mod:a.wav", "pitch": [1.2, 1.0]}, "最小不能大于最大"),
    ({"path": "mod:a.wav", "pitch": 5}, "超出范围"),
    ({"path": "mod:a.wav", "pitch": [1, 2, 3]}, "[最小, 最大]"),
    ({"path": "mod:a.wav", "volume": 1.5}, "超出范围"),
    ({"path": "mod:a.wav", "bus": "music"}, "bus"),
    ({"path": "mod:a.wav", "space": "4d"}, "space"),
    ({"path": "boom"}, "mod:<相对路径>.wav"),
])
def test_mod_sound_errors(step, words):
    with pytest.raises(S.SpecError) as e:
        show([dict({"do": "sound"}, **step)])
    assert words in str(e.value)


def test_mode_timeline_rejects_mod_sound():
    with pytest.raises(S.SpecError) as e:
        S.check_show("mode m", {"enter": [{"do": "sound", "path": "mod:a.wav"}]}, S.MODE_SHOW_EVENTS)
    assert "形态" in str(e.value)


def test_extract_passes_skill_kind():
    import tempfile
    src = '''from gfmod import node, skill
@skill(sid=9861, kind="shoot", name="x")
class S:
    show = {"start": [{"do": "sound", "path": "mod:sounds/a.wav", "at": "muzzle"}]}
    class R(node.RayCast):
        distance = 20
        show = {"hit": [{"do": "sound", "path": "mod:sounds/a.wav", "at": "end", "for": "self"}]}
'''
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "a.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        decl = read_declarations(p)[0]
    assert decl["show"]["start"][0]["bus"] == "weapon" and decl["show"]["start"][0]["space"] == "3d"
    assert decl["nodes"][0]["show"]["hit"][0]["bus"] == "weapon" and decl["nodes"][0]["show"]["hit"][0]["space"] == "3d"


# ---- 构建 ----

SKILL = '''from gfmod import node, skill
@skill(sid=9081, name="砸地", cooldown=5)
class Slam:
    show = {"start": [{"do": "sound", "path": "mod:%s", "at": "self"}]}
    class Hit(node.DirectPos):
        radius = 3
        show = {"hit": [{"do": "sound", "path": "mod:sounds/boom.wav", "at": "end", "for": "all", "volume": 0.8, "pitch": [0.95, 1.05]}]}
'''


def built(tmp_path, wavs, first="sounds/whoosh.wav", name="b"):
    src = make_mod(tmp_path / ("src_" + name), "snd", {"logic/s.py": SKILL % first})
    for rel, data in wavs.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    out = tmp_path / ("out_" + name)
    build(str(src), str(out), compile_file=fake_compile, hero_check=None, shader_check=None)
    return out / "snd"


def test_build_copies_wavs_and_requires_new_loader(tmp_path):
    good = {"sounds/whoosh.wav": tone_wav(), "sounds/boom.wav": tone_wav(0.3, 44100, 2), "sounds/unused.wav": tone_wav()}
    out = built(tmp_path, good)
    client = json.loads((out / "client.json").read_text(encoding="utf-8"))
    sk = client["skills"][0]
    assert sk["show"]["start"][0] == {"do": "sound", "at": "self", "delay": 0.0, "wav": "sounds/whoosh.wav", "bus": "skill", "space": "2d",
                                      "volume": 1.0, "pitch": [1.0, 1.0]}
    assert sk["nodes"][0]["show"]["hit"][0]["wav"] == "sounds/boom.wav" and sk["nodes"][0]["show"]["hit"][0]["space"] == "3d"
    assert (out / "sounds" / "whoosh.wav").read_bytes() == good["sounds/whoosh.wav"]
    assert (out / "sounds" / "boom.wav").exists() and not (out / "sounds" / "unused.wav").exists()   # 只带引用到的
    meta = json.loads((out / "mod.json").read_text(encoding="utf-8"))
    assert meta["min_loader"] == "0.8.0"
    assert not features.unknown(client)


def test_build_rejects_missing_bad_and_oversized(tmp_path, monkeypatch):
    with pytest.raises(DeclarationError) as e:
        built(tmp_path, {"sounds/whoosh.wav": tone_wav()}, name="missing")
    assert "声音文件不存在" in e.value.message and "sounds/boom.wav" in e.value.message
    with pytest.raises(DeclarationError) as e:
        built(tmp_path, {"sounds/whoosh.wav": tone_wav(rate=96000), "sounds/boom.wav": tone_wav()}, name="rate")
    assert "采样率" in e.value.message and "whoosh.wav" in e.value.message
    with pytest.raises(DeclarationError) as e:
        built(tmp_path, {"sounds/whoosh.wav": b"not a wav", "sounds/boom.wav": tone_wav()}, name="riff")
    assert "RIFF" in e.value.message
    monkeypatch.setattr(S, "WAV_MOD_MAX_MB", 0)
    with pytest.raises(BuildError) as e:
        built(tmp_path, {"sounds/whoosh.wav": tone_wav(), "sounds/boom.wav": tone_wav()}, name="total")
    assert "超过上限" in str(e.value)


def test_build_rejects_symlink_out_of_mod(tmp_path):
    outside = tmp_path / "outside.wav"
    outside.write_bytes(tone_wav())
    src = make_mod(tmp_path / "src", "snd", {"logic/s.py": SKILL % "sounds/link.wav"})
    (src / "sounds").mkdir()
    (src / "sounds" / "boom.wav").write_bytes(tone_wav())
    os.symlink(str(outside), str(src / "sounds" / "link.wav"))
    with pytest.raises(DeclarationError) as e:
        build(str(src), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)
    assert "不能超出mod 目录" in e.value.message


def test_monster_skill_mod_sound(tmp_path):
    src = '''from gfmod import node, skill
@skill(sid=46001, host="monster", name="吼", cooldown=3.0, range=8)
class Roar:
    show = {"start": [{"do": "sound", "path": "mod:sounds/roar.wav", "at": "self"}]}
    class T(node.Timer):
        time = 0.5
'''
    root = make_mod(tmp_path / "src", "msnd", {"logic/m.py": src})
    (root / "sounds").mkdir()
    (root / "sounds" / "roar.wav").write_bytes(tone_wav())
    build(str(root), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)
    client = json.loads((tmp_path / "out" / "msnd" / "client.json").read_text(encoding="utf-8"))
    st = client["skills"][0]["show"]["start"][0]
    assert (st["wav"], st["bus"], st["space"], st["for"]) == ("sounds/roar.wav", "monster", "3d", "all")
    assert (tmp_path / "out" / "msnd" / "sounds" / "roar.wav").exists()

def test_sound_loops_only_for_local_hold(tmp_path):
    text = SKILL.replace('cooldown=5)', 'cooldown=5, hold=True)').replace(
        'show = {"start": [{"do": "sound", "path": "mod:%s", "at": "self"}]}',
        'show = {"hold": [{"do": "sound", "path": "mod:%s", "at": "self", "loop": "hold"}]}')
    src = make_mod(tmp_path / "src", "snd", {"logic/s.py": text % "sounds/charge.wav"})
    (src / "sounds").mkdir()
    for n in ("charge", "boom"):
        (src / "sounds" / (n + ".wav")).write_bytes(tone_wav())
    out = tmp_path / "out"
    build(str(src), str(out), compile_file=fake_compile, hero_check=None, shader_check=None)
    root = out / "snd"
    st = json.loads((root / "client.json").read_text())["skills"][0]["show"]["hold"][0]
    assert (st["loop"], st["space"], st["at"], st["wav"]) == ("hold", "2d", "self", "sounds/charge.wav")
    assert json.loads((root / "mod.json").read_text())["min_loader"] == "0.11.0"
    assert (root / st["wav"]).read_bytes() == tone_wav()


@pytest.mark.parametrize("event,extra", [("start", {}), ("cancel", {}), ("hold", {"at": "end"}), ("hold", {"space": "3d"}), ("hold", {"for": "others"})])
def test_loop_rejects_unowned_or_positioned_sound(event, extra):
    st = dict({"do": "sound", "path": "mod:sounds/charge.wav", "at": "self", "loop": "hold"}, **extra)
    with pytest.raises(S.SpecError, match="loop=hold"):
        S.check_show("test", {event: [st]}, S.SHOW_EVENTS_SKILL)
