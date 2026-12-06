
import os
import json
import math
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

BASE_URL = "https://bidusa.otomoto.pl/inventory"
SEEN_FILE = "seen.json"

# Оставь True на первый запуск, чтобы сохранить все 118 объявлений
# без отправки старых объявлений в Telegram.
# После успешного запуска поменяй на False.
BASELINE_ONLY = True

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8",
}


def load_seen():
    if not os.path.exists(SEEN_FILE):
        return set()

    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
        return set(data if isinstance(data, list) else [])
    except Exception:
        return set()


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as file:
        json.dump(sorted(seen), file, ensure_ascii=False, indent=2)


def make_page_url(page):
    parsed = urlparse(BASE_URL)
    params = parse_qs(parsed.query)
    params["page"] = [str(page)]

    return urlunparse((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        parsed.params,
        urlencode(params, doseq=True),
        parsed.fragment
    ))


def get_page_data(session, page):
    url = BASE_URL if page == 1 else make_page_url(page)

    response = session.get(url, headers=HEADERS, timeout=40)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    script = soup.find("script", id="__NEXT_DATA__")

    if not script:
        raise RuntimeError(f"Страница {page}: __NEXT_DATA__ не найден")

    root = json.loads(script.string or script.get_text())
    props = root["props"]["pageProps"]
    state = props.get("urqlState", {})

    for entry in state.values():
        if not isinstance(entry, dict):
            continue

        raw = entry.get("data")

        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                continue

        if not isinstance(raw, dict):
            continue

        published = raw.get("publishedAds")

        if isinstance(published, dict):
            return {
                "ads": published.get("ads", []),
                "total": published.get("total", 0),
                "page_info": published.get("pageInfo", {}),
                "dealer_total": props.get("numberOfActiveAdverts")
            }

    raise RuntimeError(f"Страница {page}: объявления в JSON не найдены")


def get_all_ads():
    session = requests.Session()

    first = get_page_data(session, 1)
    total = first["total"]
    limit = first["page_info"].get("limit", 30)

    if not total or not limit:
        raise RuntimeError("Не удалось определить общее количество объявлений")

    pages = math.ceil(total / limit)
    all_ads = []
    used_ids = set()

    print(f"Всего объявлений на сайте: {total}")
    print(f"Объявлений на странице: {limit}")
    print(f"Страниц для проверки: {pages}")

    for page in range(1, pages + 1):
        data = first if page == 1 else get_page_data(session, page)

        page_ads = data["ads"]
        page_info = data["page_info"]
        offset = page_info.get("offset")

        expected_offset = (page - 1) * limit

        print(
            f"Страница {page}: получено {len(page_ads)}, "
            f"offset={offset}"
        )

        if offset is not None and offset != expected_offset:
            raise RuntimeError(
                f"Страница {page}: ожидался offset {expected_offset}, "
                f"получен {offset}. Не сохраняю неполный список."
            )

        if page > 1 and not page_ads:
            raise RuntimeError(
                f"Страница {page} пустая, хотя сайт сообщает {total} объявлений"
            )

        for ad in page_ads:
            ad_id = str(ad.get("id", ""))

            if ad_id and ad_id not in used_ids:
                used_ids.add(ad_id)
                all_ads.append(ad)

    if len(all_ads) < total:
        raise RuntimeError(
            f"Получено только {len(all_ads)} из {total}. "
            "Список не будет сохранён."
        )

    print(f"Всего уникальных объявлений загружено: {len(all_ads)}")
    return all_ads


def send_telegram(session, ad):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    title = ad.get("title", "Новое объявление")
    url = ad.get("url", "")

    price_data = ad.get("price") or {}
    amount = price_data.get("grossMinorAmount")

    if amount is not None:
        price = f"{amount / 100:,.2f} {price_data.get('currencyCode', 'PLN')}"
    else:
        price = "Цена не указана"

    text = (
        f"🚗 <b>{title}</b>\n"
        f"💰 {price}\n"
        f'<a href="{url}">Открыть объявление</a>'
    )

    photos = ad.get("photos") or []

    if photos:
        response = session.post(
            f"https://api.telegram.org/bot{token}/sendPhoto",
            data={
                "chat_id": chat_id,
                "photo": photos[0],
                "caption": text,
                "parse_mode": "HTML"
            },
            timeout=40
        )
    else:
        response = session.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": False
            },
            timeout=40
        )

    response.raise_for_status()

    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Ошибка Telegram: {result}")


def main():
    seen = load_seen()
    print(f"Уже сохранено объявлений: {len(seen)}")

    ads = get_all_ads()

    new_ads = [
        ad for ad in ads
        if ad.get("url") and ad["url"] not in seen
    ]

    print(f"Новых объявлений: {len(new_ads)}")

    if BASELINE_ONLY:
        for ad in ads:
            if ad.get("url"):
                seen.add(ad["url"])

        save_seen(seen)

        print(
            f"Базовый список сохранён: {len(seen)} объявлений. "
            "Уведомления не отправлялись."
        )

        token = os.environ["TELEGRAM_BOT_TOKEN"]
        chat_id = os.environ["TELEGRAM_CHAT_ID"]

        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={
                "chat_id": chat_id,
                "text": (
                    f"✅ Бот BidUSA готов!\n"
                    f"Запомнил {len(ads)} объявлений.\n"
                    "Теперь буду сообщать о новых."
                )
            },
            timeout=30
        )
        response.raise_for_status()
        return

    session = requests.Session()

    for ad in new_ads:
        send_telegram(session, ad)
        seen.add(ad["url"])
        save_seen(seen)
        print(f"Отправлено: {ad.get('title', ad['url'])}")

    print(f"Готово. Всего сохранено: {len(seen)}")


if __name__ == "__main__":
    main()

