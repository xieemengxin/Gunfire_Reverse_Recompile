/*
 * 抓服务器下发的 Python 热补丁。
 *
 * 为什么 hook CallPyFunc 而不是 GS2CClientCodeUpdate：
 *   GS2CClientCodeUpdate 的 payload 是在方法内部从 netObj unpack 出来的局部变量，
 *   prefix 看不到、postfix 也看不到。它最后一步是
 *       EngineLogicLink.CallPyFunc("cl_interface.UpdateLogicScriptByteCode", json)
 *   在这里拦，参数直接就是我们要的东西，而且能顺带抓到别的通道（pyextend 等）。
 *
 * 签名（从 GameAssembly.dll 核过，静态、无重载）：
 *   void GameLogic.EngineLogicLink.CallPyFunc(string func, string packet)
 *
 * 游戏侧收到后会做：base64 -> marshal.loads -> exec，所以我们把 base64 解出来
 * 补上 12 字节 3.6 pyc 头存盘，直接就能进现成的反编译流水线：
 *
 *   python3.6 tools/gunfire_pyc_convert.py convert-dir --in-dir <dump>/bytecode \
 *       --out-dir converted/hotfix --map-json tools/opcode_map.json
 *   python3 tools/pycdc_decompile_dir.py --in-dir converted/hotfix --out-dir decompiled/hotfix
 *
 * 加密通道（UpdateLogicEncryptScript）是 DES-CBC/PKCS5，key 由 md5("QIANGHUO") 派生，
 * 这里只落原始密文，用 tools/decode_hotfix.py 解。
 */

using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;

[BepInPlugin("dev.gunfire.hotfixdumper", "Hotfix Dumper", "1.0.0")]
public class HotfixDumper : BasePlugin
{
    internal static ManualLogSource L;
    internal static string OutDir;

    public override void Load()
    {
        L = Log;
        OutDir = Path.Combine(Paths.PluginPath, "gugu-dev-GuGuMod", "Hotfix");
        Directory.CreateDirectory(Path.Combine(OutDir, "bytecode"));
        Directory.CreateDirectory(Path.Combine(OutDir, "source"));
        Directory.CreateDirectory(Path.Combine(OutDir, "encrypted"));
        Directory.CreateDirectory(Path.Combine(OutDir, "raw"));
        new Harmony("dev.gunfire.hotfixdumper").PatchAll(typeof(HotfixPatches));
        L.LogInfo("Hotfix Dumper 已挂载 -> " + OutDir);
    }
}

static class HotfixPatches
{
    static int _seq;

    // 若你的 interop 带命名空间前缀，改成 Il2Cpp.GameLogic.EngineLogicLink
    [HarmonyPrefix]
    [HarmonyPatch(typeof(GameLogic.EngineLogicLink), nameof(GameLogic.EngineLogicLink.CallPyFunc))]
    static void Dump(string func, string packet)
    {
        try
        {
            Handle(func ?? "", packet ?? "");
        }
        catch (Exception e)
        {
            // 绝不能因为 dump 把游戏搞崩
            HotfixDumper.L.LogError("dump 失败: " + e);
        }
    }

