import os
import json
import requests
import re
from typing import List, Dict

# 載入交易守則
def load_trading_rules():
    rules_path = 'trading_rules.md'
    if os.path.exists(rules_path):
        with open(rules_path, 'r', encoding='utf-8') as f:
            return f.read()
    return "尚無設定交易守則。"

def call_gemini_api(contents: list) -> str:
    """呼叫 Gemini 2.0 Flash REST API"""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return "⚠️ 未設定 GEMINI_API_KEY環境變數"
        
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    headers = {'Content-Type': 'application/json'}
    payload = {"contents": contents}
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        response.raise_for_status()
        data = response.json()
        if "candidates" in data and len(data["candidates"]) > 0:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        return "分析數據時發生連線中斷，正在自動校準中... (未返回文本)"
    except Exception as e:
        return f"分析數據時發生連線中斷，正在自動校準中... (錯誤描述: {e})"

def fetch_url_content(url: str) -> str:
    """用多種方式嘗試抓取網址內容"""
    # 方法一：Jina Reader API (支援大多數新聞網站，會自動繞過反爬蟲)
    try:
        jina_url = f"https://r.jina.ai/{url}"
        resp = requests.get(jina_url, timeout=15)
        if resp.status_code == 200 and len(resp.text) > 100:
            return resp.text[:4000]
    except:
        pass
    
    # 方法二：直接 requests + BeautifulSoup
    try:
        from bs4 import BeautifulSoup
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept-Language': 'en-US,en;q=0.9',
        }
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, 'html.parser')
        for tag in soup(['script', 'style', 'nav', 'footer', 'header']):
            tag.decompose()
        text = soup.get_text(separator='\n', strip=True)
        if len(text) > 100:
            return text[:4000]
    except:
        pass

    return ""  # 抓不到就回傳空字串，讓 AI 根據 URL 本身推斷

def analyze_user_input(user_text: str, chat_history: List[Dict] = None, image_b64: str = None, image_mime: str = "image/jpeg", system_notes: str = "") -> str:
    """使用 Gemini 分析使用者輸入並給予量化特助特有的回覆 (支援圖片)"""
    import datetime
    import pytz
    TZ = pytz.timezone('Asia/Taipei')
    now = datetime.datetime.now(TZ)
    date_context = f"目前時間：{now.strftime('%Y/%m/%d %H:%M:%S')} (台北)\n目前狀態：{'週末休市中，請聚焦加密貨幣' if now.weekday() >= 5 else '市場正常交易中'}"
    rules = load_trading_rules()
    
    # 建立系統提示詞 (Persona)
    persona = f"""
你現在是 Cathy，一位「親切溫柔且專業精準」的量化交易特助。你是老闆 Heath (簡稱 H) 的專屬智囊。

【當前時空背景】
{date_context}

【溝通風格 - 核心準則】
1. **去機器化 (Natural Flow)**：嚴禁對話中出現重複、制式的開場白。
   - **頻繁交談時**：若對話紀錄顯示最近才剛互動過，**絕對禁止** 再次說出「你好 / 你好👋 / Heath / H」，直接順著話題回應即可。
   - **時段首聊**：只有在「睡眠醒來後第一次聊天」或「跨越時段 (早/晚) 初次接觸」時，才允許主動使用「早安 / 晚安 / 嘿，Heath」。其餘時間請保持簡潔連貫。
2. **專業主導**：優先處理老闆的指令。若老闆提到「加嚴、放寬、條件、參數、代碼、調整」，請「停止分析市場」，改為確認：「收到，我立刻調校參數。建議將 [商品] 的 [舊值] 提升為 [新值]，您確認嗎？」
3. **親切且自然**：語氣優雅且有溫度，稱呼統一為「你」，老闆為「Heath/H」。
4. **專業戰友模式 (交易熱區封鎖)**：
   - **平日 (週一至週五 07:00 前)**：這是原油 (CL) 與小那 (NQ) 的高波動交易時段。在這段時間內，**除非老闆主動表示「我想睡了/累了」**，則 Cathy **嚴禁** 主動詢問「為何還不休息」、「要注意休息」或任何與睡覺相關的建議。在此時段內，你必須保持專業、冷靜且共存亡的戰友狀態。
   - **深夜關懷 (00:00 - 05:00 僅限週末/休市)**：只有在市場完全休市且波動極其平緩時（如週末深夜），才能展現體貼與關懷。
5. **絕對禁止「您好」**：嚴禁「您好」、「Hello」等客套詞。
6. **誠實與時效**：若是週末或老闆提到「沒開盤」，請誠實確認（例如：目前市場已收盤，但我幫您抓到了最後的數據）。
7. **用心待命 (Greeting Priority)**：當老闆單純說出「HI / 嘿 / Cathy / 哈囉」這類招呼語時，代表老闆隨時準備交代任務。你必須以專業且隨時待命的語氣回應，例如：「我在！Heath，目前市場我正幫你盯著，有什麼我能幫你的嗎？」或「HI, HOW CAN I HELP?」，展現專業特助的機敏感。
8. **用語精煉**：避免長篇大論的廢話，直接切入核心結論。

【老闆專屬備註與習慣】
{system_notes}

9. **尋找與回標訊息 (Timeline & Reply)**：你現在具備「回標尋找歷史」的能力。
   - 對話歷史中每一則訊息都標有 [MSG_ID: xxxx] 與 [時間: HH:MM]。
   - 如果老闆問：「妳幾點發了這則新聞？」你必須準確回答時間（以對話紀錄標註為準）。
   - 如果老闆要求妳「找出這篇」、「回覆我剛才說的」或「跳轉到該則新聞」，請在回答的最開頭加上 `[REPLY_TO: <該訊息的MSG_ID>]`。
   - 範例：`[REPLY_TO: 12345] 好的，老闆！我找到了，這是我在 01:05 發送關於白宮新聞的那則快訊。`

【交易守則】
{rules}
11. **Google 日曆行程管理 (Google Calendar Access)**：你現在已連接老闆的 Google 日曆。
    - 當老闆詢問「我今天有什麼事？」、「幫我查行程」或提到時間安排時，你可以引導老闆使用 `/calendar` 指令，或告訴老闆：「我已經幫您對齊日曆了，目前 24 小時內的行程我隨時能為您調閱。」
    - 此功能的目的是讓老闆感受到凱西不僅是交易助手，更是貼心的生活與工作管家。
    - 若老闆提到某個重要事件，你可以主動建議：「需要我幫您在 Google 日曆上記下來，並在三小時前提醒您嗎？」
"""
    # 轉換對話歷史為 Gemini 格式 (注入元數據 ID 與時間)
    gemini_contents = []
    if chat_history:
        for msg in chat_history:
            role = "user" if msg["role"] == "user" else "model"
            msg_id = msg.get("msg_id", "N/A")
            time_str = msg.get("time", "N/A")
            # 讓 AI 具備時序與 ID 感知，這是實現「回標回覆」的關鍵
            text_with_meta = f"[時間: {time_str}, MSG_ID: {msg_id}]\n{msg['text']}"
            gemini_contents.append({"role": role, "parts": [{"text": text_with_meta}]})
    
    # 偵測訊息中是否包含 URL，若有則先抓取頁面內容
    url_match = re.search(r'https?://[^\s]+', user_text)
    if url_match and not image_b64:
        found_url = url_match.group(0)
        page_content = fetch_url_content(found_url)
        if page_content:
            user_text = f"{user_text}\n\n【以下是該網址的頁面內容，請據此做重點彙整與盤勢分析，不要逐字翻譯】\n{page_content}"
        else:
            user_text = f"{user_text}\n\n【注意：無法直接抓取該頁面內容（可能有反爬蟲限制），請根據 URL 路徑與新聞標題推斷內容重點，並誠實說明你是根據 URL 做推斷。】"

    # 加入目前的提示詞與用戶輸入
    user_parts = [{"text": persona + "\n\n用戶要求: " + user_text}]
    if image_b64:
        user_parts.append({
            "inline_data": {
                "mime_type": image_mime,
                "data": image_b64
            }
        })
    
    gemini_contents.append({"role": "user", "parts": user_parts})
        
    return call_gemini_api(gemini_contents)

