@echo off
.venv\Scripts\python -m pip install pyinstaller || exit /b 1
.venv\Scripts\python -m PyInstaller --noconfirm --windowed --name Piecewise app.py || exit /b 1
echo Built dist\Piecewise\Piecewise.exe
