# 创意工坊市场接口约定（v1）

客户端实现：`loader/MarketModel.cs`（解析 / 状态 / 冲突 / 压缩包校验，纯逻辑）、`loader/MarketInstaller.cs`（HttpClient 与安装）、`loader/WorkshopMarketView.cs`（市场页）；
SDK：`gfmod pack` / `gfmod market-index` / `gfmod market-serve`（`sdk/gfmod_sdk/market.py`）。真正的服务端后续再做，本文是双方的契约，**向后兼容**：新增字段、新增标签、新增 declares 种类都不应破坏旧客户端（客户端忽略不认识的字段与种类）。

## 通用约定

* 基址由客户端配置 `Workshop.ServerUrl`（`BepInEx/config/gfmod.loader.cfg`）给出；缺省为空 → 市场页显示"未配置服务器"及配置方法。**只允许 `https://`**，开发时允许 `http://127.0.0.1[:端口]` / `http://localhost[:端口]`；地址里不能带用户名 / 密码。
* 所有路径带版本前缀 `/api/v1`。**只用 GET**；无登录、无 Cookie、无任何认证头。**请求里不带任何用户或机器标识**：User-Agent 固定为 `GFMod/<加载器版本>`，查询参数只有下面列出的。
* 响应 JSON，UTF-8；单个 JSON 响应上限 8 MB。时间用 ISO 8601（`2026-11-29T12:00:00Z`）。
* 错误：HTTP 状态码 + `{"error":{"code":"<机器可读>","message":"<给人看的>"}}`。客户端对网络错误（`network`）、超时（`timeout`）、响应不是合法 JSON / 缺字段（`bad_format`）都给明确提示而不崩；服务端的 `code` 原样显示。
  建议的 code：`not_found`（404）、`bad_sort` / `bad_page`（400）、`rate_limited`（429，可带 `Retry-After`）、`internal`（500）。
* 下载 / 缩略图 / 截图地址可以是相对路径（相对基址，如 `files/demo/1.0.0/demo-1.0.0.zip` 或 `/files/...`），也可以是绝对 `https://`（CDN）；绝对地址同样只允许 https（本机开发的 `http://127.0.0.1` 除外）。

## 接口

### `GET /api/v1/mods`

| 参数 | 说明 |
|---|---|
| `q` | 搜索词（id / 名称 / 简介 / 作者包含，不分大小写）；空 = 不过滤 |
| `tag` | 标签 id（见 `/tags`）；空 = 不过滤 |
| `sort` | `updated`（缺省，新的在前）/ `downloads` / `rating` / `name`；其它值 400 `bad_sort` |
| `page` | 从 1 起，缺省 1 |
| `page_size` | 缺省 20，服务端上限 100 |
| `game` | 客户端的游戏版本（服务端可据此过滤 / 排序；可忽略） |
| `loader` | 客户端的加载器版本（同上） |

响应：`{"total": 整数, "page": 整数, "page_size": 整数, "items": [ModSummary]}`。

### `GET /api/v1/mods/{id}` → `ModDetail`

`ModSummary` 的全部字段，加：`description`（`{语言: 文本}`，长描述）、`screenshots`（URL 数组）、`versions`（`[ModVersion]`，新的在前）、`homepage`。不存在 → 404 `not_found`。

### `GET /api/v1/tags`

`{"tags": [{"id": "weapons", "name": {"SimpleCN": "武器", "English": "Weapons"}}, ...]}`（客户端也接受纯字符串数组）。当前标签：`weapons skills heroes monsters levels maps acts awakens modes gameplay ui`。

## 数据结构

### ModSummary

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 与 mod.json 的 `id` 相同（`^[a-z][a-z0-9_]*$`） |
| `name` | `{语言: 文本}` 或 string | 显示名 |
| `summary` | `{语言: 文本}` 或 string | 一两句简介 |
| `author` | string | |
| `tags` | string[] | 标签 id |
| `thumbnail` | string | 缩略图 URL；建议 16:9，≤ 512 KB，png / jpg；超过 512 KB 客户端丢弃 |
| `latest` | ModVersion | 最新版本（列表里就带全，客户端据此判断状态而不必再取详情） |
| `downloads` | integer | |
| `rating` | number | 0–5 |
| `updated_at` | string | ISO 8601 |

