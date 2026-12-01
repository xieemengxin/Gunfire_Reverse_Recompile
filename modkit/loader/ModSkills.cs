// @skill（从零写的主动技能）在客户端的一半：
//   表行   —— careerpfdata 补一行从零构造的 attackdataclass（GetAllSkillData 取不到就空引用；SID 在 9001–9999 时禁止类型取它的 FobidType），
//            skillinfo 补一行（技能期间的禁止规则；没有这行每次放技能都会刷错误日志）；
//   委托   —— CSkillLoad.m_SkillAction / m_SkillEnd / m_SkillHalt[sid] 指向通用解释器：按 client.json 的节点图建同号节点
//            （节点 i：m_SID = i，序号 0，节点号 i << 8，与逻辑层生成的节点类一一对应），本机施放调 EnableCtrl（并把蓄力比例写进节点数据），
//            别人施放的调 EnableShow；表现时间线只在本机施放时执行；结束 / 打断时恢复武器、镜头。
//   怪物技能（host="monster"，MonsterSkill.cs / MonsterSkillRun.cs）：只登记委托与 SkillManager.SkillCanShowNum，不补表行；
//            怪物 AI 在逻辑层施放，每个客户端都按服务器节点数据 EnableShow，表现时间线在每个客户端执行（for 缺省 all）。
// 每个回调都 try/catch 并记日志（关键字 GFDIAG skill）。
using System;
using System.Collections.Generic;
using System.IO;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using SkillBolt;
using UnityEngine;

namespace GFMod.Loader;

static class SkillDiag
{
    static readonly DiagLimiter limiter = new();

    public static void Log(string key, string text, int max = 20)
    {
        if (limiter.Allow(key, max)) Plugin.L.LogMessage($"GFDIAG {text}");
    }

    public static void Error(string where, Exception e) => Plugin.L.LogError($"GFDIAG skill error {where}: {e}");
}

static class ModSkills
{
    static Dictionary<int, SkillRow> rows;
    static readonly Dictionary<IntPtr, SkillRun> runs = new();
    static bool registered;

    /// <summary>run 是否仍是它的技能对象的当前施放（武器连发复用技能对象时，新的施放会顶掉旧的）。</summary>
    public static bool IsCurrent(SkillRun run)
    {
        try { return run != null && run.Skill != null && runs.TryGetValue(run.Skill.Pointer, out var cur) && ReferenceEquals(cur, run); }
        catch { return false; }
    }

    public static Dictionary<int, SkillRow> Rows
    {
        get
        {
            if (rows != null) return rows;
            rows = new Dictionary<int, SkillRow>();
            if (Plugin.Active)
                foreach (var mod in Plugin.Scan.Mods)
                foreach (var k in mod.Skills)
                    rows[k.Sid] = k;
            return rows;
        }
    }

    public static SkillRow Find(int sid) => Rows.TryGetValue(sid, out var r) ? r : null;

    /// <summary>本机正在放、此刻阻塞 row 的 mod 技能（按它的 blocking / cancel_by，见 SkillMath.Block）；没有返回 null。</summary>
    public static SkillRun BlockingRun(SkillRow row)
    {
        var now = Time.time;
        foreach (var r in runs.Values)
            if (r.Ctrl && !r.Finished && !r.Row.IsWeapon && !row.IsWeapon && SkillMath.Block(r.Row.Sid, r.Row.Blocking, r.Row.CancelBy, r.Row.Charges, now - r.Born, row.Sid) == BlockDecision.Block)
                return r;
        return null;
    }

    /// <summary>新技能 row 放出前：可被它打断的本机技能走 Halt（SkillHalt(true, false)：本机收尾，并发 C2GSHaltAction 给逻辑层）。</summary>
    public static void InterruptFor(SkillRow row)
    {
        var now = Time.time;
        var victims = new List<SkillRun>();
        foreach (var r in runs.Values)
            if (r.Ctrl && !r.Finished && !r.Row.IsWeapon && !row.IsWeapon && SkillMath.Block(r.Row.Sid, r.Row.Blocking, r.Row.CancelBy, r.Row.Charges, now - r.Born, row.Sid) == BlockDecision.Interrupt)
                victims.Add(r);
        foreach (var r in victims)
        {
            SkillDiag.Log($"skill-interrupt-{r.Row.Sid}-{row.Sid}", $"skill interrupt old={r.Row.Sid} by={row.Sid} age={now - r.Born:0.00}", 20);
            try { r.Skill.SkillHalt(true, false); }
            catch (Exception e) { SkillDiag.Error($"interrupt sid={r.Row.Sid}", e); }
            r.Finish("interrupted");
        }
    }

    /// <summary>本机正在放的、不是 sid 的 mod 技能（sid 为 0 时任何技能都算）。</summary>
    public static bool BusyLocalOther(int sid)
    {
        foreach (var r in runs.Values)
            if (r.Ctrl && !r.Finished && !r.Row.IsWeapon && r.Row.Sid != sid) return true;      // 开枪（武器技能）不算"正在放技能"
        return false;
    }

    /// <summary>本机正在放的 mod 技能（一次只放一个）。</summary>
    public static bool BusyLocal
    {
        get
        {
            foreach (var r in runs.Values)
                if (r.Ctrl && !r.Finished && !r.Row.IsWeapon) return true;
            return false;
        }
    }

    // ---- 表行 ----
    static readonly HashSet<IntPtr> ownRowObjects = new();     // 我们补进表里的行对象（按 il2cpp 指针认）

    static bool OwnedRow(DataHelper.attackdataclass r) => r != null && ownRowObjects.Contains(r.Pointer);

    /// <summary>表行是我们补的 @skill 行：返回它的 @skill；游戏自己的行（或 null）返回 null。</summary>
    public static SkillRow OwnSkill(DataHelper.attackdataclass r) => OwnedRow(r) ? Find(r.ID) : null;

    /// <summary>
    ///     补 attackdataclass 行。weaponTable = false：英雄技能进 careerpfdata / throwdata（原有行为）；true：武器技能（kind != active）进 attackdata，
    ///     与原版武器技能 9002 等同一张表（射击方式类 SetPerformCD / ShootCanAttack 按 GetAllSkillData 取行）。
    /// </summary>
    public static void InjectAttackRows(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> table, string source, Func<int, bool> only = null,
                                        bool weaponTable = false)
    {
        if (!Plugin.Active || table == null || Rows.Count == 0) return;
        try
        {
            var lang = ClientTables.CurrentLanguageCode();
            var added = 0;
            foreach (var row in Rows.Values)
            {
                if (only != null && !only(row.Sid)) continue;
                if (!MonsterSkillMath.Plan(row).TableRows) continue;          // 怪物技能不补表行（GetAllSkillData 取不到时游戏给缺省行）
                if (row.IsWeapon != weaponTable) continue;
                if (table.ContainsKey(row.Sid))
                {
                    // 表里已有这一行：是我们自己先前补的就跳过；否则是游戏的行（技能号被游戏占用），mod 技能的图标 / 说明 / 禁止规则会用游戏的
                    if (!OwnedRow(table[row.Sid]))
                    {
                        SkillDiag.Log($"skill-table-taken-{source}-{row.Sid}", $"skill table {source}: SID {row.Sid} already has a game row (number used by the game; pick a free SID — the SDK build checks this)", 1);
                        Plugin.L.LogError($"mod 技能 {row.Sid} 的号在客户端表 {source} 里已被游戏占用：图标、说明、禁止规则会用游戏的行。请换空号（gfmod build 会检查）");
                    }

                    continue;
                }

                var r = NewAttackRow(row, lang);
                ownRowObjects.Add(r.Pointer);
                table[row.Sid] = r;
                added++;
            }

            if (added > 0) SkillDiag.Log("skill-table-" + source, $"skill table {source}: added {added} rows ({string.Join(",", Rows.Keys)})", 3);
        }
        catch (Exception e)
        {
            SkillDiag.Error("table " + source, e);
        }
    }

    public static void InjectSkillInfo(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> table, string source)
    {
        if (!Plugin.Active || table == null || Rows.Count == 0) return;
        try
        {
            var lang = ClientTables.CurrentLanguageCode();
            foreach (var row in Rows.Values)
            {
                if (table.ContainsKey(row.Sid) || !MonsterSkillMath.Plan(row).SkillInfo) continue;
                var info = new DataHelper.skillinfoclass();
                info.ID = row.Sid;
                info.Name = Text(row.Name, lang) ?? row.Sid.ToString();
                info.ForbidRule = row.ForbidRule;
                info.BreakInRule = new Il2CppSystem.Collections.Generic.List<int>();
                info.PassRule = new Il2CppSystem.Collections.Generic.List<int>();
                info.ShieldWarning = 0;
                table[row.Sid] = info;
            }
        }
        catch (Exception e)
        {
            SkillDiag.Error("skillinfo " + source, e);
        }
    }

