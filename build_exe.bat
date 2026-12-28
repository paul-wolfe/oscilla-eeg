@echo off
REM ==========================================================================
REM  Builds Oscilla EEG.exe and packages Oscilla EEG Setup.zip for lab computers.
REM  Run this once on YOUR computer (the one with the working Python setup).
REM ==========================================================================
setlocal
cd /d "%~dp0"

REM Path to the Python environment that already runs OpenMuse. Edit if needed.
set "VENV=C:\Muse_EEG\.venv312"
set "PY=%VENV%\Scripts\python.exe"

if not exist "%PY%" (
    echo Could not find Python at %PY%
    echo Open build_exe.bat in Notepad and fix the VENV line.
    pause
    exit /b 1
)

echo.
echo [1/4] Installing build tools...
"%PY%" -m pip install --quiet --upgrade pyinstaller pyqtgraph PyQt5 scipy || goto :fail

echo [2/4] Building Oscilla EEG.exe (takes a few minutes)...
"%PY%" -m PyInstaller Oscilla_EEG.spec --noconfirm --clean --log-level WARN || goto :fail

echo [3/4] Self-test (a window opens for about 10 seconds)...
del "%LOCALAPPDATA%\Oscilla EEG\selftest.txt" >nul 2>&1
start /wait "" "dist\Oscilla EEG\Oscilla EEG.exe" --selftest
type "%LOCALAPPDATA%\Oscilla EEG\selftest.txt"
findstr /b "PASS" "%LOCALAPPDATA%\Oscilla EEG\selftest.txt" >nul || goto :fail

echo [4/4] Packaging Oscilla EEG Setup.zip...
if exist release rmdir /s /q release
mkdir release
robocopy "dist\Oscilla EEG" "release\Oscilla EEG" /E /NFL /NDL /NJH /NJS /NP >nul
copy /y "installer\Install.bat" release\ >nul
copy /y "installer\Uninstall.bat" release\ >nul
copy /y "installer\RA Quick Start.txt" release\ >nul
copy /y "THIRD_PARTY_NOTICES.md" release\ >nul
copy /y "LICENSE" release\ >nul
if exist "Oscilla EEG Setup.zip" del "Oscilla EEG Setup.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'release\*' -DestinationPath 'Oscilla EEG Setup.zip'" || goto :fail

echo.
echo Done. Copy Oscilla EEG Setup.zip to each lab computer, unzip it, and double-click Install.bat.
echo.
pause
exit /b 0

:fail
echo.
echo BUILD FAILED. Scroll up for the error, or send build output to whoever maintains this tool.
pause
exit /b 1
