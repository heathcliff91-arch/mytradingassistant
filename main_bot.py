import os
import asyncio
import json
import codecs
import base64
import sys
import time
import requests # 提前引入，避免延遲報錯
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

import datetime
import pytz
from modules.news_optimizer import run_daily_optimization # 🔹 提前引入
from modules.info_scraper import get_all_new_updates, fetch_news_force, check_price_anomaly
from modules.ai_analyzer import analyze_user_input, summarize_market_news
from modules.google_calendar import list_upcoming_events, format_event_reminder

# --- 基礎設定 ---
load_dotenv()
TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
USER_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')
MEMORY_FILE = "chat_memory.json"
LOCK_FILE = "bot.pid"
TZ = pytz.timezone('Asia/Taipei')

import html

def escape_html(text):
    """將文字中的 HTML 特殊字元轉義，防止 Telegram 報錯"""
    if not text: return ""
    # 先將已有的 HTML 實體保留 (可選)，但最安全是全轉義後補回 <b> 等標籤
    # 這裡我們採用最簡單的方法：針對用戶可能輸入或 AI 隨機生成的字元做轉義
    return html.escape(text).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>").replace("&lt;i&gt;", "<i>").replace("&lt;/i&gt;", "</i>").replace("&lt;code&gt;", "<code>").replace("&lt;/code&gt;", "</code>")

def get_system_context():
    """統一從 MEMORY_FILE 讀取用戶筆記與設定"""
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, 'r', encoding='utf-8') as f:
                mem_data = json.load(f)
                if isinstance(mem_data, dict):
                    notes = mem_data.get("notes", "")
                    uname = mem_data.get("user_name", "Heath")
                    gender = mem_data.get("gender", "male")
                    return f"老闆名稱: {uname}\n性別: {gender}\n個人化需求: {notes}"
        except:
            pass
    return "尚無特定個人化備註。"

def is_fresh_news(published_str: str) -> bool:
    """檢查新聞是否為 60 分鐘內的『鮮貨』"""
    if not published_str or published_str == "最新": return True
    try:
        from dateutil import parser
        pub_date = parser.parse(published_str)
        # 確保時區一致 (使用 Asia/Taipei)
        if pub_date.tzinfo is None:
            pub_date = TZ.localize(pub_date)
        now = datetime.datetime.now(TZ)
        diff = (now - pub_date).total_seconds() / 60
        return diff < 60 # 一小時內才算新鮮
    except:
        return True # 解析失敗則預設為新鮮，以防漏掉重要消息

def is_night_mode():
    """判斷目前是否處於夜間靜音時段 (23:30 - 07:30)"""
    now = datetime.datetime.now(TZ).time()
    start = datetime.time(23, 30)
    end = datetime.time(7, 30)
    # 跨夜判斷
    if start <= now or now <= end:
        return True
    return False

def check_singleton():
    """確保只有一個機器人進程在執行"""
    if os.path.exists(LOCK_FILE):
        try:
            with open(LOCK_FILE, "r") as f:
                old_pid = int(f.read().strip())
            # 檢查 PID 是否還在運行 (Windows 相容寫法)
            import ctypes
            PROCESS_QUERY_INFORMATION = 0x0400
            process_handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, old_pid)
            if process_handle:
                ctypes.windll.kernel32.CloseHandle(process_handle)
                print(f"!! [Warning] Detected another bot already running (PID: {old_pid}).")
                print("!! Please close all other black command prompt windows or try again in 5 seconds.")
                time.sleep(5)
                sys.exit(1)
        except:
            pass
    # 寫入目前 PID
    with open(LOCK_FILE, "w") as f:
        f.write(str(os.getpid()))

def load_memory():
    """載入記憶：優先從字典的 chat_history 欄位讀取 list"""
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
                elif isinstance(data, dict):
                    return data.get("chat_history", [])
        except:
            pass
    return []