    static DataHelper.attackdataclass NewAttackRow(SkillRow row, string lang)
    {
        // 所有集合字段都初始化：游戏里有遍历它们的地方，留 null 会空引用
        var r = new DataHelper.attackdataclass();
        DataHelper.SCommonProp prop;
        r.ID = row.Sid;
        r.Name = Text(row.Name, lang) ?? row.Sid.ToString();
        r.Desc = Text(row.Desc, lang) ?? "";
        r.SimpleDesc = "";
        r.VideoPath = "";
        r.DamageType = "DAM_TYPE_NORMAL";
        r.EatBullet = 0;
        r.FobidType = 1013;                       // FORBID_USECAREERPF：眩晕 / 沉默时不能放（_skillspec.DEFAULT_CHECK_FORBID）
        r.SecondaryPerformCD = 0;
        r.AttackSpeedRatio = 0;
        r.SkillDis = 0;
        r.IconID = ModIcons.SkillIconId(row.Sid);    // icondata 里有这一行（ModIcons）：选人界面 / 背包技能页按它取图标，缺行空引用
        r.SyncPerformCnt = 0;
        r.PerformType = "";
        r.PassRule = new Il2CppSystem.Collections.Generic.List<int>();
        prop = new DataHelper.SCommonProp();
        prop.CoolingTime = (int)Math.Round(row.Cooldown * 100);
        prop.Radius = 0;
        prop.Duration = 0;
        prop.Atk = 0;
        prop.ErrorRate = 0;
        var common = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SCommonProp>();
        common[0] = prop;
        r.CommonProp = common;
        r.ExAddSkill = new Il2CppSystem.Collections.Generic.List<int>();
        r.CareerPerformSubType = 1;
        r.HurtTypeLst = new Il2CppSystem.Collections.Generic.List<int>();
        r.CanHitFlaw = 0;
        r.MaxPFBullet = 0;
        r.UsePFBullet = 0;
        r.PerformProp = new Il2CppSystem.Collections.Generic.Dictionary<string, int>();
        r.IsInitiative = 0;
        r.HitExtraSkill = new Il2CppSystem.Collections.Generic.List<int>();
        if (row.IsWeapon)
        {
            // 武器技能：照原版 9002 / 9505 / 9402 的行（EatBullet = 每发扣弹，FobidType 1001 = 开火禁止类，PerformType 决定射击 / 蓄力 / 持续）
            r.EatBullet = row.BulletUse;
            r.FobidType = 1001;
            r.PerformType = row.PfType ?? "PF_TYPE_SHOOT";
            r.CanHitFlaw = 1;
            r.CareerPerformSubType = 0;
            r.IconID = 0;
            r.PerformProp["ChargeTime"] = 0;
            prop.CoolingTime = 0;
        }

        return r;
    }

    public static string Text(Dictionary<string, string> texts, string lang) => LangFallback.Pick(texts, lang);

    // ---- 委托 ----
    public static void ResetRegistration() => registered = false;

    /// <summary>幂等。CSkillLoad.Init 之后（或第一次 DoAction 之前）把每个 @skill 的三个委托指向解释器。</summary>
    public static void Register(string when)
    {
        if (!Plugin.Active || Rows.Count == 0) return;
        EnsureShowNum(when);
        if (registered) return;
        try
        {
            var act = CSkillLoad.m_SkillAction;
            var end = CSkillLoad.m_SkillEnd;
            var halt = CSkillLoad.m_SkillHalt;
            if (act == null || end == null || halt == null) return;    // 游戏还没初始化到这一步
            foreach (var row in Rows.Values)
            {
                var plan = MonsterSkillMath.Plan(row);
                if (!plan.Delegates) continue;
                if (plan.KeepVanilla && act.ContainsKey(row.Sid))
                {
                    // Init 之后字典里已有的都是游戏自己的委托：怪物技能的号被原版占了，覆盖会把原版怪物的这个技能改坏
                    SkillDiag.Log($"skill-register-taken-{row.Sid}", $"skill register sid={row.Sid} host={row.Host}: SID already has a game delegate, not registered (pick a free SID)", 1);
                    Plugin.L.LogError($"mod 怪物技能 {row.Sid} 的号在客户端已有原版技能委托：没有登记（请换空号）");
                    continue;
                }

                act[row.Sid] = (CSkillLoad.SkillAction)(Action<CSkillBase>)OnAction;
                end[row.Sid] = (CSkillLoad.SkillAction)(Action<CSkillBase>)OnEnd;
                halt[row.Sid] = (CSkillLoad.SkillAction)(Action<CSkillBase>)OnHalt;
            }

            RegisterCacheIndex();

            registered = true;
            SkillDiag.Log("skill-register", $"skill register when={when} sids={string.Join(",", Rows.Keys)}", 5);
        }
        catch (Exception e)
        {
            SkillDiag.Error("register " + when, e);
        }
    }

    /// <summary>
    ///     per_trajectory 的武器技能：同原版 p9002 在 CSkillLoad.m_SkillCacheIndex 里登记 [SKILLCACHE_EXTRATRAJECTORY]，客户端施放时按 Trajectory 的小数部分
    ///     掷出"额外弹丸"、随技能缓存报给逻辑层（逻辑层 GetSkillCacheIndex 同值），两层的 GetTrajectory 因此同数。登记不上时两层都是 0 个额外弹丸（仍一致）。
    /// </summary>
    static void RegisterCacheIndex()
    {
        try
        {
            var cache = CSkillLoad.m_SkillCacheIndex;
            if (cache == null) return;
            var sids = new List<int>();
            foreach (var row in Rows.Values)
            {
                if (!MonsterSkillMath.Plan(row).CacheIndex) continue;        // per_trajectory 的武器技能
                cache[row.Sid] = (CSkillLoad.SkillCacheAction)(Func<CSkillBase, Il2CppSystem.Collections.Generic.List<ServerDefine.SkillCacheIndex>>)ExtraTrajectoryIndex;
                sids.Add(row.Sid);
            }

            if (sids.Count > 0) SkillDiag.Log("fire-cacheindex", $"fire cache-index register sids={string.Join(",", sids)} index=EXTRATRAJECTORY", 3);
        }
        catch (Exception e)
        {
            SkillDiag.Error("register cache index", e);
        }
    }

    static bool showNumDone;

    /// <summary>
    ///     怪物技能的同时显示上限（SkillManager.SkillCanShowNum[sid]，静态构造里建、之后不重建）：IgnoreS2CSkill 在同一只怪已有这么多个实例在跑时
    ///     丢掉新的施放包（缺省 5）。幂等；字典还没建（SkillManager 未初始化）时下次再试（Register / 每帧 Tick）。
    /// </summary>
    static void EnsureShowNum(string when)
    {
        if (showNumDone) return;
        var any = false;
        foreach (var row in Rows.Values) any |= MonsterSkillMath.Plan(row).ShowNum != null;
        if (!any)
        {
            showNumDone = true;       // 没有怪物技能：不碰 SkillManager（英雄技能的行为不变）
            return;
        }

        try
        {
            var d = SkillManager.SkillCanShowNum;
            if (d == null) return;
            var set = new List<string>();
            foreach (var row in Rows.Values)
            {
                if (MonsterSkillMath.Plan(row).ShowNum is not int want) continue;
                int? cur = d.ContainsKey(row.Sid) ? d[row.Sid] : null;
                if (MonsterSkillMath.ShowNumToWrite(cur, want) is not int w) continue;
                d[row.Sid] = w;
                set.Add($"{row.Sid}={w}");
            }

            showNumDone = true;
            if (set.Count > 0) SkillDiag.Log("skill-shownum", $"skill show-num when={when} {string.Join(",", set)}", 3);
        }
        catch (Exception e)
        {
            showNumDone = true;
            SkillDiag.Error("show-num " + when, e);
        }
    }

    static Il2CppSystem.Collections.Generic.List<ServerDefine.SkillCacheIndex> ExtraTrajectoryIndex(CSkillBase skill)
    {
        var l = new Il2CppSystem.Collections.Generic.List<ServerDefine.SkillCacheIndex>();
        l.Add(ServerDefine.SkillCacheIndex.SKILLCACHE_EXTRATRAJECTORY);
        return l;
    }

    static void OnAction(CSkillBase skill)
    {
        try
        {
            var row = Find(skill.SkillID);
            if (row == null) return;
            var ctrl = skill.IsCtrl;
            if (row.IsMonster && ctrl)
            {
                // 怪物技能只由逻辑层施放，客户端不该是本机控制；按表现处理（EnableShow）
                SkillDiag.Log("skill-monster-ctrl-" + row.Sid, $"skill monster sid={row.Sid} att={skill.AttID}: unexpected IsCtrl=true, showing only", 3);
                ctrl = false;
            }
            var charge = ctrl ? SkillInput.TakePendingCharge(row.Sid) : 0;
            var run = new SkillRun(row, skill, ctrl, charge);
            if (ctrl)
            {
                run.MarkPoint = SkillInput.TakePendingAim(row.Sid);      // 这次按住（技能的 aim 指示器）松开时定下的落点：每次施放一份
                run.FromHold = SkillInput.TakePendingHold(row.Sid);      // 放出它的那次按住：until=end 的 fov 转给这次施放
            }
            runs[skill.Pointer] = run;
            SkillDiag.Log("skill-action-" + row.Sid, $"skill action sid={row.Sid} ctrl={ctrl} act={skill.ActNum} att={skill.AttID} charge={charge:0.000}{(row.IsMonster ? " host=monster" : "")}", 10);
            if (row.IsWeapon) SkillDiag.Log($"fire-action-{row.Sid}-{ctrl}", $"fire action sid={row.Sid} kind={row.Kind} ctrl={ctrl} act={skill.ActNum} att={skill.AttID} per_trajectory={row.PerTrajectory}", 30);
            if (ctrl) ModCrosshair.OnCast(run, row.Sid);      // 形态准星松手后保持（until = land / end）归属到这次施放（节点开始之前）
            run.Start();
        }
        catch (Exception e)
        {
            SkillDiag.Error("action", e);
        }
    }

    static void OnEnd(CSkillBase skill) => Finish(skill, "end");

    static void OnHalt(CSkillBase skill) => Finish(skill, "halt");

    static void Finish(CSkillBase skill, string why)
    {
        try
        {
            if (skill == null || !runs.TryGetValue(skill.Pointer, out var run)) return;
            runs.Remove(skill.Pointer);
            run.Finish(why);
        }
        catch (Exception e)
        {
            SkillDiag.Error("finish " + why, e);
        }
    }

