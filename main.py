
import os
import json
import asyncio
import requests

from playwright.async_api import async_playwright

BASE_URL = "https://bidusa.otomoto.pl/inventory"

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

SEEN_FILE = "seen.json"

# Оставляем True только на первый успешный запуск.
# После него поменяем на False.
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
    previous_count = 0
    stable_rounds = 0

    for _ in range(35):
        count = await page.locator(
            'a[href*="/oferta/"]'
        ).count()

        await page.evaluate(
            "window.scrollTo(0, document.body.scrollHeight)"
        )

        await page.wait_for_timeout(1000)

        new_count = await page.locator(
            'a[href*="/oferta/"]'
        ).count()

        if new_count == previous_count == count:
            stable_rounds += 1
        else:
            stable_rounds = 0

        previous_count = new_count

        if stable_rounds >= 3:
            break

    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(500)


async def extract_ads(page):
    return await page.evaluate("""
    () => {
        const links = document.querySelectorAll(
            'a[href*="/oferta/"]'
        );

        const ads = {};

        for (const a of links) {
            const url = new URL(a.href);
            url.search = "";
            url.hash = "";

            const link = url.href;

            let card = a.closest("article, li");
            if (!card) card = a.parentElement;

            let parent = card;

            for (let i = 0; i < 7 && parent; i++) {
                const text = (parent.innerText || "").trim();

                if (
                    text.length > 30 &&
                    text.length < 2500 &&
                    (text.includes("PLN") || text.includes("zł"))
                ) {
                    card = parent;
                    break;
                }

                parent = parent.parentElement;
            }

            const description = (
                card.innerText || a.innerText || ""
            ).trim();

            let title = (
                a.innerText ||
                a.getAttribute("title") ||
                a.getAttribute("aria-label") ||
                ""
            ).trim();

            if (!title) {
                title = description
                    .split("\\n")
                    .filter(Boolean)[0] || "Nowe ogłoszenie";
            }

            const img = card.querySelector("img");

            const image = img
                ? (
                    img.currentSrc ||
                    img.src ||
                    img.getAttribute("data-src") ||
                    img.getAttribute("data-original")
                )
                : null;

            const item = {
                title: title,
                text: description,
                url: link,
                image: image
            };

            if (!ads[link] || title.length > ads[link].title.length) {
                ads[link] = item;
            }
        }

        return ads;
    }
    """)


async def get_page_numbers(page):
    numbers = await page.locator("button").evaluate_all("""
    elements => {
        const result = [];

        for (const el of elements) {
            const text = (el.innerText || "").trim();

            if (/^\\d+$/.test(text)) {
                const number = Number(text);

                if (number >= 1 && number <= 100) {
                    result.push(number);
                }
            }
        }

        return [...new Set(result)].sort((a, b) => a - b);
    }
    """)

    return numbers


async def open_page_number(page, number):
    button = page.get_by_role(
        "button",
        name=str(number),
        exact=True
    )

    try:
        await button.last.scroll_into_view_if_needed()
        await button.last.click(timeout=10000)
        await page.wait_for_timeout(3000)
        return True
    except Exception as error:
        print(f"Could not open page {number}: {error}")
        return False


async def get_all_ads():
    all_ads = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox"]
        )

        page = await browser.new_page(
            locale="pl-PL",
            viewport={
                "width": 1440,
                "height": 1000
            }
        )

        print("Opening BidUSA inventory...")

        response = await page.goto(
            BASE_URL,
            wait_until="domcontentloaded",
            timeout=90000
        )

        print(
            "HTTP STATUS:",
            response.status if response else "Unknown"
        )

        await page.wait_for_timeout(6000)

        # Закрываем окно cookies, если оно появилось.
        for name in [
            "Zezwól na wszystkie",
            "Zezwól tylko na niezbędne",
            "Akceptuję"
        ]:
            try:
                button = page.get_by_role(
                    "button",
                    name=name,
                    exact=True
                )

                if await button.count():
                    await button.first.click(timeout=2000)
                    await page.wait_for_timeout(1000)
                    break
            except Exception:
                pass

        page_numbers = await get_page_numbers(page)

        print("Detected page buttons:", page_numbers)

        if not page_numbers:
            await browser.close()
            raise RuntimeError(
                "Pagination buttons were not found."
            )

        max_page = max(page_numbers)

        for number in range(1, max_page + 1):
            if number > 1:
                success = await open_page_number(
                    page,
                    number
                )

                if not success:
                    continue

            print(f"Checking page {number}")

            await scroll_to_load(page)

            page_ads = await extract_ads(page)

            print(
                f"Page {number}: {len(page_ads)} ads"
            )

            all_ads.update(page_ads)

            print(
                f"Total unique ads so far: {len(all_ads)}"
            )

        await browser.close()

    return all_ads


async def main():
    all_ads = await get_all_ads()

    if not all_ads:
        raise RuntimeError(
            "No listings found. Check the browser log."
        )

    print("TOTAL LISTINGS FOUND:", len(all_ads))

    seen = load_seen()

    if seen is None:
        save_seen(set(all_ads.keys()))

        telegram_send(
            "Бот BidUSA обновил базу! 🚗\n"
            f"Запомнил {len(all_ads)} объявлений."
        )
        return

    if BASELINE_ONLY:
        seen.update(all_ads.keys())
        save_seen(seen)

        print("Baseline updated:", len(seen))

        telegram_send(
            "База BidUSA обновлена! 🚗\n"
            f"Всего запомнено: {len(seen)} объявлений.\n"
            "Старые объявления повторно отправляться не будут."
        )
        return

    new_ads = [
        ad for link, ad in all_ads.items()
        if link not in seen
    ]

    print("NEW LISTINGS:", len(new_ads))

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
            print("Photo sending failed:", error)
            telegram_send(message)

        seen.add(ad["url"])
        save_seen(seen)

        await asyncio.sleep(1)

    print("Finished successfully.")


if __name__ == "__main__":
    asyncio.run(main())

