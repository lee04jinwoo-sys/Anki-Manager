"""텔레그램으로 받은 단어·문장을 카드로 등록하고 결과를 답장하는 흐름.

텔레그램 API와 백엔드 호출은 가짜 함수로 바꿔 끼운다. 실제 네트워크·Anki에는 붙지 않는다.
"""
import pytest

from integrations import telegram_intake as ti

ALLOWED = 111


class FakeBackend:
    def __init__(self, response=None, exc=None):
        self.calls = []
        self.response = response
        self.exc = exc

    def __call__(self, path, payload):
        self.calls.append((path, payload))
        if self.exc:
            raise self.exc
        return self.response


def _update(update_id, text, chat_id=ALLOWED):
    return {"update_id": update_id, "message": {"chat": {"id": chat_id}, "text": text}}


# --- 분류 ---------------------------------------------------------------

@pytest.mark.parametrize("text, kind, body", [
    ("serendipity", "vocab", "serendipity"),
    ("  break the ice  ", "vocab", "break the ice"),
    ("look forward to", "vocab", "look forward to"),
    ("I was about to call you.", "sentence", "I was about to call you."),
    ("Are you kidding me?", "sentence", "Are you kidding me?"),
    ("No way!", "sentence", "No way!"),
])
def test_classify_by_final_punctuation(text, kind, body):
    assert ti.classify(text) == (kind, body)


@pytest.mark.parametrize("text", ["", "   ", "\n"])
def test_classify_rejects_empty(text):
    assert ti.classify(text) is None


# --- 메시지 처리 ----------------------------------------------------------

def test_vocab_goes_to_vocab_endpoint_and_reply_shows_meaning():
    backend = FakeBackend({"success": True, "note_id": 5, "duplicate": False,
                           "data": {"word": "serendipity", "meaning": "뜻밖의 행운", "pos": "n"}})

    reply = ti.handle_text("serendipity", ALLOWED, ALLOWED, backend)

    assert backend.calls == [("/api/cards/vocab", {"word": "serendipity", "use_free_router": True})]
    assert "serendipity" in reply and "뜻밖의 행운" in reply and "단어" in reply


def test_sentence_goes_to_sentence_endpoint_and_reply_shows_translation():
    backend = FakeBackend({"success": True, "note_id": 6, "duplicate": False,
                           "data": {"sentence": "No way!", "translation": "말도 안 돼!"}})

    reply = ti.handle_text("No way!", ALLOWED, ALLOWED, backend)

    assert backend.calls == [("/api/cards/sentence", {"sentence": "No way!", "use_free_router": True})]
    assert "말도 안 돼!" in reply and "문장" in reply


def test_duplicate_is_reported_not_as_success():
    backend = FakeBackend({"success": False, "duplicate": True, "data": {"word": "ice"}})

    reply = ti.handle_text("ice", ALLOWED, ALLOWED, backend)

    assert "이미" in reply


def test_other_chats_are_ignored_without_calling_backend():
    backend = FakeBackend({"success": True})

    assert ti.handle_text("serendipity", 999, ALLOWED, backend) is None
    assert backend.calls == []


def test_backend_failure_becomes_error_reply():
    backend = FakeBackend(exc=ti.BackendError("Gemini quota exceeded"))

    reply = ti.handle_text("serendipity", ALLOWED, ALLOWED, backend)

    assert "실패" in reply and "Gemini quota exceeded" in reply


def test_empty_message_gets_usage_hint_without_backend_call():
    backend = FakeBackend({"success": True})

    reply = ti.handle_text("   ", ALLOWED, ALLOWED, backend)

    assert backend.calls == []
    assert "." in reply  # 문장은 마침표로 끝내라는 안내


# --- 업데이트 묶음 처리 ----------------------------------------------------

