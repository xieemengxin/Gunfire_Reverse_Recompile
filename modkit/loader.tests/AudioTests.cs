// mod 自带的声音（加载器 0.8.0）：WAV 解码与 SDK 构建期核对用同一组样本（sdk/tests/data/wav_vectors.json）对结果、wav 路径规则两层一致、
// client.json 里 sound 步骤新键的扫描期核对（SoundRoute.Check）、同时发声的名额（VoiceSlots）、到点时长与探针测试音。
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using GFMod.Loader;

static class AudioTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 声音：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static ScanResult Scan(Func<string> newRoot, string step)
    {
        var dir = newRoot();
        Directory.CreateDirectory(Path.Combine(dir, "m", "logic"));
        File.WriteAllText(Path.Combine(dir, "m", "mod.json"), "{\"id\":\"m\",\"version\":\"1.0\",\"modules\":[]}");
        File.WriteAllText(Path.Combine(dir, "m", "client.json"),
            "{\"skills\":[{\"sid\":9081,\"show\":{\"start\":[" + step + "]},\"nodes\":[{\"index\":0,\"name\":\"T\",\"kind\":\"Timer\",\"params\":{\"time\":1.0}," +
            "\"show\":{\"end\":[" + step + "]}}]}]}");
        return ModScanner.Scan(dir);
    }

    const string Good = "{\"do\":\"sound\",\"at\":\"end\",\"delay\":0.0,\"wav\":\"sounds/a.wav\",\"bus\":\"weapon\",\"space\":\"3d\",\"volume\":0.8,\"pitch\":[0.95,1.05]}";

    public static int Run(Func<string> newRoot)
    {
        failures = 0;
        var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
        using var doc = JsonDocument.Parse(File.ReadAllText(Path.Combine(modkit, "sdk", "tests", "data", "wav_vectors.json")));

        // ---- 解码：与 SDK gfmod_sdk/wav.py 同一组样本、同一组错误代号
        var n = 0;
        foreach (var v in doc.RootElement.GetProperty("vectors").EnumerateArray())
        {
            n++;
            var name = v.GetProperty("name").GetString();
            var head = Convert.FromBase64String(v.GetProperty("b64").GetString());
            var bytes = new byte[head.Length + v.GetProperty("pad").GetInt32()];       // 同 make_wav_vectors.bytes_of：末尾补 pad 个 0
            head.CopyTo(bytes, 0);
            var e = v.GetProperty("expect");
            var info = WavDecode.Parse(bytes, out var err);
            if (e.TryGetProperty("error", out var code))
            {
                Check($"样本 {name}：错误代号与 SDK 相同", info == null && err == code.GetString(), $"got {err}");
                continue;
            }

            var ok = info != null && info.Channels == e.GetProperty("channels").GetInt32() && info.Rate == e.GetProperty("rate").GetInt32() &&
                     info.Bits == e.GetProperty("bits").GetInt32() && info.Float == e.GetProperty("float").GetBoolean() && info.Frames == e.GetProperty("frames").GetInt32();
            var want = e.GetProperty("samples").EnumerateArray().Select(x => x.GetDouble()).ToArray();
            var got = ok ? WavDecode.Samples(bytes, info) : Array.Empty<float>();
            ok = ok && got.Length == info.Frames * info.Channels && want.Select((w, i) => Math.Abs(got[i] - w) < 1e-6).All(x => x);
            Check($"样本 {name}：声道 / 采样率 / 位数 / 帧数与 SDK 相同、采样值对", ok, $"err={err} got={string.Join(",", got.Take(want.Length))}");
        }

        Check("样本数据读到了（含 30 秒边界与超长）", n >= 20, n.ToString());
        foreach (var p in doc.RootElement.GetProperty("paths").EnumerateArray())
        {
            var rel = p.GetProperty("rel").GetString();
            Check($"wav 路径规则与 SDK mod_wav_of 相同：'{rel}'", SoundRoute.WavPathOk(rel) == p.GetProperty("ok").GetBoolean());
        }

        // ---- 扫描期核对 client.json 的新键（SDK 写全；缺 / 错的整个 mod 解析失败）
        var r = Scan(newRoot, Good);
        var st = r.Ok ? r.Mods[0].Skills[0].Show["start"][0] : null;
        Check("扫描：mod 声音步骤读成 wav / bus / space（Str）、volume（Num）、pitch（Vec）", r.Ok && SoundRoute.IsMod(st) && st.Str["wav"] == "sounds/a.wav" && st.Str["bus"] == "weapon" &&
              st.Str["space"] == "3d" && st.Num["volume"] == 0.8 && st.Vec is [0.95, 1.05] && SoundRoute.Check(st) == null, r.Error);
        var plain = Scan(newRoot, "{\"do\":\"sound\",\"path\":\"Res/Sound/x\",\"at\":\"end\",\"delay\":0.0}");
        Check("扫描：原版写法（path）不是 mod 声音，照旧", plain.Ok && !SoundRoute.IsMod(plain.Mods[0].Skills[0].Show["start"][0]), plain.Error);
        foreach (var (label, step, want) in new[]
                 {
                     ("bus 不认识", Good.Replace("\"weapon\"", "\"music\""), "bus 'music'"),
                     ("space 不认识", Good.Replace("\"3d\"", "\"4d\""), "space '4d'"),
                     ("wav 逃出 mod 目录", Good.Replace("sounds/a.wav", "../a.wav"), "不是 mod 目录里的相对路径"),
                     ("volume 缺失", Good.Replace(",\"volume\":0.8", ""), "volume"),
                     ("volume 超范围", Good.Replace("0.8", "1.5"), "volume"),
                     ("pitch 不是区间", Good.Replace("[0.95,1.05]", "1.0"), "pitch"),
                     ("pitch 最小大于最大", Good.Replace("[0.95,1.05]", "[1.2,1.0]"), "pitch"),
                     ("同时有 path", Good.Replace("\"wav\"", "\"path\":\"Res/Sound/x\",\"wav\""), "path 与 wav"),
                 })
        {
            var bad = Scan(newRoot, step);
            Check($"扫描拒绝：{label}", !bad.Ok && bad.Error != null && bad.Error.Contains(want), bad.Error);
        }

        // ---- 分组、时长、音高
        Check("分组：bus + space -> MasterBUS 的分组名（Spec.Sound.Groups）", SoundRoute.Group("skill", "2d") == "Hero_skill" && SoundRoute.Group("skill", "3d") == "Hero_skill_3D" &&
              SoundRoute.Group("weapon", "3d") == "Wpn_3D" && SoundRoute.Group("monster", "2d") == "Monster" && SoundRoute.Group("voice", "3d") == "Hero_voc" &&
              SoundRoute.Group("x", "2d") == null && SoundRoute.Group(null, "2d") == null && Spec.Sound.Mixer == "MasterBUS");
        Check("到点时长：片段长度 / 音高 + 余量；音高在区间里取", Math.Abs(SoundRoute.Hold(1.0, 2.0) - 0.6) < 1e-9 && Math.Abs(SoundRoute.Hold(0.5, 1.0) - 0.6) < 1e-9 &&
              SoundRoute.PickPitch(0.9, 1.1, 0) == 0.9 && Math.Abs(SoundRoute.PickPitch(0.9, 1.1, 0.5) - 1.0) < 1e-12 && SoundRoute.PickPitch(1, 1, 0.7) == 1);
        var tone = SoundRoute.Tone(44100, 0.5, 440, 0.3);
        Check("探针测试音：0.5 秒、峰值不超过幅度、首尾淡入淡出到 0", tone.Length == 22050 && tone.Max(Math.Abs) <= 0.3f + 1e-6 && tone.Max(Math.Abs) > 0.29f &&
              tone[0] == 0f && Math.Abs(tone[^1]) < 1e-6);

        // ---- 同时发声的名额
        var slots = new VoiceSlots(2);
        var a = slots.Pick(0);
        slots.Use(a, 1.0);
        var b = slots.Pick(0);
        slots.Use(b, 2.0);
        Check("名额：先开新的，满了返回 -1（这次不播）", a == 0 && b == 1 && slots.Pick(0.5) == -1 && slots.Count == 2 && slots.Live == 2);
        Check("名额：到点的可以复用（还没回收也算空闲）", slots.Pick(1.0) == 0 && slots.Due(1.0).SequenceEqual(new[] { 0 }) && slots.Due(0.99).Count == 0);
        slots.Release(0);
        Check("名额：回收后不再到点、仍可复用", slots.Due(5).SequenceEqual(new[] { 1 }) && slots.Live == 1 && slots.Pick(0) == 0);
        var all = slots.ReleaseAll();
        Check("名额：全部收回只报在用的，之后都空闲", all.SequenceEqual(new[] { 1 }) && slots.Live == 0 && slots.Pick(0) == 0 && slots.Due(9).Count == 0 && slots.Count == 2);
        Check("名额上限取 Spec.Sound.MaxVoices（Unity 真实发声 32 个与游戏共用）", Spec.Sound.MaxVoices > 0 && Spec.Sound.MaxVoices < 32);
        var held = new HoldToken(17);
        var other = new HoldToken(17);     // 同一个 SID 再次开始按住，不是同一个持有者
        slots.Use(0, 0.2, held);
        slots.Use(1, 0.2, other);
        Check("蓄满和片段播完都不释放循环名额", slots.Pick(60) == -1 && slots.Due(60).Count == 0);
        foreach (var i in slots.HeldBy(held)) slots.Release(i);
        slots.Use(0, 61);
        Check("松手只停自己的声音；复用为单次声音不受旧按住影响",
              !slots.HeldBy(held).Any() && slots.HeldBy(other).Single() == 1 && slots.Due(62).SequenceEqual(new[] { 0 }));
        slots.ReleaseAll();
        Check("退局清掉循环所有权", !slots.HeldBy(other).Any() && slots.Live == 0);
        return failures;
    }
}
