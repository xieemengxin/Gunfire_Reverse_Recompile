// 发现 mod、校验、排序、算指纹。纯托管逻辑，不碰游戏类型，可离线测试。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace GFMod.Loader;

public sealed class SkillSlot
{
    public int Skill;
    public string Trigger;   // 为 null 表示沿用原版武器该槽的触发方式（@patch_weapon）
}

/// <summary>mod 新增的武器（@weapon(template=…)，从零生成；模板只给外形行）。</summary>
public sealed class WeaponRow
{
    public int Sid;
    public Dictionary<string, string> Name = new();
    public Dictionary<string, string> Desc = new();
    public int EffectsFrom;   // 命中特效照抄哪把武器的行；0 表示照抄模板的
    public ModelSpec Model;                              // null 表示沿用模板的外形号与外观
    public bool Inscribable;  // 基础武器（初始武器位）声明了可带铭刻：背包界面据此启用三卡版式
    public bool Fundamental;  // template 武器做成基础武器（fundamental=True）：逻辑层类型 / 组件照 1202，客户端行的 CanDoubleHold 跟着置 0
    public int Template;      // 外形模板（原版武器号）：客户端行从它的行克隆，行号是武器自己的
    public SortedDictionary<int, FireSlot> Fire = new();   // template 武器的开火槽（ItemSkillInfo 整个重写）
    public AmmoSpec Ammo;                                  // template 武器的弹匣与换弹；null = 沿用模板的
    public double FlySpeed, FlyDis;                        // template 武器的 BulletFlyInfo（BulletSpeed / AttDis，与逻辑层 stats 同值）
}

/// <summary>template 武器的一个开火槽：ItemSkillInfo[槽] 的 HitSkill / HitSkillType / ContMaxCnt / ContCD / TriggerName。</summary>
public sealed class FireSlot
{
    public int Skill, Burst = 1, ContCD;
    public string Trigger, Name = "";
}

/// <summary>template 武器的 BulletInfo[0]。</summary>
public sealed class AmmoSpec
{
    public int Type, Clip, FillTime, ReloadSkill = 1003, DualReloadSkill = 1004;
}

/// <summary>对一把游戏原有武器的修改（客户端一侧：名称、描述、攻击槽、命中特效）。</summary>
public sealed class PatchRow
{
    public int Sid;
    public Dictionary<string, string> Name;   // null 表示不改
    public Dictionary<string, string> Desc;   // null 表示不改
    public SortedDictionary<int, SkillSlot> Skills = new();
    public int EffectsFrom;                   // 0 表示不改
}

/// <summary>武器 / 怪物自带的模型：动作模板 + 与模板不同的部分。</summary>
public sealed class ModelSpec
{
    public int Motion;                                     // 动作、骨架、持握沿用哪个原版外形号（怪物：原版模型号；0 = 从零的怪物模型，见 Scratch）
    public string Icon;                                    // mod 目录内的 PNG；null 表示沿用模板武器的图标（怪物没有）
    public Dictionary<string, Dictionary<string, ModelTexture>> Materials = new();   // 材质名 -> 贴图槽 -> 贴图
    public Dictionary<string, string> Meshes = new();     // 网格名（或 网格名@预制体名）-> mod 目录内的 .gfmesh
    public Dictionary<string, NodePose> Nodes = new();    // "模板预制体名/节点路径" -> 局部位置/旋转/缩放
    public string Bundle;                                  // mod 目录内的 Unity 2018.4 资源包；null 表示没有
    public Dictionary<string, string> Animations = new(); // 模板里的动画片段名 -> 资源包里的片段名
    public Dictionary<string, string> Prefabs = new();    // 模板预制体名（如 1002、1002_TPP）-> 资源包里的预制体名
    public BundleMaterials BundleMaterials = BundleMaterials.Empty;   // 资源包预制体的材质：目标 shader 与声明（ModMaterials）
    public MonsterBody Body;                               // 怪物：model.json 的 body（自己的体型）；null 表示照抄 motion（MonsterModelSpec）
    public MonsterRowSpec Row;                             // 怪物：model.json 的 client（自己的 modeldata 行）；null 表示照抄 motion
    public Dictionary<string, string> Roles = new();      // 从零的怪物模型：角色（body / gallery / dead / slay / unbalance）-> 资源包里的预制体名（client.json bundle.roles）

    /// <summary>从零的怪物模型（client.json 的 motion 为 null）：不借任何原版模板，预制体按角色从资源包交出（MonsterAssets），modeldata 行由声明生成（MonsterScratch）。</summary>
    public bool Scratch => Motion == 0;
}

public sealed class NodePose
{
    public float[] Position, Rotation, Scale;   // 局部位置 / 旋转四元数 xyzw / 缩放；null 表示不改
}

public sealed class ModelTexture
{
    public string File;                                    // mod 目录内的 PNG
    public bool Srgb = true;
}

/// <summary>新增英雄（客户端一侧，只有从零的一种，docs/hero_from_scratch.md）：herodata / modeldata 等行从无参构造开始填（HeroScratch），不借任何原版英雄的行。</summary>
public sealed class HeroRow
{
    public int Sid;
    public bool Scratch => true;                                                  // 克隆形态（base=）已删除，mod 英雄都是从零的（HeroScratch 仍按它筛选）
    // ---- client.json 由 SDK 填好缺省值 ----
    public int Career;                                                            // 缺省 = SID
    public int Shape;                                                             // 模型号，缺省 = SID + 10000（modeldata 的键）
    public SortedDictionary<string, int> Slots = new(StringComparer.Ordinal);    // herodata.Skill："Career" / "Throw" / ""（冲刺 1310）
    public Dictionary<string, float> BaseAttr = new(StringComparer.Ordinal);     // herodata.BaseAttr：Hp / Shield / ShieldRate / ShieldInterval / MoveSpeed / Armor
    public int Defend = 1;                                                        // herodata.DefendTrend（1 护盾 / 2 护甲 / 0 无）
    public List<int> CareerSkills = new();
    public List<(Dictionary<string, string> Name, Dictionary<string, string> Desc)> Trees = new();   // 觉醒树 1–3 的名字 / 说明（herodata.TalentIconInfo）
    public List<AwakenRow> Grades = new();                                        // 英雄等级被动（@grade，GradeLevel 1–5；mod 英雄始终满级）
    public HeroModelSpec Model;                                                   // 英雄模型目录（kind: hero），null 表示没有
    public Dictionary<string, string> Name = new();
    public Dictionary<string, string> Desc = new();
    public int StartWeapon;                                                       // herodata.StartGun（SDK 缺省填 1202）
    public List<(string Key, int Skill)> ExtraSkills = new();                     // 额外的主动技能：按键（Unity KeyCode 名）-> 技能 SID
    public List<string> Modes = new();                                            // 挂上的形态（@mode id）
    public string DefaultMode;                                                    // 缺省形态（常驻形态，在 Modes 里）；null = 没有
    public SortedDictionary<string, KeyBind> Keys = new(StringComparer.Ordinal);  // 形态外的按键覆盖（可占用原版键；Skill 为 null 表示只吃掉）
}

/// <summary>
///     新增怪物（客户端一侧）：按 SID 的 monsterdata 行，DataSID 写成怪物自己的 sid（种类号 = sid，加载器 0.10.0；不沿用 base / 骨架的原版种类号，MonsterKind）；
///     声明了破绽时另补 monsterflawdata[sid]。骨架写法（@monster(skeleton=原版怪物号)）：克隆骨架怪物的行（不是 base 的），再按 skills / move_speed / tier 改；
///     Prop 深拷贝，原版行不受影响。
/// </summary>
public sealed class MonsterRow
{
    public int Sid;
    public int Base;                       // 0 表示没写（骨架写法可以只写 skeleton）
    public Dictionary<string, string> Name = new();
    public int Shape;                      // 模型号；0 表示沿用 base 行的。声明了 Model 的怪物是 SID + 10000（自己的）
    public ModelSpec Model;                // 自带的模型；null 表示用现有模型（Shape 指向的或 base 的）
    public int? Skeleton;                  // 骨架：克隆哪个原版怪物的 monsterdata 行；null 表示克隆 base 的
    public List<int> Skills;               // monsterdata.SkillLst；null 表示沿用克隆来的
    public int? MoveSpeed;                 // Prop[*].MoveSpeed（与逻辑层 BaseAttr.MoveSpeed 同一单位：原版 255 只怪两边逐个相等）；null 不改
    public string Tier;                    // FightType 的档位：normal / elite / boss（MonsterFlags.ApplyTier）；null 不改（0.10.0 以前的产物读 elite，MonsterKind.ReadTier）
    public int? DataSid;                   // client.json 的 data_sid（0.10.0 起，必须等于 Sid）；旧产物没有。monsterdata 行的 DataSID 一律写 Sid（运行时种类号就是 sid）
    public MonsterFlawRow Flaw;            // 声明了破绽：monsterflawdata[Sid] 与本行的 KillLineUpLimit / ImmuneKill；null 不登记（本行两项写 0）
    public double? Scale;                  // 体型缩放：monsterdata 行没有这一项，客户端只记下（日志），不改表

    /// <summary>克隆哪一行：skeleton 优先，否则 base；都没有为 0。</summary>
    public int Source => Skeleton is int sk && sk > 0 ? sk : Base;

    /// <summary>要不要深拷贝 Prop（要改它，或骨架写法——克隆来的行与原版共享 Prop 字典）。</summary>
    public bool CopyProp => Skeleton != null || MoveSpeed != null;
}

/// <summary>新增关卡（客户端一侧）：levelconfigdata 行，克隆自 Like（0 表示按幕号与游戏类型挑一个原版关）。</summary>
public sealed class LevelRow
{
    public int Id;
    public int Like;
    public int Layer;
    public Dictionary<string, string> Name = new();
}