    static void Handle(string func, string packet)
    {
        // 先把每一次调用都记一笔，这样能看清到底有哪些通道在被用
        var stamp = DateTime.Now.ToString("HHmmss_fff");
        var line = $"[{stamp}] {func}  len={packet.Length}";
        File.AppendAllText(Path.Combine(HotfixDumper.OutDir, "calls.log"), line + "\n", Encoding.UTF8);

        // 只有代码下发通道才落盘，其余的调用量太大
        bool isByteCode = func.EndsWith("UpdateLogicScriptByteCode", StringComparison.Ordinal);
        bool isSource = func.EndsWith("UpdateLogicScript", StringComparison.Ordinal);
        bool isEncrypted = func.EndsWith("UpdateLogicEncryptScript", StringComparison.Ordinal);
        bool isPyExtend = func.IndexOf("pyextend", StringComparison.OrdinalIgnoreCase) >= 0;

        if (!isByteCode && !isSource && !isEncrypted && !isPyExtend) return;

        int n = ++_seq;
        HotfixDumper.L.LogWarning($"抓到代码下发 #{n}: {func}  ({packet.Length} 字符)");

        // 原始 packet 一律留一份，解析逻辑万一有偏差还能回头看
        File.WriteAllText(
            Path.Combine(HotfixDumper.OutDir, "raw", $"{stamp}_{n}_{Safe(func)}.json"),
            packet, Encoding.UTF8);

        // packet 是 JsonConvert.SerializeObject(List<string>)，即 ["...","..."]
        var items = ExtractJsonStrings(packet);
        if (items.Count == 0)
        {
            HotfixDumper.L.LogWarning("  packet 里没解出字符串，只留了 raw");
            return;
        }

        for (int i = 0; i < items.Count; i++)
        {
            var item = items[i];
            var tag = $"{stamp}_{n}_{i}";

            if (isSource)
            {
                // 明文源码通道，直接就是 py
                File.WriteAllText(Path.Combine(HotfixDumper.OutDir, "source", tag + ".py"), item, Encoding.UTF8);
                HotfixDumper.L.LogWarning("  -> source/" + tag + ".py");
                continue;
            }

            byte[] blob;
            try { blob = Convert.FromBase64String(item.Trim()); }
            catch
            {
                File.WriteAllText(Path.Combine(HotfixDumper.OutDir, "source", tag + ".txt"), item, Encoding.UTF8);
                HotfixDumper.L.LogWarning("  不是 base64，按文本存 source/" + tag + ".txt");
                continue;
            }

            if (isEncrypted)
            {
                // DES-CBC/PKCS5 密文，交给 tools/decode_hotfix.py
                File.WriteAllBytes(Path.Combine(HotfixDumper.OutDir, "encrypted", tag + ".des"), blob);
                HotfixDumper.L.LogWarning("  -> encrypted/" + tag + ".des（用 decode_hotfix.py 解）");
                continue;
            }

            // 字节码通道：blob 就是 marshal.dumps(code) 的结果，
            // 补 12 字节 Python 3.6 pyc 头（magic 3379 + mtime + size）就能喂给 pycdc
            var pyc = new byte[12 + blob.Length];
            pyc[0] = 0x33; pyc[1] = 0x0D; pyc[2] = 0x0D; pyc[3] = 0x0A;
            Buffer.BlockCopy(blob, 0, pyc, 12, blob.Length);
            File.WriteAllBytes(Path.Combine(HotfixDumper.OutDir, "bytecode", tag + ".pyc"), pyc);
            HotfixDumper.L.LogWarning($"  -> bytecode/{tag}.pyc（{blob.Length} 字节，marshal 首字节 0x{blob[0]:X2}）");
        }
    }

    /// 从 ["a","b"] 里抠出字符串。不引 Newtonsoft，手扫足够且不会因依赖问题挂掉。
    static List<string> ExtractJsonStrings(string s)
    {
        var outList = new List<string>();
        var sb = new StringBuilder();
        bool inStr = false, esc = false;
        foreach (char c in s)
        {
            if (!inStr)
            {
                if (c == '"') { inStr = true; sb.Clear(); }
                continue;
            }
            if (esc)
            {
                switch (c)
                {
                    case 'n': sb.Append('\n'); break;
                    case 'r': sb.Append('\r'); break;
                    case 't': sb.Append('\t'); break;
                    default: sb.Append(c); break;
                }
                esc = false;
                continue;
            }
            if (c == '\\') { esc = true; continue; }
            if (c == '"') { inStr = false; outList.Add(sb.ToString()); continue; }
            sb.Append(c);
        }
        return outList;
    }

    static string Safe(string s)
    {
        var sb = new StringBuilder();
        foreach (char c in s) sb.Append(char.IsLetterOrDigit(c) ? c : '_');
        return sb.ToString();
    }
}
