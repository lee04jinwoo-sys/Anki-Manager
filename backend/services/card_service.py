import os
import io
import re
import html
import uuid
import base64
import logging
import subprocess
import concurrent.futures
from typing import List, Dict, Any, Optional

import gtts
from config import (
    ANKI_URL, DECK_SENTENCE, MODEL_SENTENCE, DECK_VOCAB, MODEL_VOCAB, DECK_GRAMMAR, MODEL_GRAMMAR,
    DECK_KNOWLEDGE, MODEL_KNOWLEDGE, DECK_ZH_VOCAB, MODEL_ZH_VOCAB, NOTE_COMPLETOR_ZH_SYS_INSTRUCT,
    AUDIO_ADDER_MAX_WORKERS, NOTE_TYPES_CONFIG
)
from integrations.anki_connect import AnkiConnector
from integrations.audio import AnkiTTSFiller
from core.completer import NoteCompleter, normalize_vocab_placeholders
from core.link_manager import LinkManager
from backend.schemas.cards import (
    SentenceCreateRequest, SentenceBulkCreateRequest,
    VocabCreateRequest, VocabBulkCreateRequest, GrammarCreateRequest, KnowledgeCreateRequest,
    CardResponse, BulkCardResponse, CardStatusResponse,
    SuggestRequest, SuggestCandidate, SuggestResponse, ZhVocabCreateRequest,
)

logger = logging.getLogger("CardService")

_audio_executor = concurrent.futures.ThreadPoolExecutor(
    max_workers=AUDIO_ADDER_MAX_WORKERS,
    thread_name_prefix="anki_audio"
)

def queue_background_audio(note_id: int, text: str, is_sentence: bool = True) -> None:
    """백그라운드에서 TTS 오디오를 비동기로 생성하여 카드의 '소리' 필드에 안전하게 연결"""
    def _worker():
        try:
            if is_sentence:
                sound_tag = generate_sentence_audio(text)
            else:
                sound_tag, _ = AnkiTTSFiller.generate_gtts(text)
            if sound_tag:
                AnkiConnector.update_note_fields(note_id, {"소리": sound_tag})
                logger.info(f"Background audio attached to note {note_id}: {sound_tag}")
        except Exception as e:
            logger.warning(f"Background audio generation failed for note {note_id}: {e}")

    _audio_executor.submit(_worker)

_tts_client = None
try:
    from google.cloud import texttospeech
    _tts_client = texttospeech.TextToSpeechClient()
except Exception as e:
    logger.warning(f"GCP TTS Client unavailable, using gTTS: {e}")


def check_anki_status() -> CardStatusResponse:
    try:
        AnkiConnector.invoke("deckNames")
        connected = True
    except Exception:
        connected = False
    return CardStatusResponse(
        anki_connected=connected,
        gateway="Anki Manager Central Gateway v2",
        anki_url=ANKI_URL
    )


def launch_anki_app() -> Dict[str, Any]:
    try:
        subprocess.run(["open", "-a", "Anki"], check=True)
        return {"success": True, "message": "Anki launched successfully"}
    except Exception as e:
        logger.error(f"Failed to launch Anki: {e}")
        return {"success": False, "error": str(e)}


def generate_sentence_audio(text: str) -> str:
    clean_text = text.strip()
    if not clean_text:
        return ""

    # 한자가 포함되어 있으면 중국어 1.0배속 Chirp3-HD 생성
    is_chinese = bool(re.search(r'[\u4e00-\u9fff]', clean_text))

    # 1. Try GCP Chirp3-HD / Studio voices
    global _tts_client
    if _tts_client is not None:
        try:
            if is_chinese:
                sound_tag, _ = AnkiTTSFiller.generate_chinese_tts(_tts_client, clean_text)
            else:
                sound_tag, _ = AnkiTTSFiller.generate_random_tts(_tts_client, clean_text)
            if sound_tag:
                return sound_tag
        except Exception as err:
            logger.warning(f"GCP TTS failed for '{clean_text}': {err}")

    # 문장 카드는 GCP Chirp/Studio 실패 시 gTTS로 폴백하지 않고 빈 소리로 남김
    logger.warning(f"Sentence audio generation skipped (Chirp unavailable/failed) for: {clean_text[:20]}...")
    return ""


