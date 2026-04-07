import hashlib
import os
import json
from typing import List, Dict
# 原本的 import 移至內部使用

import feedparser

# 儲存已看過文章的本地 JSON 資料庫
SEEN_ARTICLES_FILE = 'seen_articles.json'

def get_article_id(title: str, link: str = "") -> str:
    """生成唯一且永久固定的文章 ID (MD5)"""
    # 優先對標題進行指紋化，因為 URL 可能變動
    raw = f"{title.strip()}"
    return hashlib.md5(raw.encode('utf-8')).hexdigest()

def load_seen_articles() -> List[str]:
    if os.path.exists(SEEN_ARTICLES_FILE):
        with open(SEEN_ARTICLES_FILE, 'r', encoding='utf-8') as f:
            try:
                data = json.load(f)
                return data if isinstance(data, list) else []
            except:
                return []
    return []

def save_seen_articles(seen_list: List[str]):
    # 自動修剪：只保留最近 1000 則新聞，防止檔案過大
    if len(seen_list) > 1000:
        seen_list = seen_list[-1000:]
        
    with open(SEEN_ARTICLES_FILE, 'w', encoding='utf-8') as f:
        json.dump(seen_list, f, ensure_ascii=False, indent=4)

def fetch_google_news() -> List[Dict]:
    """從 Google 新聞讀取關鍵字（自動推播用）"""
    url = "https://news.google.com/rss/search?q=川普+OR+伊朗+OR+油價&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    feed = feedparser.parse(url)
    
    seen = load_seen_articles()
    new_articles = []
    
    for i, entry in enumerate(feed.entries[:10]):
        # 生成永久 ID
        aid = get_article_id(entry.title, entry.link)
        if aid not in seen:
            seen.append(aid)
            if len(new_articles) < 3:
                new_articles.append({
                    'title': entry.title,
                    'link': entry.link,
                    'published': entry.published if hasattr(entry, 'published') else "無時間",
                    'source': 'Google 新聞'
                })
    
    save_seen_articles(seen)
    return new_articles

def fetch_news_force(query: str = None, max_results: int = 12) -> List[Dict]:
    """強制重抓 Google News，不過濾已讀，直接回傳最新標題（/news指令專用）
    預設搜尋：川普、伊朗、石油、黃金、美股等關鍵主題
    """
    if not query:
        query = "川普 OR Trump OR 伊朗 OR Iran OR 石油 OR 原油 OR 黃金 OR Gold OR 美股"
    
    import urllib.parse
    encoded = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    
    try:
        feed = feedparser.parse(url)
        articles = []
        for entry in feed.entries[:max_results]:
            articles.append({
                'title': entry.title,
                'link': entry.get('link', ''),
                'published': entry.published if hasattr(entry, 'published') else "最新",
                'source': 'Google 新聞 (即時搜尋)'
            })
        return articles
    except Exception as e:
        print(f"fetch_news_force 失敗: {e}")
        return []


def fetch_jin10_futu_rsshub(source_name: str, url_path: str) -> List[Dict]:
    """使用 feedparser 抓取富途牛牛，並篩選出重要新聞"""
    url = f"https://rsshub.app{url_path}"
    new_articles = []
    
    try:
        # 放棄 requests.get，改用 feedparser 抓取 RSSHub
        feed = feedparser.parse(url)
        seen = load_seen_articles()
        is_first_run = len(seen) == 0
        
        # 定義富途新聞的重要關鍵字
        important_keywords = ['重磅', '突發', '爆發', '警告', '重要', '央行', '降息', '升息', 'CPI', '非農', '美聯儲', '戰爭', '襲擊', '暴跌', '大漲', '熔斷', '制裁', '停火']
        
        if feed.entries:
            for i, entry in enumerate(feed.entries[:15]):
                title = entry.title if hasattr(entry, 'title') else ""
                
                # 判斷是否重要
                is_important = any(kw in title for kw in important_keywords)
                
                if not is_important:
                    continue
                    
                aid = get_article_id(title, entry.link)
                if aid not in seen:
                    seen.append(aid)
                    if len(new_articles) < 3:  # 限制單次不要洗版
                        new_articles.append({
                            'title': f"{source_name} 焦點: {title}",
                            'link': entry.link,
                            'published': entry.published if hasattr(entry, 'published') else "最新",
                            'source': source_name
                        })
            save_seen_articles(seen)
    except Exception as e:
        print(f"抓取 {source_name} 失敗: {e}")
        
    return new_articles

