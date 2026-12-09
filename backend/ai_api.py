import os
import requests
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

AI_SERVER_URL = os.getenv("AI_SERVER_URL")
AI_SERVICE_API_KEY = os.getenv("AI_SERVICE_API_KEY")
print("AI 인증 키 로드 여부:", bool(AI_SERVICE_API_KEY))

def optimize_itinerary(data):
    url = f"{AI_SERVER_URL}/api/v1/optimize-itinerary"

    headers = {
        "Authorization": f"Bearer {AI_SERVICE_API_KEY}"
    }

    response = requests.post(
        url,
        json=data,
        headers=headers,
        timeout=120
    )

    print("AI 응답 코드:", response.status_code)
    print("AI 응답 내용:", response.text)
    response.raise_for_status()

    return response.json()

def revise_itinerary(data):
    url = f"{AI_SERVER_URL}/api/v1/revise-itinerary"

    headers = {
        "Authorization": f"Bearer {AI_SERVICE_API_KEY}"
    }

    response = requests.post(
        url,
        json=data,
        headers=headers,
        timeout=120
    )

    if not response.ok:
        print("AI 응답 코드:", response.status_code)
        print("AI 오류 내용:", response.text)

    response.raise_for_status()

    return response.json()