    /// <summary>
    ///     每帧：推进延时步骤；结束委托一直没来的技能按它的收尾秒数收尾（SkillTimeout：timeout= 或 max(max_time + 2, 20)，逻辑层同一个数）；
    ///     不超时的（按住决定时长的武器技能）跟着技能对象：对象被别的技能占用（SkillID 变了）时收尾。
    /// </summary>
    public static void Tick(float now)
    {
        if (!showNumDone && Plugin.Active && Rows.Count > 0) EnsureShowNum("tick");
        if (runs.Count == 0) return;
        List<(IntPtr Key, string Why)> stale = null;
        foreach (var kv in runs)
        {
            var run = kv.Value;
            run.Tick(now);
            if (SkillTimeout.Expired(run.TimeoutSeconds, run.Clock, now)) (stale ??= new()).Add((kv.Key, "timeout"));
            else if (run.TimeoutSeconds == null && run.Gone()) (stale ??= new()).Add((kv.Key, "gone"));
        }

        if (stale == null) return;
        foreach (var (k, why) in stale)
        {
            var run = runs[k];
            runs.Remove(k);
            SkillDiag.Log($"skill-timeout-{run.Row.Sid}-{why}", $"skill {why} sid={run.Row.Sid} after={now - run.Born:0.0}s limit={SkillTimeout.Describe(run.TimeoutSeconds)} " +
                                                                 $"max_time={(run.Row.HasMaxTime ? run.Row.MaxTime?.ToString("0.##") ?? "held" : "-")} ctrl={run.Ctrl}", 20);
            run.Finish(why);
        }
    }

    /// <summary>离开战斗：所有还在跑的技能都收尾。</summary>
    public static void ClearAll(string why)
    {
        foreach (var run in new List<SkillRun>(runs.Values)) run.Finish(why);
        runs.Clear();
        Telegraphs.Clear(why);
    }
}

/// <summary>一次施放：按节点图依次建节点（上一个结束时建下一个），执行表现时间线，结束时恢复。</summary>
sealed partial class SkillRun : IPresentGroup
{
    public readonly SkillRow Row;
    public readonly CSkillBase Skill;
    public readonly bool Ctrl;
    public double Charge;          // 英雄技能：按住蓄力的比例；kind="charge"：Charge 节点结束时按蓄力等级定下（量化后与逻辑层同值）
    public readonly float Born;
    public float Clock;            // 超时从这一刻算起：施放开始；怪物技能 repeat_from 每走一遍重新计时
    public readonly double? TimeoutSeconds;   // 收尾秒数（SkillTimeout）；null = 不超时
    public bool Finished;

    readonly List<(float At, SkillStep Step, string Where)> later = new();
    readonly Dictionary<int, int> hits = new();
    bool jumpUsed;
    public HoldToken FromHold;     // 放出这次施放的按住（hold 时间线里 until=end 的 fov 转给施放）
    public bool Closed => Finished;
    public readonly HandOwner Hand;    // 本机施放：技能手持有栈里的拥有者（HandAnim；被打断时只在它在栈顶时复位，收尾步骤没被之后的拥有者接手才执行）
    bool closing;                  // 正在收尾（Finish）：此时执行的 hand_anim（end 时间线、补放的延时步骤）是收尾步骤
    float? savedGravity;           // 悬停节点（Timer hover）改过本机重力：节点结束 / 技能结束时还原
    bool hovering;
    public Vector3? LastDashDir;   // 最近一次 JumpAttack 的方向（DirectPos facing="dash" 用）
    public readonly Dictionary<int, Vector3> NodeEnds = new();
    public readonly Dictionary<int, List<Vector3>> NodeHits = new();     // 霰弹：每发命中敌人的点（at="hits" 的表现）
    public readonly Dictionary<int, List<Vector3>> NodeRays = new();     // 霰弹：每发的终点（曳光）
    readonly Dictionary<int, (Vector3 Dir, float Speed, float Carry, bool Air)> dashes = new();   // 突进节点：结束时保留动量用
    readonly Dictionary<int, (Vector3 From, float Want, string Clamp)> moves = new();   // 受控位移节点：起点、期望距离、路径保护收短的原因（日志 move result）
    bool moveForbidden;                                         // 受控位移期间禁了移动输入（CActionBase.ForbidOp）

    /// <summary>
    ///     受控位移（WinkPos / JumpAttack / JumpCrash）期间忽略玩家的移动输入：游戏的 ForbidOp(skill, 禁移动, 禁转向) 把本次施放的 ActNum
    ///     放进 CharacterMotionManager.clientForbidMove，Idle / Move / Jump 状态与吸附速度在 IsForbidMove() 时把移动方向当 0。
    ///     不禁转向（视角照常）。节点结束、技能结束（含打断 / 超时）都解除。
    /// </summary>
    void ForbidMove(bool on, string why)
    {
        if (on == moveForbidden || Skill == null) return;
        try
        {
            CActionBase.ForbidOp(Skill, on, false);
            moveForbidden = on;
            SkillDiag.Log($"skill-forbidmove-{Row.Sid}-{on}", $"skill move-input {(on ? "off" : "on")} sid={Row.Sid} why={why}", 10);
        }
        catch (Exception e)
        {
            SkillDiag.Error($"sid={Row.Sid} forbid move", e);
        }
    }

    void BeginMove(int i, Vector3 from, float want, string clamp)
    {
        moves[i] = (from, want, clamp);
        ForbidMove(true, $"node{i}");
    }

    void EndMove(int i, string kind)
    {
        if (!moves.TryGetValue(i, out var m)) return;
        moves.Remove(i);
        ForbidMove(false, $"node{i}-end");
        var to = CArgBase.CrtArgSelfPos(Skill);
        var actual = (to - m.From).magnitude;
        hits.TryGetValue(i, out var nh);
        var reason = SkillMath.MoveShortReason(m.Want, actual, nh, m.Clamp);
        SkillDiag.Log($"skill-move-{Row.Sid}-{i}", $"skill move result sid={Row.Sid} node={i} kind={kind} want={m.Want:0.0} actual={actual:0.0} reason={reason}", 40);
    }   // 各节点的终点：射线命中点 / 范围检测中心 / 冲刺结束时的位置（prev_end 与表现步骤 at="end" 用）
    float startY = float.NaN, maxY = float.NaN;                  // 施放期间自己的最高点（日志 rise=）
    const float HoverOrbitPeriod = 0.5f;   // 悬停保活小圈的周期（秒）
    float hoverT0;

    static float orbitRadius = -1;

    /// <summary>保活小圈的半径：HeroMoveNet.minMoveDis 的 0.6 倍（一周内相对起点最远 1.2 倍，超过阈值即发一包）；读不到时 3 厘米。</summary>
    static float OrbitRadius()
    {
        if (orbitRadius > 0) return orbitRadius;
        var min = 0.05f;
        try { min = CharacterMotionManager.HMNet?.minMoveDis ?? 0.05f; }
        catch { }
        orbitRadius = Math.Max(0.02f, Math.Min(0.3f, min * 0.6f));
        SkillDiag.Log("skill-hover-orbit", $"skill hover keepalive minMoveDis={min:0.000} orbit-radius={orbitRadius:0.000} period={HoverOrbitPeriod}", 3);
        return orbitRadius;
    }
    public Vector3? MarkPoint;     // 落点圈（Timer mark>0）定下的点：JumpAttack toward="mark" 朝它

    public SkillRun(SkillRow row, CSkillBase skill, bool ctrl, double charge)
    {
        Row = row;
        Skill = skill;
        Ctrl = ctrl;
        Charge = charge;
        Born = Clock = Time.time;
        TimeoutSeconds = SkillTimeout.Seconds(row);
        if (ctrl && !row.IsMonster) Hand = HandAnim.NewCast(row.Sid);
    }

    /// <summary>不超时的施放：技能对象已经被别的技能拿去用了（SkillID 不再是它）。</summary>
    public bool Gone()
    {
        try { return Skill == null || Skill.SkillID != Row.Sid; }
        catch { return true; }
    }

    public void Start()
    {
        if (Ctrl)
        {
            var t = CharacterMotionManager.HeroTran;
            if (t != null) startY = maxY = t.position.y;
            if (Hand != null) HandAnim.AdoptHold(Row.Sid, Hand);      // 按住阶段（hold 时间线）切的姿势转给这次施放：被打断时由它收尾
            if (FromHold != null) Present.FovAdopt(FromHold, this);    // 按住阶段 until=end 的视野偏移跟着这次施放
        }

        Steps(Row.Show, "start", "skill");
        SpawnNode(0, 0);
    }

    /// <summary>建第 i 个节点：per_trajectory 的分叉节点按游戏的弹丸数（CArgBase.GetTrajectory，与逻辑层 cl_action.GetTrajectory 同源）建多条链，否则沿用链号。</summary>
    void SpawnNode(int i, int chain)
    {
        if (Finished || i >= Row.Nodes.Count) return;
        if (Row.IsWeapon && Row.PerTrajectory && i == SkillMath.FanIndex(Row.Kind))
        {
            var raw = 1;
            try { raw = CArgBase.GetTrajectory(Skill); }
            catch (Exception e) { SkillDiag.Error($"sid={Row.Sid} GetTrajectory", e); }
            var count = SkillMath.TrajectoryCount(raw);
            SkillDiag.Log($"fire-fan-{Row.Sid}-{Ctrl}", $"fire fan sid={Row.Sid} node={i} trajectory={raw} chains={count} ctrl={Ctrl}", 20);
            for (var k = 0; k < count; k++) StartNode(i, k);
            return;
        }

        StartNode(i, chain);
    }

