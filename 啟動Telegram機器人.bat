@echo off
chcp 65001 >nul
echo ==========================================
echo    正在強制清除所有舊的 Cathy 進程...
echo ==========================================
:: 殺掉所有執行 main_bot.py 的 python 進程
taskkill /F /FI "IMAGENAME eq python.exe" /FI "WINDOWTITLE eq 啟動Telegram機器人*" /T >nul 2>&1
wmic process where "CommandLine like '%%main_bot.py%%'" call terminate >nul 2>&1
timeout /t 2 /nobreak >nul
echo ==========================================
echo    啟動 Telegram 交易幕僚機器人 (主程式)
echo ==========================================
cd /d C:\Users\H\Claude\my_trading_assistant
call .\venv\Scripts\activate.bat
python main_bot.py
pause
