// 充能技能（拳师手炮 9091：4 格、每格 1.44 秒）的客户端时间线：服务器冷却包 -> 客户端冷却节点 -> 可用格数 / 本地能否施放 / 准星。
// 客户端冷却节点按 IDA 里的 CDNode / CoolDownManager 建模（CDNode.Init、CoolDownManager.CallCD / GetCD / GetTotalRemainTime / GetCacheRemainTime / GetSumTime）。
using System;
using System.Collections.Generic;
using System.Linq;
using GFMod.Loader;

static class ChargeTimelineTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 充能时间线：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    /// <summary>
    ///     客户端的 CDNode：收到 GS2CPerformColdTimeAdd(总剩余, 缓存剩余, 缓存总长) 时 Init——RemainTime = TotalRemainTime = 总剩余；
    ///     之后每帧 CallCD：RemainTime = max(RemainTime - dt, 0.01)、CacheRemainTime -= dt，TotalRemainTime 不变；
    ///     TotalRemainTime - 收包后经过的时间 &lt; 0 时节点删除（各 Get 返回 0）。（服务器帧对时的 0.5 / 1.5 倍速修正不影响这里的结论，不建模。）
    /// </summary>
    sealed class CdNode
    {
        public bool Alive;
        public double RemainTime, CacheRemainTime, CacheSumTime, TotalRemainTime, Elapsed;

        public void Packet(double total, double cache = 0, double cacheSum = 0)
        {
            if (total <= 0) { Alive = false; return; }          // GS2CColdTimeDel / 冷却已转好
            Alive = true;
            RemainTime = TotalRemainTime = total;
            CacheRemainTime = cache;
            CacheSumTime = cacheSum;
            Elapsed = 0;
        }

        public void Tick(double dt)
        {
            if (!Alive) return;
            Elapsed += dt;
            if (TotalRemainTime - Elapsed < 0) { Alive = false; return; }
            RemainTime = Math.Max(RemainTime - dt, 0.01);
            CacheRemainTime -= dt;
        }

        public double GetCD => Alive ? RemainTime : 0;
        public double GetTotalRemainTime => Alive ? TotalRemainTime : 0;
        public double GetCacheRemainTime => Alive ? CacheRemainTime : 0;
        public double GetSumTime => Alive ? CacheSumTime : 0;

        /// <summary>加载器现在的读法（SkillInput.Clock）。</summary>
        public ChargeClock Clock => new(GetCD, GetCacheRemainTime, GetSumTime);
    }

    /// <summary>
    ///     逻辑层 performcon 的整格冷却（只到 GS2CColdTimeAdd 需要的量）：m_ColdTime = 全部格子恢复完的时刻；
    ///     施放 AddColdTime(每格)、DelCoverColdTime（返还一格）、ModifyColdTime（推进正在恢复的那一格）、PerformColdTimeChange（冷却中改了每格冷却：缓存冷却）。
    /// </summary>
    sealed class Server
    {
        public double Now, End, Per, CacheEnd, CacheSum;
        public int Max;
        readonly CdNode client;

        public Server(CdNode c, double per, int max) { client = c; Per = per; Max = max; }

        double Total => Math.Max(0, End - Now);
        double Cache => Math.Max(0, CacheEnd - Now);
        public int Cover => Total <= 0 ? Max : Cache > 0 ? Max - (int)Math.Floor((Total - Cache) / Per + 1e-9) - 1 : Max - (int)Math.Ceiling(Total / Per - 1e-9);

        void Send() => client.Packet(Total, Cache, Cache > 0 ? CacheSum : 0);

        public bool Use()
        {
            if (Cover <= 0) return false;
            End = Math.Max(End, Now) + Per;
            Send();
            return true;
        }

        public void DelCover() { if (Total > 0) { End = Math.Max(Now, End - (Cache > 0 ? CacheSum : Per)); Send(); } }

        public void Modify(double dt)
        {
            if (Total <= 0) return;
            var now = Cache > 0 ? Cache : Total - Per * (Max - 1 - Cover);
            var real = Math.Max(-now, dt);
            if (Cache > 0) CacheEnd += real;
            End += real;
            Send();
        }

        public void ColdTimeChange(double newPer)
        {
            if (Total > 0)
            {
                var wait = Max - Cover - 1;
                if (Cache <= 0) { CacheEnd = End - wait * Per; CacheSum = Per; }
                End = CacheEnd + wait * newPer;
                Per = newPer;
                Send();
            }
            else Per = newPer;
        }
    }

    const double Dt = 0.02;

    /// <summary>跑 seconds 秒，记下每次可用格数变化（读数方式由 read 决定）。</summary>
    static List<int> Run(Server s, CdNode c, double seconds, Func<CdNode, int> read, List<double> at = null)
    {
        var seen = new List<int> { read(c) };
        for (var t = 0.0; t < seconds; t += Dt)
        {
            s.Now += Dt;
            c.Tick(Dt);
            var l = read(c);
            if (l != seen[^1]) { seen.Add(l); at?.Add(s.Now); }
        }

        return seen;
    }

    static int Left(CdNode c, double per, int max) => c.Clock.Left(per, max);

    public static int Run()
    {
        const double per = 1.44;
        const int max = 4;

        {
            // 打空：4 发间隔 0.33 秒（本地 CanFire 用同一个读数），再等着
            var c = new CdNode();
            var s = new Server(c, per, max);
            var fired = 0;
            for (var t = 0.0; t < 1.5 && fired < 4; t += Dt)
            {
                if (fired == 0 || t >= fired * 0.33)
                    if (Left(c, per, max) > 0 && s.Use()) fired++;
                s.Now += Dt;
                c.Tick(Dt);
            }

            Check("连发 4 发后客户端与服务器都是 0 格", fired == 4 && Left(c, per, max) == 0 && s.Cover == 0, $"fired={fired} left={Left(c, per, max)} cover={s.Cover}");
            var probe = new CdNode { Alive = c.Alive, RemainTime = c.RemainTime, CacheRemainTime = c.CacheRemainTime, CacheSumTime = c.CacheSumTime, TotalRemainTime = c.TotalRemainTime, Elapsed = c.Elapsed };
            var probeServer = new Server(probe, per, max) { Now = s.Now, End = s.End };
            var old = Run(probeServer, probe, 8, n => SkillMath.ChargesAvailable(n.GetTotalRemainTime, per, max));
            Check("旧读法（GetTotalRemainTime，收包时的快照）：0 格一直停到节点删除、一次跳回 4 格（实机现象）", old.SequenceEqual(new[] { 0, 4 }), string.Join(",", old));

            var at = new List<double>();
            var seq = Run(s, c, 8, n => Left(n, per, max), at);
            Check("新读法（GetCD 的实时总剩余）：0 -> 1 -> 2 -> 3 -> 4 逐格恢复", seq.SequenceEqual(new[] { 0, 1, 2, 3, 4 }), string.Join(",", seq));
            var gaps = at.Zip(at.Skip(1), (a, b) => b - a).ToList();
            Check("每格间隔 = 每格冷却", gaps.Count == 3 && gaps.All(g => Math.Abs(g - per) < 3 * Dt), string.Join(",", gaps.Select(g => g.ToString("0.00"))));
        }

        {
            // 恢复一格就能打一格：打空后第一格回来立刻能放，放完又是 0 格；准星进度随正在恢复的那一格走
            var c = new CdNode();
            var s = new Server(c, per, max);
            for (var i = 0; i < 4; i++) s.Use();
            var (l0, p0) = CrosshairModel.ChargeState(c.Clock, per, max);
            Run(s, c, per + Dt, n => Left(n, per, max));
            var left1 = Left(c, per, max);
            var ok = left1 == 1 && s.Use() && Left(c, per, max) == 0 && s.Cover == 0;
            Run(s, c, per / 2, n => Left(n, per, max));
            var (l2, p2) = CrosshairModel.ChargeState(c.Clock, per, max);
            Check("打空后恢复一格就能放一发", ok, $"left1={left1}");
            Check("准星：打空时 0 格进度 0，等半格时进度约 0.5", l0 == 0 && p0 < 0.02 && l2 == 0 && Math.Abs(p2 - 0.5) < 0.05, $"{l0}/{p0:0.00} {l2}/{p2:0.00}");
        }

        {
            // 部分消耗：打 2 发 -> 2 -> 3 -> 4（旧读法 2 -> 4）
            var c = new CdNode();
            var s = new Server(c, per, max);
            s.Use(); s.Use();
            var seq = Run(s, c, 4, n => Left(n, per, max));
            Check("打 2 发：2 -> 3 -> 4", seq.SequenceEqual(new[] { 2, 3, 4 }), string.Join(",", seq));
        }

        {
            // 扩容弹仓满级：打空后下一发的恢复减半（ModifyColdTime(-每格 × 0.5)），第一格 0.72 秒回来，之后每格 1.44 秒
            var c = new CdNode();
            var s = new Server(c, per, max);
            for (var i = 0; i < 4; i++) s.Use();
            s.Modify(-per * 0.5);
            var at = new List<double>();
            var t0 = s.Now;
            var seq = Run(s, c, 6, n => Left(n, per, max), at);
            Check("扩容弹仓：第一格恢复减半、之后逐格", seq.SequenceEqual(new[] { 0, 1, 2, 3, 4 }) && Math.Abs(at[0] - t0 - per / 2) < 3 * Dt && Math.Abs(at[1] - at[0] - per) < 3 * Dt,
                  string.Join(",", seq) + " " + string.Join(",", at.Select(x => (x - t0).ToString("0.00"))));
        }

        {
            // 余弹回填：返还一格（DelCoverColdTime）——立刻多 1 格
            var c = new CdNode();
            var s = new Server(c, per, max);
            for (var i = 0; i < 4; i++) s.Use();
            Run(s, c, 0.3, n => Left(n, per, max));
            s.DelCover();
            Check("余弹回填：返还一格后立刻 1 格", Left(c, per, max) == 1 && s.Cover == 1, $"left={Left(c, per, max)} cover={s.Cover}");
            s.Modify(-per * 0.5);
            var seq = Run(s, c, 6, n => Left(n, per, max));
            Check("余弹回填：推进恢复进度后照样逐格", seq.SequenceEqual(new[] { 1, 2, 3, 4 }), string.Join(",", seq));
        }

        {
            // 觉醒充能 +1（MaxCover 5，同步过来的上限）与恢复倍数（每格 1.6 -> 1.44，冷却中改：缓存冷却）
            var c = new CdNode();
            var s = new Server(c, 1.6, 5);
            for (var i = 0; i < 5; i++) s.Use();
            var seq5 = Run(s, c, 9, n => Left(n, 1.6, 5));
            Check("充能 +1：5 格逐格恢复", seq5.SequenceEqual(new[] { 0, 1, 2, 3, 4, 5 }), string.Join(",", seq5));

            for (var i = 0; i < 5; i++) s.Use();
            Run(s, c, 0.4, n => Left(n, 1.6, 5));
            s.ColdTimeChange(1.44);                                                  // 正在恢复的那格还剩 1.2 秒（旧时长）、其余每格 1.44
            var cached = c.GetCacheRemainTime > 0 && Math.Abs(c.GetSumTime - 1.6) < 1e-9;
            var (lc, pc) = CrosshairModel.ChargeState(c.Clock, 1.44, 5);
            var at = new List<double>();
            var t0 = s.Now;
            var seq = Run(s, c, 8, n => Left(n, 1.44, 5), at);
            Check("恢复倍数在冷却中生效（缓存冷却）：客户端收到缓存剩余 / 总长，进度按旧格的总长算", cached && lc == 0 && Math.Abs(pc - 0.4 / 1.6) < 0.03, $"cached={cached} {lc}/{pc:0.00}");
            Check("缓存冷却：第一格按剩下的旧时长回来，之后每格 1.44 秒、0 -> 5 逐格", seq.SequenceEqual(new[] { 0, 1, 2, 3, 4, 5 }) && Math.Abs(at[0] - t0 - 1.2) < 3 * Dt &&
                                                                     at.Zip(at.Skip(1), (a, b) => b - a).All(g => Math.Abs(g - 1.44) < 3 * Dt),
                  string.Join(",", seq) + " " + string.Join(",", at.Select(x => (x - t0).ToString("0.00"))));
        }

        Check("技能栏读秒：有缓存冷却时下一格 = 缓存剩余", Math.Abs(new ChargeClock(3.0, 0.5, 1.6).Next(1.44) - 0.5) < 1e-9 && new ChargeClock(3.0, 0.5, 1.6).Left(1.44, 4) == 4 - 1 - 1 &&
                                                       Math.Abs(new ChargeClock(3.0, 0.5, 1.6).NextTotal(1.44) - 1.6) < 1e-9 && new ChargeClock(2.0, -0.3, 1.6).Left(1.44, 4) == 2);
        return failures;
    }
}
