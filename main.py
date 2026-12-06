
import os
import re
import json
import time
import hashlib
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE_URL = "https://bidusa.otomoto.pl/inventory"
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

SEEN_FILE = "seen.json"
MAX_PAGES = 100
MAX_EMPTY_PAGES = 2

session = requests.Session()
session.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"
})


def telegram_send(text, photo=None):
    if photo:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
            data={
                "chat_id": CHAT_ID,
                "photo": photo,
                "caption": text[:1024]
            },
            timeout=30
        )
        response.raise_for_status()
    else:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={
                "chat_id": CHAT_ID,
                "text": text
            },
            timeout=30
        )
        response.raise_for_status()


def extract_ads(page):
    if page == 1:
        url = BASE_URL
    else:
        url = f"{BASE_URL}?page={page}"

    response = session.get(url, timeout=40)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    ads = {}

    for a in soup.find_all("a", href=True):
        href = a["href"]

        if not re.search(r"/oferta/|/ogloszenie/", href):
            continue

        link = urljoin(
            "https://www.otomoto.pl",
            href.split("?")[0]
        )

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
            title = (
                a.get("title")
                or a.get("aria-label")
                or ""
            )

        image = None
        img = card.find("img")

        if img:
            image = (
                img.get("src")
                or img.get("data-src")
                or img.get("data-original")
            )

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


def get_all_ads():
    all_ads = {}
    empty_pages = 0
    fingerprints = set()

    for page in range(1, MAX_PAGES + 1):
        print(f"Checking page {page}")

        try:
            page_ads = extract_ads(page)
        except requests.RequestException as error:
            print(f"Request error on page {page}: {error}")
            raise

        if not page_ads:
            empty_pages += 1
            print(f"Empty page: {empty_pages}/{MAX_EMPTY_PAGES}")

            if empty_pages >= MAX_EMPTY_PAGES:
                break

            time.sleep(2)
            continue

        empty_pages = 0

        fingerprint = hashlib.sha256(
            "|".join(sorted(page_ads.keys())).encode()
        ).hexdigest()

        if fingerprint in fingerprints:
            print("Repeated page detected. Stopping.")
            break

        fingerprints.add(fingerprint)

        all_ads.update(page_ads)

        print(
            f"Page {page}: {len(page_ads)} ads. "
            f"Total: {len(all_ads)}"
        )

        time.sleep(2)

    return all_ads


def load_seen():
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as file:
            return set(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as file:
        json.dump(
            sorted(seen),
            file,
            ensure_ascii=False,
            indent=2
        )


def main():
    all_ads = get_all_ads()

    if not all_ads:
        raise RuntimeError(
            "No listings found. Check whether OTOMOTO "
            "changed its page structure or blocked the request."
        )

    print(f"TOTAL LISTINGS FOUND: {len(all_ads)}")

    seen = load_seen()

    # Первый запуск: сохраняем объявления без старой рассылки.
    if seen is None:
        save_seen(set(all_ads.keys()))

        telegram_send(
            "Бот BidUSA запущен! 🚗\n\n"
            f"Запомнил {len(all_ads)} объявлений.\n"
            "Теперь буду сообщать только о новых."
        )
        return

    new_ads = [
        ad for link, ad in all_ads.items()
        if link not in seen
    ]

    print(f"NEW LISTINGS: {len(new_ads)}")

    for ad in new_ads:
        text = (
            "🚗 Новое объявление BidUSA!\n\n"
            f"{ad['title']}\n\n"
            f"{ad['text'][:600]}\n\n"
            f"🔗 {ad['url']}"
        )

        try:
            telegram_send(text, ad["image"])
        except Exception as error:
            print(f"Photo send failed: {error}")
            telegram_send(text)

        time.sleep(1)

    save_seen(seen.union(all_ads.keys()))

    print("Finished successfully.")


if __name__ == "__main__":
    main()

    
