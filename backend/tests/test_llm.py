import asyncio
import json
from pathlib import Path

import pytest

from app import llm
from app.contract import RouteRequest

FIXTURE = Path(__file__).parent / "fixtures" / "llm" / "sample.json"
ALL = [f"c{i:02d}" for i in range(1, 21)]


def collect(chunks: list[str], key: str = "scores") -> list[dict]:
    parser = llm.ItemStreamParser(key)
    out = []
    for c in chunks:
        out.extend(parser.feed(c))
    return out


# --- 증분 파서 ---------------------------------------------------------------

def test_parser_emits_each_item_when_its_object_closes_and_marks_array_closed():
    text = ('{"scores":[{"alias":"c03","score":7},{"alias":"c07","score":2}],'
            '"intros":[{"alias":"c03","intro":"a"}]}')
    parser = llm.ItemStreamParser("scores")
    emitted_at, closed_at = [], None
    for i, ch in enumerate(text):  # 한 글자씩 흘려 넣는다
        for item in parser.feed(ch):
            emitted_at.append((i, item["alias"]))
        if parser.closed and closed_at is None:
            closed_at = i
    first_close = text.index("}")
    second_close = text.index("}", first_close + 1)
    assert emitted_at == [(first_close, "c03"), (second_close, "c07")]
    assert closed_at == text.index("]")  # 점수 배열이 닫히는 순간(소개를 기다리지 않음)


def test_parser_ignores_braces_and_quotes_inside_strings():
    text = ('{"scores":[],"intros":[{"alias":"c01","intro":"괄호 } { 와 \\"따옴표\\" ]"}]}')
    items = collect([text[i:i + 3] for i in range(0, len(text), 3)], key="intros")
    assert [p["intro"] for p in items] == ['괄호 } { 와 "따옴표" ]']


def test_parser_does_not_emit_other_arrays():
    text = '{"intros":[{"alias":"c01","intro":"x"}],"scores":[{"alias":"c05","score":3}]}'
    assert [p["alias"] for p in collect([text])] == ["c05"]


def test_parser_keeps_full_text():
    parser = llm.ItemStreamParser()
    parser.feed('{"scores":[')
    assert not parser.closed
    parser.feed("]}")
    assert parser.text == '{"scores":[]}' and parser.closed


# --- 검증 ----------------------------------------------------------------------

def scores(aliases: list[str], value=5) -> list[dict]:
    return [{"alias": a, "score": value} for a in aliases]


def test_validate_scores_accepts_every_candidate_once():
    assert llm.validate_scores(scores(ALL), ALL) == []
    assert llm.validate_scores(scores(ALL[:12], value=0) + [], ALL[:12]) == []


def test_validate_scores_rejects_missing_candidate():
    errors = llm.validate_scores(scores(ALL[:19]), ALL)
    assert any("빠짐" in e and "c20" in e for e in errors)


@pytest.mark.parametrize("bad", [-1, 11, 5.5, "7", None, True])
def test_validate_scores_rejects_out_of_range_or_non_integer(bad):
    items = scores(ALL)
    items[3]["score"] = bad
    assert any("c04" in e for e in llm.validate_scores(items, ALL))


def test_validate_scores_rejects_alias_not_in_candidates_and_duplicates():
    candidates = ALL[:12]  # 후보가 12곳이면 c13~c20은 쓰지 않은 별칭
    errors = llm.validate_scores(scores(candidates) + scores(["c13"]), candidates)
    assert any("c13" in e for e in errors)
    errors = llm.validate_scores(scores(ALL) + scores(["c01"]), ALL)
    assert any("중복" in e and "c01" in e for e in errors)


def test_validate_scores_rejects_malformed_shape():
    assert llm.validate_scores("x", ALL) != []
    assert llm.validate_scores([{"score": 3}], ALL) != []


def test_valid_intros_keeps_first_valid_up_to_limit():
    items = [{"alias": "c01", "intro": "a"}, {"alias": "c01", "intro": "b"}, {"alias": "c99", "intro": "x"},
             {"alias": "c02", "intro": 3}, "junk"] + [{"alias": a, "intro": a} for a in ALL[2:]]
    got = llm.valid_intros(items, ALL)
    assert got["c01"] == "a" and "c02" not in got and "c99" not in got
    assert len(got) == llm.INTRO_COUNT
    assert llm.valid_intros(None, ALL) == {}


