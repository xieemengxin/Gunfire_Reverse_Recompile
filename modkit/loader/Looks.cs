// 外观：换贴图与换图标。
// 外形号不动（很多东西按外形号取：动作、持握方式、模型路径），换贴图发生在"模型实例"上：
// 游戏把一个模型实例交给某件物品时，按物品的 SID 决定这个实例该是什么贴图——是 mod 武器就换上，
// 不是就还原（游戏会复用模型实例，上一任主人可能是 mod 武器）。游戏的资源包与 base 的预制体都不动。
using System;
using System.Collections.Generic;
using System.IO;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using UnityEngine;

namespace GFMod.Loader;

sealed class Look
{
    public int Sid;
    public int BaseIcon;
    public string ModDir;
    public Dictionary<string, string> Textures = new();
    public string Icon;
    public readonly Dictionary<string, Texture2D> Loaded = new();
    public Sprite Sprite;
    public bool Described;
}

sealed class AppliedLook
{
    public GameObject Root;
    public Look Look;
    public readonly List<(Renderer renderer, Il2CppReferenceArray<Material> original)> Originals = new();
}

static class Looks
{
    public const string IconMarker = "gfmodicon_";
    static readonly Dictionary<int, Look> BySid = new();
    static readonly Dictionary<int, AppliedLook> Applied = new();          // 模型实例 ID -> 当前换上的外观
    static readonly List<(GameObject go, int sid, int tries)> Pending = new();
    static int tick;

    public static IEnumerable<Look> All => BySid.Values;
    public static bool Empty => BySid.Count == 0;

    static bool ensured;

    /// <summary>图标表可能比武器表先被读取；外观是在补武器行时登记的，所以这里主动取一次武器表。</summary>
    public static void EnsureRegistered()
    {
        if (ensured) return;
        ensured = true;
        TableData.weapondata.GetData();
    }

    /// <summary>在武器行被补入客户端表时调用。换图标的武器用自己的图标号。幂等。</summary>
    public static void Register(ModInfo mod, WeaponRow w, DataHelper.itemdataclass row)
    {
        if (w.Textures.Count == 0 && w.Icon == null) return;
        if (!BySid.TryGetValue(w.Sid, out var look))
            BySid[w.Sid] = look = new Look { Sid = w.Sid, ModDir = mod.Dir, Textures = w.Textures, Icon = w.Icon };

        if (w.Icon != null)
        {
            look.BaseIcon = row.IconID;
            row.IconID = w.Sid;
        }
    }

    /// <summary>让一个模型实例的贴图与"它现在属于 SID 为 sid 的物品"一致。sid 不是换贴图的 mod 武器时还原。</summary>
    public static void Sync(GameObject root, int sid)
    {
        if (root == null) return;
        BySid.TryGetValue(sid, out var desired);
        if (desired != null && desired.Textures.Count == 0) desired = null;
        var id = root.GetInstanceID();
        Applied.TryGetValue(id, out var current);
        if (current?.Look == desired) return;

        if (current != null)
        {
            foreach (var (renderer, original) in current.Originals)
                if (renderer != null)
                    renderer.sharedMaterials = original;
            Applied.Remove(id);
        }

        if (desired == null) return;
        var renderers = root.GetComponentsInChildren<Renderer>(true);
        if (renderers == null || renderers.Length == 0)
        {
            Pending.Add((root, sid, 0));        // 模型还没异步加载出来，稍后再试
            return;
        }

        var applied = new AppliedLook { Root = root, Look = desired };
        var seen = desired.Described ? null : new List<string>();
        var replaced = 0;
        foreach (var renderer in renderers)
        {
            applied.Originals.Add((renderer, renderer.sharedMaterials));
            foreach (var material in renderer.materials)        // 取 materials 会给这个渲染器换上材质的私有副本
            {
                if (material == null) continue;
                foreach (var prop in material.GetTexturePropertyNames())
                {
                    var texture = material.GetTexture(prop);
                    if (texture == null) continue;
                    seen?.Add($"{material.shader?.name}:{prop}={texture.name}");
                    var file = desired.Textures.TryGetValue(texture.name, out var byName) ? byName
                               : IsMainTexture(prop) && desired.Textures.TryGetValue("*", out var any) ? any
                               : null;
                    var replacement = file == null ? null : LoadTexture(desired, file);
                    if (replacement == null) continue;
                    material.SetTexture(prop, replacement);
                    replaced++;
                }
            }
        }

        Applied[id] = applied;
        if (seen != null)
        {
            desired.Described = true;
            Plugin.L.LogInfo($"外观 {desired.Sid} 所用模型的贴图：{string.Join("；", new HashSet<string>(seen))}");
            if (replaced == 0) Plugin.L.LogWarning($"外观 {desired.Sid}：没有任何贴图被替换，检查 textures 的键是否与上面列出的贴图名一致");
        }
    }