/// <summary>mod 自带的新地图（客户端一侧）：场景包 data&lt;Id&gt; 与预制体资源包都在 mod 目录里；Like 是克隆各客户端表行用的原版地图号。</summary>
public sealed class MapRow
{
    public int Id;
    public int Like;
    public Dictionary<string, string> Name = new();
    public List<int> Areas = new();
    public string Scene;                   // mod 目录内的场景包（已带 50 字节前缀）
    public string Assets;                  // mod 目录内的资源包（预制体及其依赖）
    public List<string> Prefabs = new();   // 资源包提供的预制体路径（Res/…），资源包里的地址是它们的小写
}

/// <summary>
///     从零写的主动技能（@skill）的客户端一半：节点图（按声明顺序编号）、按键、冷却、蓄力、表现时间线。
///     节点 i 的 m_SID = i、序号 0，节点号 = i &lt;&lt; 8（SkillMath.NodeId），与逻辑层生成的节点类一一对应。
/// </summary>
public sealed class SkillRow
{
    public int Sid;
    public string Key;
    public Dictionary<string, string> Name = new();
    public Dictionary<string, string> Desc = new();
    public string Icon;                          // mod 目录内的 PNG；null 表示画名字的第一个字
    public double Cooldown;                      // 秒（技能栏显示用；真正的冷却由逻辑层下发）
    public bool Hold;                            // 按住蓄力、松开释放
    public double ChargeTime = 1.0;              // 蓄满的秒数
    public int Charges = 1;                      // 充能格数（MaxCover）
    public Dictionary<string, double> Cost = new(StringComparer.Ordinal);   // 花费的资源：id -> 数量（-1 = 要求满、扣到 0）
    public AimSpec Aim;                          // 落点指示器（按住瞄准、松开释放）；null = 没有
    public Dictionary<string, GaugeSpec> Gauges = new(StringComparer.Ordinal);   // 仪表量（@skill(gauges=)）：两层同一条曲线，客户端准星显示
    public double Blocking = -1;                 // 放出后阻塞其它 mod 技能多久（秒；-1 = 直到结束，0 = 不阻塞）
    public double HoldMoveScale = 1;             // 按住蓄力 / 瞄准期间移动速度的倍数（1 = 不减速）
    public string HoldExclusive = HoldRules.Refuse;   // 按住它时再按别的按住类技能：refuse 拒绝 / replace 被新的顶替（PresentOwners.cs HoldRules）
    public bool HasMaxTime;                      // client.json 写了 max_time（旧构建没有：按 20 秒收尾）
    public double? MaxTime;                      // SDK 按节点算出的最长时长（秒）；null = 时长由按住决定（不超时，SkillTimeout）
    public double? Timeout;                      // @skill(timeout=秒数)
    public List<int> CancelBy = new();           // 任何时候都能打断本技能的技能
    public double Interval;                      // 两次使用的最小间隔（秒）
    public int ForbidRule;                       // skillinfo.ForbidRule
    public Dictionary<string, List<SkillStep>> Show = new(StringComparer.Ordinal);   // start / end
    public List<SkillNodeRow> Nodes = new();
    public string ModDir;
    public string Kind = "active";               // active（英雄技能）/ shoot / charge / continuous（武器技能：原版射击方式类驱动，不绑键）
    public bool PerTrajectory;                   // 按武器弹丸数建多条节点链
    public int BulletUse = 1;                    // 每发扣的子弹（attackdata.EatBullet，逻辑层 m_BulletUse 同值）
    public string PfType;                        // attackdata.PerformType（PF_TYPE_SHOOT / CHARGE / CONSHOOT）
    public string Host = MonsterSkillMath.HostHero;   // hero（英雄 / 武器技能，原有行为）/ monster（怪物 AI 施放，客户端只表现，见 MonsterSkill.cs）
    // 怪物技能（host="monster"）的四个字段；英雄技能的行里没有（保持缺省）
    public (double Lo, double Hi)? Range;        // AI 施放的距离（米）：最远 = m_BaseAttrData['AttDistance']
    public bool Interruptible = true;            // false：施放期间免重击 / 免眩晕（逻辑层）
    public double Backswing;                     // 节点链走完后的后摇（秒，逻辑层）
    public string RepeatFrom;                    // 节点链走完时按 AI 的连发次数（技能缓存 BallisticType）从这个节点再走一遍；null = 不重复
    public int? RepeatIndex => RepeatFrom == null ? null : Nodes.FindIndex(n => n.Name == RepeatFrom) is var k && k >= 0 ? k : null;
    public bool IsWeapon => Kind != "active";
    public bool IsMonster => Host == MonsterSkillMath.HostMonster;
}

/// <summary>节点参数绑定武器属性（W("属性")）：值 = 属性 × Scale + Add（取不到用 Default），夹到 [Min, Max]，整数参数取整（_skillspec.w_value）。</summary>
public sealed class WBinding
{
    public string Attr;
    public double Scale = 1, Add, Default, Min, Max;
    public bool IsInt;
}

/// <summary>按键绑定：技能 SID（null 表示只吃掉这个原版键、不放技能）与技能不可用时的处理（swallow / vanilla）。</summary>
public sealed class KeyBind
{
    public int? Skill;
    public string Fallback = "swallow";
}

/// <summary>技能的落点指示器（@skill(aim=...)）。</summary>
public sealed class AimSpec
{
    public double MaxRange = 15, Radius = 4, Angle = 120, Tap = 0.5, TapTime = 0.2, Inner, Near = 1.5, MoveScale = 1;
    public string Shape = "circle";
    public bool Line = true;                     // 落点区域之外再画一条从自己指向落点的线（aim={"line": False} 关掉）
}

/// <summary>英雄的资源条（@resource）：逻辑层权威计数，客户端技能栏显示。</summary>
public sealed class ResourceRow
{
    public string Id;
    public int Max;
    public Dictionary<string, string> Name = new(StringComparer.Ordinal);
    public string OnlyInMode;
}

/// <summary>英雄的形态（@mode）：enter 技能切换进出；形态内的按键表、禁止的原版操作、进出时的表现。</summary>
public sealed class ModeRow
{
    public string Id;
    public int? Enter;                           // 进入 / 退出的切换技能；null = 没有（只能作英雄的缺省形态 HeroRow.DefaultMode）
    public string ExitKey;
    public SortedDictionary<string, KeyBind> Keys = new(StringComparer.Ordinal);
    public List<string> Forbid = new();
    public Dictionary<string, List<SkillStep>> Show = new(StringComparer.Ordinal);   // enter / exit
    public CrosshairSpec Crosshair;              // 形态准星（没有 = 形态内照常显示原版准星）
}

public sealed class SkillNodeRow
{
    public int SkillSid;                         // 所属技能（觉醒修正按 (技能, "节点名.参数") 查）
    public int Index;
    public string Name;
    public string Kind;                          // WinkPos / DirectPos / Timer
    public Dictionary<string, double> Num = new(StringComparer.Ordinal);
    public Dictionary<string, string> Str = new(StringComparer.Ordinal);
    public Dictionary<string, bool> Flag = new(StringComparer.Ordinal);
    public Dictionary<string, (double Lo, double Hi)> Charge = new(StringComparer.Ordinal);
    public Dictionary<string, List<SkillStep>> Show = new(StringComparer.Ordinal);   // start / hit / end
    public Dictionary<string, WBinding> W = new(StringComparer.Ordinal);            // 绑定武器属性的参数
    public Dictionary<string, double[]> Vec = new(StringComparer.Ordinal);          // 数组参数（怪物技能节点的 offset 等）
    public string ArgsJson;                                                          // node.Custom 的参数（JSON 对象文本，两层同一份；C# 插件 INodeContext.Arg 读）
}

public sealed class SkillStep
{
    public string Do;
    public double Delay;
    public Dictionary<string, double> Num = new(StringComparer.Ordinal);
    public Dictionary<string, string> Str = new(StringComparer.Ordinal);   // path / at 等字符串参数
    public Dictionary<string, bool> Flag = new(StringComparer.Ordinal);    // 布尔参数（hand_anim 的 optional）
    public double[] Vec;                          // amp / color 等三元组

    /// <summary>hand_anim 的 optional：状态可以不在模型的 hand.states 里（作者自己的手臂提供），没有时跳过（hand-anim skip-missing）。</summary>
    public bool Optional => Flag.TryGetValue("optional", out var o) && o;
}

public sealed class ModInfo
{
    public string Id;
    public string Name;
    public string Version;
    public string Dir;
    public string Folder => Path.GetFileName((Dir ?? "").TrimEnd('/', '\\'));   // mods/ 下的目录名（禁用集按 id 或目录名认）
    public bool Parsed = true;           // false：按目录名被禁用、没有解析（只有 mod.json 的元数据，没有内容；不参与加载与校验）
    public string MinLoader = "";        // mod.json 要求的最低加载器（顶层 min_loader 与 csharp.min_loader 取高；LoaderCompat）
    public ModMeta Meta;                 // mod.json 的展示元数据（创意工坊界面用）
    public List<string> Requires = new();
    public List<string> LoadAfter = new();        // mod.json load_after：只影响加载顺序（不是依赖），目标未安装 / 未启用时忽略
    public List<string> LoadBefore = new();       // mod.json load_before
    public List<string> Conflicts = new();        // mod.json conflicts：与这些 mod 同时启用时整套不启用
    public List<string> Modules = new();
    public List<WeaponRow> Weapons = new();
    public List<SkillRow> Skills = new();
    public List<ModeRow> ModeRows = new();
    public List<ResourceRow> ResourceRows = new();
    public List<PatchRow> Patches = new();
    public List<HeroRow> Heroes = new();
    public List<AwakenRow> Awakens = new();
    public List<StateRow> States = new();         // @state：statedata 行与图标（StateModel.cs）
    public List<MonsterRow> Monsters = new();
    public List<LevelRow> Levels = new();
    public List<MapRow> Maps = new();
    public string UiJson;                         // client.json 的 "ui"（mod 自定义界面，ModUiModel.UiScreenDef.ParseAll 读）
    public CsharpSpec Csharp;                     // mod.json 的 csharp 段（C# 插件，CSharpPlugins.cs）；null = 没有
    public string[] LanguageFallback;             // mod.json language_fallback：本 mod 文本的通用回退（换掉 English -> SimpleCN；LangFallback.cs）；null = 缺省

