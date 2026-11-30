# 示例：局内强化「秘纹」——演示 mod 自定义界面（gfmod.ui）与 @passive 配合。全部名称、图标、文案为原创。
#   * 每清完 ROOMS_PER_PICK 个房间，给这名玩家弹出"三选一"卡片界面（模态，必须选；可重抽 REROLLS_PER_PICK 次）；
#   * 秘纹分三档稀有度（铜 / 银 / 金：卡片边框颜色与角标不同），出现权重与"第几次抉择起才出"可在下面的 RARITY 里配；
#   * 每道秘纹是一个 @passive（属性、触发效果、与武器换弹 / 技能命中 / 弱点命中联动）；可叠的秘纹再选一次升一级（gfmod.grant 改等级）；
#   * 已获得的秘纹在屏幕左侧以小图标常驻（HUD，不拦鼠标），鼠标可见时悬停显示说明；
#   * 联机：每个玩家的英雄各自收到"清房间"、各自弹自己的界面、各自选择（点击经原版 C2S 包回到主机的逻辑层，逻辑层按发包玩家核对）。
# 秘纹记在"这一局 + 这名玩家"上（换关时英雄对象会重建：建英雄时重新授予）。见 modkit/docs/mod_ui.md。
import random

from gfmod import A, grant, on, on_game_end, passive, state, ui, wrap

ROOMS_PER_PICK = 2          # 每清几个房间抉择一次
REROLLS_PER_PICK = 1        # 每次抉择可重抽几次（丰饶纹另 +1）
CHOICES = 3                 # 每次给几张卡
DIRECTOR = 18700            # 隐藏的"引导"被动：听清房间、进关卡（授予每个英雄）

RARITY = {
    "common": {"weight": 60, "from_pick": 1, "color": "#9fb4c8", "label": {"SimpleCN": "铜纹", "English": "Bronze"}},
    "rare": {"weight": 30, "from_pick": 1, "color": "#58a6ff", "label": {"SimpleCN": "银纹", "English": "Silver"}},
    "legendary": {"weight": 10, "from_pick": 2, "color": "#ffb84d", "label": {"SimpleCN": "金纹", "English": "Gold"}},
}

# 秘纹表：图标写成字面量（"mod:..."），SDK 构建期核对文件存在并带进产物
BOONS = {
    18701: {"rarity": "common", "max": 3, "icon": "mod:assets/icons/b18701.png",
            "name": {"SimpleCN": "坚甲纹", "English": "Sigil of Plating"},
            "desc": {"SimpleCN": "生命上限 +15（每级）。", "English": "+15 max HP per level."}},
    18702: {"rarity": "common", "max": 3, "icon": "mod:assets/icons/b18702.png",
            "name": {"SimpleCN": "疾风纹", "English": "Sigil of Gales"},
            "desc": {"SimpleCN": "移动速度 +6%（每级）。", "English": "+6% move speed per level."}},
    18703: {"rarity": "common", "max": 3, "icon": "mod:assets/icons/b18703.png",
            "name": {"SimpleCN": "回春纹", "English": "Sigil of Renewal"},
            "desc": {"SimpleCN": "击杀敌人回复 2% / 3% / 4% 生命。", "English": "Kills heal 2% / 3% / 4% HP."}},
    18704: {"rarity": "common", "max": 3, "icon": "mod:assets/icons/b18704.png",
            "name": {"SimpleCN": "坚守纹", "English": "Sigil of Holding"},
            "desc": {"SimpleCN": "受到的伤害 -6%（每级）。", "English": "-6% damage taken per level."}},
    18705: {"rarity": "rare", "max": 2, "icon": "mod:assets/icons/b18705.png",
            "name": {"SimpleCN": "锐锋纹", "English": "Sigil of the Edge"},
            "desc": {"SimpleCN": "造成的伤害 +10%（每级）。", "English": "+10% damage dealt per level."}},
    18706: {"rarity": "rare", "max": 1, "icon": "mod:assets/icons/b18706.png",
            "name": {"SimpleCN": "裂隙纹", "English": "Sigil of Rifts"},
            "desc": {"SimpleCN": "武器命中有 20% 概率给目标 1 层「裂隙」：受到的伤害 +5%，最多 5 层。", "English": "Weapon hits have a 20% chance to apply Rift: +5% damage taken, up to 5 stacks."}},
    18707: {"rarity": "rare", "max": 1, "icon": "mod:assets/icons/b18707.png",
            "name": {"SimpleCN": "回响纹", "English": "Sigil of Echoes"},
            "desc": {"SimpleCN": "换弹完成后 4 秒内造成的伤害 +15%。", "English": "+15% damage for 4s after a reload."}},
    18708: {"rarity": "rare", "max": 1, "icon": "mod:assets/icons/b18708.png",
            "name": {"SimpleCN": "灵护纹", "English": "Sigil of Aegis"},
            "desc": {"SimpleCN": "技能命中敌人时获得 30 点临时护盾（5 秒，每 6 秒最多一次）。", "English": "Skill hits grant a 30 temporary shield for 5s (once per 6s)."}},
    18709: {"rarity": "legendary", "max": 1, "icon": "mod:assets/icons/b18709.png",
            "name": {"SimpleCN": "爆裂纹", "English": "Sigil of Bursting"},
            "desc": {"SimpleCN": "打中弱点有 25% 概率追加 80 点火焰伤害。", "English": "Weak-spot hits have a 25% chance to deal 80 extra fire damage."}},
    18710: {"rarity": "legendary", "max": 1, "icon": "mod:assets/icons/b18710.png",
            "name": {"SimpleCN": "不灭纹", "English": "Sigil of Embers"},
            "desc": {"SimpleCN": "受到致命伤害时免死并回复 30% 生命（每 180 秒一次）。", "English": "Survive a lethal hit and heal 30% HP (once per 180s)."}},
    18711: {"rarity": "legendary", "max": 1, "icon": "mod:assets/icons/b18711.png",
            "name": {"SimpleCN": "猎杀纹", "English": "Sigil of the Hunt"},
            "desc": {"SimpleCN": "击杀精英或首领后 8 秒内移速 +20%、伤害 +20%。", "English": "After killing an elite or boss: +20% move speed and damage for 8s."}},
    18712: {"rarity": "legendary", "max": 1, "icon": "mod:assets/icons/b18712.png",
            "name": {"SimpleCN": "丰饶纹", "English": "Sigil of Plenty"},
            "desc": {"SimpleCN": "生命上限 +15%、伤害 +8%；此后每次抉择多一次重抽。", "English": "+15% max HP, +8% damage; one extra reroll per choice."}},
}