def save_memory(history_list):
    """保存記憶：保留原本字典的其他欄位，僅更新對話歷史"""
    data = {}
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except:
            pass
    
    if not isinstance(data, dict):
        data = {}
    
    data["chat_history"] = history_list
    with open(MEMORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# 全域記憶體與影像快取
global_chat_history = load_memory()
LAST_IMAGE_META = {"prompt": None, "b64": None} # 追蹤最後一次產生的影像
PENDING_REPORT = None # 🔹 v3.3 睡眠保護緩存報告 (全域)
IS_ALARM_ACTIVE = False # 🔹 深夜緊急警報開關
ALARM_TEXT = "" # 🔹 深夜緊急警報文字內容
IS_USER_AWAKE = False # 🔹 老闆目前是否醒著 (影響深夜推播頻率)

async def run_optimizer_task(query_date: str = None, is_auto: bool = False):
    """執行每日優化核對並發送/緩存報告"""
    global PENDING_REPORT
    
    if not query_date:
        yesterday = (datetime.datetime.now(TZ) - datetime.timedelta(days=1))
        query_date = yesterday.strftime('%Y-%m-%d')
        
    try:
        report = run_daily_optimization(query_date)
        msg = f"📊 **[凱西 05:05 收盤優化報告]**\n\n"
        msg += f"📅 日期: {query_date}\n"
        msg += f"✅ 新聞命中: {report['hits_count']} 則\n"
        msg += f"⚠️ 市場雜訊: {report['noise_count']} 則\n\n"
        msg += f"💡 **[1S 參數優化建議]**:\n{report['suggestion']}\n\n"
        msg += f"📝 詳細對比已記入 RESEARCH_NOTES_1S.md。"
        
        with open("RESEARCH_NOTES_1S.md", "a", encoding="utf-8") as f:
            f.write("\n\n" + report['rsn_text'])
        
        if is_auto:
            PENDING_REPORT = msg
            print(f"!! [Cathy] {query_date} 報告已存入緩存。")
        else:
            # 這裡需要傳入 bot 物件，稍後在 handler 中處理
            return msg
    except Exception as e:
        print(f"優化器運行失敗: {e}")
    return None

async def auto_daily_review_job(context: ContextTypes.DEFAULT_TYPE):
    """Job Queue 專用的每日結算任務插件"""
    await run_optimizer_task(is_auto=True)

def add_to_history(role, text, message_id=None):
    """將訊息加入記憶並限制長度，支援 Message ID 與時間戳記"""
    global global_chat_history
    # 使用台北時間
    now_str = datetime.datetime.now(TZ).strftime("%H:%M")
    entry = {
        "role": role, 
        "text": text, 
        "time": now_str
    }
    if message_id:
        entry["msg_id"] = message_id
        
    global_chat_history.append(entry)
    # 限制歷史長度為 40 筆，避免對 AI 造成太大負擔
    if len(global_chat_history) > 40:
        global_chat_history = global_chat_history[-40:]
    save_memory(global_chat_history)

async def handle_memo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if str(update.effective_chat.id) != USER_CHAT_ID: return
    text = " ".join(context.args) if context.args else ""
    if not text:
        await update.message.reply_text("⚠️ 請在指令後面加上文字，例如: /memo 把每分鐘爬蟲改成半分鐘")
        return
        
    with codecs.open("optimizations.md", "a", "utf-8") as f:
        f.write(f"- [ ] {text}\n")
        
    await update.message.reply_text(f"📝 收到！已將此靈感記錄到您的『優化工單 (optimizations.md)』中：\n{text}")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    if chat_id != USER_CHAT_ID:
        await update.message.reply_text("抱歉，這是一個私人助理機器人。")
        return
        
    await update.message.reply_text("你好，老闆！情報雷達已在背景運作，我的量化大腦也已連接完編畢。\n"
                                    "您可以隨時跟我討論盤勢、個股，或是我會每 5 分鐘為您主動掃描一次關鍵新聞！\n\n"
                                    "直接打字就可以跟我聊天，如果要清空對話記憶可以用 /clear 指令。")

async def clear_memory(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if str(update.effective_chat.id) != USER_CHAT_ID: return
    global global_chat_history, LAST_IMAGE_META
    global_chat_history = []
    LAST_IMAGE_META = {"prompt": None, "b64": None}
    save_memory(global_chat_history)
    await update.message.reply_text("✅ 已清空交易談判與策略記憶，我們重新開始吧！")

async def force_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    if chat_id != USER_CHAT_ID:
        return
        
    await update.message.reply_text("正在手動掃描最新情報...")
    await check_news(context)
    await update.message.reply_text("掃描完畢。如果在上方沒有新增訊息，表示目前無最新未讀新聞。")

async def check_news(context: ContextTypes.DEFAULT_TYPE):
    if not USER_CHAT_ID:
        return
        
    # 異步呼叫裝甲爬蟲
    updates = await get_all_new_updates()
    for item in updates:
        title = item['title'].replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
        link = item['link']
        source = item['source']
        published = item['published']
        
        # 使用 HTML 格式踭出可點擊連結
        if link and link.startswith('http'):
            text = f"🚨 <b>{source}</b>\n"
            text += f"📰 <a href='{link}'>{title}</a>\n"
            text += f"🕒 {published}"
        else:
            text = f"🚨 <b>{source}</b>\n"
            text += f"📰 {title}\n"
            text += f"🕒 {published}"
        
        # 2. 判定是否有即時市場異動
        anomalies = check_price_anomaly()
        market_moving = len(anomalies) > 0
        
        try:
            is_night = is_night_mode()
            is_awake = IS_USER_AWAKE
            surge_keywords = ["爆量", "緊急", "大跌", "大漲", "劇烈", "崩跌", "飆漲", "斷裂", "重案", "利息", "戰爭", "突發", "襲擊", "川普", "Trump", "白宮", "White House"]
            is_surge = any(kw in title for kw in surge_keywords)
            fresh = is_fresh_news(published)

            # 🌙 判定是否推播：
            # 情況 A：平日白天的正常推播
            # 情況 B：半夜但老闆「醒著」，維持推播
            # 情況 C：半夜且老闆「睡了」，則必須是重大新鮮新聞才推播
            should_push = (not is_night) or is_awake or (is_surge and fresh and market_moving)

            if not should_push:
                if is_night and is_surge:
                    print(f"[靜音監控] 發現重大消息但在過濾器內: {title} (Fresh:{fresh}, Move:{market_moving})")
                continue

            # --- 🚀 下達推播指令 (此處保證 should_push 為 True) ---
            if is_night and not is_awake and is_surge and fresh and market_moving:
                # 🚨 深夜連環警報模式 (奪命連環 Call)
                print(f"[深夜警報] 重大新鮮新聞 + 市場確認！啟動警報: {title}")
                global IS_ALARM_ACTIVE, ALARM_TEXT
                IS_ALARM_ACTIVE = True
                link_str = f"\n🔗 連結: {item['link']}" if item.get('link') else ""
                # 🔹 使用 HTML 轉義標題，防範語法報錯
                safe_title = escape_html(title)
                ALARM_TEXT = f"🚨🚨🚨 <b>老闆！大行情確認！新鮮強文 + 市場異動！</b> 🚨🚨🚨\n\n【{source}】{safe_title}\n{link_str}\n\n💡 市場動態：{escape_html(anomalies[0]) if anomalies else '價格已出現閃動'}\n\n（輸入「我醒了」以解除）"
                sent_msg = await context.bot.send_message(chat_id=USER_CHAT_ID, text=ALARM_TEXT, parse_mode='HTML')
                add_to_history("model", ALARM_TEXT, message_id=sent_msg.message_id)
            else:
                # 📢 一般情報推播 (白天、老闆醒著、或普通重大訊息)
                sent_msg = await context.bot.send_message(chat_id=USER_CHAT_ID, text=text, parse_mode='HTML')
                add_to_history("model", text, message_id=sent_msg.message_id)
            await asyncio.sleep(1)
        except Exception as e:
            print(f"推播失敗: {e}")

    # 2. 偵測價格異常
    try:
        anomalies = check_price_anomaly()
        for anomaly in anomalies:
            await context.bot.send_message(chat_id=USER_CHAT_ID, text=anomaly, parse_mode='HTML')
            add_to_history("system", f"【價格異動】{anomaly}")
            # 這裡暫不觸發深夜連環警報，僅作為即時提醒
    except Exception as e:
        print(f"價格異常檢查失敗: {e}")

async def handle_user_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    user_text = update.message.text if update.message.text else "[影像/附件]"
    print(f"!! [偵測訊息] 來自 ID: {chat_id} | 內容: {user_text[:20]}...")
    
    if chat_id != USER_CHAT_ID:
        print(f"!! [拒絕訪問] 此 ID ({chat_id}) 不符合老闆的 ID ({USER_CHAT_ID})。")
        return
        
    global PENDING_REPORT
    # --- 🔹 睡眠報告喚醒遞送 ---
    now = datetime.datetime.now(TZ)
    # 如果有緩存報告，且現在是起床時間 (07:30 後)
    if PENDING_REPORT and (now.hour >= 7 and now.minute >= 30 or now.hour > 7):
        await update.message.reply_text(PENDING_REPORT, parse_mode='Markdown')
        PENDING_REPORT = None # 推送完畢即清空
        print("[系統日誌] 偵測到老闆起床，推播昨日優化報告。")

    user_text = update.message.text if update.message.text else ""
    
    # --- 新增：Telegram 回覆功能支援 ---
    if update.message.reply_to_message:
        replied_msg = update.message.reply_to_message
        replied_text = replied_msg.text if replied_msg.text else "[影像/附件訊息]"
        replied_sender = "Cathy" if replied_msg.from_user.is_bot else "老闆"
        # 將回覆內容注入為上下文，幫助 AI 連結對話
        user_text = f"【回覆了 {replied_sender} 的訊息】：\n「{replied_text}」\n\n【我的回應】：\n{user_text}"
        print(f"[系統日誌] 偵測到回覆動作，上下文已注入。")
    
    # 1. 捷運 A7 快捷查詢：台北a7 (僅限普通車，過濾直達車)
    # Heath 數據修正：18:53 為 A1 普通車發車時刻。推算間隔約 15 分。
    if any(k in user_text for k in ["台北a7", "台北 a7", "機捷a7"]):
        now = datetime.datetime.now(TZ)
        base_mins = [8, 23, 38, 53] 
        curr_h, curr_m = now.hour, now.minute
        
        upcoming = []
        for h in [curr_h, curr_h + 1]:
            for m in base_mins:
                if h == curr_h and m < curr_m: continue
                upcoming.append((h, m))
                if len(upcoming) >= 3: break
            if len(upcoming) >= 3: break
            
        if upcoming:
            resp = "<b>🚉 台北車站 (A1) 往 A7 體育大學站 (普通車時刻)</b>\n\n"
            for i, (h, m) in enumerate(upcoming):
                t_str = f"{h:02d}:{m:02d}"
                diff = (h - curr_h) * 60 + (m - curr_m)
                prefix = "➡️ 下一班" if i == 0 else f"次一班 ({i+1})"
                resp += f"• {prefix}: <b>{t_str}</b> (約 {diff} 分鐘後)\n"
            resp += "\n⚠️ <i>備註：直達車不停靠 A7。請以現場即時顯示之時刻為準。</i>"
            await update.message.reply_text(resp, parse_mode='HTML')
            return
    
    system_notes = get_system_context()
    
    # --- 🔹 實時情報注入 --- 
    # 讓凱西在回話前，先看看最近 2 小時有沒有相關大新聞
    recent_news_context = ""
    try:
        from modules.info_scraper import fetch_news_force
        # 預設抓取核心關鍵字，確保凱西「活在當下」
        recent_market_intel = fetch_news_force("美股 OR 原油 OR 比特幣 OR 白宮 OR 軍事", max_results=5)
        if recent_market_intel:
            recent_news_context = "【最新情報快報 (最近 2 小時內)】:\n"
            for a in recent_market_intel:
                recent_news_context += f"• {a['title']} ({a['published']})\n"
    except:
        pass

    try:
        # 發送輸入中狀態
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='typing')
        
        global global_chat_history, LAST_IMAGE_META
        image_b64 = None
        image_mime = "image/jpeg"  # Telegram 壓縮照片預設為 JPEG
        
        if update.message.photo:
            # 下載老闆傳的照片 (取解析度最大的一張)
            photo_file = await update.message.photo[-1].get_file()
            file_bytearray = await photo_file.download_as_bytearray()
            image_b64 = base64.b64encode(file_bytearray).decode('utf-8')
            user_text = update.message.caption if update.message.caption else "請以量化分析師的專業視角，用三刀流(小藍/小綠/小橘)精簡分析這張 K 線圖的走勢。"
        else:
            user_text = update.message.text
            if not user_text:
                return # 避免空訊息
            
            # --- 老闆醒態捕捉邏輯 ---
            global IS_USER_AWAKE
            IS_USER_AWAKE = True
            # 注意：這裡我們先不急著 add_to_history，統一在後面發送後再存入真實內容 (含 ID)
            
            sleep_keywords = ["我睡了", "晚安", "去睡了", "我要休息了", "凱西晚安", "洗洗睡"]
            if any(skw in user_text for skw in sleep_keywords):
                IS_USER_AWAKE = False
                await update.message.reply_text("🌙 **收到！老闆晚安。**\n我已切換為「深夜監控模式」。若無重大突發新聞或價格暴動，我不會再吵您，請安心休息。")
                return

            # --- 緊急警報解除邏輯 (最優先) ---
            global IS_ALARM_ACTIVE
            if IS_ALARM_ACTIVE:
                awake_keywords = ["我醒了", "了解", "醒了", "關閉", "停", "住手"]
                if any(kw in user_text for kw in awake_keywords):
                    IS_ALARM_ACTIVE = False
                    await update.message.reply_text("✅ **警報已解除**。老闆，我會恢復正常監控模式。")
                    print(f"[系統日誌] 老闆已醒，解除深夜緊急警報。")
                    return 

            # --- 自動繪圖與量化分析邏輯 (通用：BTC, NQ, 原油, 黃金) ---
            keywords_map = {
                "比特幣": "BTC", "BTC": "BTC",
                "小那": "NQ", "NQ": "NQ",
                "原油": "原油", "OIL": "原油", "CL=F": "原油",
                "黃金": "黃金", "GOLD": "黃金", "GC=F": "黃金"
            }
            
            target_symbol = None
            for kw, sym in keywords_map.items():
                if kw in user_text:
                    target_symbol = sym
                    break
            
            if target_symbol:
                await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='upload_photo')
                status_msg = await update.message.reply_text(f"⏳ 正在校準 {target_symbol} 即時數據並繪製三刀流分析圖...")
                
                from modules.market_chart import generate_market_chart
                chart_path, ta_data = generate_market_chart(target_symbol)
                
                if chart_path and os.path.exists(chart_path):
                    with open(chart_path, 'rb') as photo:
                        # 將技術指標數據注入給 AI，明確標註商品名稱
                        rich_prompt = f"【即時量化數據分析請求】\n"
                        rich_prompt += f"分析商品: {target_symbol}\n"
                        rich_prompt += f"用戶詢問: {user_text}\n"
                        rich_prompt += f"目前價格: {ta_data['current_price']}\n"
                        rich_prompt += f"三刀流位階: 小藍({ta_data['sma20']}), 小綠({ta_data['sma60']}), 小橘({ta_data['sma240']})\n"
                        rich_prompt += f"斜率與站上情況: 小藍({ta_data['slope_20']}, {'已站上' if ta_data['is_above_blue'] else '未站上'}), "
                        rich_prompt += f"小綠({ta_data['slope_60']}, {'已站上' if ta_data['is_above_green'] else '未站上'}), "
                        rich_prompt += f"小橘({ta_data['slope_240']}, {'已站上' if ta_data['is_above_orange'] else '未站上'})\n"
                        rich_prompt += f"【即時情報參考】:\n{recent_news_context}\n"
                        rich_prompt += "【指令】: 請根據量化數據與最新情報進行核心分析..." # 簡化
                        
                        ai_reply = analyze_user_input(rich_prompt, global_chat_history, image_b64, "image/png", system_notes=system_notes)
                        
                        photo.seek(0)
                        await update.message.reply_photo(
                            photo=photo,
                            caption=f"🧠 **{target_symbol} 即時量化分析報告**\n\n{ai_reply}",
                            parse_mode='HTML'
                        )
                        await status_msg.delete()
                        try: os.remove(chart_path)
                        except: pass
                        # 同步注入記憶
                        add_to_history("model", f"【{target_symbol}分析報告】{ai_reply}")
                        return
                else:
                    await status_msg.edit_text(f"⚠️ 繪圖引擎啟動失敗: {ta_data}")
                    return

            # [影像微調核心]：影像微調邏輯
            
        # 🔹 [日曆數據注入]：如果老闆提到「行程、日曆、安排、事、忙、meeting、schedule」，主動抓取數據
        calendar_context = ""
        cal_keywords = ["行程", "日曆", "日曆", "安排", "事", "忙", "meeting", "schedule", "活動", "計畫"]
        if any(kw in user_text.lower() for kw in cal_keywords):
            from modules.google_calendar import list_upcoming_events, format_event_reminder
            events = list_upcoming_events(max_results=8)
            if events:
                calendar_context = "【老闆即將到來的 Google 日曆行程】:\n"
                for event in events:
                    calendar_context += format_event_reminder(event) + "\n"
            else:
                calendar_context = "【日曆狀態】: 目前 24 小時內沒有任何行程安排。"

        # 呼叫 Gemini (附帶照片與實時情報)
        full_text = f"{user_text}\n\n{recent_news_context}\n\n{calendar_context}"
        reply_text = analyze_user_input(full_text, global_chat_history, image_b64, image_mime, system_notes=system_notes)
        
        if not reply_text:
            await update.message.reply_text("⚠️ Cathy 思考中斷了，請再說一次？")
            return

        # 🔹 [標籤預處理]：在發送前先解析並移除所有控制標籤
        import re
        
        # 1. 解析[REPLY_TO]: 用於 Telegram 跳轉回覆
        reply_target = None
        match = re.search(r"\[REPLY_TO:\s*(\d+)\]", reply_text)
        if match:
            reply_target = int(match.group(1))
            reply_text = re.sub(r"\[REPLY_TO:\s*(\d+)\]", "", reply_text).strip()

        # 2. 解析[SAVE_RULE]: 用於自主學習
        rule_match = re.search(r'\[SAVE_RULE\s?:\s?([^\]]+)\]', reply_text, re.IGNORECASE)
        if rule_match:
            new_rule = rule_match.group(1).strip()
            print(f"[學習日誌] Cathy 學會了新規則: {new_rule}")
            try:
                with open("trading_rules.md", "a", encoding="utf-8") as f:
                    f.write(f"- {new_rule} (學習於 {datetime.datetime.now(TZ).strftime('%Y-%m-%d %H:%M')})\n")
            except Exception as e:
                print(f"寫入守則失敗: {e}")
            reply_text = re.sub(r'\[SAVE_RULE\s?:\s?[^\]]+\]', '', reply_text, flags=re.IGNORECASE).strip()

        # 3. 解析[DRAW]: 用於圖片生成
        prompt_to_draw = None
        draw_match = re.search(r'\[DRAW\s?:\s?([^\]]+)\]', reply_text, re.IGNORECASE)
        if draw_match:
            prompt_to_draw = draw_match.group(1).strip()
            print(f"[系統日誌] 偵到繪圖請求: {prompt_to_draw}")
            reply_text = re.sub(r'\[DRAW\s?:\s?[^\]]+\]', '', reply_text, flags=re.IGNORECASE).strip()

        # 🔹 [安全分段發送]：解決 Telegram 4096 字元限制
        safe_reply_text = escape_html(reply_text)
        MAX_LEN = 4000
        text_chunks = [safe_reply_text[i:i+MAX_LEN] for i in range(0, len(safe_reply_text), MAX_LEN)]
        
        try:
            # 優先嘗試回標第一段
            sent_msg = await update.message.reply_text(text_chunks[0], parse_mode='HTML', reply_to_message_id=reply_target)
            # 若有後續分段則依序發送
            for chunk in text_chunks[1:]:
                await update.message.reply_text(chunk, parse_mode='HTML')
        except Exception as reply_err:
            print(f"[警告] 發送失敗 ({reply_err})，嘗試普通模式回覆。")
            sent_msg = await update.message.reply_text(text_chunks[0], parse_mode='HTML')
            for chunk in text_chunks[1:]:
                await update.message.reply_text(chunk, parse_mode='HTML')
            
        # 🔹 [記憶同步]：記錄完整對話內容 (包含 ID 與時間)
        memo_user = user_text + " (附帶影像分析)" if image_b64 else user_text
        add_to_history("user", memo_user, message_id=update.message.message_id)
        add_to_history("model", reply_text, message_id=sent_msg.message_id)
        
        # 注意：add_to_history 與發送動作已在上方處理，此處僅保留繪圖標籤處理後的後續背景動作。

        # 執行繪圖動作 (如果有標籤)
        if prompt_to_draw:
            try:
                await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='upload_photo')
                import urllib.parse
                import requests 
                
                # 使用最新穩定接口與 FLUX 模型 (極致寫實)
                refined_prompt = f"{prompt_to_draw}, 8k, photorealistic, natural skin texture, masterpiece, sharp focus"
                safe_prompt = urllib.parse.quote(refined_prompt[:450]) 
                seed = int(time.time()) % 1000000
                image_url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1024&height=1024&seed={seed}&nologo=true&enhance=true&model=flux"
                
                await asyncio.sleep(1)
                await update.message.reply_photo(photo=image_url, caption=f"🎨 Cathy 視覺進化 (FLUX 引擎)\n✨ 核心描述：{prompt_to_draw[:100]}...")

                # --- 保存快取 ---
                try:
                    img_response = requests.get(image_url, timeout=15)
                    if img_response.status_code == 200:
                        LAST_IMAGE_META["prompt"] = prompt_to_draw
                        LAST_IMAGE_META["b64"] = base64.b64encode(img_response.content).decode('utf-8')
                        print(f"[系統日誌] 影像快取完成。")
                except:
                    pass

            except Exception as e_draw:
                await update.message.reply_text(f"⚠️ 繪圖失敗: {str(e_draw)}")

    except Exception as e_global:
        import traceback
        err_msg = traceback.format_exc()
        with open("global_error.log", "w", encoding="utf-8") as f:
            f.write(err_msg)
        print(f"[Fatal Error] {e_global}")
        await update.message.reply_text(f"⚠️ **Cathy 神經系統發生異常**: 請老闆告訴我冒號後面是什麼 -> {str(e_global)}")

