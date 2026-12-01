"""怪物 model.json 的 body / client 两段：作者自己给自己模型号（SID + 10000）的体型、死亡方式等，不再整份照抄 motion。权威定义在这里
（spec_export 导出到 platform_spec.json 的 monster_model 节 -> 加载器 Spec.MonsterModel；加载器扫描时按同一份值域再校验）。

body —— 逻辑层 cl_modeldefine.g_ModelDefine[模型号]（CL cl_modeldefine.py:6），其中三项客户端 modeldata 行也用同一个数：
  physx            [半径, 高]（米）     逻辑层 Physx：服务器碰撞胶囊与技能命中判定（cl_warrior.py:245）；客户端 ModelRadius / ModelHight
  navmesh          [半径, 高]           逻辑层 NavMesh：寻路代理；半径不超过 g_MaxNavMeshRadius = 5.0（cl_modeldefine.py:666，场景按它建导航，cl_scene/mobject.py:191）
  jump             [速度, 高度, [起跳缓冲, 落地缓冲, 上升]]   逻辑层 Jump（三个时间是 0.01 秒，crowdctrl.py:573-576）；客户端 JumpInfo[0]
                                                               的 JumpPrepareTime / JumpDownTime / JumpUpTime
  thump            [秒, 最远距离]       逻辑层 Thump：重击推移（两项都非 0 才推，cl_monster/mobject.py:436-447）
  dodge            [前, 中, 后]         逻辑层 Dodge：躲避三段时长（cl_monster/mobject.py:92）
  fixed_top_height 数                   逻辑层 FixedTopHeight（头顶高度，cl_world.py:436）；客户端 FixedTopHight
  两层同值的依据：本地导出的 modeldata 191 行怪物，ModelRadius / ModelHight = Physx、FixedTopHight = FixedTopHeight、JumpInfo[0] = Jump 的三个时间，逐行全等。
  所以作者只写一处（body），平台同时写两层，没写的键照抄 motion。

client —— 只写客户端 modeldata 自己那一行（键 = 自己的模型号，不碰原版行）：
  die_type         0 / 1 / 2            DieInfo[0].DieType：0 死亡动作 + 溶解、1 布娃娃（DeadModelFile）、2 碎块（DeadModelFile）（Monster_Die_Type..cctor 0x181100af0）
  delay_die        整数                 DieInfo[0].DelayDie（原表的数，单位没核实；原版 0–883）
  delay_destroy    整数                 DieInfo[0].DelayDestory（0.01 秒：OCRagdollPlayAni.CreateRagdoll 0x181909030 乘 0.01 作销毁计时；原版 0–1000）
  model_metal      名字                 ModelMetal：命中材质（命中特效 / 声音）；只收原版怪物行里出现过的值
  disappear_effect_pos  节点名          DisappearEffectPos：死亡消散特效挂点（缺省 Bip001 Pelvis，找不到退 Body，再找不到跳过；OCRagdollBase.AddDisappearEffect 0x181903be0）
  ragdoll          false                RagdollModelFile / UnbalanceRagdollModelFile 写空串：CreateNoColRagdoll 遇空直接返回（0x181904170），
                                        不再要求本体有 Bip001 Head，也不会在斩杀 / 失衡时冒出原版怪的布娃娃
没写的键照抄 motion 的行。出生 / 行走 / 消散特效号与本体音效这次不开放（特效号离线核对不了是否存在，BornView 0x1807fd970 对 > 0 的号直接取路径实例化）。

从零的模型（model.json 不写 motion）：不借任何原版怪物的模型（调研 research/monster_custom_model.md 第 7 节第 2 阶段）。
  * 预制体按角色（ROLES）从作者资源包交出，bundle.prefabs 的键是角色名；路径是 mod 自己模型号的 SCRATCH_ROOT/<模型号>/<模型号><后缀>
    （加载器 MonsterAssets 经 ModResources 的资源入口交出，不载入任何原版模板预制体）。client.json 里这张表写成 bundle.roles（与写了 motion 时
    "模板预制体名 -> 包里的名字"的 bundle.prefabs 分开，功能表据它认出要 0.9.0 的加载器）。
  * 逻辑层 g_ModelDefine[自己的模型号] 整项由 body 生成（不深拷贝原版项），所以 body 六个键都必填（SCRATCH_BODY_REQUIRED）：
    原版 655 项全有这六个键（cl_modeldefine.py:6），GetModelDefine 取不到返回 None（:668-673），多数调用方直接解包。
  * 客户端 modeldata 自己那一行由声明生成（不克隆原版行）：半径 / 高 / 头顶高度 / 跳跃时间取 body，DieInfo[0] 取 client（SCRATCH_CLIENT_REQUIRED：
    InitRagdollCom 0x18137c720 按 DieType 选死亡组件；OCRagdollPlayAni.CreateRagdoll 0x181909030 用 DelayDestory × 0.01 秒定销毁计时），
    命中材质没写是 ""（原版 14 行怪物就是空）；本体音效、出生 / 行走 / 消散特效一律置空（加载器 MonsterModelSpec.ScratchRow，依据在那里）。
  * client 里不适用的键（SCRATCH_CLIENT_FORBIDDEN）：ragdoll（斩杀 / 失衡布娃娃由有没有 slay / unbalance 角色决定，没有就是空串）、
    disappear_effect_pos（消散特效号置 0 时 AddDisappearEffect 0x181903e04 直接返回，挂点不起作用）。
  * 死亡方式 1 / 2 实例化 DeadModelFile（OCRagdollNormal.AddRagdoll 0x181907bb0、OCRagdollBreak.CreateBrokenRagdoll 0x181906030），从零写法必须给 dead 角色
    （空路径会走 ObjectPoolManager.CreateGameObjectByPrefab_PR("")，原版 7 行死亡方式 1 的怪物这样配，但空路径在资源入口的行为没核实）。
  * 逻辑层的种类号不在这里：它就是怪物自己的 sid，按档位的种类规则与破绽见 monsterkind.py（monster_from_scratch.md「档位、种类规则与破绽」）。
"""
from collections import OrderedDict

