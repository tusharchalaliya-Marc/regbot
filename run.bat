@echo off
title ApexReg - Esports Discord Bot
cd /d "%~dp0"

echo ========================================================
echo         ApexReg - Esports Discord Registration Bot       
echo ========================================================

if not exist ".env" (
    echo [!] .env file not found. Creating from template...
    copy ".env.example" ".env" >nul
    echo [*] Please edit .env file and set your DISCORD_TOKEN!
    notepad ".env"
    pause
    exit /b
)

echo [*] Starting ApexReg Bot...
python main.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [!] Bot stopped with an error code: %ERRORLEVEL%
    pause
)

