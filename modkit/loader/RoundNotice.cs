// 逻辑层每局重新登记 mod 的结果（gfmod/_round.py 写 round_status.json）：失败时 BepInEx 日志 [Error]，并在局内屏幕上方提示一行字（10 秒）。
// 逻辑层失败时已整轮回滚，mod 保持上一局结束时的完整状态（不是半套），所以只提示、不打断游戏。
using System;
using System.IO;
using System.Text.Json;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class RoundNotice
{
    static bool initialized, lastFailed;
    static DateTime lastWrite;
    static float nextCheck, hideAt;
    static Canvas canvas;
    static Text text;

    public static void Tick()
    {
        var now = Time.unscaledTime;
        if (canvas != null && canvas.gameObject.activeSelf && now > hideAt) canvas.gameObject.SetActive(false);
        if (now < nextCheck) return;
        nextCheck = now + 1f;
        try
        {
            var path = Path.Combine(Plugin.StateDir, RoundStatus.File);
            if (!System.IO.File.Exists(path)) { initialized = true; return; }
            var t = System.IO.File.GetLastWriteTimeUtc(path);
            if (!initialized)
            {
                // 启动时已有的文件是上一次游戏进程留下的：只记下时间，不提示
                initialized = true;
                lastWrite = t;
                return;
            }

            if (t == lastWrite) return;
            lastWrite = t;
            if (!RoundStatus.TryParse(System.IO.File.ReadAllText(path), out var seq, out var ok, out var error)) return;
            if (!ok)
            {
                Plugin.L.LogError($"逻辑层本局重新登记 mod 失败（第 {seq} 轮），mod 保持上一局结束时的完整状态：{error}（详情见 BepInEx/gfmod/runtime.log）");
                Show($"GFMod：本局 mod 重新登记失败，沿用上一局的状态（{Short(error)}）");
            }
            else if (lastFailed) Plugin.L.LogMessage($"逻辑层本局重新登记 mod 成功（第 {seq} 轮）");
            lastFailed = !ok;
        }
        catch (Exception e)
        {
            SkillDiag.Error("round notice", e);
        }
    }

    static string Short(string s) => string.IsNullOrEmpty(s) ? "见日志" : s.Length > 80 ? s.Substring(0, 80) + "…" : s;

    static void Show(string msg)
    {
        if (canvas == null)
        {
            canvas = UiKit.NewOverlayCanvas("gfmod_round_notice", 50);
            text = UiKit.NewText(canvas.transform, "text", "", 22, new Color(1f, 0.35f, 0.3f), new Vector2(1400, 40), Vector2.zero);
            var rt = text.rectTransform;
            rt.anchorMin = rt.anchorMax = new Vector2(0.5f, 1f);
            rt.pivot = new Vector2(0.5f, 1f);
            rt.anchoredPosition = new Vector2(0, -60);
        }

        UiKit.SetText(text, msg, "round-notice");
        canvas.gameObject.SetActive(true);
        hideAt = Time.unscaledTime + 10f;
    }
}
