@echo off
chcp 65001 >nul
title FF14 IME辞書 インストール＆辞書ツール起動

echo ========================================================
echo  📖 FF14 日本語入力辞書 ワンクリック・インポート
echo ========================================================
echo.

set SCRIPT_DIR=%~dp0
set DICT_FILE=%SCRIPT_DIR%ff14_ime_dict.txt

if not exist "%DICT_FILE%" (
  echo [エラー] %DICT_FILE% が見つかりません。
  pause
  exit /b 1
)

echo [1/2] 辞書ファイルを検出しました:
echo       %DICT_FILE%
echo.

echo [2/2] Windows標準のMicrosoft IME 辞書ツールを起動します...
echo.
echo ========================================================
echo 【自動登録の仕上げ手順（2クリック）】
echo 1. 起動した辞書ツール上部の [ツール] をクリック
echo 2. [テキスト ファイルからの登録] をクリック
echo 3. フォルダ内の「ff14_ime_dict.txt」を選択して [開く] をクリック
echo ========================================================
echo.

start "" "C:\Windows\System32\IME\IMEJP\IMJPDCT.EXE"
pause