    static bool IsMainTexture(string prop) => prop == "_MainTex" || prop == "_BaseMap";

    static Texture2D LoadTexture(Look look, string file)
    {
        if (look.Loaded.TryGetValue(file, out var cached)) return cached;
        Texture2D texture = null;
        try
        {
            var bytes = File.ReadAllBytes(Path.Combine(look.ModDir, file));
            texture = new Texture2D(2, 2);
            if (!ImageConversion.LoadImage(texture, (Il2CppStructArray<byte>)bytes))
            {
                Plugin.L.LogError($"外观 {look.Sid}：无法解码 {file}");
                texture = null;
            }
            else
            {
                texture.name = Path.GetFileNameWithoutExtension(file);
                texture.hideFlags = HideFlags.DontUnloadUnusedAsset;
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"外观 {look.Sid}：读取 {file} 失败: {e.Message}");
        }

        look.Loaded[file] = texture;
        return texture;
    }

    /// <summary>图标路径里带标记的就是 mod 的图标。</summary>
    public static Sprite IconFor(string text)
    {
        if (text == null) return null;
        var at = text.IndexOf(IconMarker, StringComparison.Ordinal);
        if (at < 0) return null;
        var digits = at + IconMarker.Length;
        var end = digits;
        while (end < text.Length && char.IsDigit(text[end])) end++;
        if (end == digits || !BySid.TryGetValue(int.Parse(text.Substring(digits, end - digits)), out var look) || look.Icon == null)
            return null;

        if (look.Sprite == null)
        {
            var texture = LoadTexture(look, look.Icon);
            if (texture == null) return null;
            look.Sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), new Vector2(0.5f, 0.5f), 100f, 0);
            look.Sprite.name = IconMarker + look.Sid;
            look.Sprite.hideFlags = HideFlags.DontUnloadUnusedAsset;
        }

        return look.Sprite;
    }

    /// <summary>每帧：补做异步加载出来的模型；定期清掉已销毁实例的记录。</summary>
    public static void Tick()
    {
        for (var i = Pending.Count - 1; i >= 0; i--)
        {
            var (go, sid, tries) = Pending[i];
            Pending.RemoveAt(i);
            if (go == null || tries > 600) continue;
            try
            {
                if (go.GetComponentsInChildren<Renderer>(true).Length > 0) Sync(go, sid);
                else Pending.Add((go, sid, tries + 1));
            }
            catch (Exception e)
            {
                Plugin.L.LogWarning($"外观 {sid}：补做换贴图失败: {e.Message}");
            }
        }

        tick++;
        if (tick % 20 == 0) LookWeaponPatches.Recheck();
        if (tick % 600 != 0 || Applied.Count == 0) return;
        var dead = new List<int>();
        foreach (var entry in Applied)
            if (entry.Value.Root == null)
                dead.Add(entry.Key);
        foreach (var id in dead) Applied.Remove(id);
    }
}

public class LookUpdater : MonoBehaviour
{
    public LookUpdater(IntPtr ptr) : base(ptr) { }

    void Update()
    {
        Looks.Tick();
        IdSurvey.TickResourceIndex();
        BundleProbe.Tick();
    }
}

/// <summary>手上和背上的武器模型：玩家的武器表变化之后，逐个核对模型实例该用什么贴图。</summary>
[HarmonyPatch]
internal static class LookWeaponPatches
{
    static readonly List<OCPlayerBase> Players = new();

