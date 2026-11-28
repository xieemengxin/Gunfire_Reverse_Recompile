# m1logic_python3.6_win64

Windows x64 版魔改 CPython 3.6.3 编译器（与 `tools/m1logic_python3.6_macos` 同源，源码为 `m1logic_recompiler/`）。
用途与 macOS 版相同：把 .py 编成游戏专用 .pyc。调用方式见 `tools/m1logic_compile_custom_pyc.py`
（设置 `M1LOGIC_CUSTOM_MARSHAL=1`、`PYTHONHOME=<repo>/m1logic_recompiler`、`PYTHONPATH=<home>/Lib`，经 stdin 喂辅助脚本）。

## 文件

- `python.exe`、`python36.dll`：本目录构建产物（Release x64）
- `vcruntime140.dll`：取自 VS 的 `VC\Redist\MSVC\14.51.36231\x64\Microsoft.VC145.CRT\`，随程序放置（应用本地部署），避免目标机缺运行库
- 不含 `Lib/`：运行时 `PYTHONHOME=<repo>/m1logic_recompiler`

## 构建环境

- Visual Studio 18 Insiders（`G:\Program Files\Microsoft Visual Studio\18\Insiders`），MSVC 14.51.36231，平台工具集 `v145`（`cl` 19.51，`sys.version` 里是 `MSC v.1951`）
- Windows SDK 10.0.26100.0（`G:\Windows Kits\10`）
- 只构建 `python.vcxproj`（依赖 `pythoncore.vcxproj`）；没有扩展模块，没有运行 `get_externals.bat`

## 构建命令（源码副本在 `G:\gfmod_build\src`）

```bat
call "G:\Program Files\Microsoft Visual Studio\18\Insiders\VC\Auxiliary\Build\vcvars64.bat"
set "CL=/D_AMD64_"
cd /d G:\gfmod_build\src\PCbuild
"G:\Program Files\Microsoft Visual Studio\18\Insiders\MSBuild\Current\Bin\amd64\MSBuild.exe" python.vcxproj /t:Build /m /v:n ^
  /p:Configuration=Release /p:Platform=x64 /p:PlatformToolset=v145 /p:WindowsTargetPlatformVersion=10.0.26100.0
```

`set CL=/D_AMD64_` 是必须的：`Modules/_io/_iomodule.c` 直接 `#include <consoleapi.h>`，没有先包含 `windows.h`，
新版 SDK 的 `winnt.h` 因此报 `C1189 "No Target Architecture"`。通过环境变量给编译器加宏，不改任何源码或工程文件。

## 对源码副本的改动

无。源码和工程文件与仓库逐字节相同，只靠上面的命令行属性和 `CL` 环境变量。
（构建中 `git` 不在 PATH，`_GetBuildInfo` 的三条 git 命令报警告，`ContinueOnError`，无影响；
`python.vcxproj` 的 `validate_ucrtbase.py` 后处理退出码 1，同样是 `ContinueOnError` 的警告。）

## 与 macOS 编译器的一致性

用 `PYTHONHASHSEED=0` 在两边编译 `modkit/runtime/gfmod/*.py`（9 个）和 `tools/pycdc_samples/*.py`（61 个），
69/70 逐字节相同。不同的是 `run.pyc`：`'build'` 这个字符串在 Windows 进程里多一个引用
（`sys.getwindowsversion()` 的结构体字段名），marshal 按引用计数写 FLAG_REF，
所以那一处标记位及其后的引用序号相差 1，其余内容相同。

不固定哈希种子时，集合/frozenset 常量的顺序随机，macOS 自己两次编译也会不同（如 `fset.py`），
所以编译时应设置 `PYTHONHASHSEED=0`（`gfmod_sdk.compiler` 已经这样做）。
