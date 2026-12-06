
import asyncio
import re
from playwright.async_api import async_playwright

URL = "https://bidusa.otomoto.pl/inventory"


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox"]
        )

        page = await browser.new_page(
            locale="pl-PL",
            viewport={"width": 1440, "height": 1000},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            )
        )

        page.on(
            "console",
            lambda msg: print(
                f"BROWSER CONSOLE [{msg.type}]: {msg.text[:500]}"
            )
            if msg.type == "error" else None
        )

        page.on(
            "pageerror",
            lambda error: print(f"PAGE ERROR: {error}")
        )

        print("=" * 60)
        print("BIDUSA DIAGNOSTIC START")
        print("=" * 60)

        try:
            response = await page.goto(
                URL,
                wait_until="domcontentloaded",
                timeout=90000
            )

            print(
                "HTTP STATUS:",
                response.status if response else "No response"
            )

        except Exception as error:
            print("NAVIGATION ERROR:", str(error))

        await page.wait_for_timeout(12000)

        print("\nCURRENT URL:")
        print(page.url)

        print("\nPAGE TITLE:")
        print(await page.title())

        print("\nPAGE TEXT:")
        try:
            body_text = await page.locator("body").inner_text(
                timeout=10000
            )
            print(body_text[:5000])
        except Exception as error:
            print("Cannot read page text:", error)

        print("\nPAGE LINKS:")

        links = await page.locator("a[href]").evaluate_all("""
        elements => elements.map(a => ({
            text: (a.innerText || a.getAttribute('aria-label') || '')
                .trim().replace(/\\s+/g, ' ').slice(0, 150),
            href: a.href
        }))
        """)

        print("TOTAL LINKS:", len(links))

        for item in links[:100]:
            print(
                "LINK:",
                item["text"],
                "|",
                item["href"]
            )

        print("\nPOSSIBLE CAR LISTING LINKS:")

        patterns = [
            r"oferta",
            r"ogloszenie",
            r"ad/",
            r"listing",
            r"vehicle",
            r"otomoto"
        ]

        matches = []

        for item in links:
            href = item["href"].lower()

            if any(re.search(pattern, href) for pattern in patterns):
                matches.append(item)

        print("MATCHING LINKS:", len(matches))

        for item in matches[:100]:
            print(
                "CAR LINK:",
                item["text"],
                "|",
                item["href"]
            )

        print("\nPAGINATION ELEMENTS:")

        pagination = await page.locator(
            "button, [role='button'], nav, [class*='pagination'], "
            "[class*='Pagination']"
        ).evaluate_all("""
        elements => elements.map(el => ({
            tag: el.tagName,
            text: (el.innerText || '').trim().slice(0, 200),
            className: String(el.className || '').slice(0, 200),
            ariaLabel: el.getAttribute('aria-label')
        }))
        """)

        for item in pagination[:80]:
            print(item)

        print("\nHTML KEYWORDS:")

        html = await page.content()

        for word in [
            "inventory",
            "listing",
            "vehicle",
            "oferta",
            "ogloszenie",
            "__NEXT_DATA__",
            "application/ld+json"
        ]:
            print(
                word,
                "FOUND" if word.lower() in html.lower() else "NOT FOUND"
            )

        print("\nHTML BEGINNING:")
        print(html[:5000])

        print("\nBIDUSA DIAGNOSTIC FINISHED")
        print("=" * 60)

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
