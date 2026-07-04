@echo off
title Auto Dicer Runner
echo ==========================================
echo       AUTO DICER - FRIEND SETUP
echo ==========================================
echo.

:: Check for Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Please install Python from https://www.python.org/
    pause
    exit /b
)

:: Check for venv
if not exist venv (
    echo [1/3] Creating virtual environment...
    python -m venv venv
)

:: Install/Upgrade dependencies in venv
echo [1/3] Checking dependencies in venv...
.\venv\Scripts\python -m pip install --upgrade pip >nul 2>&1
.\venv\Scripts\pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Failed to install requirements in venv. 
    echo Please check your internet connection or Python installation.
    pause
    exit /b
)

:: Check for config.json
if not exist config.json (
    echo [2/3] Creating config.json template...
    echo {> config.json
    echo     "DISCORD_TOKEN": "YOUR_TOKEN_HERE",>> config.json
    echo     "LTC_PRIVATE_KEY": "YOUR_PRIVATE_KEY_HERE",>> config.json
    echo     "GUILD_ID": 1258718267766345730,>> config.json
    echo     "TICKET_CATEGORY_ID": 1258772528919347262,>> config.json
    echo     "SPECIAL_CHANNEL_ID": 1476643843326738552,>> config.json
    echo     "VOUCH_CHANNEL_ID": 1258789148702146700,>> config.json
    echo     "AUTHORIZED_OWNER_IDS": [1409424610440777748, 1413205848536256542, 217627398148063235],>> config.json
    echo     "HOUSE_ADDRESS": "LfyamN3LSP5HfRRk9KadeM2Eg2xAfFxjuG">> config.json
    echo }>> config.json
    echo.
    echo [IMPORTANT] Created config.json. 
    echo Please open it and add your DISCORD_TOKEN and LTC_PRIVATE_KEY.
    pause
    exit /b
)

echo [2/3] config.json found.

:: Run the bot using venv
echo [3/3] Starting the bot using virtual environment...
echo.
.\venv\Scripts\python main.py
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] The bot crashed or failed to start.
    echo See the error message above for details.
    pause
)