    /// <summary>按目录名（或 mod.json 的 id）被禁用、不解析的 mod：只有展示用的元数据与依赖声明（列表里显示、依赖传播用），没有任何内容。</summary>
    public static ModInfo Unparsed(string dir, ModMeta meta) => new()
    {
        Id = meta.Id, Version = meta.Version, Dir = dir, Meta = meta, Parsed = false, Name = meta.DisplayName("SimpleCN"),
        Requires = meta.Requires.ToList(), LoadAfter = meta.LoadAfter.ToList(), LoadBefore = meta.LoadBefore.ToList(), Conflicts = meta.Conflicts.ToList(), Modules = meta.Modules.ToList(),
    };
}

/// <summary>
///     扫描阶段被剔出加载集合的 mod（docs/workshop_ui.md「单个 mod 出错」）：解析失败（mod.json / client.json 读不了、必填字段缺失、已删除的旧写法、C# 段不合规），
///     或需要更新的加载器（mod.json 的 min_loader 高于本加载器、结构版本 gfmod 太新；LoaderCompat）。
///     只剔出它自己和依赖它的 mod，其它 mod 照常加载；它不进 ScanResult.All / Mods、不参与校验与指纹。
/// </summary>
public sealed class SkippedMod
{
    public string Folder;               // mods/ 下的目录名（创意工坊按它禁用）
    public string Id;                   // mod.json 读得到 id 时是它，否则是目录名
    public string Dir;
    public ModMeta Meta;                // 展示用（mod.json 无法解析时 Meta.Error 有原因）
    public ModStatus Status;            // ParseError / LoaderTooOld
    public string Error;                // 原因（"mod '<目录>': …"）
    public string NeedLoader = "";      // LoaderTooOld：需要的加载器版本（只知道结构版本太新时为空）
}

public sealed class ScanResult
{
    public List<ModInfo> Mods = new();   // 已按依赖排序
    public List<ModInfo> All = new();    // 读到的全部 mod（含被禁用的、依赖缺失的），按 id 排；不含 Skipped
    public List<SkippedMod> Skipped = new();   // 扫描阶段被剔出的（解析失败 / 需要更新的加载器）：只剔出它和依赖它的 mod
    public PlatformStamp Platform;             // 进指纹的平台前缀（加载器版本 + 运行时哈希）；离线测试可为 null
    public string Fingerprint = "";            // 联机指纹：平台前缀 + 实际加载的 mod 的文件内容（ModScanner.Fingerprint）
    public string Error;                 // 非空表示整套 mod 不启用（校验冲突、依赖缺失 / 成环、C# 插件加载失败…；扫描阶段的单个 mod 出错不置位）
    public bool Ok => Error == null;
}

public static class ModScanner
{
    public const int Protocol = 1;   // 指纹算法的版本（SDK market.PROTOCOL 同值，市场的单个 mod 指纹也用它）；平台（加载器 / 运行时）不同由指纹里的 PlatformStamp 区分，不靠递增它
    // 号段与偏移引用 Spec.g.cs（platform_spec.json 的 ranges / offsets；权威来源 SDK build.py）
    public const int HeroShapeOffset = Spec.Offsets.HeroShape, HeroShapeMin = Spec.Ranges.HeroShapeMin, HeroShapeMax = Spec.Ranges.HeroShapeMax,
                     HeroCareerMin = Spec.Ranges.HeroCareerMin;      // 从零的英雄
    public static readonly string[] HeroSlotNames = Spec.Hero.Slots;
    public const int HeroSidMin = Spec.Ranges.HeroMin, HeroSidMax = Spec.Ranges.HeroMax;   // mod 英雄 SID 区间（逻辑层英雄 SID 在网络里是 2 字节）
    public const int MapIdMin = Spec.Ranges.MapMin, MapIdMax = Spec.Ranges.MapMax;         // mod 地图号区间
    /// <summary>本机 BepInEx/core 与 interop 里的程序集名（Plugin.Load 填；mod 的 C# 程序集不能与它们同名）。离线测试为 null。</summary>
    public static ISet<string> ReservedAssemblies;
    public const int MonsterModelOffset = Spec.Offsets.MonsterModel;   // 自带模型的怪物：模型号 = SID + 10000

    /// <summary>
    ///     disabled：使用者在创意工坊里禁用的 mod（BepInEx/gfmod/mods_enabled.json；按 id 或 mods/ 下的目录名认）。
    ///     先按目录名（与 mod.json 的 id）查禁用集：被禁用的 mod 不解析（ModInfo.Unparsed，坏 mod 也能在工坊里禁用），连同依赖它们的 mod 仍在 All 里（列表显示），但不进 Mods、不参与校验与指纹。
    ///     解析失败的 mod 进 Skipped（状态 ParseError），需要更新加载器的进 Skipped（状态 LoaderTooOld），只剔出它与依赖它的 mod（DependencyBroken），其它照常加载，指纹按实际加载的集合算。
    ///     platform：联机指纹的平台前缀（Plugin.Load 传本机的加载器版本与运行时哈希）；null = 不带（离线测试、市场的单个 mod 指纹）。
    /// </summary>
    public static ScanResult Scan(string modsDir, ISet<string> disabled = null, PlatformStamp platform = null)
    {
        var result = new ScanResult { Platform = platform };
        if (!Directory.Exists(modsDir)) return result;
        disabled ??= new HashSet<string>(StringComparer.Ordinal);

        var mods = new List<ModInfo>();
        foreach (var dir in Directory.GetDirectories(modsDir).OrderBy(d => d, StringComparer.Ordinal))
        {
            if (!File.Exists(Path.Combine(dir, "mod.json"))) continue;
            var folder = Path.GetFileName(dir);
            var meta = ModMeta.Read(dir);          // 只读展示元数据，坏文件不抛异常
            if (disabled.Contains(folder) || (meta.Error == null && disabled.Contains(meta.Id)))
            {
                mods.Add(ModInfo.Unparsed(dir, meta));
                continue;
            }

            try
            {
                mods.Add(ReadMod(dir));
            }
            catch (LoaderTooOldException e)
            {
                result.Skipped.Add(new SkippedMod
                {
                    Folder = folder, Id = meta.Error == null ? meta.Id : folder, Dir = dir, Meta = meta, Status = ModStatus.LoaderTooOld, Error = e.Message, NeedLoader = e.Need.Need,
                });
            }
            catch (Exception e)
            {
                result.Skipped.Add(new SkippedMod
                {
                    Folder = folder, Id = meta.Error == null ? meta.Id : folder, Dir = dir, Meta = meta, Status = ModStatus.ParseError,
                    Error = e is InvalidDataException ? e.Message : $"mod '{folder}': {e.GetType().Name}: {e.Message}",
                });
            }
        }

        result.All = mods.OrderBy(m => m.Id, StringComparer.Ordinal).ToList();
        var res = ModResolver.Resolve(mods, disabled, result.Skipped);
        result.Error ??= res.Error;
        if (result.Error != null) return result;

        result.Mods = res.Order;
        result.Fingerprint = result.Mods.Count == 0 ? "" : Fingerprint(result.Mods, platform);
        return result;
    }

    /// <summary>对一组 mod 做全部校验（id、依赖、各类 SID 冲突…），返回第一个错误；没错返回 null。</summary>
    public static string ValidateSet(List<ModInfo> mods) => Validate(mods);

    /// <summary>
    ///     读一个 mod 目录。出错抛 InvalidDataException，文本一律以 "mod '&lt;目录&gt;': " 开头（必填字段缺失是 "mod 'x': client.json modes[2].enter 缺失"）；
    ///     其它未预料的格式错误（类型不对、键不是数字…）也包成带目录名的 InvalidDataException。
    /// </summary>
    internal static ModInfo ReadMod(string dir)
    {
        var folder = Path.GetFileName(dir);
        try
        {
            return ReadModCore(dir, folder);
        }
        catch (InvalidDataException e) when (!e.Message.StartsWith("mod '", StringComparison.Ordinal))
        {
            throw new InvalidDataException($"mod '{folder}': {e.Message}", e);
        }
        catch (Exception e) when (e is KeyNotFoundException or InvalidOperationException or FormatException or IndexOutOfRangeException or ArgumentException or OverflowException or JsonException)
        {
            throw new InvalidDataException($"mod '{folder}': client.json 格式不对（{e.GetType().Name}: {e.Message}）", e);
        }
    }

