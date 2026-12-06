
import os
import json
import time
import requests

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, urlunparse

BASE_URL = "https://bidusa.otomoto.pl/inventory"

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

SEEN_FILE = "seen.json"

# Первый успешный запуск только запоминает объявления.
# После него поменяем True на False.
BASELINE_ONLY = True

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8",
    "Referer": "https://www.otomoto.pl/",
}


def send_telegram(text, photo=None):
    if photo:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
            data={
                "chat_id": CHAT_ID,
                "photo": photo,
                "caption": text[:1024],
            },
            timeout=30,
        )
    else:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={
                "chat_id": CHAT_ID,
                "text": text[:4096],
            },
            timeout=30,
        )

    response.raise_for_status()


def load_seen():
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as file:
            return set(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as file:
        json.dump(sorted(seen), file, ensure_ascii=False, indent=2)


def clean_url(url):
    parsed = urlparse(url)
    return urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path, "", "", "")
    )


def get_page(page_number):
    params = {}

    if page_number > 1:
        params["page"] = page_number

    response = requests.get(
        BASE_URL,
        headers=HEADERS,
        params=params,
        timeout=40,
    )

    print(
        f"Page {page_number}: HTTP {response.status_code} "
        f"URL: {response.url}"
    )

    if response.status_code == 403:
        raise RuntimeError(
            "OTOMOTO returned HTTP 403. "
            "The site is blocking requests from GitHub Actions."
        )

    response.raise_for_status()

    return BeautifulSoup(response.text, "html.parser")


def extract_ads(soup):
    ads = {}

    for link in soup.select('a[href*="/oferta/"]'):
        href = link.get("href")

        if not href:
            continue

        url = clean_url(urljoin(BASE_URL, href))

        if "/oferta/" not in url:
            continue

        # Поднимаемся по HTML, чтобы найти карточку автомобиля.
        card = link

        for _ in range(7):
            parent = card.parent

            if not parent:
                break

            text = parent.get_text(" ", strip=True)

            if len(text) > 30 and len(text) < 2500:
                card = parent

                if "PLN" in text or "zł" in text:
                    break
            else:
                break

        description = card.get_text("\n", strip=True)

        title = (
            link.get_text(" ", strip=True)
            or link.get("title")
            or link.get("aria-label")
        )

        if not title:
            title = description.split("\n")[0] if description else "Nowe ogłoszenie"

        image = None
        img = card.find("img")

        if img:
            image = (
                img.get("src")
                or img.get("data-src")
                or img.get("data-original")
            )

            if not image:
                srcset = img.get("srcset")
                if srcset:
                    image = srcset.split(",")[0].strip().split(" ")[0]

            if image:
                image = urljoin(BASE_URL, image)

        ad = {
            "url": url,
            "title": title,
            "text": description,
            "image": image,
        }

        if url not in ads or len(title) > len(ads[url]["title"]):
            ads[url] = ad

    return ads


def get_all_ads():
    all_ads = {}

    # На сайте обнаружены страницы 1–4.
    for page_number in range(1, 5):
        soup = get_page(page_number)
        page_ads = extract_ads(soup)

        print(f"Page {page_number}: found {len(page_ads)} ads")

        all_ads.update(page_ads)
        time.sleep(2)

    print("TOTAL UNIQUE ADS:", len(all_ads))

    if not all_ads:
        raise RuntimeError(
            "No listings found. OTOMOTO page structure may have changed."
        )

    return all_ads


def main():
    all_ads = get_all_ads()
    seen = load_seen()

    if BASELINE_ONLY:
        seen.update(all_ads.keys())
        save_seen(seen)

        send_telegram(
            "База BidUSA обновлена! 🚗\n"
            f"Найдено сейчас: {len(all_ads)} объявлений.\n"
            f"Всего запомнено: {len(seen)}.\n"
            "Старые объявления повторно отправляться не будут."
        )

        print("BASELINE SAVED")
        return

    new_ads = [
        ad for url, ad in all_ads.items()
        if url not in seen
    ]

    print("NEW ADS:", len(new_ads))

    for ad in new_ads:
        message = (
            "🚗 Новое объявление BidUSA!\n\n"
            f"{ad['title']}\n\n"
            f"{ad['text'][:500]}\n\n"
            f"🔗 {ad['url']}"
        )

        try:
            if ad["image"]:
                send_telegram(message, ad["image"])
            else:
                send_telegram(message)
        except Exception as error:
            print("Photo sending failed:", error)
            send_telegram(message)

        seen.add(ad["url"])
        save_seen(seen)
        time.sleep(1)

    print("CHECK FINISHED")


if __name__ == "__main__":
    main()
