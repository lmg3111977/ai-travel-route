"""S2b match_places 시험: 판정 구간·묶기(충돌 방지)·병합 규칙·lesser_known 재계산·수동 확인 시간 상자. DB 없음."""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "scripts"))

import match_places as mp  # noqa: E402


def place(pid, origin, **kw):
    base = {"id": pid, "origin": origin, "name_ja": None, "name_en": None, "name_ko": None, "theme": None,
            "area": None, "gers_id": None, "wikivoyage_key": None, "google_place_id": None,
            "wikidata_qid": None, "is_community_pick": origin == "mymaps", "in_wikivoyage": origin == "wikivoyage",
            "coord_source": {"mymaps": "google_cache", "wikivoyage": "wikivoyage", "overture": "overture"}[origin],
            "has_geom": origin != "mymaps", "active": True, "merged_into": None, "lesser_known": False}
    base.update(kw)
    return base


# ---------- 판정 구간 ----------

def test_classify_near_and_far_bands():
    assert mp.classify(40, 90) == "merge"
    assert mp.classify(40, 70) == "manual"
    assert mp.classify(40, 40) == "none"
    assert mp.classify(200, 90) == "manual"   # 100m 밖은 더 엄격
    assert mp.classify(200, 97) == "merge"
    assert mp.classify(200, 60) == "none"
    assert mp.classify(400, 100) == "none"


def test_score_pairs_uses_all_names():
    places = {"a": place("a", "mymaps", name_ja="通天閣", name_en="Tsutenkaku Tower"),
              "b": place("b", "wikivoyage", name_en="Tsutenkaku")}
    (pair,) = mp.score_pairs([("a", "b", 30.0)], places)
    assert pair["cls"] == "merge" and pair["score"] >= 90


# ---------- 묶기 ----------

def test_cluster_joins_gallery_wikivoyage_overture():
    places = {"g": place("g", "mymaps", google_place_id="G1"),
              "w": place("w", "wikivoyage", wikivoyage_key="Q1"),
              "o": place("o", "overture", gers_id="X1")}
    pairs = [{"a": "g", "b": "w", "dist": 20, "score": 95, "cls": "merge"},
             {"a": "g", "b": "o", "dist": 30, "score": 90, "cls": "merge"}]
    groups, manual = mp.cluster(pairs, places)
    assert [sorted(g) for g in groups] == [["g", "o", "w"]] and manual == []


def test_cluster_never_joins_two_google_places():
    # 글리코 간판과 도톤보리처럼 서로 다른 갤러리 장소가 같은 위키보이지 행에 붙으면 수동 확인으로
    places = {"g1": place("g1", "mymaps", google_place_id="G1"),
              "g2": place("g2", "mymaps", google_place_id="G2"),
              "w": place("w", "wikivoyage", wikivoyage_key="Q1")}
    pairs = [{"a": "g1", "b": "w", "dist": 20, "score": 95, "cls": "merge"},
             {"a": "g2", "b": "w", "dist": 25, "score": 90, "cls": "merge"}]
    groups, manual = mp.cluster(pairs, places)
    assert [sorted(g) for g in groups] == [["g1", "w"]]
    assert [(p["a"], p["b"]) for p in manual] == [("g2", "w")]


def test_cluster_applies_saved_decisions():
    places = {"a": place("a", "wikivoyage", wikivoyage_key="Q1"), "b": place("b", "overture", gers_id="X")}
    pairs = [{"a": "a", "b": "b", "dist": 20, "score": 70, "cls": "manual"}]
    groups, manual = mp.cluster(pairs, places, {("a", "b"): "same"})
    assert [sorted(g) for g in groups] == [["a", "b"]] and manual == []
    groups, manual = mp.cluster(pairs, places, {("a", "b"): "different"})
    assert groups == [] and manual == []


# ---------- 병합 규칙 ----------

def test_merge_plan_keeps_earliest_and_moves_ids():
    rows = [place("g", "mymaps", google_place_id="G1", name_ja="通天閣"),
            place("w", "wikivoyage", wikivoyage_key="Q1", name_en="Tsutenkaku", area=None, theme="sight"),
            place("o", "overture", gers_id="X1")]
    plan = mp.merge_plan(rows)
    assert plan["survivor"] == "w"            # 위키보이지(S2a 먼저 적재) → Overture → 갤러리(S2b) 순
    assert sorted(plan["losers"]) == ["g", "o"]
    s = plan["set"]
    assert (s["google_place_id"], s["gers_id"], s["wikivoyage_key"]) == ("G1", "X1", "Q1")
    assert s["is_community_pick"] is True and s["in_wikivoyage"] is True
    assert s["name_ja"] == "通天閣" and s["name_en"] == "Tsutenkaku"
    # 남는 행이 갤러리 장소가 되면 위치는 구글 캐시만
    assert s["geom_null"] is True and s["coord_source"] == "google_cache" and plan["geom_from"] is None


def test_merge_plan_without_gallery_keeps_open_geom():
    rows = [place("w", "wikivoyage", wikivoyage_key="Q1", has_geom=False, coord_source=None),
            place("o", "overture", gers_id="X1")]
    plan = mp.merge_plan(rows)
    assert plan["survivor"] == "w" and plan["set"]["geom_null"] is False
    assert plan["geom_from"] == "o" and plan["set"]["coord_source"] == "overture"


class FakeCursor:
    def __init__(self):
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append((" ".join(sql.split()), params))
        return self


