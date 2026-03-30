@echo off
cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File ".\scripts\show-history.ps1"
