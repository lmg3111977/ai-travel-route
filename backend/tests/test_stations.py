"""R5 역 데이터: 적재 스크립트(네트워크·DB 없이 손 견본), station 스키마, 역 fixture와 저장소 읽기 경로, 노선 비교."""
import json
import re

import pytest

from app import repo as repo_mod, routing
from app.repo import STATION_FIXTURE_PATH, DbRepository, FixtureRepository, FIXTURE_PATH, StationRow
from tests.test_ingest import BACKEND, common, load

bs = load("build_stations")


def raw(gid, name, lat=34.6672, lng=135.4978, cls="railway_station", ko=None, tags=None):
    return {"id": gid, "class": cls, "name": name, "common": {"ko": ko} if ko else None,
            "source_tags": tags or {}, "lat": lat, "lng": lng}


def test_parse_lines_splits_network_and_ksj_with_parentheses():
    tags = {"network": "阪急電鉄京都本線;阪急電鉄宝塚本線", "KSJ2:LIN": "1号線(御堂筋線)"}
    assert bs.parse_lines(tags) == ["阪急電鉄京都本線", "阪急電鉄宝塚本線", "1号線", "御堂筋線"]
    assert bs.parse_lines({"railway": "station"}) == [] and bs.parse_lines(None) == []
    assert bs.parse_lines({"KSJ2:LIN": "本線", "network": "阪神電気鉄道本線"}) == ["阪神電気鉄道本線"]  # 일반 이름은 뺌
    assert bs.parse_lines({"network": "南海電鉄;南海本線"}) == ["南海本線"]  # 회사 이름은 뺌


def test_parse_lines_adds_line_code_from_station_number():
    assert bs.parse_lines({"ref": "M21;Y16"}) == ["ref:M", "ref:Y"]
    assert bs.parse_lines({"ref": "JR-O11", "KSJ2:LIN": "大阪環状線"}) == ["大阪環状線", "ref:JR-O"]
    assert bs.parse_lines({"ref": "HN-24"}) == ["ref:HN"] and bs.parse_lines({"ref": "12"}) == []
    assert routing.same_line(["ref:M"], ["ref:M", "ref:Y"]) and routing.same_line(["ref:M"], ["ref:HM"]) is False


def test_to_station_maps_names_lines_and_stable_id():
    s = bs.to_station(raw("g1", "大阪難波", ko="오사카난바", tags={"KSJ2:LIN": "近鉄難波線"}))
    assert s == {"id": bs.station_id("g1"), "gers_id": "g1", "city": "osaka", "name_ja": "大阪難波",
                 "name_ko": "오사카난바", "lat": 34.6672, "lng": 135.4978, "lines": ["近鉄難波線"]}
    assert s["id"].startswith("st_") and bs.station_id("g1") == bs.station_id("g1") != bs.station_id("g2")


def test_filter_keeps_bbox_named_stations_and_drops_near_duplicates():
    rows = [raw("a", "難波"), raw("b", "難波", lat=34.6673),           # 같은 이름·노선 약 11m → 중복
            raw("c", "難波", tags={"network": "四つ橋線"}),              # 노선이 다르면 다른 역(같은 이름 다른 노선)
            raw("d", "京都", lat=35.0, lng=135.76),                       # bbox 밖
            raw("e", "", lat=34.67), raw("f", "platform", cls="platform")]
    kept, stats = bs.filter_rows(rows)
    assert [s["gers_id"] for s in kept] == ["a", "c"]
    assert stats == {"fetched": 6, "in_bbox": 4, "no_name": 1, "duplicate": 1, "rows": 2}


def test_fixture_rows_keep_all_stations_with_route_fields():
    near = bs.to_station(raw("n", "難波"))
    far = bs.to_station(raw("f", "堺", lat=34.58, lng=135.47))   # 출발 지점에서 멀어도 넣는다(DB와 같은 범위)
    rows = bs.fixture_rows([near, far])
    assert [r["id"] for r in rows] == [near["id"], far["id"]]
    assert set(rows[0]) == {"id", "name_ja", "name_ko", "lat", "lng", "lines"}


