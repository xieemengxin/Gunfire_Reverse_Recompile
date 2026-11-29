@echo off
rem 用法: build.bat <PhysX 源码根目录> <输出目录>   （需要 Visual Studio 的 C++ 工具集与 Python 3）
if not defined VSROOT set "VSROOT=C:\Program Files\Microsoft Visual Studio\2022\Community"
call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
python "%~dp0build.py" %1 %2
