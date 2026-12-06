
import requests
import json
from bs4 import BeautifulSoup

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
script = soup.find("script", id="__NEXT_DATA__")
data = json.loads(script.string or script.get_text())

page_props = data["props"]["pageProps"]
state = page_props["urqlState"]

print("\nPAGE PROPS KEYS:")
print(list(page_props.keys()))

print("\nURQL ENTRIES:")

for key, entry in state.items():
    if not isinstance(entry, dict):
        continue

    result = entry.get("data")

    if not isinstance(result, dict):
        continue

    published = result.get("publishedAds")

    if not isinstance(published, dict):
        continue

    ads = published.get("ads", [])

    print("\nCACHE KEY:", key)
    print("HAS NEXT:", entry.get("hasNext"))
    print("PUBLISHED ADS KEYS:", list(published.keys()))
    print("ADS COUNT:", len(ads))

    if ads:
        print("\nFIRST AD:")
        print(json.dumps(ads[0], ensure_ascii=False)[:2500])

        print("\nLAST AD:")
        print(json.dumps(ads[-1], ensure_ascii=False)[:1500])

    print("\nOTHER PAGINATION DATA:")
    for k, v in published.items():
        if k != "ads":
            print(k, "=", str(v)[:1000])

    print("\nEND OF FOUND DATA")

print("\nDONE")