语言键同客户端表：`SimpleCN` / `TraditionCN` / `English` …；显示时当前语言 → 无语言键 → English → SimpleCN → 任意一种。

### ModVersion

| 字段 | 类型 | 说明 |
|---|---|---|
| `version` | string | 点分数字版本，可带 `-beta` 等后缀（预发布 < 正式） |
| `download` | string | zip 的 URL（可相对） |
| `size` | integer | zip 字节数；客户端用它做进度条与大小核对 |
| `sha256` | string | zip 的 sha256（小写十六进制，64 位）。**缺失或长度不对 = 客户端拒绝安装** |
| `min_loader` | string | 需要的最低加载器版本；缺省不限。`gfmod pack` 取产物 `mod.json` 顶层的 `min_loader`（`gfmod build` 按功能表推算，见下「版本与兼容」），与已安装 mod 的检查同一个判断（`LoaderCompat.Check`） |
| `game_versions` | string[] | 适用的游戏版本；空 = 不限。客户端拿本机的 `UnityEngine.Application.version` 比（列表请求也带上 `game` 参数）；取不到就不比较 |
| `requires` | `[{"id", "version"?}]` | 依赖（`version` = 最低版本）；也接受纯字符串 id |
| `conflicts` | string[] | mod.json 的 `conflicts`（`gfmod pack` 自动填）：与这些 mod 不能同时启用；下载前与已装且启用的 mod 双向比对（已装 mod 的 `conflicts` 也算）。缺省空 |
| `declares` | `{种类: [编号]}` | 它注册的**全部编号**，**下载前**判断注册冲突用；见下 |
| `fingerprint` | string | 装好后应得到的 mod 指纹（该 mod 单独的指纹，算法同 `ModScanner.Fingerprint`）；缺省则不校验 |
| `changelog` | string | 更新说明 |
| `has_csharp` | bool | 带 C# 插件（`<id>/csharp/*.dll`）；客户端只做显示（`[C#]` 标记），安装照常一次确认，装好后自动信任、直接加载（docs/csharp_plugins.md §6）。缺省 false |
| `review` | object | 可选，服务端对这个版本的审核结果：`{"status": "passed" \| "pending" \| "rejected", "scanned_at": "<ISO 8601>", "notes": "…"}`。**客户端只做显示**（市场详情"审核：已通过 / 审核中 / 未通过"），不据此放行或拦截——放不放行由服务端决定（没通过的版本不应出现在列表里） |

**`declares`**：与 `client.json` 同源——`client.json` 每个顶层数组（`weapons patches skills modes resources heroes awakens monsters levels maps acts passives states …`，不限于已知种类），
条目有 `sid` 就记 `sid`，否则记 `id`，统一写成字符串（数字也接受）。`gfmod pack` 自动生成。

## 压缩包格式

zip（deflate 或 stored），**根目录下恰好一个与 `id` 同名的目录**，目录内容就是 `BepInEx/mods/<id>/` 的布局：

```
demo/mod.json  demo/client.json  demo/logic/*.pyc  demo/assets/...  demo/preview.png
```

* 不允许根目录直接放文件、不允许第二个根目录；必须有 `<id>/mod.json`，且其 `id` / `version` 必须与市场信息一致。
* 只允许这些扩展名：`.json .pyc .bundle .png .jpg .jpeg .txt .md .fls .gfmesh .wav .ogg .mp3 .bank .ttf .otf`。**`.dll .exe .bat .cmd .ps1 .py .js .sh` 以及无扩展名文件一律拒绝。**
  唯一的例外：mod 的 C# 插件 `<id>/csharp/<文件>.dll`（只在这一层，`csharp/` 下不能有子目录；别处的 `.dll` 仍拒绝；`MarketRules.CsharpDll` / SDK `market.csharp_dll`）。
* 限制：条目数 ≤ 4000，解压后总大小 ≤ 512 MB，zip 本身 ≤ 256 MB。
* `gfmod pack <build/id>` 产出符合约定的包：条目时间戳固定（同样内容得到同样的包）、`external_attr` 为普通文件，并同时写 `ModVersion` JSON。

## 客户端安装流程与校验