async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """清除 AI 的對話記憶"""
    global global_chat_history
    global_chat_history = []
    # 同步更新 chat_memory.json
    save_memory([])
    print("[系統日誌] 老闆下令清除記憶，Cathy 已重置狀態。")
    await update.message.reply_text("🧹 **記憶已清空**。老闆，我現在是全新的狀態，隨時待命！")

async def draw_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """手動繪圖指令 /draw [描述]"""
    if str(update.effective_chat.id) != USER_CHAT_ID:
        return
        
    user_prompt = " ".join(context.args) if context.args else ""
    if not user_prompt:
        await update.message.reply_text("⚠️ 請提供繪圖描述，例如：/draw 一位穿著西裝的職場女性在看股票圖表")
        return
        
    await update.message.reply_text(f"🎨 正在為您創作「{user_prompt}」，請稍候...")
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='upload_photo')
    
    try:
        import urllib.parse
        import time
        # 同樣升級為 FLUX 引擎
        refined_prompt = f"{user_prompt}, 8k, photorealistic, natural skin texture, masterpiece, sharp focus"
        safe_prompt = urllib.parse.quote(refined_prompt[:450])
        image_url = f"https://image.pollinations.ai/prompt/{safe_prompt}?width=1024&height=1024&seed={int(time.time())}&nologo=true&enhance=true&model=flux"
        
        await asyncio.sleep(1)
        await update.message.reply_photo(photo=image_url, caption=f"🎨 繪製完成 (FLUX 引擎)：{user_prompt}")
    except Exception as e:
        await update.message.reply_text(f"⚠️ 繪圖發生錯誤：{str(e)}")

