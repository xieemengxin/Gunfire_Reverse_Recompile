// 自定义节点负责销毁的对象（NodeObjects：Root + Own 登记的）与结束判定（NodeReaper：skill-gone / orphan、批量结束的范围、结束后的核对时机）的纯逻辑测试。
// 游戏里 T = UnityEngine.Object（alive = Unity 的 != null，destroy = Object.Destroy）；这里用假对象记录销毁。
using System;
using GFMod.Loader;

static class NodeObjectsTests
{
    sealed class Obj
    {
        public readonly string Name;
        public bool Dead, Sticky;     // Sticky：销毁不掉（模拟漏掉）
        public int Destroys;
        public Obj(string n) => Name = n;
        public override string ToString() => Name;
    }

    public static int Run()
    {
        var failures = 0;
        void Check(string name, bool ok, string detail = "")
        {
            Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 节点对象：{name} {(ok ? "" : detail)}");
            if (!ok) failures++;
        }

        NodeObjects<Obj> New() => new(o => !o.Dead, o => { o.Destroys++; if (!o.Sticky) o.Dead = true; });

        {
            var set = New();
            var root = new Obj("root");
            var a = new Obj("a"); var b = new Obj("b"); var c = new Obj("c");
            Check("Own 返回原对象", ReferenceEquals(set.Own(a), a));
            set.Own(b); set.Own(c); set.Own(a);
            Check("重复登记只算一次", set.Owned == 3, set.Owned.ToString());
            b.Dead = true;                       // 节点自己提前销毁的（命中消失）
            var n = set.Close(root);
            Check("结束时销毁 Root 与仍存活的登记对象（已销毁的跳过）", n == 3 && root.Dead && a.Dead && c.Dead && b.Destroys == 0, $"n={n}");
            Check("不在 Root 下面的登记对象也销毁（不靠父子关系）", a.Destroys == 1 && c.Destroys == 1);
            Check("核对：没有漏掉的", set.Leaked().Count == 0);
            Check("再次 Close 不重复销毁", set.Close(root) == 0 && root.Destroys == 1);
        }
        {
            var set = New();
            var root = new Obj("root");
            set.Own(root);
            Check("登记的就是 Root 不重复算", set.Close(root) == 1 && root.Destroys == 1);
        }
        {
            var set = New();
            set.Close(new Obj("root"));
            var late = new Obj("late");
            set.Own(late);
            Check("结束后再登记的当场销毁", late.Dead && set.LateOwned == 1);
            Check("结束后再登记的也参与核对", set.Leaked().Count == 0);
        }
        {
            var set = New();
            var stuck = new Obj("stuck") { Sticky = true };
            set.Own(stuck);
            set.Close(new Obj("root"));
            var leaked = set.Leaked();
            Check("核对出销毁后仍存活的对象（leaked）", leaked.Count == 1 && leaked[0] == stuck, string.Join(",", leaked));
        }
        {
            var set = New();
            Check("登记 null 不出错", set.Own(null) == null && set.Owned == 0);
            Check("没有 Root（null）也能结束", set.Close(null) == 0);
            var throwing = new NodeObjects<Obj>(o => !o.Dead, o => throw new InvalidOperationException("boom"));
            throwing.Own(new Obj("x"));
            Check("销毁抛异常不影响其它对象、不往外抛", throwing.Close(new Obj("r")) == 2 && throwing.Leaked().Count == 2);
        }

        Check("所属施放已收尾 -> skill-gone", NodeReaper.Decide(true, 0.1f, 3.5f) == "skill-gone");
        Check("时长内继续推进", NodeReaper.Decide(false, 3.9f, 3.5f) == null);
        Check("超过时长 + 宽限 -> orphan（被顶掉、收不到结束回调）", NodeReaper.Decide(false, 4.01f, 3.5f) == "orphan");
        Check("换关 / 回大厅：全部节点在范围内", NodeReaper.InScope("a", null) && NodeReaper.InScope("b", null));
        Check("插件停用：只结束这个 mod 的节点", NodeReaper.InScope("a", "a") && !NodeReaper.InScope("b", "a"));
        Check("结束后隔两帧才核对", !NodeReaper.SweepDue(100, 101) && NodeReaper.SweepDue(100, 102));

        // 托管物体：加载期建的宿主要 HideAndDontSave（只做 DontDestroyOnLoad 会在第一个场景载入时被销毁，代理组件的 Update 一次都不跑）
        Check("持久的托管物体设 HideAndDontSave（61，含 DontSave 52）", ManagedObjectRules.HostFlags(true) == 61
            && (ManagedObjectRules.HostFlags(true) & ManagedObjectRules.DontSave) == ManagedObjectRules.DontSave);
        Check("非持久的不设", ManagedObjectRules.HostFlags(false) == 0);
        Check("宿主死亡提示：加载期 / 运行中 / 插件撤销",
            ManagedObjectRules.DeathHint(true, false, false).Contains("加载期") && ManagedObjectRules.DeathHint(true, true, false).Contains("被销毁")
            && ManagedObjectRules.DeathHint(true, true, true) == "插件撤销" && ManagedObjectRules.DeathHint(false, false, false) == "插件撤销");

        // Finish：ShootEnd 挂在技能对象上，连发时新旧施放共用——旧节点不能置位
        Check("Finish：当前施放、技能对象上只有自己 -> 置 ShootEnd（载体与逻辑层一起结束）",
            NodeReaper.Finish(true, false, false, true, 0) == NodeReaper.FinishMode.Carrier);
        Check("Finish：所属施放已被新的施放顶掉 -> 只结束自己的客户端节点",
            NodeReaper.Finish(true, false, false, false, 0) == NodeReaper.FinishMode.LocalOnly);
        Check("Finish：同一技能对象上还有别的节点在跑 -> 只结束自己（不连带结束别人的载体）",
            NodeReaper.Finish(true, false, false, true, 1) == NodeReaper.FinishMode.LocalOnly);
        Check("Finish：别人施放的、已结束的、已经 Finish 过的 -> 忽略",
            NodeReaper.Finish(false, false, false, true, 0) == NodeReaper.FinishMode.Ignore
            && NodeReaper.Finish(true, true, false, true, 0) == NodeReaper.FinishMode.Ignore
            && NodeReaper.Finish(true, false, true, true, 0) == NodeReaper.FinishMode.Ignore);
        return failures;
    }
}