1. **检查**（不联网也能做）：`min_loader`（`LoaderCompat.Check`，与扫描已安装的 mod 同一个判断）、`game_versions`（本机游戏版本）、`requires`（依赖已装且版本够；依赖在市场上则提示一并安装，计划里依赖在前）、**注册冲突**（见下）。
2. **下载**到 `BepInEx/gfmod/tmp/<随机>/pack.zip`：进度条、可取消、超时 20 秒（连接 / 响应头）、大小上限（`size` 与 256 MB 取小）。
3. **校验**：文件大小 = `size`；sha256 = `sha256`。
4. **条目检查**（`ZipSafety.Check`）：拒绝绝对路径 / 盘符 / `..` / 空段 / 非法字符 / 符号链接条目 / 大小写不同的重复路径 / 禁用扩展名 / 根目录不符；限制条目数与总大小。
5. **解压**到临时目录：逐条写，目标必须仍在临时目录之内，实际写出字节数不得超过条目声明（防伪造头的压缩炸弹）。
6. **内容校验**：`mod.json` 的 `id` / `version` 与市场信息一致；解压结果的指纹 = `fingerprint`（若给了）。
7. **原子替换** `BepInEx/mods/<id>/`：已有旧版本先移到 `BepInEx/gfmod/trash/<id>-<旧版本>-<时间>`，再把新目录移入；移入失败则把旧版本移回。
8. 提示"重启游戏后生效"。卸载 = 移到 trash；"重新校验" = 重算本地指纹与市场信息比对。**所有文件操作只发生在 `BepInEx/mods/` 与 `BepInEx/gfmod/` 之下。**

## 注册冲突判定（下载前）

`MarketLogic.FindConflicts(id, version, 已安装 mod, 游戏已占用号)`：

* 待装版本的 `declares` 与**已安装且在配置里启用的其它 mod**的 `declares`（读它们的 `client.json`）逐种类比对编号，相同即冲突，说明具体到"与 <某已装 mod> 的 <种类> <编号> 冲突"。
* 同 id 的旧版本不算（更新会替换它）；被禁用的 mod 不算。
* `heroes` 的 SID 必须在 mod 区间 500–999，`maps` 的地图号必须在 8000000–8999999，区间外按"游戏已占用 / 区间不符"报冲突；调用方还可以传入游戏已占用的编号表（种类 -> 集合），命中同样报冲突。
* 有冲突时默认不让装，说明冲突项；允许"仍然安装但保持禁用"（装好后把它写进 `mods_enabled.json` 的禁用列表）。
* 状态优先级：加载器版本过低 > 游戏版本不符 > 依赖缺失 > 注册冲突 > 可更新 / 已安装 / 未安装。

## 版本与兼容

* **版本号单一来源**：`sdk/gfmod_sdk/data/loader_features.json`（`loader_version` / `api_version` / `structure`）。加载器与 `GFMod.Api` 编译时由 `loader/GFModVersion.props` 从它生成
  （`LoaderVersionInfo`：`[BepInPlugin]` 版本、`CsharpRules.LoaderVersion`、`Workshop.LoaderVersion`、User-Agent、`ctx.LoaderVersion`；`GFMod.Api` 的程序集版本 = `ApiInfo.Version`），别处不另写。当前：加载器 **0.4.0**、接口 **1.2**、结构版本 **1**。
* **功能表**（同一份文件的 `features`）：某个功能从哪个加载器版本起才有——client.json 的键 / 取值、mod.json 的键、逻辑层用到的 `gfmod` 接口、C# 插件引用的 `GFMod.Api` 版本与成员。
  `gfmod build` 按 mod **实际用到的**功能算出需要的最低版本，写进产物 `mod.json` 顶层的 `min_loader`（与结构版本 `"gfmod": 1`）；作者在源 `mod.json` 写得更高用作者的，写得比算出的低就报错并列出是哪些功能要求的。
  带 C# 插件的 mod 同时把 `csharp.min_loader` 写成同一个值（0.2.0 的加载器只认它）。`gfmod pack` 取同一个值（`features.for_build_dir`）。
* **加载器检查所有 mod**（`LoaderCompat.Require`，扫描阶段，先于解析 client.json）：顶层 `min_loader` 与 `csharp.min_loader` 取高（有 `csharp` 段至少 0.2.0）高于本加载器、或结构版本 `gfmod` 高于本加载器支持的 →
  该 mod 状态"需要加载器 ≥ x.y"（`ModStatus.LoaderTooOld`，结构版本太新而不知道版本时"需要更新的加载器"），按单个 mod 出错的隔离规则只剔出它与依赖它的 mod（[workshop_ui.md](workshop_ui.md)「单个 mod 出错」），创意工坊详情里写原因。
  版本字段格式不对（不是点分数字）是解析失败。市场的 `MarketLogic.Evaluate` / `PlanInstall` 用同一个 `LoaderCompat.Check`。
