"""S2b enrich_places 시험: CSV 검증, UPDATE SQL(채운 필드만), enrich_basis 기록. DB 없음."""
import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "scripts"))

import enrich_places as ep  # noqa: E402

ID = "pl_mm_02d3214d52fda390"


def row(**kw):
    base = {"id": ID, "theme": "", "price_band": "", "stay_min": "", "closed_days": "",
            "name_ko": "", "area": "", "basis": "{}", "note": ""}
    base.update(kw)
    return base


def test_parse_only_filled_fields():
    r = ep.parse_row(row(theme="sight", stay_min="60", name_ko="도톤보리",
                         basis=json.dumps({"theme": "knowledge", "stay_min": "knowledge", "name_ko": "source"})))
    assert r["values"] == {"theme": "sight", "stay_min": 60, "name_ko": "도톤보리"}
    assert r["basis"] == {"theme": "knowledge", "stay_min": "knowledge", "name_ko": "source"}


def test_closed_days_none_means_open_every_day_and_list_is_parsed():
    r = ep.parse_row(row(closed_days="none", basis='{"closed_days": "source"}'))
    assert r["values"] == {"closed_days": []}
    r = ep.parse_row(row(closed_days="7;1", basis='{"closed_days": "source"}'))
    assert r["values"] == {"closed_days": [1, 7]}


@pytest.mark.parametrize("kw, msg", [
    ({"id": "mm_02d3214d52fda390"}, "id"),
    ({"theme": "shop", "basis": '{"theme": "default"}'}, "theme"),
    ({"price_band": "4", "basis": '{"price_band": "source"}'}, "price_band"),
    ({"price_band": "0", "basis": '{"price_band": "source"}'}, "price_band"),
    ({"stay_min": "0", "basis": '{"stay_min": "knowledge"}'}, "stay_min"),
    ({"stay_min": "abc", "basis": '{"stay_min": "knowledge"}'}, "stay_min"),
    ({"closed_days": "8", "basis": '{"closed_days": "source"}'}, "closed_days"),
    ({"closed_days": "1;1", "basis": '{"closed_days": "source"}'}, "closed_days"),
    ({"theme": "sight"}, "basis"),                                        # 근거 없는 값
    ({"basis": '{"theme": "source"}'}, "basis"),                         # 값 없는 근거
    ({"theme": "sight", "basis": '{"theme": "google"}'}, "basis"),       # 허용 안 된 근거
    ({"theme": "sight", "basis": "not json"}, "basis"),
    ({"theme": "sight", "basis": "5"}, "basis"),                         # JSON이지만 객체 아님
])
def test_parse_rejects_bad_values(kw, msg):
    with pytest.raises(ep.EnrichError, match=msg):
        ep.parse_row(row(**kw))


def test_validate_rows_reports_duplicates_and_missing_theme():
    rows = [row(theme="sight", basis='{"theme": "default"}'), row(theme="food", basis='{"theme": "source"}'),
            row(id="pl_ov_052955220b79110f")]
    parsed, errors = ep.validate_rows(rows)
    assert any("중복" in e for e in errors)
    assert any("theme" in e and "pl_ov_052955220b79110f" in e for e in errors)


def test_update_sql_sets_only_filled_fields_and_merges_basis():
    sql, params = ep.build_update(ID, {"theme": "cafe", "closed_days": [6, 7]},
                                  {"theme": "knowledge", "closed_days": "source"})
    assert "theme = %s" in sql and "closed_days = %s::smallint[]" in sql
    for absent in ("price_band", "stay_min", "name_ko", "area ="):
        assert absent not in sql
    assert "enrich_basis = COALESCE(enrich_basis, '{}'::jsonb) || %s::jsonb" in sql
    assert "updated_at = now()" in sql
    assert sql.rstrip().endswith("WHERE city = %s AND active AND id = %s")
    assert params[:2] == ["cafe", [6, 7]]
    assert json.loads(params[2]) == {"theme": "knowledge", "closed_days": "source"}
    assert params[3:] == ["osaka", ID]
    assert ep.build_update(ID, {"theme": "cafe"}, {"theme": "default"}, "tokyo")[1][-2:] == ["tokyo", ID]


