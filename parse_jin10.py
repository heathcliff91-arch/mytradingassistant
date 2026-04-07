from bs4 import BeautifulSoup

with open('jin10_debug.html', 'r', encoding='utf-8') as f:
    soup = BeautifulSoup(f.read(), 'html.parser')

items = soup.find_all('div', class_=lambda c: c and ('flash' in c.lower() or 'item' in c.lower() or 'news' in c.lower() or 'timeline' in c.lower() or 'is-news' in c.lower()))

found = []
with open('jin10_classes.txt', 'w', encoding='utf-8') as out:
    for i in items:
        classes = " ".join(i.get('class', []))
        text = i.get_text(strip=True)
        if 20 < len(text) < 500 and ("：" in text or ":" in text or "—" in text):
            if classes not in found:
                found.append(classes)
                out.write(f"[{classes}] {text[:60]}...\n")
