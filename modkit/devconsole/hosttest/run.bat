@echo off
cd /d G:\gfmod_build\recompiler_lib
C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /nologo /platform:x64 /out:host.exe hostsrc\Host.cs hostsrc\Recompiler.cs || exit /b 1
if exist out rmdir /s /q out
host.exe python36.dll lib cases out
echo exit=%errorlevel%
rem gui process without std handles
C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /nologo /platform:x64 /target:winexe /out:hostgui.exe hostsrc\Host.cs hostsrc\Recompiler.cs || exit /b 1
if exist outgui rmdir /s /q outgui
start /wait hostgui.exe python36.dll lib cases outgui
echo gui exit=%errorlevel%
rem hostile environment: init must ignore PYTHONHOME / PYTHONPATH / PYTHONHASHSEED etc. from the process environment
if exist outenv rmdir /s /q outenv
set PYTHONHOME=C:\bogus_home
set PYTHONPATH=C:\bogus_path
set PYTHONHASHSEED=random
set PYTHONIOENCODING=cp936
host.exe python36.dll lib cases outenv
echo env exit=%errorlevel%
