@echo off
title FF14 Retainer and Chocobo Saddlebag OCR Watcher
echo ========================================================
echo  FF14 Retainer and Chocobo Saddlebag OCR Watcher
echo ========================================================
echo.
echo Starting OCR background monitor...
echo Keep this window open (minimized is OK).
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File retainer_ocr_watcher.ps1
pause