    void StartNode(int i, int chain = 0)
    {
        if (Finished || i >= Row.Nodes.Count) return;
        var n = Row.Nodes[i];
        var key = SkillMath.ChainKey(chain, i);
        CCartoonBase c;
        switch (n.Kind)
        {
            case "WinkPos":
            {
                var w = new WinkPosCartoon();
                w.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", key, () => EnableWink(key, n, w)));
                c = w;
                break;
            }
            case "DirectPos":
            {
                var d = new DirectPosCartoon();
                d.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", key, () => EnableDirect(key, n, d)));
                c = d;
                break;
            }
            case "RayCast":
            {
                var r = new RayCastCartoon();
                r.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", key, () => EnableRay(key, n, r)));
                r.m_HitStaticAct = (Il2CppSystem.Action)(Action)(() => SkillDiag.Log($"skill-hitstatic-{Row.Sid}-{i}", $"skill node hit-static sid={Row.Sid} node={i} chain={chain}", 10));
                c = r;
                break;
            }
            case "JumpCrash":
            {
                var j = new JumpCrashCartoon();
                j.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", i, () => EnableJumpCrash(i, n, j)));
                j.m_TriggerAct = (Il2CppSystem.Action)(Action)(() => SkillDiag.Log($"skill-trigger-{Row.Sid}-{i}", $"skill node trigger sid={Row.Sid} node={i} kind=JumpCrash (past apex)", 5));
                c = j;
                break;
            }
            case "JumpAttack":
            {
                var ja = new JumpAttackCartoon();
                ja.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", i, () => EnableJumpAttack(i, n, ja)));
                c = ja;
                break;
            }
            case "Projectile":
            case "Charge":
            case "Beam":
                c = NewFireNode(i, chain, key, n);
                if (c == null) return;
                break;
            case "MonsterDash":
            {
                var md = new MonsterDashCartoon();
                md.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", key, () => EnableMonsterDash(key, n, md)));
                c = md;
                break;
            }
            case "Custom":
            {
                // mod 的 C# 插件实现的节点（docs/csharp_plugins.md）：载体是 Timer（两层同号同时长），插件在载体存活期间驱动表现、上报命中
                var ct = new TimerCartoon();
                ct.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", key, () => EnableCustom(key, chain, n, ct)));
                c = ct;
                break;
            }
            case "Timer":
            {
                var t = new TimerCartoon();
                t.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", i, () => EnableTimer(i, n, t)));
                t.m_TriggerAct = (Il2CppSystem.Action)(Action)(() => SkillDiag.Log($"skill-trigger-{Row.Sid}-{i}", $"skill node trigger sid={Row.Sid} node={i}", 5));
                c = t;
                break;
            }
            default:
                SkillDiag.Log("skill-kind-" + n.Kind, $"skill node unknown kind={n.Kind} sid={Row.Sid}", 3);
                return;
        }

        c.m_SID = i;
        if (Row.IsMonster) nodeCartoons[key] = c;      // 怪物技能：表现步骤 at="node" / 预警圈读它的服务器节点数据（起点 / 终点）
        c.m_HitAct = (Il2CppSystem.Action)(Action)(() => Guard("Hit", key, () => OnHit(key, n)));
        c.m_EndAct = (Il2CppSystem.Action)(Action)(() => Guard("End", key, () => OnNodeEnd(key, n, c)));
        // casting：英雄 / 武器技能按技能种类与序号；怪物技能按节点的 casting 参数（逻辑层 _skillspec.node_casting(host="monster") 同值）
        var casting = Row.IsMonster ? MonsterSkillMath.NodeCasting(n) : SkillMath.NodeCasting(Row.Kind, i);
        c.Init(Skill, c, casting, chain);
        if (Row.IsMonster)
        {
            // 节点号 = (m_SID << 8) + 这个节点第几次建（CCartoonBase.Init 按 GetCartoonIndex 计）：repeat_from 再建的节点与逻辑层同号，按它取服务器的节点数据
            var nodeId = -1;
            try { nodeId = c.m_NodeID; }
            catch { }
            SkillDiag.Log($"skill-node-{Row.Sid}-{i}-{monsterPasses}", $"skill node init sid={Row.Sid} node={i} kind={n.Kind} id={nodeId} pass={monsterPasses} casting={casting} ctrl={Ctrl} host=monster", 10);
        }
        else SkillDiag.Log($"skill-node-{Row.Sid}-{i}", $"skill node init sid={Row.Sid} node={i} kind={n.Kind} id={SkillMath.NodeId(i)} ctrl={Ctrl}", 10);
        if (Row.IsWeapon) SkillDiag.Log($"fire-node-{Row.Sid}-{i}-{Ctrl}", $"fire node init sid={Row.Sid} node={i} chain={chain} kind={n.Kind} casting={casting} ctrl={Ctrl}", 30);
    }

    void Guard(string what, int i, Action body)
    {
        try { body(); }
        catch (Exception e) { SkillDiag.Error($"sid={Row.Sid} node={i} {what}", e); }
    }

    static Il2CppSystem.Collections.Generic.List<float> Args(params float[] values)
    {
        var l = new Il2CppSystem.Collections.Generic.List<float>();
        foreach (var v in values) l.Add(v);
        return l;
    }

    static GO_ENUM.OBJ_TYPE Target(SkillNodeRow n) =>
        n.Str.TryGetValue("target", out var t) && t == "all" ? GO_ENUM.OBJ_TYPE.OBJ_ALL : GO_ENUM.OBJ_TYPE.OBJ_ENEMY;

    bool Flag(SkillNodeRow n, string name) => Ctrl ? SkillMath.FlagMine(n, name) : SkillMath.Flag(n, name);     // 布尔参数：觉醒修正同 V，只算自己放的

    float V(SkillNodeRow n, string name, double fallback = 0) =>
        (float)(Ctrl ? SkillMath.ValueMine(n, name, Charge, fallback, WeaponAttr) : SkillMath.Value(n, name, Charge, fallback, WeaponAttr));     // 觉醒修正只算自己放的

    /// <summary>准星的水平方向（拿不到时用角色朝向）。</summary>
    Vector3 AimFlat()
    {
        var dir = CArgBase.CalCameraDir(Skill, true);
        dir.y = 0;
        if (dir.sqrMagnitude < 1e-6f && Skill.AttTran != null) dir = Skill.AttTran.forward;
        dir.y = 0;
        return dir.sqrMagnitude < 1e-6f ? Vector3.forward : dir.normalized;
    }

    static bool Airborne()
    {
        try { return !(CharacterMotionManager.HMMJS?.IsGrounded() ?? true); }
        catch { return false; }
    }

    /// <summary>"释放时人在空中"随节点数据报给逻辑层（Dict[AirKey] = 1），逻辑层把 air_speed_scale 乘进同号节点的速度，两层速度一致。</summary>
    static void MarkAir(CCartoonBase c)
    {
        var send = c.m_NetSend;
        if (send != null) send.SetDictData(SkillMath.AirKey, 1);
    }

    void MarkCharge(CCartoonBase c)
    {
        // 蓄力比例随节点数据报给逻辑层（Dict[ChargeKey] = 千分比），逻辑层的同号节点按它插值参数
        var send = c.m_NetSend;
        if (send != null) send.SetDictData(SkillMath.ChargeKey, SkillMath.ToWire(Charge));
    }

    void EnableWink(int i, SkillNodeRow n, WinkPosCartoon w)
    {
        var sphere = !n.Str.TryGetValue("shape", out var sh) || sh != "line";
        var args = sphere ? Args(V(n, "radius", 1.2)) : Args();
        var ignore = new Il2CppSystem.Collections.Generic.List<ServerDefine.FightType>();
        var shape = sphere ? GO_ENUM.ATT_SHAPE.ATT_SHAPE_SPHERE : GO_ENUM.ATT_SHAPE.ATT_SHAPE_LINE;
        var speed = V(n, "speed", 20);
        if (Ctrl)
        {
            MarkCharge(w);
            var dist = V(n, "distance", 5);
            var wdir = AimFlat();
            var airborne = Airborne();
            if (Flag(n, "pitch") && airborne)
            {
                var cam = CArgBase.CalCameraDir(Skill, false);      // 空中：沿准星方向（含俯仰）冲刺
                if (cam.sqrMagnitude > 1e-6f) wdir = cam.normalized;
            }

            if (airborne)
            {
                MarkAir(w);
                speed *= V(n, "air_speed_scale", 1);
                dist *= V(n, "air_distance_scale", 1);
            }

            Momentum.Cancel("dash");
            var self0 = CArgBase.CrtArgSelfPos(Skill);
            var safe = PathSafety.Clamp(self0, wdir, dist, out var blockedBy);
            if (safe < dist) SkillDiag.Log($"skill-safe-{Row.Sid}-{i}", $"skill dash clamp sid={Row.Sid} node={i} want={dist:0.0} safe={safe:0.0} by={blockedBy}", 20);
            var wantDist = dist;
            dist = Math.Max(0.5f, safe);
            var end = self0 + wdir * dist;
            NodeEnds[i] = end;
            var carry = (float)(airborne ? V(n, "carry_air", 0) : V(n, "carry_ground", 0));
            dashes[i] = (wdir, speed, carry, airborne);
            BeginMove(i, self0, (float)wantDist, safe < wantDist - 0.01 ? $"{blockedBy} safe={safe:0.0}" : null);
            SkillDiag.Log($"skill-dash-{Row.Sid}-{i}", $"skill dash sid={Row.Sid} node={i} airborne={airborne} speed={speed:0.0} dist={dist:0.0} carry={carry:0.00}", 20);
            w.EnableCtrl(Skill, end, 0f, speed, args, ignore, shape, V(n, "acceleration", 1), V(n, "decrease", 2), Target(n),
                         Flag(n, "stop_on_hit"), false, V(n, "up_speed"), false, 0f);
            SkillDiag.Log($"skill-init-{Row.Sid}-{i}", $"skill node InitSuccess sid={Row.Sid} node={i} kind=WinkPos ctrl=True dist={dist:0.00} speed={speed:0.00} airborne={airborne} dir={wdir} charge={Charge:0.000}", 10);
        }
        else
            w.EnableShow(Skill, 0f, speed, args, ignore, shape, V(n, "acceleration", 1), V(n, "decrease", 2), Target(n), Flag(n, "stop_on_hit"), false, V(n, "up_speed"));

        Steps(n.Show, "start", $"node{i}");
    }