def add_notes_skipping_failures(notes: List[Dict[str, Any]]) -> List[Optional[int]]:
    """notes와 같은 순서로 note id(추가 못 한 것은 None)를 돌려준다.

    AnkiConnect addNotes는 하나라도 실패하면 배치 전체를 롤백하므로,
    canAddNotes로 추가 가능한 노트만 골라 넣는다.
    """
    if not notes:
        return []
    can_add = AnkiConnector.invoke("canAddNotes", notes=notes) or [False] * len(notes)
    addable = [n for n, ok in zip(notes, can_add) if ok]
    try:
        added_ids = iter(AnkiConnector.invoke("addNotes", notes=addable) or []) if addable else iter(())
        return [next(added_ids, None) if ok else None for ok in can_add]
    except Exception as e:
        # 확인과 추가 사이에 상태가 바뀐 경우: 한 장씩 추가
        logger.warning(f"addNotes batch failed, falling back to one-by-one: {e}")
        results: List[Optional[int]] = []
        for n, ok in zip(notes, can_add):
            if not ok:
                results.append(None)
                continue
            try:
                results.append(AnkiConnector.invoke("addNote", note=n))
            except Exception:
                results.append(None)
        return results


def clean_vocab_example(example: str) -> str:
    """예문에서 불필요한 마크다운 및 태그 정제"""
    if not example:
        return ""
    cleaned = re.sub(r'<\/?b>', '', example)
    cleaned = re.sub(r'\*\*(.*?)\*\*', r'\1', cleaned)
    return cleaned.strip()


def create_sentence_card(req: SentenceCreateRequest) -> CardResponse:
    text = req.sentence.strip()
    if not text:
        return CardResponse(success=False, error="Sentence cannot be empty")

    translation = req.translation.strip() if req.translation else ""

    # 1. Enrich translation if missing
    if not translation and req.auto_enrich:
        try:
            completer = NoteCompleter(use_router=req.use_free_router)
            res = completer.enrich_sentences([text])
            if res and isinstance(res[0], dict) and "해설" in res[0]:
                translation = res[0]["해설"]
        except Exception as e:
            logger.warning(f"AI translation enrichment failed: {e}")

    fields = {
        "문장": text,
        "해설": translation,
        "소리": ""
    }

    try:
        add_kwargs: Dict[str, Any] = {
            "deck_name": DECK_SENTENCE,
            "model_name": MODEL_SENTENCE,
            "fields": fields,
            "options": {"allowDuplicate": False},
        }
        if req.tags:
            add_kwargs["tags"] = list(dict.fromkeys(t.strip() for t in req.tags if t.strip()))
        note_id = AnkiConnector.add_note(**add_kwargs)

        # 백그라운드 비동기 오디오 큐 등록 (사용자 대기 시간 0초)
        if req.generate_audio and note_id:
            queue_background_audio(note_id, text, is_sentence=True)

        # Real-time incremental link indexing
        try:
            LinkManager.index_single_sentence(note_id, text)
        except Exception as link_err:
            logger.warning(f"Incremental link indexing warning: {link_err}")

        return CardResponse(
            success=True,
            note_id=note_id,
            data={"sentence": text, "translation": translation, "sound": "queued"}
        )
    except Exception as e:
        err_msg = str(e)
        if "duplicate" in err_msg.lower():
            return CardResponse(
                success=True,
                duplicate=True,
                data={"sentence": text, "translation": translation}
            )
        logger.error(f"Error creating sentence card: {e}")
        return CardResponse(success=False, error=err_msg)


