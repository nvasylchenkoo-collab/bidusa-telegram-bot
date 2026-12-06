
import requests
import json
from bs4 import BeautifulSoup

URL = "https://bidusa.otomoto.pl/inventory"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8",
}


def main():
    response = requests.get(
        URL,
        headers=HEADERS,
        timeout=40
    )

    print("HTTP:", response.status_code)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    script = soup.find("script", id="__NEXT_DATA__")

    if not script:
        raise RuntimeError("NEXT_DATA not found")

    root = json.loads(script.string or script.get_text())

    props = root["props"]["pageProps"]
    state = props.get("urqlState", {})

    print("\nINVENTORY:", props.get("inventory"))
    print("URQL ENTRIES:", len(state))

    found = False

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

        found = True
        ads = published.get("ads", [])

        print("\n========== FOUND ADS ==========")
        print("CACHE KEY:", key)
        print("HAS NEXT:", entry.get("hasNext"))
        print("TOTAL:", published.get("total"))

        print(
            "PAGE INFO:",
            json.dumps(
                published.get("pageInfo"),
                ensure_ascii=False,
                indent=2
            )
        )

        print("ADS COUNT:", len(ads))

        if ads:
            print("\nFIRST AD:")
            print(
                json.dumps(
                    ads[0],
                    ensure_ascii=False,
                    indent=2
                )[:2500]
            )

            print("\nLAST AD:")
            print(
                json.dumps(
                    ads[-1],
                    ensure_ascii=False,
                    indent=2
                )[:1500]
            )

    if not found:
        print("PUBLISHED ADS NOT FOUND")

    print("\nDIAGNOSTIC FINISHED")


if __name__ == "__main__":
    main()

