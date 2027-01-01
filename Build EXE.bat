@echo off
cd /d "%~dp0"
echo Installing build tools...
py -m pip install pyinstaller sounddevice numpy zeroconf sv_ttk pywebview || goto failed
py -m pip install --force-reinstall --no-deps sounddevice || goto failed
set OPTS=--noconfirm --onefile --windowed --collect-all sounddevice --collect-all _sounddevice_data --collect-all zeroconf --distpath . --workpath build --specpath build
if exist flower_flame_app.py py -m PyInstaller %OPTS% --collect-all webview --collect-all pythonnet --collect-all clr_loader --name "Flower and Flame" flower_flame_app.py || goto failed
if exist auto_director_app.py py -m PyInstaller %OPTS% --collect-all webview --collect-all pythonnet --collect-all clr_loader --name "Auto Director" auto_director_app.py || goto failed
py make_licenses.py || goto failed
echo.
echo Done. Your program is in this folder.
pause
exit /b
:failed
echo.
echo The build failed. Copy the messages above.
pause