    static ModInfo ReadModCore(string dir, string folder)
    {
        JsonElement root;
        try
        {
            root = JsonDocument.Parse(File.ReadAllText(Path.Combine(dir, "mod.json"))).RootElement;
        }
        catch (Exception e)
        {
            throw new InvalidDataException($"mod '{folder}': mod.json 无法解析: {e.Message}");
        }

        if (root.ValueKind != JsonValueKind.Object) throw new InvalidDataException($"mod '{folder}': mod.json 必须是 JSON 对象");
        var mod = new ModInfo { Dir = dir };
        mod.Meta = new ModMeta { Folder = folder, Id = folder };
        ModMeta.Fill(mod.Meta, root);
        mod.Id = Str(root, "id") ?? throw new InvalidDataException($"mod '{folder}': mod.json id 缺失");
        mod.Version = Str(root, "version") ?? throw new InvalidDataException($"mod '{folder}': mod.json version 缺失");
        // 版本要求先查（顶层 min_loader / csharp.min_loader / 结构版本 gfmod）：太新的 mod 的 client.json 这个加载器可能读不懂，不往下解析
        LoaderCompat.Require(root, folder);
        mod.MinLoader = LoaderCompat.MinLoaderOf(root);
        mod.Name = mod.Meta.DisplayName("SimpleCN");
        mod.Requires = StrList(root, "requires", "mod.json");
        mod.LoadAfter = StrList(root, "load_after", "mod.json");
        mod.LoadBefore = StrList(root, "load_before", "mod.json");
        mod.Conflicts = StrList(root, "conflicts", "mod.json");
        mod.Modules = StrList(root, "modules", "mod.json");
        mod.Csharp = CsharpRules.Read(root, mod.Id, dir, ReservedAssemblies);   // C# 插件：mod.json 的 csharp 段与 csharp/*.dll
        mod.LanguageFallback = LangFallback.Normalize(StrList(root, "language_fallback", "mod.json"));

        var clientPath = Path.Combine(dir, "client.json");
        if (File.Exists(clientPath))
        {
            JsonElement client;
            try
            {
                client = JsonDocument.Parse(File.ReadAllText(clientPath)).RootElement;
            }
            catch (Exception e)
            {
                throw new InvalidDataException($"mod '{folder}': client.json 无法解析: {e.Message}");
            }

            if (client.ValueKind != JsonValueKind.Object) throw new InvalidDataException($"mod '{folder}': client.json 必须是 JSON 对象");

            // 旧版本 SDK 打出的 @attack 派生技能（"attacks": [{sid, base, …}]）：@attack 已删除，整个 mod 不启用；空数组照常读
            if (client.TryGetProperty("attacks", out var attacks) && attacks.ValueKind == JsonValueKind.Array && attacks.GetArrayLength() > 0)
            {
                var a0 = attacks[0];
                throw new InvalidDataException(AttackRemoved(mod.Id, OptInt(a0, "sid") ?? 0));
            }

            if (client.TryGetProperty("ui", out var uiEl) && uiEl.ValueKind == JsonValueKind.Object) mod.UiJson = uiEl.GetRawText();

            foreach (var (k, path) in Items(client, "skills"))
                mod.Skills.Add(ReadSkillRow(k, dir, path));

            foreach (var (a, _) in Items(client, "awakens"))
                mod.Awakens.Add(AwakenRow.Read(a, dir));

            foreach (var (st, _) in Items(client, "states"))
                mod.States.Add(StateRow.Read(st, dir));

            foreach (var (r, _) in Items(client, "resources"))
                mod.ResourceRows.Add(new ResourceRow
                {
                    Id = Str(r, "id"),
                    Max = OptInt(r, "max") ?? 0,
                    Name = StrMap(r, "name"),
                    OnlyInMode = Str(r, "only_in_mode")
                });

            foreach (var (m, path) in Items(client, "modes"))
            {
                var row = new ModeRow
                {
                    Id = Str(m, "id"),
                    // 可以没有（只作缺省形态的形态）；写了就必须是整数
                    Enter = m.TryGetProperty("enter", out var en) && en.ValueKind != JsonValueKind.Null ? Int(en, $"{path}.enter") : null,
                    ExitKey = Str(m, "exit_key"),
                    Forbid = StrList(m, "forbid", path)
                };
                ReadKeyBinds(m, "keys", row.Keys);
                ReadShow(m, row.Show, path);
                if (m.TryGetProperty("crosshair", out var ch) && ch.ValueKind != JsonValueKind.Null) row.Crosshair = CrosshairModel.Parse(ch);
                mod.ModeRows.Add(row);
            }

            foreach (var (p, path) in Items(client, "patches"))
            {
                var patch = new PatchRow
                {
                    Sid = ReqInt(p, "sid", path),
                    Name = p.TryGetProperty("name", out var pn) && pn.ValueKind == JsonValueKind.Object ? StrMap(p, "name") : null,
                    Desc = p.TryGetProperty("desc", out var pd) && pd.ValueKind == JsonValueKind.Object ? StrMap(p, "desc") : null,
                    EffectsFrom = OptInt(p, "effects") ?? 0
                };
                ReadSkills(p, patch.Skills, path);
                mod.Patches.Add(patch);
            }

            foreach (var (h, path) in Items(client, "heroes"))
            {
                var row = new HeroRow
                {
                    Sid = ReqInt(h, "sid", path),
                    Name = StrMap(h, "name"),
                    Desc = StrMap(h, "desc"),
                    StartWeapon = OptInt(h, "start_weapon") ?? 0
                };
                // 旧版本 SDK 打出的克隆英雄（"base": 原版英雄号）：克隆形态已删除，整个 mod 不启用（不在这里把它当成从零的英雄）
                if (h.TryGetProperty("base", out var hb) && hb.ValueKind == JsonValueKind.Number)
                    throw new InvalidDataException(HeroBaseRemoved(mod.Id, row.Sid, hb.GetInt32()));
                foreach (var (e, epath) in Items(h, "extra_skills", path))
                    row.ExtraSkills.Add((Str(e, "key"), ReqInt(e, "skill", epath)));      // key 为 null：取那个 @skill 自己的 key（Validate 里补）
                row.Modes = StrList(h, "modes", path);
                row.DefaultMode = Str(h, "default_mode");
                ReadKeyBinds(h, "keys", row.Keys);
                ReadScratchHero(h, row, mod.Dir, path);
                mod.Heroes.Add(row);
            }

            foreach (var (m, path) in Items(client, "monsters"))
            {
                var row = new MonsterRow
                {
                    Sid = ReqInt(m, "sid", path),
                    Base = OptInt(m, "base") ?? 0,
                    Name = StrMap(m, "name"),
                    Shape = OptInt(m, "shape") ?? 0,
                    Model = m.TryGetProperty("model", out var mm) && mm.ValueKind == JsonValueKind.Object ? ReadModel(mm, path + ".model", monster: true) : null,
                    Skeleton = OptInt(m, "skeleton"),
                    MoveSpeed = OptInt(m, "move_speed"),
                    Tier = MonsterKind.ReadTier(m, path),
                    DataSid = OptInt(m, "data_sid"),
                    Flaw = MonsterKind.ReadFlaw(m, path),
                    Scale = m.TryGetProperty("scale", out var sc) && sc.ValueKind == JsonValueKind.Number ? sc.GetDouble() : null
                };
                if (m.TryGetProperty("skills", out var ms) && ms.ValueKind == JsonValueKind.Array)
                {
                    row.Skills = new List<int>();
                    foreach (var x in ms.EnumerateArray())
                        if (x.ValueKind == JsonValueKind.Number && x.TryGetInt32(out var xs)) row.Skills.Add(xs);
                }

                if (row.Model != null)
                {
                    var me = m.GetProperty("model");
                    row.Model.Body = MonsterModelSpec.ReadBody(me, path + ".model");
                    row.Model.Row = MonsterModelSpec.ReadRow(me, path + ".model");
                    MonsterModelSpec.Check(row.Model, path + ".model");      // 从零的模型：必填 / 不适用的项（写了 motion 的照旧）
                }

                mod.Monsters.Add(row);
            }

            foreach (var (m, path) in Items(client, "maps"))
            {
                var row = new MapRow
                {
                    Id = ReqInt(m, "id", path),
                    Like = OptInt(m, "like") ?? 0,
                    Name = StrMap(m, "name"),
                    Scene = Str(m, "scene"),
                    Assets = Str(m, "assets"),
                    Prefabs = StrList(m, "prefabs", path)
                };
                foreach (var (a, apath) in Items(m, "areas", path, objects: false)) row.Areas.Add(Int(a, apath));
                mod.Maps.Add(row);
            }

            foreach (var (l, path) in Items(client, "levels"))
                mod.Levels.Add(new LevelRow
                {
                    Id = ReqInt(l, "id", path),
                    Like = OptInt(l, "like") ?? 0,
                    Layer = OptInt(l, "layer") ?? 0,
                    Name = StrMap(l, "name")
                });

            foreach (var (w, path) in Items(client, "weapons"))
            {
                var wsid = ReqInt(w, "sid", path);
                // 旧版本 SDK 打出的 @weapon(base=…)（复制一把原版武器换号）：这种写法已删除，整个 mod 不启用
                if (!w.TryGetProperty("template", out var wt) || wt.ValueKind != JsonValueKind.Number)
                    throw new InvalidDataException(WeaponBaseRemoved(mod.Id, wsid, OptInt(w, "base") ?? 0));
                var row = new WeaponRow
                {
                    Sid = wsid,
                    Name = StrMap(w, "name"),
                    Desc = StrMap(w, "desc"),
                    EffectsFrom = OptInt(w, "effects") ?? 0,
                    Inscribable = w.TryGetProperty("inscribable", out var insc) && insc.ValueKind == JsonValueKind.True,
                    Fundamental = w.TryGetProperty("fundamental", out var fund) && fund.ValueKind == JsonValueKind.True
                };
                if (w.TryGetProperty("model", out var look) && look.ValueKind == JsonValueKind.Object)
                    row.Model = ReadModel(look, path + ".model");

                ReadTemplate(w, row, path);
                mod.Weapons.Add(row);
            }
        }

        LangFallback.TagMod(mod);                 // 本 mod 的文本字典登记上它的 language_fallback
        return mod;
    }

    public static string WeaponBaseRemoved(string mod, int sid, int baseSid) =>
        $"mod '{mod}' 武器 {sid}: client.json 里是 @weapon(base={baseSid}) 克隆武器（复制一把原版武器换号），这种写法已删除；请用 @weapon(template=…) 从零写（docs/weapon_fire.md）后重新构建";

    public static string AttackRemoved(string mod, int sid) =>
        $"mod '{mod}' 技能 {sid}: client.json 里是 @attack 派生技能（以原版技能为底换号克隆），这种写法已删除；请用 @skill 从零写（docs/skill_from_scratch.md）后重新构建";

    public static string HeroBaseRemoved(string mod, int sid, int baseSid) =>
        $"mod '{mod}' 英雄 {sid}: client.json 里是克隆形态（base={baseSid}），这种写法已删除；请用从零的 @hero（不写 base，见 docs/hero_from_scratch.md）重新构建";