def create_bulk_sentences(req: SentenceBulkCreateRequest) -> BulkCardResponse:
    if not req.items:
        return BulkCardResponse(success=True, count=0, total=0)

    # 1. Ensure translations across all items
    items_to_process = []
    missing_indices = []
    for i, item in enumerate(req.items):
        s = item.sentence.strip()
        t = item.translation.strip() if item.translation else ""
        items_to_process.append({"sentence": s, "translation": t})
        if not t and req.auto_enrich and s:
            missing_indices.append(i)

    if missing_indices and req.auto_enrich:
        try:
            completer = NoteCompleter()
            sentences_to_enrich = [items_to_process[i]["sentence"] for i in missing_indices]
            enriched = completer.enrich_sentences(sentences_to_enrich)
            if enriched and len(enriched) == len(missing_indices):
                for orig_idx, enr in zip(missing_indices, enriched):
                    if isinstance(enr, dict) and "해설" in enr:
                        items_to_process[orig_idx]["translation"] = enr["해설"]
        except Exception as e:
            logger.warning(f"Bulk AI translation enrichment warning: {e}")

    # 2. Process in chunks of 50 (Instant addNotes without audio blocking)
    CHUNK_SIZE = 50
    chunks = [items_to_process[i:i + CHUNK_SIZE] for i in range(0, len(items_to_process), CHUNK_SIZE)]
    total_success_count = 0
    total_skipped = 0
    chunk_errors: list[str] = []

    for chunk in chunks:
        chunk_payload = []
        raw_sentences = []
        for item in chunk:
            s = item["sentence"]
            t = item["translation"]
            if s:
                chunk_payload.append({
                    "deckName": DECK_SENTENCE,
                    "modelName": MODEL_SENTENCE,
                    "fields": {
                        "문장": s,
                        "해설": t,
                        "소리": ""
                    },
                    "options": {"allowDuplicate": False}
                })
                raw_sentences.append(s)

        if not chunk_payload:
            continue

        try:
            results = add_notes_skipping_failures(chunk_payload)
            total_skipped += sum(1 for nid in results if not nid)
            for nid, s_text in zip(results, raw_sentences):
                if nid:
                    total_success_count += 1
                    # 백그라운드 오디오 큐 등록
                    if req.generate_audio:
                        queue_background_audio(nid, s_text, is_sentence=True)
                    try:
                        LinkManager.index_single_sentence(nid, s_text)
                    except Exception:
                        pass
        except Exception as chunk_err:
            logger.error(f"Error adding sentence chunk: {chunk_err}")
            chunk_errors.append(str(chunk_err))

    if chunk_errors:
        return BulkCardResponse(
            success=False,
            count=total_success_count,
            total=len(req.items),
            skipped=total_skipped,
            error="; ".join(chunk_errors),
        )
    return BulkCardResponse(success=True, count=total_success_count, total=len(req.items), skipped=total_skipped)


_HANGUL = re.compile(r"[\uac00-\ud7a3\u3131-\u318e]")
_HANZI = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
SUGGEST_MAX_CANDIDATES = 3
SUGGEST_SYS_INSTRUCT = (
    "당신은 한국인 영어 학습자를 돕는 원어민 영어 코치입니다. JSON으로만 응답하세요. "
    "한국어 표현을 원어민이 실제로 쓰는 자연스러운 영어로 옮기고, 직역투·콩글리시는 피합니다."
)


def _suggest_prompt_zh(text: str) -> str:
    return (
        "아래 한국어 단어·표현에 해당하는 중국어(보통화) 표현을 간체자로 주세요. 전문 용어면 그 분야의 "
        "표준 용어를 먼저 주고, 중국인이 실제로 쓰는 말이 여럿이면 각각 후보로 주세요.\n"
        f"후보는 1~{SUGGEST_MAX_CANDIDATES}개, 가장 자연스럽고 흔한 것부터. 병음은 성조 부호 포함 소문자.\n"
        '반환 형식: {"candidates": [{"zh": "<간체>", "pinyin": "<병음>", "ko": "<그 중국어의 한국어 뜻>", '
        '"note": "<쓰임·뉘앙스 한 줄, 한국어>"}]}\n\n'
        f"[한국어]: {text}"
    )


