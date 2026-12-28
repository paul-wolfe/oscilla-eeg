@echo off
REM Removes Oscilla EEG. Your recordings are NOT deleted.
setlocal
set "DEST=%LOCALAPPDATA%\Programs\Oscilla EEG"
taskkill /im "Oscilla EEG.exe" /f >nul 2>&1
if exist "%DEST%" rmdir /s /q "%DEST%"
powershell -NoProfile -Command ^
  "Remove-Item -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Oscilla EEG.lnk');" ^
  "Remove-Item -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath('Programs')) 'Oscilla EEG.lnk')"
echo Oscilla EEG was removed. Recordings were left where they were saved.
pause
