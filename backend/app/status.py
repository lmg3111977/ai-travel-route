"""구글 businessStatus 확인(4_설계 정본 5번). 인터페이스 + 가짜 구현 + 실제 구현.

실제 구현은 Places API(New) Place Details에 필드 마스크 `businessStatus` 하나만 요청한다
(이 필드는 Place Details Pro 등급, 월 5,000건 무료 · 콘솔 일일 쿼터 GetPlace 150). 결과는 요청 중에만 쓰고 저장하지 않는다.
시험과 LLM_MODE·GOOGLE_MODE 기본값(fake)에서는 부르지 않는다.
"""
import asyncio
from typing import Protocol

DETAILS_URL = "https://places.googleapis.com/v1/places/{pid}"
CLOSED = ("CLOSED_TEMPORARILY", "CLOSED_PERMANENTLY")


class StatusChecker(Protocol):
    real_calls: bool  # 실제 구글 호출이면 True(rec_log.google_calls에 셈)

    async def check(self, google_place_id: str) -> str: ...


class FakeStatusChecker:
    """지정한 place_id만 그 상태, 나머지는 OPERATIONAL."""
    real_calls = False

    def __init__(self, statuses: dict[str, str] | None = None, delay_s: float = 0.0) -> None:
        self._statuses = statuses or {}
        self._delay = delay_s

    async def check(self, google_place_id: str) -> str:
        if self._delay:
            await asyncio.sleep(self._delay)
        return self._statuses.get(google_place_id, "OPERATIONAL")


class GooglePlaceStatus:
    real_calls = True  # rec_log.google_calls에 센다

    def __init__(self, api_key: str, timeout_s: float = 5.0, client=None) -> None:
        import httpx2

        self._key = api_key
        self._client = client or httpx2.AsyncClient(timeout=timeout_s)

    async def check(self, google_place_id: str) -> str:
        r = await self._client.get(DETAILS_URL.format(pid=google_place_id),
                                   headers={"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": "businessStatus"})
        r.raise_for_status()
        return r.json().get("businessStatus", "")
