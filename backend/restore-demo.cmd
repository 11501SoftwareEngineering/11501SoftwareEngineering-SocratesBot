@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto fail
if not exist ".env" goto fail
".venv\Scripts\python.exe" -X utf8 -m scripts.demo_backup demo_topics.json
if errorlevel 1 goto fail
echo Demo ready.
pause
exit /b 0
:fail
echo Check backend .env, Python environment, PostgreSQL and migrations.
pause
exit /b 1
