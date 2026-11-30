// 表现层的持有者（PresentOwners.cs）：FOV、按住减速、收枪、原版准星显隐、落点预览都按持有者登记，结束时只撤自己的那一份。
// 审计 P0-5：FovTween 是全局单例（hold / 形态里的 fov 0.4 秒后被硬撤）、HoldSlow 只记一个技能且每帧把速度改回 基础 × 倍数（盖掉游戏的"专注"减速）、
// 每次施放都无条件抬枪（A 被 B 打断时枪抬起又放下）、原版准星只有形态一个持有者、落点预览只认当前那一行（右键与 E 同时按住，先松开的拿到另一个的落点）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using GFMod.Api;
using GFMod.Loader;

static class PresentTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 表现持有者：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    sealed class Cast : IPresentGroup
    {
        readonly string name;
        public Cast(string n) => name = n;
        public bool Closed { get; set; }
        public override string ToString() => name;
    }

    static SkillStep Fov(double delta, string until = null, double? seconds = null, double back = 0)
    {
        var st = new SkillStep { Do = "fov", Num = { ["delta"] = delta, ["time"] = 0.1 } };
        if (until != null) st.Str["until"] = until;
        if (seconds is double s) st.Num["until"] = s;
        if (back > 0) st.Num["back"] = back;
        return st;
    }

    public static int Run()
    {
        failures = 0;

        // ---- fov 的 until：按时间线取缺省、只认该时间线允许的写法 ----
        {
            Check("until 缺省：施放 = end，按住 = release，形态 enter = exit，收尾 / 形态 exit = 0.3 秒",
                  FovUntil.Of(Fov(8), FovUntil.Cast, out _) == (FovUntil.End, 0) && FovUntil.Of(Fov(8), FovUntil.Hold, out _) == (FovUntil.Release, 0) &&
                  FovUntil.Of(Fov(8), FovUntil.ModeEnter, out _) == (FovUntil.Exit, 0) && FovUntil.Of(Fov(8), FovUntil.Close, out _) == (FovUntil.Seconds, FovUntil.CloseSeconds));
            Check("until 秒数 / back（旧写法）都是秒数", FovUntil.Of(Fov(8, seconds: 1.5), FovUntil.Hold, out _) == (FovUntil.Seconds, 1.5) &&
                                                       FovUntil.Of(Fov(8, back: 0.2), FovUntil.ModeEnter, out _) == (FovUntil.Seconds, 0.2));
            Check("按住里写 until=end：松开放出去后跟着施放", FovUntil.Of(Fov(8, "end"), FovUntil.Hold, out _) == (FovUntil.End, 0));
            var bad = FovUntil.Of(Fov(8, "exit"), FovUntil.Cast, out var note);
            Check("时间线不认的写法：回缺省并说明", bad == (FovUntil.End, 0) && note != null && note.Contains("exit"), note);
            Check("允许的写法两边一致（_skillspec.fov_until_allowed）", FovUntil.Allowed(FovUntil.Cast).SequenceEqual(new[] { "end" }) &&
                                                                     FovUntil.Allowed(FovUntil.Hold).SequenceEqual(new[] { "release", "end" }) &&
                                                                     FovUntil.Allowed(FovUntil.ModeEnter).SequenceEqual(new[] { "exit" }) && FovUntil.Allowed(FovUntil.Close).Length == 0);
        }

        // ---- FOV：A 开始、B 接手、A 结束 ----
        {
            var fov = new FovModel();
            var a = new Cast("skill9081#1");
            var b = new Cast("skill9082#2");
            var v0 = fov.Version;
            var ta = fov.Step(a, FovUntil.End, 0, 10, 0.12, "skill9081-start");
            Check("A 压 +10：生效、版本变了、缓入时间取步骤的 time", fov.Active && fov.Target == 10 && fov.Version > v0 && Math.Abs(fov.TweenTime - 0.12) < 1e-9);
            fov.Step(b, FovUntil.End, 0, -4, 0.05, "skill9082-start");
            Check("B 接手：栈顶 B 生效", fov.Target == -4);
            var v1 = fov.Version;
            Check("A 结束（被打断）：只撤 A 的，B 的 FOV 不动、不重新缓动", fov.PopGroup(a) == 1 && fov.Target == -4 && fov.Version == v1 && !fov.Stack.Contains(ta));
            Check("B 结束：栈空，缓回原值", fov.PopGroup(b) == 1 && !fov.Active && fov.Target == 0 && fov.Version > v1);
        }

        // ---- FOV：按住的 release / end 与秒数 ----
        {
            var fov = new FovModel();
            var hold = new HoldToken(9082);
            var cast = new Cast("skill9082#3");
            var rel = fov.Step(hold, FovUntil.Release, 0, 6, 0.1, "hold9082");
            var end = fov.Step(hold, FovUntil.End, 0, 12, 0.1, "hold9082");
            Check("按住期间一直生效（不再 0.4 秒后被撤）", fov.Target == 12 && fov.Stack.Contains(rel));
            Check("松开：until=end 的转给施放", fov.Regroup(hold, cast, t => t.Until == FovUntil.End) == 1 && Equals(end.Group, cast));
            Check("松开：其余（release / 秒数）撤掉", fov.PopGroup(hold) == 1 && fov.Target == 12 && !fov.Stack.Contains(rel));
            Check("施放结束：转来的那项撤掉", fov.PopGroup(cast) == 1 && !fov.Active);
            var t1 = fov.Step(cast, FovUntil.Seconds, 0.2, 5, 0.04, "punch");
            fov.Step(cast, FovUntil.End, 0, 9, 0.1, "start");
            Check("秒数到点只撤自己（压在下面时不改生效值）", fov.Pop(t1) == OwnedPop.Buried && fov.Target == 9);
            Check("重复撤：Absent", fov.Pop(t1) == OwnedPop.Absent);
            fov.Clear();
        }

        // ---- FOV：并发的按住（各自一份） ----
        {
            var fov = new FovModel();
            var h1 = new HoldToken(9081);
            var h2 = new HoldToken(9082);
            fov.Step(h1, FovUntil.Release, 0, 4, 0.1, "hold9081");
            fov.Step(h2, FovUntil.Release, 0, 8, 0.1, "hold9082");
            Check("两个按住：后按的在栈顶", fov.Target == 8);
            Check("先松开的那个只撤自己", fov.PopGroup(h1) == 1 && fov.Target == 8);
            Check("另一个松开：回原值", fov.PopGroup(h2) == 1 && !fov.Active);
        }

        // ---- 原版准星：多个持有者 ----
        {
            var sight = new SightModel();
            Check("没有持有者：不隐藏", !sight.Hidden);
            Check("形态准星隐藏：从无到有返回 true", sight.Hide("mode-crosshair:fist"));
            var plugin = new PluginOwner("m", "p", "scope");
            Check("插件也隐藏：已经隐藏着，返回 false", !sight.Hide(plugin) && sight.Hidden);
            Check("形态退出：插件还在，保持隐藏", !sight.Show("mode-crosshair:fist") && sight.Hidden);
            Check("插件撤销：最后一个，还原", sight.Show(plugin) && !sight.Hidden);
            Check("不在里面的撤销：什么都不做", !sight.Show(plugin));
        }

        // ---- 收枪：按持有者计数 ----
        {
            var w = new HolsterModel();
            var a = new Cast("A");
            var b = new Cast("B");
            Check("A 收枪：现在收", w.Lower(a) && w.Down);
            Check("B 也收枪：已经收着，不再收", !w.Lower(b) && w.Down && w.Count == 2);
            Check("A 结束：B 还收着，不抬", !w.Release(a, 0.2) && w.Down);
            Check("B 结束：没人收着了，抬枪", w.Release(b, 0.2) && !w.Down);
            Check("没收过枪的施放结束：不抬", !w.Release(new Cast("C"), 0.2));

            // A 被 B 打断（InterruptFor 在 InitSkill 之前）：同一批里 A 收尾、B 收枪 -> 枪一直收着，不抬起再放下
            w.Lower(a);
            w.BeginBatch();
            Check("批里 A 收尾：先不抬", !w.Release(a, 0.2) && w.Down);
            Check("批里 B 收枪：枪还收着，不用再收", !w.Lower(b) && w.Down);
            Check("批结束：B 收着，不抬", !w.EndBatch(out _) && w.Down);
            Check("B 结束：抬", w.Release(b, 0.2) && !w.Down);

            // 打断它的技能不收枪：批结束时抬（时长取 A 的）
            w.Lower(a);
            w.BeginBatch();
            w.Release(a, 0.3);
            Check("批结束：没人收着，抬（时长取收尾时的）", w.EndBatch(out var t) && Math.Abs(t - 0.3) < 1e-9 && !w.Down);

            // 形态收着枪：技能自己的 weapon_up 不抬；退出形态才抬
            var mode = new ModeToken("fist");
            Check("形态 enter 收枪", w.Lower(mode));
            Check("形态里技能的 weapon_up：形态还收着，不抬", !w.Raise(a, 0.2) && w.Down);
            Check("形态 exit 的 weapon_up：抬", w.Raise(mode, 0.25) && !w.Down);
            Check("没人收着时 weapon_up 照常抬（同原版：作者写了就执行）", w.Raise(a, 0.2));
            w.Lower(mode);
            w.Forget(mode, raised: true);
            Check("退出时补做切枪代替 weapon_up：忘掉持有者、枪算抬起", w.Count == 0 && !w.Down);
            w.Lower(a);
            w.Reset();
            Check("换关 / 复活（游戏重建武器视图）：清空", w.Count == 0 && !w.Down && !w.Release(a, 0.2));
        }

        // ---- 按住减速：乘在游戏此刻的速度上，只撤自己的份额 ----
        {
            var s = new SpeedShares();
            var h1 = new HoldToken(9081);
            var h2 = new HoldToken(9082);
            Check("按住：游戏速度 6 × 0.5", s.Add(h1, 0.5, 6) is double w1 && Math.Abs(w1 - 3) < 1e-6 && s.Applied == 3);
            Check("每帧：速度没被游戏改，不写（不再每帧 SetSpeed）", s.Observe(3) == null);
            Check("第二个按住：两份相乘 6 × 0.5 × 0.5", s.Add(h2, 0.5, 3) is double w2 && Math.Abs(w2 - 1.5) < 1e-6);
            Check("先松开的只撤自己：6 × 0.5", s.Remove(h1, 1.5) is double w3 && Math.Abs(w3 - 3) < 1e-6);
            // 游戏的"专注"减速在按住期间开始：游戏 SetSpeed(基础 × 0.4) = 2.4（不含我们的份额）
            Check("游戏改了速度：当作新的游戏速度，再乘上份额", s.Observe(2.4) is double w4 && Math.Abs(w4 - 1.2) < 1e-6 && Math.Abs(s.GameSpeed - 2.4) < 1e-9);
            Check("松开：回到游戏此刻的速度（专注减速保留）", s.Remove(h2, 1.2) is double w5 && Math.Abs(w5 - 2.4) < 1e-6 && s.Count == 0);

            // 专注在按住期间结束、同一帧松开：游戏已写回 6，不能把过期的减速写回去
            s.Add(h1, 0.5, 2.4);
            Check("同一帧游戏把速度改回 6 再松开：不写（游戏的值就是对的）", s.Remove(h1, 6) == null && s.Count == 0);
            Check("不在里面的撤销：不写", s.Remove(h2, 6) == null);
            Check("份额为 1 的不登记", s.Add(h1, 1.0, 6) == null && s.Count == 0);
        }

        // ---- 落点预览：每个按住一份 ----
        {
            var p = new AimPreviews();
            var rRmb = new SkillRow { Sid = 9081, Aim = new AimSpec { MaxRange = 10 } };
            var rE = new SkillRow { Sid = 9082, Aim = new AimSpec { MaxRange = 20 } };
            var h1 = new HoldToken(9081);
            var h2 = new HoldToken(9082);
            p.Begin(h1, rRmb, 1.0);
            p.Begin(h2, rE, 1.2);
            Check("两个同时按住：显示后按的", p.Top?.Row == rE && p.Count == 2);
            var e1 = p.End(h1);
            Check("先松开右键：拿到的是右键自己的落点设定（不是 E 的）", e1?.Row == rRmb && Math.Abs(e1.Start - 1.0) < 1e-9 && p.Top?.Row == rE);
            Check("E 的预览还在", p.End(h2)?.Row == rE && p.Count == 0 && p.Top == null);
            Check("重复结束：null", p.End(h2) == null);
        }

        // ---- 按住互斥（@skill(hold_exclusive=)） ----
        {
            Check("缺省 refuse：按住时再按别的按住类技能被拒", !HoldRules.Replaces(new SkillRow()) && new SkillRow().HoldExclusive == HoldRules.Refuse);
            Check("replace：新的顶替旧的", HoldRules.Replaces(new SkillRow { HoldExclusive = "replace" }));
            var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
            var spec = File.ReadAllText(Path.Combine(modkit, "runtime", "gfmod", "_skillspec.py"));
            string[] Tuple(string name) => System.Text.RegularExpressions.Regex.Match(spec, "\n" + name + @" = \(([^)]*)\)").Groups[1].Value
                .Split(',').Select(x => x.Trim().Trim('\'')).Where(x => x.Length > 0).ToArray();
            Check("HOLD_EXCLUSIVE / FOV_UNTIL 两边一致", Tuple("HOLD_EXCLUSIVE").SequenceEqual(HoldRules.Exclusive) && Tuple("FOV_UNTIL").SequenceEqual(FovUntil.Names),
                  $"py={string.Join(",", Tuple("HOLD_EXCLUSIVE"))} / {string.Join(",", Tuple("FOV_UNTIL"))}");
        }

        // ---- 插件：ctx.Camera / ctx.Crosshair 与平台共用一套持有者，卸载时撤掉自己的 ----
        {
            PresentOwners.Fov.Clear();
            PresentOwners.Sight.Clear();
            var cam = new PluginCamera("mymod", "main");
            var cross = new PluginCrosshair("mymod", "main");
            var other = new PluginCamera("other", "main");
            var cast = new Cast("skill9081#9");
            PresentOwners.Fov.Step(cast, FovUntil.End, 0, 10, 0.1, "skill");
            cam.PushFov("scope", -20, 0.2f);
            Check("插件压 FOV：栈顶生效", PresentOwners.Fov.Target == -20);
            other.PushFov("scope", 5);
            Check("别的插件同名持有者是另一项", PresentOwners.Fov.Target == 5 && PresentOwners.Fov.Stack.Count == 3);
            Check("PopFov：在栈里返回 true", other.PopFov("scope") && PresentOwners.Fov.Target == -20);
            Check("PopFov：不在栈里返回 false", !other.PopFov("scope"));
            cross.HideVanilla("scope");
            Check("插件隐藏原版准星", cross.VanillaHidden && PresentOwners.Sight.Hidden);
            Check("卸载：撤掉这个插件的全部持有者（FOV 与准星），施放的不动", PresentOwners.ReleasePlugin("mymod", "main") == 2 && PresentOwners.Fov.Target == 10 && !PresentOwners.Sight.Hidden);
            Check("RestoreVanilla：不在里面返回 false", !cross.RestoreVanilla("scope"));
            PresentOwners.Fov.Clear();
        }

        return failures;
    }
}