RIFT = 51101
ECHO = 51102
HUNT = 51103


# ---------------------------------------------------------------- 状态
@state(sid=RIFT, name={"SimpleCN": "裂隙", "English": "Rift"}, icon="assets/icons/b18706.png", kind="debuff", duration=5.0, stack="refresh", max_stacks=5)
class Rift:
    attrs = [A.taken(5)]


@state(sid=ECHO, name={"SimpleCN": "回响", "English": "Echo"}, icon="assets/icons/b18707.png", kind="buff", duration=4.0, stack="refresh")
class Echo:
    attrs = [A.dealt(15)]


@state(sid=HUNT, name={"SimpleCN": "猎杀", "English": "Hunt"}, icon="assets/icons/b18711.png", kind="buff", duration=8.0, stack="refresh")
class Hunt:
    attrs = [A.pct("MoveSpeed", 20), A.dealt(20)]


# ---------------------------------------------------------------- 秘纹（被动）
@passive(sid=18701, name={"SimpleCN": "坚甲纹"}, max_level=3)
class Plating:
    attrs = [A.add("HPMax", [1500, 3000, 4500])]        # 内部单位：面板 ×100


@passive(sid=18702, name={"SimpleCN": "疾风纹"}, max_level=3)
class Gales:
    attrs = [A.pct("MoveSpeed", [6, 12, 18])]


@passive(sid=18703, name={"SimpleCN": "回春纹"}, max_level=3)
class Renewal:
    @on("kill")
    def heal(cls, ctx):
        ctx.owner.heal(ratio=0.01 * (1 + ctx.level))


@passive(sid=18704, name={"SimpleCN": "坚守纹"}, max_level=3)
class Holding:
    attrs = [A.taken([-6, -12, -18])]


@passive(sid=18705, name={"SimpleCN": "锐锋纹"}, max_level=2)
class Edge:
    attrs = [A.dealt([10, 20])]


@passive(sid=18706, name={"SimpleCN": "裂隙纹"})
class Rifts:
    @on("weapon_hit", chance=0.2)
    def rift(cls, ctx):
        ctx.add_state(ctx.victim, RIFT, stacks=1)


@passive(sid=18707, name={"SimpleCN": "回响纹"})
class Echoes:
    @on("reload_end")
    def echo(cls, ctx):
        ctx.add_state(ctx.owner, ECHO)


@passive(sid=18708, name={"SimpleCN": "灵护纹"})
class Aegis:
    @on("skill_hit", cooldown=6.0)
    def guard(cls, ctx):
        ctx.overshield(30, 5.0)