# --- 출력 형식 -----------------------------------------------------------------

def test_schema_uses_fixed_alias_enum_and_scores_first():
    schema = llm.output_schema()
    score = schema["properties"]["scores"]["items"]
    intro = schema["properties"]["intros"]["items"]
    assert score["properties"]["alias"]["enum"] == ALL and intro["properties"]["alias"]["enum"] == ALL
    assert schema["required"] == ["scores", "intros"]  # 점수를 먼저 써야 루트가 빨리 나온다
    assert schema["additionalProperties"] is False and score["additionalProperties"] is False


def test_user_prompt_contains_candidates_and_conditions():
    req = RouteRequest(duration="half", start_point="namba", budget="low",
                       companion="couple", themes=["cafe"], lesser_known="high")
    cands = [llm.Candidate(alias="c01", name_ko="나카자키초", theme="cafe", price_band=None,
                           lesser_known=True, excerpt="골목 카페")]
    text = llm.build_user_prompt(cands, req)
    assert "c01" in text and "나카자키초" in text and "골목 카페" in text
    assert "couple" in text and "start_time" not in text  # 시각은 루트에 쓰지 않는다(D-071 ⑩)


def test_excerpt_longer_than_300_chars_is_rejected():
    with pytest.raises(ValueError):
        llm.Candidate(alias="c01", name_ko="x", theme="sight", price_band=1,
                      lesser_known=False, excerpt="가" * 301)


# --- FakeLLM과 LLM_MODE ----------------------------------------------------------

def test_fake_llm_replays_fixture_through_parser():
    fake = llm.FakeLLM([FIXTURE])
    recorded = json.loads(FIXTURE.read_text(encoding="utf-8"))

    async def run():
        parser = llm.ItemStreamParser("scores")
        items = []
        async for chunk in fake.stream(llm.MODELS["haiku"], "sys", "user"):
            items.extend(parser.feed(chunk))
        return parser, items

    parser, items = asyncio.run(run())
    assert parser.text == "".join(recorded["chunks"]) and parser.closed
    assert fake.last_usage == recorded["usage"]
    assert llm.validate_scores(items, ALL) == []
    assert len(llm.valid_intros(json.loads(parser.text)["intros"], ALL)) == llm.INTRO_COUNT


def test_fake_llm_cycles_through_fixtures():
    fake = llm.FakeLLM([FIXTURE, FIXTURE])

    async def run():
        return ["".join([c async for c in fake.stream(llm.MODELS["opus"], "s", "u")])
                for _ in range(3)]

    assert len(set(asyncio.run(run()))) == 1


def test_get_llm_defaults_to_fake(monkeypatch):
    monkeypatch.delenv("LLM_MODE", raising=False)
    # S3: 녹화 응답은 별칭이 고정이라 반나절·후보 20곳 미만에서 늘 대체로 빠져 프롬프트를 읽는 가짜로 바꿈
    assert isinstance(llm.get_llm(), llm.PromptFakeLLM)


@pytest.mark.parametrize("duration", ["half", "full"])
def test_prompt_fake_llm_answers_validly_from_prompt(duration):
    from app.contract import RouteRequest
    req = RouteRequest(duration=duration, start_point="namba", budget="mid", companion="solo",
                       themes=["sight"], lesser_known="mid")
    cands = [llm.Candidate(alias=a, name_ko=a, theme="sight", price_band=None, lesser_known=False,
                           excerpt="발췌" if n % 4 else None)  # ps-4: 소개는 발췌 있는 후보(13곳 중 9곳)만
             for n, a in enumerate(llm.ALIASES[:13])]
    with_excerpt = {c.alias for c in cands if c.excerpt}
    user = llm.build_user_prompt(cands, req)
    fake = llm.PromptFakeLLM()

    async def run():
        return "".join([c async for c in fake.stream(llm.MODELS["haiku"], "s", user)])

    text = asyncio.run(run())
    result = json.loads(text)
    assert llm.validate_scores(result["scores"], llm.ALIASES[:13]) == []
    intros = llm.valid_intros(result["intros"], llm.ALIASES[:13])
    top = sorted((x for x in result["scores"] if x["alias"] in with_excerpt), key=lambda x: -x["score"])[:llm.INTRO_COUNT]
    assert set(intros) == {x["alias"] for x in top} and len(intros) == 9  # 소개는 발췌 있는 후보 중 점수 상위 곳
    assert text == asyncio.run(run())  # 같은 프롬프트면 같은 답
    assert not any(ch.isdigit() for t in intros.values() for ch in t)


