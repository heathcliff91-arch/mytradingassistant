@echo off
chcp 65001 >nul
echo ==========================================
echo       啟動 AI 交易分析大腦 (Port 8000)
echo ==========================================
cd /d C:\Users\H\Claude\my_trading_assistant
call .\venv\Scripts\activate.bat
python tradingview_server.py
pause
