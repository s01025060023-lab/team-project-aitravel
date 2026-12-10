from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI
from backend.tour_api import get_places, get_region_codes, get_nearby_places
from backend.odsay_api import get_transit_route
from backend.tour_rank_api import get_rank_places
import os
from dotenv import load_dotenv
from backend.naver_directions import get_car_route
load_dotenv()
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from backend.place_search_api import search_places
ODSAY_API_KEY = os.getenv("ODSAY_API_KEY")
from backend.geocoding_api import geocode_address
from fastapi import HTTPException
from backend.tour_rank_api import (
    get_all_rank_places,
    calculate_related_ranks,
    match_related_ranks
)
from backend.ai_api import optimize_itinerary, revise_itinerary
from backend.tour_rank_api import apply_related_ranks

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

class TripRequest(BaseModel): #프론트 스키마
    destination: str
    startDate: str
    endDate: str
    styles: list[str]
    disliked: str
    transport: str
    startPlace: str = ""
    endPlace: str = ""
    startTime: str = ""
    endTime: str = ""

# AI 장소 스키마
class Location(BaseModel):
    id: int
    name: str
    latitude: float
    longitude: float
    style: str
    address: Optional[str] = None
    rank: Optional[int] = 999

    related_rank: Optional[int] = Field(
        default=None,
        ge=1,
        le=50,
        description="연관 관광지 API에서 현재 기준 장소를 바탕으로 받은 순위",
    )


# AI 여행 선호 조건 스키마
class ItineraryPreferences(BaseModel):
    styles: List[str] = Field(default_factory=list)
    transport: str = "TRANSIT"


# AI 요청 스키마
class ItineraryRequest(BaseModel):
    destination: str
    startDate: str
    endDate: str
    startTime: str = "09:00"
    endTime: str = "21:00"

    styles: List[str] = Field(default_factory=list)
    disliked: Optional[str] = ""
    transport: str = "TRANSIT"
    people: int = 1
    budget: int = 0
    startPlace: Optional[str] = ""
    endPlace: Optional[str] = ""

    startLocation: Location = Field(
        description="필수 출발 위치의 좌표 정보",
    )

    endLocation: Optional[Location] = Field(
        default=None,
        description="종료 위치의 좌표 정보",
    )

    locations: List[Location] = Field(
        default_factory=list,
        description="백엔드가 수집해 전달한 일정 후보 장소 목록",
    )


class RouteSegment(BaseModel):
    transport_mode: str
    line_name: Optional[str] = None
    start_name: Optional[str] = None
    end_name: Optional[str] = None
    duration_minutes: int = 0
    distance_meters: Optional[float] = None
    station_count: Optional[int] = None
    direction: Optional[str] = None
    instruction: Optional[str] = None
    start_latitude: Optional[float] = None
    start_longitude: Optional[float] = None
    end_latitude: Optional[float] = None
    end_longitude: Optional[float] = None


class TravelRouteInfo(BaseModel):
    transport_mode: str
    duration_minutes: int
    distance_meters: Optional[float] = None
    transfer_count: Optional[int] = None
    route_source: str
    segments: List[RouteSegment] = Field(default_factory=list)

# AI 일정 타임라인 항목 스키마
class ScheduleItem(BaseModel):
    location: Location
    arrival_time: str
    departure_time: str
    stay_duration_minutes: int
    wait_time_minutes: int
    travel_time_from_prev_minutes: int
    estimated_rating: float
    route_from_prev: Optional[TravelRouteInfo] = Field(
        default=None,
        description="이전 장소에서 현재 장소까지의 선택된 경로 상세. 하루 첫 장소는 출발지 기준",
    )


# AI 일자별 스케줄 스키마
class DaySchedule(BaseModel):
    day: int
    date: str
    schedule: List[ScheduleItem]


# AI 응답 스키마
class ItineraryResponse(BaseModel):
    days: List[DaySchedule]
    total_locations: int
    total_travel_time_minutes: int