def test_process_updates_replies_and_advances_offset():
    backend = FakeBackend({"success": True, "data": {"word": "x", "meaning": "엑스"}})
    sent = []

    offset = ti.process_updates(
        [_update(10, "x"), _update(11, "y", chat_id=999), {"update_id": 12, "message": {"chat": {"id": ALLOWED}}}],
        ALLOWED, backend, lambda chat_id, text: sent.append((chat_id, text)),
    )

    assert offset == 13
    assert len(backend.calls) == 1          # 다른 채팅·글자 없는 메시지는 등록하지 않는다
    assert [c for c, _ in sent] == [ALLOWED]


def test_offset_advances_even_when_a_message_fails():
    """실패한 메시지를 다음 폴링에서 다시 받아 무한 반복하지 않는다."""
    backend = FakeBackend(exc=RuntimeError("boom"))
    sent = []

    offset = ti.process_updates([_update(20, "x")], ALLOWED, backend,
                                lambda chat_id, text: sent.append(text))

    assert offset == 21
    assert sent and "실패" in sent[0]


# --- 등록 직후 동기화 ------------------------------------------------------

def test_new_card_triggers_on_added():
    backend = FakeBackend({"success": True, "data": {"word": "x", "meaning": "엑스"}})
    added = []

    ti.handle_text("x", ALLOWED, ALLOWED, backend, on_added=lambda: added.append(1))

    assert added == [1]


@pytest.mark.parametrize("response, exc", [
    ({"success": False, "duplicate": True, "data": {"word": "x"}}, None),
    (None, ti.BackendError("boom")),
])
def test_duplicate_or_failure_does_not_trigger_on_added(response, exc):
    added = []

    ti.handle_text("x", ALLOWED, ALLOWED, FakeBackend(response, exc), on_added=lambda: added.append(1))

    assert added == []


def test_on_added_failure_still_returns_success_reply():
    backend = FakeBackend({"success": True, "data": {"word": "x", "meaning": "엑스"}})

    def broken():
        raise RuntimeError("sync down")

    reply = ti.handle_text("x", ALLOWED, ALLOWED, backend, on_added=broken)

    assert reply.startswith("✅")


@pytest.mark.parametrize("text", ["/start", "/help", "/start@ankimanager_bot"])
def test_commands_get_usage_without_backend_call(text):
    backend = FakeBackend({"success": True})

    reply = ti.handle_text(text, ALLOWED, ALLOWED, backend)

    assert backend.calls == []
    assert reply == ti.USAGE


# --- 여러 줄 등록 (2026-10-11) -----------------------------------------------

class RoutingBackend:
    """경로에 따라 성공 응답을 돌려주고 note_id를 1씩 늘린다."""
    def __init__(self, duplicate_words=()):
        self.calls = []
        self.next_id = 1000
        self.duplicate_words = set(duplicate_words)

    def __call__(self, path, payload):
        self.calls.append((path, payload))
        word = payload.get("word") or payload.get("sentence")
        if word in self.duplicate_words:
            return {"success": True, "duplicate": True, "data": {"word": word}}
        self.next_id += 1
        if path.endswith("vocab"):
            return {"success": True, "note_id": self.next_id, "data": {"word": word, "meaning": "뜻"}}
        return {"success": True, "note_id": self.next_id, "data": {"sentence": word, "translation": "번역"}}


def test_multiple_lines_are_registered_separately_with_one_reply():
    backend = RoutingBackend()
    added = []

    reply = ti.handle_text("serendipity\n\nNo way!\n  break the ice ", ALLOWED, ALLOWED, backend,
                           on_added=lambda: added.append(1))

    assert backend.calls == [("/api/cards/vocab", {"word": "serendipity", "use_free_router": True}),
                             ("/api/cards/sentence", {"sentence": "No way!", "use_free_router": True}),
                             ("/api/cards/vocab", {"word": "break the ice", "use_free_router": True})]
    assert "serendipity" in reply and "No way!" in reply and "break the ice" in reply
    assert "3" in reply.splitlines()[0]          # 첫 줄 요약에 처리 개수
    assert added == [1]                          # 동기화는 한 번만


def test_too_many_lines_are_refused_without_backend_calls():
    backend = RoutingBackend()
    reply = ti.handle_text("\n".join(f"w{i}" for i in range(ti.MAX_LINES + 1)), ALLOWED, ALLOWED, backend)
    assert backend.calls == []
    assert str(ti.MAX_LINES) in reply


