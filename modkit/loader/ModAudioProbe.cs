// mod 自带声音的开发期探针（docs/research/custom_audio.md 第 10 节的第 0 阶段，落成标记文件 + GFDIAG 日志）：进游戏后一步确认 Unity 音频在这台机器上走得通——
//   1. 监听器：每个 AudioListener 的物体、启用、位置；AudioListener.volume / pause（失焦静音、暂停）；
//   2. 混音器：MasterBUS 的分组（与 Spec.Sound.Groups 里要用的名字逐个对照）、别的混音器的分组、MasterBUS 公开的音量参数（dB）；
//   3. Master Audio 的总线 busName 与它的 mixerChannel（分组）对应（research 第 11 节没核对的那条）；
//   4. 三声测试音（440 Hz、0.5 秒），与 mod 声音同一条播放路径（ModAudio.Group / Start）：2D、镜头前方 2 米 3D、前方 20 米 3D，每声之后记 isPlaying。
// 开关：BepInEx/gfmod/sound_probe 存在时启用（普通玩家没有这个文件，只在第一次 Tick 看一眼）；启用后游戏就绪（进大厅）时跑一遍，之后这个文件每改写一次（修改时间变了）再跑一遍，
// 文件第一行可写 bus（skill / weapon / monster / voice / ui，缺省 skill）。结果写 GFDIAG sound probe … 与 BepInEx/gfmod/sound_probe.result。
// 拖"音效"音量滑条后再改写一次文件：测试音响度应跟着变、MasterBUS 的 SFXVolume 参数（dB）跟着变；滑到 0 无声。
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using Il2CppInterop.Runtime;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using UnityEngine;
using UnityEngine.Audio;

namespace GFMod.Loader;

static class ModAudioProbe
{
    static readonly string[] MixerParams = { "MainVolume", "SFXVolume", "VoiceVolume", "MusicVolume" };     // MasterBUS 对上名字的公开参数（research 1.4）
    static bool? enabled;
    static string marker;
    static DateTime lastRun = DateTime.MinValue;
    static float nextCheck;
    static AudioClip tone;
    static readonly List<string> lines = new();

    public static void Tick(float now)
    {
        if (enabled == null)
        {
            marker = Path.Combine(Plugin.StateDir, "sound_probe");
            enabled = File.Exists(marker);
            if (enabled == true) Plugin.L.LogMessage($"GFDIAG sound probe enabled marker={marker}（改写这个文件就跑一遍）");
        }

        if (enabled != true || now < nextCheck || !Workshop.GameReady) return;
        nextCheck = now + 1f;
        if (!File.Exists(marker)) return;
        var t = File.GetLastWriteTimeUtc(marker);
        if (t == lastRun) return;
        lastRun = t;
        var first = File.ReadAllText(marker).Trim().Split('\n')[0].Trim();
        Run(first.Length > 0 ? first : "skill");
    }

    static void Say(string text)
    {
        lines.Add(text);
        Plugin.L.LogMessage("GFDIAG sound probe " + text);
    }

    // 每一段各接一层异常：探针要把能查到的都报出来，一段出错（例如 Master Audio 还没建好）不影响后面的测试音
    static void Section(string name, Action fn)
    {
        try { fn(); }
        catch (Exception e) { Say($"{name} error={e.GetType().Name}: {e.Message}"); }
    }

    static void Run(string bus)
    {
        lines.Clear();
        Say($"run bus={bus} unity-mixer={Spec.Sound.Mixer}");
        Section("listener", Listeners);
        Section("mixer", Mixer);
        Section("master-audio", MasterAudioBuses);
        Section("tone", () => Tones(bus));
        Flush();
    }

    static void Listeners()
    {
        var ls = UnityEngine.Object.FindObjectsOfType(Il2CppType.Of<AudioListener>());
        Say($"listener count={ls.Length} volume={AudioListener.volume:0.##} pause={AudioListener.pause}");
        for (var i = 0; i < ls.Length; i++)
        {
            var l = ls[i].TryCast<AudioListener>();
            if (l == null) continue;
            Say($"listener go={l.gameObject.name} enabled={l.enabled} active={l.gameObject.activeInHierarchy} pos={l.transform.position}");
        }
    }

    static void Mixer()
    {
        var others = ModAudio.ScanGroups("probe");
        foreach (var name in new SortedSet<string>(Spec.Sound.Groups.Values))
            Say($"group name={name} found={(ModAudio.Group(name) != null ? "yes" : "no")}");
        Say($"other-mixer-groups count={others.Count} [{string.Join(",", others)}]");
        var any = ModAudio.Group(Spec.Sound.Groups["skill.2d"]);
        if (any == null) return;
        var mixer = any.audioMixer;
        foreach (var p in MixerParams)
            Say(mixer.GetFloat(p, out var db) ? $"mixer-param {p}={db:0.0}dB" : $"mixer-param {p}=missing");
    }

    static void MasterAudioBuses()
    {
        var buses = DarkTonic.MasterAudio.MasterAudio.GroupBuses;
        Say($"master-audio buses={buses.Count}");
        for (var i = 0; i < buses.Count; i++)
        {
            var b = buses[i];
            var ch = b.mixerChannel;
            Say($"master-audio bus={b.busName} mixer-group={(ch != null ? ch.name : "-")} mixer={(ch != null && ch.audioMixer != null ? ch.audioMixer.name : "-")}");
        }
    }

    static void Tones(string bus)
    {
        if (tone == null)
        {
            tone = AudioClip.Create("gfmod_probe", 22050, 1, 44100, false);
            tone.SetData((Il2CppStructArray<float>)SoundRoute.Tone(44100, 0.5, 440, 0.3), 0);
            tone.hideFlags = HideFlags.DontUnloadUnusedAsset;
        }

        var cam = CameraManager.MainCameraCom ?? Camera.main;
        var origin = cam != null ? cam.transform.position : Vector3.zero;
        var fwd = cam != null ? cam.transform.forward : Vector3.forward;
        Play(bus, "2d", "2d-near", origin);
        SkillTicker.Later(1.0f, () => Section("tone", () => Play(bus, "3d", "3d-2m", origin + fwd * 2f)));
        SkillTicker.Later(2.5f, () => Section("tone", () => Play(bus, "3d", "3d-20m", origin + fwd * 20f)));
    }

    static void Play(string bus, string space, string label, Vector3 pos)
    {
        var name = SoundRoute.Group(bus, space);
        var group = ModAudio.Group(name);
        if (group == null)
        {
            Say($"tone={label} bus={bus} space={space} group={name} result=bus-missing");
            Flush();
            return;
        }

        var v = ModAudio.Start(tone, group, 1f, 1.0, space == "3d", pos);
        Say($"tone={label} bus={bus} space={space} group={name} pos={pos} result={(v < 0 ? "limit" : "played")}");
        if (v >= 0) SkillTicker.Later(0.2f, () => Section("tone", () =>
        {
            Say($"tone={label} isPlaying={ModAudio.SourceOf(v).isPlaying}");
            Flush();
        }));
        Flush();
    }

    static void Flush()
    {
        File.WriteAllText(Path.Combine(Plugin.StateDir, "sound_probe.result"), string.Join("\n", lines) + "\n", new UTF8Encoding(false));
    }
}