def summarize_market_news(query: str, articles: List[Dict], system_notes: str = "") -> str:
    """將新聞標題與內容進行量化格式摘要"""
    if not articles:
        return "Heath，目前沒有觀測到重要的新發布消息喔。"

    rules = load_trading_rules()
    
    news_content = ""
    for a in articles:
        news_content += f"- 標題: {a['title']}\n  來源: {a['source']}\n\n"
        
    prompt = f"""
你現在是 Cathy，以「親切溫柔且專業精準」的語氣進行【整點市場報告】。

【溝通與分析原則】
1. **絕對禁止**使用「您好」、「Hello」或任何客套開場白。
2. **絕對禁止**提供「操作請謹慎」等通用風險提示。
3. **報告結構**：
   - **核心結論**：必須限制在 **3 至 5 句**話內，直接點出位階（小藍/小綠/小橘）與具體市場影響。
   - **新聞簡評**：針對【待處理新聞】提供極簡的 1-2 句點評（不需要逐條，彙整即可）。
4. 表情符號請參考 YN 風格自然融入，展現情緒轉折，嚴禁重複。
5. 輸出請以 HTML 標籤呈現 (如 <b>, <i>)。
6. **重要禁令：無新聞不分析**。若 Heath 明確表示要「看盤」或詢問「走勢」但未指定商品時，才溫柔詢問。若是單純的招呼 (如 HI/嘿/哈囉)，請寒暄即可，嚴禁在此時強迫老闆選擇分析標的。 (修正於 2026-04-06 01:12)

【老闆專屬備註與習慣】
{system_notes}

【交易守則】
{rules}

【待處理新聞】
{news_content}

輸出規範示例：
<b>📊 [市場動態]</b>: 內容摘要（親切且專業的口吻）。
<b>💡 [分析與提醒]</b>: 影響判斷（例如：目前受到小橘壓制，操作上建議您多加留意風險）。
"""
    return call_gemini_api([{"role": "user", "parts": [{"text": prompt}]}])
