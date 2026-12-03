import os
import re
import requests
from dotenv import load_dotenv
from pathlib import Path
import html

load_dotenv(Path(__file__).with_name(".env"))

CLIENT_ID = os.getenv("NAVER_SEARCH_CLIENT_ID")
CLIENT_SECRET = os.getenv("NAVER_SEARCH_CLIENT_SECRET")


def search_places(query: str):
    url = "https://naverapihub.apigw.ntruss.com/search/v1/local"

    headers = {
        "X-NCP-APIGW-API-KEY-ID": CLIENT_ID,
        "X-NCP-APIGW-API-KEY": CLIENT_SECRET
    }

    params = {
        "query": query,
        "display": 5,
        "start": 1,
        "format": "json"
    }

    response = requests.get(
        url,
        headers=headers,
        params=params,
        timeout=10
    )

    response.raise_for_status()

    data = response.json()
    places = []

    for item in data.get("items", []):
        places.append({
            "name": html.unescape(re.sub(r"<[^>]+>", "", item["title"])),
            "address": item.get("roadAddress") or item.get("address"),
            "latitude": float(item["mapy"]) / 10000000,
            "longitude": float(item["mapx"]) / 10000000
        })

    return places