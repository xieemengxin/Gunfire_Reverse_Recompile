# 号段总表

号段以 SDK 常量为准（最后一列是常量名）。它们导出到 `sdk/gfmod_sdk/data/platform_spec.json` 的 `ranges` 节，加载器（`Spec.Ranges`）与运行时各处副本都由
`sdk/tests/test_platform_spec.py` 逐项核对；`test_skills.py` 断言这张表与常量一致、`test_platform_spec.py` 断言规格里的每个号段都在表里。`gfmod build` 越界就报错；
与游戏已占用的号冲突时：技能 / 被动 / 状态在构建期查清单，武器 / 英雄 / 怪物在加载期查（`[Error]` + 整套 mod 不启用）。

| 内容 | 声明 | 号段 | 说明 | 常量 |
|---|---|---|---|---|
| 武器 | `@weapon` | 1001–1999 | 客户端按 1001 ≤ id ≤ 1999 判断"是不是武器"，只能用这里的空号（建议 1900–1997） | `build.WEAPON_SID_RANGE` |
| 主动技能 / 武器技能 | `@skill`（含 `kind=`） | 9001–9999 | 与游戏已占用的号互斥：构建期查 `gfmod_sdk/data/game_skill_sids.json` | `build.SKILL_SID_RANGE` |
| 怪物技能 | `@skill(host="monster")` | 46000–49999 | 原版没用到的号段（网络里技能号 2 字节） | `build.MONSTER_SKILL_SID_RANGE` |
| 被动 / 觉醒 / 等级被动 | `@passive` / `@awaken` / `@grade` | 18500–19999 | 三者共用（游戏的被动 perform，网络 2 字节） | `effects.PASSIVE_SID_RANGE` |
| 平台生成的被动 | 不能声明 | 35000–37999 | 运行时给 `@monster(skeleton=)` 的阶段 / 体型生成的被动（`_ai`，按怪物 sid 依次取空号）；原版这一段没有技能号 | `effects.GENERATED_PASSIVE_SID_RANGE` |
| （预留）服务器发起的技能 | `@skill(host="triggered")`，未实现 | 42000–43999 | 原规划的 35000–37999 与上一行冲突，改到原版没有技能号的这一段（原版 40076–44001 整段空） | `skillspec.TRIGGERED_SKILL_SID_MIN / MAX` |
| 状态 | `@state` | 50000–65535 | 游戏用到 45225；构建期查 `game_state_sids.json` | `effects.STATE_SID_RANGE` |
| 英雄 | `@hero` | 500–999 | 逻辑层英雄 SID 网络 2 字节；官方英雄 201–223 | `build.HERO_SID_RANGE` |
| 英雄 Career | `@hero(career=)` | 500–65535 | 缺省 = 英雄 sid；不能与原版（101–150、201）和别的 mod 重复 | `build.HERO_CAREER_RANGE` |
| 英雄模型号 | `@hero(shape=)` | 8000–49999 | 缺省 = sid + 10000 | `build.HERO_SHAPE_RANGE` |
| 怪物 | `@monster` | 40010–49999 | 游戏现有怪物实例 SID 最大 39992；种类号（DataSID）固定 = sid（原版种类号 1019–4000，加载器 0.10.0）；自带模型的模型号固定 = sid + 10000 | `build.MONSTER_SID_RANGE` |
| 关 | `level()` | 8000000–8999999 | 8 开头 7 位：第 2 位 = 幕（layer），百位 = 游戏类型（1 = 歼灭） | `build.LEVEL_ID_RANGE` |
| 地图 | `game_map()` | 8000000–8999999 | 原版地图号首位只有 1、2、9 | `build.MAP_ID_RANGE` |
| 形态 / 资源 / 幕 | `@mode` / `@resource` / `act()` | 字符串 id | mod 内唯一即可（`[a-z][a-z0-9_]*` 一类的短名） | — |

## 查占用与找空号

```bash
python3 modkit/skills/gfmod-workflow/scripts/list_ids.py                         # 扫全部示例：每个号在哪个文件哪一行；重号 / 越界标 !!
python3 modkit/skills/gfmod-workflow/scripts/list_ids.py mymod othermod          # 只扫给出的 mod（多个 mod 一起装时查互相重号）
python3 modkit/skills/gfmod-workflow/scripts/list_ids.py mymod --free skill --count 5   # 找空号（技能 / 被动 / 状态另排除游戏占用）
```

游戏更新后重新生成占用清单（入库，构建期检查用）：`gfmod game-ids --src <反编译目录>/clientlogic`。

## 示例占用（会变，以 `list_ids.py` 的输出为准）

示例 mod 之间不重号，可以同时装：武器 1951、1952；技能 9081–9084、9091、9861–9863；英雄 540；被动 18501–18532、18601–18603、18700–18712；状态 51001、51002、51101–51103；
怪物 40011、40101；怪物技能 46101–46103；关 8100101–8100103、8100111；地图 8000101、8000201；`@patch_weapon` 改原版 1002（不占号）。