# --- /undo -------------------------------------------------------------------

class FakeAnki:
    def __init__(self):
        self.notes = {}       # note_id -> reps
        self.deleted = []

    def reps(self, note_id):
        return self.notes.get(note_id)

    def delete(self, note_id):
        self.deleted.append(note_id)
        self.notes.pop(note_id, None)


def _ms(dt):
    return int(dt.timestamp() * 1000)


@pytest.fixture
def undo_env(tmp_path):
    import datetime
    now = datetime.datetime(2026, 10, 12, 12, 0, tzinfo=datetime.timezone.utc)
    history = ti.AddedHistory(tmp_path / "added.json")
    anki = FakeAnki()
    undo = lambda: ti.undo_last(history, anki, now)
    return now, history, anki, undo


def test_successful_adds_are_remembered_but_not_duplicates(undo_env):
    _, history, _, undo = undo_env
    backend = RoutingBackend(duplicate_words={"ice"})
    ti.handle_text("serendipity\nice", ALLOWED, ALLOWED, backend, history=history, undo=undo)
    assert [e["label"] for e in history.entries()] == ["serendipity"]


def test_undo_deletes_newest_then_next(undo_env):
    import datetime
    now, history, anki, undo = undo_env
    a, b = _ms(now - datetime.timedelta(hours=2)), _ms(now - datetime.timedelta(hours=1))
    anki.notes.update({a: 0, b: 0})
    history.push(a, "first")
    history.push(b, "second")
    synced = []

    r1 = ti.handle_text("/undo", ALLOWED, ALLOWED, RoutingBackend(), on_added=lambda: synced.append(1),
                        history=history, undo=undo)
    r2 = ti.handle_text("/undo", ALLOWED, ALLOWED, RoutingBackend(), history=history, undo=undo)

    assert anki.deleted == [b, a]
    assert "second" in r1 and "first" in r2
    assert synced == [1]                       # 삭제 뒤에도 동기화
    assert history.entries() == []


def test_undo_with_nothing_to_undo(undo_env):
    _, _, anki, undo = undo_env
    assert "없" in undo()
    assert anki.deleted == []


def test_undo_refuses_reviewed_card_and_keeps_it(undo_env):
    import datetime
    now, history, anki, undo = undo_env
    nid = _ms(now - datetime.timedelta(hours=1))
    anki.notes[nid] = 3
    history.push(nid, "reviewed")
    reply = undo()
    assert anki.deleted == [] and "복습" in reply
    assert len(history.entries()) == 1


def test_undo_refuses_after_24_hours(undo_env):
    import datetime
    now, history, anki, undo = undo_env
    nid = _ms(now - datetime.timedelta(hours=25))
    anki.notes[nid] = 0
    history.push(nid, "old")
    reply = undo()
    assert anki.deleted == [] and "24시간" in reply


def test_undo_skips_note_already_deleted_in_anki(undo_env):
    import datetime
    now, history, anki, undo = undo_env
    history.push(_ms(now - datetime.timedelta(hours=1)), "gone")   # Anki에 없음
    reply = undo()
    assert anki.deleted == [] and "이미" in reply
    assert history.entries() == []


def test_history_persists_and_is_capped(tmp_path):
    h = ti.AddedHistory(tmp_path / "added.json")
    for i in range(ti.AddedHistory.MAX + 5):
        h.push(i, f"w{i}")
    h2 = ti.AddedHistory(tmp_path / "added.json")
    entries = h2.entries()
    assert len(entries) == ti.AddedHistory.MAX
    assert entries[-1]["label"] == f"w{ti.AddedHistory.MAX + 4}"


def test_corrupt_history_file_starts_empty(tmp_path):
    p = tmp_path / "added.json"
    p.write_text("{oops")
    assert ti.AddedHistory(p).entries() == []


