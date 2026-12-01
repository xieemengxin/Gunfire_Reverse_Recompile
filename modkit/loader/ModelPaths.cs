// 怪物模型的资源路径标记。纯托管逻辑，不碰游戏类型，可离线测试。
//
// 怪物的资源路径是 modeldata 表里写明的完整路径，形如 Res/Characters/Monsters/Common/2101/2101_Ragdoll：目录名是模型的编号，
// 文件名以它开头。自带模型的怪物有自己的模型号 M，它的 modeldata 行把路径里的编号换成 M（.../Common/50011/50011_Ragdoll），
// 加载器据此认出"这是 mod 模型"，再把路径换回模板的（.../Common/2101/2101_Ragdoll）去取预制体，做成副本交还给游戏。
// 这样游戏实例化出来的对象名字也自然是 M 开头（游戏用路径的最后一段给实例命名），对象池按路径缓存时 mod 路径与模板路径互不干扰。
using System;
using System.Collections.Generic;

namespace GFMod.Loader;

public static class ModelPaths
{
    /// <summary>路径的"目录编号"：倒数第二段是纯数字、且最后一段以它开头，才算符合约定；不符合返回 null。</summary>
    public static string DirNumber(string path)
    {
        if (string.IsNullOrEmpty(path)) return null;
        var segs = path.Split('/');
        if (segs.Length < 2) return null;
        var dir = segs[segs.Length - 2];
        var last = segs[segs.Length - 1];
        if (dir.Length == 0 || !last.StartsWith(dir, StringComparison.Ordinal)) return null;
        foreach (var c in dir)
            if (c < '0' || c > '9')
                return null;
        return dir;
    }

    /// <summary>把路径里的目录编号换成 own；不符合约定返回 null。</summary>
    public static string Mark(string path, int own)
    {
        var dir = DirNumber(path);
        if (dir == null) return null;
        var cut = path.LastIndexOf('/');
        var head = path.Substring(0, path.LastIndexOf('/', cut - 1) + 1);
        return head + own + "/" + own + path.Substring(cut + 1 + dir.Length);
    }

    /// <summary>加载器要在路径里找的片段（自己的）与换成的片段（模板的）："/50011/50011" -> "/2101/2101"。</summary>
    public static (string Mine, string Theirs) Alias(string path, int own)
    {
        var dir = DirNumber(path);
        return ("/" + own + "/" + own, "/" + dir + "/" + dir);
    }

    /// <summary>路径里含 mine 的话换成 theirs（只换第一处）；否则原样返回。</summary>
    public static string Unmark(string path, string mine, string theirs)
    {
        var at = path.IndexOf(mine, StringComparison.Ordinal);
        return at < 0 ? path : path.Substring(0, at) + theirs + path.Substring(at + mine.Length);
    }

    /// <summary>
    ///     游戏请求的资源路径规范化成 modeldata 里的写法再比对：反斜杠换成 /、去掉扩展名（.prefab）、去掉 "Assets/" 前缀（游戏有时带）。空返回 null。
    ///     从零的英雄（HeroModelSpec.RoleOf）与从零的怪物（MonsterModelSpec.RoleOf）共用；比对时大小写不敏感（游戏有时会改大小写）。
    /// </summary>
    public static string NormalizeRequest(string path)
    {
        if (string.IsNullOrEmpty(path)) return null;
        var p = path.Replace('\\', '/');
        var dot = p.LastIndexOf('.');
        if (dot > p.LastIndexOf('/')) p = p.Substring(0, dot);
        if (p.StartsWith("Assets/", StringComparison.OrdinalIgnoreCase)) p = p.Substring(7);
        return p;
    }

    /// <summary>modeldata 里这些字段是预制体路径（别的字段是音效路径等，不动）。</summary>
    public static readonly string[] PathFields =
    {
        "ModelFile", "TeamModelFile", "GalleryModelFile", "HandModelFile", "HandSkinModelFile", "DeadModelFile", "RagdollModelFile",
        "UnbalanceRagdollModelFile"
    };

    /// <summary>
    ///     按模板行的各路径字段算出自己的路径。以 ModelFile 的目录编号为准：其余字段只有目录编号与 ModelFile 相同才换
    ///     （一个模型号只有一对"自己的 / 模板的"片段，编号不同的没法区分，保持原路径并报告）。
    ///     返回 (字段 -> 新路径, 片段对, 问题列表)；ModelFile 不符合约定时片段对为 null。
    /// </summary>
    public static (Dictionary<string, string> Fields, (string Mine, string Theirs)? Pair, List<string> Problems) Plan(
        IReadOnlyDictionary<string, string> paths, int own)
    {
        var fields = new Dictionary<string, string>();
        var problems = new List<string>();
        paths.TryGetValue("ModelFile", out var main);
        var mainDir = DirNumber(main);
        if (mainDir == null)
        {
            problems.Add($"ModelFile {main} 不符合 \"<目录>/<编号>/<编号>…\" 的约定，这个模型保持原路径");
            return (fields, null, problems);
        }

        foreach (var field in PathFields)
        {
            if (!paths.TryGetValue(field, out var path) || string.IsNullOrEmpty(path)) continue;
            var dir = DirNumber(path);
            if (dir == mainDir)
            {
                fields[field] = Mark(path, own);
            }
            else
            {
                problems.Add($"{field} {path} 的目录编号与 ModelFile 的（{mainDir}）不同，保持原路径");
            }
        }

        return (fields, Alias(main, own), problems);
    }
}