class FixedVisit(BaseModel):
    day: int = Field(ge=1)
    location: Location
    arrival_time: str = Field(description="HH:MM")
    departure_time: Optional[str] = Field(
        default=None,
        description="HH:MM; omitted to use the estimated visit duration"
    )
    allow_repeat: bool = Field(
        default=False,
        alias="allowRepeat",
        description="사용자가 같은 장소의 반복 방문을 명시적으로 원하는 경우 true"
    )
    nearby_candidates: List[Location] = Field(
        default_factory=list,
        alias="nearbyCandidates",
    )


class ItineraryRevisionRequest(BaseModel):
    itinerary_request: ItineraryRequest = Field(
        alias="itineraryRequest"
    )
    current_itinerary: ItineraryResponse = Field(
        alias="currentItinerary"
    )
    regenerate_from_day: int = Field(
        ge=1,
        alias="regenerateFromDay"
    )
    regenerate_scope: str = Field(
        default="DAY",
        alias="regenerateScope",
        description="DAY: 지정한 하루만, FROM_TIME: 지정 시간 이후 전 일정, TRIP: 전체 일정"
    )
    regenerate_from_time: Optional[str] = Field(
        default=None,
        alias="regenerateFromTime",
        description="HH:MM; preserve earlier visits on this day"
    )
    fixed_visits: List[FixedVisit] = Field(
        default_factory=list,
        alias="fixedVisits"
    )
    excluded_location_ids: List[int] = Field(
        default_factory=list,
        alias="excludedLocationIds"
    )

    model_config = ConfigDict(populate_by_name=True)

def convert_to_locations(places, style):
    locations = []

    for index, place in enumerate(places, start=1):
        if not place.get("latitude") or not place.get("longitude"):
            continue

        location = Location(
            id=index,
            name=place["name"],
            latitude=float(place["latitude"]),
            longitude=float(place["longitude"]),
            style=style,
            address=place.get("address"),
            rank=999,
            related_rank=place.get("related_rank")
        )

        locations.append(location)

    return locations

def prepare_ai_locations(trip: TripRequest):
    all_locations = []
    next_id = 1
    rank_cache = {}

    for style in trip.styles:
        places = get_places(trip.destination, style)

        places = apply_related_ranks(
            places, "202609", rank_cache
        )

        converted = convert_to_locations(places, style)

        for location in converted:
            location.id = next_id
            next_id += 1
            all_locations.append(location)
    from collections import Counter

    print("전체 후보 개수:", len(all_locations))
    print("유형별 후보 개수:", Counter(
        loc.style for loc in all_locations
    ))

    return all_locations

def expand_revision_locations(request: ItineraryRevisionRequest):
    trip = request.itinerary_request
    locations = trip.locations

    def location_key(location):
        return (
            location.name.strip(),
            round(location.latitude, 5),
            round(location.longitude, 5)
        )

    seen = {location_key(loc) for loc in locations}

    next_id = max(
        [0]
        + [loc.id for loc in locations]
        + [visit.location.id for visit in request.fixed_visits]
        + request.excluded_location_ids
    ) + 1

    for visit in request.fixed_visits:
        added = visit.location
        key = location_key(added)

        # 기존 후보에 있는 장소라면 재검색하지 않음
        if key in seen:
            continue

        # 추가한 장소별 주변 후보 중복 방지
        nearby_seen = seen.copy()
        nearby_seen.add(key)
        visit.nearby_candidates = []

        # 추가한 장소 주변의 후보 검색
        for style in trip.styles:
            places = get_nearby_places(
                added.latitude,
                added.longitude,
                style
            )

            converted = convert_to_locations(places, style)

            for location in converted:
                key = location_key(location)

                if key in nearby_seen:
                    continue

                location.id = next_id
                next_id += 1

                visit.nearby_candidates.append(location)
                nearby_seen.add(key)

    return request

def prepare_start_location(trip: TripRequest):
    query = trip.startPlace.strip()

    if not query:
        raise HTTPException(
            status_code=400,
            detail="출발지를 입력해주세요."
        )

    results = geocode_address(query)

    if not results:
        results = search_places(query)

    if not results:
        raise HTTPException(
            status_code=404,
            detail="출발지를 찾을 수 없습니다."
        )

    place = results[0]

    return Location(
        id=0,
        name=place.get("name", query),
        latitude=place["latitude"],
        longitude=place["longitude"],
        style="출발지",
        address=place.get("address"),
        rank=999
    )