def test_apply_merge_clears_loser_ids_before_survivor_gets_them():
    rows = [place("w", "wikivoyage", wikivoyage_key="Q1"), place("g", "mymaps", google_place_id="G1")]
    cur = FakeCursor()
    mp.apply_merge(cur, mp.merge_plan(rows))
    sqls = [s for s, _ in cur.sql]
    loser = next(i for i, s in enumerate(sqls) if "active = false" in s)
    survivor = next(i for i, s in enumerate(sqls) if "google_place_id = %(google_place_id)s" in s)
    assert loser < survivor  # unique 제약 때문에 순서가 중요
    assert "google_place_id = NULL" in sqls[loser] and "merged_into = %(survivor)s" in sqls[loser]
    assert any("UPDATE mymaps_row SET place_id" in s for s in sqls)
    assert any(s.startswith("UPDATE place_text") for s in sqls)
    assert not any(s.startswith("DELETE") for s in sqls)  # place는 DELETE하지 않는다


# ---------- lesser_known(A-4) ----------

def test_lesser_known_recalculated_after_merge():
    rows = [place("w", "wikivoyage", area=None, theme="sight", lesser_known=False),   # 본 문서 See
            place("w2", "wikivoyage", area="Minami", theme="sight", lesser_known=False),  # 구별 문서
            place("o", "overture", lesser_known=True),
            place("g", "mymaps", active=False, merged_into="o"),                      # 갤러리가 o에 병합
            place("o2", "overture", is_community_pick=True, lesser_known=True),
            place("w3", "wikivoyage", area=None, theme="sight", active=False, merged_into="o3"),
            place("o3", "overture", lesser_known=True)]                                # 본 문서 See가 병합됨
    assert dict(mp.lesser_known_updates(rows)) == {"w2": True, "o": False, "o2": False, "o3": False}


# ---------- 수동 확인 ----------

def test_decisions_roundtrip(tmp_path):
    f = tmp_path / "d.csv"
    mp.save_decision(f, "b", "a", "same")
    mp.save_decision(f, "c", "a", "different")
    assert mp.load_decisions(f) == {("a", "b"): "same", ("a", "c"): "different"}


def test_review_stops_at_time_box(tmp_path, capsys):
    places = {k: place(k, "wikivoyage", name_en=k) for k in "abcd"}
    manual = [{"a": "a", "b": "b", "dist": 10, "score": 70, "cls": "manual"},
              {"a": "c", "b": "d", "dist": 10, "score": 70, "cls": "manual"}]
    clock = iter([0, 10, 4000, 4000])
    f = tmp_path / "d.csv"
    mp.review(manual, places, f, seconds=3600, ask=lambda _: "y", clock=lambda: next(clock))
    assert mp.load_decisions(f) == {("a", "b"): "same"}
    assert "남은 1건" in capsys.readouterr().out


def test_sample_dry_run_runs_without_db(capsys):
    mp.main(["--dry-run", "--sample"])
    out = capsys.readouterr().out
    assert "[가짜 입력]" in out and "병합 묶음" in out and "수동 확인" in out


def test_suspected_duplicates_skip_pairs_decided_different():
    pairs = [{"a": "a", "b": "b", "dist": 30, "score": 70, "cls": "manual"},
             {"a": "c", "b": "d", "dist": 80, "score": 90, "cls": "merge"}]   # 50m 밖
    assert len(mp.suspected_duplicates(pairs)) == 1
    assert mp.suspected_duplicates(pairs, {("a", "b"): "different"}) == []


def test_same_decision_overrides_id_conflict():
    places = {"a": place("a", "wikivoyage", wikivoyage_key="Q1"), "b": place("b", "wikivoyage", wikivoyage_key="Q2")}
    pairs = [{"a": "a", "b": "b", "dist": 20, "score": 70, "cls": "manual"}]
    groups, manual = mp.cluster(pairs, places, {("a", "b"): "same"})
    assert [sorted(g) for g in groups] == [["a", "b"]] and manual == []


# ---------- 다도시(--city) ----------

class _Cur:
    def __init__(self, log, kind):
        self.log, self.kind = log, kind

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def execute(self, sql, params=None):
        self.log.append((sql, params))
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return {"count": 0}


class _Conn:
    def __init__(self):
        self.log = []

    def cursor(self, row_factory=None):
        return _Cur(self.log, row_factory)


def test_db_input_filters_by_city():
    for city in ("tokyo", None):
        conn = _Conn()
        places, pairs = mp.db_input(conn, city) if city else mp.db_input(conn)
        assert places == {} and pairs == []
        want = city or "osaka"
        assert conn.log[0] == (mp.PLACE_COLS_SQL + " WHERE city = %s", [want])
        assert conn.log[1] == (mp.NO_COORD_SQL, [want])
        assert conn.log[2] == (mp.PAIRS_SQL, {"city": want, "radius": mp.FAR_M})


def test_decisions_csv_is_per_city():
    import pytest
    assert mp.parse_args([]).decisions == mp.DECISIONS_CSV == BACKEND / "seed" / "match_decisions.csv"
    assert mp.parse_args(["--city", "tokyo"]).decisions == BACKEND / "seed" / "tokyo_match_decisions.csv"
    assert mp.parse_args(["--city", "tokyo", "--decisions", "x.csv"]).decisions == Path("x.csv")
    with pytest.raises(SystemExit):
        mp.parse_args(["--city", "nagoya"])
