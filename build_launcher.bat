@echo off
setlocal
cd /d "%~dp0"

set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" (
    echo [hub] ERROR: .NET Framework csc.exe not found.
    exit /b 1
)

echo [hub] Compiling native instant-wake HubLauncher.exe ...
"%CSC%" /nologo /optimize+ /target:winexe /out:HubLauncher.exe ^
    /win32icon:assets\hub.ico ^
    /r:System.dll ^
    gui\HubLauncher.cs

if errorlevel 1 (
    echo [hub] Build FAILED.
    exit /b 1
)
echo [hub] Built HubLauncher.exe successfully.