def test_get_llm_rejects_unknown_mode(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "real")
    with pytest.raises(ValueError):
        llm.get_llm()


def test_model_settings_match_s1b_plan():
    opus, sonnet, haiku = (llm.MODELS[k] for k in ("opus", "sonnet", "haiku"))
    assert opus.model_id == "claude-opus-5-5" and opus.effort == "low" and opus.thinking is None
    assert sonnet.model_id == "claude-sonnet-5-5" and sonnet.thinking == {"type": "between_tools"}
    assert haiku.model_id == "claude-haiku-5-5" and haiku.thinking == {"type": "disabled"}


def test_cost_uses_per_million_prices():
    # Haiku 5.5: 입력 $0.10, 출력 $0.50 / 100만 토큰
    assert llm.MODELS["haiku"].cost({"input_tokens": 1_000_000, "output_tokens": 2_000_000}) \
        == pytest.approx(1.10)


# --- 실제 호출 경로의 요청 모양(네트워크 없이 가짜 전송 계층으로 확인) ----------------

def sse_body(text_parts: list[str]) -> bytes:
    def ev(name, data):
        return f"event: {name}\ndata: {json.dumps(data)}\n\n"
    msg = {"id": "msg_1", "type": "message", "role": "assistant", "model": "m", "content": [],
           "stop_reason": None, "stop_sequence": None,
           "usage": {"input_tokens": 100, "output_tokens": 1}}
    out = ev("message_start", {"type": "message_start", "message": msg})
    out += ev("content_block_start", {"type": "content_block_start", "index": 0,
                                      "content_block": {"type": "text", "text": ""}})
    for t in text_parts:
        out += ev("content_block_delta", {"type": "content_block_delta", "index": 0,
                                          "delta": {"type": "text_delta", "text": t}})
    out += ev("content_block_stop", {"type": "content_block_stop", "index": 0})
    out += ev("message_delta", {"type": "message_delta",
                                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                                "usage": {"output_tokens": 50}})
    out += ev("message_stop", {"type": "message_stop"})
    return out.encode()


