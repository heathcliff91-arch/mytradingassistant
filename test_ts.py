import asyncio
from playwright.async_api import async_playwright

async def test():
    async with async_playwright() as p:
        b = await p.chromium.launch(headless=True)
        page = await b.new_page()
        await page.goto('https://truthsocial.com/@realDonaldTrump')
        await page.wait_for_timeout(5000)
        # 嘗試印出網頁內所有的文字
        texts = await page.evaluate('''() => {
            return document.body.innerText.substring(0, 1000);
        }''')
        print("Scraped texts:", texts)
        await b.close()

asyncio.run(test())