* **联机**：指纹（`ScanResult.Fingerprint`，session.json 的 `fingerprint`）第二行是平台前缀 `platform loader=<加载器版本> runtime=<运行时哈希>`
  （运行时哈希 = `runtime/**/*.pyc` 去掉 12 字节头后的内容 + `bootstrap.b64`，`PlatformStamp`）；session.json 另有 `loader_version` / `runtime_hash`，逻辑层握手标记是 `{"fp", "mods", "loader", "runtime"}`（`runtime/gfmod/_netcheck.py`）。
  mod 相同、加载器或运行时不同的两端**拒绝进局**，原因写清楚："对方的 GFMod 加载器是 x，本机是 y"（旧版本的对端握手不带版本号："对方的 GFMod 加载器是 旧版本（握手不带版本号）"）/"对方的 GFMod 运行时是 …，本机是 …"。
  市场的单个 mod 指纹（`ModVersion.fingerprint`）不带平台前缀——它是"装好后的文件内容"。`ModScanner.Protocol` 是指纹算法的版本，只在算法变时递增。

## 服务端实现者须知

* 列表响应里 `latest` 要带全（尤其 `declares` / `sha256` / `size` / `requires` / `min_loader`），否则客户端无法在不额外请求的情况下给出状态徽标与冲突。
* `sha256` 与 `size` 必须与实际文件一致；换文件就要换版本号（客户端会缓存缩略图，不缓存 zip）。
* 缩略图与 zip 可以放 CDN；必须 https。不要在重定向里跳到 http。
* 不要依赖任何客户端标识；限流请按 IP。
* 上传 / 审核时建议复用 `ZipSafety` 同样的规则（拒绝可执行文件、路径穿越…）再收录。含 C# 插件的 mod 见下一节。

## C# 插件的审核（服务端）

* 上传的含 C# 插件的 mod（`csharp/*.dll`）必须通过：① **混淆检测**——与 `gfmod pack` 同一份规则 `sdk/gfmod_sdk/data/csharp_obfuscation_rules.json`
  （检测代码 `sdk/gfmod_sdk/obfuscation.py`、元数据读取 `sdk/gfmod_sdk/dotnet_meta.py`，都是纯标准库 Python，可以原样部署在服务端），命中任何一条即拒收，**混淆的插件不允许上传**；
  ② **杀毒扫描**（服务端自己的引擎）。两项都过才把版本放进列表；结果写进 `ModVersion.review`（`status` / `scanned_at` / `notes`）。
* 规则文件带 `version`；改规则时 SDK 与服务端同时更新，旧版本 SDK 打出的包以服务端的检测为准。
* 客户端安装时**不再弹任何额外的 C# 警告**（与不含 C# 的 mod 一样一次确认），装好后自动信任、直接加载；`has_csharp` 与 `review` 只用于显示。
* 评分、评论、上传、账号、自动更新不在 v1 范围内；加这些时请只**新增**接口与字段。

## 本地联调（模拟服务端）

```bash
modkit/sdk/gfmod build mymod                       # -> mymod/build/mymod
modkit/sdk/gfmod pack mymod/build/mymod -o /tmp/market    # 打包并更新索引（可一次给多个目录）
modkit/sdk/gfmod market-serve /tmp/market --port 8787     # 只监听 127.0.0.1
```

然后在**运行游戏的那台机器**上把 `Workshop.ServerUrl` 设成 `http://127.0.0.1:8787`。开发机与测试机不是同一台时：把 `/tmp/market` 目录拷到测试机，在测试机本机运行
`python3 gfmod market-serve <市场目录> --port 8787`（只需要 Python 3 与 `sdk/` 目录；服务端只用标准库），客户端仍用 `http://127.0.0.1:8787`。
样例数据：`gfmod pack` 对 `examples/build/*` 即可（放在 `modkit/dev/build/market/`，不入库）；`loader.tests` 在该目录存在时会用 C# 解析索引、核对每个包的 sha256 与条目，并真的把每个包经本机服务端装一遍（跨语言核对指纹）。
