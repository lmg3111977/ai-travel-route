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


def test_defaults_fill_city_date_and_time():
    req = RouteRequest(**VALID)
    assert req.city == "osaka"
    assert req.trip_date == jst_today() + timedelta(days=1)
    assert req.start_time == "10:00"
    assert req.seed is None and req.turnstile_token is None


@pytest.mark.parametrize("patch", [
    {"city": "tokyo"},
    {"themes": []},
    {"themes": ["sight", "sight"]},
    {"themes": ["shopping"]},
    {"start_time": "05:59"},
    {"start_time": "20:01"},
    {"start_time": "9:00"},
    {"trip_date": "2000-01-01"},
    {"seed": -1},
    {"seed": 2**31},            # rec_log.seed는 int4 — 넘으면 추천은 되고 기록만 실패하던 문제(1차 독립 검토)
])
def test_invalid_requests_are_rejected(patch):
    with pytest.raises(ValidationError):
        RouteRequest(**{**VALID, **patch})


@pytest.mark.parametrize("duration,ok,bad", [("full", "14:00", "14:10"), ("half", "18:00", "18:10")])
def test_start_time_cap_depends_on_duration(duration, ok, bad):
    # D-043: 일정이 자정을 넘지 않도록 시작 시각 상한(하루 14:00·반나절 18:00)
    assert RouteRequest(**{**VALID, "duration": duration, "start_time": ok}).start_time == ok
    with pytest.raises(ValidationError) as e:
        RouteRequest(**{**VALID, "duration": duration, "start_time": bad})
    assert e.value.errors()[0]["loc"] == ("start_time",)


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
        "badges": ["community_pick"], "stay_min": 60, "price_band": None,
        "closed_unknown": False, "google_place_id": None})
    assert type(ev).__name__ == "PlaceEvent"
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
    ev = RouteEvent(order=["pl_1"], legs=[leg], timeline=[])
    assert '"from":"start"' in ev.model_dump_json()
    assert "from_" not in ev.model_dump_json()


# --- R2a exclude_ids ---

def test_exclude_ids_default_empty_and_deduplicated():
    assert RouteRequest(**VALID).exclude_ids == []
    assert RouteRequest(**VALID, exclude_ids=["pl_a", "pl_b", "pl_a"]).exclude_ids == ["pl_a", "pl_b"]


@pytest.mark.parametrize("bad", [[f"pl_x{i}" for i in range(41)], ["abc"], ["pl_"], ["pl_a b"], ["pl_" + "a" * 80]])
def test_exclude_ids_rejects_too_many_or_bad_format(bad):
    with pytest.raises(ValidationError):
        RouteRequest(**VALID, exclude_ids=bad)