def test_anki_for_undo_deletes_note_then_cleans_links(monkeypatch):
    from core.link_manager import LinkManager
    from integrations.anki_connect import AnkiConnector
    order = []
    monkeypatch.setattr(AnkiConnector, "invoke", staticmethod(lambda action, **p: order.append((action, p))))
    monkeypatch.setattr(LinkManager, "remove_note", classmethod(lambda cls, nid: order.append(("remove_note", nid))))

    ti.AnkiForUndo.delete(77)

    assert order == [("deleteNotes", {"notes": [77]}), ("remove_note", 77)]


# --- 한국어 입력 → 영어 후보 버튼 (2026-12-08) ----------------------------------

SUGGEST_VOCAB = {"success": True, "kind": "vocab", "source": "직렬 연결", "candidates": [
    {"en": "series connection", "ko": "직렬 연결", "note": "회로에서 소자를 일렬로 잇는 것"},
    {"en": "connect in series", "ko": "직렬로 연결하다", "note": "동사"},
]}


class KoBackend(RoutingBackend):
    """/api/cards/suggest에는 정해진 후보를, 등록 경로에는 RoutingBackend 응답을 돌려준다."""
    def __init__(self, suggest=SUGGEST_VOCAB, suggest_exc=None, **kw):
        super().__init__(**kw)
        self.suggest = suggest
        self.suggest_exc = suggest_exc

    def __call__(self, path, payload):
        if path == "/api/cards/suggest":
            self.calls.append((path, payload))
            if self.suggest_exc:
                raise self.suggest_exc
            return self.suggest
        return super().__call__(path, payload)


def _buttons(msg):
    return [b for row in msg["reply_markup"]["inline_keyboard"] for b in row]


@pytest.mark.parametrize("text, expected", [
    ("직렬 연결", True), ("ATP 합성", True), ("회의 끝나고 연락할게.", True),
    ("serendipity", False), ("No way!", False), ("café", False),
])
def test_is_korean(text, expected):
    assert ti.is_korean(text) is expected


def test_korean_line_asks_backend_for_candidates_and_shows_buttons():
    backend = KoBackend()
    pending = ti.PendingChoices()

    msgs = ti.handle_message("직렬 연결", ALLOWED, ALLOWED, backend, pending=pending)

    assert backend.calls == [("/api/cards/suggest",
                              {"text": "직렬 연결", "kind": "vocab", "use_free_router": True})]
    (msg,) = msgs
    assert "series connection" in msg["text"] and "회로에서" in msg["text"]
    labels = [b["text"] for b in _buttons(msg)]
    assert any("series connection" in l for l in labels) and any("connect in series" in l for l in labels)
    assert any("취소" in l for l in labels)
    assert all(len(b["callback_data"].encode()) <= 64 for b in _buttons(msg))   # 텔레그램 제한


def test_korean_sentence_is_sent_with_sentence_kind():
    backend = KoBackend(suggest={"success": True, "kind": "sentence", "source": "끝나고 연락할게.",
                                 "candidates": [{"en": "I'll call you after.", "ko": "끝나고 연락할게.", "note": ""}]})
    ti.handle_message("끝나고 연락할게.", ALLOWED, ALLOWED, backend, pending=ti.PendingChoices())
    assert backend.calls[0][1]["kind"] == "sentence"


def _pick(backend, pending, msg, index, **kw):
    data = _buttons(msg)[index]["callback_data"]
    return ti.handle_callback(data, ALLOWED, ALLOWED, backend, pending, **kw)


def test_picking_vocab_registers_it_with_chosen_meaning_and_tag(tmp_path):
    backend = KoBackend()
    pending = ti.PendingChoices()
    history = ti.AddedHistory(tmp_path / "added.json")
    added = []
    (msg,) = ti.handle_message("직렬 연결", ALLOWED, ALLOWED, backend, pending=pending)

    reply = _pick(backend, pending, msg, 1, on_added=lambda: added.append(1), history=history)

    assert backend.calls[-1] == ("/api/cards/vocab", {"word": "connect in series", "meaning": "직렬로 연결하다",
                                                      "tags": ["ko_input"], "use_free_router": True})
    assert reply.startswith("✅") and "connect in series" in reply
    assert added == [1]
    assert [e["label"] for e in history.entries()] == ["connect in series"]   # /undo로 되돌릴 수 있다