    void EnableDirect(int i, SkillNodeRow n, DirectPosCartoon d)
    {
        var sector = n.Str.TryGetValue("shape", out var shp) && (shp == "sector" || shp == "arc");     // arc 按扇形检测（外半径），内半径以内由逻辑层筛掉；cone 按球（半径 = 长度）检测，扇形 + 近身圈由逻辑层筛
        var args = sector ? Args(V(n, "radius", 3), V(n, "height", 2), V(n, "angle", 90)) : Args(V(n, "radius", 3));   // 扇形两层都是 [半径, 高度, 全角]
        var shape = sector ? GO_ENUM.ATT_SHAPE.ATT_SHAPE_SECTOR : GO_ENUM.ATT_SHAPE.ATT_SHAPE_SPHERE;
        if (Ctrl)
        {
            MarkCharge(d);                         // 先写：DirectPos 在 EnableCtrl 里当场检测、可能当场结束
            var dir = AimFlat();
            if (n.Str.TryGetValue("facing", out var fc) && fc == "dash" && LastDashDir is Vector3 ld && new Vector3(ld.x, 0, ld.z).sqrMagnitude > 1e-4f)
                dir = new Vector3(ld.x, 0, ld.z).normalized;      // 朝本次突进的水平方向（冲击扇形 / 击退沿它）
            var center = CArgBase.CrtArgSelfPos(Skill);
            n.Str.TryGetValue("center", out var cen);
            if (cen == "front") center += dir * V(n, "offset");
            else if (cen == "prev_end" && i > 0)
            {
                // 上一个节点的终点：优先用我们自己记下的（射线命中点 / 最远处），没有再问游戏（GetEndPositionInCrt -> 节点的 GetFinal，节点已结束时可能还没更新）
                var game = CArgBase.GetEndPositionInCrt(Skill, i - 1);
                center = NodeEnds.TryGetValue(i - 1, out var mine) ? mine : game;
                SkillDiag.Log($"skill-prevend-{Row.Sid}-{i}", $"skill node prev_end sid={Row.Sid} node={i} ours={(NodeEnds.ContainsKey(i - 1) ? mine.ToString() : "-")} game={game}", 20);
            }
            NodeEnds[i] = center;
            SkillDiag.Log($"skill-init-{Row.Sid}-{i}", $"skill node InitSuccess sid={Row.Sid} node={i} kind=DirectPos ctrl=True shape={shp ?? "sphere"} near={V(n, "near", 1.5):0.0} radius={args[0]:0.00} center={cen ?? "self"} charge={Charge:0.000}", 10);
            Steps(n.Show, "start", $"node{i}");
            var multi = Flag(n, "multiple_explode");
            d.EnableCtrl(Skill, center, center + dir, args, shape, Target(n), Flag(n, "pierce_static"), Flag(n, "explosion"),
                         GO_ENUM.EXT_CHECK.CRT_EXTCHECK_NONE, multi, multi ? 10 : 0);       // explosion / multipleExplode：逻辑层 _skill._logic_args 同值
            if (Row.IsWeapon) SkillDiag.Log($"fire-boom-{Row.Sid}-{i}", $"fire blast sid={Row.Sid} key={i} center={center} radius={args[0]:0.00} explosion={Flag(n, "explosion")} multiple={multi}", 30);
        }
        else
        {
            var multi = Flag(n, "multiple_explode");
            d.EnableShow(Skill, args, shape, Target(n), Flag(n, "pierce_static"), Flag(n, "explosion"), multi, multi ? 10 : 0);
            NodeEnds[i] = SafeStart(d);           // 别人放的：爆炸中心由节点数据给（at="end" 的表现用）
            Steps(n.Show, "start", $"node{i}");
        }
    }

    const float RaySpeed = 500f;
    const int RayMask = unchecked((int)0xC0111811);   // 游戏 RayCastCartoon.UpdateCheckRay 在半径为 0 时用的掩码（层 0/4/11/12/16/20/30/31：场景、怪物）      // 与逻辑层 _skill.RAY_SPEED 同值；命中扫描（CRT_EXTCHECK_ONE_DISTANCE）一帧打完

    void EnableRay(int i, SkillNodeRow n, RayCastCartoon r)
    {
        var pierce = (int)Math.Round(V(n, "pierce", 1));
        var dist = V(n, "distance", 60);
        var radius = V(n, "radius", 0);
        if (Row.IsWeapon || Row.IsMonster)
        {
            EnableWeaponRay(i, n, r, pierce, dist, radius);      // 怪物的弹：按声明的速度飞（< 500 是有飞行时间的直线弹）、带弹体表现
            return;
        }

        if (Ctrl)
        {
            MarkCharge(r);
            var start = CArgBase.GetCameraCenterPosition(Skill, r);
            var end = CArgBase.GetSceneCenterPosition(Skill, r, false);
            var rdir = (end - start).sqrMagnitude > 1e-6f ? (end - start).normalized : AimFlat();
            // 终点自己算一遍（与游戏射线同一个掩码 RayMask：怪物、场景）：命中就是命中点，都没命中是最远射程处；DirectPos(center="prev_end") 与 at="end" 的表现用它
            string what = "none";
            Vector3 point;
            if (Physics.Raycast(start, rdir, out var hit, dist, RayMask))
            {
                point = hit.point;
                what = hit.collider != null ? $"{hit.collider.name}(layer {hit.collider.gameObject.layer})" : "collider";
            }
            else point = start + rdir * dist;
            NodeEnds[i] = point;
            var pellets = (int)Math.Round(V(n, "pellets", 1));
            if (pellets > 1)
            {
                // 霰弹的表现：与逻辑层同一个散布公式逐发打一条射线（只用于曳光与命中火花；伤害由逻辑层逐发结算）
                var rays = new List<Vector3>();
                var hitsAt = new List<Vector3>();
                for (var k = 0; k < pellets; k++)
                {
                    var (px, py, pz) = SkillMath.PelletDir(rdir.x, rdir.y, rdir.z, k, pellets, V(n, "spread", 4.5));
                    var pd = new Vector3((float)px, (float)py, (float)pz);
                    if (Physics.Raycast(start, pd, out var ph, dist, RayMask))
                    {
                        rays.Add(ph.point);
                        if (ph.collider != null && !SkillMath.IsSceneLayer(ph.collider.gameObject.layer)) hitsAt.Add(ph.point);     // 不是场景层（0/24/30/31）的就是打到了活物
                    }
                    else rays.Add(start + pd * dist);
                }

                NodeRays[i] = rays;
                NodeHits[i] = hitsAt;
                if (hitsAt.Count > 0) ModCrosshair.OnHit(Row.Sid, "pellets");      // 本地判定的弹丸命中：准星立刻闪（逻辑层的命中回来再闪一次）
                SkillDiag.Log($"skill-pellets-{Row.Sid}", $"skill pellets sid={Row.Sid} node={i} n={pellets} spread={V(n, "spread", 4.5):0.0} monster-hits={hitsAt.Count}", 20);
            }

            Steps(n.Show, "start", $"node{i}");
            r.EnableCtrl(Skill, start, start, end, Math.Max(1, pierce), dist, RaySpeed, Target(n), null, 0f, null, 0f, radius, 0f, 0, GO_ENUM.EXT_CHECK.CRT_EXTCHECK_ONE_DISTANCE);
            SkillDiag.Log($"skill-init-{Row.Sid}-{i}", $"skill node InitSuccess sid={Row.Sid} node={i} kind=RayCast ctrl=True dist={dist:0.0} pierce={pierce} start={start} dir={rdir} hit={what} end={point}", 40);
        }
        else
        {
            Steps(n.Show, "start", $"node{i}");
            r.EnableShow(Skill, pierce, dist, RaySpeed, Target(n), null, 0f, null, 0f, radius, 0f, 0, GO_ENUM.EXT_CHECK.CRT_EXTCHECK_ONE_DISTANCE);
        }
    }

    void EnableJumpCrash(int i, SkillNodeRow n, JumpCrashCartoon j)
    {
        var up = (float)V(n, "up_speed", 9);
        var h = (float)V(n, "h_speed", 10);
        var down = (float)V(n, "down_speed", 12);
        if (Ctrl)
        {
            MarkCharge(j);
            var why = "fixed";
            if (Flag(n, "aim"))
            {
                // 落在准星处：按抛物线估算飞行时间（起跳 -> 最高点 -> 带额外下落速度落到准星点的高度），水平速度 = 水平距离 / 飞行时间，不超过 h_speed
                var self = CArgBase.CrtArgSelfPos(Skill);
                var aim = CArgBase.GetGroundPos(Skill, CArgBase.GetSceneCenterPosition(Skill, j, false));
                var g = SkillMath.Gravity(CharacterMotionManager.ReturnCurrentGravity());
                var dist = new Vector2(aim.x - self.x, aim.z - self.z).magnitude;
                var t = SkillMath.JumpFlightTime(up, down, g, aim.y - self.y);
                h = (float)Math.Min(h, dist / t);
                why = $"aim dist={dist:0.0} g={g:0.0} t={t:0.00}";
            }

            {
                // 路径安全：水平飞行距离 ≈ h × 飞行时间，前面有障碍（含空气墙层）时把水平速度降到可达
                var g0 = SkillMath.Gravity(CharacterMotionManager.ReturnCurrentGravity());
                var tf = SkillMath.JumpFlightTime(up, down, g0, 0);
                var want = h * (float)tf;
                var safe = PathSafety.Clamp(CArgBase.CrtArgSelfPos(Skill), AimFlat(), want, out var by);
                if (safe < want - 0.01f && tf > 1e-3)
                {
                    SkillDiag.Log($"skill-safe-{Row.Sid}-{i}", $"skill dash clamp sid={Row.Sid} node={i} kind=JumpCrash want={want:0.0} safe={safe:0.0} by={by}", 20);
                    h = (float)(safe / tf);
                }
            }

            Momentum.Cancel("jumpcrash");
            BeginMove(i, CArgBase.CrtArgSelfPos(Skill), (float)(h * SkillMath.JumpFlightTime(up, down, SkillMath.Gravity(CharacterMotionManager.ReturnCurrentGravity()), 0)), null);
            Steps(n.Show, "start", $"node{i}");
            j.EnableCtrl(Skill, h, up, down);
            SkillDiag.Log($"skill-init-{Row.Sid}-{i}", $"skill node InitSuccess sid={Row.Sid} node={i} kind=JumpCrash ctrl=True up={up:0.0} h={h:0.0} down={down:0.0} {why}", 10);
        }
        else
        {
            Steps(n.Show, "start", $"node{i}");
            j.EnableShow(Skill, h, up, down);
        }
    }

