import uuid
from datetime import timedelta

import pytest
from pydantic import TypeAdapter, ValidationError

from app.contract import (
    ErrorCode,
    Event,
    RouteRequest,
    jst_today,
    new_rec_id,
)

VALID = {"duration": "full", "start_point": "namba", "budget": "mid",
         "companion": "solo", "themes": ["sight"], "lesser_known": "mid"}


def test_defaults_fill_city_and_date():
    req = RouteRequest(**VALID)
    assert req.city == "osaka"
    assert req.trip_date == jst_today() + timedelta(days=1)
    assert req.seed is None and req.turnstile_token is None


def test_old_start_time_is_accepted_and_ignored():
    # P1c(D-071 ⑩): 출발 시각 입력 없음. 옛 화면(한 배포 동안)이 보내도 거절하지 않고 버린다
    for v in ("10:00", "05:59", "아무 값"):
        req = RouteRequest(**VALID, start_time=v)
        assert "start_time" not in req.model_dump()


@pytest.mark.parametrize("patch", [
    # 3차 T1-2: 도시 코드 모양이 아닌 값만 계약이 거절한다('tokyo' 같은 비활성 도시는 main이 422 — test_multicity)
    {"city": "Tokyo!"},
    {"city": "x"},
    {"themes": []},
    {"themes": ["sight", "sight"]},
    {"themes": ["shopping"]},
    {"trip_date": "2000-01-01"},
    {"seed": -1},
    {"seed": 2**31},            # rec_log.seed는 int4 — 넘으면 추천은 되고 기록만 실패하던 문제(1차 독립 검토)
])
def test_invalid_requests_are_rejected(patch):
    with pytest.raises(ValidationError):
        RouteRequest(**{**VALID, **patch})


def test_seed_fits_int4():
    assert RouteRequest(**VALID, seed=2**31 - 1).seed == 2**31 - 1
    assert RouteRequest(**VALID, seed=0).seed == 0


def test_error_event_cap_field_is_optional():
    from app.contract import ErrorEvent
    assert ErrorEvent(code="DAILY_CAP").cap is None
    assert ErrorEvent(code="DAILY_CAP", cap="google").cap == "google"


def test_trip_date_window_is_today_to_90_days():
    today = jst_today()
    RouteRequest(**VALID, trip_date=today)
    RouteRequest(**VALID, trip_date=today + timedelta(days=90))
    with pytest.raises(ValidationError):
        RouteRequest(**VALID, trip_date=today + timedelta(days=91))


def test_events_are_discriminated_by_type():
    adapter = TypeAdapter(Event)
    ev = adapter.validate_python({
        "type": "place", "id": "pl_1", "name_ko": "a", "name_local": "b",
        "theme": "food", "lat": 34.6, "lng": 135.5,
        "badges": ["community_pick"], "price_band": None,
        "closed_unknown": False, "google_place_id": None})
    assert type(ev).__name__ == "PlaceEvent"
    assert "stay_min" not in ev.model_dump()  # P1c: 체류 없음
    with pytest.raises(ValidationError):  # P1c: 시간 때문에 빼는 일 없음 → reason 'time' 없음
        adapter.validate_python({"type": "place_removed", "id": "pl_1", "reason": "time"})
    with pytest.raises(ValidationError):
        adapter.validate_python({"type": "place", "id": "x", "badges": ["일관갤"]})
    with pytest.raises(ValidationError):
        adapter.validate_python({"type": "unknown"})


def test_error_codes_are_fixed():
    assert {c.value for c in ErrorCode} == {
        "RATE_LIMITED", "DAILY_CAP", "BOT_CHECK_FAILED", "INVALID_REQUEST",
        "NOT_ENOUGH_CANDIDATES", "UPSTREAM_TIMEOUT", "INTERNAL",
        "REC_NOT_FOUND"}  # BOT_CHECK_FAILED: S5 Turnstile(403), REC_NOT_FOUND: R2b 바꾸기(404)


def test_rec_id_is_uuidv7_and_time_ordered():
    a, b = new_rec_id(), new_rec_id()
    assert uuid.UUID(a).version == 7
    assert a != b
    assert a[:8] <= b[:8]  # 앞 48비트가 밀리초 시각


def test_leg_serializes_with_contract_name_from():
    from app.contract import Leg, RouteEvent
    leg = Leg(**{"from": "start", "to": "pl_1", "mode": "walk", "minutes": 5,
                 "meters": 400, "estimated": False})
    ev = RouteEvent(order=["pl_1"], legs=[leg])
    assert '"from":"start"' in ev.model_dump_json()
    assert "timeline" not in ev.model_dump_json()  # P1c: 시각 없는 순서표
    assert "from_" not in ev.model_dump_json()


# --- R2a exclude_ids ---

def test_exclude_ids_default_empty_and_deduplicated():
    assert RouteRequest(**VALID).exclude_ids == []
    assert RouteRequest(**VALID, exclude_ids=["pl_a", "pl_b", "pl_a"]).exclude_ids == ["pl_a", "pl_b"]


@pytest.mark.parametrize("bad", [[f"pl_x{i}" for i in range(41)], ["abc"], ["pl_"], ["pl_a b"], ["pl_" + "a" * 80]])
def test_exclude_ids_rejects_too_many_or_bad_format(bad):
    with pytest.raises(ValidationError):
        RouteRequest(**VALID, exclude_ids=bad)


def test_p2_fields_default_to_auto_city_and_walking_off():
    req = RouteRequest(**VALID)
    assert (req.base_city, req.range, req.less_walking) == ("auto", "city", False)
    req = RouteRequest(**VALID, base_city="osaka", range="near", less_walking=True)
    assert (req.base_city, req.range, req.less_walking) == ("osaka", "near", True)


@pytest.mark.parametrize("bad", [{"range": "anywhere"}, {"base_city": "도쿄"}, {"base_city": ""}, {"less_walking": "maybe"}])
def test_p2_fields_reject_unknown_values(bad):
    with pytest.raises(ValidationError):
        RouteRequest(**VALID, **bad)


def test_done_relaxed_defaults_to_empty_list():
    done = TypeAdapter(Event).validate_python({"type": "done", "rec_id": "x"})
    assert done.relaxed == []
    done = TypeAdapter(Event).validate_python({"type": "done", "rec_id": "x", "relaxed": ["radius", "count"]})
    assert done.relaxed == ["radius", "count"]
    with pytest.raises(ValidationError):
        TypeAdapter(Event).validate_python({"type": "done", "rec_id": "x", "relaxed": ["time"]})