    /// <summary>武器的 template / fire / ammo / fly（SDK _weapon_client）。</summary>
    static void ReadTemplate(JsonElement w, WeaponRow row, string path)
    {
        row.Template = ReqInt(w, "template", path);
        if (w.TryGetProperty("fire", out var fire) && fire.ValueKind == JsonValueKind.Object)
            foreach (var slot in fire.EnumerateObject())
            {
                var spath = $"{path}.fire.{slot.Name}";
                row.Fire[SlotIndex(slot.Name, $"{path}.fire")] = new FireSlot
                {
                    Skill = ReqInt(slot.Value, "skill", spath),
                    Trigger = Str(slot.Value, "trigger"),
                    Burst = OptInt(slot.Value, "burst") ?? 1,
                    ContCD = OptInt(slot.Value, "cont_cd") ?? 0,
                    Name = Str(slot.Value, "name") ?? ""
                };
            }

        if (w.TryGetProperty("ammo", out var a) && a.ValueKind == JsonValueKind.Object)
            row.Ammo = new AmmoSpec
            {
                Type = ReqInt(a, "type", path + ".ammo"), Clip = ReqInt(a, "clip", path + ".ammo"), FillTime = ReqInt(a, "fill_time", path + ".ammo"),
                ReloadSkill = OptInt(a, "reload_skill") ?? 1003,
                DualReloadSkill = OptInt(a, "dual_reload_skill") ?? 1004
            };
        if (w.TryGetProperty("fly", out var fl) && fl.ValueKind == JsonValueKind.Object)
        {
            row.FlySpeed = ReqNum(fl, "bullet_speed", path + ".fly");
            row.FlyDis = ReqNum(fl, "att_dis", path + ".fly");
        }
    }

    static SkillRow ReadSkillRow(JsonElement k, string dir, string path)
    {
        var row = new SkillRow
        {
            Sid = ReqInt(k, "sid", path),
            Key = Str(k, "key"),
            Name = StrMap(k, "name"),
            Desc = StrMap(k, "desc"),
            Icon = Str(k, "icon"),
            Cooldown = OptNum(k, "cooldown") ?? 0,
            Hold = k.TryGetProperty("hold", out var hold) && hold.ValueKind == JsonValueKind.True,
            ChargeTime = OptNum(k, "charge_time") ?? 1.0,
            Charges = OptInt(k, "charges") ?? 1,
            Interval = OptNum(k, "interval") ?? 0,
            ForbidRule = OptInt(k, "forbid_rule") ?? 0,
            ModDir = dir,
            Kind = Str(k, "kind") ?? "active",
            PerTrajectory = k.TryGetProperty("per_trajectory", out var pt) && pt.ValueKind == JsonValueKind.True,
            BulletUse = OptInt(k, "bullet_use") ?? 1,
            PfType = Str(k, "pf_type"),
            Host = Str(k, "host") ?? MonsterSkillMath.HostHero
        };
        ReadShow(k, row.Show, path);
        if (k.TryGetProperty("aim", out var aim) && aim.ValueKind == JsonValueKind.Object)
        {
            double D(string n, double def) => aim.TryGetProperty(n, out var v) && v.ValueKind == JsonValueKind.Number ? v.GetDouble() : def;
            row.Aim = new AimSpec
            {
                MaxRange = D("max_range", 15), Radius = D("radius", 4), Angle = D("angle", 120), Tap = D("tap", 0.5), TapTime = D("tap_time", 0.2), Inner = D("inner", 0), Near = D("near", 1.5), MoveScale = D("move_scale", 1),
                Shape = Str(aim, "shape") ?? "circle",
                Line = !(aim.TryGetProperty("line", out var al) && al.ValueKind == JsonValueKind.False)
            };
        }

        if (k.TryGetProperty("gauges", out var gs) && gs.ValueKind == JsonValueKind.Object)
            foreach (var g in gs.EnumerateObject())
                row.Gauges[g.Name] = GaugeMath.Parse(g.Name, g.Value);

        if (k.TryGetProperty("range", out var rg) && rg.ValueKind == JsonValueKind.Array && rg.GetArrayLength() == 2 &&
            rg[0].ValueKind == JsonValueKind.Number && rg[1].ValueKind == JsonValueKind.Number)
            row.Range = (rg[0].GetDouble(), rg[1].GetDouble());
        if (k.TryGetProperty("interruptible", out var ir) && ir.ValueKind is JsonValueKind.True or JsonValueKind.False) row.Interruptible = ir.ValueKind == JsonValueKind.True;
        if (OptNum(k, "backswing") is double bs) row.Backswing = bs;
        row.RepeatFrom = Str(k, "repeat_from");
        if (OptNum(k, "blocking") is double bl) row.Blocking = bl;
        if (OptNum(k, "hold_move_scale") is double hm) row.HoldMoveScale = hm;
        row.HoldExclusive = Str(k, "hold_exclusive") ?? HoldRules.Refuse;
        if (k.TryGetProperty("max_time", out var mt))
        {
            row.HasMaxTime = true;
            row.MaxTime = mt.ValueKind == JsonValueKind.Number ? mt.GetDouble() : null;
        }

        if (k.TryGetProperty("timeout", out var to) && to.ValueKind == JsonValueKind.Number) row.Timeout = to.GetDouble();
        if (k.TryGetProperty("cancel_by", out var cb) && cb.ValueKind == JsonValueKind.Array)
            foreach (var x in cb.EnumerateArray())
                if (x.ValueKind == JsonValueKind.Number && x.TryGetInt32(out var xc)) row.CancelBy.Add(xc);
        if (k.TryGetProperty("cost", out var cost) && cost.ValueKind == JsonValueKind.Object)
            foreach (var c in cost.EnumerateObject())
                if (c.Value.ValueKind == JsonValueKind.Number) row.Cost[c.Name] = c.Value.GetDouble();
        foreach (var (n, npath) in Items(k, "nodes", path))
        {
            var node = new SkillNodeRow { Index = ReqInt(n, "index", npath), Name = Str(n, "name"), Kind = Str(n, "kind"), SkillSid = row.Sid };
            if (n.TryGetProperty("params", out var ps) && ps.ValueKind == JsonValueKind.Object)
                foreach (var p in ps.EnumerateObject())
                    switch (p.Value.ValueKind)
                    {
                        case JsonValueKind.Number: node.Num[p.Name] = p.Value.GetDouble(); break;
                        case JsonValueKind.String: node.Str[p.Name] = p.Value.GetString(); break;
                        case JsonValueKind.True: node.Flag[p.Name] = true; break;
                        case JsonValueKind.False: node.Flag[p.Name] = false; break;
                        case JsonValueKind.Array:
                        {
                            var vals = new List<double>();
                            foreach (var x in p.Value.EnumerateArray())
                                if (x.ValueKind == JsonValueKind.Number) vals.Add(x.GetDouble());
                            node.Vec[p.Name] = vals.ToArray();
                            break;
                        }
                        case JsonValueKind.Object when p.Value.TryGetProperty("w", out var wa):
                        {
                            var pv = p.Value;
                            double WD(string key, double def) => pv.TryGetProperty(key, out var x) && x.ValueKind == JsonValueKind.Number ? x.GetDouble() : def;
                            node.W[p.Name] = new WBinding
                            {
                                Attr = wa.ValueKind == JsonValueKind.String ? wa.GetString() : throw new InvalidDataException($"client.json {npath}.params.{p.Name}.w 必须是字符串"),
                                Scale = WD("scale", 1), Add = WD("add", 0), Default = WD("default", 0), Min = WD("min", double.MinValue),
                                Max = WD("max", double.MaxValue), IsInt = pv.TryGetProperty("int", out var wi) && wi.ValueKind == JsonValueKind.True
                            };
                            break;
                        }
                    }
            if (n.TryGetProperty("charge", out var ch) && ch.ValueKind == JsonValueKind.Object)
                foreach (var p in ch.EnumerateObject())
                {
                    var v = p.Value;
                    if (v.ValueKind != JsonValueKind.Array || v.GetArrayLength() != 2 || v[0].ValueKind != JsonValueKind.Number || v[1].ValueKind != JsonValueKind.Number)
                        throw new InvalidDataException($"client.json {npath}.charge.{p.Name} 必须是 [下限, 上限]");
                    node.Charge[p.Name] = (v[0].GetDouble(), v[1].GetDouble());
                }
            ReadShow(n, node.Show, npath);
            if (n.TryGetProperty("args", out var cargs) && cargs.ValueKind == JsonValueKind.Object) node.ArgsJson = cargs.GetRawText();
            row.Nodes.Add(node);
        }

        return row;
    }

    static void ReadKeyBinds(JsonElement owner, string name, SortedDictionary<string, KeyBind> into)
    {
        if (!owner.TryGetProperty(name, out var keys) || keys.ValueKind != JsonValueKind.Object) return;
        foreach (var k in keys.EnumerateObject())
        {
            var b = new KeyBind();
            if (OptInt(k.Value, "skill") is int sk) b.Skill = sk;
            b.Fallback = Str(k.Value, "fallback") ?? "swallow";
            into[k.Name] = b;
        }
    }

    static void ReadShow(JsonElement owner, Dictionary<string, List<SkillStep>> into, string path)
    {
        if (!owner.TryGetProperty("show", out var show) || show.ValueKind != JsonValueKind.Object) return;
        foreach (var ev in show.EnumerateObject())
        {
            var list = new List<SkillStep>();
            var i = 0;
            if (ev.Value.ValueKind != JsonValueKind.Array) throw new InvalidDataException($"client.json {path}.show.{ev.Name} 必须是步骤列表");
            foreach (var st in ev.Value.EnumerateArray())
            {
                var spath = $"{path}.show.{ev.Name}[{i++}]";
                var step = new SkillStep { Do = ReqStr(st, "do", spath) };
                foreach (var p in st.EnumerateObject())
                {
                    if (p.Name == "do") continue;
                    if (p.Name == "delay" && p.Value.ValueKind == JsonValueKind.Number) step.Delay = p.Value.GetDouble();
                    else if (p.Value.ValueKind == JsonValueKind.Number) step.Num[p.Name] = p.Value.GetDouble();
                    else if (p.Value.ValueKind == JsonValueKind.String) step.Str[p.Name] = p.Value.GetString();
                    else if (p.Value.ValueKind is JsonValueKind.True or JsonValueKind.False) step.Flag[p.Name] = p.Value.GetBoolean();
                    else if (p.Value.ValueKind == JsonValueKind.Array)
                        step.Vec = p.Value.EnumerateArray().Select(x => x.ValueKind == JsonValueKind.Number ? x.GetDouble() : throw new InvalidDataException($"client.json {spath}.{p.Name} 必须是数字列表")).ToArray();
                }

                list.Add(step);
            }

            into[ev.Name] = list;
        }
    }