    const float JumpAttackFinal = 1f;      // 与逻辑层 _skill.JUMPATTACK_FINAL 同值

    void EnableJumpAttack(int i, SkillNodeRow n, JumpAttackCartoon ja)
    {
        var total = (float)Math.Round(V(n, "time", 0.5) * 100);
        var stop = Flag(n, "stop_on_hit");
        var min = stop ? Math.Min(5f, total) : total;
        var speed = (float)V(n, "speed", 30);
        if (Ctrl)
        {
            MarkCharge(ja);
            n.Str.TryGetValue("toward", out var toward);
            var self = CArgBase.CrtArgSelfPos(Skill);
            Vector3 target;
            switch (toward)
            {
                case "up": target = self + Vector3.up * 10f; break;
                case "down": target = self + Vector3.down * 10f; break;
                case "mark" when MarkPoint is Vector3 mp: target = mp; break;
                default: target = CArgBase.GetSceneCenterPosition(Skill, ja, false); break;
            }

            var dir = (target - self).normalized;
            var lift = V(n, "lift", 0);
            var grounded = false;
            try { grounded = CharacterMotionManager.HMMJS?.IsGrounded() ?? false; }
            catch { }
            if (lift > 0 && grounded)
            {
                // 在地面上起冲：短促的弧线起跳（水平朝目标 + 向上）；人在空中时不加，直接朝目标
                var flat = new Vector3(target.x - self.x, 0, target.z - self.z);
                dir = (flat.sqrMagnitude > 1e-4f ? flat.normalized : AimFlat()) + Vector3.up * lift;
                dir.Normalize();
            }
            else if (toward == "mark" && MarkPoint != null)
                total = (float)Math.Round(SkillMath.DashTimeToPoint((target - self).magnitude, speed, total / 100.0) * 100);     // 到点即停
            if (dir.sqrMagnitude < 0.5f) dir = Vector3.down;
            var air = !grounded;
            if (air && (Math.Abs(V(n, "air_speed_scale", 1) - 1) > 1e-3 || Math.Abs(V(n, "air_distance_scale", 1) - 1) > 1e-3))
            {
                MarkAir(ja);
                var ss = V(n, "air_speed_scale", 1);
                speed *= ss;
                total = (float)Math.Round(total * V(n, "air_distance_scale", 1) / ss);
            }

            // 路径安全：沿方向的障碍（含空气墙层、头顶净空）把距离夹到可达范围内（逻辑层对走不到的位置 endfail 拉回）
            var wantDist = speed * total / 100f;
            var safeDist = PathSafety.Clamp(self, dir, wantDist, out var blockedBy);
            if (safeDist < wantDist - 0.01f)
            {
                SkillDiag.Log($"skill-safe-{Row.Sid}-{i}", $"skill dash clamp sid={Row.Sid} node={i} kind=JumpAttack want={wantDist:0.0} safe={safeDist:0.0} by={blockedBy}", 20);
                total = Math.Max(5f, (float)Math.Round(safeDist / Math.Max(1f, speed) * 100));
            }

            dashes[i] = (dir, speed, (float)(air ? V(n, "carry_air", 0) : V(n, "carry_ground", 0)), air);
            BeginMove(i, self, wantDist, safeDist < wantDist - 0.01f ? $"{blockedBy} safe={safeDist:0.0}" : null);
            Momentum.Cancel("jumpattack");
            LastDashDir = dir;
            Steps(n.Show, "start", $"node{i}");
            var needJump = grounded && dir.y > 0.05f;      // 在地面上朝上冲：先起跳离开地面（needJump=false 时贴地的角色控制器不升空，实机出过）
            ja.EnableCtrl(Skill, dir, 0f, 0f, total, Math.Min(min, total), speed, JumpAttackFinal, (float)V(n, "radius", 0.6), stop, 0.9f, 1.4f, needJump);
            SkillDiag.Log($"skill-init-{Row.Sid}-{i}", $"skill node InitSuccess sid={Row.Sid} node={i} kind=JumpAttack ctrl=True toward={toward ?? "aim"} grounded={grounded} needJump={needJump} lift={lift:0.0} dir={dir} speed={speed:0.0} time={total / 100:0.00} dist={(target - self).magnitude:0.0} mark={(MarkPoint?.ToString() ?? "-")}", 10);
        }
        else
        {
            Steps(n.Show, "start", $"node{i}");
            ja.EnableShow(Skill, 0f, 0f, total, min, speed, JumpAttackFinal);
        }
    }

    void EnableTimer(int i, SkillNodeRow n, TimerCartoon t)
    {
        var wait = (int)Math.Round(V(n, "time", 0.1) * 100);
        var times = (int)Math.Round(V(n, "times", 1));
        if (Ctrl)
        {
            MarkCharge(t);
            t.EnableCtrl(Skill, wait, times);
            if (n.Str.TryGetValue("confirm", out var key) && key != "none")
            {
                // 提前结束：TimerCartoon.IsOverCtrl 在 m_enableManualEnd 且技能的 ShootEnd 为真时报 Over（逻辑层 TimerCartoon.IsOver 认客户端的 Over）
                t.SetEnableManualEnd();
                Skill.ShootEnd = false;
                SkillConfirm.Arm(this, i, key);
            }

            if (Flag(n, "hover")) Hover(true, i);
            if (V(n, "mark", 0) > 0) AimIndicator.BeginMark(this, (float)V(n, "mark", 0), (float)V(n, "mark_range", 30), SkillMath.MarkLine(n));
            if (Flag(n, "progress")) TimerBar.Show(this, wait / 100f);
            if (n.Str.TryGetValue("view", out var view) && view == "topdown") CameraRig.Begin(this, (float)V(n, "view_height", 16));
            if (n.Str.TryGetValue("view_key", out var vk) && vk != "none") SkillConfirm.ArmView(this, vk);
        }
        else t.EnableShow(Skill, wait, times);

        SkillDiag.Log($"skill-init-{Row.Sid}-{i}", $"skill node InitSuccess sid={Row.Sid} node={i} kind=Timer ctrl={Ctrl} wait={wait} times={times}", 10);
        Steps(n.Show, "start", $"node{i}");
    }

    void OnHit(int i, SkillNodeRow n)
    {
        int victim = 0;
        try { victim = Skill.NowHitInfo?.victimID ?? 0; }
        catch { }
        hits.TryGetValue(i, out var count);
        hits[i] = count + 1;
        SkillDiag.Log($"skill-hit-{Row.Sid}-{i}", $"skill node hit sid={Row.Sid} node={i} victim={victim} ctrl={Ctrl} n={count + 1}", 40);
        if (Ctrl) ModCrosshair.OnHit(Row.Sid, "node" + i);    // 形态准星的命中闪光（只认自己放的）
        if (count == 0) Steps(n.Show, "hit", $"node{i}");     // hit 时间线每个节点只执行一次（第一次命中）
    }

    /// <summary>悬停：本机重力置 0、速度清零；还原为进入时读到的重力。只改施放者自己的客户端（逻辑层不校验 JUMP 包的速度与滞空时长）。</summary>
    void Hover(bool on, int i)
    {
        try
        {
            var motor = CharacterMotionManager.HMMJS;
            if (motor == null) return;
            if (on)
            {
                savedGravity ??= CharacterMotionManager.ReturnCurrentGravity();
                motor.SetGravity(0f);
                motor.SetVelocity(Vector3.zero);
                hovering = true;
                hoverT0 = Time.time;
                SkillDiag.Log($"skill-hover-{Row.Sid}-{i}", $"skill hover sid={Row.Sid} node={i} on gravity-was={savedGravity:0.00}", 10);
            }
            else if (savedGravity is float g)
            {
                hovering = false;
                motor.SetGravity(g);
                savedGravity = null;
                SkillDiag.Log($"skill-hover-off-{Row.Sid}", $"skill hover sid={Row.Sid} off gravity={g:0.00}", 10);
            }
        }
        catch (Exception e)
        {
            SkillDiag.Error($"sid={Row.Sid} hover", e);
        }
    }

    /// <summary>落点圈的确认键：让悬停的 Timer 提前结束。</summary>
    public void Confirm(int node)
    {
        try
        {
            Skill.ShootEnd = true;
            SkillDiag.Log($"skill-confirm-{Row.Sid}-{node}", $"skill confirm sid={Row.Sid} node={node}", 10);
        }
        catch (Exception e)
        {
            SkillDiag.Error($"sid={Row.Sid} confirm", e);
        }
    }

