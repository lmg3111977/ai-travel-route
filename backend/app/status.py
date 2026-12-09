"""구글 businessStatus 확인 — D-068부터 매일 작업(app/jobs.py)이 폐업 신고 장소에만 쓴다(추천·바꾸기는 부르지 않음).

Places API(New) Place Details에 필드 마스크 `businessStatus` 하나만 요청한다
(Place Details Pro 등급, 월 5,000건 무료 · 콘솔 일일 쿼터 GetPlace 150). 결과는 판단에만 쓰고 저장하지 않는다(D-025).
GOOGLE_MODE가 live일 때만 만든다.
"""

DETAILS_URL = "https://places.googleapis.com/v1/places/{pid}"


class GooglePlaceStatus:
    def __init__(self, api_key: str, timeout_s: float = 5.0, client=None) -> None:
        import httpx2

        self._key = api_key
        self._client = client or httpx2.AsyncClient(timeout=timeout_s)

    async def check(self, google_place_id: str) -> str:
        """businessStatus. 구글에 그 장소가 없으면(404) "NOT_FOUND", 그 밖의 오류는 예외(매일 작업이 멈추고 알림)."""
        r = await self._client.get(DETAILS_URL.format(pid=google_place_id),
                                   headers={"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": "businessStatus"})
        if r.status_code == 404:
            return "NOT_FOUND"
        r.raise_for_status()
        return r.json().get("businessStatus", "")