def _suggest_prompt(text: str, kind: str) -> str:
    if kind == "sentence":
        target = ("아래 한국어 문장을 원어민이 실제로 말할 자연스러운 영어 문장으로 옮기세요. "
                  "말투·격식이 다른 버전이 있으면 서로 다른 후보로 주세요.")
    else:
        target = ("아래 한국어 단어·표현에 해당하는 영어 표현을 주세요. 전문 용어면 그 분야의 표준 용어를 "
                  "먼저 주고, 명사형·동사구처럼 실제로 쓰이는 형태가 여럿이면 각각 후보로 주세요. "
                  "목적어 자리는 sb/sth 대신 A, B로 씁니다.")
    return (
        f"{target}\n"
        f"후보는 1~{SUGGEST_MAX_CANDIDATES}개, 가장 자연스럽고 흔한 것부터.\n"
        '반환 형식: {"candidates": [{"en": "<영어>", "ko": "<그 영어의 한국어 뜻>", '
        '"note": "<쓰임·뉘앙스 한 줄, 한국어>"}]}\n\n'
        f"[한국어]: {text}"
    )


def suggest_english(req: SuggestRequest) -> SuggestResponse:
    """한국어 입력에 맞는 영어(lang=en) 또는 중국어(lang=zh) 표현 후보를 1~3개 돌려준다.

    카드는 만들지 않는다 (사용자가 고른 뒤 등록). 중국어는 아직 단어 후보만 만든다.
    """
    text = (req.text or "").strip()
    lang = "zh" if req.lang == "zh" else "en"
    if lang == "zh":
        kind = "vocab"
    else:
        kind = req.kind if req.kind in ("vocab", "sentence") else (
            "sentence" if text.endswith((".", "?", "!")) else "vocab")
    fail = lambda msg: SuggestResponse(success=False, lang=lang, kind=kind, source=text, error=msg)
    if not text or not _HANGUL.search(text):
        return fail("한국어가 들어 있지 않습니다")

    try:
        completer = NoteCompleter(use_router=req.use_free_router)
        if lang == "zh":
            res = completer._generate(_suggest_prompt_zh(text), sys_instruct=NOTE_COMPLETOR_ZH_SYS_INSTRUCT)
        else:
            res = completer._generate(_suggest_prompt(text, kind), sys_instruct=SUGGEST_SYS_INSTRUCT)
    except Exception as e:
        logger.warning(f"Suggestion ({lang}) failed: {e}")
        return fail(f"후보 생성 실패: {e}")

    raw = res.get("candidates") if isinstance(res, dict) else None
    candidates: List[SuggestCandidate] = []
    seen = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        ko = str(item.get("ko") or "").strip()
        note = str(item.get("note") or "").strip()
        if lang == "zh":
            zh = "".join(str(item.get("zh") or "").split())
            if not zh or not _HANZI.search(zh) or _HANGUL.search(zh) or re.search(r"[A-Za-z]", zh) or zh in seen:
                continue
            seen.add(zh)
            candidates.append(SuggestCandidate(zh=zh, pinyin=str(item.get("pinyin") or "").strip(), ko=ko, note=note))
        else:
            en = " ".join(str(item.get("en") or "").split())
            if not en or _HANGUL.search(en) or en.lower() in seen:
                continue
            seen.add(en.lower())
            candidates.append(SuggestCandidate(en=en, ko=ko, note=note))
        if len(candidates) == SUGGEST_MAX_CANDIDATES:
            break

    if not candidates:
        return fail(f"쓸 만한 {'중국어' if lang == 'zh' else '영어'} 후보를 받지 못했습니다")
    return SuggestResponse(success=True, lang=lang, kind=kind, source=text, candidates=candidates)