@passive(sid=18709, name={"SimpleCN": "爆裂纹"})
class Bursting:
    @on("crit", chance=0.25, cooldown=0.2)
    def burst(cls, ctx):
        ctx.damage(ctx.victim, 80, element="fire")


@passive(sid=18710, name={"SimpleCN": "不灭纹"})
class Embers:
    @on("before_die", cooldown=180.0)
    def survive(cls, ctx):
        ctx.cancel()
        ctx.owner.heal(ratio=0.30)


@passive(sid=18711, name={"SimpleCN": "猎杀纹"})
class TheHunt:
    @on("kill", when=lambda ctx: ctx.victim is not None and (ctx.victim.is_elite or ctx.victim.is_boss))
    def hunt(cls, ctx):
        ctx.add_state(ctx.owner, HUNT)


@passive(sid=18712, name={"SimpleCN": "丰饶纹"})
class Plenty:
    attrs = [A.pct("HPMax", 15), A.dealt(8)]


# ---------------------------------------------------------------- 每名玩家的进度
g_Players = {}               # (局号, 玩家号) -> {"boons": {号: 等级}, "rooms": n, "picks": n, "pending": n, "hand": [号], "rerolls": n}
g_Rand = random.Random()


def _key(hero):
    hero = getattr(hero, "raw", hero)
    return (getattr(getattr(hero, "m_Game", None), "m_ID", 0), getattr(hero, "m_PlayerID", getattr(hero, "m_ID", 0)))


def progress(hero):
    return g_Players.setdefault(_key(hero), {"boons": {}, "rooms": 0, "picks": 0, "pending": 0, "hand": [], "rerolls": 0})


@on_game_end
def _forget(game_id):
    for k in [k for k in g_Players if k[0] == game_id]:
        del g_Players[k]


def roll(st, exclude=()):
    """按稀有度权重抽 CHOICES 张不重复的卡（满级的不出；金纹从第 2 次抉择起才出）。"""
    pool = [sid for sid, b in sorted(BOONS.items())
            if st["boons"].get(sid, 0) < b["max"] and sid not in exclude and st["picks"] + 1 >= RARITY[b["rarity"]]["from_pick"]]
    hand = []
    while pool and len(hand) < CHOICES:
        weights = [RARITY[BOONS[s]["rarity"]]["weight"] for s in pool]
        pick = g_Rand.choices(pool, weights)[0]
        hand.append(pick)
        pool.remove(pick)
    return hand


def _card(st, sid):
    b = BOONS[sid]
    r = RARITY[b["rarity"]]
    nxt = st["boons"].get(sid, 0) + 1
    badge = dict((lang, r["label"][lang] + ("  Lv.%d" % nxt if b["max"] > 1 else "")) for lang in r["label"])
    return {"sid": sid, "name": b["name"], "desc": b["desc"], "icon": b["icon"], "color": r["color"], "badge": badge}


def _pick_data(st):
    n = st["rerolls"]
    return {"cards": [_card(st, s) for s in st["hand"]],
            "subtitle": {"SimpleCN": "第 %d 次抉择 · 选一道秘纹" % (st["picks"] + 1), "English": "Choice %d - pick one sigil" % (st["picks"] + 1)},
            "reroll_text": {"SimpleCN": "重抽（剩 %d 次）" % n, "English": "Reroll (%d left)" % n},
            "can_reroll": n > 0}


def offer(hero):
    st = progress(hero)
    if ui.is_open(hero, Pick):
        st["pending"] += 1                 # 正在选：排队，选完再来一次
        return
    if not st["hand"]:                      # 上一次没选完就关掉的那手牌（见 Pick.on_close）原样再发：剩余重抽次数也照旧，关掉不等于白送一次重抽
        st["hand"] = roll(st)
        if not st["hand"]:
            return                          # 全部满级
        st["rerolls"] = REROLLS_PER_PICK + (1 if st["boons"].get(18712) else 0)
    ui.open(hero, Pick, _pick_data(st))


def hud_data(st):
    out = []
    for sid, lv in sorted(st["boons"].items()):
        b = BOONS[sid]
        tip = dict((lang, "<b>%s</b>%s\n%s" % (b["name"][lang], (" Lv.%d" % lv) if b["max"] > 1 else "", b["desc"][lang])) for lang in b["name"])
        out.append({"icon": b["icon"], "color": RARITY[b["rarity"]]["color"], "lv": str(lv) if b["max"] > 1 else "", "tip": tip})
    return {"boons": out}


def refresh_hud(hero):
    st = progress(hero)
    if st["boons"]:
        ui.open(hero, Hud, hud_data(st))


