@echo off
REM Runs Oscilla EEG straight from the Python source, without building an exe.
REM Handy on your own computer while you are changing the code.
set "VENV=C:\Muse_EEG\.venv312"
start "" "%VENV%\Scripts\pythonw.exe" "%~dp0Oscilla_EEG.py"
