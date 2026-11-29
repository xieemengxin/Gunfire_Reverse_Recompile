from gfmod import act

# 自定义幕"试炼之幕"：插在原版第 1 幕之后（原版第 2、3…幕顺延成第 3、4…幕，"最大层数"也相应加 1，其余各幕的体验与原版一致）。
# 两个战斗关序：第 1 个只有 example_stage 的试炼房间（8100102，mod 地图），第 2 个是原版第一幕的 1101177 / 1101178 二选一；
# 大厅沿用原版第一幕的准备关 1100001，Boss 沿用原版第一幕的 Boss 关 1101009。
# like=1：所有按层的配置（怪物强度成长、精英数量、NPC 出现、奖励……）沿用原版第 1 幕；grade_offset=2 在此基础上怪物等级整体 +2。
# 依赖 example_stage（试炼房间关在那边声明）。
act(id="trial", after=1, like=1,
    hall=1100001,
    slots=[[8100102], [1101177, 1101178]],
    boss=1101009,
    name={"SimpleCN": "试炼之幕", "English": "Trial Act"},
    grade_offset=2)