def test_picking_sentence_keeps_original_korean_as_translation():
    backend = KoBackend(suggest={"success": True, "kind": "sentence", "source": "끝나고 연락할게",
                                 "candidates": [{"en": "I'll call you after", "ko": "x", "note": ""}]})
    pending = ti.PendingChoices()
    (msg,) = ti.handle_message("끝나고 연락할게", ALLOWED, ALLOWED, backend, pending=pending)

    _pick(backend, pending, msg, 0)

    # 마침표가 없어도 문장 후보는 문장 카드로 간다
    assert backend.calls[-1] == ("/api/cards/sentence", {"sentence": "I'll call you after",
                                                         "translation": "끝나고 연락할게",
                                                         "tags": ["ko_input"], "use_free_router": True})


def test_second_tap_on_same_choice_does_not_register_twice():
    backend = KoBackend()
    pending = ti.PendingChoices()
    (msg,) = ti.handle_message("직렬 연결", ALLOWED, ALLOWED, backend, pending=pending)
    _pick(backend, pending, msg, 0)
    n = len(backend.calls)

    reply = _pick(backend, pending, msg, 1)

    assert len(backend.calls) == n and "만료" in reply


def test_cancel_registers_nothing():
    backend = KoBackend()
    pending = ti.PendingChoices()
    (msg,) = ti.handle_message("직렬 연결", ALLOWED, ALLOWED, backend, pending=pending)
    cancel = next(b["callback_data"] for b in _buttons(msg) if "취소" in b["text"])

    reply = ti.handle_callback(cancel, ALLOWED, ALLOWED, backend, pending)

    assert len(backend.calls) == 1 and "취소" in reply
    assert "만료" in _pick(backend, pending, msg, 0)


@pytest.mark.parametrize("data", ["ko:deadbeef:0", "ko:x", "garbage", "", "ko:deadbeef:9"])
def test_unknown_or_malformed_callback_is_expired_without_backend(data):
    backend = KoBackend()
    reply = ti.handle_callback(data, ALLOWED, ALLOWED, backend, ti.PendingChoices())
    assert backend.calls == [] and "만료" in reply


def test_out_of_range_index_does_not_consume_choice():
    backend = KoBackend()
    pending = ti.PendingChoices()
    (msg,) = ti.handle_message("직렬 연결", ALLOWED, ALLOWED, backend, pending=pending)
    token = _buttons(msg)[0]["callback_data"].split(":")[1]
    ti.handle_callback(f"ko:{token}:7", ALLOWED, ALLOWED, backend, pending)
    assert _pick(backend, pending, msg, 0).startswith("✅")


def test_callback_from_other_chat_is_ignored():
    backend = KoBackend()
    pending = ti.PendingChoices()
    (msg,) = ti.handle_message("직렬 연결", ALLOWED, ALLOWED, backend, pending=pending)
    data = _buttons(msg)[0]["callback_data"]
    assert ti.handle_callback(data, 999, ALLOWED, backend, pending) is None
    assert len(backend.calls) == 1


@pytest.mark.parametrize("suggest, exc", [
    ({"success": False, "error": "no candidates", "candidates": []}, None),
    (None, ti.BackendError("LLM down")),
])
def test_suggest_failure_is_plain_error_without_buttons(suggest, exc):
    backend = KoBackend(suggest=suggest, suggest_exc=exc)
    (msg,) = ti.handle_message("직렬 연결", ALLOWED, ALLOWED, backend, pending=ti.PendingChoices())
    assert "실패" in msg["text"] and "reply_markup" not in msg


