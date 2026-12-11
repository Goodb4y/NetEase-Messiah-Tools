@echo off
cd /d "%~dp0"
py -m pip install --upgrade lz4 pillow texture2ddecoder pyinstaller || goto :fin
py -m PyInstaller --onefile --windowed --clean --hidden-import lz4.block --name VisorBS visor.py || goto :fin
echo OK: dist\VisorBS.exe
:fin
pause
