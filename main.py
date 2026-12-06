
import requests
import json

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

from bs4 import BeautifulSoup

soup = BeautifulSoup(response.text, "html.parser")
script = soup.find("script", id="__NEXT_DATA__")

if not script:
    raise RuntimeError("NEXT_DATA not found")

data = json.loads(script.string or script.get_text())

found = []

def walk(obj, path="$"):
    if isinstance(obj, dict):
        # Ищем объекты с URL объявления.
        text = json.dumps(obj, ensure_ascii=False)

        if "/oferta/" in text:
            keys = list(obj.keys())

            url_keys = [
                key for key, value in obj.items()
                if isinstance(value, str) and "/oferta/" in value
            ]

            if url_keys:
                found.append((path, keys, url_keys, obj))

        for key, value in obj.items():
            walk(value, path + "." + str(key))

    elif isinstance(obj, list):
        if len(obj) >= 5:
            print(
                "ARRAY:",
                path,
                "| LENGTH:",
                len(obj)
            )

        for index, value in enumerate(obj):
            walk(value, path + f"[{index}]")


walk(data)

print("\nOBJECTS WITH LISTING URLS:", len(found))

for path, keys, url_keys, obj in found[:12]:
    print("\nPATH:", path)
    print("KEYS:", keys[:40])
    print("URL FIELDS:", url_keys)

    for key in url_keys:
        print("URL:", obj[key])

    print(
        "OBJECT PREVIEW:",
        json.dumps(obj, ensure_ascii=False)[:1200]
    )

print("\nDIAGNOSTIC FINISHED")

