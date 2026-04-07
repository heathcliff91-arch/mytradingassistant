import os
import datetime
import pickle
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

# 授權範圍：僅讀取日曆
SCOPES = ['https://www.googleapis.com/auth/calendar.readonly']

CREDENTIALS_FILE = 'credentials.json'
TOKEN_FILE = 'token.json'

def get_calendar_service():
    """取得 Google Calendar API 服務物件"""
    creds = None
    # token.json 儲存使用者的存取與刷新令牌
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    
    # 如果沒有憑證或憑證失效，則進行登入
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                raise FileNotFoundError(f"找不到 {CREDENTIALS_FILE}，請老闆先放置 credentials.json。")
            
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            # 使用 open_browser=False 讓網址顯示在控制台中供老闆複製
            creds = flow.run_local_server(port=0, open_browser=False)
        
        # 儲存憑證供下次使用
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds.to_json())

    return build('calendar', 'v3', credentials=creds)

def list_upcoming_events(max_results=10):
    """抓取接下來 24 小時內的行程"""
    try:
        service = get_calendar_service()
        # 'Z' 表示 UTC 時間
        now = datetime.datetime.utcnow().isoformat() + 'Z'
        tomorrow = (datetime.datetime.utcnow() + datetime.timedelta(days=1)).isoformat() + 'Z'
        
        events_result = service.events().list(
            calendarId='primary', 
            timeMin=now,
            timeMax=tomorrow,
            maxResults=max_results, 
            singleEvents=True,
            orderBy='startTime'
        ).execute()
        
        return events_result.get('items', [])
    except Exception as e:
        print(f"抓取日曆失敗: {e}")
        return []

def format_event_reminder(event):
    """將 Google 日曆事件轉為凱西口吻的提醒文字"""
    summary = event.get('summary', '未命名行程')
    start = event.get('start', {}).get('dateTime', event.get('start', {}).get('date'))
    location = event.get('location', '未註明地點')
    
    # 時間處理 (Google 回傳可能是 2026-04-07T10:00:00+08:00)
    try:
        if 'T' in start:
            dt = datetime.datetime.fromisoformat(start)
            time_str = dt.strftime("%H:%M")
        else:
            time_str = "全天"
    except:
        time_str = start

    return f"📍 **{summary}**\n🕒 時間：{time_str}\n🏢 地點：{location}"

if __name__ == '__main__':
    # 測試執行
    print("正在測試 Google 日曆連接...")
    events = list_upcoming_events()
    if not events:
        print("目前沒有即將到來的行程。")
    else:
        for event in events:
            print(format_event_reminder(event))
