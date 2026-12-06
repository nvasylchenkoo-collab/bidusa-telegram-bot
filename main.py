
import os
import re
import json
import asyncio
import requests

from urllib.parse import urljoin, urlsplit, urlunsplit
from playwright.async_api import async_playwright

BASE_URL = "https://bidusa.otomoto.pl/inventory"
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
SEEN_FILE = "seen.json"

BASELINE_ONLY = True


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
                "text": text[:4096]
            },
            timeout=30
        )
        response.raise_for_status()


def load_seen():
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False, indent=2)


async def scroll_to_load(page):
    previous_height = 0
    stable_rounds = 0

    for _ in range(40):
        height = await page.evaluate("document.body.scrollHeight")

        await page.evaluate(
            "window.scrollTo(0, document.body.scrollHeight)"
        )
        await page.wait_for_timeout(1200)

        new_height = await page.evaluate("document.body.scrollHeight")

        if new_height == previous_height == height:
            stable_rounds += 1
        else:
            stable_rounds = 0

        previous_height = new_height

        if stable_rounds >= 3:
            break

    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(500)


async def extract_ads(page):
    return await page.evaluate("""
    () => {
        const links = document.querySelectorAll(
            'a[href*="/oferta/"], a[href*="/ogloszenie/"]'
        );

        const ads = {};

        for (const a of links) {
            const link = a.href.split('?')[0].split('#')[0];

            let card = a.closest('article, li') || a.parentElement;
            let parent = card;

            for (let i = 0; i < 5 && parent; i++) {
                const text = (parent.innerText || '').trim();

                if (
                    text.length > 40 &&
                    text.length < 2000 &&
                    (text.includes('PLN') || text.includes('zł'))
                ) {
                    card = parent;
                    break;
                }

                parent = parent.parentElement;
            }

            const description = (card.innerText || '').trim();

            const title = (
                a.innerText ||
                a.getAttribute('title') ||
                a.getAttribute('aria-label') ||
                description.slice(0, 120)
            ).trim();

            const img = card.querySelector('img');

            const image = img
                ? (img.currentSrc || img.src ||
                   img.getAttribute('data-src') ||
                   img.getAttribute('data-original'))
                : null;

            if (title && link.startsWith('http')) {
                ads[link] = {
                    title,
                    text: description,
                    url: link,
                    image
                };
            }
        }

        return ads;
    }
    """)


async def get_page_numbers(page):
    return await page.evaluate("""
    () => {
        const result = [];

        for (const el of document.querySelectorAll(
            'button, [role="button"], a'
        )) {
            const text = (el.innerText || '').trim();

            if (/^\\d+$/.test(text)) {
                const n = Number(text);
                if (n >= 1 && n <= 100) result.push(n);
            }
        }

        return [...new Set(result)].sort((a, b) => a - b);
    }
    """)


async def open_page_number(page, number):
    selectors = [
        f"button:text-is('{number}')",
        f"[role='button']:text-is('{number}')",
        f"a:text-is('{number}')"
    ]

    for selector in selectors:
        try:
            locator = page.locator(selector)

            if await locator.count():
                await locator.last.click(timeout=8000)
                await page.wait_for_timeout(2500)
                return True
        except Exception:
            pass

    return False


async def get_all_ads():
    all_ads = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)

        page = await browser.new_page(
            locale="pl-PL",
            viewport={"width": 1440, "height": 1000}
        )

        print("Opening BidUSA inventory...")

        await page.goto(
            BASE_URL,
            wait_until="domcontentloaded",
            timeout=60000
        )

        await page.wait_for_timeout(5000)

        for name in [
            "Akceptuję",
            "Zaakceptuj wszystkie",
            "Accept all"
        ]:
            try:
                button = page.get_by_role(
                    "button", name=name, exact=True
                )
                if await button.count():
                    await button.first.click(timeout=2000)
                    await page.wait_for_timeout(1000)
                    break
            except Exception:
                pass

        page_numbers = await get_page_numbers(page)

        print(f"Detected page buttons: {page_numbers}")

        if not page_numbers:
            page_numbers = [1]

        max_page = max(page_numbers)

        for number in range(1, max_page + 1):
            if number > 1:
                if not await open_page_number(page, number):
                    print(f"Could not open page {number}")
                    continue

            print(f"Checking page {number}")

            await scroll_to_load(page)

            ads = await extract_ads(page)

            print(f"Page {number}: {len(ads)} ads")

            all_ads.update(ads)

        await browser.close()

    return all_ads


async def main():
    all_ads = await get_all_ads()

    if not all_ads:
        raise RuntimeError(
            "No listings found. Site structure may have changed."
        )

    print(f"TOTAL LISTINGS FOUND: {len(all_ads)}")

    seen = load_seen()

    if seen is None:
        save_seen(set(all_ads))
        telegram_send(
            "Бот BidUSA обновил базу! 🚗\n"
            f"Запомнил {len(all_ads)} объявлений."
        )
        return

    if BASELINE_ONLY:
        seen.update(all_ads.keys())
        save_seen(seen)

        print(f"Baseline saved: {len(seen)} listings")

        telegram_send(
            "База BidUSA обновлена! 🚗\n"
            f"Всего запомнено: {len(seen)} объявлений.\n"
            "Повторных уведомлений не будет."
        )
        return

    new_ads = [
        ad for link, ad in all_ads.items()
        if link not in seen
    ]

    print(f"NEW LISTINGS: {len(new_ads)}")

    for ad in new_ads:
        message = (
            "🚗 Новое объявление BidUSA!\n\n"
            f"{ad['title']}\n\n"
            f"{ad['text'][:600]}\n\n"
            f"🔗 {ad['url']}"
        )

        try:
            telegram_send(message, ad["image"])
        except Exception as error:
            print(f"Photo send failed: {error}")
            telegram_send(message)

        seen.add(ad["url"])
        save_seen(seen)

        await asyncio.sleep(1)

    print("Finished successfully.")


if __name__ == "__main__":
    asyncio.run(main())

