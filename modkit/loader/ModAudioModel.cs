// mod 自带声音的纯规则（离线可测，引擎胶水在 ModAudio.cs）：client.json 里 sound 步骤的新键（wav / bus / space / volume / pitch，
// SDK skillspec._sound_step 规范化；加载器 0.8.0 起）的扫描期核对、分组名、音高随机、到点回收的时长、同时发声的名额、探针的测试音。
// 规格只有一份：分组表 / 参数范围 / 名额取 Spec.Sound（权威来源 skillspec.SOUND_*）。
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace GFMod.Loader;

public static class SoundRoute
{
    public const string WavKey = "wav";
    public const int MaxPositions = 3;          // 一个步骤最多几个声源（at="hits" 的霰弹命中声，同原版 sound 分支）
    const double Tail = 0.1;                    // 到点回收的余量（秒）：AudioSource 停在片段末尾之后

    /// <summary>这一步是不是 mod 自带的声音（产物里有 wav 键）；否则是原版 Wwise 音效（path），走原来的 SoundEffectNew。</summary>
    public static bool IsMod(SkillStep st) => st.Do == "sound" && st.Str.ContainsKey(WavKey);

    /// <summary>wav 的相对路径：字符见 Spec.Sound.WavRelRe，不以 / 开头、不含 .. 段（skillspec.mod_wav_of 同一规则）。</summary>
    public static bool WavPathOk(string rel) =>
        rel != null && Regex.IsMatch(rel, Spec.Sound.WavRelRe) && !rel.StartsWith("/", StringComparison.Ordinal) && !rel.Split('/').Contains("..");

    /// <summary>bus + space -> MasterBUS 的分组名；不认识返回 null。</summary>
    public static string Group(string bus, string space) => bus != null && space != null && Spec.Sound.Groups.TryGetValue(bus + "." + space, out var g) ? g : null;

    /// <summary>扫描期核对 mod 声音步骤的新键（SDK 必写全）；不是 mod 声音或没问题返回 null。</summary>
    public static string Check(SkillStep st, bool heroHold = false)
    {
        if (st.Str.TryGetValue("loop", out var loop) &&
            (!heroHold || !IsMod(st) || loop != "hold" || st.Str.GetValueOrDefault("at") != "self" || st.Str.GetValueOrDefault("space") != "2d" ||
             (st.Str.TryGetValue("for", out var audience) && audience != "self")))
            return "loop=hold 只用于英雄 show[hold] 的本机 WAV（at=self，space=2d）";
        if (!IsMod(st)) return null;
        var wav = st.Str[WavKey];
        if (st.Str.ContainsKey("path")) return $"sound 步骤同时有 path 与 wav（'{wav}'）";
        if (!WavPathOk(wav)) return $"sound 的 wav '{wav}' 不是 mod 目录里的相对路径（.wav，不含 ..）";
        st.Str.TryGetValue("bus", out var bus);
        st.Str.TryGetValue("space", out var space);
        if (Group(bus, space) == null) return $"sound 的 bus '{bus}' / space '{space}' 不认识（bus：{string.Join(" / ", Spec.Sound.Buses)}；space：{string.Join(" / ", Spec.Sound.Spaces)}）";
        var (vlo, vhi) = Spec.Sound.ParamRanges["volume"];
        if (!st.Num.TryGetValue("volume", out var vol) || vol < vlo || vol > vhi) return $"sound 的 volume 缺失或不在 [{vlo}, {vhi}] 内";
        var (plo, phi) = Spec.Sound.ParamRanges["pitch"];
        if (st.Vec is not { Length: 2 } || st.Vec[0] < plo || st.Vec[1] > phi || st.Vec[0] > st.Vec[1]) return $"sound 的 pitch 必须是 [最小, 最大]，在 [{plo}, {phi}] 内";
        return null;
    }

    /// <summary>pitch 区间里取一个（r 是 [0, 1) 的随机数）。</summary>
    public static double PickPitch(double lo, double hi, double r) => lo + (hi - lo) * r;

    /// <summary>一个声源占用多久：片段长度按音高缩放（音高 2 = 播一半的时间）再加一点余量；到点 ModAudio.Tick 停掉并归还名额。</summary>
    public static double Hold(double clipSeconds, double pitch) => clipSeconds / pitch + Tail;

    /// <summary>探针的测试音：正弦，首尾各 10 毫秒线性淡入淡出（避免爆音），单声道交错浮点。</summary>
    public static float[] Tone(int rate, double seconds, double freq, double amp)
    {
        var n = (int)Math.Round(rate * seconds);
        var fade = Math.Max(1, (int)(rate * 0.01));
        var o = new float[n];
        for (var i = 0; i < n; i++)
        {
            var env = Math.Min(1.0, Math.Min(i, n - 1 - i) / (double)fade);
            o[i] = (float)(amp * env * Math.Sin(2 * Math.PI * freq * i / rate));
        }

        return o;
    }
}

/// <summary>
///     同时发声的名额（全部 mod 合计 Spec.Sound.MaxVoices）：每个名额一个声源对象，记"用到什么时候"。取名额先复用已到点的，没有就新开，
///     到上限返回 -1（这次不播，日志 result=limit）。Unity 真实发声只有 32 个、与游戏自己的 Master Audio 声音共用（research 2.6），所以设上限。
/// </summary>
public sealed class VoiceSlots
{
    readonly List<double> ends = new();
    readonly List<bool> live = new();
    readonly List<HoldToken> holders = new();
    public readonly int Max;

    public VoiceSlots(int max) => Max = max;

    /// <summary>已开出的名额数（= 声源对象数）。</summary>
    public int Count => ends.Count;

    /// <summary>正在用（播放中、还没回收）的名额数。</summary>
    public int Live => live.Count(x => x);

    /// <summary>挑一个名额（不占用）：先复用空闲 / 已到点的，没有就是新名额 Count（调用方先建好声源再 Use），都在用返回 -1。</summary>
    public int Pick(double now)
    {
        for (var i = 0; i < ends.Count; i++)
            if (!live[i] || ends[i] <= now) return i;
        return ends.Count < Max ? ends.Count : -1;
    }

    /// <summary>占用 Pick 挑出的名额，用到 end。</summary>
    public void Use(int i, double end, HoldToken owner = null)
    {
        if (i == ends.Count)
        {
            ends.Add(end);
            live.Add(true);
            holders.Add(owner);
            return;
        }

        holders[i] = owner;
        ends[i] = owner == null ? end : double.PositiveInfinity;
        live[i] = true;
    }

    /// <summary>到点了、还没回收的名额（调用方停掉声源后 Release）。</summary>
    public List<int> Due(double now)
    {
        var o = new List<int>();
        for (var i = 0; i < ends.Count; i++)
            if (live[i] && ends[i] <= now) o.Add(i);
        return o;
    }

    public IEnumerable<int> HeldBy(HoldToken owner)
    {
        for (var i = 0; i < Count; i++)
            if (owner != null && ReferenceEquals(owner, holders[i])) yield return i;
    }

    public void Release(int i) { live[i] = false; holders[i] = null; }

    /// <summary>全部收回（换场景 / 退局）：返回原来在用的名额号。</summary>
    public List<int> ReleaseAll()
    {
        var o = new List<int>();
        for (var i = 0; i < ends.Count; i++)
        {
            if (live[i]) o.Add(i);
            Release(i);
        }

        return o;
    }
}
