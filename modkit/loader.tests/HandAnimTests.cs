// 技能手动画（hand_anim）的纯逻辑：状态归谁（HandOwnership，建在 Owned<string> 上）、技能结束 / 按住取消时怎么收尾（HandClose）、
// client.json 的 halt / cancel 时间线与可选状态（"optional": true）的解析与校验（HandAnimModel.cs、ModScanner.ReadShow、SkillMath.Check）。
// 实机依据：冲天拳 9083 空中接砸地 9082——新技能已切到 SlamRaise，旧技能被打断收尾时把技能手复位成 FormIdle，盖掉了新技能的姿势。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using GFMod.Loader;

static class HandAnimTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 技能手：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    /// <summary>假技能手：按 HandAnim 的同一套规则驱动 HandOwnership（Rest = 栈空时的缺省复位目标），记下状态与跳过的原因。</summary>
    sealed class Hand
    {
        public readonly HandOwnership Own = new();
        public string State = "FormIdle";
        public string Rest = Idle;
        public readonly List<string> Log = new();
        public const string Idle = "FormIdle";

        public bool Play(string state, HandOwner who, bool closing = false)
        {
            if (closing && !Own.MayClose(who))
            {
                Log.Add($"settle-skip state={state} owner={who} current-owner={Own.CurrentOwner}");
                return false;
            }

            State = state;
            Own.Took(who, state);
            return true;
        }

        public HandSettle Settle(HandOwner who)
        {
            var d = Own.Settle(who, Rest, State, out var target);
            if (d == HandSettle.Play) State = target;
            if (d == HandSettle.TakenOver) Log.Add($"settle-skip owner={who} current-owner={Own.CurrentOwner?.ToString() ?? "-"}");
            return d;
        }
    }

    public static int Run(Func<string> newRoot)
    {
        failures = 0;

        // ---- 实机：A（冲天拳）在放，B（砸地）接手 -> A 被打断不复位 ----
        {
            var h = new Hand();
            var a = h.Own.Cast(9083);
            h.Play("Uppercut", a);
            var hold = h.Own.Hold(9082);                       // 按住砸地瞄准：hold 时间线切 SlamRaise
            h.Play("SlamRaise", hold);
            var b = h.Own.Cast(9082);                          // 松开：施放接手按住那一项
            Check("按住松开成施放：按住那一项（位置与状态）转给施放", h.Own.AdoptHold(9082, b) && h.Own.Top == b && b.Touched && hold.Released &&
                  h.Own.Stack.TryGet(b, out var bs) && bs == "SlamRaise");
            var d = h.Settle(a);                               // 9083 被打断（halt）：缺省复位
            Check("A 放着、B 接手 -> A 的打断不复位（实机：SlamRaise 被 FormIdle 盖掉）", d == HandSettle.TakenOver && h.State == "SlamRaise" && h.Own.Top == b,
                  $"{d} {h.State} {h.Own.Stack}");
            Check("跳过时记下自己与当前拥有者", h.Log.Count == 1 && h.Log[0] == "settle-skip owner=skill9083#1 current-owner=skill9082#3", string.Join("|", h.Log));
            Check("拥有者的名字：施放 skill<SID>#序号、按住 hold<SID>#序号", a.ToString() == "skill9083#1" && hold.ToString() == "hold9082#2" && b.ToString() == "skill9082#3");
            Check("被接手的 A 已从栈里拿掉", h.Own.Stack.Count == 1 && !h.Own.Stack.Contains(a));
            h.Play("SlamLand", b);
            Check("B 自己的打断照常复位（栈空 -> 缺省）", h.Settle(b) == HandSettle.Play && h.State == Hand.Idle && h.Own.Stack.Count == 0);
            Check("复位之后再复位一次什么都不做", h.Settle(b) == HandSettle.Untouched && h.Log.Count == 1);
        }

        // ---- A 单独放 -> 打断照旧复位；没动过手 -> 不复位、不记日志 ----
        {
            var h = new Hand();
            var a = h.Own.Cast(9081);
            h.Play("Punch", a);
            Check("A 单独放、被打断 -> 复位", h.Settle(a) == HandSettle.Play && h.State == Hand.Idle && h.Log.Count == 0);
            var quiet = h.Own.Cast(9090);
            var cannon = h.Own.Cast(9091);
            h.Play("CannonFire", cannon);
            Check("没切过手的施放被打断：不复位、不算被接手", h.Settle(quiet) == HandSettle.Untouched && h.State == "CannonFire" && h.Log.Count == 0);
            var idle = new Hand();
            var x = idle.Own.Cast(9081);
            idle.Play(Hand.Idle, x);
            Check("已在复位状态：不重播", idle.Settle(x) == HandSettle.Already && idle.State == Hand.Idle);
            var none = new Hand { Rest = null };
            var y = none.Own.Cast(1);
            none.Play("X", y);
            Check("没有复位目标（模型没写 default / form_idle）", none.Settle(y) == HandSettle.NoTarget && none.State == "X");
        }

        // ---- 栈顶被打断：回到下一个拥有者的状态 ----
        {
            var h = new Hand();
            var hold = h.Own.Hold(9082);
            h.Play("SlamRaise", hold);
            var cannon = h.Own.Cast(9091);                      // 瞄准期间放了不阻塞的手炮
            h.Play("CannonFire", cannon);
            Check("手炮被打断 -> 回到按住的 SlamRaise（不是缺省）", h.Settle(cannon) == HandSettle.Play && h.State == "SlamRaise" && h.Own.Top == hold);
            var cannon2 = h.Own.Cast(9091);
            h.Play("CannonFire", cannon2);
            h.Own.Release(cannon2);                              // 手炮正常结束：只拿掉，不动手
            Check("正常结束只拿掉、不动手（以 controller 的 exit time 为准）", h.State == "CannonFire" && h.Own.Top == hold && cannon2.Released);
            Check("拿掉之后再压不进栈（结束后补放的延时步骤）", h.Play("CannonFire", cannon2) && h.Own.Top == hold && !h.Own.Stack.Contains(cannon2));
        }

        // ---- 按住取消：同一套规则 ----
        {
            var h = new Hand();
            var hold = h.Own.Hold(9081);
            h.Play("ChargeStart", hold);
            Check("按住取消、没人接手 -> 复位", h.Settle(hold) == HandSettle.Play && h.State == Hand.Idle);
            var hold2 = h.Own.Hold(9082);
            h.Play("SlamRaise", hold2);
            var cannon = h.Own.Cast(9091);                      // 按住期间放了不阻塞的手炮
            h.Play("CannonFire", cannon);
            Check("按住取消、手已被手炮接走 -> 不复位，按住那一项拿掉", h.Settle(hold2) == HandSettle.TakenOver && h.State == "CannonFire" && !h.Own.Stack.Contains(hold2));
            var hold3 = h.Own.Hold(9082);
            Check("按住阶段没切过手（没有 hold 时间线）-> 取消时不复位", h.Settle(hold3) == HandSettle.Untouched);
            Check("栈里没有这个技能的按住：施放不接手", !h.Own.AdoptHold(9081, h.Own.Cast(9081)) && !h.Own.AdoptHold(9082, h.Own.Cast(9082)));
        }

        // ---- 收尾步骤（end / halt / cancel 时间线里的 hand_anim、结束时补放的延时步骤）：在栈顶，或不在栈里且没有更新的拥有者 / 换底 ----
        {
            var h = new Hand();
            var mode = h.Own.Mode("enter");
            h.Play("Enter", mode);
            Check("形态进出换底、不压栈", h.Own.Stack.Count == 0 && h.Own.CurrentOwner == mode && mode.ToString() == "mode-enter#1");
            var a = h.Own.Cast(9083);
            Check("收尾步骤：手归更早的拥有者（形态进入）-> 照常执行", h.Play("Recover", a, closing: true) && h.State == "Recover" && h.Own.Top == a);
            h.Own.Release(a);
            var b = h.Own.Cast(9083);
            h.Play("Uppercut", b);
            var c = h.Own.Cast(9082);
            h.Play("SlamDive", c);
            Check("收尾步骤：被压在下面（更新的施放接手了）-> 跳过", !h.Play("FormIdle", b, closing: true) && h.State == "SlamDive" &&
                  h.Log.Last() == "settle-skip state=FormIdle owner=skill9083#3 current-owner=skill9082#4", h.Log.LastOrDefault());
            Check("收尾步骤：在栈顶 -> 执行，手仍归它", h.Play("Recover", c, closing: true) && h.Own.Top == c && h.State == "Recover");
            h.Own.Release(b);
            Check("end 时间线收尾切过手、之后被打断（没写 halt）-> 平台缺省复位照常", h.Settle(c) == HandSettle.Play && h.State == Hand.Idle);
            var d = h.Own.Cast(9081);
            var mid = h.Own.Cast(9084);
            var e = h.Own.Cast(9091);
            h.Play("CannonFire", e);
            Check("收尾步骤：没压过栈、栈顶比它新 -> 跳过", !h.Play("UltLand", mid, closing: true) && h.Play("Punch", e, closing: true));
            h.Own.Release(e);
            Check("收尾步骤：没压过栈、栈顶与换底都不比它新 -> 执行", h.Play("Punch", d, closing: true));
            var reset = h.Own.Reset("die");
            h.Play("Hidden", reset);
            Check("死亡复位换底：之前的拥有者全部拿掉、收尾一律跳过", h.Own.Stack.Count == 0 && !h.Play("FormIdle", d, closing: true) && h.State == "Hidden" &&
                  reset.ToString() == $"reset-die#{reset.Serial}");
            Check("被换底清掉的施放打断时：不复位，记跳过", h.Settle(d) == HandSettle.TakenOver && h.Log.Last().StartsWith($"settle-skip owner=skill9081#{d.Serial} current-owner=reset-die#"));
            var later = h.Own.Cast(9081);
            Check("换底之后开始的施放照常", h.Play("Punch", later) && h.Own.Top == later && h.Play("Recover", later, closing: true));
            var exit = h.Own.Mode("exit");
            h.Own.Rebase(exit);
            Check("形态退出换底：比它早的拿掉", h.Own.Stack.Count == 0 && h.Own.CurrentOwner == exit && exit.ToString() == $"mode-exit#{exit.Serial}");
            h.Own.Forget();
            Check("换了技能手实例（Forget）：栈清空", h.Own.Stack.Count == 0 && h.Own.Top == null);
        }

        // ---- 收尾方式：写了 halt / cancel 就只执行 mod 的（空列表 = 什么都不做），没写平台缺省复位；正常结束不复位 ----
        Check("施放正常结束（end）：不收尾（以 end 时间线与 controller 的 exit time 为准）", HandClose.OnFinish("end", true) == HandCloseMode.None && HandClose.OnFinish("end", false) == HandCloseMode.None);
        Check("施放非正常结束：写了 halt -> mod 的步骤，没写 -> 平台缺省复位", new[] { "halt", "interrupted", "timeout", "out-war" }.All(w =>
              HandClose.OnFinish(w, true) == HandCloseMode.ModSteps && HandClose.OnFinish(w, false) == HandCloseMode.Default));
        Check("按住取消：写了 cancel -> mod 的步骤，没写 -> 平台缺省复位", HandClose.OnCancel(true) == HandCloseMode.ModSteps && HandClose.OnCancel(false) == HandCloseMode.Default);

        // ---- client.json：halt / cancel 时间线、optional 标记 ----
        {
            var root = newRoot();
            var d = Path.Combine(root, "a");
            Directory.CreateDirectory(Path.Combine(d, "logic"));
            File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
            const string show = "{\"hold\":[{\"do\":\"hand_anim\",\"state\":\"SlamRaise\",\"fade\":0.06,\"delay\":0.0}],\"halt\":[]," +
                                "\"cancel\":[{\"do\":\"hand_anim\",\"state\":\"FormIdle\",\"fade\":0.2,\"delay\":0.0}]}";
            const string node = "{\"index\":0,\"name\":\"Dive\",\"kind\":\"Timer\",\"params\":{\"time\":0.2},\"charge\":{}," +
                                "\"show\":{\"start\":[{\"do\":\"hand_anim\",\"state\":\"SlamDive\",\"fade\":0.05,\"optional\":true,\"delay\":0.0}," +
                                "{\"do\":\"hand_anim\",\"state\":\"SlamHold\",\"fade\":0.05,\"delay\":0.0}]}}";
            File.WriteAllText(Path.Combine(d, "client.json"), "{\"skills\":[{\"sid\":9082,\"key\":\"Z\",\"name\":{},\"desc\":{},\"icon\":null,\"cooldown\":1.0,\"hold\":true," +
                                                              $"\"charge_time\":1.0,\"forbid_rule\":0,\"show\":{show},\"nodes\":[{node}]}}]}}");
            File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
            var scan = ModScanner.Scan(root);
            var k = scan.Ok ? scan.Mods[0].Skills[0] : null;
            Check("解析：halt 空列表也算写了、cancel 的步骤", k != null && k.Show.TryGetValue("halt", out var halt) && halt.Count == 0 && k.Show["cancel"][0].Str["state"] == "FormIdle", scan.Error);
            Check("解析：hand_anim 的 optional（布尔），没写为 false", k != null && k.Nodes[0].Show["start"][0].Optional && !k.Nodes[0].Show["start"][1].Optional &&
                  k.Nodes[0].Show["start"][0].Num["fade"] == 0.05);
        }

        // ---- 校验（SDK 已查，这里防产物被改坏）：与 _skillspec.check_hold_show 同一套规则 ----
        SkillRow Row(bool hold, string ev, params string[] steps)
        {
            var r = new SkillRow { Sid = 9082, Key = "Z", Hold = hold, Nodes = { new SkillNodeRow { Index = 0, Name = "T", Kind = "Timer", Num = { ["time"] = 1 } } } };
            r.Show[ev] = steps.Select(s => new SkillStep { Do = s, Str = { ["state"] = "X" } }).ToList();
            return r;
        }

        Check("halt 不要求按住、可用 hand_anim / fov / 空列表", SkillMath.Check(Row(false, "halt", "hand_anim", "fov")) == null && SkillMath.Check(Row(false, "halt")) == null);
        Check("cancel 只对按住蓄力 / 有落点指示器的技能", SkillMath.Check(Row(false, "cancel"))?.Contains("cancel") == true && SkillMath.Check(Row(true, "cancel", "hand_anim")) == null);
        var aimed = Row(false, "cancel");
        aimed.Aim = new AimSpec { MaxRange = 10, Radius = 3, Shape = "circle" };
        Check("cancel：有 aim 的技能也行", SkillMath.Check(aimed) == null, SkillMath.Check(aimed));
        Check("halt / cancel 只能用 hand_anim / fov", SkillMath.Check(Row(false, "halt", "camera_shake"))?.Contains("show[halt]") == true &&
              SkillMath.Check(Row(true, "cancel", "weapon_up"))?.Contains("show[cancel]") == true);
        var mon = new SkillRow { Sid = 9872, Host = "monster", Nodes = { new SkillNodeRow { Index = 0, Name = "T", Kind = "Timer", Num = { ["time"] = 1 } } } };
        mon.Show["halt"] = new List<SkillStep>();
        Check("怪物技能没有 halt / cancel", SkillMath.Check(mon)?.Contains("halt") == true, SkillMath.Check(mon));

        // ---- 常量两边同值：_skillspec.CLOSE_EVENTS / HOLD_STEPS ----
        {
            var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
            var spec = File.ReadAllText(Path.Combine(modkit, "runtime", "gfmod", "_skillspec.py"));
            string[] Tuple(string name) => System.Text.RegularExpressions.Regex.Match(spec, "\n" + name + @" = \(([^)]*)\)").Groups[1].Value
                .Split(',').Select(x => x.Trim().Trim('\'')).Where(x => x.Length > 0).ToArray();
            Check("收尾时间线与可用步骤两边一致（CLOSE_EVENTS / HOLD_STEPS）", Tuple("CLOSE_EVENTS").SequenceEqual(SkillMath.CloseEvents) && Tuple("HOLD_STEPS").SequenceEqual(SkillMath.HoldSteps),
                  $"py={string.Join(",", Tuple("CLOSE_EVENTS"))} / {string.Join(",", Tuple("HOLD_STEPS"))}");
        }

        return failures;
    }
}
