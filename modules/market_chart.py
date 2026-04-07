import os
import pandas as pd
import requests
import mplfinance as mpf
import datetime

# --- 配置 ---
SMA_BLOUE = 20
SMA_GREEN = 60
SMA_ORANGE = 240

SYMBOL_MAP = {
    "BTC": "BTC-USD",
    "比特幣": "BTC-USD",
    "小那": "NQ=F",
    "NQ": "NQ=F",
    "原油": "CL=F",
    "OIL": "CL=F",
    "黃金": "GC=F",
    "GOLD": "GC=F",
    "台指": "^TWII"
}

def fetch_market_data_requests(symbol="BTC-USD", interval="1h", range_str="20d"):
    """
    使用原始 requests 直接從 Yahoo Finance API 獲取數據，
    避開 yfinance 在 Python 3.8 下的 multitasking 相容性問題。
    """
    ticker_str = SYMBOL_MAP.get(symbol, symbol)
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker_str}?interval={interval}&range={range_str}"
    headers = {'User-Agent': 'Mozilla/5.0'}
    
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code != 200:
            print(f"API 請求失敗: {res.status_code}")
            return None
            
        data = res.json()
        result = data['chart']['result'][0]
        timestamps = result['timestamp']
        indicators = result['indicators']['quote'][0]
        
        df = pd.DataFrame({
            'Timestamp': timestamps,
            'Open': indicators['open'],
            'High': indicators['high'],
            'Low': indicators['low'],
            'Close': indicators['close'],
            'Volume': indicators['volume']
        })
        
        df['Date'] = pd.to_datetime(df['Timestamp'], unit='s')
        df.set_index('Date', inplace=True)
        
        # 移除空值 (Yahoo API 有時會噴 NaN)
        df.dropna(inplace=True)
        return df
    except Exception as e:
        print(f"數據抓取失敗 ({ticker_str}): {e}")
        return None

def generate_market_chart(symbol="BTC", output_path="temp_chart.png"):
    """
    通用繪圖函數：支援三刀流 (20/60/240MA) 指標
    """
    ticker_str = SYMBOL_MAP.get(symbol, symbol)
    df = fetch_market_data_requests(symbol)
    if df is None:
        return None, f"無法取得 {ticker_str} 的即時數據"
        
    df['SMA20'] = df['Close'].rolling(window=SMA_BLOUE).mean()
    df['SMA60'] = df['Close'].rolling(window=SMA_GREEN).mean()
    df['SMA240'] = df['Close'].rolling(window=SMA_ORANGE).mean()
    
    latest = df.iloc[-1]
    prev = df.iloc[-2]
    
    # 判斷趨勢
    slope_20 = "正" if latest['SMA20'] > prev['SMA20'] else "負"
    slope_60 = "正" if latest['SMA60'] > prev['SMA60'] else "負"
    slope_240 = "正" if latest['SMA240'] > prev['SMA240'] else "負"
    
    plot_df = df.tail(80)
    apds = [
        mpf.make_addplot(plot_df['SMA20'], color='royalblue', width=1.2),
        mpf.make_addplot(plot_df['SMA60'], color='lime', width=1.2),
        mpf.make_addplot(plot_df['SMA240'], color='orange', width=1.5),
    ]
    
    s = mpf.make_mpf_style(base_mpf_style='charles', gridstyle='', facecolor='#12151c', edgecolor='#12151c', figcolor='#12151c')
    
    mpf.plot(plot_df, type='candle', addplot=apds, 
             style=s, title=f'\n{symbol} 1H Analysis',
             savefig=output_path, volume=False,
             tight_layout=True, datetime_format='%m/%d %H:%M')
             
    analysis_data = {
        "symbol": symbol,
        "current_price": round(latest['Close'], 2),
        "sma20": round(latest['SMA20'] if not pd.isna(latest['SMA20']) else 0, 2),
        "sma60": round(latest['SMA60'] if not pd.isna(latest['SMA60']) else 0, 2),
        "sma240": round(latest['SMA240'] if not pd.isna(latest['SMA240']) else 0, 2),
        "slope_20": slope_20,
        "slope_60": slope_60,
        "slope_240": slope_240,
        "is_above_blue": latest['Close'] > latest['SMA20'],
        "is_above_green": latest['Close'] > latest['SMA60'],
        "is_above_orange": latest['Close'] > latest['SMA240']
    }
    return output_path, analysis_data

if __name__ == "__main__":
    p, d = generate_market_chart("BTC")
    print(f"Path: {p}, Data: {d}")
