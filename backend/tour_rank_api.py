import os
import requests
from dotenv import load_dotenv

load_dotenv()

TOUR_RANK_API_KEY = os.getenv("TOUR_RANK_API_KEY")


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
    return "".join(name.split()).lower()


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