    static float[] Floats(JsonElement owner, string key, string path)
    {
        if (!owner.TryGetProperty(key, out var a) || a.ValueKind != JsonValueKind.Array) return null;
        var list = new List<float>();
        foreach (var x in a.EnumerateArray())
            list.Add(x.ValueKind == JsonValueKind.Number ? x.GetSingle() : throw new InvalidDataException($"client.json {path}.{key} 必须是数字列表"));
        return list.ToArray();
    }

    static void ReadScratchHero(JsonElement h, HeroRow row, string modDir, string path)
    {
        row.Career = OptInt(h, "career") ?? row.Sid;
        row.Shape = OptInt(h, "shape") ?? row.Sid + HeroShapeOffset;
        if (h.TryGetProperty("slots", out var sl) && sl.ValueKind == JsonValueKind.Object)
            foreach (var slot in sl.EnumerateObject()) row.Slots[slot.Name] = Int(slot.Value, $"{path}.slots.{slot.Name}");
        if (h.TryGetProperty("base_attr", out var ba) && ba.ValueKind == JsonValueKind.Object)
            foreach (var a in ba.EnumerateObject()) row.BaseAttr[a.Name] = (float)Num(a.Value, $"{path}.base_attr.{a.Name}");
        if (OptInt(h, "defend") is int d) row.Defend = d;
        foreach (var (x, xpath) in Items(h, "career_skills", path, objects: false)) row.CareerSkills.Add(Int(x, xpath));
        if (h.TryGetProperty("model", out var m) && m.ValueKind == JsonValueKind.Object) row.Model = HeroModelSpec.Read(m, modDir);
        foreach (var (t, _) in Items(h, "trees", path)) row.Trees.Add((StrMap(t, "name"), StrMap(t, "desc")));
        foreach (var (g, _) in Items(h, "grades", path))
        {
            var grade = AwakenRow.Read(g, modDir);
            grade.Hero = row.Sid;
            row.Grades.Add(grade);
        }
    }

    /// <summary>武器 / 怪物的 model 项。monster：motion 可以是 null（从零的怪物模型，Motion = 0；其余由 MonsterModelSpec.Check 核对）。</summary>
    static ModelSpec ReadModel(JsonElement m, string path, bool monster = false)
    {
        var scratch = monster && (!m.TryGetProperty("motion", out var mo) || mo.ValueKind == JsonValueKind.Null);
        var model = new ModelSpec { Motion = scratch ? 0 : ReqInt(m, "motion", path), Icon = Str(m, "icon") };
        if (!scratch && model.Motion <= 0) throw new InvalidDataException($"client.json {path}.motion 必须是原版模型号（从零的怪物模型写 null），实际为 {model.Motion}");
        if (m.TryGetProperty("materials", out var mats) && mats.ValueKind == JsonValueKind.Object)
            foreach (var mat in mats.EnumerateObject())
            {
                var slots = model.Materials[mat.Name] = new Dictionary<string, ModelTexture>();
                if (mat.Value.ValueKind != JsonValueKind.Object) throw new InvalidDataException($"client.json {path}.materials.{mat.Name} 必须是 {{贴图槽: {{file}}}}");
                foreach (var slot in mat.Value.EnumerateObject())
                    slots[slot.Name] = new ModelTexture
                    {
                        File = ReqStr(slot.Value, "file", $"{path}.materials.{mat.Name}.{slot.Name}"),
                        Srgb = !slot.Value.TryGetProperty("srgb", out var srgb) || srgb.ValueKind != JsonValueKind.False
                    };
            }

        if (m.TryGetProperty("meshes", out var meshes) && meshes.ValueKind == JsonValueKind.Object)
            model.Meshes = StrMap(m, "meshes");
        if (m.TryGetProperty("nodes", out var nodes) && nodes.ValueKind == JsonValueKind.Object)
            foreach (var node in nodes.EnumerateObject())
            {
                var npath = $"{path}.nodes.{node.Name}";
                model.Nodes[node.Name] = new NodePose
                {
                    Position = Floats(node.Value, "position", npath), Rotation = Floats(node.Value, "rotation", npath), Scale = Floats(node.Value, "scale", npath)
                };
            }
        if (m.TryGetProperty("bundle", out var bundle) && bundle.ValueKind == JsonValueKind.Object)
        {
            model.Bundle = Str(bundle, "file");
            if (bundle.TryGetProperty("animations", out var an) && an.ValueKind == JsonValueKind.Object) model.Animations = StrMap(bundle, "animations");
            if (bundle.TryGetProperty("prefabs", out var pf) && pf.ValueKind == JsonValueKind.Object) model.Prefabs = StrMap(bundle, "prefabs");
            if (bundle.TryGetProperty("roles", out var rl) && rl.ValueKind == JsonValueKind.Object) model.Roles = StrMap(bundle, "roles");
            model.BundleMaterials = BundleMaterials.Read(bundle);
        }

        return model;
    }

    static void ReadSkills(JsonElement owner, SortedDictionary<int, SkillSlot> into, string path)
    {
        if (!owner.TryGetProperty("skills", out var skills) || skills.ValueKind != JsonValueKind.Object) return;
        foreach (var slot in skills.EnumerateObject())
            into[SlotIndex(slot.Name, path + ".skills")] = new SkillSlot
            {
                Skill = ReqInt(slot.Value, "skill", $"{path}.skills.{slot.Name}"),
                Trigger = Str(slot.Value, "trigger")
            };
    }

    static int SlotIndex(string name, string path) =>
        int.TryParse(name, System.Globalization.NumberStyles.Integer, System.Globalization.CultureInfo.InvariantCulture, out var i)
            ? i
            : throw new InvalidDataException($"client.json {path} 的键 '{name}' 必须是槽号（整数）");

    /// <summary>觉醒：号段同 @skill、英雄是 mod 英雄、等级 / 树 / 修正项合法（SDK 已校验，这里防产物被改坏或版本不匹配）。</summary>
    public static string CheckAwaken(AwakenRow row, IEnumerable<ModInfo> mods, IReadOnlyDictionary<int, SkillRow> skillRows)
    {
        if (row.Sid < AwakenMath.SidMin || row.Sid > AwakenMath.SidMax) return $"SID 不在 {AwakenMath.SidMin}-{AwakenMath.SidMax} 内";
        HeroRow hero = null;
        foreach (var m in mods)
        foreach (var h in m.Heroes)
            if (h.Sid == row.Hero) hero = h;
        if (hero == null) return $"英雄 {row.Hero} 不是 mod 英雄";
        if (row.MaxLevel != 1 && row.MaxLevel != 3) return $"max_level {row.MaxLevel} 只能是 1 或 3";
        if (row.Tree < 1 || row.Tree > 3) return $"tree {row.Tree} 不在 1-3 内";
        foreach (var kv in row.Desc)
            if (kv.Value.Count != row.MaxLevel) return $"desc[{kv.Key}] 的条数 {kv.Value.Count} 不等于 max_level {row.MaxLevel}";
        foreach (var md in row.Mods)
        {
            if (md.Add.Length != row.MaxLevel || md.Mul.Length != row.MaxLevel) return $"修正 {md.Param} 的级数与 max_level 不符";
            if (md.Target == "skill" && !skillRows.ContainsKey(md.Skill)) return $"修正的技能 {md.Skill} 不是 @skill 技能";
            if (md.Target != "skill" && md.Target != "resource") return $"修正的对象 '{md.Target}' 不认识";
        }

        return null;
    }

    /// <summary>英雄：区间、展示技能位（Career / Throw 必须是 @skill，"" 是冲刺）、BaseAttr.MoveSpeed &gt; 0（移动速度换算的除数）、模型号与怪物模型不冲突。</summary>
    public static string CheckScratchHero(HeroRow row, IReadOnlyDictionary<int, SkillRow> skillRows)
    {
        if (row.Career < HeroCareerMin) return $"Career {row.Career} 小于 {HeroCareerMin}（原版 Career 是 101–150 与 201）";
        if (row.Shape < HeroShapeMin || row.Shape > HeroShapeMax) return $"模型号 {row.Shape} 不在 {HeroShapeMin}-{HeroShapeMax} 内";
        foreach (var slot in HeroSlotNames)
            if (!row.Slots.ContainsKey(slot)) return $"缺少技能位 '{slot}'（herodata.Skill 必须有 Career / Throw / \"\" 三个键）";
        foreach (var slot in new[] { "Career", "Throw" })
        {
            if (!skillRows.TryGetValue(row.Slots[slot], out var ss)) return $"技能位 {slot} 的 {row.Slots[slot]} 不是 @skill 技能";
            if (ss.IsMonster) return $"技能位 {slot} 的 {row.Slots[slot]} 是怪物技能（host=\"monster\"）";
        }
        foreach (var k in row.CareerSkills)
        {
            if (!skillRows.TryGetValue(k, out var cs)) return $"career_skills 里的 {k} 不是 @skill 技能";
            if (cs.IsMonster) return $"career_skills 里的 {k} 是怪物技能（host=\"monster\"）";
        }
        if (!row.BaseAttr.TryGetValue("MoveSpeed", out var ms) || ms <= 0) return "base_attr.MoveSpeed 必须大于 0";
        // 没有模型就没有技能手（手部节点 hero_fpp_<Career>_A_L/R 找不到，换武器时 ChangeHandSkin 空引用）与队友模型
        if (row.Model == null) return "没有 model（英雄要自带模型目录：技能手、第三人称身体）";
        return row.Model.Check();
    }

