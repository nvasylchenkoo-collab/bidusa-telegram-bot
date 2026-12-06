
import os
import re
import json
import time
import requests

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, urlunparse, parse_qs

BASE_URL = "https://bidusa.otomoto.pl/inventory"
SEEN_FILE = "seen.json"

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# Оставляем True, пока не проверим полный сбор каталога.
BASELINE_ONLY = True

# Защита от бесконечного обхода.
MAX_PAGES = 200
EMPTY_PAGES_TO_STOP = 2

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,*/*;q=0.8"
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
        json.dump(
            sorted(seen),
            file,
            ensure_ascii=False,
            indent=2,
        )


def clean_url(url):
    parsed = urlparse(url)

    return urlunparse((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        "",
        "",
        "",
    ))


def get_page(session, page_number):
    params = {}

    if page_number > 1:
        params["page"] = page_number

    response = session.get(
        BASE_URL,
        params=params,
        timeout=45,
    )

    print(
        f"PAGE {page_number}: "
        f"HTTP {response.status_code} | {response.url}"
    )

    if response.status_code == 403:
        raise RuntimeError(
            "OTOMOTO returned HTTP 403. "
            "The site is blocking GitHub Actions."
        )

    response.raise_for_status()

    return BeautifulSoup(response.text, "html.parser")


def detect_last_page(soup):
    pages = [1]

    # Ищем номера страниц в ссылках пагинации.
    for link in soup.select("a[href]"):
        href = link.get("href", "")
        absolute_url = urljoin(BASE_URL, href)

        values = parse_qs(urlparse(absolute_url).query)

        for key in ("page", "pageNumber", "page_number"):
            for value in values.get(key, []):
                if value.isdigit():
                    number = int(value)

                    if 1 <= number <= MAX_PAGES:
                        pages.append(number)

        # Иногда номер страницы находится прямо в тексте.
        text = link.get_text(" ", strip=True)

        if text.isdigit():
            number = int(text)

            if 1 <= number <= MAX_PAGES:
                pages.append(number)

    # Ищем номера страниц в кнопках.
    for button in soup.select("button"):
        text = button.get_text(" ", strip=True)

        if text.isdigit():
            number = int(text)

            if 1 <= number <= MAX_PAGES:
                pages.append(number)

    return max(pages)


def extract_ads(soup):
    ads = {}

    links = soup.select('a[href*="/oferta/"]')

    print("Listing links found in HTML:", len(links))

    for link in links:
        href = link.get("href")

        if not href:
            continue

        url = clean_url(urljoin(BASE_URL, href))

        if "/oferta/" not in url:
            continue

        # Находим карточку объявления.
        card = link

        for _ in range(8):
            parent = card.parent

            if not parent:
                break

            text = parent.get_text(" ", strip=True)

            if 30 <= len(text) <= 3000:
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
            title = (
                description.split("\n")[0]
                if description
                else "Nowe ogłoszenie"
            )

        image = None
        img = card.find("img")

        if img:
            image = (
                img.get("src")
                or img.get("data-src")
                or img.get("data-original")
            )

            if not image and img.get("srcset"):
                image = (
                    img["srcset"]
                    .split(",")[0]
                    .strip()
                    .split(" ")[0]
                )

            if image:
                image = urljoin(BASE_URL, image)

        ad = {
            "url": url,
            "title": title,
            "text": description,
            "image": image,
        }

        if (
            url not in ads
            or len(title) > len(ads[url]["title"])
        ):
            ads[url] = ad

    return ads


def get_all_ads():
    session = requests.Session()
    session.headers.update(HEADERS)

    all_ads = {}
    empty_pages = 0

    # Сначала определяем количество страниц.
    first_page = get_page(session, 1)
    last_page = detect_last_page(first_page)

    print("Detected last page:", last_page)

    # Проверяем первую страницу.
    first_ads = extract_ads(first_page)
    all_ads.update(first_ads)

    print("Unique listings after page 1:", len(all_ads))

    if first_ads:
        empty_pages = 0
    else:
        empty_pages += 1

    page_number = 2

    while page_number <= MAX_PAGES:
        # Не останавливаемся раньше обнаруженной последней страницы.
        if page_number > last_page and empty_pages >= EMPTY_PAGES_TO_STOP:
            break

        soup = get_page(session, page_number)
        page_ads = extract_ads(soup)

        old_count = len(all_ads)
        all_ads.update(page_ads)
        new_count = len(all_ads) - old_count

        print(
            f"Page {page_number}: "
            f"{len(page_ads)} links, "
            f"{new_count} new unique listings, "
            f"{len(all_ads)} total"
        )

        if new_count == 0:
            empty_pages += 1
        else:
            empty_pages = 0

        # Если дошли дальше обнаруженной последней страницы
        # и две страницы подряд не дали новых объявлений — стоп.
        if (
            page_number >= last_page
            and empty_pages >= EMPTY_PAGES_TO_STOP
        ):
            break

        page_number += 1
        time.sleep(2)

    session.close()

    print("TOTAL UNIQUE LISTINGS:", len(all_ads))

    if not all_ads:
        raise RuntimeError("No listings found.")

    return all_ads


def main():
    all_ads = get_all_ads()
    seen = load_seen()

    print("Previously saved listings:", len(seen))

    if BASELINE_ONLY:
        seen.update(all_ads.keys())
        save_seen(seen)

        send_telegram(
            "База BidUSA обновлена! 🚗\n\n"
            f"Найдено сейчас: {len(all_ads)} объявлений.\n"
            f"Всего запомнено: {len(seen)}.\n\n"
            "Старые объявления повторно отправляться не будут."
        )

        print("BASELINE SAVED")
        return

    new_ads = [
        ad
        for url, ad in all_ads.items()
        if url not in seen
    ]

    print("NEW LISTINGS:", len(new_ads))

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