BODY_KEYS = ("physx", "navmesh", "jump", "thump", "dodge", "fixed_top_height")
CLIENT_KEYS = ("die_type", "delay_die", "delay_destroy", "model_metal", "disappear_effect_pos", "ragdoll")

# 值域（闭区间）。上限按原版 655 个模型定义 / 191 行怪物 modeldata 的最大值留余量；navmesh 半径的上限是游戏的 g_MaxNavMeshRadius
LIMITS = OrderedDict([
    ("physx_radius", (0.05, 20.0)),
    ("physx_height", (0.1, 50.0)),
    ("navmesh_radius", (0.05, 5.0)),
    ("navmesh_height", (0.1, 50.0)),
    ("jump_speed", (0.1, 50.0)),
    ("jump_height", (0.0, 10.0)),
    ("frames", (0.0, 1000.0)),            # jump 的三个时间、dodge 的三段（整数，0.01 秒）
    ("thump_time", (0.0, 10.0)),
    ("thump_distance", (0.0, 20.0)),
    ("fixed_top_height", (0.0, 20.0)),
    ("die_delay", (0.0, 10000.0)),        # delay_die / delay_destroy（整数）
])
DIE_TYPES = (0, 1, 2)
MODEL_METALS = ("Flesh", "Flesh_terracotta", "shield", "wall4", "")     # 原版 191 行怪物 modeldata 的 ModelMetal 取值（"" = 不写材质，14 行）
NODE_NAME_MAX = 64

# ---- 从零的模型（不写 motion）----
SCRATCH_ROOT = "Res/Characters/Monsters/Common"     # 与写了 motion 时 mod 模型的路径同一个目录（ModelPaths.Mark：.../Common/50011/50011）；
                                                     # ModelData.PreCreateModelAndEffect 只预载含 "Monsters/Common" 的路径（经 InitPool -> Load，加载器交出）
# 角色 -> 路径后缀（照原版怪物的命名：2101 / 2101_model / 2101_Ragdoll / 2101_Slay_Ragdoll / 2101_Unbalance_Ragdoll）
ROLES = OrderedDict([
    ("body", ""),                        # 本体（NewPlayerObject.CreateModel 0x181379a30）
    ("gallery", "_model"),               # 图鉴（mod 怪物不进图鉴；原版 3 行怪物为空）
    ("dead", "_Ragdoll"),                # 死亡方式 1 的布娃娃 / 2 的碎块
    ("slay", "_Slay_Ragdoll"),           # 斩杀布娃娃（CreateNoColRagdoll 0x181904170，空串直接返回）
    ("unbalance", "_Unbalance_Ragdoll"),  # 失衡布娃娃（同上）
])
# 角色 -> 客户端 modeldata 行的预制体路径字段（没给的角色那一字段写空串；TeamModelFile / HandModelFile / HandSkinModelFile 原版怪物 189 / 191 / 191 行为空，一律空串）
ROLE_FIELDS = OrderedDict([("body", "ModelFile"), ("gallery", "GalleryModelFile"), ("dead", "DeadModelFile"),
                           ("slay", "RagdollModelFile"), ("unbalance", "UnbalanceRagdollModelFile")])