async def news_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """主動搜尋最新財經新聞並用 AI 分析市場影響"""
    if str(update.effective_chat.id) != USER_CHAT_ID:
        return

    query = " ".join(context.args) if context.args else "川普 OR Trump OR 伊朗 OR Iran OR 石油 OR 黃金 OR 美股"
    
    await update.message.reply_text(f"🔍 正在搜尋「{query}」的最新新聞並分析市場影響，請稍候...")
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='typing')
    
    articles = fetch_news_force(query, max_results=12)
    report = summarize_market_news(query, articles, system_notes=get_system_context())
    
    links_html = ""
    for i, a in enumerate(articles[:8]):
        t = a['title'].replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
        l = a.get('link', '')
        if l and l.startswith('http'):
            links_html += f"{i+1}. <a href='{l}'>{t}</a>\n"
        else:
            links_html += f"{i+1}. {t}\n"
    
    await update.message.reply_text(
        f"<b>📊 即時情報分析報告</b>\n<i>搜尋主題: {query}</i>\n\n{report}",
        parse_mode='HTML'
    )
    if links_html:
        await update.message.reply_text(
            f"<b>🔗 參考新聞連結</b>\n{links_html}",
            parse_mode='HTML'
        )

async def hourly_report(context: ContextTypes.DEFAULT_TYPE):
    """每小時自動發送一次市場情報彙整報告"""
    if not USER_CHAT_ID:
        return
    query = "川普 OR Trump OR 伊朗 OR Iran OR 石油 OR 原油 OR 黃金 OR Gold OR 美股 when:2h"
    articles = fetch_news_force(query, max_results=12)
    
    # 判斷是否無新聞並插入行情報價
    if not articles:
        from modules.info_scraper import get_market_price
        import datetime
        now = datetime.datetime.now(TZ)
        is_weekend = now.weekday() >= 5
        
        if is_weekend:
            price_btc = get_market_price("BTC-USD")
            if price_btc:
                articles = [{
                    'title': f"【行情播報】目前 比特幣(BTC) 價格來到 {price_btc}。請以量化助手的身分簡短評論目前位階。風格請參考：『這個小時K可能會在收K時跌破小綠，延續空方走勢，要注意』。",
                    'source': '即時報價系統',
                    'published': now.strftime("%H:%M")
                }]
        else:
            price_nq = get_market_price("NQ=F")
            price_tw = get_market_price("^TWII") # 使用台股加權指數作為台指期參考
            price_text = ""
            if price_nq: price_text += f"小那(NQ期貨) 來到 {price_nq}。 "
            if price_tw: price_text += f"台股加權(台指參考) 來到 {price_tw}。 "
            
            if price_text:
                articles = [{
                    'title': f"【行情播報】目前 {price_text}請以量化助手的身分合併評論目前位階。風格請參考：『這個小時K可能會在收K時跌破小綠，延續空方走勢，要注意』。",
                    'source': '即時報價系統',
                    'published': now.strftime("%H:%M")
                }]
            
    report = summarize_market_news(query, articles, system_notes=get_system_context())
    import datetime
    now_str = datetime.datetime.now(TZ).strftime("%H:%M")
    
    links_html = ""
    for i, a in enumerate(articles[:6]):
        t = a['title'].replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
        l = a.get('link', '')
        if l and l.startswith('http'):
            links_html += f"{i+1}. <a href='{l}'>{t}</a>\n"
        else:
            links_html += f"{i+1}. {t}\n"
            
    try:
        msg_text = f"<b>🕒 {now_str} 市場報告</b>\n\n{report}"
        if links_html:
            msg_text += f"\n\n<b>🔗 參考連結</b>\n{links_html}"
            
        await context.bot.send_message(
            chat_id=USER_CHAT_ID,
            text=msg_text,
            parse_mode='HTML'
        )
        # 同步注入記憶
        add_to_history("model", f"【整點市場報告】{report}")
    except Exception as e:
        print(f"整點報告發送失敗: {e}")
        sys.stdout.flush()