_ZH_VOCAB_FIELDS = ("뜻", "한어병음", "품사", "예문")


def create_zh_vocab_card(req: ZhVocabCreateRequest) -> CardResponse:
    """중국어 단어 카드. 주어진 필드는 그대로 두고, 빈 뜻·병음·품사·예문만 중국어 지침으로 채운다."""
    word = "".join((req.word or "").split())
    if not word or not _HANZI.search(word):
        return CardResponse(success=False, error="중국어(한자) 단어가 아닙니다")

    fields = {"단어": word, "뜻": (req.meaning or "").strip(), "한어병음": (req.pinyin or "").strip(),
              "품사": (req.pos or "").strip(), "예문": (req.example or "").strip()}
    missing = [f for f in _ZH_VOCAB_FIELDS if not fields[f]]
    if req.auto_enrich and missing:
        try:
            completer = NoteCompleter(use_router=req.use_free_router)
            filled = completer.complete_fields(MODEL_ZH_VOCAB, word, dict(fields), missing) or {}
            for f in missing:
                if isinstance(filled.get(f), str) and filled[f].strip():
                    fields[f] = filled[f].strip()
        except Exception as e:
            logger.warning(f"Chinese vocab enrichment failed: {e}")

    try:
        note_id = AnkiConnector.add_note(
            deck_name=DECK_ZH_VOCAB,
            model_name=MODEL_ZH_VOCAB,
            fields={**fields, "소리": ""},
            tags=list(dict.fromkeys(t.strip() for t in req.tags if t.strip())),
            options={"allowDuplicate": False},
        )
    except Exception as e:
        if "duplicate" in str(e).lower():
            return CardResponse(success=True, duplicate=True, error="이미 Anki에 등록된 중국어 단어입니다",
                                data={"word": word})
        logger.error(f"Error creating Chinese vocab card: {e}")
        return CardResponse(success=False, error=str(e))

    # 한자가 들어 있으면 중국어 Chirp3-HD로 읽는다 (generate_sentence_audio)
    if req.generate_audio and note_id:
        queue_background_audio(note_id, word, is_sentence=True)
    try:
        LinkManager.index_single_vocab(note_id, word, fields["뜻"], fields["품사"], lang="zh")
    except Exception as link_err:
        logger.warning(f"Incremental zh vocab link indexing warning: {link_err}")
    return CardResponse(success=True, note_id=note_id,
                        data={"word": word, "meaning": fields["뜻"], "pinyin": fields["한어병음"],
                              "pos": fields["품사"]})


