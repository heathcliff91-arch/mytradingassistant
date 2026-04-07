import asyncio
from playwright.async_api import async_playwright

async def run():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
        print("Navigating...")
        await page.goto('https://www.jin10.com/', timeout=30000)
        print("Waiting...")
        await page.wait_for_timeout(5000)
        
        html = await page.content()
        with open('jin10_debug.html', 'w', encoding='utf-8') as f:
            f.write(html)
        print("Saved to jin10_debug.html")
        await browser.close()

asyncio.run(run())
