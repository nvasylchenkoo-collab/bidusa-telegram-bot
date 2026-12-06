
import os
import re
import json
import asyncio
import requests

from urllib.parse import urljoin, urldefrag
from playwright.async_api import async_playwright

BASE_URL = "https://bidusa.otomoto.pl/inventory"

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

SEEN_FILE = "seen.json"

# Первый запуск новой версии — только обновление базы, без рассылки.
# После первого успешного запуска поменяем на False.
BASELINE_ONLY = True

HEADLESS = True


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


async def scroll_to_load(page):
    print("Scrolling page to load listings...")

    previous_height = 0
    stable_rounds = 0

    for _ in range(30):
        height = await page.evaluate(
            "document.body.scrollHeight"
        )

        await page.evaluate(
            "window.scrollTo(0, document.body.scrollHeight)"
        )

        await page.wait_for_timeout(1200)

        new_height = await page.evaluate(
            "document.body.scrollHeight"
        )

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
            let card = a.closest('article, li');

            if (!card) {
                card = a.parentElement;
            }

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

            const url = new URL(a.href);
            url.search = '';
            url.hash = '';

            const link = url.href;

            let title = (
                a.innerText ||
                a.getAttribute('title') ||
                a.getAttribute('aria-label') ||
                ''
            ).trim();

            const description = (
                card.innerText || ''
            ).trim();

            if (!title) {
                title = description.slice(0, 120);
            }

            const img = card.querySelector('img');

            let image = null;

            if (img) {
                image =
                    img.currentSrc ||
                    img.src ||
                    img.getAttribute('data-src') ||
                    img.getAttribute('data-original');
            }

            if (
                title &&
                link.includes('otмотo.pl') === false
            ) {
                ads[link] = {
                    title: title,
                    text: description,
                    url: link,
                    image: image
                };
            }
        }

        return ads;
    }
    """)


async def get_page_numbers(page):
    numbers = await page.evaluate("""
    () => {
        const elements = document.querySelectorAll(
            'button, [role="button"], a'
        );

        const found = [];

        for (const el of elements) {
            const text = (el.innerText || '').trim();

            if (/^\\d+$/.test(text)) {
                const number = Number(text);

                if (number >= 1 && number <= 100) {
                    found.push(number);
                }
            }
        }

        return [...new Set(found)];
    }
    """)

    return sorted(numbers)


async def click_page(page, number):
    selectors = [
        f"button:text-is('{number}')",
        f"[role='button']:text-is('{number}')",
        f"a:text-is('{number}')"
    ]

    for selector in selectors:
        locator = page.locator(selector)

        try:
            if await locator.count() > 0:
                await locator.last.click(timeout=8000)
                await page.wait_for_timeout(2500)
                return True
        except Exception:
            continue

    return False


async def get_all_ads():
    all_ads = {}

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            headless=HEADLESS
        )

        context = await browser.new_context(
            locale="pl-PL",
            viewport={"width": 1440, "height": 1000}
        )

        page = await context.new_page()

        print("Opening BidUSA inventory...")

        await page.goto(
            BASE_URL,
            wait_until="domcontentloaded",
            timeout=60000
        )

        await page.wait_for_timeout(4000)

        # Пробуем закрыть окно cookies, если оно появилось.
        for name in [
            "Akceptuję",
            "Zaakceptuj wszystkie",
            "Accept all"
        ]:
            try:
                button = page.get_by_role(
                    "button",
                    name=name,
                    exact=True
                )

                if await button.count() > 0:
                    await button.first.click(timeout=2000)
                    await page.wait_for_timeout(1000)
                    break
            except Exception:
                pass

        page_numbers = await get_page_numbers(page)

        max_page = max(page_numbers) if page_numbers else 1

        print(f"Detected page buttons: {page_numbers}")
        print(f"Pages to check: {max_page}")

        for number in range(1, max_page + 1):
            if number > 1:
                success = await click_page(page, number)

                if not success:
                    print(f"Could not open page {number}")
                    continue

            print(f"Checking page {number}")

            await scroll_to_load(page)

            page_ads = await extract_ads(page)

            print(
                f"Page {number}: {len(page_ads)} ads"
            )

            all_ads.update(page_ads)

        await browser.close()

    return all_ads


async def main():
    all_ads = await get_all_ads()

    if not all_ads:
        raise RuntimeError(
            "No listings found. Check the page structure."
        )

    print(f"TOTAL LISTINGS FOUND: {len(all_ads)}")

    seen = load_seen()

    if seen is None:
        save_seen(set(all_ads.keys()))

        telegram_send(
            "Бот BidUSA обновил базу! 🚗\n"
            f"Запомнил {len(all_ads)} объявлений."
        )
        return

    if BASELINE_ONLY:
        updated = seen.union(all_ads.keys())
        save_seen(updated)

        print(
            f"Baseline updated. Saved {len(updated)} listings."
        )

        telegram_send(
            "База объявлений BidUSA обновлена! 🚗\n"
            f"Всего запомнено: {len(updated)}.\n"
            "Старые объявления рассылаться не будут."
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

    
