// 诊断：验证游戏能否加载我们自己打的 AssetBundle。
// 在 BepInEx/gfmod/test_bundle 里写一行资源包的路径（相对游戏目录或绝对路径），进入游戏后加载器会加载它、
// 列出里面的资源、把每个预制体实例化一次并报告渲染器与 shader，然后删除标记文件。
using System;
using System.IO;
using UnityEngine;

namespace GFMod.Loader;

static class BundleProbe
{
    static int tick;

    public static void Tick()
    {
        if (++tick % 300 != 0) return;
        var flag = Path.Combine(Plugin.StateDir, "test_bundle");
        if (!File.Exists(flag)) return;
        try
        {
            var path = File.ReadAllText(flag).Trim();
            File.Delete(flag);
            if (!Path.IsPathRooted(path)) path = Path.Combine(BepInEx.Paths.GameRootPath, path);
            var bundle = AssetBundle.LoadFromFile(path);
            if (bundle == null)
            {
                Plugin.L.LogError($"资源包探测：加载失败 {path}");
                return;
            }

            var names = bundle.GetAllAssetNames();
            Plugin.L.LogMessage($"资源包探测：已加载 {path}，资源 {names.Length} 个：{string.Join(", ", names)}");
            foreach (var name in names)
            {
                var asset = bundle.LoadAsset(name, Il2CppInterop.Runtime.Il2CppType.Of<UnityEngine.Object>());
                var prefab = asset?.TryCast<GameObject>();
                if (prefab == null)
                {
                    Plugin.L.LogMessage($"资源包探测：{name} -> {(asset == null ? "null" : asset.GetIl2CppType().FullName)}");
                    continue;
                }

                var go = UnityEngine.Object.Instantiate(prefab);
                var renderers = go.GetComponentsInChildren<Renderer>(true);
                var info = "";
                foreach (var r in renderers)
                {
                    var m = r.sharedMaterial;
                    info += $" [{r.name}: 材质={(m == null ? "null" : m.name)} shader={(m == null || m.shader == null ? "null" : m.shader.name)} 可用={(m != null && m.shader != null && m.shader.isSupported)}]";
                }

                var components = go.GetComponentsInChildren<Component>(true);
                var missing = 0;
                foreach (var c in components)
                    if (c == null)
                        missing++;
                Plugin.L.LogMessage($"资源包探测：实例化 {name} 成功，渲染器 {renderers.Length} 个{info}；组件 {components.Length} 个，其中脚本丢失 {missing} 个");
                UnityEngine.Object.Destroy(go);
            }

            bundle.Unload(false);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"资源包探测失败: {e}");
        }
    }
}