def test_main_refuses_to_write_when_nothing_parsed(monkeypatch, tmp_path):
    out = tmp_path / "stations.json"
    monkeypatch.setattr(bs, "fetch_rows", lambda release, city: [])
    monkeypatch.setattr(bs, "fixture_path", lambda city: out)
    with pytest.raises(SystemExit, match="중단"):
        bs.main(["--fixture"])
    assert not out.exists()


def test_upsert_sql_matches_station_columns():
    sql = (BACKEND / "migrations" / "0001_baseline.sql").read_text(encoding="utf-8")
    table = re.search(r"CREATE TABLE IF NOT EXISTS station \((.*?)\n\);", sql, re.S).group(1)
    for col in ("id", "city", "name_ja", "name_ko", "geom", "lines", "gers_id", "updated_at"):
        assert re.search(rf"^\s+{col}\s", table, re.M), col
        assert col in bs.UPSERT_SQL, col
    assert "ALTER TABLE station ENABLE ROW LEVEL SECURITY;" in sql


def test_station_fixture_is_valid_and_in_bbox():
    data = json.loads(STATION_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert "OpenStreetMap" in data["source"]
    ids = [s["id"] for s in data["stations"]]
    assert len(ids) >= 30 and len(ids) == len(set(ids))
    for s in data["stations"]:
        assert s["id"].startswith("st_") and s["name_ja"] and common.in_bbox(s["lat"], s["lng"])


def test_fixture_repository_reads_stations_by_city():
    repo = FixtureRepository(FIXTURE_PATH)
    sts = repo.stations("osaka")
    assert sts and all(isinstance(s, StationRow) for s in sts)
    assert repo.stations("tokyo") == []


class FakeConn:
    def __init__(self, rows=None, error=None):
        self.rows, self.error, self.calls = rows, error, 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        self.calls += 1
        if self.error:
            raise self.error
        return self

    def fetchall(self):
        return self.rows


@pytest.mark.parametrize("conn", [FakeConn(error=RuntimeError('relation "station" does not exist')),
                                  FakeConn(rows=[])])
def test_db_stations_fall_back_to_fixture_when_table_missing_or_empty(monkeypatch, conn):
    repo = DbRepository("postgresql://unused")
    monkeypatch.setattr(repo, "_connect", lambda: conn)
    assert repo.stations("osaka") == FixtureRepository(FIXTURE_PATH).stations("osaka")
    repo.stations("osaka")
    assert conn.calls == 2  # 대체는 캐시하지 않는다(적재 뒤 바로 DB로)


def test_db_stations_are_read_once_and_cached(monkeypatch):
    conn = FakeConn(rows=[("st_1", "難波", "난바", 34.66, 135.50, ["御堂筋線"])])
    repo = DbRepository("postgresql://unused")
    monkeypatch.setattr(repo, "_connect", lambda: conn)
    assert repo.stations("osaka") == [StationRow("st_1", "難波", "난바", 34.66, 135.50, ("御堂筋線",))]
    repo.stations("osaka")
    assert conn.calls == 1


@pytest.mark.parametrize("a, b, expected", [
    (["御堂筋線"], ["大阪市営地下鉄御堂筋線"], True),
    (["阪急電鉄京都本線"], ["京都本線"], True),
    (["南海本線"], ["阪神本線"], False),
    (["本線"], ["南海本線"], False),       # 짧은 이름은 끝맞춤 안 함
    (["大阪線"], ["南大阪線"], False),     # 다른 노선(짧은 쪽 4자 미만)
    ([], ["南海本線"], None),
    (["梅田線", "ref:M"], ["ref:M"], True),              # 기호끼리 맞음
    (["御堂筋線"], ["ref:M"], None),                     # 이름만 vs 기호만 → 비교 불가(모름)
    (["ref:M"], ["ref:Y"], False),
    (["御堂筋線", "ref:M"], ["四つ橋線"], False),
])
def test_same_line(a, b, expected):
    assert routing.same_line(a, b) is expected


# ---------- 다도시(--city) ----------

def test_fixture_path_is_per_city():
    assert bs.fixture_path() == STATION_FIXTURE_PATH == BACKEND / "app" / "fixtures" / "osaka_stations.json"
    assert bs.fixture_path("tokyo") == BACKEND / "app" / "fixtures" / "tokyo_stations.json"
    assert bs.parse_args([]).city == "osaka"
    with pytest.raises(SystemExit):
        bs.parse_args(["--city", "nagoya"])


def test_filter_tokyo_bbox_sets_tokyo_city():
    rows = [raw("g-asakusa", "浅草", lat=35.7111, lng=139.7976), raw("g-namba", "難波")]
    stations, stats = bs.filter_rows(rows, "tokyo")
    assert [s["name_ja"] for s in stations] == ["浅草"] and stats["in_bbox"] == 1
    assert stations[0]["city"] == "tokyo"
    assert [s["city"] for s in bs.filter_rows(rows)[0]] == ["osaka"]  # 기본은 오사카


def test_main_tokyo_fixture_writes_tokyo_file(monkeypatch, tmp_path):
    out, seen = tmp_path / "tokyo_stations.json", {}

    def fetch(release, city):
        seen["fetch"] = city
        return [raw("g-asakusa", "浅草", lat=35.7111, lng=139.7976, tags={"network": "東京メトロ銀座線"})]

    def path(city):
        seen["path"] = city
        return out

    monkeypatch.setattr(bs, "fetch_rows", fetch)
    monkeypatch.setattr(bs, "fixture_path", path)
    monkeypatch.setattr(bs, "BACKEND", tmp_path)  # 출력 줄의 상대 경로 계산용
    bs.main(["--fixture", "--city", "tokyo"])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert seen == {"fetch": "tokyo", "path": "tokyo"}
    assert data["city"] == "tokyo" and [s["name_ja"] for s in data["stations"]] == ["浅草"]


def test_station_fixture_path_is_per_city_and_osaka_constant_is_kept():
    assert repo_mod.station_fixture_path("osaka") == STATION_FIXTURE_PATH
    assert repo_mod.station_fixture_path("tokyo") == BACKEND / "app" / "fixtures" / "tokyo_stations.json"


def test_db_stations_fallback_uses_that_citys_fixture(monkeypatch, tmp_path):
    """3차 도쿄 활성화 전 보강: DB 역을 못 읽으면 그 도시 fixture. 파일이 없으면 예외 없이 [](직선 추정), 있으면 읽는다."""
    monkeypatch.setattr(repo_mod, "station_fixture_path", lambda city: tmp_path / f"{city}_stations.json")
    repo = DbRepository("postgresql://unused")
    monkeypatch.setattr(repo, "_connect", lambda: FakeConn(rows=[]))
    assert repo.stations("tokyo") == []  # 파일 없음 → 경고 후 빈 목록
    (tmp_path / "tokyo_stations.json").write_text(json.dumps({"city": "tokyo", "stations": [
        {"id": "st_t1", "name_ja": "新宿", "name_ko": "신주쿠", "lat": 35.69, "lng": 139.70, "lines": ["山手線"]}]}),
        encoding="utf-8")
    assert repo.stations("tokyo") == [StationRow("st_t1", "新宿", "신주쿠", 35.69, 139.70, ("山手線",))]
    assert repo.stations("osaka") == []  # 오사카도 같은 경로 규칙(가짜 폴더엔 오사카 파일이 없음)


def test_db_stations_tokyo_without_fixture_file_returns_empty(monkeypatch, caplog):
    repo = DbRepository("postgresql://unused")
    monkeypatch.setattr(repo, "_connect", lambda: FakeConn(rows=[]))
    assert not repo_mod.station_fixture_path("tokyo").exists()  # 아직 도쿄 역 fixture를 만들지 않음
    assert repo.stations("tokyo") == []
    assert "tokyo 역 fixture 없음" in caplog.text
