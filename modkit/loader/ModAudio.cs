// mod 自带的声音（sound 步骤 path="mod:<相对路径>.wav"，client.json 的 wav / bus / space / volume / pitch，加载器 0.8.0 起）：用 Unity 音频播。
// 依据 docs/research/custom_audio.md（路线 A）：
//   * 游戏的音量设置同时驱动 Wwise 与 Unity 的 AudioMixer "MasterBUS"（MasterAudioMgr.SetBusValue -> AudioMixer.SetFloat，research 1.4），
//     所以声源的 outputAudioMixerGroup 接到 MasterBUS 的分组（bus + space -> 分组名，Spec.Sound.Groups）后，音量滑条 / 暂停 / 失焦静音都与原版一致；
//     分组按名字取不到就不播（GFDIAG sound mod … result=bus-missing），不退到不接混音器直出（那样不跟音量滑条，research 2.4）。
//   * 只用游戏里保留着的方法（research 2.1，StrippedCheck 核对）：AudioClip.Create + SetData（同游戏的 Steam 语音 VoicePlayer）、AudioSource 的
//     clip / outputAudioMixerGroup / volume / pitch / spatialBlend / playOnAwake / loop / Play / Stop。PlayOneShot、3D 衰减的 setter 都被裁掉（research 2.2）：
//     每个声音一个 AudioSource（对象池），3D 用 Unity 缺省衰减（对数，1 米起衰，500 米截止）。
//   * 解码与 AudioClip.Create 在第一次播到这个声音时做（技能步骤，局内、主线程、游戏就绪之后），不在插件加载期；解出的片段整个进程常驻（DontUnloadUnusedAsset）。
//   * 声源对象由这里建、这里回收：到点（片段长度 / 音高）停掉并归还名额（Tick），换场景 / 退局（HeroWar.Begin / End）全部停掉。mod 内容不能在运行中卸载
//     （只有 C# 插件能重载），所以片段缓存跟进程走。
// 日志 GFDIAG sound mod sid=… clip=… bus=… space=… group=… result=played|clip-error|bus-missing|limit、sound clip-load、sound groups、sound stop-all。
using System;
using System.Collections.Generic;
using System.IO;
using Il2CppInterop.Runtime;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using SkillBolt;
using UnityEngine;
using UnityEngine.Audio;

namespace GFMod.Loader;

static class ModAudio
{
    sealed class Voice
    {
        public GameObject Go;
        public AudioSource Src;
    }

    static readonly Dictionary<string, AudioClip> clips = new(StringComparer.OrdinalIgnoreCase);       // 完整路径 -> 片段
    static readonly Dictionary<string, string> badClips = new(StringComparer.OrdinalIgnoreCase);       // 完整路径 -> 错误代号（文件一局里不会变：不重试）
    static readonly Dictionary<string, AudioMixerGroup> groups = new(StringComparer.Ordinal);          // MasterBUS 的分组名 -> 分组
    static bool groupsScanned;
    static readonly VoiceSlots slots = new(Spec.Sound.MaxVoices);
    static readonly List<Voice> voices = new();
    static readonly System.Random rng = new();

    /// <summary>播一个 mod 声音步骤：每个位置一个声源（调用方按 at 取好位置，最多 SoundRoute.MaxPositions 个）。</summary>
    public static void Play(int sid, string modDir, SkillStep st, List<Vector3> positions, string where, HoldToken owner = null)
    {
        var wav = st.Str[SoundRoute.WavKey];
        var bus = st.Str["bus"];
        var space = st.Str["space"];
        var groupName = SoundRoute.Group(bus, space);
        var played = 0;
        string result;
        var clip = Clip(modDir, wav, out var reason);
        if (clip == null) result = "clip-error reason=" + reason;
        else if (Group(groupName) is not { } group) result = "bus-missing";
        else
        {
            foreach (var pos in positions)
            {
                if (Start(clip, group, (float)st.Num["volume"], SoundRoute.PickPitch(st.Vec[0], st.Vec[1], rng.NextDouble()), space == "3d", pos, owner) < 0) break;
                played++;
            }

            result = played == positions.Count ? "played" : "limit";
        }

        SkillDiag.Log($"sound-mod-{sid}-{wav}-{result.Split(' ')[0]}",
            $"sound mod sid={sid} clip={wav} bus={bus} space={space} group={groupName} at={where} result={result} count={played}/{positions.Count} voices={slots.Live}/{slots.Max}", 10);
    }

