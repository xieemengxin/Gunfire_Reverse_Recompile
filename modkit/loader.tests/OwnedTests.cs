// 共享表现状态的持有者 Owned<T>（Owned.cs）：栈顶生效、栈空回缺省；Pop 不在栈顶的持有者只拿掉、不改生效值；转交与换底。
// 技能手（HandAnimModel.cs）先用它；FOV、按住减速、收枪、原版准星显隐、落点预览以后同一个工具（用法见各用例）。
using System;
using System.Linq;
using GFMod.Loader;

static class OwnedTests
{
    sealed class Who
    {
        readonly string name;
        public Who(string n) => name = n;
        public override string ToString() => name;
    }

    public static int Run()
    {
        var failures = 0;
        void Check(string name, bool ok, string detail = "")
        {
            Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 持有者：{name} {(ok ? "" : detail)}");
            if (!ok) failures++;
        }

        {
            var fov = new Owned<double>(0.0);                  // FOV 偏移：缺省 0
            var a = new Who("skill9081#1");
            var b = new Who("skill9082#2");
            Check("栈空：生效值是缺省", fov.Current == 0 && fov.Top == null && fov.Count == 0);
            Check("压栈：栈顶生效，返回生效值变了", fov.Push(a, 8) && fov.Current == 8 && fov.IsTop(a));
            Check("后来的压在上面", fov.Push(b, -4) && fov.Current == -4 && fov.IsTop(b) && fov.Contains(a));
            Check("拿掉不在栈顶的：只拿掉，生效值不变（旧技能回弹不撤掉新技能的 FOV）", fov.Pop(a) == OwnedPop.Buried && fov.Current == -4 && !fov.Contains(a));
            Check("拿掉栈顶：生效值回下一项 / 缺省", fov.Pop(b) == OwnedPop.Top && fov.Current == 0 && fov.Count == 0);
            Check("拿掉不在栈里的：Absent", fov.Pop(a) == OwnedPop.Absent && fov.Pop(null) == OwnedPop.Absent);
        }

        {
            var hand = new Owned<string>(() => "FormIdle");     // 缺省值现算
            var a = new Who("a");
            var b = new Who("b");
            hand.Push(a, "Uppercut");
            hand.Push(b, "SlamRaise");
            Check("已在栈里的再压：挪到栈顶、换值", hand.Push(a, "Punch") && hand.IsTop(a) && hand.Current == "Punch" && hand.Items.Select(x => x.Key).SequenceEqual(new object[] { b, a }));
            Check("同一持有者同一个值再压：生效值没变", !hand.Push(a, "Punch"));
            Check("TryGet 取某个持有者的值", hand.TryGet(b, out var bv) && bv == "SlamRaise" && !hand.TryGet(new Who("x"), out _));
            Check("拿掉栈顶后下一项生效", hand.Pop(a) == OwnedPop.Top && hand.Current == "SlamRaise");
            Check("缺省值现算（栈空时）", hand.Pop(b) == OwnedPop.Top && hand.Current == "FormIdle");
            Check("ToString 便于日志", hand.Push(a, "X") && hand.ToString() == "[a=X]");
        }

        {
            var hand = new Owned<string>("Hidden");
            var hold = new Who("hold9082#3");
            var cast = new Who("skill9082#4");
            var cannon = new Who("skill9091#5");
            hand.Push(hold, "SlamRaise");
            hand.Push(cannon, "CannonFire");
            Check("转交：位置与值不变（按住松开成施放）", hand.Transfer(hold, cast) && !hand.Contains(hold) && hand.TryGet(cast, out var cv) && cv == "SlamRaise" && hand.IsTop(cannon));
            Check("转交：目标已在栈里 / 来源不在栈里时不转", !hand.Transfer(cannon, cast) && !hand.Transfer(hold, new Who("y")));
            Check("换底：拿掉符合条件的", hand.RemoveAll(o => o == cast) == 1 && hand.Count == 1 && hand.IsTop(cannon));
            hand.Clear();
            Check("清空：回缺省", hand.Count == 0 && hand.Current == "Hidden");
        }

        {
            // 持有者按 Equals 比较：(sid, 序号) 元组、插件字符串
            var slow = new Owned<double>(1.0);                 // 按住减速：缺省 1 倍
            Check("元组持有者", slow.Push((9081, 1), 0.45) && slow.Push((9082, 2), 0.6) && slow.Pop((9081, 1)) == OwnedPop.Buried && slow.Current == 0.6);
            Check("字符串持有者（插件）", slow.Push("plugin:hitmarkers", 0.8) && slow.Pop("plugin:hitmarkers") == OwnedPop.Top && slow.Current == 0.6);
            Check("压 null 持有者报错", Throws(() => slow.Push(null, 1)));
        }

        return failures;
    }

    static bool Throws(Action a)
    {
        try { a(); }
        catch (ArgumentNullException) { return true; }
        return false;
    }
}
