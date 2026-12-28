@echo off
REM ==========================================================================
REM  Installs Oscilla EEG for the current user. No administrator rights needed.
REM  Double-click this file after unzipping the setup zip.
REM ==========================================================================
setlocal
set "SRC=%~dp0Oscilla EEG"
set "DEST=%LOCALAPPDATA%\Programs\Oscilla EEG"

if not exist "%SRC%\Oscilla EEG.exe" (
    echo Please unzip the whole setup zip first ^(right-click, Extract All^),
    echo then double-click Install.bat inside the extracted folder.
    pause
    exit /b 1
)

echo Installing Oscilla EEG...
taskkill /im "Oscilla EEG.exe" /f >nul 2>&1
robocopy "%SRC%" "%DEST%" /MIR /NFL /NDL /NJH /NJS /NP >nul
if %errorlevel% geq 8 (
    echo Copy failed. Close Oscilla EEG if it is open and try again.
    pause
    exit /b 1
)

REM Remove the "downloaded from the internet" flag so Windows does not block the app
powershell -NoProfile -Command "Get-ChildItem -Recurse -LiteralPath '%DEST%' | Unblock-File" >nul 2>&1

REM Desktop and Start menu shortcuts
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {" ^
  "  $lnk = $ws.CreateShortcut((Join-Path $dir 'Oscilla EEG.lnk'));" ^
  "  $lnk.TargetPath = '%DEST%\Oscilla EEG.exe';" ^
  "  $lnk.WorkingDirectory = '%DEST%';" ^
  "  $lnk.IconLocation = '%DEST%\Oscilla EEG.exe,0';" ^
  "  $lnk.Description = 'Record EEG from Muse headbands';" ^
  "  $lnk.Save() }"

echo Checking the installation (a window opens for about 10 seconds)...
echo If Windows Firewall asks about network access, click Allow.
del "%LOCALAPPDATA%\Oscilla EEG\selftest.txt" >nul 2>&1
start /wait "" "%DEST%\Oscilla EEG.exe" --selftest
findstr /b "PASS" "%LOCALAPPDATA%\Oscilla EEG\selftest.txt" >nul
if errorlevel 1 (
    echo.
    echo The check did not pass:
    type "%LOCALAPPDATA%\Oscilla EEG\selftest.txt" 2>nul
    echo Oscilla EEG is installed, but please tell the lab manager.
    pause
    exit /b 1
)

echo.
echo Oscilla EEG is installed. Use the "Oscilla EEG" icon on your desktop.
echo.
pause
start "" "%DEST%\Oscilla EEG.exe"
