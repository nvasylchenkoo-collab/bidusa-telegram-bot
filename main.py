
import requests
import json
from bs4 import BeautifulSoup

url = "https://bidusa.otomoto.pl/inventory"

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
}

response = requests.get(url, headers=headers, timeout=40)
print("HTTP:", response.status_code)
response.raise_for_status()

soup = BeautifulSoup(response.text, "html.parser")
script = soup.find("script", id="__NEXT_DATA__")
root = json.loads(script.string or script.get_text())

props = root["props"]["pageProps"]

print("\nINVENTORY TYPE:", type(props.get("inventory")).__name__)
print("INVENTORY:", str(props.get("inventory"))[:2000])

state = props.get("urqlState", {})
print("\nURQL TYPE:", type(state).__name__)
print("URQL ENTRIES:", len(state))

for key, entry in state.items():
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

    if not isinstance(published, dict):
        continue

    ads = published.get("ads", [])

    print("\nFOUND ADS!")
    print("CACHE KEY:", key)
    print("HAS NEXT:", entry.get("hasNext"))
    print("PUBLISHED KEYS:", list(published.keys()))
    print("ADS COUNT:", len(ads))

    if ads:
        print("FIRST AD:", json.dumps(ads[0], ensure_ascii=False)[:1500])
        print("LAST AD:", json.dumps(ads[-1], ensure_ascii=False)[:1000])

print("\nFINISHED")