import asyncio

async def fetch_jin10_playwright_inner() -> List[Dict]:
    new_articles = []
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("Playwright 未安裝，跳過金十網頁爬取。")
        return []
    
    async with async_playwright() as p:
        # 加入 args 優化啟動速度與記憶體消耗
        browser = await p.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--single-process']
        )
        page = await browser.new_page(user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
        try:
            # 拒絕加載圖片等資源加速
            await page.route("**/*", lambda route: route.continue_() if route.request.resource_type in ["document", "script", "fetch", "xhr"] else route.abort())
            
            await page.goto("https://www.jin10.com/", timeout=15000)
            await page.wait_for_selector('.is-important', timeout=5000)
            
            items = await page.evaluate('''() => {
                const results = [];
                // 只抓取含有 is-important 標籤，或是標題有重要字眼的節點
                const nodes = document.querySelectorAll('.is-important, .flash-top-list__item, .jin-flash-item');
                for (let i = 0; i < Math.min(20, nodes.length); i++) {
                    const node = nodes[i];
                    // 只要有 is-important 必定抓
                    let isImportant = node.classList.contains('is-important');
                    
                    const textContent = node.innerText || "";
                    if (textContent.includes("爆") || textContent.includes("重磅") || textContent.includes("突发")) {
                        isImportant = true;
                    }
                    
                    if (isImportant) {
                        const desc = node.querySelector('.flash-item-desc, .item-right, .flash-top-list__item-content')?.innerText || textContent;
                        const time = node.querySelector('.flash-item-time')?.innerText || "最新";
                        if(desc && desc.length > 5 && results.findIndex(r => r.title === desc) === -1) {
                             results.push({title: desc, time: time});
                        }
                    }
                }
                return results;
            }''')
            
            seen = load_seen_articles()
            is_first_run = len(seen) == 0
            
            for i, data in enumerate(items):
                aid = get_article_id(data['title'], 'https://www.jin10.com')
                if aid not in seen:
                    seen.append(aid)
                    if len(new_articles) < 3:  # 同樣限制單次不洗版
                        new_articles.append({
                            'title': data['title'],
                            'link': 'https://www.jin10.com',
                            'published': data['time'],
                            'source': '🚨 金十重要快訊'
                        })
            save_seen_articles(seen)
        except Exception as inner_e:
            print(f"Playwright DOM 解析超時或失敗: {inner_e}")
        finally:
            await browser.close()
    return new_articles

async def fetch_jin10_playwright() -> List[Dict]:
    """加入全局強制 Timeout 避免卡死"""
    try:
        # 強制 20 秒內必須完成
        return await asyncio.wait_for(fetch_jin10_playwright_inner(), timeout=20.0)
    except asyncio.TimeoutError:
        print("fetch_jin10_playwright 強制中斷：爬蟲執行超過 20 秒無回應。")
        return []
    except Exception as e:
        print(f"Playwright 瀏覽器啟動失敗或崩潰: {e}")
        return []

def fetch_truth_social_rss() -> List[Dict]:
    """改從 Nitter (Twitter 鏡像) 讀取川普最新貼文 (因官方 Truth Social 封鎖 RSSHub)"""
    url = "https://nitter.net/realDonaldTrump/rss"
    feed = feedparser.parse(url)
    
    seen = load_seen_articles()
    new_articles = []
    
    if feed.entries:
        from bs4 import BeautifulSoup
        for i, entry in enumerate(feed.entries[:5]):
            # 解析 description 裡面的真實文字
            desc_text = entry.description if hasattr(entry, 'description') else ""
            if desc_text:
                soup = BeautifulSoup(desc_text, 'html.parser')
                pure_text = soup.get_text(separator=' ').strip()
                if not pure_text or pure_text in ["Video", "Photo"]:
                    # 若只有影片沒文字，抓取標題
                    pure_text = entry.title if hasattr(entry, 'title') else "新照片或影片"
            else:
                pure_text = entry.title if hasattr(entry, 'title') else "新貼文"
                
            aid = get_article_id(pure_text, entry.link)
            if aid not in seen:
                seen.append(aid)
                if len(new_articles) < 3:
                    # 洗版防呆機制與長度截斷
                    short_text = pure_text[:150] + "..." if len(pure_text) > 150 else pure_text
                    new_articles.append({
                        'title': f"川普發文: {short_text}",
                        'link': entry.link,
                        'published': entry.published if hasattr(entry, 'published') else "最新",
                        'source': 'Truth Social 同步動態'
                    })
        save_seen_articles(seen)
        
    return new_articles

async def get_all_new_updates() -> List[Dict]:
    """抓取並回傳所有未推播過的新聞"""
    updates = []
    
    try:
        gn = fetch_google_news()
        updates.extend(gn)
    except Exception as e:
        print(f"Fetch Google News failed: {e}")
        
    try:
        ts = fetch_truth_social_rss()
        updates.extend(ts)
    except Exception as e:
        pass
        
    # 掛上裝甲引擎，具有 20s timeout 無法卡死
    try:
        jin10 = await fetch_jin10_playwright()
        updates.extend(jin10)
    except Exception as e:
        print(f"Fetch Jin10 Playwright failed: {e}")
        
    # 開啟富途牛牛 RSS
    try:
        futu = fetch_jin10_futu_rsshub('富途牛牛', '/futunn/main')
        updates.extend(futu)
    except Exception as e:
        pass
        
    return updates

def get_market_price(symbol: str = "NQ=F") -> str:
    """使用 Yahoo Finance 獲取小那(NQ=F)或比特幣(BTC-USD)即時報價"""
    import requests
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        res = requests.get(url, headers=headers, timeout=5)
        if res.status_code == 200:
            data = res.json()
            price = data['chart']['result'][0]['meta']['regularMarketPrice']
            return price
    except Exception as e:
        print(f"Fetch {symbol} price failed: {e}")
    return None

LAST_PRICES_FILE = 'last_prices.json'

def check_price_anomaly() -> List[str]:
    """
    檢查小那、原油、黃金與比特幣的波動情形。
    若 5 分鐘內變動超過閾值，則回報異常文字清單。
    """
    monitored_symbols = {
        "NQ=F": {"name": "小那", "threshold": 0.002}, # 0.2% 變動
        "CL=F": {"name": "原油", "threshold": 0.004}, # 0.4% 變動
        "GC=F": {"name": "黃金", "threshold": 0.003}, # 0.3% 變動
        "BTC-USD": {"name": "比特幣", "threshold": 0.005} # 0.5% 變動
    }
    
    last_prices = {}
    if os.path.exists(LAST_PRICES_FILE):
        try:
            with open(LAST_PRICES_FILE, 'r') as f:
                last_prices = json.load(f)
        except: pass
        
    anomalies = []
    new_prices = {}
    
    for sym, config in monitored_symbols.items():
        curr_price = get_market_price(sym)
        if curr_price is None: continue
        
        new_prices[sym] = curr_price
        
        if sym in last_prices:
            last_p = last_prices[sym]
            change = abs(curr_price - last_p) / last_p
            if change >= config['threshold']:
                direction = "📈 劇烈大漲" if curr_price > last_p else "📉 劇烈暴跌"
                pct = change * 100
                anomalies.append(f"🚨 **市場異動通知**: {config['name']} 正在 {direction}！\n目前報價: `{curr_price:,.2f}` (變動約 {pct:.2f}%)")
                
    # 更新價格快照
    with open(LAST_PRICES_FILE, 'w') as f:
        json.dump(new_prices, f)
        
    return anomalies
