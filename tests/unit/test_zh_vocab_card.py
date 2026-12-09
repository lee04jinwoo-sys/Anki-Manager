"""중국어 단어 카드 게이트웨이 (/api/cards/zh/vocab)와 한국어 → 중국어 후보 (2026-12-08).

텔레그램 봇이 한자를 그대로 보내거나 /zh로 한국어를 보내 고른 후보를 넣는다.
AnkiConnect·LLM·오디오·링크 색인은 가짜로 바꿔 끼운다.
"""
import pytest
from fastapi.testclient import TestClient

from backend.schemas.cards import SuggestRequest, ZhVocabCreateRequest
from backend.services import card_service
from config import DECK_ZH_VOCAB, MODEL_ZH_VOCAB
from core.link_manager import LinkManager
from integrations.anki_connect import AnkiConnector


class FakeCompleter:
    calls = []
    fill = {}
    answer = None
    use_router = None

    def __init__(self, *a, use_router=True, **k):
        FakeCompleter.use_router = use_router

    def complete_fields(self, model_name, main, current, missing):
        FakeCompleter.calls.append((model_name, main, dict(current), list(missing)))
        return dict(FakeCompleter.fill)

    def _generate(self, prompt, sys_instruct=None):
        FakeCompleter.calls.append(("_generate", prompt, sys_instruct))
        return FakeCompleter.answer


@pytest.fixture
def env(monkeypatch):
    state = {"added": [], "existing": set(), "audio": [], "indexed": []}

    def invoke(action, **params):
        if action == "addNote":
            note = params["note"]
            if note["fields"]["단어"] in state["existing"]:
                raise Exception("cannot create note because it is a duplicate")
            state["added"].append(note)
            return 4242
        raise AssertionError(f"unexpected AnkiConnect call: {action}")

    FakeCompleter.calls, FakeCompleter.fill, FakeCompleter.answer = [], {}, None
    monkeypatch.setattr(AnkiConnector, "invoke", staticmethod(invoke))
    monkeypatch.setattr(card_service, "NoteCompleter", FakeCompleter)
    monkeypatch.setattr(card_service, "queue_background_audio",
                        lambda nid, text, is_sentence=True: state["audio"].append((nid, text)))
    monkeypatch.setattr(LinkManager, "index_single_vocab",
                        classmethod(lambda cls, nid, word, meaning="", pos="", lang="en":
                                    state["indexed"].append((nid, word, lang))))
    return state


def test_zh_vocab_is_added_to_chinese_deck_with_enriched_fields(env):
    FakeCompleter.fill = {"한어병음": "chuànlián", "품사": "동사", "예문": "把灯串联起来。 (bǎ dēng chuànlián qǐlái. / 전등을 직렬로 연결하다.)"}

    res = card_service.create_zh_vocab_card(ZhVocabCreateRequest(word=" 串联 ", meaning="직렬 연결", tags=["ko_input"]))

    assert res.success and res.note_id == 4242 and not res.duplicate
    (note,) = env["added"]
    assert note["deckName"] == DECK_ZH_VOCAB and note["modelName"] == MODEL_ZH_VOCAB
    assert note["fields"]["단어"] == "串联" and note["fields"]["뜻"] == "직렬 연결"
    assert note["fields"]["한어병음"] == "chuànlián" and note["fields"]["품사"] == "동사"
    assert "串联" in note["fields"]["예문"]
    assert "ko_input" in note["tags"]
    # 주어진 뜻은 LLM이 덮어쓰지 않고, 빠진 필드만 채운다
    (_, main, current, missing) = FakeCompleter.calls[0]
    assert main == "串联" and current["뜻"] == "직렬 연결" and set(missing) == {"한어병음", "품사", "예문"}
    assert env["audio"] == [(4242, "串联")]
    assert env["indexed"] == [(4242, "串联", "zh")]
    assert res.data == {"word": "串联", "meaning": "직렬 연결", "pinyin": "chuànlián", "pos": "동사"}


def test_given_pinyin_is_kept(env):
    FakeCompleter.fill = {"한어병음": "WRONG", "뜻": "직렬", "품사": "동사", "예문": "x"}
    card_service.create_zh_vocab_card(ZhVocabCreateRequest(word="串联", pinyin="chuànlián"))
    assert env["added"][0]["fields"]["한어병음"] == "chuànlián"
    assert env["added"][0]["fields"]["뜻"] == "직렬"


def test_enrichment_failure_still_adds_card(env, monkeypatch):
    def boom(self, *a, **k):
        raise RuntimeError("quota")
    monkeypatch.setattr(FakeCompleter, "complete_fields", boom)
    res = card_service.create_zh_vocab_card(ZhVocabCreateRequest(word="串联", meaning="직렬 연결"))
    assert res.success and env["added"][0]["fields"]["뜻"] == "직렬 연결"


def test_duplicate_is_reported(env):
    env["existing"].add("串联")
    res = card_service.create_zh_vocab_card(ZhVocabCreateRequest(word="串联"))
    assert res.duplicate and env["audio"] == []


@pytest.mark.parametrize("word", ["", "  ", "series", "직렬"])
def test_word_without_hanzi_is_refused(env, word):
    res = card_service.create_zh_vocab_card(ZhVocabCreateRequest(word=word))
    assert not res.success and env["added"] == [] and FakeCompleter.calls == []


def test_zh_vocab_endpoint(env):
    from server import app
    client = TestClient(app)
    ok = client.post("/api/cards/zh/vocab", json={"word": "串联", "meaning": "직렬 연결"})
    assert ok.status_code == 200 and ok.json()["note_id"] == 4242
    assert client.post("/api/cards/zh/vocab", json={"word": "series"}).status_code == 400


# --- 한국어 → 중국어 후보 ------------------------------------------------------

def test_zh_suggestion_returns_hanzi_with_pinyin(env):
    FakeCompleter.answer = {"candidates": [
        {"zh": "串联", "pinyin": "chuànlián", "ko": "직렬 연결", "note": "전기 회로 표준 용어"},
        {"zh": "串连", "pinyin": "chuànlián", "ko": "줄줄이 잇다", "note": ""},
        {"zh": "직렬", "pinyin": "", "ko": "한글", "note": ""},          # 한자가 아님
        {"zh": "series", "pinyin": "", "ko": "영어", "note": ""},        # 한자가 아님
        {"zh": "串联", "pinyin": "x", "ko": "중복", "note": ""},
    ]}

    res = card_service.suggest_english(SuggestRequest(text="직렬 연결", lang="zh"))

    assert res.success and res.lang == "zh" and res.kind == "vocab"
    assert [(c.zh, c.pinyin) for c in res.candidates] == [("串联", "chuànlián"), ("串连", "chuànlián")]
    (_, prompt, sys_inst) = FakeCompleter.calls[0]
    assert "직렬 연결" in prompt and "간체" in (prompt + sys_inst)


def test_zh_suggestion_is_vocab_only_even_with_punctuation(env):
    FakeCompleter.answer = {"candidates": [{"zh": "你好", "pinyin": "nǐ hǎo", "ko": "안녕", "note": ""}]}
    res = card_service.suggest_english(SuggestRequest(text="안녕!", lang="zh"))
    assert res.success and res.kind == "vocab"


def test_english_suggestion_default_lang_is_en(env):
    FakeCompleter.answer = {"candidates": [{"en": "series connection", "ko": "직렬 연결", "note": ""}]}
    res = card_service.suggest_english(SuggestRequest(text="직렬 연결"))
    assert res.lang == "en" and res.candidates[0].en == "series connection"