def test_mixed_lines_register_english_and_ask_for_each_korean_line():
    backend = KoBackend()
    added = []

    msgs = ti.handle_message("serendipity\n직렬 연결\nNo way!", ALLOWED, ALLOWED, backend,
                             on_added=lambda: added.append(1), pending=ti.PendingChoices())

    assert [p for p, _ in backend.calls] == ["/api/cards/vocab", "/api/cards/suggest", "/api/cards/sentence"]
    assert len(msgs) == 2
    assert "serendipity" in msgs[0]["text"] and "No way!" in msgs[0]["text"] and "reply_markup" not in msgs[0]
    assert "reply_markup" in msgs[1]
    assert added == [1]


def test_pending_choices_are_capped():
    pending = ti.PendingChoices(max_entries=3)
    tokens = [pending.put("k", "vocab", [{"en": "x", "ko": "", "note": ""}]) for _ in range(5)]
    assert pending.take(tokens[0]) is None and pending.take(tokens[1]) is None
    assert pending.take(tokens[4]) is not None


def test_process_updates_handles_callback_query():
    backend = KoBackend()
    pending = ti.PendingChoices()
    sent, answered, edited = [], [], []

    ti.process_updates([_update(30, "직렬 연결")], ALLOWED, backend,
                       lambda chat_id, text, **kw: sent.append((text, kw)), pending=pending)
    (text, kw) = sent[0]
    data = kw["reply_markup"]["inline_keyboard"][0][0]["callback_data"]

    cq = {"update_id": 31, "callback_query": {"id": "cb1", "data": data,
                                              "message": {"message_id": 77, "chat": {"id": ALLOWED}}}}
    offset = ti.process_updates([cq], ALLOWED, backend, lambda *a, **k: sent.append(a), pending=pending,
                                answer_callback=lambda cid, t: answered.append(cid),
                                edit_message=lambda chat_id, mid, t: edited.append((chat_id, mid, t)))

    assert offset == 32
    assert answered == ["cb1"]
    assert edited and edited[-1][:2] == (ALLOWED, 77) and "series connection" in edited[-1][2]
    assert backend.calls[-1][0] == "/api/cards/vocab"
    assert len(sent) == 1                       # 결과는 원래 메시지를 고쳐서 보여준다


def test_callback_from_other_chat_is_answered_but_not_processed():
    backend = KoBackend()
    answered, edited = [], []
    cq = {"update_id": 40, "callback_query": {"id": "cb2", "data": "ko:abc:0",
                                              "message": {"message_id": 1, "chat": {"id": 999}}}}
    ti.process_updates([cq], ALLOWED, backend, lambda *a, **k: None, pending=ti.PendingChoices(),
                       answer_callback=lambda cid, t: answered.append(cid),
                       edit_message=lambda *a: edited.append(a))
    assert backend.calls == [] and edited == []


# --- 중국어: /zh 한국어 → 후보 버튼, 한자 → 바로 등록 (2026-12-08) ------------------

SUGGEST_ZH = {"success": True, "lang": "zh", "kind": "vocab", "source": "직렬 연결", "candidates": [
    {"zh": "串联", "pinyin": "chuànlián", "ko": "직렬 연결", "note": "전기 회로 표준 용어"},
    {"zh": "串连", "pinyin": "chuànlián", "ko": "줄줄이 잇다", "note": ""},
]}


class ZhBackend(KoBackend):
    def __init__(self, suggest=SUGGEST_ZH, **kw):
        super().__init__(suggest=suggest, **kw)

    def __call__(self, path, payload):
        if path == "/api/cards/zh/vocab":
            self.calls.append((path, payload))
            word = payload["word"]
            if word in self.duplicate_words:
                return {"success": True, "duplicate": True, "data": {"word": word}}
            self.next_id += 1
            return {"success": True, "note_id": self.next_id,
                    "data": {"word": word, "meaning": payload.get("meaning") or "뜻",
                             "pinyin": payload.get("pinyin") or "pīnyīn", "pos": "동사"}}
        return super().__call__(path, payload)


@pytest.mark.parametrize("text, expected", [
    ("串联", True), ("你好吗", True), ("直列 연결", False), ("직렬 연결", False), ("series", False),
])
def test_is_chinese_means_hanzi_without_hangul(text, expected):
    assert ti.is_chinese(text) is expected


