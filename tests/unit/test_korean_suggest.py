"""한국어 → 영어 표현 후보 (/api/cards/suggest, 2026-12-08).

텔레그램에 한국어를 보내면 영어 후보 1~3개를 받아 버튼으로 고른다. 여기서는 후보를 만드는 백엔드만 본다.
LLM은 가짜 NoteCompleter로 바꿔 끼운다.
"""
import pytest
from fastapi.testclient import TestClient

from backend.schemas.cards import SuggestRequest
from backend.services import card_service


class FakeCompleter:
    prompts = []
    answer = None
    use_router = None

    def __init__(self, *a, use_router=True, **k):
        FakeCompleter.use_router = use_router

    def _generate(self, prompt, sys_instruct=None):
        FakeCompleter.prompts.append(prompt)
        return FakeCompleter.answer


@pytest.fixture
def llm(monkeypatch):
    FakeCompleter.prompts = []
    FakeCompleter.answer = None
    monkeypatch.setattr(card_service, "NoteCompleter", FakeCompleter)
    return FakeCompleter


def test_vocab_candidates_are_cleaned_deduped_and_capped(llm):
    llm.answer = {"candidates": [
        {"en": " series connection ", "ko": "직렬 연결", "note": "회로에서 소자를 일렬로 잇는 것"},
        {"en": "Series Connection", "ko": "중복", "note": ""},          # 대소문자만 다른 중복
        {"en": "직렬", "ko": "한글만", "note": ""},                       # 영어가 아님
        {"en": "", "ko": "빈 값", "note": ""},
        {"en": "connect in series", "ko": "직렬로 연결하다", "note": "동사"},
        {"en": "wire in series", "ko": "직렬로 배선하다", "note": ""},
        {"en": "daisy-chain", "ko": "줄줄이 잇다", "note": ""},          # 4번째 → 잘림
    ]}

    res = card_service.suggest_english(SuggestRequest(text="직렬 연결"))

    assert res.success and res.kind == "vocab" and res.source == "직렬 연결"
    assert [c.en for c in res.candidates] == ["series connection", "connect in series", "wire in series"]
    assert res.candidates[0].ko == "직렬 연결"
    assert "직렬 연결" in llm.prompts[0]


@pytest.mark.parametrize("text", ["회의 끝나고 연락할게.", "그거 진짜야?", "말도 안 돼!"])
def test_sentence_kind_from_final_punctuation(llm, text):
    llm.answer = {"candidates": [{"en": "I'll call you after the meeting.", "ko": text, "note": ""}]}
    res = card_service.suggest_english(SuggestRequest(text=text))
    assert res.success and res.kind == "sentence"


def test_explicit_kind_wins(llm):
    llm.answer = {"candidates": [{"en": "No way!", "ko": "말도 안 돼", "note": ""}]}
    res = card_service.suggest_english(SuggestRequest(text="말도 안 돼", kind="sentence"))
    assert res.kind == "sentence"


def test_free_router_flag_is_passed(llm):
    llm.answer = {"candidates": [{"en": "x", "ko": "엑스", "note": ""}]}
    card_service.suggest_english(SuggestRequest(text="엑스", use_free_router=False))
    assert llm.use_router is False


@pytest.mark.parametrize("answer", [None, {}, {"candidates": []}, {"candidates": [{"en": "직렬"}]}, ["oops"]])
def test_no_usable_candidate_is_failure(llm, answer):
    llm.answer = answer
    res = card_service.suggest_english(SuggestRequest(text="직렬 연결"))
    assert not res.success and res.error and res.candidates == []


@pytest.mark.parametrize("text", ["", "   ", "serendipity"])
def test_non_korean_or_empty_input_is_refused_without_llm(llm, text):
    res = card_service.suggest_english(SuggestRequest(text=text))
    assert not res.success and llm.prompts == []


def test_llm_exception_is_failure_not_crash(monkeypatch):
    class Boom(FakeCompleter):
        def _generate(self, prompt, sys_instruct=None):
            raise RuntimeError("quota")
    monkeypatch.setattr(card_service, "NoteCompleter", Boom)
    res = card_service.suggest_english(SuggestRequest(text="직렬 연결"))
    assert not res.success and "quota" in res.error


def test_endpoint_returns_candidates_and_400_on_failure(llm):
    from server import app
    client = TestClient(app)

    llm.answer = {"candidates": [{"en": "series connection", "ko": "직렬 연결", "note": ""}]}
    ok = client.post("/api/cards/suggest", json={"text": "직렬 연결"})
    assert ok.status_code == 200
    assert ok.json()["candidates"][0]["en"] == "series connection"

    llm.answer = None
    bad = client.post("/api/cards/suggest", json={"text": "직렬 연결"})
    assert bad.status_code == 400
