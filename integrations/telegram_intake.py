"""텔레그램으로 보낸 단어·문장을 Anki 카드로 등록하고 결과를 답장한다.

마침표(. ? !)로 끝나면 문장 카드, 아니면 단어 카드. 한글이 든 줄은 바로 등록하지 않고 영어 후보를
버튼으로 보여준 뒤, 누른 표현만 등록한다 (2026-12-08). 한자만 든 줄은 중국어 단어 카드로 바로 넣고,
`/zh 한국어`는 중국어 후보 버튼을 보여준다 (2026-12-08). 등록은 같은 서버의 Anki Manager
백엔드 API를 부른다 (웹 화면과 같은 규칙·링크 색인을 쓰기 위해). 허락된 채팅만 받는다.

실행: TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_CHAT_ID 환경 변수를 두고
    .venv/bin/python -m integrations.telegram_intake
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
import threading

import requests

from integrations import anki_sync

logger = logging.getLogger("telegram_intake")

BACKEND_URL = os.environ.get("ANKI_MANAGER_URL", "http://127.0.0.1:8001")
SENTENCE_ENDINGS = (".", "?", "!")
USAGE = ("단어는 그대로, 문장은 마침표(. ? !)로 끝내서 보내 주세요. 여러 줄로 보내면 줄마다 등록해요.\n"
         "한국어로 보내면 영어 표현 후보를 골라서 넣을 수 있어요.\n"
         "중국어: 한자는 그대로 보내면 단어 카드로, /zh 한국어 는 중국어 후보를 골라서 넣어요.\n"
         "/undo: 방금 넣은 카드 지우기")
KO_TAG = "ko_input"
_HANGUL = re.compile(r"[\uac00-\ud7a3\u3131-\u318e]")
_HANZI = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
BOT_COMMANDS = [{"command": "zh", "description": "한국어 → 중국어 단어 후보 (예: /zh 직렬 연결)"},
                {"command": "undo", "description": "방금 넣은 카드 지우기"}]
ZH_USAGE = "/zh 뒤에 한국어(또는 한자)를 써 주세요. 예: /zh 직렬 연결"
EXPIRED = "⌛ 만료된 선택이에요. 한국어를 다시 보내 주세요."
MAX_LINES = 20
UNDO_WINDOW = datetime.timedelta(hours=24)
HISTORY_PATH = Path(__file__).resolve().parents[1] / "data" / "telegram_added.json"
_POLL_TIMEOUT_SEC = 50
# 등록은 Gemini 보강·TTS까지 기다리므로 넉넉히
_BACKEND_TIMEOUT_SEC = 120


class BackendError(Exception):
    pass


def classify(text):
    body = (text or "").strip()
    if not body:
        return None
    return ("sentence" if body.endswith(SENTENCE_ENDINGS) else "vocab"), body


def is_korean(text):
    return bool(_HANGUL.search(text or ""))


def is_chinese(text):
    """한자가 있고 한글이 없으면 중국어로 본다 (한글이 섞이면 한국어 입력)."""
    return bool(_HANZI.search(text or "")) and not is_korean(text)


def _register_zh(word, post_backend, extra=None):
    """중국어 단어 한 개를 등록한다. (답장, 새 카드인지, note_id)."""
    payload = {"word": word, **(extra or {}), "use_free_router": True}
    try:
        res = post_backend("/api/cards/zh/vocab", payload)
    except Exception as e:
        logger.exception("중국어 카드 등록 실패: %s", word)
        return f"❌ 등록 실패: {e}", False, None
    data = res.get("data") or {}
    if res.get("duplicate"):
        return f"이미 있는 중국어 단어 카드입니다: {data.get('word') or word}", False, None
    if not res.get("success"):
        return f"❌ 등록 실패: {res.get('error') or '알 수 없는 오류'}", False, None
    pinyin = f" [{data['pinyin']}]" if data.get("pinyin") else ""
    pos = f" ({data['pos']})" if data.get("pos") else ""
    reply = f"✅ 중국어 단어 카드 등록\n{data.get('word') or word}{pinyin}{pos} — {data.get('meaning') or '(뜻 없음)'}"
    return reply, True, res.get("note_id")


def _format_reply(kind, res):
    data = res.get("data") or {}
    label = "문장" if kind == "sentence" else "단어"
    if res.get("duplicate"):
        return f"이미 있는 {label} 카드입니다: {data.get('word') or data.get('sentence') or ''}".rstrip()
    if not res.get("success"):
        return f"❌ 등록 실패: {res.get('error') or '알 수 없는 오류'}"
    if kind == "sentence":
        return f"✅ 문장 카드 등록\n{data.get('sentence', '')}\n→ {data.get('translation') or '(번역 없음)'}"
    pos = f" ({data['pos']})" if data.get("pos") else ""
    return f"✅ 단어 카드 등록\n{data.get('word', '')}{pos} — {data.get('meaning') or '(뜻 없음)'}"


def _register(body, post_backend, kind=None, extra=None):
    """한 줄을 등록한다. (답장 문자열, 새 카드인지, note_id)를 돌려준다.

    kind를 주면 문장부호 대신 그 종류로 넣는다. extra는 payload에 더할 필드 (뜻·해설·태그).
    """
    if kind is None:
        kind, body = classify(body)
    path, payload = (("/api/cards/sentence", {"sentence": body}) if kind == "sentence"
                     else ("/api/cards/vocab", {"word": body}))
    payload.update(extra or {})
    payload["use_free_router"] = True
    try:
        res = post_backend(path, payload)
    except Exception as e:  # 한 줄의 실패가 봇 전체를 멈추지 않게
        logger.exception("카드 등록 실패: %s", body)
        return f"❌ 등록 실패: {e}", False, None
    created = bool(res.get("success")) and not res.get("duplicate")
    return _format_reply(kind, res), created, res.get("note_id")


def _safe_call(fn, what):
    if not fn:
        return
    try:
        fn()
    except Exception:
        logger.exception("%s 실패", what)


class PendingChoices:
    """버튼을 누르기 전의 한국어 → 영어 후보. 메모리에만 두고 오래된 것부터 버린다.

    봇이 재시작되면 사라지고, 그때 누른 버튼은 '만료'로 답한다. 토큰은 무작위라
    재시작 뒤 같은 토큰이 다른 후보를 가리키는 일이 없다.
    """

    def __init__(self, max_entries=50):
        self.max_entries = max_entries
        self._items = {}

    def put(self, source, kind, candidates, lang="en"):
        token = secrets.token_hex(4)
        while token in self._items:
            token = secrets.token_hex(4)
        self._items[token] = {"source": source, "kind": kind, "candidates": list(candidates), "lang": lang}
        while len(self._items) > self.max_entries:
            self._items.pop(next(iter(self._items)))
        return token

    def get(self, token):
        return self._items.get(token)

    def take(self, token):
        return self._items.pop(token, None)


def _suggest(line, post_backend, pending, lang="en"):
    """한국어 한 줄의 영어(또는 중국어) 후보를 받아 버튼 메시지(dict)를 만든다."""
    kind, body = classify(line)
    target = "중국어" if lang == "zh" else "영어"
    key = "zh" if lang == "zh" else "en"
    payload = {"text": body, "kind": "vocab" if lang == "zh" else kind}
    if lang == "zh":
        payload["lang"] = "zh"
    payload["use_free_router"] = True
    try:
        res = post_backend("/api/cards/suggest", payload)
    except Exception as e:
        logger.exception("%s 후보 생성 실패: %s", target, body)
        return {"text": f"❌ {target} 후보 생성 실패 ({body}): {e}"}
    candidates = [c for c in (res or {}).get("candidates") or [] if isinstance(c, dict) and c.get(key)]
    if not (res or {}).get("success") or not candidates:
        return {"text": f"❌ {target} 후보 생성 실패 ({body}): {(res or {}).get('error') or '후보 없음'}"}
    kind = "vocab" if lang == "zh" else (res.get("kind") or kind)
    token = pending.put(body, kind, candidates, lang)
    lines = [f"🔎 {body}" + (" → 중국어" if lang == "zh" else "")]
    for i, c in enumerate(candidates, 1):
        pinyin = f" [{c['pinyin']}]" if c.get("pinyin") else ""
        meaning = f" — {c['ko']}" if c.get("ko") else ""
        note = f"\n   {c['note']}" if c.get("note") else ""
        lines.append(f"{i}. {c[key]}{pinyin}{meaning}{note}")
    lines.append(f"\n등록할 {'문장' if kind == 'sentence' else '표현'}을 고르세요.")
    keyboard = [[{"text": f"{i}. {c[key]}" + (f" {c['pinyin']}" if c.get("pinyin") else "")[:60],
                  "callback_data": f"ko:{token}:{i - 1}"}]
                for i, c in enumerate(candidates, 1)]
    keyboard.append([{"text": "취소", "callback_data": f"ko:{token}:x"}])
    return {"text": "\n".join(lines), "reply_markup": {"inline_keyboard": keyboard}}


def handle_message(text, chat_id, allowed_chat_id, post_backend, on_added=None, history=None, undo=None,
                   pending=None):
    """보낼 메시지 목록 [{"text", "reply_markup"?}]을 돌려준다. 허락되지 않은 채팅이면 None (무시).

    여러 줄이면 영어 줄은 줄마다 등록해 답장 하나로 모으고 (최대 MAX_LINES줄), 한글이 든 줄은
    줄마다 후보 버튼 메시지를 따로 보낸다. 새 카드가 하나라도 생기면 on_added()를 한 번 부른다
    (AnkiWeb 동기화용). /undo는 undo()로 처리한다.
    """
    if chat_id != allowed_chat_id:
        logger.warning("허락되지 않은 채팅 %s 무시", chat_id)
        return None
    stripped = (text or "").strip()
    if stripped.split("@")[0] == "/undo" and undo is not None:
        reply = undo()
        if reply.startswith("🗑"):
            _safe_call(on_added, "삭제 후 동기화")
        return [{"text": reply}]
    lines = [l.strip() for l in stripped.splitlines() if l.strip()]
    # /zh 한국어: 이 메시지의 모든 줄을 중국어로 처리한다
    zh_mode = False
    if lines and lines[0].split()[0].split("@")[0] == "/zh":
        zh_mode = True
        first = lines[0].split(None, 1)
        lines = ([first[1].strip()] if len(first) > 1 and first[1].strip() else []) + lines[1:]
        if not lines:
            return [{"text": ZH_USAGE}]
    # /start 같은 텔레그램 명령은 카드로 만들지 않는다
    if not lines or lines[0].startswith("/"):
        return [{"text": USAGE}]
    if len(lines) > MAX_LINES:
        return [{"text": f"한 번에 {MAX_LINES}줄까지 보낼 수 있어요 ({len(lines)}줄 받음). 나눠서 보내 주세요."}]

    if pending is None:
        pending = PendingChoices()
    replies, choices, added = [], [], 0
    for line in lines:
        if zh_mode and is_korean(line):
            choices.append(_suggest(line, post_backend, pending, lang="zh"))
            continue
        if is_korean(line):
            choices.append(_suggest(line, post_backend, pending))
            continue
        if is_chinese(line):
            reply, created, note_id = _register_zh(line, post_backend)
        elif zh_mode:
            replies.append(f"❌ /zh 뒤에는 한국어나 한자를 써 주세요: {line}")
            continue
        else:
            reply, created, note_id = _register(line, post_backend)
        replies.append(reply)
        if created:
            added += 1
            if history is not None and note_id:
                history.push(note_id, line)
    if added:
        _safe_call(on_added, "등록 후 처리")
    out = []
    if len(replies) == 1:
        out.append({"text": replies[0]})
    elif replies:
        out.append({"text": f"📥 {len(replies)}줄 처리 (새 카드 {added}장)\n\n" + "\n\n".join(replies)})
    return out + choices


def handle_text(text, chat_id, allowed_chat_id, post_backend, on_added=None, history=None, undo=None,
                pending=None):
    """handle_message의 답장 글자만 이어 붙여 돌려준다. 허락되지 않은 채팅이면 None."""
    msgs = handle_message(text, chat_id, allowed_chat_id, post_backend, on_added, history, undo, pending)
    return None if msgs is None else "\n\n".join(m["text"] for m in msgs)


def handle_callback(data, chat_id, allowed_chat_id, post_backend, pending, on_added=None, history=None):
    """후보 버튼을 눌렀을 때. 결과 문자열을 돌려준다 (원래 메시지를 이걸로 고친다). 다른 채팅이면 None.

    누른 후보는 목록에서 빼서 두 번 눌러도 한 번만 등록한다.
    """
    if chat_id != allowed_chat_id:
        logger.warning("허락되지 않은 채팅 %s의 버튼 무시", chat_id)
        return None
    parts = (data or "").split(":")
    if len(parts) != 3 or parts[0] != "ko":
        return EXPIRED
    _, token, choice = parts
    entry = pending.get(token)
    if entry is None:
        return EXPIRED
    if choice == "x":
        pending.take(token)
        return f"취소했어요: {entry['source']}"
    if not choice.isdigit() or int(choice) >= len(entry["candidates"]):
        return EXPIRED
    pending.take(token)
    cand = entry["candidates"][int(choice)]
    if entry.get("lang") == "zh":
        extra = {"meaning": cand.get("ko") or entry["source"], "tags": [KO_TAG]}
        if cand.get("pinyin"):
            extra["pinyin"] = cand["pinyin"]
        reply, created, note_id = _register_zh(cand["zh"], post_backend, extra)
        if created:
            if history is not None and note_id:
                history.push(note_id, cand["zh"])
            _safe_call(on_added, "등록 후 처리")
        return f"{reply}\n← {entry['source']}"
    if entry["kind"] == "sentence":
        extra = {"translation": entry["source"], "tags": [KO_TAG]}
    else:
        extra = {"meaning": cand.get("ko") or entry["source"], "tags": [KO_TAG]}
    reply, created, note_id = _register(cand["en"], post_backend, kind=entry["kind"], extra=extra)
    if created:
        if history is not None and note_id:
            history.push(note_id, cand["en"])
        _safe_call(on_added, "등록 후 처리")
    return f"{reply}\n← {entry['source']}"


class AddedHistory:
    """봇으로 새로 넣은 카드 목록 (/undo용). 봇이 재시작돼도 남도록 파일에 둔다."""
    MAX = 50

    def __init__(self, path):
        self.path = Path(path)

    def entries(self):
        try:
            data = json.loads(self.path.read_text())
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, entries):
        self.path.write_text(json.dumps(entries[-self.MAX:], ensure_ascii=False))

    def push(self, note_id, label):
        self._save(self.entries() + [{"note_id": note_id, "label": label}])

    def pop(self):
        entries = self.entries()
        if entries:
            entries.pop()
            self._save(entries)


def undo_last(history, anki, now):
    """마지막으로 넣은 카드를 지운다. 복습했거나 24시간이 지났으면 지우지 않는다."""
    entries = history.entries()
    if not entries:
        return "되돌릴 카드가 없어요 (봇으로 넣은 카드만 되돌릴 수 있어요)."
    last = entries[-1]
    note_id, label = last["note_id"], last["label"]
    reps = anki.reps(note_id)
    if reps is None:
        history.pop()
        return f"'{label}'은(는) 이미 Anki에서 지워져 목록에서만 뺐어요. 한 번 더 보내면 그 전 카드를 되돌려요."
    if reps > 0:
        return f"'{label}'은(는) 복습 기록이 있어 지우지 않았어요. 필요하면 Anki에서 직접 지워 주세요."
    age = now - datetime.datetime.fromtimestamp(note_id / 1000, tz=datetime.timezone.utc)
    if age > UNDO_WINDOW:
        return f"'{label}'은(는) 넣은 지 24시간이 지나 지우지 않았어요. 필요하면 Anki에서 직접 지워 주세요."
    anki.delete(note_id)
    history.pop()
    return f"🗑 삭제: {label}"


class AnkiForUndo:
    """undo_last가 쓰는 AnkiConnect 호출."""

    @staticmethod
    def reps(note_id):
        from integrations.anki_connect import AnkiConnector
        info = AnkiConnector.invoke("notesInfo", notes=[note_id])
        if not info or not info[0] or not info[0].get("cards"):
            return None
        cards = AnkiConnector.invoke("cardsInfo", cards=info[0]["cards"])
        return sum(c.get("reps", 0) for c in cards)

    @staticmethod
    def delete(note_id):
        from core.link_manager import LinkManager
        from integrations.anki_connect import AnkiConnector
        AnkiConnector.invoke("deleteNotes", notes=[note_id])
        # 링크 색인과, 문장 등록 때 단어 카드 '예문'에 덧붙인 문장도 되돌린다
        LinkManager.remove_note(note_id)


def _quietly(fn, what, *args):
    if not fn:
        return
    try:
        fn(*args)
    except Exception as e:
        # 예외 메시지에 토큰이 든 URL이 담길 수 있어 종류만 남긴다
        logger.warning("%s 실패: %s", what, type(e).__name__)


def _process_callback(cq, allowed_chat_id, post_backend, on_added, history, pending, answer_callback,
                      edit_message):
    # 버튼의 로딩 표시를 멈추려면 어느 채팅이든 응답해야 한다. 등록은 오래 걸리니 먼저 답한다.
    _quietly(answer_callback, "버튼 응답", cq.get("id"), "처리 중…")
    msg = cq.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    if chat_id is None or pending is None:
        return
    result = handle_callback(cq.get("data"), chat_id, allowed_chat_id, post_backend, pending, on_added, history)
    if result is not None:
        _quietly(edit_message, "메시지 수정", chat_id, msg.get("message_id"), result)


def process_updates(updates, allowed_chat_id, post_backend, send, on_added=None, history=None, undo=None,
                    pending=None, answer_callback=None, edit_message=None):
    """업데이트 묶음을 처리하고 다음 offset을 돌려준다. 실패한 메시지도 건너뛴다 (재처리 반복 방지).

    send(chat_id, text[, reply_markup=...]), answer_callback(callback_id, text),
    edit_message(chat_id, message_id, text). 버튼(callback_query)은 결과로 원래 메시지를 고친다.
    """
    offset = None
    for upd in updates:
        offset = upd["update_id"] + 1
        if upd.get("callback_query"):
            _process_callback(upd["callback_query"], allowed_chat_id, post_backend, on_added, history, pending,
                              answer_callback, edit_message)
            continue
        msg = upd.get("message") or {}
        text = msg.get("text")
        chat_id = (msg.get("chat") or {}).get("id")
        if text is None or chat_id is None:
            continue
        msgs = handle_message(text, chat_id, allowed_chat_id, post_backend, on_added, history, undo, pending)
        for m in msgs or []:
            kw = {"reply_markup": m["reply_markup"]} if m.get("reply_markup") else {}
            try:
                send(chat_id, m["text"], **kw)
            except Exception as e:
                logger.warning("답장 전송 실패: %s", type(e).__name__)
    return offset


def _post_backend(path, payload):
    try:
        r = requests.post(BACKEND_URL + path, json=payload, timeout=_BACKEND_TIMEOUT_SEC)
    except requests.RequestException as e:
        raise BackendError(f"백엔드 연결 실패 ({type(e).__name__})") from e
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = r.text[:200]
        raise BackendError(str(detail))
    return r.json()


def run(token, allowed_chat_id):
    api = f"https://api.telegram.org/bot{token}"
    session = requests.Session()

    def send(chat_id, text, reply_markup=None):
        body = {"chat_id": chat_id, "text": text}
        if reply_markup:
            body["reply_markup"] = reply_markup
        session.post(f"{api}/sendMessage", json=body, timeout=30)

    def answer_callback(callback_id, text):
        session.post(f"{api}/answerCallbackQuery", json={"callback_query_id": callback_id, "text": text},
                     timeout=30)

    def edit_message(chat_id, message_id, text):
        # 버튼을 지워 다시 누를 수 없게 한다 (reply_markup을 빼면 키보드가 사라진다)
        session.post(f"{api}/editMessageText",
                     json={"chat_id": chat_id, "message_id": message_id, "text": text}, timeout=30)

    notify = anki_sync.telegram_notifier()

    def sync_in_background():
        # 답장을 늦추지 않도록 따로 돌린다. AnkiConnect가 요청을 차례로 처리하므로 겹쳐도 안전하다.
        threading.Thread(target=anki_sync.sync_and_report,
                         args=(anki_sync.anki_connect_sync, notify), daemon=True).start()

    history = AddedHistory(HISTORY_PATH)
    pending = PendingChoices()
    # '/'만 쳐도 명령이 자동완성되게 메뉴에 올린다 (실패해도 봇은 그대로 돈다)
    _quietly(lambda: session.post(f"{api}/setMyCommands", json={"commands": BOT_COMMANDS}, timeout=30),
             "명령 메뉴 등록")
    undo = lambda: undo_last(history, AnkiForUndo, datetime.datetime.now(datetime.timezone.utc))

    offset = None
    logger.info("텔레그램 폴링 시작 (허락된 채팅 %s)", allowed_chat_id)
    while True:
        try:
            r = session.get(f"{api}/getUpdates",
                            params={"timeout": _POLL_TIMEOUT_SEC, "offset": offset, "allowed_updates": '["message", "callback_query"]'},
                            timeout=_POLL_TIMEOUT_SEC + 10)
            updates = r.json().get("result", [])
        except Exception as e:
            # 토큰이 URL에 들어 있으니 예외 메시지를 그대로 남기지 않는다
            logger.warning("getUpdates 실패: %s", type(e).__name__)
            time.sleep(5)
            continue
        new_offset = process_updates(updates, allowed_chat_id, _post_backend, send, sync_in_background,
                                     history, undo, pending, answer_callback, edit_message)
        if new_offset is not None:
            offset = new_offset


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # requests/urllib3 디버그 로그에 토큰 URL이 찍히지 않게
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    run(os.environ["TELEGRAM_BOT_TOKEN"], int(os.environ["TELEGRAM_ALLOWED_CHAT_ID"]))


if __name__ == "__main__":
    main()
