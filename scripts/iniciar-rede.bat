@echo off
cd /d "%~dp0..\servidor"
title ConnectLog (rede interna)
set HOST=0.0.0.0
python main.py
pause
