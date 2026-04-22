TITLE ControlPanel
cd /d "%~dp0.."
call %USERPROFILE%\miniconda30\Scripts\activate.bat
call conda activate gem_mcp
python control_panel.py
cmd /k