def prepare_end_location(trip: TripRequest):
    end_place = (trip.endPlace or "").strip()

    if not end_place:
        return None

    results = geocode_address(end_place)

    if not results:
        results = search_places(end_place)

    if not results:
        raise HTTPException(
            status_code=404,
            detail="종료 장소를 찾을 수 없습니다."
        )

    place = results[0]

    return Location(
        id=-1,
        name=place["name"],
        latitude=float(place["latitude"]),
        longitude=float(place["longitude"]),
        style="종료지",
        address=place.get("address"),
        rank=999
    )

def prepare_ai_request(trip: TripRequest): #ai로 전송할 데이터
    locations = prepare_ai_locations(trip)


    return ItineraryRequest(
        destination=trip.destination,
        startDate=trip.startDate,
        endDate=trip.endDate,
        startTime=trip.startTime or "09:00",
        endTime=trip.endTime or "21:00",
        styles=trip.styles,
        disliked=trip.disliked,
        transport={
     "자동차": "DRIVING",
     "대중교통": "TRANSIT",
     "도보": "WALK"
        }.get(trip.transport, trip.transport),
        startPlace=trip.startPlace,
        endPlace=trip.endPlace,
        startLocation=prepare_start_location(trip),
        endLocation=prepare_end_location(trip),
        locations=locations
    )

@app.post("/test-ai-request")
def test_ai_request(trip: TripRequest):
    return prepare_ai_request(trip)

@app.post("/trips") #프론트 fastapi
def create_trip(trip: TripRequest):

    ai_request = prepare_ai_request(trip)
    result = optimize_itinerary(
        ai_request.model_dump(mode="json")
    )

    return {
        "destination": trip.destination,
        "startDate": trip.startDate,
        "endDate": trip.endDate,
        "styles": trip.styles,
        "disliked": trip.disliked,
        "transport": trip.transport,
        "startPlace": trip.startPlace,
        "endPlace": trip.endPlace,
        "startTime": trip.startTime,
        "endTime": trip.endTime,
        "itinerary": result
    }
    
@app.get("/")
def home():
    return {"message": "AI Travel Backend"}

@app.get("/places")
def places(destination: str, style: str):
    return get_places(destination, style)

@app.get("/transit")
def transit(sx: float, sy: float, ex: float, ey: float):
    return get_transit_route(sx, sy, ex, ey)

@app.get("/places-transit")
def places_transit(sx: float, sy: float):
    places = get_places()

    end = places[0]

    route = get_transit_route(
        sx,
        sy,
        end["longitude"],
        end["latitude"]
    )

    return {
        "start": "사용자 위치",
        "end": end["name"],
        "transit": route
    }

@app.get("/rank")
def rank(base_ym: str, area_cd: str, signgu_cd: str):
    return get_rank_places(base_ym, area_cd, signgu_cd)

@app.get("/region-codes")
def region_codes():
    return get_region_codes()

@app.get("/car-route")
def car_route(sx: float, sy: float, ex: float, ey: float):
    return get_car_route(sx, sy, ex, ey)


@app.get("/places-car-route")
def places_car_route(destination: str, style: str):
    places = get_places(destination, style)

    if len(places) < 2:
        return {"message": "장소가 2개 미만입니다.", "places": places}

    start = places[0]
    end = places[1]

    route = get_car_route(
        float(start["longitude"]),
        float(start["latitude"]),
        float(end["longitude"]),
        float(end["latitude"])
    )

    return {
        "places": [start, end],
        "carRoute": route
    }


@app.post("/places-by-styles")
def places_by_styles(trip: TripRequest):
    results = []

    for priority, style in enumerate(trip.styles, start=1):
        places = get_places(trip.destination, style)

        results.append({
            "priority": priority,
            "style": style,
            "places": places
        })

    return {
        "destination": trip.destination,
        "disliked": trip.disliked,
        "results": results
    }