def test_summary_counts_fields_and_basis():
    parsed, errors = ep.validate_rows([
        row(theme="sight", stay_min="60", basis='{"theme": "knowledge", "stay_min": "knowledge"}'),
        row(id="pl_wv_04697b00c8e7c2e5", theme="food", price_band="1",
            basis='{"theme": "source", "price_band": "source"}'),
    ])
    assert errors == []
    s = ep.summarize(parsed)
    assert s["rows"] == 2
    assert s["themes"] == {"sight": 1, "food": 1}
    assert s["filled"]["theme"] == 2 and s["filled"]["stay_min"] == 1 and s["filled"]["area"] == 0
    assert s["basis"]["theme"] == {"knowledge": 1, "source": 1}
    assert s["writes"] == 4


def test_seed_csv_is_valid():
    rows = ep.read_csv(ep.CSV_PATH)
    parsed, errors = ep.validate_rows(rows)
    assert errors == []
    assert len(parsed) == 125
    s = ep.summarize(parsed)
    assert all(s["themes"].get(t, 0) >= 20 for t in ("sight", "food", "cafe"))


class FakeCursor:
    def __init__(self, missing=(), no_theme=()):
        self.missing, self.no_theme, self.calls = set(missing), list(no_theme), []
        self.rowcount = 0

    def execute(self, sql, params):
        self.calls.append((sql, params))
        self.rowcount = 0 if params[-1] in self.missing else 1

    def fetchall(self):
        return [(i,) for i in self.no_theme]


def test_apply_raises_when_place_missing_so_transaction_rolls_back():
    parsed, _ = ep.validate_rows([row(theme="sight", basis='{"theme": "default"}')])
    cur = FakeCursor()
    assert ep.apply_updates(cur, parsed) == 1
    with pytest.raises(ep.EnrichError, match=ID):
        ep.apply_updates(FakeCursor(missing={ID}), parsed)


def test_read_csv_accepts_excel_bom(tmp_path):
    p = tmp_path / "bom.csv"
    p.write_text("id,theme,basis\n" + ID + ',sight,"{""theme"": ""default""}"\n', encoding="utf-8-sig")
    parsed, errors = ep.validate_rows(ep.read_csv(p))
    assert errors == [] and parsed[0]["values"] == {"theme": "sight"}


def test_apply_raises_when_active_place_left_without_theme():
    parsed, _ = ep.validate_rows([row(theme="sight", basis='{"theme": "default"}')])
    cur = FakeCursor(no_theme=["pl_ov_052955220b79110f"])
    with pytest.raises(ep.EnrichError, match="pl_ov_052955220b79110f"):
        ep.apply_updates(cur, parsed)
    assert cur.calls[-1] == (ep.NO_THEME_SQL, ("osaka",))


def test_main_rejects_empty_csv(tmp_path):
    p = tmp_path / "empty.csv"
    p.write_text("id,theme,basis\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        ep.main(["--dry-run", "--csv", str(p)])


# ---------- 다도시(--city) ----------

def test_apply_checks_no_theme_for_given_city():
    parsed, _ = ep.validate_rows([row(theme="sight", basis='{"theme": "default"}')])
    cur = FakeCursor()
    ep.apply_updates(cur, parsed, "tokyo")
    assert cur.calls[0][1][-2:] == ["tokyo", ID]  # UPDATE도 이 도시 행만
    assert cur.calls[-1] == (ep.NO_THEME_SQL, ("tokyo",))


def test_main_default_csv_is_per_city(monkeypatch):
    seen = []

    def fake_read(path):
        seen.append(path)
        return [row(theme="sight", basis='{"theme": "default"}')]

    monkeypatch.setattr(ep, "read_csv", fake_read)
    ep.main(["--dry-run"])
    ep.main(["--dry-run", "--city", "tokyo"])
    assert seen == [str(ep.CSV_PATH), str(BACKEND / "seed" / "tokyo_enrich_places.csv")]
    assert ep.CSV_PATH == BACKEND / "seed" / "enrich_places.csv"
    with pytest.raises(SystemExit):
        ep.main(["--dry-run", "--city", "nagoya"])
