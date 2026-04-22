@echo off
TITLE MCP
cd /d "%~dp0.."
:: Edit this line to match your installation path for Anaconda
call %USERPROFILE%\miniconda30\Scripts\activate.bat
call conda activate gem_mcp
:: call Python mcp_v1b.py
call Python mcp_v2.py
cmd /k