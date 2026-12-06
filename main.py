
import requests
import re
import json

from bs4 import BeautifulSoup
from urllib.parse import urljoin

URL = "https://bidusa.otomoto.pl/inventory"

headers = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8",
}

response = requests.get(URL, headers=headers, timeout=40)

print("HTTP:", response.status_code)

response.raise_for_status()

soup = BeautifulSoup(response.text, "html.parser")

print("\nHTML listing links:",
      len(set(
          urljoin(URL, a.get("href"))
          for a in soup.select('a[href*="/oferta/"]')
          if a.get("href")
      )))

scripts = soup.find_all("script")

print("\nTOTAL SCRIPTS:", len(scripts))

for script in scripts:
    script_id = script.get("id", "")
    content = script.string or script.get_text()

    if not content:
        continue

    if "__NEXT_DATA__" in script_id or script_id == "__NEXT_DATA__":
        print("\nFOUND NEXT DATA")
        print("Script ID:", script_id)
        print("Script size:", len(content))

        try:
            data = json.loads(content)

            text = json.dumps(data, ensure_ascii=False)

            links = set(re.findall(
                r'https?://[^" ]+/oferta/[^" ]+|/[^" ]*/oferta/[^" ]+',
                text
            ))

            print("Listing URLs in NEXT DATA:", len(links))

            for link in list(links)[:15]:
                print(link)

            for word in [
                "totalCount",
                "pageCount",
                "total",
                "pagination",
                "advertisements",
                "vehicles",
                "offers"
            ]:
                print(
                    f"{word}:",
                    text.find(word)
                )

        except Exception as error:
            print("JSON parsing error:", error)

    elif "/oferta/" in content or "inventory" in content.lower():
        print(
            "\nOTHER SCRIPT:",
            script_id,
            "SIZE:",
            len(content),
            "LISTING REFERENCES:",
            content.count("/oferta/")
        )

print("\nDIAGNOSTIC FINISHED")
