"""技能手的 Unity 构建描述（`<名字>_build.json`，给 GFModHeroHandBuild）：脚本版（arms_blender.py）与外部来源（arms_external.py）共用。

模板（作者只改 take 名、渲染器 / 网格名、材质与贴图）：
  python3 arms_build.py template <技能手参考目录> -o <输出.json> [--career 540] [--texture <贴图文件名>] [--emission <自发光贴图>] [--bundle pugilist_ext_arms]
外部来源的包名缺省 pugilist_ext_arms（与入库的脚本版 pugilist_arms 区分：两个包可以同时存在，model.json 里后登记的 optional 包覆盖前面的）。
技能手参考目录 = `gfmod export hand 101 -o <目录>` 的产物（只用到 skeleton.json 的模型号）。

材质两类（modkit/docs/hero_from_scratch.md 第 7 节）：手臂用游戏的角色 shader（替身，游戏里换回真 shader），
拳套用 mod 自带的 shader GFMod/example_brawler/GauntletPulse（tools/shaders/GauntletPulse.shader，原样打进包里；
model.json 里注册，gfmod build 时做匹配检查）。两者都接自发光贴图 pugilist_arms_e.png（发光条）。

描述字段见 README_arms.md 的"Unity 构建入口"一节；外部来源另认：
  controller.states[].take  外部 FBX 里这个状态的 take（动作）名；缺省 = 状态名
  renderers[].mesh          外部 FBX 里这块网格的物体名；缺省 = 渲染器名
  materials[].textures      贴图文件：相对描述文件所在目录或绝对路径（构建时拷到 Unity 素材目录，描述里改成文件名）
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PREFAB = "pugilist_hand"
BUNDLE = "pugilist_arms"
EXT_BUNDLE = "pugilist_ext_arms"
MATERIAL = "pugilist_fpp"
TEXTURE = "pugilist_arms_c.png"
EMISSION = "pugilist_arms_e.png"
SHADER = "Lightweight Render Pipeline/M1/Character"
# mod 自带 shader 的示例：拳套的发光条按时间脉动（model.json 的 shaders 注册、materials 指给 pugilist_gauntlet）
GAUNTLET_MATERIAL = "pugilist_gauntlet"
GAUNTLET_SHADER = "GFMod/example_brawler/GauntletPulse"
GAUNTLET_SHADER_FILE = "GauntletPulse.shader"
SHADER_DIR = os.path.join(HERE, "shaders")


def states(career=540):
    """16 个状态的描述（名字 / take / 循环 / 下一状态 / 设计时长 / 渲染开关），来自 arms_anim.STATES。"""
    import arms_anim as A
    return A.build_description(career)


def materials(texture=TEXTURE, emission=None, pulse=False):
    """材质表：手臂（游戏角色 shader）；pulse 时另加拳套的 mod shader 材质。emission 给了才接 _EmissionMap（只接存在的贴图）。"""
    tex = {"_MainTex": texture}
    if emission:
        tex["_EmissionMap"] = emission
    arm = {"name": MATERIAL, "shader": SHADER, "textures": dict(tex),
           "colors": {"_Color": [1, 1, 1, 1], **({"_EmissionColor": [1.0, 1.0, 1.0, 1]} if emission else {})}}
    out = [arm]
    if pulse:
        out.append({"name": GAUNTLET_MATERIAL, "shader": GAUNTLET_SHADER, "textures": dict(tex),
                    "colors": {"_Color": [1, 1, 1, 1], "_EmissionColor": [1.0, 1.0, 1.0, 1]},
                    "floats": {"_PulseSpeed": 2.2, "_PulseMin": 0.35, "_PulseMax": 2.2}})
    return out


def material_list(desc):
    """描述里的材质（materials[]，旧描述的单个 material 也认）。"""
    if "materials" in desc:
        return desc["materials"]
    return [desc["material"]] if desc.get("material") else []


def make_build(career, ref_model, state_list=None, texture=TEXTURE, gauntlet=None, bundle=BUNDLE, emission=None, pulse=False):
    """完整的构建描述。ref_model = skeleton.json 的 model（原版技能手的模型号，渲染器按它的 hero_fpp_<N>_A_L/R 照抄骨序）。
    pulse：拳套用 mod 自带的 GauntletPulse shader（脚本版用；外部来源的模板不带）。"""
    import arms_anim as A
    gauntlet = gauntlet or A.GAUNTLET
    hand_like = {"L": "hero_fpp_%s_A_L" % ref_model, "R": "hero_fpp_%s_A_R" % ref_model}
    mats = materials(texture, emission, pulse)
    gauntlet_r = {"name": gauntlet, "bones_like": hand_like["R"], "enabled": False}
    if pulse:
        gauntlet_r["material"] = GAUNTLET_MATERIAL
    doc = {
        "format": 1, "prefab": PREFAB, "bundle": bundle, "career": career, "fps": A.FPS,
        "fbx": bundle + ".fbx", "skeleton": "skeleton.json", "layer": 8,
        "renderers": [
            {"name": "hero_fpp_%d_A_L" % career, "bones_like": hand_like["L"], "enabled": True},
            {"name": "hero_fpp_%d_A_R" % career, "bones_like": hand_like["R"], "enabled": True},
            gauntlet_r,
        ],
        "materials": mats,
        "material_ctrl": {"OutLineInfluence": 20.0, "DefaultAlpha": 1.0},
        "skill_hand": {"SimLineStart": "SimLineStart", "SimLineMid": "SimLineMid",
                       "ThrowLineStart": "SimLineStart", "ThrowLineMid": "SimLineMid"},
        "controller": {"default": "Hidden", "transition": 0.06, "triggers": True,
                       "states": state_list if state_list is not None else states(career)},
    }
    if pulse:
        doc["shader_sources"] = [GAUNTLET_SHADER_FILE]
    return doc


def main(argv):
    if len(argv) < 2 or argv[0] != "template":
        print(__doc__)
        return 2
    ref = argv[1]
    bundle = argv[argv.index("--bundle") + 1] if "--bundle" in argv else EXT_BUNDLE
    out = argv[argv.index("-o") + 1] if "-o" in argv else os.path.join(os.getcwd(), bundle + "_build.json")
    career = int(argv[argv.index("--career") + 1]) if "--career" in argv else 540
    texture = argv[argv.index("--texture") + 1] if "--texture" in argv else TEXTURE
    emission = argv[argv.index("--emission") + 1] if "--emission" in argv else None
    with open(os.path.join(ref, "skeleton.json"), encoding="utf-8") as f:
        model = json.load(f)["model"]
    doc = make_build(career, model, texture=texture, bundle=bundle, emission=emission)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print("构建描述模板 -> %s（改 controller.states[].take 对上 FBX 的动作名、renderers[].mesh 对上网格物体名、materials[].textures 换成自己的贴图）" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