    void OnNodeEnd(int i, SkillNodeRow n, CCartoonBase cartoon = null)
    {
        CustomNodeEnded(i);
        if (FireLike) FireNodeEnd(i, n, cartoon);
        if (Ctrl)
        {
            if (n.Kind is "JumpAttack" or "JumpCrash" or "WinkPos" or "Timer") NodeEnds[i] = CArgBase.CrtArgSelfPos(Skill);   // 位移类节点的终点 = 结束时自己的位置
            EndMove(i, n.Kind);
            if (dashes.TryGetValue(i, out var dash) && dash.Carry > 0)
            {
                hits.TryGetValue(i, out var dashHits);
                if (dashHits == 0) Momentum.Start(this, dash.Dir * dash.Speed * dash.Carry, dash.Air);     // 没撞到敌人：保留动量继续飞
                else SkillDiag.Log($"skill-carry-skip-{Row.Sid}-{i}", $"skill momentum skip sid={Row.Sid} node={i} reason=hit", 10);
            }
            TimerBar.Hide(this);
            CameraRig.End(this, "node-end");
            if (Flag(n, "hover")) Hover(false, i);
            if (V(n, "mark", 0) > 0 && AimIndicator.MarkOwner == this)
                MarkPoint = AimIndicator.EndMark(this, "node-end") ?? MarkPoint;

            SkillConfirm.Disarm(this);
        }

        hits.TryGetValue(i, out var count);
        SkillDiag.Log($"skill-end-{Row.Sid}-{i}", $"skill node end sid={Row.Sid} node={i} hits={count}", 40);
        if (Ctrl) ModCrosshair.OnNodeEnd(this, i);           // 形态准星 until=land：最后一个位移节点结束 = 落地
        Steps(n.Show, "end", $"node{i}");
        var (chain, index) = SkillMath.SplitKey(i);
        if (index + 1 < Row.Nodes.Count && SkillMath.NeedsHit(Row.Nodes[index + 1]) && count == 0)
        {
            // 与逻辑层同一条规则：下一个节点要求上一个命中过，没命中就到此结束
            SkillDiag.Log($"skill-chainstop-{Row.Sid}-{i}", $"skill chain-stop sid={Row.Sid} after node={index} chain={chain} (no hit)", 20);
            if (Row.IsMonster) MonsterChainEnd(chain);        // 逻辑层这时同样调 chain_end（repeat_from / 后摇）
            return;
        }

        if (Row.IsMonster && index + 1 >= Row.Nodes.Count)
        {
            MonsterChainEnd(chain);
            return;
        }

        if (n.Kind == "Charge" && chargeLevel <= 0)
        {
            // 原版 ChargeCartoon：0 级（按下立刻松开）不触发，箭不射出；逻辑层同一条规则
            SkillDiag.Log($"fire-charge-zero-{Row.Sid}", $"fire charge-zero sid={Row.Sid}: released at level 0, nothing fired", 10);
            return;
        }

        SpawnNode(index + 1, chain);
    }

    void Steps(Dictionary<string, List<SkillStep>> show, string ev, string where)
    {
        if (Finished || show == null || !show.TryGetValue(ev, out var list)) return;
        foreach (var st in list)
        {
            // 缺省只在施放者自己的客户端；effect / sound / weapon_anim 按 for（武器技能缺省 all：队友也看得到枪口火光、爆炸、听得到声音）
            // 怪物技能：每个客户端都执行（for 缺省 all），本机英雄的 FOV / 武器 / 技能手步骤跳过；camera_shake 是 near（离怪物 range 米内的本机英雄震，MonsterShake）
            var runs = Row.IsMonster ? MonsterSkillMath.StepRuns(st, Ctrl) : Array.IndexOf(ForSteps, st.Do) >= 0 ? SkillMath.StepRuns(st, Row.Kind, Ctrl) : Ctrl;
            if (!runs)
            {
                if (Row.IsMonster) SkillDiag.Log($"skill-step-skip-{Row.Sid}-{st.Do}", $"skill step-skip sid={Row.Sid} do={st.Do} at={where} (not for monster skills / for=self)", 3);
                continue;
            }
            if (st.Delay > 0) later.Add((Time.time + (float)st.Delay, st, where));
            else Do(st, where);
        }
    }

    static readonly string[] ForSteps = { "effect", "sound", "weapon_anim" };

    public void Tick(float now)
    {
        if (FireLike && !Finished) FireTick(now);
        if (hovering && Ctrl && !Finished)
        {
            // 保活：绕极小的圈（半径按 HeroMoveNet.minMoveDis 取，一周回到原处），客户端每半圈就够一次"位移超过 minMoveDis"，持续发移动包；看上去不动
            try
            {
                var (vx, vz) = SkillMath.OrbitVelocity(OrbitRadius(), HoverOrbitPeriod, now - hoverT0);
                CharacterMotionManager.HMMJS?.SetVelocity(new Vector3((float)vx, 0, (float)vz));
            }
            catch { }
        }

        if (Ctrl && !Finished)
        {
            var ht = CharacterMotionManager.HeroTran;
            if (ht != null && !float.IsNaN(maxY) && ht.position.y > maxY) maxY = ht.position.y;
        }

        for (var k = later.Count - 1; k >= 0; k--)
        {
            if (later[k].At > now) continue;
            var (_, st, where) = later[k];
            later.RemoveAt(k);
            Do(st, where);
        }
    }

    static double N(SkillStep st, string name, double fallback) => st.Num.TryGetValue(name, out var v) ? v : fallback;

    void Do(SkillStep st, string where)
    {
        if (Finished) return;
        try
        {
            switch (st.Do)
            {
                case "weapon_down":
                    // 收枪按持有者计数（PresentOwners.Holster）：已经收着（别的施放 / 形态收的，或打断的同一批里刚放手）就不再收
                    if (Present.WeaponDown(this, $"skill{Row.Sid}-{where}")) CActionBase.AllWeaponDown(Skill, (float)(N(st, "time", 0.1) * 100));
                    break;
                case "weapon_up":
                    // 还有别的持有者（形态收着枪、另一个施放）就不抬：形态期间放技能不会把枪抬起来，被打断时新技能接着收着
                    if (!Present.WeaponUp(this, N(st, "time", 0.2), $"skill{Row.Sid}-{where}")) return;
                    CActionBase.AllWeaponUp(Skill, (float)(N(st, "time", 0.2) * 100), false);
                    break;
                case "camera_shake" when Row.IsMonster:
                    MonsterShake(st, where);
                    break;
                case "camera_shake":
                    var amp = st.Vec is { Length: 3 } ? new Vector3((float)st.Vec[0], (float)st.Vec[1], (float)st.Vec[2]) : new Vector3(0, 0, 3);
                    CActionBase.CustomCameraShake(Skill, (float)N(st, "speed", 9), (float)N(st, "time", 0.2), amp, GO_ENUM.TARGET_TYPE.Attack);
                    break;
                case "fov":
                    Present.FovStep(st, $"skill{Row.Sid}-{where}", this, FovUntil.Cast, closing);     // 这次施放的一项偏移：施放结束 / 秒数到点只撤它
                    break;
                case "weapon_anim":
                    WeaponAnim(st, where);
                    break;
                case "effect" when st.Str.TryGetValue("at", out var eat) && eat == "muzzle":
                    MuzzleEffect(st, where);
                    break;
                case "sound" when SoundRoute.IsMod(st):
                    ModSound(st, where);            // mod 自带的声音（wav）：Unity 音频 + 游戏的 MasterBUS 分组（ModAudio）；含 at="muzzle"
                    break;
                case "sound" when st.Str.TryGetValue("at", out var sat) && sat == "muzzle":
                    MuzzleSound(st, where);
                    break;
                case "effect" when st.Str.TryGetValue("path", out var mp) && SkillMath.ModRef(mp) != null:
                    ModEffect(st, where);
                    break;
                case "effect":
                {
                    var path = SkillMath.FxPath(st.Str.TryGetValue("path", out var ep) ? ep : "explosion");
                    var pool = ObjectPoolManager.Instance;
                    Transform t = null;
                    foreach (var pos in StepPositions(st, where))
                    {
                        t = pool?.CreateGameObjectByPrefab_PR(path, pos, Quaternion.identity, true);
                        if (t == null) continue;
                        var sc = (float)N(st, "scale", 1);
                        if (Math.Abs(sc - 1) > 1e-3) t.localScale = Vector3.one * sc;
                        pool.DeleteObject(t, (float)N(st, "time", 2), true);
                    }

                    SkillDiag.Log($"skill-effect-{Row.Sid}-{path}", $"skill effect sid={Row.Sid} at={where} path={path} loaded={(t != null ? "yes" : "no")}", 10);
                    break;
                }
                case "sound":
                {
                    var spath = SkillMath.FxPath(st.Str.TryGetValue("path", out var sp) ? sp : "sound_explosion");
                    var skillId = Skill.SkillID;
                    var made = "?";
                    var posList = SoundPositions(st, where);       // 霰弹命中声最多 3 个
                    foreach (var pos in posList)
                    {
                        Transform obj = null;
                        CActionBase.SoundEffectNew(Skill, (Il2CppSystem.Func<UnityEngine.Object>)(Func<UnityEngine.Object>)(() =>
                        {
                            obj = GameCoder.Engine.DYResourceManager.CreateObjectAsyncForSkill(skillId, spath);
                            made = obj != null ? "yes" : "null";
                            return obj;
                        }), pos, null, 3f, "", "", 0f, GO_ENUM.SoundType.Normal, false, "", 10);
                        SoundWatch.Add(Row.Sid, spath, obj);
                    }

                    SkillDiag.Log($"skill-sound-{Row.Sid}-{spath}", $"skill sound sid={Row.Sid} at={where} path={spath} object={made} count={posList.Count}", 10);
                    break;
                }
                case "monster_anim":
                    MonsterAnim(st, where);
                    break;
                case "telegraph":
                    Telegraph(st, where);
                    break;
                case "tracer":
                {
                    var to = StepPos(st, where);
                    var col = st.Vec is { Length: 3 } ? new Color((float)st.Vec[0], (float)st.Vec[1], (float)st.Vec[2], 1f) : new Color(1f, 0.8f, 0.35f, 1f);
                    var muzzle = Row.IsMonster ? MonsterMuzzlePos() : Tracer.Muzzle();
                    if (where.StartsWith("node", StringComparison.Ordinal) && int.TryParse(where.Substring(4), out var ti) && NodeRays.TryGetValue(ti, out var rays))
                        foreach (var rp in rays) Tracer.Fire(muzzle, rp, (float)N(st, "time", 0.08), (float)N(st, "width", 0.08), col);     // 霰弹：每发一条
                    else Tracer.Fire(muzzle, to, (float)N(st, "time", 0.08), (float)N(st, "width", 0.08), col);
                    break;
                }
                case "hitstop":
                    // 顿帧：只放慢施放者的手 / 武器动画与受击者的动画（CActionBase.SetAnimatorSpeedRecover，time 单位 1/100 秒到点还原），不动全局时间
                    var hsTime = (float)(N(st, "time", 0.06) * 100);
                    var hsScale = (float)N(st, "scale", 0.05);
                    CActionBase.SetAnimatorSpeedRecover(Skill, hsScale, hsTime, 1f, GO_ENUM.TARGET_TYPE.AttackHand);
                    try { CActionBase.SetAnimatorSpeedRecover(Skill, hsScale, hsTime, 1f, GO_ENUM.TARGET_TYPE.Vit); }
                    catch (Exception e) { SkillDiag.Log($"skill-hitstop-vit-{Row.Sid}", $"skill hitstop vit-skip sid={Row.Sid}: {e.Message}", 3); }
                    break;
                case "hand_anim":
                    if (Ctrl) HandAnim.Play(st.Str.TryGetValue("state", out var hs) ? hs : "", (float)N(st, "fade", 0.08), $"skill{Row.Sid}-{where}", Hand, closing, st.Optional);
                    break;
                case "jump":
                    var motor = CharacterMotionManager.HMMJS;
                    if (motor != null) motor.SetJumperHeight((float)N(st, "height", 2));
                    CharacterMotionManager.OnStartJump(true, 0f, "gfmod.skill");
                    jumpUsed = true;
                    SkillTicker.Later(1.2f, ResetJump);       // 跳起后再还原跳跃高度（技能可能在起跳的同一帧就结束了）
                    break;
            }

            SkillDiag.Log($"skill-step-{Row.Sid}-{where}-{st.Do}", $"skill step sid={Row.Sid} at={where} do={st.Do}", 5);
        }
        catch (Exception e)
        {
            SkillDiag.Error($"sid={Row.Sid} step {st.Do}", e);
        }
    }