import requests

@app.get("/test-network")
def test_network():
    urls = {
        "google": "https://www.google.com",
        "tour_api": "https://apis.data.go.kr/B551011/KorService2/areaBasedList2"
    }

    results = {}

    for name, url in urls.items():
        try:
            response = requests.get(url, timeout=5)
            results[name] = {
                "status": response.status_code
            }
        except requests.exceptions.RequestException as e:
            results[name] = {
                "error": type(e).__name__
            }

    return results

import os
import requests
from fastapi import Request, HTTPException

@app.get("/tour-proxy/{endpoint}")
def tour_proxy(endpoint: str, request: Request):

    # 허용된 관광공사 API만 중계
    allowed = {"ldongCode2", "areaBasedList2", "areaBasedList1", "locationBasedList2"}

    if endpoint not in allowed:
        raise HTTPException(status_code=404)

    # 비밀 토큰 확인
    expected_token = os.getenv("TOUR_PROXY_TOKEN")
    received_token = request.headers.get("X-Proxy-Token")

    if not expected_token or not received_token:
        raise HTTPException(status_code=403)

    import hmac
    if not hmac.compare_digest(received_token, expected_token):
        raise HTTPException(status_code=403)

    # 관광공사 API 호출
    params = dict(request.query_params)

    if endpoint == "areaBasedList1":
        url = f"https://apis.data.go.kr/B551011/TarRlteTarService1/{endpoint}"
        params["serviceKey"] = os.getenv("TOUR_RANK_API_KEY")
    else:
        url = f"https://apis.data.go.kr/B551011/KorService2/{endpoint}"
        params["serviceKey"] = os.getenv("TOUR_API_KEY")

    if not params["serviceKey"]:
        raise HTTPException(status_code=503, detail="API key not configured")

    try:
        response = requests.get(
            url,
            params=params,
            timeout=25
        )
        response.raise_for_status()
        return response.json()

    except requests.RequestException as e:
        print("관광공사 API 오류 유형:", type(e).__name__)

        if e.response is not None:
            print("응답 상태 코드:", e.response.status_code)
            print("응답 내용:", e.response.text)
        raise HTTPException(
            status_code=502,
            detail="Tourism API request failed"
        )

@app.get("/places/search")
def place_search(query: str):
    return search_places(query)

@app.get("/geocoding")
def geocoding(query: str):
    return geocode_address(query)
@app.post("/test-ai-request")
def test_ai_request(trip: TripRequest):
    return prepare_ai_request(trip)
@app.get("/test-related-rank")
def test_related_rank():
    places = [{"name": "해운대해수욕장"}]

    items = get_all_rank_places(
        "202609", "26", "26350"
    )

    rank_stats = calculate_related_ranks(items)

    return match_related_ranks(places, rank_stats)
    
@app.post("/test-ai-optimize")
def test_ai_optimize(trip: TripRequest):
    ai_request = prepare_ai_request(trip)

    result = optimize_itinerary(
        ai_request.model_dump(mode="json")
    )

    return result

@app.post("/trips/revise")
def revise_trip(request: ItineraryRevisionRequest):
    print("기존 후보 개수:", len(request.itinerary_request.locations))

    request = expand_revision_locations(request)

    print("추가 후 후보 개수:", len(request.itinerary_request.locations))

    payload = request.model_dump(mode="json", by_alias=True)

    print("startTime:", payload["itineraryRequest"]["startTime"], flush=True)
    print("endTime:", payload["itineraryRequest"]["endTime"], flush=True)
    print("regenerateFromTime:", payload["regenerateFromTime"], flush=True)

    for visit in payload["fixedVisits"]:
        candidates = visit.get("nearbyCandidates", [])

        print("고정 장소:", visit["location"]["name"], flush=True)
        print("주변 후보 개수:", len(candidates), flush=True)

        for candidate in candidates:
            print("주변 후보:", candidate["name"], flush=True)

    result = revise_itinerary(payload)

    return result