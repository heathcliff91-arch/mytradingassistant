import os
import requests
from dotenv import load_dotenv
from fastapi import FastAPI, Request
import uvicorn
import asyncio

from modules.info_scraper import get_all_new_updates
from modules.ai_analyzer import analyze_market_alert

load_dotenv()
TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
USER_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

app = FastAPI()

def send_telegram_message(text: str):
    """把收到的警報純文字透過 Telegram API 送給您"""
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": USER_CHAT_ID,
        "text": text,
        "parse_mode": "Markdown"
    }
    try:
        response = requests.post(url, json=payload)
        response.raise_for_status()
        print(">> 成功將 TradingView 警報推播至手機！")
    except Exception as e:
        print(f">> 推播失敗: {e}")

@app.post("/webhook")
async def receive_tradingview_webhook(request: Request):
    """
    接收來自 TradingView 的 JSON 警報。
    格式預期: 
    {
        "symbol": "{{ticker}}",
        "price": "{{close}}",
        "message": "自訂訊息內容"
    }
    """
    try:
        data = await request.json()
        symbol = data.get('symbol', '未提供商品代碼')
        price = data.get('price', '未知價格')
        msg = data.get('message', '觸發自訂策略警報')
        
        # --- 🚀 核心升級：v3.2 三段式雷霆搜救 ---
        async def process_background_alert_v32(s, p, m, trigger_time):
            # 1. 第一階段 (T=0)：立即初步回傳
            text = f"🚨 **爆量警報 (1/3 初次搜救)** 📈\n"
            text += f"**商品:** {s} | **價位:** {p}\n"
            text += f"🔍 *凱西正在掃描全球快訊...*"
            send_telegram_message(text)
            
            async def run_search(stage_label):
                try:
                    news = await get_all_new_updates()
                    # 將結果錄入 RSN (在此示範邏輯，實際可寫入檔案)
                    rsn_path = "C:/Users/H/Claude/my_trading_assistant/RESEARCH_NOTES.md"
                    with open(rsn_path, "a", encoding="utf-8") as f:
                        f.write(f"\n| {trigger_time} | {s} | {m} | {stage_label} 待 AI 分析 | [待補錄] |")
                    
                    ai_analysis = analyze_market_alert(s, float(p) if str(p).replace('.','').isdigit() else 0.0, m, news)
                    send_telegram_message(f"🧠 **AI 戰術報告 ({stage_label})**\n\n{ai_analysis}")
                    return bool(news)
                except Exception as e:
                    print(f"{stage_label} 錯誤: {e}")
                    return False

            # 執行第一階段
            found = await run_search("初次搜救")
            
            # 2. 第二階段 (T+10min)：若初次無果或老闆要求，自動補抓
            await asyncio.sleep(600)  # 靜候 10 分鐘
            send_telegram_message("⏳ *凱西二號偵查員出動：進行 T+10 分鐘深度回溯...*")
            await run_search("二次深蹲搜救")

            # 3. 第三階段 (收盤結算)：美東 16:15 執行 (此處簡化為背景排程或等待)
            # 在此為示範，建議將此部分邏輯獨立或記錄為待結算清單

        import datetime
        now_str = datetime.datetime.now().strftime("%m/%d %H:%M")
        asyncio.create_task(process_background_alert_v32(symbol, price, msg, now_str))
        
        # 立即對 TradingView 報平安
        return {"status": "ok", "message": "Scouting v3.2 sequence started."}
    except Exception as e:
        print(f"解析 Webhook 發生錯誤: {e}")
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    if not TOKEN or not USER_CHAT_ID:
        print("未設定 Token 或 Chat ID！")
        exit(1)
        
    print("--- TradingView Webhook 轉發伺服器已啟動 ---")
    print("正在本機的 Port 8000 等待外網的警報訊號...")
    uvicorn.run(app, host="0.0.0.0", port=8000)
