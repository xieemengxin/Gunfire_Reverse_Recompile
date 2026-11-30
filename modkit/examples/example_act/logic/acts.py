from gfmod import act

# 自定义幕"试炼之幕"：after=0 排在原版第 1 幕之前（原版各幕全部顺延，这一局多打这一幕，其余各幕与原版一致：能打到第几幕仍看玩家的解锁进度）——新开一局就在这一幕，便于测试；
# 想放在原版第 1 幕之后就写 after=1；"end" = 这名玩家能打到的最后一幕之后。after=k 时缺省要原版第 k 幕已解锁才进（require_unlocked=True），见 gfmod-level。
# 开局的准备关就是这一幕的 hall（这里沿用原版第一幕的 1100001，开局流程与原版相同）。
# 两个战斗关序：第 1 个只有 example_stage 的试炼房间（8100102，mod 地图），第 2 个是原版第一幕的 1101177 / 1101178 二选一；
# 大厅沿用原版第一幕的准备关 1100001，Boss 沿用原版第一幕的 Boss 关 1101009。
# like=1：所有按层的配置（怪物强度成长、精英数量、NPC 出现、奖励……）沿用原版第 1 幕；grade_offset=0 即与原版第 1 幕同强度（要更强写正数）。
# 依赖 example_stage（试炼房间关在那边声明）。
act(id="trial", after=0, like=1,
    hall=1100001,
    slots=[[8100102], [1101177, 1101178]],
    boss=1101009,
    name={"SimpleCN": "试炼之幕", "English": "Trial Act"},
    grade_offset=0)
