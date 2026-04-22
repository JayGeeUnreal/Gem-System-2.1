@echo off
TITLE Neurosync Watcher To Face
cd /d "%~dp0..\Neurosync\NeuroSync_Player"
call %USERPROFILE%\miniconda30\Scripts\activate.bat
call conda activate gem_mcp
python watcher_to_face.py
cmd /k