@pytest.mark.parametrize("key", ["opus", "sonnet", "haiku"])
def test_anthropic_llm_sends_structured_output_and_model_settings(key):
    import anthropic
    import httpx2

    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                               content=sse_body(['{"scores":[', '{"alias":"c01"}', "]}"]))

    client = anthropic.AsyncAnthropic(
        api_key="test-not-a-key",
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    live = llm.AnthropicLLM(client=client)
    cfg = llm.MODELS[key]

    async def run():
        return "".join([c async for c in live.stream(cfg, "sys", "user")])

    assert asyncio.run(run()) == '{"scores":[{"alias":"c01"}]}'
    assert sent["model"] == cfg.model_id and sent["stream"] is True
    assert sent["output_config"]["effort"] == "low"
    assert sent["output_config"]["format"] == {"type": "json_schema", "schema": llm.output_schema()}
    assert sent.get("thinking") == cfg.thinking  # Opus는 thinking을 보내지 않는다
    assert live.last_usage == {"input_tokens": 100, "output_tokens": 50}
    assert live.last_stop_reason == "end_turn"


def test_anthropic_llm_passes_max_retries():
    assert llm.AnthropicLLM(api_key="test-not-a-key", max_retries=0)._client.max_retries == 0


def test_anthropic_llm_does_not_retry_by_default():
    """SDK 자동 재시도는 llm_calls·--max-calls에 안 잡혀 실제 호출이 기록보다 많아진다(1차 독립 검토) → 기본 0."""
    assert llm.AnthropicLLM(api_key="test-not-a-key")._client.max_retries == 0


def test_anthropic_llm_keeps_partial_usage_when_cut_off():
    """시간 초과·연결 끊김으로 스트림이 중간에 닫혀도 그때까지의 사용량(message_start의 입력 토큰)을 남긴다."""
    import anthropic
    import httpx2

    def handler(request):
        return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                               content=sse_body(['{"scores":[', '{"alias":"c01"}', "]}"]))

    client = anthropic.AsyncAnthropic(
        api_key="test-not-a-key",
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    live = llm.AnthropicLLM(client=client)

    async def run():
        agen = live.stream(llm.MODELS["haiku"], "sys", "user")
        await agen.__anext__()
        await agen.aclose()  # 끊김

    asyncio.run(run())
    assert live.last_usage_partial is True
    assert live.last_usage["input_tokens"] == 100


def test_anthropic_llm_resets_usage_when_call_fails_before_streaming():
    """앞 요청이 끊겨 남긴 partial 사용량이, 스트림 전에 실패한 다음 요청에 더해지지 않게 시작할 때 비운다."""
    import anthropic
    import httpx2

    def handler(request):
        return httpx2.Response(429, json={"type": "error", "error": {"type": "rate_limit_error", "message": "x"}})

    client = anthropic.AsyncAnthropic(
        api_key="test-not-a-key", max_retries=0,
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    live = llm.AnthropicLLM(client=client)
    live.last_usage, live.last_usage_partial = {"input_tokens": 3000, "output_tokens": 0}, True

    async def run():
        async for _ in live.stream(llm.MODELS["haiku"], "sys", "user"):
            pass

    with pytest.raises(anthropic.RateLimitError):
        asyncio.run(run())
    assert live.last_usage is None and live.last_usage_partial is False


# --- ps-4 소개·채점 규칙 ---

def test_ps4_rules_in_prompts():
    assert llm.PROMPT_VERSION == "ps-5"  # ps-5: 꼭 갈 곳 소개·순서 가정 표현 규칙 보강(아래 시험)
    assert "발췌(excerpt)가 있는 후보 중에서만" in llm.SYSTEM_PROMPT
    assert "숫자와 순위 표현을 빼고" in llm.SYSTEM_PROMPT and "방문 후/전" in llm.SYSTEM_PROMPT
    assert "체인점을 피하고" in llm.NOTE_RULES and "낮은 점수(0~3)" in llm.NOTE_RULES


def test_intro_count_counts_only_candidates_with_excerpt():
    from app.contract import RouteRequest
    req = RouteRequest(duration="full", start_point="namba", budget="mid", companion="solo",
                       themes=["sight"], lesser_known="mid")
    cands = [llm.Candidate(alias=a, name_ko=a, theme="sight", price_band=None, lesser_known=False,
                           excerpt="발췌" if n < 3 else None) for n, a in enumerate(llm.ALIASES[:12])]
    assert "소개: 발췌 있는 후보 중 점수 상위 3곳" in llm.build_user_prompt(cands, req)
    assert "소개: 발췌 있는 후보 중 점수 상위 2곳" in llm.build_user_prompt(cands, req, intro_count=2)
    answer = llm.PromptFakeLLM().answer(llm.build_user_prompt(cands, req))
    assert {x["alias"] for x in answer["intros"]} == set(llm.ALIASES[:3])


def test_must_visit_candidates_get_intros_outside_the_limit():
    from app.contract import RouteRequest
    req = RouteRequest(duration="full", start_point="namba", budget="mid", companion="solo",
                       themes=["sight"], lesser_known="mid")
    cands = [llm.Candidate(alias=a, name_ko=a, theme="sight", price_band=None, lesser_known=False, excerpt="발췌",
                           must_visit=True if n == 11 else None) for n, a in enumerate(llm.ALIASES[:12])]
    user = llm.build_user_prompt(cands, req, intro_count=2)
    assert "꼭 갈 곳(must_visit) 1곳" in user and "발췌 있는 후보 중 점수 상위 2곳" in user
    assert '"must_visit": true' in user and user.count("must_visit") == 2  # 표시는 꼭 갈 곳에만
    assert "must_visit" in llm.SYSTEM_PROMPT and "관람 뒤" in llm.SYSTEM_PROMPT
    answer = llm.PromptFakeLLM().answer(user)
    assert llm.ALIASES[11] in {x["alias"] for x in answer["intros"]} and len(answer["intros"]) == 3
    items = [{"alias": a, "intro": a} for a in ALL[:5]] + [{"alias": "c12", "intro": "꼭"}]
    got = llm.valid_intros(items, ALL, limit=2, always={"c12"})
    assert list(got) == ["c01", "c02", "c12"]