    /// <summary>
    ///     武器表变化的那一刻，新武器对应的物品信息可能还没到，查不出它的 SID；所以除了当场核对一次，
    ///     还记下这个玩家，之后每隔一小段时间再核对（核对是幂等的，没有变化时只是几次字典查询）。
    /// </summary>
    static void Track(OCPlayerBase player)
    {
        if (player == null) return;
        for (var i = Players.Count - 1; i >= 0; i--)
            if (Players[i].Pointer == player.Pointer)
                Players.RemoveAt(i);
        Players.Add(player);
        while (Players.Count > 8) Players.RemoveAt(0);
        SyncAll(player);
    }

    public static void Recheck()
    {
        foreach (var player in Players) SyncAll(player);
    }

    static void SyncAll(OCPlayerBase player)
    {
        try
        {
            if (Looks.Empty) return;
            var weapons = player?.m_weaponDict;
            if (weapons == null) return;
            foreach (var entry in weapons)
            {
                var weapon = entry.Value;
                if (weapon == null) continue;
                var sid = Item.ItemManager.GetItemByID(weapon.WeaponID)?.SID ?? 0;
                foreach (var part in new[] { weapon.MainWeapon, weapon.DeputyWeapon, weapon.OtherShowWeapon, weapon.Weapon3rd, weapon.SpecialModel3rd })
                    if (part != null)
                        Looks.Sync(part.gameObject, sid);
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"外观：核对武器模型失败: {e}");
        }
    }

    [HarmonyPostfix, HarmonyPatch(typeof(OC1stPlayer), nameof(OC1stPlayer.PropDescChange))]
    static void FirstPerson(OC1stPlayer __instance) => Track(__instance);

    [HarmonyPostfix, HarmonyPatch(typeof(OC3rdPlayer), nameof(OC3rdPlayer.PropDescChange))]
    static void ThirdPerson(OC3rdPlayer __instance) => Track(__instance);

    /// <summary>地上的掉落物：开始抛出时它的模型和物品都已就绪。</summary>
    [HarmonyPrefix, HarmonyPatch(typeof(OCDrop.OCDropBase), nameof(OCDrop.OCDropBase.OnStartThrow))]
    static void Drop(OCDrop.OCDropBase __instance)
    {
        try
        {
            var root = __instance.gameTrans;
            if (root != null) Looks.Sync(root.gameObject, __instance.DropFirstItemSID);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"外观：核对掉落物模型失败: {e}");
        }
    }
}

[HarmonyPatch(typeof(GameCoder.Engine.DYResourceManager))]
static class LookIconPatches
{
    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.LoadSubSpriteInAtlas))]
    static bool AtlasPrefix(string __0, ref Sprite __result)
    {
        var sprite = Looks.IconFor(__0);
        if (sprite == null) return true;
        __result = sprite;
        return false;
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.LoadSubSprite))]
    static bool SubSpritePrefix(string __0, string __1, ref Sprite __result)
    {
        var sprite = Looks.IconFor(__1) ?? Looks.IconFor(__0);
        if (sprite == null) return true;
        __result = sprite;
        return false;
    }
}

[HarmonyPatch(typeof(TableData.icondata))]
static class IconTablePatch
{
    /// <summary>图标表：给换了图标的武器补一行，路径的最后一段换成带标记的名字，加载时据此交出 mod 的图标。</summary>
    static void Inject(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> table)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            Looks.EnsureRegistered();
            foreach (var look in Looks.All)
            {
                if (look.Icon == null || look.BaseIcon == 0 || table.ContainsKey(look.Sid) || !table.ContainsKey(look.BaseIcon)) continue;
                var row = table[look.BaseIcon].MemberwiseClone().Cast<DataHelper.icondataclass>();
                row.IconPath = Mark(row.IconPath, look.Sid);
                row.BigIconPath = Mark(row.BigIconPath, look.Sid);
                row.ShopIconPath = Mark(row.ShopIconPath, look.Sid);
                row.LockedIconPath = Mark(row.LockedIconPath, look.Sid);
                table[look.Sid] = row;
                Plugin.L.LogMessage($"客户端图标表：补入 {look.Sid}（IconPath={row.IconPath}）");
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写图标表失败: {e}");
        }
    }

    static string Mark(string path, int sid)
    {
        if (string.IsNullOrEmpty(path)) return path;
        var slash = path.LastIndexOf('/');
        return path.Substring(0, slash + 1) + Looks.IconMarker + sid;
    }

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.icondata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> __result) => Inject(__result);

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.icondata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> __result) => Inject(__result);

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.icondata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> __result) => Inject(__result);
}
