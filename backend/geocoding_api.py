import os
import requests
from dotenv import load_dotenv

load_dotenv()

NAVER_CLIENT_ID = os.getenv("NAVER_CLIENT_ID")
NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET")


def geocode_address(query: str):
    url = "https://maps.apigw.ntruss.com/map-geocode/v2/geocode"

    headers = {
        "x-ncp-apigw-api-key-id": NAVER_CLIENT_ID,
        "x-ncp-apigw-api-key": NAVER_CLIENT_SECRET
    }

    params = {
        "query": query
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

    for item in data.get("addresses", []):
        places.append({
            "address": item.get("roadAddress") or item.get("jibunAddress"),
            "latitude": float(item["y"]),
            "longitude": float(item["x"])
        })

    return places