async def get_weather_info(location: str):
    """取得特定地點的天氣概要與 12 小時趨勢"""
    try:
        # 使用 wttr.in 獲取極簡天氣 (JSON 格式太肥，這裡用簡單的文字格式)
        url = f"https://wttr.in/{location}?format=%C+%t+%p+%w&lang=zh-tw"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            return response.text.strip()
    except Exception as e:
            print(f"氣象抓取錯誤 ({location}): {e}")
    return "無法存取目前氣象數據"

async def morning_briefing(context: ContextTypes.DEFAULT_TYPE):
    """早上 07:30 雙軌簡報：氣象與市場分開發送"""
    if not USER_CHAT_ID:
        return
    
    now_str = datetime.datetime.now(TZ).strftime("%Y/%m/%d %H:%M")
    
    # 1. 氣象週報軌道 (台北與龜山)
    w_taipei = await get_weather_info("Taipei")
    w_guishan = await get_weather_info("Guishan")
    
    weather_text = (
        f"<b>🌧️ 晨間氣象偵測報告 ({now_str})</b>\n\n"
        f"📍 <b>台北市</b>: {w_taipei}\n"
        f"📍 <b>龜山區</b>: {w_guishan}\n\n"
        f"📋 <b>未來 12 小時趨勢</b>: 預計氣溫穩定，請留意早晚溫差。\n"
        f"<i>(凱西提醒：數據僅供參考，出門請觀察窗外雲層)</i>"
    )
    
    try:
        await context.bot.send_message(chat_id=USER_CHAT_ID, text=weather_text, parse_mode='HTML')
    except Exception as e:
        print(f"氣象簡報發送失敗: {e}")

    # 2. 市場情報軌道
    query = "川普 OR Trump OR 伊朗 OR Iran OR 石油 OR 黃金 OR 美股"
    articles = fetch_news_force(query, max_results=20)
    
    from modules.ai_analyzer import summarize_market_news
    report = summarize_market_news(f"{query} (隔夜 8 小時彙整)", articles, system_notes=get_system_context())
    
    links_html = ""
    for i, a in enumerate(articles[:8]):
        t = a['title'].replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
        l = a.get('link', '')
        if l and l.startswith('http'):
            links_html += f"{i+1}. <a href='{l}'>{t}</a>\n"
        else:
            links_html += f"{i+1}. {t}\n"

    market_text = (
        f"<b>📊 市場晨報 (深夜 8 小時彙整)</b>\n\n"
        f"{report}\n\n"
        f"<b>🔗 重要新聞回顧</b>\n{links_html}"
    )
    
    try:
        await context.bot.send_message(chat_id=USER_CHAT_ID, text=market_text, parse_mode='HTML')
        add_to_history("model", f"【市場晨報】{report}")
    except Exception as e:
        print(f"市場簡報發送失敗: {e}")