SCRATCH_REQUIRED_ROLES = ("body",)
DEAD_DIE_TYPES = (1, 2)                  # 这两种死亡方式实例化 DeadModelFile：从零写法必须给 dead 角色
SCRATCH_BODY_REQUIRED = BODY_KEYS        # g_ModelDefine 整项由 body 生成：原版 655 项都有这六个键
SCRATCH_CLIENT_REQUIRED = ("die_type", "delay_die", "delay_destroy")
SCRATCH_CLIENT_FORBIDDEN = ("ragdoll", "disappear_effect_pos")
# model.json 里只对"导出原版怪物再改"的模板模型有意义的键：从零模型的贴图 / 网格 / 节点 / 动作都在资源包里
SCRATCH_DOC_FORBIDDEN = ("materials", "textures", "meshes", "mesh_origins", "nodes", "locators")


class ModelSpecError(ValueError):
    pass


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf"))


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _in(where, v, limit, ints=False):
    lo, hi = LIMITS[limit]
    if not (_int(v) if ints else _num(v)) or not lo <= v <= hi:
        raise ModelSpecError("%s 必须是 %g–%g 的%s，实际为 %r" % (where, lo, hi, "整数" if ints else "数", v))
    return int(v) if ints else float(v)


def _pair(where, v, first, second):
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise ModelSpecError("%s 必须是 [%s, %s] 两个数，实际为 %r" % (where, first, second, v))
    return [_in("%s[0]" % where, v[0], first), _in("%s[1]" % where, v[1], second)]


def _frames(where, v):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ModelSpecError("%s 必须是三个整数（0.01 秒），实际为 %r" % (where, v))
    return [_in("%s[%d]" % (where, i), x, "frames", ints=True) for i, x in enumerate(v)]


def load_body(v, where):
    """model.json 的 body -> 规范化的字典（只含写了的键）。"""
    if not isinstance(v, dict) or not v:
        raise ModelSpecError("%s 必须是非空字典（键：%s）" % (where, " / ".join(BODY_KEYS)))
    bad = sorted(set(v) - set(BODY_KEYS), key=str)
    if bad:
        raise ModelSpecError("%s 里有不认识的键: %s（可用：%s）" % (where, ", ".join(map(str, bad)), " / ".join(BODY_KEYS)))
    out = {}
    if "physx" in v:
        out["physx"] = _pair("%s.physx" % where, v["physx"], "physx_radius", "physx_height")
    if "navmesh" in v:
        out["navmesh"] = _pair("%s.navmesh" % where, v["navmesh"], "navmesh_radius", "navmesh_height")
    if "jump" in v:
        j = v["jump"]
        w = "%s.jump" % where
        if not isinstance(j, (list, tuple)) or len(j) != 3:
            raise ModelSpecError("%s 必须是 [速度, 高度, [起跳缓冲, 落地缓冲, 上升]]，实际为 %r" % (w, j))
        out["jump"] = [_in("%s[0]" % w, j[0], "jump_speed"), _in("%s[1]" % w, j[1], "jump_height"), _frames("%s[2]" % w, j[2])]
    if "thump" in v:
        out["thump"] = _pair("%s.thump" % where, v["thump"], "thump_time", "thump_distance")
    if "dodge" in v:
        out["dodge"] = _frames("%s.dodge" % where, v["dodge"])
    if "fixed_top_height" in v:
        out["fixed_top_height"] = _in("%s.fixed_top_height" % where, v["fixed_top_height"], "fixed_top_height")
    return {k: out[k] for k in BODY_KEYS if k in out}


def load_client(v, where):
    """model.json 的 client -> 规范化的字典（只含写了的键）。"""
    if not isinstance(v, dict) or not v:
        raise ModelSpecError("%s 必须是非空字典（键：%s）" % (where, " / ".join(CLIENT_KEYS)))
    bad = sorted(set(v) - set(CLIENT_KEYS), key=str)
    if bad:
        raise ModelSpecError("%s 里有不认识的键: %s（可用：%s）" % (where, ", ".join(map(str, bad)), " / ".join(CLIENT_KEYS)))
    out = {}
    if "die_type" in v:
        if not _int(v["die_type"]) or v["die_type"] not in DIE_TYPES:
            raise ModelSpecError("%s.die_type 必须是 0（死亡动作 + 溶解）/ 1（布娃娃）/ 2（碎块），实际为 %r" % (where, v["die_type"]))
        out["die_type"] = v["die_type"]
    for k in ("delay_die", "delay_destroy"):
        if k in v:
            out[k] = _in("%s.%s" % (where, k), v[k], "die_delay", ints=True)
    if "model_metal" in v:
        if v["model_metal"] not in MODEL_METALS or not isinstance(v["model_metal"], str):
            raise ModelSpecError("%s.model_metal 必须是 %s 之一（原版怪物用过的命中材质），实际为 %r"
                                 % (where, " / ".join(repr(m) for m in MODEL_METALS), v["model_metal"]))
        out["model_metal"] = v["model_metal"]
    if "disappear_effect_pos" in v:
        p = v["disappear_effect_pos"]
        if not isinstance(p, str) or not p or "/" in p or len(p) > NODE_NAME_MAX:
            raise ModelSpecError("%s.disappear_effect_pos 必须是节点名（非空、不含 /、最多 %d 个字符），实际为 %r" % (where, NODE_NAME_MAX, p))
        out["disappear_effect_pos"] = p
    if "ragdoll" in v:
        if v["ragdoll"] is not False:
            raise ModelSpecError("%s.ragdoll 只能写 false（把斩杀 / 失衡布娃娃置空）；要沿用 motion 的就别写，实际为 %r" % (where, v["ragdoll"]))
        out["ragdoll"] = False
    return {k: out[k] for k in CLIENT_KEYS if k in out}