def create_vocab_card(req: VocabCreateRequest) -> CardResponse:
    norm_word = normalize_vocab_placeholders(req.word.strip())
    if not norm_word:
        return CardResponse(success=False, error="Word cannot be empty")

    meaning = req.meaning.strip() if req.meaning else ""
    pos = req.pos.strip() if req.pos else ""
    example = clean_vocab_example(req.example.strip() if req.example else "")

    # 1. AI Enrichment if needed
    if req.auto_enrich and (not meaning or not example):
        try:
            completer = NoteCompleter(use_router=req.use_free_router)
            enriched = completer.enrich_vocab([{"단어": norm_word, "뜻": meaning}])
            if enriched and len(enriched) > 0:
                v = enriched[0]
                if not meaning:
                    meaning = v.get("뜻", "")
                if not pos:
                    pos = v.get("품사", "")
                if not example:
                    example = clean_vocab_example(v.get("예문", ""))
        except Exception as e:
            logger.warning(f"AI vocab enrichment failed: {e}")

    fields = {
        "단어": norm_word,
        "뜻": meaning,
        "품사": pos,
        "예문": example,
        "소리": ""
    }

    from backend.services.corpus_service import evaluate_expression_rank_and_tier
    _, freq_tier = evaluate_expression_rank_and_tier(norm_word)

    try:
        vocab_tags = list(dict.fromkeys([freq_tier, *(t.strip() for t in req.tags if t.strip())]))
        note_id = AnkiConnector.add_note(
            deck_name=DECK_VOCAB,
            model_name=MODEL_VOCAB,
            fields=fields,
            tags=vocab_tags,
            options={"allowDuplicate": False}
        )

        # 백그라운드 비동기 오디오 큐 등록
        if req.generate_audio and note_id:
            queue_background_audio(note_id, norm_word, is_sentence=False)

        # Real-time incremental link indexing
        try:
            LinkManager.index_single_vocab(note_id, norm_word, meaning, pos)
        except Exception as link_err:
            logger.warning(f"Incremental vocab link indexing warning: {link_err}")

        return CardResponse(
            success=True,
            note_id=note_id,
            data={"word": norm_word, "meaning": meaning, "pos": pos}
        )
    except Exception as e:
        err_msg = str(e)
        if "duplicate" in err_msg.lower():
            return CardResponse(
                success=True,
                duplicate=True,
                error="이미 Anki에 등록된 단어/표현입니다 (중복 방지)",
                data={"word": norm_word}
            )
        logger.error(f"Error creating vocab card: {e}")
        return CardResponse(success=False, error=err_msg)


def create_bulk_vocabs(req: VocabBulkCreateRequest) -> BulkCardResponse:
    if not req.items:
        return BulkCardResponse(success=True, count=0, total=0)

    CHUNK_SIZE = 50
    chunks = [req.items[i:i + CHUNK_SIZE] for i in range(0, len(req.items), CHUNK_SIZE)]
    total_success_count = 0
    total_skipped = 0
    chunk_errors: list[str] = []

    for chunk in chunks:
        chunk_payload = []
        raw_items = []
        for item in chunk:
            raw_word = item.word.strip()
            norm_word = normalize_vocab_placeholders(raw_word)
            if not norm_word:
                continue

            meaning = item.meaning.strip() if item.meaning else ""
            pos = item.pos.strip() if item.pos else ""
            example = clean_vocab_example(item.example.strip() if item.example else "")

            if req.auto_enrich and (not meaning or not example):
                try:
                    completer = NoteCompleter(use_router=True)
                    enriched = completer.enrich_vocab([{"단어": norm_word, "뜻": meaning}])
                    if enriched and isinstance(enriched[0], dict):
                        ai_res = enriched[0]
                        meaning = meaning or ai_res.get("뜻", "")
                        pos = pos or ai_res.get("품사", "")
                        example = example or clean_vocab_example(ai_res.get("예문", ""))
                except Exception as ai_err:
                    logger.warning(f"Bulk vocab AI enrichment failed for '{norm_word}': {ai_err}")

            from backend.services.corpus_service import evaluate_expression_rank_and_tier
            _, freq_tier = evaluate_expression_rank_and_tier(norm_word)

            chunk_payload.append({
                "deckName": DECK_VOCAB,
                "modelName": MODEL_VOCAB,
                "fields": {
                    "단어": norm_word,
                    "뜻": meaning,
                    "품사": pos,
                    "예문": example,
                    "소리": ""
                },
                "tags": [freq_tier],
                "options": {"allowDuplicate": False}
            })
            raw_items.append((norm_word, meaning, pos))

        if not chunk_payload:
            continue

        try:
            results = add_notes_skipping_failures(chunk_payload)
            total_skipped += sum(1 for nid in results if not nid)
            for nid, (w, m, p) in zip(results, raw_items):
                if nid:
                    total_success_count += 1
                    # 백그라운드 오디오 큐 등록
                    if req.generate_audio:
                        queue_background_audio(nid, w, is_sentence=False)
                    try:
                        LinkManager.index_single_vocab(nid, w, m, p)
                    except Exception:
                        pass
        except Exception as chunk_err:
            logger.error(f"Error adding vocab chunk: {chunk_err}")
            chunk_errors.append(str(chunk_err))

    if chunk_errors:
        return BulkCardResponse(
            success=False,
            count=total_success_count,
            total=len(req.items),
            skipped=total_skipped,
            error="; ".join(chunk_errors),
        )
    return BulkCardResponse(success=True, count=total_success_count, total=len(req.items), skipped=total_skipped)


