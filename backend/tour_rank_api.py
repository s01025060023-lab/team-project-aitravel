import os
import requests
from dotenv import load_dotenv
from backend.tour_api import get_region_codes, get_sigungu_codes
load_dotenv()
import re

TOUR_RANK_API_KEY = os.getenv("TOUR_RANK_API_KEY")
TOUR_PROXY_URL = os.getenv("TOUR_PROXY_URL")


def get_rank_places(base_ym, area_cd, signgu_cd, page_no=1):
    url = "https://apis.data.go.kr/B551011/TarRlteTarService1/areaBasedList1"

    params = {
        "serviceKey": TOUR_RANK_API_KEY,
        "pageNo": page_no,
        "numOfRows": 100,
        "MobileOS": "ETC",
        "MobileApp": "AITravel",
        "baseYm": base_ym,
        "areaCd": area_cd,
        "signguCd": signgu_cd,
        "_type": "json"
    }

    if TOUR_PROXY_URL:
        params.pop("serviceKey", None)

        response = requests.get(
            f"{TOUR_PROXY_URL}/tour-proxy/areaBasedList1",
            params=params,
            headers={
                "X-Proxy-Token": os.getenv("TOUR_PROXY_TOKEN", "")
            },
            timeout=30
        )
    else:
        response = requests.get(url, params=params, timeout=15)

    response.raise_for_status()

    return response.json()

def get_all_rank_places(base_ym, area_cd, signgu_cd):
    all_items = []
    page_no = 1

    while True:
        data = get_rank_places(
            base_ym, area_cd, signgu_cd, page_no
        )

        body = data["response"]["body"]
        items = body.get("items", {})

        if isinstance(items, dict):
            items = items.get("item", [])

        if isinstance(items, dict):
            items = [items]

        if not items:
            break

        all_items.extend(items)

        total_count = int(body.get("totalCount", 0))

        if len(all_items) >= total_count:
            break

        page_no += 1

    return all_items


def calculate_related_ranks(items):
    place_stats = {}

    for item in items:
        name = item.get("rlteTatsNm")
        rank = item.get("rlteRank")

        if not name or not rank:
            continue

        rank = int(rank)

        if not 1 <= rank <= 50:
            continue

        if name not in place_stats:
            place_stats[name] = []

        place_stats[name].append(rank)

    result = {}

    for name, ranks in place_stats.items():
        result[name] = {
            "average_rank": sum(ranks) / len(ranks),
            "count": len(ranks)
        }

    return result


def normalize_name(name):
    name = name.lower()
    name = re.sub(r"\([^)]*\)", "", name)
    name = re.sub(r"\[[^\]]*\]", "", name)
    name = name.replace("sea life", "씨라이프")
    return "".join(name.split())


def match_related_ranks(places, rank_stats):
    normalized_stats = {
        normalize_name(name): stats
        for name, stats in rank_stats.items()
    }

    for place in places:
        name = normalize_name(place["name"])
        stats = normalized_stats.get(name)

        if stats:
            place["related_rank"] = round(
                stats["average_rank"]
            )
        else:
            place["related_rank"] = None

    return places
    
def get_rank_area_code(region_name):
    area_codes = {
        "서울": "11",
        "부산": "26",
        "대구": "27",
        "인천": "28",
        "광주": "29",
        "대전": "30",
        "울산": "31",
        "세종": "36",
        "경기": "41",
        "강원": "51",
        "충북": "43",
        "충남": "44",
        "전북": "52",
        "전남": "46",
        "경북": "47",
        "경남": "48",
        "제주": "50"
    }

    for name, code in area_codes.items():
        if region_name.startswith(name):
            return code

    return None

def get_rank_codes_from_address(address):
    if not address:
        return None, None

    parts = address.split()

    if len(parts) < 2:
        return None, None

    area_cd = get_rank_area_code(parts[0])

    if not area_cd:
        return None, None

    region_data = get_region_codes()
    regions = region_data["response"]["body"]["items"]["item"]

    for region in regions:
        if get_rank_area_code(region["name"]) != area_cd:
            continue

        data = get_sigungu_codes(region["code"])
        districts = data["response"]["body"]["items"]["item"]

        for district in districts:
            if district["name"] == parts[1]:
                code = str(district["code"])

                if len(code) == 3:
                    return area_cd, area_cd + code

                if len(code) == 5:
                    return area_cd, code

    return area_cd, None

def apply_related_ranks(places, base_ym, rank_cache):
    for place in places:
        area_cd, signgu_cd = get_rank_codes_from_address(
            place.get("address")
        )

        place["related_rank"] = None

        if not area_cd or not signgu_cd:
            continue

        key = (area_cd, signgu_cd)

        if key not in rank_cache:
            items = get_all_rank_places(
                base_ym, area_cd, signgu_cd
            )
            rank_cache[key] = calculate_related_ranks(items)

        match_related_ranks([place], rank_cache[key])

    return places