    /// <summary>占一个名额、设好声源并开始播；名额满了返回 -1。spatial：3D（spatialBlend = 1，放在 pos）还是 2D。</summary>
    internal static int Start(AudioClip clip, AudioMixerGroup group, float volume, double pitch, bool spatial, Vector3 pos, HoldToken owner = null)
    {
        var now = Time.unscaledTime;           // 声音按真实时间播（顿帧等改 timeScale 不影响 AudioSource）
        var i = slots.Pick(now);
        if (i < 0) return -1;
        if (i == voices.Count) NewVoice();     // 新名额：先建声源再占用，名额与声源一一对应
        slots.Use(i, now + SoundRoute.Hold(clip.length, pitch), owner);
        var src = voices[i].Src;
        src.Stop();
        src.loop = owner != null;       // 复用曾经循环的名额时，一次性声音必须重置 loop
        src.clip = clip;
        src.outputAudioMixerGroup = group;
        src.volume = volume;
        src.pitch = (float)pitch;
        src.spatialBlend = spatial ? 1f : 0f;
        voices[i].Go.transform.position = pos;
        src.Play();
        return i;
    }

    internal static void StopHold(HoldToken owner)
    {
        foreach (var i in slots.HeldBy(owner))
        {
            StopVoice(i);
            SkillDiag.Log("sound-hold-stop-" + owner.Sid, $"sound hold-stop owner={owner} slot={i}", 10);
        }
    }

    static void StopVoice(int i)
    {
        voices[i].Src.Stop();
        voices[i].Src.clip = null;
        slots.Release(i);
    }

    internal static AudioSource SourceOf(int voice) => voices[voice].Src;

    static Voice NewVoice()
    {
        // 局内（游戏就绪之后）才建：只做 DontDestroyOnLoad 就够（加载期建的物体才需要 HideAndDontSave，ManagedObjectRules）
        var go = new GameObject("gfmod_sound");
        UnityEngine.Object.DontDestroyOnLoad(go);
        var src = go.AddComponent<AudioSource>();
        src.playOnAwake = false;
        var v = new Voice { Go = go, Src = src };
        voices.Add(v);
        return v;
    }

    /// <summary>每帧（SkillTicker.LateUpdate）：到点的声源停掉、放开片段、归还名额；开发期探针。</summary>
    public static void Tick()
    {
        var now = Time.unscaledTime;
        foreach (var i in slots.Due(now)) StopVoice(i);

        ModAudioProbe.Tick(now);
    }

    /// <summary>换场景 / 退局（HeroWar.Begin / End）：停掉全部 mod 声音；分组下次播放时重新按名字找（混音器常驻，找回的是同一组对象）。</summary>
    public static void StopAll(string why)
    {
        var stopped = slots.ReleaseAll();
        foreach (var i in stopped)
        {
            voices[i].Src.Stop();
            voices[i].Src.clip = null;
        }

        groups.Clear();
        groupsScanned = false;
        if (stopped.Count > 0) SkillDiag.Log("sound-stop-all-" + why, $"sound stop-all why={why} stopped={stopped.Count}", 10);
    }

