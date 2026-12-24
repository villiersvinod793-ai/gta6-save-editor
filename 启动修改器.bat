@echo off
chcp 65001 >nul
cd /d "%~dp0"

where uv >nul 2>nul
if not errorlevel 1 (
  uv run --no-project --python 3.12 --with cryptography --with pywebview pythonw "%~dp0app.py"
  if errorlevel 1 (
    uv run --no-project --python 3.12 --with cryptography --with pywebview python "%~dp0app.py"
  )
) else (
  python "%~dp0app.py"
)
if errorlevel 1 pause
