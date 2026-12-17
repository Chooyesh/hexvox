@echo off
rem HexVox dev run (tray app; settings via tray double-click)
cd /d %~dp0
.venv\Scripts\pythonw.exe app\main.py