async def night_summary_report(context: ContextTypes.DEFAULT_TYPE):
    """晚上 23:30 發送睡前總結 (15:30 - 23:30)"""
    if not USER_CHAT_ID: return
    query = "川普 OR Trump OR 伊朗 OR Iran OR 石油 OR 原油 OR 黃金 OR 美股 when:8h"
    articles = fetch_news_force(query, max_results=20)
    
    from modules.ai_analyzer import summarize_market_news
    report = summarize_market_news("睡前極簡彙整 (15:30 - 23:30)", articles, system_notes=get_system_context())
    
    links_html = ""
    for i, a in enumerate(articles[:6]):
        t = a['title'].replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
        l = a.get('link', '')
        if l and l.startswith('http'):
            links_html += f"{i+1}. <a href='{l}'>{t}</a>\n"
        else:
            links_html += f"{i+1}. {t}\n"
            
    now_str = datetime.datetime.now(TZ).strftime("%m/%d %H:%M")
    text = f"<b>🌙 睡前市場精華彙整 ({now_str})</b>\n\n{report}"
    if links_html:
        text += f"\n\n<b>🔗 重要連結</b>\n{links_html}"
    
    try:
        await context.bot.send_message(chat_id=USER_CHAT_ID, text=text, parse_mode='HTML')
        add_to_history("model", f"【睡前彙整】{report}")
    except Exception as e:
        print(f"睡前報告發送失敗: {e}")