    /// <summary>mod 目录下 rel 的片段：第一次用时读文件、解码（WavDecode）、AudioClip.Create + SetData；不能用时返回 null，reason 是错误代号。</summary>
    internal static AudioClip Clip(string modDir, string rel, out string reason)
    {
        var full = Path.GetFullPath(Path.Combine(modDir, rel));
        if (clips.TryGetValue(full, out var c)) return Ok(c, out reason);
        if (badClips.TryGetValue(full, out reason)) return null;
        if (!File.Exists(full)) return Bad(full, "missing", out reason);
        var bytes = File.ReadAllBytes(full);
        var info = WavDecode.Parse(bytes, out var err);
        if (info == null) return Bad(full, err, out reason);
        var clip = AudioClip.Create("gfmod:" + rel, info.Frames, info.Channels, info.Rate, false);
        if (!clip.SetData((Il2CppStructArray<float>)WavDecode.Samples(bytes, info), 0)) return Bad(full, "set-data", out reason);
        clip.hideFlags = HideFlags.DontUnloadUnusedAsset;        // 切场景的 Resources.UnloadUnusedAssets 不卸它（缓存一直引用着）
        clips[full] = clip;
        SkillDiag.Log("sound-clip-" + full, $"sound clip-load file={rel} channels={info.Channels} rate={info.Rate} bits={info.Bits}{(info.Float ? "f" : "")} " +
                                            $"frames={info.Frames} seconds={info.Seconds:0.###} length={clip.length:0.###}", 1);
        return clip;
    }

    static AudioClip Ok(AudioClip c, out string reason)
    {
        reason = null;
        return c;
    }

    static AudioClip Bad(string full, string code, out string reason)
    {
        badClips[full] = reason = code;
        return null;
    }

    /// <summary>MasterBUS 的分组（按名字）；这一场景还没找过就先找一遍（Resources.FindObjectsOfTypeAll，按 audioMixer.name 认 MasterBUS，research 2.4）。</summary>
    internal static AudioMixerGroup Group(string name)
    {
        if (!groupsScanned) ScanGroups("play");
        return name != null && groups.TryGetValue(name, out var g) ? g : null;
    }

    /// <summary>重新找 MasterBUS 的全部分组。返回别的混音器的分组（"混音器/分组"，探针用来列出）。</summary>
    internal static List<string> ScanGroups(string why)
    {
        groups.Clear();
        var others = new List<string>();
        var all = Resources.FindObjectsOfTypeAll(Il2CppType.Of<AudioMixerGroup>());
        for (var i = 0; i < all.Length; i++)
        {
            var g = all[i]?.TryCast<AudioMixerGroup>();
            if (g == null) continue;
            var mixer = g.audioMixer;
            var mixerName = mixer != null ? mixer.name : "-";
            if (mixerName != Spec.Sound.Mixer) others.Add(mixerName + "/" + g.name);
            else if (!groups.ContainsKey(g.name)) groups[g.name] = g;
        }

        groupsScanned = true;
        SkillDiag.Log("sound-groups-" + why + "-" + groups.Count, $"sound groups why={why} mixer={Spec.Sound.Mixer} found={groups.Count} [{string.Join(",", groups.Keys)}] other={others.Count}", 5);
        return others;
    }
}

sealed partial class SkillRun
{
    /// <summary>mod 自带的声音：at="muzzle" 在枪口（同 MuzzleSound 的取法），其它同原版 sound 的位置（SoundPositions）。</summary>
    void ModSound(SkillStep st, string where)
    {
        List<Vector3> at;
        if (st.Str.TryGetValue("at", out var a) && a == "muzzle")
        {
            var muzzle = Muzzle();
            at = new List<Vector3> { muzzle != null ? muzzle.position : CArgBase.CrtArgSelfPos(Skill) };
        }
        else at = SoundPositions(st, where);

        ModAudio.Play(Row.Sid, Row.ModDir, st, at, where);
    }

    /// <summary>声音的位置：StepPositions，最多 SoundRoute.MaxPositions 个（霰弹命中声）。</summary>
    List<Vector3> SoundPositions(SkillStep st, string where)
    {
        var list = StepPositions(st, where);
        return list.Count > SoundRoute.MaxPositions ? list.GetRange(0, SoundRoute.MaxPositions) : list;
    }
}
