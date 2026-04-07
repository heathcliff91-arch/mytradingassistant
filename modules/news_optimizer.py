import json
import csv
import os
import datetime
import pytz
from typing import List, Dict

# 設定時區
TZ = pytz.timezone('Asia/Taipei')

def load_tv_logs(filepath: str) -> List[Dict]:
    """讀取 TradingView CSV 日誌並轉換為清單"""
    logs = []
    if not os.path.exists(filepath):
        return logs
    
    with open(filepath, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            # TV 時間格式通常是 2026-04-06T15:35:31Z
            try:
                dt_utc = datetime.datetime.strptime(row['Time'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=pytz.UTC)
                dt_local = dt_utc.astimezone(TZ)
                logs.append({
                    'time': dt_local,
                    'ticker': row['Ticker'],
                    'price': row['Description'], # 假設 Description 裡有 JSON 價格
                    'raw': row
                })
            except Exception as e:
                continue
    return logs

def load_seen_news(filepath: str = "seen_articles.json") -> List[Dict]:
    """讀取已記錄的新聞庫"""
    news_list = []
    if not os.path.exists(filepath):
        return news_list
    
    with open(filepath, 'r', encoding='utf-8') as f:
        data = json.load(f)
        for url, info in data.items():
            # 假設資訊裡有 'time' 欄位
            if 'time' in info:
                dt = datetime.datetime.fromisoformat(info['time']).astimezone(TZ)
                news_list.append({
                    'title': info.get('title', '未知新聞'),
                    'time': dt,
                    'url': url
                })
    return news_list

def run_daily_optimization(log_date_str: str) -> Dict:
    """執行每日收盤優化對比 (log_date_str: YYYY-MM-DD)"""
    log_file = f"C:\\Users\\H\\Claude\\TradingView_Alerts_Log_{log_date_str}.csv"
    logs = load_tv_logs(log_file)
    news = load_seen_news()
    
    hits = []
    noise = []
    window_minutes = 5
    
    for l in logs:
        found_news = False
        for n in news:
            diff = abs((l['time'] - n['time']).total_seconds())
            if diff <= window_minutes * 60:
                hits.append({'log': l, 'news': n})
                found_news = True
                break
        if not found_news:
            noise.append(l)
            
    # 產出 RSN 紀錄文字
    rsn_report = f"## 📅 {log_date_str} 收盤結算報告\n\n"
    if hits:
        rsn_report += "### ✅ 成功捕捉 (新聞爆量)\n"
        for h in hits:
            rsn_report += f"- **{h['log']['time'].strftime('%H:%M:%S')}**: {h['news']['title']} ([Link]({h['news']['url']}))\n"
    else:
        rsn_report += "### ❌ 今日未捕捉到重大新聞爆量\n"
        
    if noise:
        rsn_report += f"\n### ⚠️ 市場雜訊 (無新聞觸發): {len(noise)} 則\n"
        
    # 計算建議參數 (邏輯簡化：如果有雜訊，建議調高倍數)
    suggestion = ""
    if len(noise) > 10:
        suggestion = "📢 今日雜訊過多，建議將 1S RTH 倍數調高 2.0x，或將加速度調高至 5.0x。"
    elif len(noise) > 0:
        suggestion = "📢 今日雜訊尚可，建議將 1S RTH 倍數微調 +1.0x。"
    else:
        suggestion = "📢 今日捕捉完美，建議維持現有參數。"
        
    return {
        "hits_count": len(hits),
        "noise_count": len(noise),
        "rsn_text": rsn_report,
        "suggestion": suggestion
    }

if __name__ == "__main__":
    # 測試運行
    import sys
    date_str = sys.argv[1] if len(sys.argv) > 1 else "2026-04-06"
    result = run_daily_optimization(date_str)
    print(result['rsn_text'])
    print(result['suggestion'])
