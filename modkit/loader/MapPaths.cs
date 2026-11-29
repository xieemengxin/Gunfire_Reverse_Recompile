// mod 自带地图在客户端一侧的路径匹配（不依赖 Unity，可离线测试）：
//   场景包：游戏按 "data" + 场景名 找包（DYSceneManager.GetABName），场景名 = 地图号；这里按包名反查 mod 地图。
//   预制体：ScenePrefabComponent 用 Res/ArtMapRootPrefab/<id>/AreaN、Res/MapRootPrefab/<id>/AirWall/AirWall、Res/SceneEffects/<id>/EffectRoot 去
//   DYResourceManager 加载；资源包里的地址是这些路径的小写（不带扩展名）。
using System;
using System.Collections.Generic;
using System.IO;

namespace GFMod.Loader;

public static class MapPaths
{
    /// <summary>斜杠统一、去首尾斜杠、小写、去 .prefab：资源包地址的写法。</summary>
    public static string Norm(string path)
    {
        if (string.IsNullOrEmpty(path)) return null;
        var p = path.Replace('\\', '/').Trim('/').ToLowerInvariant();
        if (p.EndsWith(".prefab", StringComparison.Ordinal)) p = p.Substring(0, p.Length - 7);
        return p;
    }

    public static string SceneBundleName(int mapId) => "data" + mapId;

    /// <summary>包名 "data&lt;地图号&gt;" 对应的 mod 地图（没有则 null）。</summary>
    public static (ModInfo Mod, MapRow Map)? ByBundleName(IEnumerable<ModInfo> mods, string name)
    {
        if (string.IsNullOrEmpty(name) || !name.StartsWith("data", StringComparison.Ordinal)) return null;
        if (!int.TryParse(name.AsSpan(4), out var id) || SceneBundleName(id) != name) return null;
        return ById(mods, id);
    }

    public static (ModInfo Mod, MapRow Map)? ById(IEnumerable<ModInfo> mods, int id)
    {
        foreach (var mod in mods)
        foreach (var map in mod.Maps)
            if (map.Id == id)
                return (mod, map);
        return null;
    }

    /// <summary>廉价预判（不分配）：路径里是否出现某个 mod 地图号的数字。Load / IsAssetExists 调用很频繁，先用它排除绝大多数路径。</summary>
    public static bool MayBeMapPath(string[] idStrings, string path)
    {
        if (path == null || path.Length < 12) return false;
        foreach (var id in idStrings)
            if (path.IndexOf(id, StringComparison.Ordinal) >= 0)
                return true;
        return false;
    }

    /// <summary>廉价预判：包名是否长得像 "data" + 7 位地图号。</summary>
    public static bool MayBeSceneBundle(string name) => name != null && name.Length == 11 && name[0] == 'd' && name[4] == '8';   // mod 地图号首位是 8（原版只有 1、2、9）

    /// <summary>请求的预制体路径是否是某个 mod 地图提供的；返回它在资源包里的地址。</summary>
    public static (ModInfo Mod, MapRow Map, string Asset)? ByPrefab(IEnumerable<ModInfo> mods, string path)
    {
        var norm = Norm(path);
        if (norm == null || !norm.StartsWith("res/", StringComparison.Ordinal)) return null;
        foreach (var mod in mods)
        foreach (var map in mod.Maps)
        foreach (var prefab in map.Prefabs)
            if (Norm(prefab) == norm)
                return (mod, map, norm);
        return null;
    }

    public static string ScenePath(ModInfo mod, MapRow map) => Path.GetFullPath(Path.Combine(mod.Dir, map.Scene));
    public static string AssetsPath(ModInfo mod, MapRow map) => Path.GetFullPath(Path.Combine(mod.Dir, map.Assets));
}
