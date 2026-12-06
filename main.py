import os
import re
import json
import time
import math
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE_URL = "https://bidusa.otomoto.pl/inventory"
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
SEEN_FILE = "seen.json"

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"
})

def telegram_send(text, photo=None):
    if photo:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
            data={"chat_id": CHAT_ID, "photo": photo, "caption": text[:1024]},
            timeout=30
        )
    else:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={"chat_id": CHAT_ID, "text": text},
            timeout=30
        )
    response.raise_for_status()

def get_pages():
    response = session.get(BASE_URL, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    pages = [1]
    for a in soup.find_all("a", href=True):
        match = re.search(r"[?&]page=(\d+)", a["href"])
        if match:
            pages.append(int(match.group(1)))

    # На странице BidUSA отображается 119 объявлений.
    # Страховочный предел — 10 страниц.
    return min(max(pages), 10)

def extract_ads(page):
    url = BASE_URL if page == 1 else f"{BASE_URL}?page={page}"
    response = session.get(url, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    ads = {}

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not re.search(r"/oferta/|/ogloszenie/", href):
            continue

        link = urljoin("https://www.otomoto.pl", href.split("?")[0])
        title = a.get_text(" ", strip=True)

        card = a
        for parent in a.parents:
            if parent.name in ("article", "li"):
                card = parent
                break
            text = parent.get_text(" ", strip=True)
            if 50 < len(text) < 2000 and (
                "PLN" in text or "zł" in text
            ):
                card = parent
                break

        description = card.get_text(" ", strip=True)
        if not title:
            title = a.get("title") or a.get("aria-label") or ""

        image = None
        img = card.find("img")
        if img:
            image = img.get("src") or img.get("data-src")

        if not title:
            title = description[:120]

        if not title:
            continue

        ads[link] = {
            "title": title,
            "text": description,
            "url": link,
            "image": image
        }

    return ads

def load_seen():
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return None

def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False, indent=2)

def main():
    pages = get_pages()
    all_ads = {}

    for page in range(1, pages + 1):
        print(f"Checking page {page}/{pages}")
        all_ads.update(extract_ads(page))
        time.sleep(2)

    if not all_ads:
        raise RuntimeError(
            "Не удалось найти объявления. Возможно, OTOMOTO изменил страницу."
        )

    seen = load_seen()

    # Первый запуск: запоминаем текущие объявления без рассылки старых.
    if seen is None:
        save_seen(set(all_ads))
        telegram_send(
            f"Бот BidUSA запущен! 🚗\n"
            f"Запомнил {len(all_ads)} существующих объявлений.\n"
            f"Теперь буду сообщать только о новых."
        )
        return

    new_ads = [
        ad for link, ad in all_ads.items()
        if link not in seen
    ]

    for ad in new_ads:
        text = (
            f"🚗 Новое объявление BidUSA!\n\n"
            f"{ad['title']}\n\n"
            f"{ad['text'][:650]}\n\n"
            f"🔗 {ad['url']}"
        )
        try:
            telegram_send(text, ad["image"])
        except Exception as e:
            print(f"Photo send failed: {e}")
            telegram_send(text)
        time.sleep(1)

    save_seen(seen.union(all_ads.keys()))
    print(f"Found {len(new_ads)} new listings")

if __name__ == "__main__":
    main()
