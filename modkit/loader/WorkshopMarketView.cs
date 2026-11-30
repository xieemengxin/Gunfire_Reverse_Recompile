// 创意工坊"市场"页（视图 + 控制）。接口约定见 docs/workshop_api.md；纯逻辑在 MarketModel.cs，网络与安装在 MarketInstaller.cs（都有离线测试）。
// 网络 / 解压在后台线程（Task.Run），结果经 Workshop.PostMain 回到主线程更新界面。缩略图：内存缓存 + BepInEx/gfmod/cache/thumbs/ 磁盘缓存（有上限）。
// 诊断：GFDIAG workshop market-* ……（ASCII 关键字，所有失败路径带原因）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class WorkshopMarketView
{
    static readonly string[] Sorts = { "updated", "downloads", "rating", "name" };
    const int PageSize = 12;
    const float RowH = 122f;

    static RectTransform group, listContent, detailContent;
    static ScrollRect listScroll, detailScroll;
    static TextMeshProUGUI status, pageLabel, tagLabel, sortLabel;
    static InputField input;
    static bool built, started;

    static MarketClient client;
    static string clientFor = "";
    static string query = "", tag = "";
    static int sortIdx, page = 1;
    static List<string> tags = new();
    static MarketPage result;
    static string selectedId;
    static MarketDetail detail;
    static string message = "";
    static string csharpAsk;        // 已点过一次"安装"、正在等使用者确认 C# 插件的 mod id（两步确认）
    static Color messageColor = WorkshopView.Dim;
    static bool loading, installing;
    static int requestSeq;
    static string progress = "";
    static CancellationTokenSource cts;
    static bool dirty;
    static float nextRedraw;

    // 本次会话里装 / 卸过的 mod（Plugin.Scan 是启动时的快照，不会变）：id -> 已装信息；被卸载的 id 集合
    static readonly Dictionary<string, InstalledMod> Added = new(StringComparer.Ordinal);
    static readonly HashSet<string> Removed = new(StringComparer.Ordinal);

    // 缩略图
    static readonly Dictionary<string, Sprite> Thumbs = new(StringComparer.Ordinal);
    static readonly HashSet<string> ThumbBusy = new(StringComparer.Ordinal);
    static readonly HashSet<string> ThumbFailed = new(StringComparer.Ordinal);

    static string Tr(string zh, string en) => WorkshopView.Tr(zh, en);
    static void Diag(string msg) => Workshop.Diag("market-" + msg);

    static string CacheDir => Path.Combine(Plugin.StateDir, "cache", "thumbs");
    static string ModsDir => Path.Combine(BepInEx.Paths.BepInExRootPath, "mods");

    // ------------------------------------------------------------ 页签进出

    public static void Show(bool on)
    {
        if (!on) { if (group != null) group.gameObject.SetActive(false); return; }
        try
        {
            if (!built) Build();
            group.gameObject.SetActive(true);
            if (!started) { started = true; Restart(); }
            Redraw();
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop market-open-failed {e}");
            WorkshopView.SetTab(false);
        }
    }

    public static void Destroy()
    {
        try { cts?.Cancel(); } catch (Exception) { }
        group = null; listContent = null; detailContent = null; listScroll = null; detailScroll = null; status = null; pageLabel = null; tagLabel = null; sortLabel = null; input = null;
        built = false;
    }

    static void Build()
    {
        var root = WorkshopView.Root;
        group = UiKit.NewRect(root, "market", new Vector2(1740, 960), Vector2.zero);
        WorkshopView.Box(group, "list_bg", WorkshopView.Panel2, new Vector2(640, 630), new Vector2(-530, -55));
        listScroll = WorkshopView.MakeScroll(group, "list", new Vector2(640, 630), new Vector2(-530, -55), out listContent);
        WorkshopView.Box(group, "detail_bg", WorkshopView.Panel2, new Vector2(1040, 630), new Vector2(330, -55));
        detailScroll = WorkshopView.MakeScroll(group, "detail", new Vector2(1040, 630), new Vector2(330, -55), out detailContent);

        // 控制行（y=358，在页签右边）：搜索框 / 标签 / 排序 / 搜索 / 刷新
        var box = UiKit.NewImage(group, "search_box", null, new Color(0.14f, 0.16f, 0.22f, 1f), new Vector2(330, 56), new Vector2(-285, 358));
        WorkshopView.Slice(box, WorkshopView.BaseSprite());
        box.raycastTarget = true;
        var txt = UiKit.NewText(box.transform, "text", "", 26, Color.white, new Vector2(310, 50), Vector2.zero, TextAnchor.MiddleLeft);
        txt.supportRichText = false;
        input = box.gameObject.AddComponent<InputField>();
        input.textComponent = txt;
        input.lineType = InputField.LineType.SingleLine;
        input.characterLimit = 40;
        input.text = query;
        WorkshopView.T(box.transform, "ph", Tr("搜索…", "Search..."), 24f, WorkshopView.Dim, new Vector2(300, 40), new Vector2(0, 0), TextAlignmentOptions.Left).raycastTarget = false;
        var tagBtn = WorkshopView.MakeButton(group, "tag", "", new Vector2(190, 56), new Vector2(-20, 358), CycleTag, 24f);
        tagLabel = tagBtn.transform.Find("label").GetComponent<TextMeshProUGUI>();
        var sortBtn = WorkshopView.MakeButton(group, "sort", "", new Vector2(190, 56), new Vector2(180, 358), CycleSort, 24f);
        sortLabel = sortBtn.transform.Find("label").GetComponent<TextMeshProUGUI>();
        WorkshopView.MakeButton(group, "go", Tr("搜索", "Go"), new Vector2(130, 56), new Vector2(345, 358), () => { query = input.text.Trim(); page = 1; Reload(); }, 26f);
        WorkshopView.MakeButton(group, "refresh", Tr("刷新", "Refresh"), new Vector2(130, 56), new Vector2(490, 358), () => { started = true; Restart(); }, 26f);

        // 状态行（y=303）与翻页
        status = WorkshopView.L(group, "status", "", 22f, WorkshopView.Dim, -840f, 303f, 1380f, 36f);
        WorkshopView.MakeButton(group, "prev", Tr("上一页", "Prev"), new Vector2(130, 44), new Vector2(560, 303), () => ChangePage(-1), 22f);
        pageLabel = WorkshopView.T(group, "page", "", 22f, WorkshopView.Text, new Vector2(110, 36), new Vector2(680, 303), TextAlignmentOptions.Center);
        WorkshopView.MakeButton(group, "next", Tr("下一页", "Next"), new Vector2(130, 44), new Vector2(800, 303), () => ChangePage(1), 22f);
        built = true;
    }

    // ------------------------------------------------------------ 本机已安装（供状态 / 冲突判定）

    /// <summary>启动时的扫描结果 + 本次会话装 / 卸的变化。Enabled = 配置里没禁用。</summary>
    static List<InstalledMod> InstalledNow()
    {
        var list = new List<InstalledMod>();
        foreach (var m in Plugin.Scan.All)
        {
            if (Removed.Contains(m.Id) || Added.ContainsKey(m.Id)) continue;
            list.Add(new InstalledMod { Id = m.Id, Version = m.Version ?? "", Enabled = !Workshop.NowDisabled.Contains(m.Id), Declares = Declares.FromModDir(m.Dir) });
        }

        foreach (var kv in Added)
            list.Add(new InstalledMod { Id = kv.Key, Version = kv.Value.Version, Enabled = !Workshop.NowDisabled.Contains(kv.Key), Declares = kv.Value.Declares });
        return list;
    }

    static string InstalledDir(string id)
    {
        var scanned = Plugin.Scan.All.FirstOrDefault(m => m.Id == id);
        if (scanned != null && !Removed.Contains(id)) return scanned.Dir;
        var d = Path.Combine(ModsDir, id);
        return Directory.Exists(d) ? d : null;
    }

    // ------------------------------------------------------------ 取数据

    static bool EnsureClient()
    {
        var url = MarketRules.CheckServerUrl(Workshop.ServerUrl, out var why);
        if (url == null)
        {
            message = Tr("未配置服务器：", "No server: ") + why;
            messageColor = WorkshopView.Warn;
            return false;
        }

        if (client == null || clientFor != url)
        {
            client?.Dispose();
            client = new MarketClient(url, Workshop.LoaderVersion);
            clientFor = url;
        }

        return true;
    }

    static void Restart()
    {
        result = null; detail = null; selectedId = null; page = 1; tags = new List<string>();
        if (!EnsureClient()) { Redraw(); return; }
        var c = client;
        Task.Run(async () =>
        {
            try
            {
                var t = await c.TagsAsync();
                Workshop.PostMain(() => { tags = t; Redraw(); });
            }
            catch (Exception e) { Diag($"tags-failed {Describe(e)}"); }
        });
        Reload();
    }

    static string Describe(Exception e)
    {
        if (e is AggregateException a && a.InnerException != null) e = a.InnerException;
        return e is MarketException m ? $"{m.Code}: {m.Message}" : $"{e.GetType().Name}: {e.Message}";
    }

    static void Reload()
    {
        if (!EnsureClient()) { Redraw(); return; }
        var seq = ++requestSeq;
        var c = client;
        loading = true;
        message = Tr("加载中…", "Loading...");
        messageColor = WorkshopView.Dim;
        Redraw();
        var (q, t, s, p) = (query, tag, Sorts[sortIdx], page);
        Task.Run(async () =>
        {
            try
            {
                var r = await c.ListAsync(q, t, s, p, PageSize, null, Workshop.LoaderVersion);
                Workshop.PostMain(() =>
                {
                    if (seq != requestSeq) return;
                    loading = false; result = r; message = "";
                    Diag($"list q='{q}' tag='{t}' sort={s} page={p} total={r.Total} items={r.Items.Count}");
                    if (selectedId == null || r.Items.All(i => i.Id != selectedId)) SelectFirst();
                    Redraw();
                });
            }
            catch (Exception e)
            {
                Diag($"list-failed {Describe(e)}");
                Workshop.PostMain(() =>
                {
                    if (seq != requestSeq) return;
                    loading = false; result = null;
                    message = Tr("取列表失败：", "Failed: ") + Describe(e);
                    messageColor = WorkshopView.Bad;
                    Redraw();
                });
            }
        });
    }

    static void SelectFirst()
    {
        selectedId = result?.Items.FirstOrDefault()?.Id;
        detail = null;
        if (selectedId != null) LoadDetail(selectedId);
    }

    static void LoadDetail(string id)
    {
        if (client == null) return;
        var c = client;
        Task.Run(async () =>
        {
            try
            {
                var d = await c.DetailAsync(id);
                Workshop.PostMain(() => { if (selectedId == id) { detail = d; Redraw(); } });
            }
            catch (Exception e)
            {
                Diag($"detail-failed id={id} {Describe(e)}");
                Workshop.PostMain(() => { if (selectedId == id) { message = Tr("取详情失败：", "Detail failed: ") + Describe(e); messageColor = WorkshopView.Bad; Redraw(); } });
            }
        });
    }

    static void CycleTag()
    {
        var all = new List<string> { "" };
        all.AddRange(tags);
        tag = all[(all.IndexOf(tag) + 1) % all.Count];
        page = 1;
        Reload();
    }

    static void CycleSort() { sortIdx = (sortIdx + 1) % Sorts.Length; page = 1; Reload(); }

    static void ChangePage(int d)
    {
        if (result == null) return;
        var pages = Math.Max(1, (result.Total + PageSize - 1) / PageSize);
        var np = Math.Max(1, Math.Min(pages, page + d));
        if (np == page) return;
        page = np;
        Reload();
    }

    // ------------------------------------------------------------ 缩略图

    static Sprite Thumb(string rawUrl)
    {
        if (string.IsNullOrEmpty(rawUrl) || client == null) return null;
        var url = MarketRules.ResolveUrl(client.BaseUrl, rawUrl, out _);
        if (url == null) return null;
        if (Thumbs.TryGetValue(url, out var sp) && sp != null) return sp;
        if (ThumbBusy.Contains(url) || ThumbFailed.Contains(url)) return null;
        ThumbBusy.Add(url);
        var c = client;
        var file = ThumbCache.FileFor(CacheDir, url);
        Task.Run(async () =>
        {
            byte[] bytes = null;
            try
            {
                if (File.Exists(file)) bytes = File.ReadAllBytes(file);
                else
                {
                    bytes = await c.GetBytesAsync(url, MarketRules.MaxThumbBytes);
                    Directory.CreateDirectory(CacheDir);
                    File.WriteAllBytes(file, bytes);
                    ThumbCache.Prune(CacheDir);
                }
            }
            catch (Exception e) { Diag($"thumb-failed url={url} {Describe(e)}"); }
            Workshop.PostMain(() =>
            {
                ThumbBusy.Remove(url);
                if (bytes == null) { ThumbFailed.Add(url); return; }
                try
                {
                    var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false, false);
                    if (!ImageConversion.LoadImage(tex, (Il2CppStructArray<byte>)bytes)) { ThumbFailed.Add(url); try { File.Delete(file); } catch (Exception) { } return; }
                    tex.hideFlags = HideFlags.DontUnloadUnusedAsset;
                    var s2 = Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), new Vector2(0.5f, 0.5f), 100f, 0);
                    s2.hideFlags = HideFlags.DontUnloadUnusedAsset;
                    Thumbs[url] = s2;
                    dirty = true;
                }
                catch (Exception e) { ThumbFailed.Add(url); Diag($"thumb-decode-failed url={url} {e.Message}"); }
            });
        });
        return null;
    }

    // ------------------------------------------------------------ 安装 / 卸载 / 校验

    static void StartInstall(MarketSummary s, MarketVersion v, bool keepDisabled)
    {
        if (installing || client == null) return;
        if (v.HasCsharp && csharpAsk != s.Id)
        {
            // 带 C# 插件：第一次点只展开说明，按钮换成"我了解风险，继续安装"
            csharpAsk = s.Id;
            Diag($"install-csharp-ask id={s.Id} version={v.Version}");
            Redraw();
            return;
        }

        csharpAsk = null;
        installing = true;
        cts = new CancellationTokenSource();
        progress = Tr("准备中…", "Preparing...");
        message = ""; Redraw();
        var c = client;
        var token = cts.Token;
        var installed = InstalledNow();       // 主线程取快照；后台线程内逐步追加
        var modsDir = ModsDir;
        var stateDir = Plugin.StateDir;
        var scanDirs = Plugin.Scan.All.ToDictionary(m => m.Id, m => m.Dir);
        Task.Run(async () =>
        {
            var done = new List<(string Id, MarketVersion V)>();
            try
            {
                // 1. 取齐缺的依赖（递归）
                var candidates = new Dictionary<string, MarketVersion>(StringComparer.Ordinal);
                var queue = new Queue<MarketVersion>();
                queue.Enqueue(v);
                while (queue.Count > 0)
                {
                    var cur = queue.Dequeue();
                    foreach (var dep in cur.Requires)
                    {
                        if (candidates.ContainsKey(dep.Id)) continue;
                        var have = installed.FirstOrDefault(m => m.Id == dep.Id);
                        if (have != null && (string.IsNullOrEmpty(dep.Version) || MarketRules.CompareVersions(have.Version, dep.Version) >= 0)) continue;
                        Workshop.PostMain(() => { progress = Tr("取依赖信息 ", "Fetching dependency ") + dep.Id; Redraw(); });
                        var dd = await c.DetailAsync(dep.Id, token);
                        var latest = dd.Summary.Latest ?? throw new MarketException("no_version", $"依赖 {dep.Id} 没有可用版本");
                        candidates[dep.Id] = latest;
                        queue.Enqueue(latest);
                    }
                }

                var err = MarketLogic.PlanInstall(s.Id, v, installed, candidates, Workshop.LoaderVersion, out var plan);
                if (err != null) throw new MarketException("plan", err);

                // 2. 逐个装：依赖在前；每一步先判注册冲突（目标允许"仍然安装但保持禁用"，依赖不允许）
                for (var i = 0; i < plan.Count; i++)
                {
                    var step = plan[i];
                    var conflicts = MarketLogic.FindConflicts(step.Id, step.Version, installed);
                    var isTarget = step.Id == s.Id;
                    if (conflicts.Count > 0 && !(isTarget && keepDisabled))
                        throw new MarketException("conflict", $"{step.Id} 与已安装内容冲突：{string.Join("；", conflicts.Take(4))}");
                    var label = plan.Count > 1 ? $"[{i + 1}/{plan.Count}] {step.Id} " : "";
                    scanDirs.TryGetValue(step.Id, out var existing);
                    var r = await MarketInstaller.InstallAsync(c, step.Id, step.Version, modsDir, stateDir, (what, got, total) =>
                    {
                        var pct = total > 0 ? $" {got * 100 / total}%" : "";
                        Workshop.PostMain(() => { progress = label + what + pct; dirty = true; });
                    }, token, existing != null && !Removed.Contains(step.Id) ? existing : null);
                    var declares = Declares.FromModDir(r.Dir);
                    installed.RemoveAll(m => m.Id == step.Id);
                    installed.Add(new InstalledMod { Id = step.Id, Version = step.Version.Version, Enabled = !(isTarget && keepDisabled), Declares = declares });
                    done.Add((step.Id, step.Version));
                    var stepId = step.Id; var stepVer = step.Version.Version; var disableIt = isTarget && keepDisabled;
                    Workshop.PostMain(() =>
                    {
                        Added[stepId] = new InstalledMod { Id = stepId, Version = stepVer, Declares = declares };
                        Removed.Remove(stepId);
                        if (disableIt) Workshop.Apply(new HashSet<string>(Workshop.NowDisabled) { stepId }, "market-install-disabled " + stepId);
                    });
                    Diag($"installed id={step.Id} version={step.Version.Version} dir={r.Dir} trash={r.TrashDir ?? "-"} fingerprint={r.Fingerprint.Substring(0, 12)}");
                }

                Workshop.PostMain(() =>
                {
                    installing = false; progress = "";
                    message = Tr($"已安装 {string.Join("、", done.Select(d => d.Id))}。重启游戏后生效。", $"Installed {string.Join(", ", done.Select(d => d.Id))}. Restart the game to apply.");
                    messageColor = WorkshopView.Good;
                    Workshop.Refresh();
                    Redraw();
                });
            }
            catch (Exception e)
            {
                Diag($"install-failed id={s.Id} {Describe(e)}");
                var canceled = e is OperationCanceledException || (e is AggregateException ae && ae.InnerException is OperationCanceledException);
                Workshop.PostMain(() =>
                {
                    installing = false; progress = "";
                    message = canceled ? Tr("已取消安装。", "Install canceled.") : Tr("安装失败：", "Install failed: ") + Describe(e);
                    messageColor = canceled ? WorkshopView.Warn : WorkshopView.Bad;
                    Redraw();
                });
            }
        });
    }

    static void Uninstall(string id)
    {
        try
        {
            var dir = InstalledDir(id);
            if (dir == null) { message = Tr("没有找到安装目录。", "Not installed."); messageColor = WorkshopView.Warn; Redraw(); return; }
            var trash = MarketInstaller.Uninstall(dir, id, ModsDir, Plugin.StateDir);
            Added.Remove(id); Removed.Add(id);
            Diag($"uninstalled id={id} trash={trash}");
            message = Tr($"已卸载 {id}（移到回收目录，可恢复）。重启游戏后生效。", $"Uninstalled {id} (moved to trash). Restart to apply.");
            messageColor = WorkshopView.Good;
        }
        catch (Exception e)
        {
            Diag($"uninstall-failed id={id} {Describe(e)}");
            message = Tr("卸载失败：", "Uninstall failed: ") + Describe(e);
            messageColor = WorkshopView.Bad;
        }

        Redraw();
    }

    static void Verify(string id, MarketVersion v)
    {
        var dir = InstalledDir(id);
        var why = dir == null ? Tr("没有找到安装目录", "not installed") : MarketInstaller.Verify(dir, v);
        message = why == null ? Tr($"{id} 校验通过（指纹一致）。", $"{id} verified.") : Tr("校验未通过：", "Verify failed: ") + why;
        messageColor = why == null ? WorkshopView.Good : WorkshopView.Bad;
        Diag($"verify id={id} result={why ?? "ok"}");
        Redraw();
    }

    // ------------------------------------------------------------ 绘制

    public static void Tick()
    {
        if (group == null) return;
        if (input != null && Input.GetKeyDown(KeyCode.Return) && input.isFocused) { query = input.text.Trim(); page = 1; Reload(); }
        if (dirty && Time.unscaledTime >= nextRedraw) { dirty = false; nextRedraw = Time.unscaledTime + 0.3f; Redraw(); }
        var wheel = Input.mouseScrollDelta.y;
        var pg = (Input.GetKeyDown(KeyCode.PageUp) ? 1 : 0) - (Input.GetKeyDown(KeyCode.PageDown) ? 1 : 0);
        if (Math.Abs(wheel) > 0.01f || pg != 0)
        {
            var pos = (Vector2)Input.mousePosition;
            WorkshopView.ScrollBy(detailScroll, detailContent, pos, wheel, pg);
            WorkshopView.ScrollBy(listScroll, listContent, pos, wheel, pg);
        }
    }

    static string Pick(Dictionary<string, string> map, string fallback) => ActLayers.PickName(map, Workshop.Lang(), fallback);

    static string SizeText(long b) => b >= 1024 * 1024 ? $"{b / 1024.0 / 1024.0:0.#} MB" : $"{Math.Max(1, b / 1024)} KB";

    static Color StatusColor(MarketStatus s) => s switch
    {
        MarketStatus.Installed => WorkshopView.Good,
        MarketStatus.UpdateAvailable => WorkshopView.Gold,
        MarketStatus.NotInstalled => WorkshopView.Dim,
        _ => WorkshopView.Bad,
    };

    public static void Redraw()
    {
        if (group == null || !group.gameObject.activeSelf) return;
        try
        {
            var installed = InstalledNow();
            tagLabel.text = Tr("标签：", "Tag: ") + (string.IsNullOrEmpty(tag) ? Tr("全部", "All") : tag);
            sortLabel.text = Tr("排序：", "Sort: ") + Sorts[sortIdx] switch { "updated" => Tr("最近更新", "Updated"), "downloads" => Tr("下载量", "Downloads"), "rating" => Tr("评分", "Rating"), _ => Tr("名称", "Name") };
            var pages = result == null ? 1 : Math.Max(1, (result.Total + PageSize - 1) / PageSize);
            pageLabel.text = $"{page}/{pages}";
            WorkshopView.SetText(status, installing ? progress : message);
            status.color = installing ? WorkshopView.Warn : messageColor;
            DrawList(installed);
            DrawDetail(installed);
            WorkshopView.SetHint(Tr("mod 含可执行的游戏逻辑脚本，只从信任的来源安装。Esc 关闭", "Mods contain executable game logic scripts: install only from sources you trust. Esc to close"));
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop market-redraw-failed {e}");
        }
    }

    static void DrawList(List<InstalledMod> installed)
    {
        var keepY = listContent.anchoredPosition.y;
        UiKit.Clear(listContent);
        if (client == null || result == null)
        {
            var msg = client == null ? Tr($"未配置服务器。\n在 BepInEx/config/gfmod.loader.cfg 的 [Workshop] 里设置\nServerUrl = https://你的服务器\n（开发：http://127.0.0.1:端口）", "No server configured.\nSet ServerUrl in BepInEx/config/gfmod.loader.cfg [Workshop].") : (loading ? Tr("加载中…", "Loading...") : "");
            var t = WorkshopView.T(listContent, "empty", msg, 26f, WorkshopView.Dim, new Vector2(600, 160), new Vector2(0, -90), TextAlignmentOptions.Center);
            t.enableWordWrapping = true;
            listContent.sizeDelta = new Vector2(0, 200);
            return;
        }

        if (result.Items.Count == 0)
        {
            WorkshopView.T(listContent, "empty", Tr("没有符合条件的 mod。", "No mods found."), 26f, WorkshopView.Dim, new Vector2(600, 60), new Vector2(0, -60), TextAlignmentOptions.Center);
            listContent.sizeDelta = new Vector2(0, 120);
            return;
        }

        listContent.sizeDelta = new Vector2(0, RowH * result.Items.Count);
        var y = 0f;
        foreach (var it in result.Items)
        {
            var item = it;
            var selected = item.Id == selectedId;
            var ev = MarketLogic.Evaluate(item.Id, item.Latest, installed, Workshop.LoaderVersion);
            var row = WorkshopView.Slice(UiKit.NewImage(listContent, "card_" + item.Id, null, selected ? new Color(0.25f, 0.21f, 0.10f, 1f) : new Color(0.12f, 0.14f, 0.20f, 1f), new Vector2(628, RowH - 6), Vector2.zero), WorkshopView.BaseSprite());
            row.raycastTarget = true;
            var rt = row.rectTransform;
            rt.anchorMin = rt.anchorMax = new Vector2(0.5f, 1f);
            rt.anchoredPosition = new Vector2(0, -(y + RowH / 2f));
            y += RowH;
            row.gameObject.AddComponent<Button>().onClick.AddListener((UnityEngine.Events.UnityAction)(() => { selectedId = item.Id; detail = null; LoadDetail(item.Id); Redraw(); }));
            if (selected) WorkshopView.Line(rt, "bar", new Vector2(6, RowH - 16), new Vector2(-306, 0), WorkshopView.Gold);

            // 缩略图 128x72（没有 / 还在加载时画占位底）
            var thumb = UiKit.NewImage(rt, "thumb", Thumb(item.Thumbnail), new Color(1, 1, 1, 1), new Vector2(128, 72), new Vector2(-226, 8));
            if (thumb.sprite == null) thumb.color = new Color(0.2f, 0.22f, 0.28f, 1f);
            WorkshopView.L(rt, "name", Pick(item.Name, item.Id), 27f, WorkshopView.Text, -150f, 34f, 450f, 40f, true);
            WorkshopView.L(rt, "meta", $"v{item.Latest?.Version}  {item.Author}  {(item.Latest != null && item.Latest.Size > 0 ? SizeText(item.Latest.Size) : "")}", 20f, WorkshopView.Dim, -150f, 4f, 450f, 28f);
            WorkshopView.L(rt, "badge", MarketLogic.Label(ev.Status, Workshop.IsZh), 21f, StatusColor(ev.Status), -150f, -24f, 450f, 28f, true);
            WorkshopView.L(rt, "sum", Pick(item.Summary, ""), 19f, WorkshopView.Dim, -296f, -50f, 590f, 24f);
        }

        listContent.anchoredPosition = new Vector2(0, Math.Min(keepY, Math.Max(0f, listContent.sizeDelta.y - 630f)));
    }

    static void DrawDetail(List<InstalledMod> installed)
    {
        UiKit.Clear(detailContent);
        var item = result?.Items.FirstOrDefault(i => i.Id == selectedId);
        if (item == null)
        {
            WorkshopView.T(detailContent, "empty", Tr("在左侧选一个 mod 查看详情。", "Select a mod."), 28f, WorkshopView.Dim, new Vector2(980, 60), new Vector2(0, -80), TextAlignmentOptions.Center);
            detailContent.sizeDelta = new Vector2(0, 160);
            return;
        }

        var d = detail != null && detail.Summary.Id == item.Id ? detail : null;
        var latest = (d?.Summary.Latest) ?? item.Latest;
        var ev = MarketLogic.Evaluate(item.Id, latest, installed, Workshop.LoaderVersion);
        string Hex(Color c) => "#" + ColorUtility.ToHtmlStringRGB(c);
        var sb = new StringBuilder();
        sb.Append($"<size=44><color={Hex(WorkshopView.Gold)}>{WorkshopView.Esc(Pick(item.Name, item.Id))}</color></size>\n");
        sb.Append($"<color={Hex(WorkshopView.Dim)}>id  </color>{item.Id}     <color={Hex(WorkshopView.Dim)}>{Tr("作者", "author")}  </color>{WorkshopView.Esc(item.Author)}\n");
        sb.Append($"<color={Hex(WorkshopView.Dim)}>{Tr("最新版本", "latest")}  </color>{latest?.Version}   <color={Hex(WorkshopView.Dim)}>{Tr("大小", "size")}  </color>{(latest != null ? SizeText(latest.Size) : "-")}   <color={Hex(WorkshopView.Dim)}>{Tr("下载", "downloads")}  </color>{item.Downloads}   <color={Hex(WorkshopView.Dim)}>{Tr("评分", "rating")}  </color>{item.Rating:0.0}\n");
        var self = installed.FirstOrDefault(m => m.Id == item.Id);
        sb.Append($"<color={Hex(WorkshopView.Dim)}>{Tr("状态", "status")}  </color><color={Hex(StatusColor(ev.Status))}>{MarketLogic.Label(ev.Status, Workshop.IsZh)}</color>");
        if (self != null) sb.Append($"   <color={Hex(WorkshopView.Dim)}>{Tr("本机版本", "installed")}  </color>{self.Version}");
        if (self != null && Added.ContainsKey(item.Id)) sb.Append($"   <color={Hex(WorkshopView.Warn)}>{Tr("重启后生效", "after restart")}</color>");
        sb.Append('\n');
        if (!string.IsNullOrEmpty(ev.Note)) sb.Append($"<color={Hex(WorkshopView.Bad)}>{WorkshopView.Esc(ev.Note)}</color>\n");
        var longDesc = d != null ? Pick(d.Description, "") : "";
        sb.Append($"\n{WorkshopView.Esc(longDesc.Length > 0 ? longDesc : Pick(item.Summary, ""))}\n");
        if (latest != null && latest.Requires.Count > 0)
        {
            sb.Append($"\n<color={Hex(WorkshopView.Gold)}>{Tr("依赖", "Requires")}</color>\n");
            foreach (var r in latest.Requires)
            {
                var have = installed.FirstOrDefault(m => m.Id == r.Id);
                var ok = have != null && (string.IsNullOrEmpty(r.Version) || MarketRules.CompareVersions(have.Version, r.Version) >= 0);
                sb.Append($"  {r.Id}{(string.IsNullOrEmpty(r.Version) ? "" : " >= " + r.Version)}   <color={Hex(ok ? WorkshopView.Good : WorkshopView.Warn)}>{(ok ? Tr("已满足", "ok") : Tr("未安装（安装时一并装）", "will be installed"))}</color>\n");
            }
        }

        if (ev.Conflicts.Count > 0)
        {
            sb.Append($"\n<color={Hex(WorkshopView.Bad)}>{Tr("注册冲突", "Conflicts")}</color>\n");
            foreach (var c in ev.Conflicts.Take(20)) sb.Append($"  {WorkshopView.Esc(c.ToString())}\n");
            sb.Append($"<color={Hex(WorkshopView.Dim)}>{Tr("默认不允许安装；可以选择“仍然安装但保持禁用”。", "Blocked by default; you may install it disabled.")}</color>\n");
        }

        if (latest != null && latest.HasCsharp)
        {
            sb.Append($"\n<color=#ff9a3c>{Tr("含 C# 插件（可执行代码）", "Contains C# plugins (executable code)")}</color>\n");
            sb.Append($"<color={Hex(WorkshopView.Dim)}>{Tr("C# 插件与 mod 的 Python 逻辑一样，能在你的电脑上做任何事（读写文件、联网……）。只安装你信任的作者的 mod。装好后还要在“已安装”页里确认一次才会加载。", "Like the mod's Python logic, C# plugins can do anything on your computer (files, network...). Only install mods from authors you trust. After installing, confirm once more on the Installed tab before it loads.")}</color>\n");
            if (csharpAsk == item.Id) sb.Append($"<color={Hex(WorkshopView.Warn)}>{Tr("再点一次下面的按钮表示你了解风险、继续安装。", "Click the button below again to confirm and install.")}</color>\n");
        }

        if (latest != null && latest.Declares.Count > 0)
        {
            sb.Append($"\n<color={Hex(WorkshopView.Gold)}>{Tr("内容清单", "Contents")}</color>\n");
            foreach (var kv in latest.Declares)
                sb.Append($"  <color={Hex(WorkshopView.Gold)}>{kv.Key}</color> ×{kv.Value.Count}   {string.Join(", ", kv.Value.Take(12))}{(kv.Value.Count > 12 ? " …" : "")}\n");
        }

        if (d != null && d.Versions.Count > 0)
        {
            sb.Append($"\n<color={Hex(WorkshopView.Gold)}>{Tr("版本与更新说明", "Versions")}</color>\n");
            foreach (var v in d.Versions.Take(8))
                sb.Append($"  {v.Version}   {SizeText(v.Size)}   {WorkshopView.Esc(v.Changelog)}\n");
        }
        else if (d == null) sb.Append($"\n<color={Hex(WorkshopView.Dim)}>{Tr("正在取详情…", "Loading details...")}</color>\n");

        var y = 20f;
        // 截图（详情里有就显示，最多 3 张）
        if (d != null && d.Screenshots.Count > 0)
        {
            var x = 20f;
            foreach (var shot in d.Screenshots.Take(3))
            {
                var sp = Thumb(shot);
                var img = UiKit.NewImage(detailContent, "shot", sp, Color.white, new Vector2(320, 180), Vector2.zero);
                if (sp == null) img.color = new Color(0.2f, 0.22f, 0.28f, 1f);
                var rt = img.rectTransform;
                rt.anchorMin = rt.anchorMax = new Vector2(0f, 1f);
                rt.pivot = new Vector2(0f, 1f);
                rt.anchoredPosition = new Vector2(x, -y);
                x += 330;
            }

            y += 200;
        }

        var tmp = WorkshopView.T(detailContent, "text", sb.ToString(), 26f, WorkshopView.Text, new Vector2(980, 100), Vector2.zero, TextAlignmentOptions.TopLeft);
        tmp.enableWordWrapping = true;
        tmp.richText = true;
        var trt = tmp.rectTransform;
        trt.anchorMin = trt.anchorMax = new Vector2(0f, 1f);
        trt.pivot = new Vector2(0f, 1f);
        trt.anchoredPosition = new Vector2(20, -y);
        var textH = Math.Max(tmp.GetPreferredValues(tmp.text, 980f, 0f).y, 40f);
        trt.sizeDelta = new Vector2(980, textH);
        y += textH + 24;

        // 操作按钮
        var bx = 20f;
        void Btn(string label, float w, Action act)
        {
            var go = WorkshopView.MakeButton(detailContent, "act_" + label, label, new Vector2(w, 58), Vector2.zero, act, 24f);
            var rt = go.GetComponent<RectTransform>();
            rt.anchorMin = rt.anchorMax = new Vector2(0f, 1f);
            rt.pivot = new Vector2(0.5f, 0.5f);
            rt.anchoredPosition = new Vector2(bx + w / 2f, -(y + 29));
            bx += w + 14;
        }

        if (installing)
            Btn(Tr("取消下载", "Cancel"), 200, () => cts?.Cancel());
        else if (latest != null && ev.CanInstall)
        {
            var v = latest;
            if (ev.Status == MarketStatus.Conflict)
                Btn(Tr("仍然安装但保持禁用", "Install disabled"), 320, () => StartInstall(item, v, true));
            else if (ev.Status == MarketStatus.UpdateAvailable)
                Btn(Tr("更新到 ", "Update to ") + v.Version, 260, () => StartInstall(item, v, false));
            else if (ev.Status != MarketStatus.Installed)
            {
                if (v.HasCsharp && csharpAsk == item.Id) Btn(Tr("我了解风险，继续安装", "I understand, install"), 360, () => StartInstall(item, v, false));
                else Btn(ev.MissingDeps.Count > 0 ? Tr("安装（含依赖）", "Install + deps") : Tr("安装", "Install"), 240, () => StartInstall(item, v, false));
            }
        }

        if (self != null && !installing)
        {
            var id = item.Id;
            Btn(Tr("卸载", "Uninstall"), 160, () => Uninstall(id));
            if (latest != null && !Added.ContainsKey(id)) { var v2 = latest; Btn(Tr("重新校验", "Verify"), 180, () => Verify(id, v2)); }
        }

        y += 58 + 30;
        detailContent.sizeDelta = new Vector2(0, y);
    }
}