def check_scratch(model, where):
    """从零的模型（没有 motion）：model 是 body / client / bundle 已按各自规则规范化后的 model 项（bundle 还是 model.json 的 prefabs 写法）。
    核对必填与不适用的项，返回 {角色: 资源包里的预制体名}。写了 motion 的模型不走这里（行为不变）。"""
    b = model.get("bundle")
    if not b or not b.get("prefabs"):
        raise ModelSpecError("%s 没写 motion（从零的模型）：必须有 bundle，bundle.prefabs 按角色给预制体（%s；至少 body）"
                             % (where, " / ".join(ROLES)))
    if b.get("animations"):
        raise ModelSpecError("%s 没写 motion（从零的模型）：bundle.animations 是覆盖原版模板的动画片段，从零模型的动作在资源包的 controller 里，去掉它" % where)
    roles = b["prefabs"]
    bad = sorted(k for k in roles if k not in ROLES)
    if bad:
        raise ModelSpecError("%s 没写 motion（从零的模型）：bundle.prefabs 的键是角色名（%s），不认识: %s"
                             % (where, " / ".join(ROLES), ", ".join(bad)))
    body, client = model.get("body") or {}, model.get("client") or {}
    miss = [k for k in SCRATCH_BODY_REQUIRED if k not in body]
    if miss:
        raise ModelSpecError("%s 没写 motion（从零的模型）：逻辑层体型整项由 body 生成，body 缺 %s（六项都要写：%s）"
                             % (where, " / ".join(miss), " / ".join(SCRATCH_BODY_REQUIRED)))
    miss = [k for k in SCRATCH_CLIENT_REQUIRED if k not in client]
    if miss:
        raise ModelSpecError("%s 没写 motion（从零的模型）：client 缺 %s（死亡方式与死亡 / 销毁延时没有原版行可照抄）" % (where, " / ".join(miss)))
    extra = [k for k in SCRATCH_CLIENT_FORBIDDEN if k in client]
    if extra:
        raise ModelSpecError("%s 没写 motion（从零的模型）：client 里的 %s 不适用——斩杀 / 失衡布娃娃由 bundle.prefabs 有没有 slay / unbalance 决定，"
                             "消散特效置空、挂点不起作用" % (where, " / ".join(extra)))
    need = [r for r in SCRATCH_REQUIRED_ROLES if r not in roles]
    if client["die_type"] in DEAD_DIE_TYPES and "dead" not in roles:
        need.append("dead")
    if need:
        raise ModelSpecError("%s 没写 motion（从零的模型）：bundle.prefabs 缺角色 %s（body 是本体；死亡方式 1 / 2 要实例化 dead）"
                             % (where, " / ".join(need)))
    return {k: roles[k] for k in ROLES if k in roles}


def is_scratch(model):
    """client.json 的怪物 model 项是不是从零的：SDK 的产物总写 motion 键，从零的是 null。"""
    return "motion" in model and model["motion"] is None


def prefab_map(model):
    """client.json 的怪物 model 项里资源包交出的预制体：从零的是 {角色: 包里的名字}（bundle.roles），写了 motion 的是 {模板预制体名: 包里的名字}（bundle.prefabs）。"""
    b = model.get("bundle") or {}
    return (b.get("roles") if is_scratch(model) else b.get("prefabs")) or {}


def keeps_ragdoll(model):
    """client.json 的怪物 model 项：斩杀 / 失衡布娃娃非空吗。写了 motion：沿用 motion 的（没写 ragdoll: false）；从零：给了 slay / unbalance 角色。"""
    if is_scratch(model):
        return any(r in prefab_map(model) for r in ("slay", "unbalance"))
    return (model.get("client") or {}).get("ragdoll", True) is not False


def main_prefab(model):
    """本体预制体（ModelFile 的那个）在 prefab_map 里的键：从零的是 body；写了 motion 的是 motion 号（与 gfmod export monster 同一约定：模型目录 <编号>/<编号>）。"""
    return "body" if is_scratch(model) else str(model["motion"])