GRAMMAR_OPTION_FIELDS = ["보기1", "보기2", "보기3"]


def _answer_occurrences(sentence: str, answer: str) -> int:
    """English Grammar 앞면 템플릿과 같은 규칙(\\b정답\\b, 대소문자 무시)으로 빈칸이 몇 곳 생기는지 센다."""
    if not answer:
        return 0
    return len(re.findall(r"\b" + re.escape(answer) + r"\b", sentence, flags=re.IGNORECASE))


def _clean_text(text: str) -> str:
    """편집기가 남긴 HTML(<br>, <div>, &nbsp; 등)을 지우고 공백을 하나로 모은다."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _match_case(option: str, answer: str) -> str:
    """보기 첫 글자의 대소문자를 정답에 맞춘다. 대문자 보기만 정답이면 문법을 몰라도 맞힐 수 있다.
    대명사 I는 그대로 둔다."""
    if not option or not answer or not option[0].isalpha() or not answer[0].isalpha():
        return option
    if re.match(r"I\b", option):
        return option
    first = option[0].upper() if answer[0].isupper() else option[0].lower()
    return first + option[1:]


def create_grammar_card(req: GrammarCreateRequest) -> CardResponse:
    """문법 객관식 카드: 문장 속 정답이 빈칸이 되고, 보기1~3 + 정답 네 개가 선택지가 된다."""
    sentence = _clean_text(req.sentence)
    answer = _clean_text(req.answer)
    if not sentence:
        return CardResponse(success=False, error="Sentence cannot be empty")
    hits = _answer_occurrences(sentence, answer)
    if hits == 0:
        return CardResponse(success=False, error=f"정답 '{answer}'이(가) 문장 안에 단어 단위로 없습니다. 빈칸을 만들 수 없습니다.")
    if hits > 1:
        return CardResponse(success=False, error=f"정답 '{answer}'이(가) 문장에 {hits}번 나옵니다. 빈칸이 한 번만 생기도록 정답을 더 길게 잡으세요.")

    # 주어진 오답: 앞뒤 공백 제거, 정답·서로와 겹치는 것 제거, 최대 3개
    seen = {answer.lower()}
    distractors = []
    for d in req.distractors:
        d = _match_case(_clean_text(d), answer)
        if d and d.lower() not in seen:
            seen.add(d.lower())
            distractors.append(d)
    fields = {"문장": sentence, "정답": answer, "해설": (req.translation or "").strip(), "소리": ""}
    for name, value in zip(GRAMMAR_OPTION_FIELDS, distractors[:3]):
        fields[name] = value

    missing = [k for k in ["해설", *GRAMMAR_OPTION_FIELDS] if not fields.get(k)]
    if missing and req.auto_enrich:
        current = {k: v for k, v in fields.items() if v and k != "소리"}
        try:
            # complete_fields_batch는 반환 형식을 명시한다 (complete_fields는 시스템 지침의 다른 스키마로 답한다)
            generated = NoteCompleter(use_router=True).complete_fields_batch(
                MODEL_GRAMMAR, [{"id": 1, "main": sentence, "current": current, "missing": missing}]).get("1") or {}
        except Exception as e:
            logger.warning(f"Grammar enrichment failed: {e}")
            generated = {}
        for k in missing:
            v = generated.get(k)
            if isinstance(v, str) and _clean_text(v):
                v = _clean_text(v)
                fields[k] = _match_case(v, answer) if k in GRAMMAR_OPTION_FIELDS else v

    options = [fields.get(k, "") for k in GRAMMAR_OPTION_FIELDS] + [answer]
    if any(not o for o in options) or len({o.lower() for o in options}) != 4:
        return CardResponse(success=False, error=f"선택지 네 개가 서로 다르게 채워지지 않았습니다: {options}")
    if not fields["해설"]:
        return CardResponse(success=False, error="해설을 만들지 못했습니다.")

    data = {k: v for k, v in fields.items() if k != "소리"}
    try:
        grammar_kwargs: Dict[str, Any] = {
            "deck_name": DECK_GRAMMAR,
            "model_name": MODEL_GRAMMAR,
            "fields": fields,
            "options": {"allowDuplicate": False},
        }
        if req.tags:
            grammar_kwargs["tags"] = list(dict.fromkeys(t.strip() for t in req.tags if t.strip()))
        note_id = AnkiConnector.add_note(**grammar_kwargs)
    except Exception as e:
        if "duplicate" in str(e).lower():
            return CardResponse(success=True, duplicate=True, data=data)
        logger.error(f"Error creating grammar card: {e}")
        return CardResponse(success=False, error=str(e))

    if req.generate_audio and note_id:
        queue_background_audio(note_id, sentence, is_sentence=True)
    try:
        LinkManager.index_single_sentence(note_id, sentence)
    except Exception as link_err:
        logger.warning(f"Incremental link indexing warning: {link_err}")
    _assign_card_decks(note_id, MODEL_GRAMMAR)
    return CardResponse(success=True, note_id=note_id, data=data)


def create_knowledge_card(req: KnowledgeCreateRequest) -> CardResponse:
    """지식 카드 (Knowledge Q&A): learning 저장소에서 보낸 질문·정답을 그대로 넣는다. LLM 보강·오디오 없음."""
    question = (req.question or "").strip()
    answer = (req.answer or "").strip()
    if not question or not answer:
        return CardResponse(success=False, error="질문과 정답은 비어 있을 수 없습니다")
    fields = {"질문": question, "정답": answer, "설명": (req.explanation or "").strip(),
              "주제": (req.topic or "").strip(), "출처": (req.source or "").strip()}
    data = dict(fields)
    try:
        AnkiConnector.invoke("createDeck", deck=DECK_KNOWLEDGE)  # 이미 있으면 그대로 둔다
        note_id = AnkiConnector.add_note(
            deck_name=DECK_KNOWLEDGE,
            model_name=MODEL_KNOWLEDGE,
            fields=fields,
            tags=list(dict.fromkeys(t.strip() for t in req.tags if t.strip())),
            options={"allowDuplicate": False},
        )
    except Exception as e:
        if "duplicate" in str(e).lower():
            return CardResponse(success=True, duplicate=True, data=data)
        logger.error(f"Error creating knowledge card: {e}")
        return CardResponse(success=False, error=str(e))
    _assign_card_decks(note_id, MODEL_KNOWLEDGE)
    return CardResponse(success=True, note_id=note_id, data=data)


def _assign_card_decks(note_id: int, model_name: str) -> None:
    """addNote는 모든 카드를 한 덱에 넣는다. config의 deck_assignment대로 바로 옮긴다 (정리 작업과 같은 규칙)."""
    for rule in NOTE_TYPES_CONFIG.get(model_name, {}).get("deck_assignment", []):
        try:
            cards = AnkiConnector.invoke(
                "findCards", query=f'nid:{note_id} card:"{rule["card"]}" -deck:"{rule["target"]}"')
            if cards:
                AnkiConnector.invoke("changeDeck", cards=cards, deck=rule["target"])
        except Exception as e:
            logger.warning(f"Deck assignment for note {note_id} ({rule}) failed: {e}")