    static readonly string[] ReservedKeys = Spec.Keys.Reserved;

    /// <summary>额外技能键：Unity KeyCode 名，除 WASDEQRF 外的字母、F1-F12、Mouse3-6、Keypad0-9、Alpha5-9（_skillspec.KEY_RE / KEY_RESERVED）。</summary>
    public static bool ExtraKeyOk(string key) =>
        !string.IsNullOrEmpty(key) && !Array.Exists(ReservedKeys, k => k == key) &&
        System.Text.RegularExpressions.Regex.IsMatch(key, Spec.Keys.KeyRe);

    static string Validate(List<ModInfo> mods)
    {
        var byId = new Dictionary<string, ModInfo>(StringComparer.Ordinal);
        foreach (var mod in mods)
        {
            if (byId.TryGetValue(mod.Id, out var other))
                return $"mod id 重复: '{mod.Id}' 同时出现在 {Path.GetFileName(other.Dir)} 和 {Path.GetFileName(mod.Dir)}";
            byId[mod.Id] = mod;
        }

        foreach (var mod in mods)
        foreach (var dep in mod.Requires)
            if (!byId.ContainsKey(dep))
                return $"mod '{mod.Id}' 依赖的 '{dep}' 未安装";

        var weaponOwner = new Dictionary<int, string>();
        foreach (var mod in mods)
        foreach (var row in mod.Weapons)
        {
            if (weaponOwner.TryGetValue(row.Sid, out var owner))
                return $"武器 SID {row.Sid} 冲突: '{owner}' 与 '{mod.Id}'";
            weaponOwner[row.Sid] = mod.Id;
            if (row.Inscribable && !row.Fundamental)
                return $"mod '{mod.Id}' 武器 {row.Sid}: inscribable 只用于基础武器（初始武器位），这把 template 武器没有 fundamental";
        }

        var skillOwner = new Dictionary<int, string>();
        var skillRows = new Dictionary<int, SkillRow>();
        foreach (var mod in mods)
        foreach (var row in mod.Skills)
        {
            if (skillOwner.TryGetValue(row.Sid, out var owner))
                return $"技能 SID {row.Sid} 冲突: '{owner}' 与 '{mod.Id}'";
            skillOwner[row.Sid] = mod.Id;
            var bad = SkillMath.Check(row);
            if (bad != null) return $"mod '{mod.Id}' 的主动技能 {row.Sid}: {bad}";
            skillRows[row.Sid] = row;
        }

        var modeRows = new Dictionary<string, ModeRow>(StringComparer.Ordinal);
        foreach (var mod in mods)
        foreach (var row in mod.ModeRows)
        {
            if (modeRows.ContainsKey(row.Id)) return $"形态 id '{row.Id}' 重复（mod '{mod.Id}'）";
            modeRows[row.Id] = row;
            var bad = ModeLogic.Check(row, skillRows);
            if (bad != null) return $"mod '{mod.Id}' 的形态 {row.Id}: {bad}";
        }

        var resRows = new Dictionary<string, ResourceRow>(StringComparer.Ordinal);
        foreach (var mod in mods)
        foreach (var row in mod.ResourceRows)
        {
            if (string.IsNullOrEmpty(row.Id) || resRows.ContainsKey(row.Id)) return $"资源 id '{row.Id}' 缺失或重复（mod '{mod.Id}'）";
            if (row.Max < 1) return $"mod '{mod.Id}' 的资源 {row.Id}: max 必须至少为 1";
            if (row.OnlyInMode != null && !modeRows.ContainsKey(row.OnlyInMode)) return $"mod '{mod.Id}' 的资源 {row.Id}: 形态 '{row.OnlyInMode}' 没有声明";
            resRows[row.Id] = row;
        }

        foreach (var row in skillRows.Values)
        foreach (var r in row.Cost.Keys)
            if (!resRows.ContainsKey(r)) return $"主动技能 {row.Sid} 的 cost 用到的资源 '{r}' 没有声明";

        foreach (var mod in mods)
        foreach (var row in mod.ModeRows)
            if (ModeLogic.Orphan(row, mods.SelectMany(x => x.Heroes)))
                return $"mod '{mod.Id}' 的形态 {row.Id}: 没有 enter（切换技能），必须是某个英雄的 default_mode";

        var heroOwner = new Dictionary<int, string>();
        var scratchCareer = new Dictionary<int, int>();
        var scratchShape = new Dictionary<int, int>();
        foreach (var mod in mods)
        foreach (var row in mod.Heroes)
        {
            var badModes = ModeLogic.CheckHero(row, modeRows);
            if (badModes != null) return $"mod '{mod.Id}' 英雄 {row.Sid} 的{badModes}";
            foreach (var kv in row.Keys)
            {
                if (!ModeLogic.BindKeyOk(kv.Key)) return $"mod '{mod.Id}' 英雄 {row.Sid} 的键 '{kv.Key}' 不可用";
                if (kv.Value.Skill is int ks && !skillRows.ContainsKey(ks)) return $"mod '{mod.Id}' 英雄 {row.Sid} 的键 {kv.Key} 绑的 {ks} 不是 @skill 技能";
                if (kv.Value.Skill is int km && skillRows[km].IsMonster) return $"mod '{mod.Id}' 英雄 {row.Sid} 的键 {kv.Key} 绑的 {km} 是怪物技能（host=\"monster\"，不能绑键）";
            }

            // 额外技能只能是 @skill；没写键的取那个 @skill 的 key（SDK 只能补本 mod 的，别的 mod 的在这里补）
            for (var i = 0; i < row.ExtraSkills.Count; i++)
            {
                var (key, sid) = row.ExtraSkills[i];
                if (!skillRows.TryGetValue(sid, out var sk))
                    return $"mod '{mod.Id}' 英雄 {row.Sid} 的额外技能 {sid} 不是任何已安装 mod 用 @skill 声明的技能";
                if (sk.IsMonster) return $"mod '{mod.Id}' 英雄 {row.Sid} 的额外技能 {sid} 是怪物技能（host=\"monster\"，不能绑键）";
                if (key == null)
                {
                    if (sk.Key == null) return $"mod '{mod.Id}' 英雄 {row.Sid} 的额外技能 {sid} 没有按键";
                    row.ExtraSkills[i] = (sk.Key, sid);
                }
            }

            if (heroOwner.TryGetValue(row.Sid, out var owner))
                return $"英雄 SID {row.Sid} 冲突: '{owner}' 与 '{mod.Id}'";
            heroOwner[row.Sid] = mod.Id;
            if (row.Sid < HeroSidMin || row.Sid > HeroSidMax)
                return $"mod '{mod.Id}' 的英雄 SID {row.Sid} 不在 {HeroSidMin}-{HeroSidMax} 内";
            var keys = new HashSet<string>();
            foreach (var (key, _) in row.ExtraSkills)
            {
                if (!ExtraKeyOk(key)) return $"mod '{mod.Id}' 英雄 {row.Sid} 的额外技能键 '{key}' 不可用";
                if (!keys.Add(key)) return $"mod '{mod.Id}' 英雄 {row.Sid} 的额外技能键 '{key}' 重复";
            }

            var bad = CheckScratchHero(row, skillRows);
            if (bad != null) return $"mod '{mod.Id}' 英雄 {row.Sid}: {bad}";
            if (scratchCareer.TryGetValue(row.Career, out var oc)) return $"英雄 {row.Sid} 的 Career {row.Career} 与英雄 {oc} 重复";
            if (scratchShape.TryGetValue(row.Shape, out var os)) return $"英雄 {row.Sid} 的模型号 {row.Shape} 与英雄 {os} 重复";
            scratchCareer[row.Career] = row.Sid;
            scratchShape[row.Shape] = row.Sid;
        }

        var awakenOwner = new Dictionary<int, string>();
        foreach (var mod in mods)
        foreach (var row in mod.Awakens)
        {
            var bad = CheckAwaken(row, mods, skillRows);
            if (bad != null) return $"mod '{mod.Id}' 的觉醒 {row.Sid}: {bad}";
            if (awakenOwner.TryGetValue(row.Sid, out var owner)) return $"觉醒 SID {row.Sid} 冲突: '{owner}' 与 '{mod.Id}'";
            if (skillRows.ContainsKey(row.Sid)) return $"觉醒 SID {row.Sid} 与 @skill 重号（mod '{mod.Id}'）";
            awakenOwner[row.Sid] = mod.Id;
        }

        var monsterOwner = new Dictionary<int, string>();
        foreach (var mod in mods)
        foreach (var row in mod.Monsters)
        {
            if (monsterOwner.TryGetValue(row.Sid, out var owner))
                return $"怪物 SID {row.Sid} 冲突: '{owner}' 与 '{mod.Id}'";
            monsterOwner[row.Sid] = mod.Id;
            if (row.Source <= 0) return $"mod '{mod.Id}' 怪物 {row.Sid} 既没有 base 也没有 skeleton（不知道克隆哪一行）";
            if (MonsterKind.Check(row) is string kindBad) return $"mod '{mod.Id}' 怪物 {row.Sid} {kindBad}";
            if (row.MoveSpeed is int mv && mv <= 0) return $"mod '{mod.Id}' 怪物 {row.Sid} 的 move_speed 必须大于 0";
            if (row.Scale is double scl && (scl <= 0 || double.IsNaN(scl))) return $"mod '{mod.Id}' 怪物 {row.Sid} 的 scale 必须大于 0";
            if (row.Skills != null)
                foreach (var ms in row.Skills)
                    if (skillRows.TryGetValue(ms, out var msr) && !msr.IsMonster)
                        return $"mod '{mod.Id}' 怪物 {row.Sid} 的技能 {ms} 是英雄技能（@skill 没写 host=\"monster\"）";
            // 自带模型的怪物的模型号是 SID 推出来的（跨 mod 不会撞）；client.json 里的不是这个值说明产物被改过或版本不匹配
            if (row.Model != null && row.Shape != row.Sid + MonsterModelOffset)
                return $"mod '{mod.Id}' 怪物 {row.Sid} 的模型号应为 {row.Sid + MonsterModelOffset}，client.json 里是 {row.Shape}";
        }

        var levelOwner = new Dictionary<int, string>();
        foreach (var mod in mods)
        foreach (var row in mod.Levels)
        {
            if (levelOwner.TryGetValue(row.Id, out var owner))
                return $"关卡 id {row.Id} 冲突: '{owner}' 与 '{mod.Id}'";
            levelOwner[row.Id] = mod.Id;
        }

        var mapOwner = new Dictionary<int, string>();
        foreach (var mod in mods)
        foreach (var row in mod.Maps)
        {
            if (mapOwner.TryGetValue(row.Id, out var owner))
                return $"地图号 {row.Id} 冲突: '{owner}' 与 '{mod.Id}'";
            mapOwner[row.Id] = mod.Id;
            if (row.Id < MapIdMin || row.Id > MapIdMax)
                return $"mod '{mod.Id}' 的地图号 {row.Id} 不在 {MapIdMin}-{MapIdMax} 内";
            if (string.IsNullOrEmpty(row.Scene) || string.IsNullOrEmpty(row.Assets) ||
                !File.Exists(Path.Combine(mod.Dir, row.Scene)) || !File.Exists(Path.Combine(mod.Dir, row.Assets)))
                return $"mod '{mod.Id}' 的地图 {row.Id} 缺少场景包或资源包文件";
            if (row.Prefabs.Count == 0)
                return $"mod '{mod.Id}' 的地图 {row.Id} 没有预制体清单";
        }

        var stateBad = StateRow.Validate(mods);      // @state：号段、kind、跨 mod 重号
        if (stateBad != null) return stateBad;

        var csBad = CsharpRules.Validate(mods);      // C# 插件：加载器版本、跨 mod 程序集同名
        if (csBad != null) return csBad;

        return null;
    }

