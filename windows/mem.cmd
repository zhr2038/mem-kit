@echo off
python.exe -B -X utf8 "%~dp0mem.py" %*
exit /b %errorlevel%