    /// <summary>at="hits"：霰弹每发命中敌人的点（不是霰弹时同 end）；其它同 StepPos。</summary>
    List<Vector3> StepPositions(SkillStep st, string where)
    {
        var at = st.Str.TryGetValue("at", out var a) ? a : "end";
        if (at == "hits" && where.StartsWith("node", StringComparison.Ordinal) && int.TryParse(where.Substring(4), out var idx) && NodeHits.TryGetValue(idx, out var hs))
            return new List<Vector3>(hs);
        return new List<Vector3> { StepPos(st, where) };
    }

    /// <summary>表现步骤的位置：at="self" 是自己；at="end" 是本节点的终点（射线命中点 / 范围检测中心 / 位移结束时的位置），技能级时间线是自己。</summary>
    Vector3 StepPos(SkillStep st, string where)
    {
        var at = st.Str.TryGetValue("at", out var a) ? a : "end";
        if (at == "node") return NodePos(where);                                  // 节点的位置：服务器节点数据的起点（怪物技能）
        if ((at == "end" || at == "hits") && where.StartsWith("node", StringComparison.Ordinal) && int.TryParse(where.Substring(4), out var idx) && NodeEnds.TryGetValue(idx, out var p))
            return p;
        return CArgBase.CrtArgSelfPos(Skill);
    }

    static void ResetJump()
    {
        try { CharacterMotionManager.HMMJS?.ReSetJumperHeight(); }
        catch (Exception e) { SkillDiag.Error("reset jump", e); }
    }

    /// <summary>结束 / 打断 / 超时：执行 end 时间线，然后把没收回的东西恢复（武器抬起、FOV 回原值）。</summary>
    public void Finish(string why)
    {
        if (Finished) return;
        closing = true;
        if (Ctrl)
        {
            Steps(Row.Show, "end", "skill");
            for (var k = later.Count - 1; k >= 0; k--) Do(later[k].Step, later[k].Where);     // 还没到点的步骤也执行（多为收招）
            later.Clear();
        }
        else if (Row.IsMonster)
        {
            Steps(Row.Show, "end", "skill");      // 每个客户端都执行技能的 end 时间线；还没到点的延时步骤丢掉（怪物被打断 / 死亡时不补放）
            later.Clear();
        }

        Finished = true;
        try
        {
            CustomFinishAll(why);
            foreach (var k in new List<int>(moves.Keys)) EndMove(k, "finish:" + why);
            ForbidMove(false, "finish:" + why);                // 任何结束路径都把移动输入还给玩家
            if (Ctrl && PresentOwners.Holster.Release(this, 0.2)) CActionBase.AllWeaponUp(Skill, 20f, false);    // 收着枪的只剩它：抬（同一批里被打断时等批结束）
            Present.FovEnd(this, "skill-" + why);
            if (Ctrl) CloseHand(why);
            if (jumpUsed) SkillTicker.Later(0.6f, ResetJump);
            if (savedGravity != null) Hover(false, -1);
            if (AimIndicator.MarkOwner == this) AimIndicator.EndMark(this, "skill-" + why);
            SkillConfirm.Disarm(this);
            TimerBar.Hide(this);
            CameraRig.End(this, "skill-" + why);
            if (FireLike) FireFinish(why);
            if (Row.IsMonster)
            {
                Telegraphs.EndFor(this, "skill-" + why);
                nodeCartoons.Clear();
            }
        }
        catch (Exception e)
        {
            SkillDiag.Error($"sid={Row.Sid} restore", e);
        }

        var rise = float.IsNaN(startY) ? "-" : (maxY - startY).ToString("0.00");
        SkillDiag.Log($"skill-finish-{Row.Sid}-{why}", $"skill finish sid={Row.Sid} why={why} ctrl={Ctrl} weapon-holders={PresentOwners.Holster} fov={PresentOwners.Fov} rise={rise}", 40);
        if (Ctrl) ModCrosshair.OnCastEnd(this, why);         // 形态准星松手后保持：技能结束 / 打断 / 超时即离开
    }

    /// <summary>
    ///     技能手收尾（HandClose）：正常结束以作者的时间线为准（一次性状态在 controller 里按 exit time 回形态待机）；
    ///     被打断 / 超时 / 离开战斗时，写了 show["halt"] 只执行 mod 的步骤（空列表 = 什么都不做），没写平台缺省复位。
    ///     缺省复位只在这次施放仍在技能手持有栈的栈顶时动手（实机：冲天拳被砸地打断，复位盖掉了砸地的 SlamRaise）；最后从栈里拿掉。
    /// </summary>
    void CloseHand(string why)
    {
        if (Hand == null) return;
        var where = $"skill{Row.Sid}-{why}";
        switch (HandClose.OnFinish(why, Row.Show.ContainsKey("halt")))
        {
            case HandCloseMode.ModSteps:
                StepRunner.Close(Row.Show["halt"], where, Hand);
                break;
            case HandCloseMode.Default:
                HandAnim.Settle(Hand, where);
                break;
        }

        HandAnim.Release(Hand);
    }
}

[HarmonyPatch(typeof(CSkillLoad), nameof(CSkillLoad.Init))]
static class ModSkillsInitPatch
{
    static void Postfix()
    {
        ModSkills.ResetRegistration();       // Init 会重建字典：重新登记
        ModSkills.Register("CSkillLoad.Init");
    }
}

[HarmonyPatch(typeof(CSkillLoad), nameof(CSkillLoad.DoAction))]
static class ModSkillsDoActionPatch
{
    static void Prefix() => ModSkills.Register("DoAction");
}

[HarmonyPatch(typeof(TableData.careerpfdata), nameof(TableData.careerpfdata.GetData))]
static class SkillCareerGetData
{
    static void Postfix(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) => ModSkills.InjectAttackRows(__result, "careerpfdata.GetData");
}

[HarmonyPatch(typeof(TableData.careerpfdata), nameof(TableData.careerpfdata.GetNormalData))]
static class SkillCareerGetNormalData
{
    static void Postfix(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) => ModSkills.InjectAttackRows(__result, "careerpfdata.GetNormalData");
}

[HarmonyPatch(typeof(TableData.careerpfdata), nameof(TableData.careerpfdata.GetPressData))]
static class SkillCareerGetPressData
{
    static void Postfix(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) => ModSkills.InjectAttackRows(__result, "careerpfdata.GetPressData");
}

[HarmonyPatch(typeof(TableData.skillinfo), nameof(TableData.skillinfo.GetData))]
static class SkillInfoGetData
{
    static void Postfix(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) => ModSkills.InjectSkillInfo(__result, "skillinfo.GetData");
}

[HarmonyPatch(typeof(TableData.skillinfo), nameof(TableData.skillinfo.GetNormalData))]
static class SkillInfoGetNormalData
{
    static void Postfix(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) => ModSkills.InjectSkillInfo(__result, "skillinfo.GetNormalData");
}

[HarmonyPatch(typeof(TableData.skillinfo), nameof(TableData.skillinfo.GetPressData))]
static class SkillInfoGetPressData
{
    static void Postfix(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) => ModSkills.InjectSkillInfo(__result, "skillinfo.GetPressData");
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.OutWarClear))]
static class ModSkillsOutWarPatch
{
    static void Postfix()
    {
        ModeState.Clear("out-war");
        ModSkills.ClearAll("out-war");
        LaunchFx.Clear("out-war");
        DizzyFx.Clear("out-war");
        SkillInput.Reset();
    }
}