async def review_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """手動啟動本日新聞爆量核對"""
    if str(update.effective_chat.id) != USER_CHAT_ID: return
    query_date = context.args[0] if context.args else datetime.datetime.now(TZ).strftime('%Y-%m-%d')
    await update.message.reply_text(f"🔍 收到！凱西正在核對 {query_date} 日誌紀錄...")
    res = await run_optimizer_task(query_date, is_auto=False)
    if res:
        await update.message.reply_text(res, parse_mode='Markdown')

async def emergency_alert_loop(context: ContextTypes.DEFAULT_TYPE):
    """緊急呼叫任務：每 10 秒檢查一次是否需要『奪命連環 Call』"""
    global IS_ALARM_ACTIVE, ALARM_TEXT
    if IS_ALARM_ACTIVE and ALARM_TEXT:
        try:
            await context.bot.send_message(chat_id=USER_CHAT_ID, text=ALARM_TEXT, parse_mode='HTML')
            print(f"[系統日誌] 通過連環警報發送緊急訊息...")
        except Exception as e:
            print(f"警報發送失敗: {e}")

if __name__ == '__main__':
    # 1. 獨佔檢查
    check_singleton()
    
    if not TOKEN or not USER_CHAT_ID:
        print("ERROR: Missing TOKEN or USER_CHAT_ID.")
        sys.stdout.flush()
        exit(1)
        
    print(f"[Startup] Initializing Cathy v3.3...")
    sys.stdout.flush()
    
    # 2. 構建應用程式
    app = ApplicationBuilder().token(TOKEN).build()
    
    # --- 註冊背景排程 ---
    # 自動巡邏：川普發表會期間調快為每 60 秒一次
    app.job_queue.run_repeating(check_news, interval=60, first=15)
    # 緊急警報器：每 10 秒
    app.job_queue.run_repeating(emergency_alert_loop, interval=10, first=10)
    
    # 定期報告 (白天整點)
    now = datetime.datetime.now(TZ)
    delay = (50 - now.minute) * 60 - now.second if now.minute < 50 else (110 - now.minute) * 60 - now.second

    def is_day_report_time():
        now_h = datetime.datetime.now(TZ).hour
        return 10 <= now_h <= 22

    async def day_hourly_report(context):
        if is_day_report_time():
            await hourly_report(context)
    app.job_queue.run_repeating(day_hourly_report, interval=3600, first=max(1, delay))
    
    # 睡前與晨間特輯
    app.job_queue.run_daily(night_summary_report, time=datetime.time(23, 30, tzinfo=TZ))
    app.job_queue.run_daily(morning_briefing, time=datetime.time(7, 30, tzinfo=TZ))
    # 🔹 05:05 收盤優化自動排程 (正式整併進 Job Queue)
    app.job_queue.run_daily(auto_daily_review_job, time=datetime.time(5, 5, tzinfo=TZ))
    
    # --- 🔎 Google 日曆提醒 ---
    # 每 30 分鐘掃描一次接下來 24 小時的行程，並對即將到來的行程發送提醒
    # 這裡我們使用一個簡單的邏輯：如果行程在未來 30 分鐘內開始，且未曾發過提醒，則發送之。
    # (為了簡單起見，我們先實作手動查詢指令與定時主動通報清單)
    async def calendar_daily_job(context):
        events = list_upcoming_events(max_results=5)
        if events:
            msg = "🕒 **[凱西行程管家] 今日後續行程預覽**\n\n"
            for event in events:
                msg += format_event_reminder(event) + "\n\n"
            msg += "老闆加油！我會一直在旁邊陪著您喔 😊"
            await context.bot.send_message(chat_id=USER_CHAT_ID, text=msg, parse_mode='HTML')
            
    # 每天早上 08:00 提供今日行程清單
    app.job_queue.run_daily(calendar_daily_job, time=datetime.time(8, 0, tzinfo=TZ))
    
    # --- 註冊指令與處理器 ---
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('check', force_check))
    app.add_handler(CommandHandler('memo', handle_memo))
    app.add_handler(CommandHandler('news', news_search))
    app.add_handler(CommandHandler("draw", draw_command))
    app.add_handler(CommandHandler("clear", clear_command))
    app.add_handler(CommandHandler("review", review_command))
    
    async def calendar_command(update, context):
        """手動查詢日曆"""
        if str(update.effective_chat.id) != USER_CHAT_ID: return
        await update.message.reply_text("🔎 正在連線您的 Google 日曆...")
        events = list_upcoming_events(max_results=10)
        if not events:
            await update.message.reply_text("📅 目前 24 小時內沒有安排任何行程喔！")
            return
        
        msg = "🗓️ **凱西為您整理的近期行程：**\n\n"
        for event in events:
            msg += format_event_reminder(event) + "\n\n"
        await update.message.reply_text(msg, parse_mode='HTML')
        
    app.add_handler(CommandHandler("calendar", calendar_command))
    
    # 核心訊息攔截器
    app.add_handler(MessageHandler((filters.TEXT | filters.PHOTO) & (~filters.COMMAND), handle_user_text))
    
    print("--- Cathy Trading Assistant is now CONNECTED ---")
    sys.stdout.flush()
    
    # 3. 啟動引擎
    try:
        print(f"!! [Success] Cathy {os.getpid()} is now monitoring Nasdaq & News...")
        app.run_polling(drop_pending_updates=True) 
    except Exception as e:
        print(f"\n[Fatal] Cathy Engine failed: {e}")
        sys.stdout.flush()