    // 依赖在前；无依赖关系的按 id 排，保证所有机器上顺序一致
    static string Sort(List<ModInfo> mods, out List<ModInfo> sorted)
    {
        sorted = new List<ModInfo>();
        var byId = mods.ToDictionary(m => m.Id, StringComparer.Ordinal);
        var state = new Dictionary<string, int>(StringComparer.Ordinal);
        var output = sorted;

        string Visit(ModInfo mod, List<string> trail)
        {
            state.TryGetValue(mod.Id, out var s);
            if (s == 2) return null;
            trail.Add(mod.Id);
            if (s == 1) return "mod 依赖成环: " + string.Join(" -> ", trail.Skip(trail.IndexOf(mod.Id)));
            state[mod.Id] = 1;
            foreach (var dep in mod.Requires.OrderBy(d => d, StringComparer.Ordinal))
            {
                var err = Visit(byId[dep], trail);
                if (err != null) return err;
            }

            trail.RemoveAt(trail.Count - 1);
            state[mod.Id] = 2;
            output.Add(mod);
            return null;
        }

        foreach (var mod in mods.OrderBy(m => m.Id, StringComparer.Ordinal))
        {
            var err = Visit(mod, new List<string>());
            if (err != null) return err;
        }

        return null;
    }

    /// <summary>
    ///     指纹：第一行 "gfmod:&lt;Protocol&gt;"（指纹算法的版本；市场的单个 mod 指纹与 SDK market.fingerprint 同一算法，只在算法变时递增），
    ///     platform 非空时第二行是平台前缀 "platform loader=&lt;加载器版本&gt; runtime=&lt;运行时哈希&gt;"（联机指纹：平台不同就不同），之后是每个 mod 的 id@版本 与全部文件的哈希。
    /// </summary>
    public static string Fingerprint(IEnumerable<ModInfo> mods, PlatformStamp platform = null)
    {
        var sb = new StringBuilder();
        sb.Append("gfmod:").Append(Protocol).Append('\n');
        if (platform != null) sb.Append(platform.Line).Append('\n');
        using var sha = SHA256.Create();
        foreach (var mod in mods.OrderBy(m => m.Id, StringComparer.Ordinal))
        {
            sb.Append(mod.Id).Append('@').Append(mod.Version).Append('\n');
            // 英雄模型里标了 optional 的资源包（例如使用者本地转换的第三方身体）只影响外观：有没有都不算内容不同，不进指纹（联机双方不必一致）
            var optional = new HashSet<string>(StringComparer.Ordinal);
            foreach (var h in mod.Heroes)
                if (h.Model != null)
                    foreach (var b in h.Model.Bundles)
                        if (b.Optional) optional.Add(b.File.Replace('\\', '/'));
            var files = Directory.GetFiles(mod.Dir, "*", SearchOption.AllDirectories)
                                 .Select(f => (Rel: Path.GetRelativePath(mod.Dir, f).Replace('\\', '/'), Full: f))
                                 .Where(f => !optional.Contains(f.Rel))
                                 .OrderBy(f => f.Rel, StringComparer.Ordinal);
            foreach (var (rel, full) in files)
                sb.Append(rel).Append(':').Append(Convert.ToHexString(sha.ComputeHash(File.ReadAllBytes(full)))).Append('\n');
        }

        return Convert.ToHexString(sha.ComputeHash(Encoding.UTF8.GetBytes(sb.ToString()))).ToLowerInvariant();
    }

    // ---- 读 JSON 的小工具。必填字段一律走 Req*（缺失 / 类型不对报 "client.json <路径>.<键> 缺失"，ReadMod 在外层补 "mod '<目录>': "）；可选字段走 Opt* / Str（缺省值）

    /// <summary>必填字段：缺失（或为 null）抛 "client.json modes[2].enter 缺失"。</summary>
    internal static JsonElement Req(JsonElement e, string key, string path)
    {
        if (e.ValueKind == JsonValueKind.Object && e.TryGetProperty(key, out var v) && v.ValueKind != JsonValueKind.Null) return v;
        throw new InvalidDataException($"client.json {path}.{key} 缺失");
    }

    internal static int ReqInt(JsonElement e, string key, string path) => Int(Req(e, key, path), $"{path}.{key}");

    internal static double ReqNum(JsonElement e, string key, string path) => Num(Req(e, key, path), $"{path}.{key}");

    internal static string ReqStr(JsonElement e, string key, string path)
    {
        var v = Req(e, key, path);
        return v.ValueKind == JsonValueKind.String ? v.GetString() : throw new InvalidDataException($"client.json {path}.{key} 必须是字符串（实际是 {Kind(v)}）");
    }

    static int Int(JsonElement v, string path) =>
        v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var i) ? i : throw new InvalidDataException($"client.json {path} 必须是整数（实际是 {Kind(v)}）");

    static double Num(JsonElement v, string path) =>
        v.ValueKind == JsonValueKind.Number ? v.GetDouble() : throw new InvalidDataException($"client.json {path} 必须是数字（实际是 {Kind(v)}）");

    static string Kind(JsonElement v) => v.ValueKind switch
    {
        JsonValueKind.String => "字符串", JsonValueKind.Number => v.GetRawText(), JsonValueKind.Object => "对象", JsonValueKind.Array => "数组",
        JsonValueKind.True or JsonValueKind.False => "布尔", _ => v.ValueKind.ToString(),
    };

    /// <summary>
    ///     数组字段的每一项与它的路径（"skills[3]"、"skills[3].nodes[1]"）；没有这个字段返回空，有但不是数组报错。
    ///     objects：每一项必须是对象（数字列表如 areas / career_skills 传 false）。
    /// </summary>
    static IEnumerable<(JsonElement Item, string Path)> Items(JsonElement owner, string key, string parent = null, bool objects = true)
    {
        var path = parent == null ? key : $"{parent}.{key}";
        if (owner.ValueKind != JsonValueKind.Object || !owner.TryGetProperty(key, out var arr) || arr.ValueKind == JsonValueKind.Null) yield break;
        if (arr.ValueKind != JsonValueKind.Array) throw new InvalidDataException($"client.json {path} 必须是数组（实际是 {Kind(arr)}）");
        var i = 0;
        foreach (var item in arr.EnumerateArray())
        {
            var ipath = $"{path}[{i++}]";
            if (objects && item.ValueKind != JsonValueKind.Object) throw new InvalidDataException($"client.json {ipath} 必须是对象（实际是 {Kind(item)}）");
            yield return (item, ipath);
        }
    }

    static int? OptInt(JsonElement e, string name) =>
        e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var i) ? i : null;

    static double? OptNum(JsonElement e, string name) =>
        e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number ? v.GetDouble() : null;

    static string Str(JsonElement e, string name) =>
        e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;

    /// <summary>字符串列表；有这个字段但不是字符串数组时报 "&lt;文件 / 路径&gt;.&lt;键&gt; 必须是字符串列表"。</summary>
    static List<string> StrList(JsonElement e, string name, string path = null)
    {
        if (e.ValueKind != JsonValueKind.Object || !e.TryGetProperty(name, out var v) || v.ValueKind == JsonValueKind.Null) return new List<string>();
        if (v.ValueKind != JsonValueKind.Array || v.EnumerateArray().Any(x => x.ValueKind != JsonValueKind.String))
            throw new InvalidDataException(path == "mod.json" ? $"mod.json {name} 必须是字符串列表" : $"client.json {(path == null ? "" : path + ".")}{name} 必须是字符串列表");
        return v.EnumerateArray().Select(x => x.GetString()).ToList();
    }

    /// <summary>{键: 文本}（名称 / 说明 / 网格表…）；不是字符串的值跳过。</summary>
    static Dictionary<string, string> StrMap(JsonElement e, string name)
    {
        var map = new Dictionary<string, string>();
        if (e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Object)
            foreach (var p in v.EnumerateObject())
                if (p.Value.ValueKind == JsonValueKind.String) map[p.Name] = p.Value.GetString();
        return map;
    }
}