# ---------------------------------------------------------------- 界面
# esc_close=False：玩家必须在界面里选。卡死的兜底在平台：回调出错时缺省关掉界面（on_error="close"），玩家也能按住 Esc 强制关闭；
# 两种情况都走 on_close，这一次抉择欠着、下一个房间清完原样再发（见 on_close）。
@ui.screen(id="pick", esc_close=False)
class Pick:
    defaults = {"title": {"SimpleCN": "秘纹抉择", "English": "Sigil Choice"}}
    layout = ui.window(title="{title}", size=[1320, 740], close_button=False, children=[
        ui.text(text="{subtitle}", anchor="top", size=[0, 40], font_size=26, color="dim", align="center"),
        ui.row(id="cards", anchor="center", pos=[0, 6], size=[0, 480], spacing=40, justify="center", children=[
            ui.repeat(items="cards", template=ui.card(title="{name}", desc="{desc}", icon="{icon}", badge="{badge}", color="{color}",
                                                      size=[360, 460], on_click="choose")),
        ]),
        ui.button(id="reroll", text="{reroll_text}", enabled="{can_reroll}", on_click="reroll", anchor="bottom", size=[300, 64]),
    ])

    def choose(cls, ev):
        st = progress(ev.player)
        sid = (ev.item or {}).get("sid")
        if sid not in st["hand"]:                  # 逻辑层权威：只认这次发出去的牌
            return
        level = st["boons"].get(sid, 0) + 1
        # 先生效再记账：grant 抛异常时什么都没记、手牌还在，平台关掉界面并回调 on_close("logic-error")，这次抉择留到下个房间再发（不吞）；
        # grant 是"设成这一级"（已有则改等级），重发后再选同一张也只是同一级，不会多给（不白给）
        grant(ev.player, sid, level=level)
        st["boons"][sid] = level
        st["picks"] += 1
        st["hand"] = []
        ev.close()
        refresh_hud(ev.player)
        if st["pending"] > 0:
            st["pending"] -= 1
            offer(ev.player)

    def reroll(cls, ev):
        st = progress(ev.player)
        if st["rerolls"] <= 0:
            return
        st["rerolls"] -= 1
        st["hand"] = roll(st, exclude=st["hand"]) or st["hand"]
        ev.update(_pick_data(st))

    @classmethod
    def on_close(cls, ev):
        # 没选就关掉了（esc_close=False、没有关闭钮，所以只会是这几种）：死亡 "death"、玩家按住 Esc 强制关闭 "force"、
        # 回调出错 "logic-error"（平台 on_error="close"）、客户端出错 "error"。手牌还在 = 这次抉择没记账：欠着（pending + 1），
        # 下一个房间清完把同一手牌原样再发（offer 复用 hand 与剩余重抽次数）。已经选过的（choose 里清空了 hand）不会走到这里。
        st = progress(ev.player)
        if st["hand"]:
            st["pending"] += 1


@ui.screen(id="hud", modal=False, close_on_death=False)
class Hud:
    layout = ui.column(anchor="left", pos=[18, 60], size=[64, 720], spacing=8, justify="start", align="start", children=[
        ui.repeat(items="boons", template=ui.icon(src="{icon}", badge="{lv}", tooltip="{tip}", frame="game:img_itemframe_2px",
                                                   color="{color}", size=[56, 56])),
    ])


# ---------------------------------------------------------------- 引导：听清房间，进关卡时显示 HUD
@passive(sid=DIRECTOR, name={"SimpleCN": "秘纹引导"}, active_while_dead=True)
class Director:
    @on("room_cleared")
    def room(cls, ctx):
        st = progress(ctx.owner)
        st["rooms"] += 1
        if st["rooms"] % ROOMS_PER_PICK == 0:
            offer(ctx.owner.raw)
        elif st["pending"] > 0:                   # 上次死亡打断的抉择
            st["pending"] -= 1
            offer(ctx.owner.raw)

    @on("enter_level")
    def enter(cls, ctx):
        refresh_hud(ctx.owner.raw)               # 客户端加载完地图后才发：英雄对象已在客户端


# 建英雄时（开局、换关重建）授予引导被动，并把这一局已选的秘纹按等级重新授予。
@wrap("cl_hero", "CBaseHero.InitHero")
def grant_to_every_hero(orig, hero, *args, **kwargs):
    ret = orig(hero, *args, **kwargs)
    try:
        grant(hero, DIRECTOR)
        for sid, level in sorted(progress(hero)["boons"].items()):
            grant(hero, sid, level=level)
    except ValueError:          # 这一轮 mod 没有生效（被动没登记）：英雄照常建好
        pass
    return ret