def test_hanzi_line_is_registered_as_chinese_vocab_directly(tmp_path):
    backend = ZhBackend()
    history = ti.AddedHistory(tmp_path / "added.json")
    added = []

    reply = ti.handle_text("串联", ALLOWED, ALLOWED, backend, on_added=lambda: added.append(1), history=history)

    assert backend.calls == [("/api/cards/zh/vocab", {"word": "串联", "use_free_router": True})]
    assert reply.startswith("✅") and "중국어" in reply and "串联" in reply and "pīnyīn" in reply
    assert added == [1] and [e["label"] for e in history.entries()] == ["串联"]


def test_zh_command_with_korean_shows_chinese_candidates():
    backend = ZhBackend()
    pending = ti.PendingChoices()

    (msg,) = ti.handle_message("/zh 직렬 연결", ALLOWED, ALLOWED, backend, pending=pending)

    assert backend.calls == [("/api/cards/suggest",
                              {"text": "직렬 연결", "kind": "vocab", "lang": "zh", "use_free_router": True})]
    assert "串联" in msg["text"] and "chuànlián" in msg["text"] and "전기 회로" in msg["text"]
    labels = [b["text"] for b in _buttons(msg)]
    assert any("串联" in l for l in labels) and any("취소" in l for l in labels)


def test_picking_chinese_candidate_registers_chinese_vocab(tmp_path):
    backend = ZhBackend()
    pending = ti.PendingChoices()
    history = ti.AddedHistory(tmp_path / "added.json")
    (msg,) = ti.handle_message("/zh 직렬 연결", ALLOWED, ALLOWED, backend, pending=pending)

    reply = _pick(backend, pending, msg, 0, history=history)

    assert backend.calls[-1] == ("/api/cards/zh/vocab", {"word": "串联", "meaning": "직렬 연결",
                                                          "pinyin": "chuànlián", "tags": ["ko_input"],
                                                          "use_free_router": True})
    assert reply.startswith("✅") and "串联" in reply
    assert [e["label"] for e in history.entries()] == ["串联"]


def test_zh_command_with_hanzi_registers_directly():
    backend = ZhBackend()
    ti.handle_message("/zh 串联", ALLOWED, ALLOWED, backend, pending=ti.PendingChoices())
    assert backend.calls == [("/api/cards/zh/vocab", {"word": "串联", "use_free_router": True})]


def test_zh_command_applies_to_every_line():
    backend = ZhBackend()
    msgs = ti.handle_message("/zh 직렬 연결\n병렬 연결\n并联", ALLOWED, ALLOWED, backend,
                             pending=ti.PendingChoices())
    assert [(p, pl.get("lang")) for p, pl in backend.calls] == [
        ("/api/cards/suggest", "zh"), ("/api/cards/suggest", "zh"), ("/api/cards/zh/vocab", None)]
    assert len(msgs) == 3


@pytest.mark.parametrize("text", ["/zh", "/zh   ", "/zh@ankimanager_bot"])
def test_bare_zh_command_explains_usage_without_backend(text):
    backend = ZhBackend()
    (msg,) = ti.handle_message(text, ALLOWED, ALLOWED, backend, pending=ti.PendingChoices())
    assert backend.calls == [] and "/zh" in msg["text"]


def test_zh_command_with_english_word_is_refused():
    backend = ZhBackend()
    (msg,) = ti.handle_message("/zh series", ALLOWED, ALLOWED, backend, pending=ti.PendingChoices())
    assert backend.calls == [] and "한국어" in msg["text"]


def test_korean_without_zh_still_goes_to_english():
    backend = ZhBackend(suggest=SUGGEST_VOCAB)
    ti.handle_message("직렬 연결", ALLOWED, ALLOWED, backend, pending=ti.PendingChoices())
    assert backend.calls[0][1].get("lang") in (None, "en")


def test_chinese_duplicate_is_reported():
    backend = ZhBackend(duplicate_words={"串联"})
    reply = ti.handle_text("串联", ALLOWED, ALLOWED, backend)
    assert "이미" in reply
