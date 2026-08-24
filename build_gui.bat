@echo off
REM Build the Hub native GUI (HubGui.exe) with the in-box .NET Framework csc.exe.
REM No SDK required. Embeds assets\hub.ico via /win32icon so the app gets its
REM icon in Explorer, the taskbar, the title bar and any desktop shortcut.
setlocal
cd /d %~dp0
set CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe
if not exist "%CSC%" set CSC=C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe
"%CSC%" /nologo /target:winexe /out:HubGui.exe ^
  /win32icon:assets\hub.ico ^
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll ^
  /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll ^
  gui\HubGui.cs
if errorlevel 1 (echo [build] FAILED & exit /b 1)
echo [build] HubGui.exe built with icon assets\hub.ico
endlocal
