// 截图诊断：存在标记文件 BepInEx/gfmod/shot 时，周期性把游戏画面存到 BepInEx/gfmod/shots/<时间戳>.png，只留最近 40 张；
// 标记文件内容可选：每隔多少秒截一张（缺省 2 秒）。其它代码可以请求"若干秒后强制截一张"（Request），并在日志里记下文件名。
// 只在 gfmod 自己的目录里写东西。没有标记文件时什么都不做。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using UnityEngine;

namespace GFMod.Loader;

public class ShotUpdater : MonoBehaviour
{
    public ShotUpdater(IntPtr ptr) : base(ptr) { }

    void Update() => ShotService.Tick();
}

static class ShotService
{
    static string dir;
    static float interval = 2f;
    static float next;
    static readonly List<(float At, string Tag)> Pending = new();

    public static bool Enabled { get; private set; }

    /// <summary>读标记文件。返回是否启用（调用方据此挂 ShotUpdater）。</summary>
    public static bool Init(string stateDir)
    {
        try
        {
            var marker = Path.Combine(stateDir, "shot");
            if (!File.Exists(marker)) return false;
            interval = ShotPolicy.ParseInterval(File.ReadAllText(marker));
            dir = Path.Combine(stateDir, "shots");
            Directory.CreateDirectory(dir);
            Enabled = true;
            Plugin.L?.LogMessage($"截图诊断已开启：每 {interval} 秒一张，存到 {dir}（最多保留 {ShotPolicy.Keep} 张）");
            return true;
        }
        catch (Exception e)
        {
            Plugin.L?.LogWarning($"截图诊断初始化失败: {e.Message}");
            return false;
        }
    }

    /// <summary>delay 秒后强制截一张，文件名带 tag。</summary>
    public static void Request(float delay, string tag)
    {
        if (!Enabled) return;
        Pending.Add((Time.unscaledTime + delay, tag));
    }

    public static void Tick()
    {
        if (!Enabled) return;
        var now = Time.unscaledTime;
        for (var i = Pending.Count - 1; i >= 0; i--)
        {
            if (Pending[i].At > now) continue;
            var tag = Pending[i].Tag;
            Pending.RemoveAt(i);
            Capture(tag);
        }

        if (now >= next)
        {
            next = now + interval;
            Capture(null);
        }
    }

    static void Capture(string tag)
    {
        try
        {
            var name = DateTime.Now.ToString("yyyyMMdd-HHmmss-fff", CultureInfo.InvariantCulture) + (tag == null ? "" : "_" + tag) + ".png";
            ScreenCapture.CaptureScreenshot(Path.Combine(dir, name));
            if (tag != null) Plugin.L.LogInfo($"截图 shots/{name}（{tag}）");
            Prune();
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"截图失败: {e.Message}");
            Enabled = false;
        }
    }

    static void Prune()
    {
        foreach (var name in ShotPolicy.ToDelete(Directory.GetFiles(dir, "*.png").Select(Path.GetFileName)))
            try { File.Delete(Path.Combine(dir, name)); } catch { /* 正在写的文件下次再删 */ }
    }
}
