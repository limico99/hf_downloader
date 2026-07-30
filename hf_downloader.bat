@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python is not installed or not on PATH.
    echo Install it from https://www.python.org/downloads/ and try again.
    pause
    exit /b 1
)

echo Checking required packages...
python -c "import PySide6, requests, huggingface_hub" >nul 2>nul
if errorlevel 1 (
    echo Some packages are missing. Installing from requirements.txt ...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Package installation failed. See the log above.
        pause
        exit /b 1
    )
)

python hf_downloader.py
if errorlevel 1 (
    echo.
    echo [ERROR] The program exited with an error. See the message above.
    pause
)
endlocal
