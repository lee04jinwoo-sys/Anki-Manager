"""Read-only Dark Matter Scanner for high-frequency basic-word phrasal verbs & idioms.

Detects multi-word expressions whose constituent words all have Google 1T unigram
rank <= max_rank (default 2,500), yet are missing from the user's Anki English
Vocabulary (headword + examples) and English Sentence / Grammar decks.

Strictly read-only: never writes to Anki decks or mutates local SQLite databases.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import sqlite3
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import nltk
import requests
from nltk.corpus import wordnet as wn
from nltk.stem import WordNetLemmatizer

from core.expression_matcher import (
    PREPOSITIONS_AND_ARTICLES,
    build_expression_regex,
    canonical_phrase_key,
    expand_slash_variants,
    extract_index_keywords,
    index_key,
    is_any_slot,
    normalize_text,
)

logger = logging.getLogger("DarkMatterScanner")

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_FREQ_DB = DATA_DIR / "frequency_corpus.db"
DEFAULT_IDIOMS_DB = DATA_DIR / "idioms_pool.db"
DEFAULT_MF_JSON = DATA_DIR / "modern_family_s1.json"
DEFAULT_ANKI_URL = "http://127.0.0.1:18765"

_LEMMATIZER = WordNetLemmatizer()
_WORD_TOKEN_RE = re.compile(r"\b[a-zA-Z'-]+\b")


class AnkiReadOnlyClient:
    """AnkiConnect HTTP client restricted strictly to read-only actions."""

    ALLOWED_READ_ACTIONS = frozenset({"version", "deckNames", "modelNames", "findNotes", "notesInfo"})

    def __init__(self, url: str = DEFAULT_ANKI_URL, timeout: float = 30.0) -> None:
        self.url = url
        self.timeout = timeout

    def invoke(self, action: str, **params: Any) -> Any:
        if action not in self.ALLOWED_READ_ACTIONS:
            raise PermissionError(f"Read-only Anki client blocked write/disallowed action: {action}")
        with requests.Session() as session:
            session.trust_env = False
            resp = session.post(
                self.url,
                json={"action": action, "version": 6, "params": params},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            payload = resp.json()
        if payload.get("error"):
            raise RuntimeError(f"AnkiConnect error on {action}: {payload['error']}")
        return payload.get("result")

    def fetch_notes(self, query: str, chunk_size: int = 2000) -> List[Dict[str, Any]]:
        note_ids = self.invoke("findNotes", query=query) or []
        notes: List[Dict[str, Any]] = []
        for i in range(0, len(note_ids), chunk_size):
            chunk = note_ids[i : i + chunk_size]
            info = self.invoke("notesInfo", notes=chunk) or []
            notes.extend(n for n in info if n)
        return notes


@dataclass(frozen=True)
class RankEvaluation:
    passed: bool
    max_rank: int
    token_ranks: Dict[str, int]
    reason: Optional[str] = None


def _lookup_word_rank(token: str, rank_map: Dict[str, int]) -> int:
    low = token.lower()
    if low in rank_map:
        return rank_map[low]
    for pos in ("v", "n", "a", "r"):
        lemma = _LEMMATIZER.lemmatize(low, pos=pos)
        if lemma in rank_map:
            return rank_map[lemma]
    return 999999


def _extract_rank_tokens(variant: str) -> List[str]:
    cleaned = normalize_text(variant)
    cleaned = re.sub(r"\(.*?\)", " ", cleaned)
    raw_tokens = cleaned.split()
    literal_grade_a = (
        len(raw_tokens) >= 3
        and raw_tokens[0] == "A"
        and raw_tokens[1].lower() == "for"
        and raw_tokens[2].lower() == "effort"
    )
    tokens: List[str] = []
    for idx, tok in enumerate(raw_tokens):
        if literal_grade_a and idx == 0:
            tokens.append("a")
            continue
        if is_any_slot(tok):
            continue
        low = tok.lower().strip(".,!?;:\"()[]{}")
        if not low:
            continue
        # Strip trailing possessive 's (e.g., dog's -> dog, life's -> life)
        low = re.sub(r"'s$", "", low)
        # Split hyphenated compounds (e.g., double-cross -> double, cross)
        for part in re.split(r"[-/]+", low):
            alpha = re.sub(r"[^a-z]", "", part)
            if alpha:
                tokens.append(alpha)
    return tokens


def evaluate_constituent_ranks(
    raw_phrase: str,
    rank_map: Dict[str, int],
    max_rank: int = 2500,
    min_tokens: int = 2,
    max_tokens: int = 5,
) -> RankEvaluation:
    """Verify every non-slot constituent word has unigram rank <= max_rank."""
    variants = expand_slash_variants(raw_phrase)
    if not variants:
        return RankEvaluation(passed=False, max_rank=999999, token_ranks={}, reason="empty")

    best_fail: Optional[RankEvaluation] = None
    best_pass: Optional[RankEvaluation] = None

    for variant in variants:
        tokens = _extract_rank_tokens(variant)
        if len(tokens) < min_tokens:
            ev = RankEvaluation(passed=False, max_rank=999999, token_ranks={}, reason="too_short")
            best_fail = best_fail or ev
            continue
        if len(tokens) > max_tokens:
            ev = RankEvaluation(passed=False, max_rank=999999, token_ranks={}, reason="too_long")
            best_fail = best_fail or ev
            continue
        if all(t in PREPOSITIONS_AND_ARTICLES for t in tokens):
            ev = RankEvaluation(passed=False, max_rank=999999, token_ranks={}, reason="stopwords_only")
            best_fail = best_fail or ev
            continue

        tranks = {t: _lookup_word_rank(t, rank_map) for t in tokens}
        worst = max(tranks.values())
        if worst <= max_rank:
            ev = RankEvaluation(passed=True, max_rank=worst, token_ranks=tranks)
            if best_pass is None or ev.max_rank < best_pass.max_rank:
                best_pass = ev
        else:
            ev = RankEvaluation(passed=False, max_rank=worst, token_ranks=tranks, reason="rank_exceeded")
            if best_fail is None or ev.max_rank < best_fail.max_rank:
                best_fail = ev

    if best_pass is not None:
        return best_pass
    return best_fail or RankEvaluation(passed=False, max_rank=999999, token_ranks={}, reason="no_valid_variant")


def _open_sqlite_readonly(path: Path) -> sqlite3.Connection:
    """Open SQLite in immutable read-only mode so no -wal/-shm sidecar files are created."""
    uri = f"file:{path.resolve().as_posix()}?immutable=1"
    return sqlite3.connect(uri, uri=True)


def load_frequency_ranks(freq_db_path: Path) -> Dict[str, int]:
    con = _open_sqlite_readonly(freq_db_path)
    try:
        return dict(con.execute("SELECT word, rank FROM words").fetchall())
    finally:
        con.close()


def load_modern_family_lines(mf_path: Path) -> List[str]:
    if not mf_path.exists():
        return []
    raw = json.loads(mf_path.read_text(encoding="utf-8"))
    lines: List[str] = []
    if isinstance(raw, dict):
        for season in raw.values():
            if isinstance(season, dict):
                for ep_lines in season.values():
                    if isinstance(ep_lines, list):
                        lines.extend(normalize_text(str(x)) for x in ep_lines if str(x).strip())
            elif isinstance(season, list):
                lines.extend(normalize_text(str(x)) for x in season if str(x).strip())
    elif isinstance(raw, list):
        lines.extend(normalize_text(str(x)) for x in raw if str(x).strip())
    return [ln for ln in lines if ln]


def extract_modern_family_phrasal_verbs(lines: Sequence[str], min_count: Optional[int] = None) -> Counter[str]:
    """Extract Verb + RP (phrasal particle, allowing 0-1 intervening short object) from dialogue."""
    if not lines:
        return Counter()
    threshold = min_count if min_count is not None else (2 if len(lines) >= 500 else 1)
    tokenized = [nltk.word_tokenize(ln) for ln in lines]
    tagged = nltk.pos_tag_sents(tokenized)

    counts: Counter[str] = Counter()
    for tags in tagged:
        n = len(tags)
        for i in range(n - 1):
            w1, t1 = tags[i]
            if not (t1.startswith("VB") and w1.isalpha()):
                continue
            base_v = _LEMMATIZER.lemmatize(w1.lower(), pos="v")
            w2, t2 = tags[i + 1]
            if t2 == "RP" and w2.isalpha():
                counts[f"{base_v} {w2.lower()}"] += 1
            elif i + 2 < n and t2 in ("PRP", "DT", "NN"):
                w3, t3 = tags[i + 2]
                if t3 == "RP" and w3.isalpha():
                    counts[f"{base_v} {w3.lower()}"] += 1
    return Counter({ph: c for ph, c in counts.items() if c >= threshold})


def _build_inverted_index(texts: Sequence[str]) -> Dict[str, Set[int]]:
    inv: Dict[str, Set[int]] = defaultdict(set)
    for idx, text in enumerate(texts):
        for tok in _WORD_TOKEN_RE.findall(text.lower()):
            inv[index_key(tok)].add(idx)
    return inv


def _find_matching_indices(
    expression: str,
    texts: Sequence[str],
    inv_index: Dict[str, Set[int]],
    limit: Optional[int] = None,
) -> List[int]:
    rx = build_expression_regex(expression)
    if rx is None:
        return []
    keywords = extract_index_keywords(expression)
    if keywords:
        cand_ids: Set[int] = set(inv_index.get(keywords[0], ()))
        for kw in keywords[1:]:
            if not cand_ids:
                return []
            cand_ids &= inv_index.get(kw, set())
    else:
        cand_ids = set(range(len(texts)))

    hits: List[int] = []
    for idx in sorted(cand_ids):
        if rx.search(texts[idx]):
            hits.append(idx)
            if limit is not None and len(hits) >= limit:
                break
    return hits


def _default_wordnet_multiword_verbs() -> List[str]:
    return sorted({lemma.replace("_", " ").lower() for lemma in wn.all_lemma_names(pos="v") if "_" in lemma})


def _wordnet_definition(phrase: str) -> str:
    syns = wn.synsets(phrase.replace(" ", "_"), pos=wn.VERB)
    return syns[0].definition() if syns else ""


class DarkMatterScanner:
    """Read-only scanner for high-frequency basic-word phrasal/idiom gaps."""

    def __init__(
        self,
        freq_db_path: Path = DEFAULT_FREQ_DB,
        idioms_db_path: Path = DEFAULT_IDIOMS_DB,
        modern_family_path: Path = DEFAULT_MF_JSON,
        max_rank: int = 2500,
        max_tokens: int = 5,
        wordnet_verbs: Optional[Sequence[str]] = None,
        include_wordnet: bool = True,
        include_modern_family_extract: bool = True,
    ) -> None:
        self.freq_db_path = Path(freq_db_path)
        self.idioms_db_path = Path(idioms_db_path)
        self.modern_family_path = Path(modern_family_path)
        self.max_rank = max_rank
        self.max_tokens = max_tokens
        self._wordnet_verbs = list(wordnet_verbs) if wordnet_verbs is not None else None
        self.include_wordnet = include_wordnet
        self.include_modern_family_extract = include_modern_family_extract

    def _collect_candidates(
        self,
        rank_map: Dict[str, int],
        mf_lines: Sequence[str],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
        merged: Dict[str, Dict[str, Any]] = {}
        stats = {
            "raw_idioms_pool_candidates": 0,
            "raw_wordnet_verbs": 0,
            "raw_modern_family_vp": 0,
            "passed_rank_filter": 0,
        }

        def add_candidate(
            phrase: str,
            source: str,
            definition_en: str = "",
            example_en: str = "",
            pool_id: Optional[int] = None,
        ) -> None:
            cleaned = normalize_text(phrase)
            if not cleaned:
                return
            ev = evaluate_constituent_ranks(cleaned, rank_map, max_rank=self.max_rank, max_tokens=self.max_tokens)
            if not ev.passed:
                return
            key = canonical_phrase_key(cleaned)
            if not key:
                return
            existing = merged.get(key)
            if existing is None:
                merged[key] = {
                    "phrase": cleaned,
                    "canonical_key": key,
                    "max_rank": ev.max_rank,
                    "token_ranks": ev.token_ranks,
                    "sources": [source],
                    "definition_en": definition_en,
                    "example_en": example_en,
                    "pool_id": pool_id,
                }
            else:
                if source not in existing["sources"]:
                    existing["sources"].append(source)
                if not existing["definition_en"] and definition_en:
                    existing["definition_en"] = definition_en
                if not existing["example_en"] and example_en:
                    existing["example_en"] = example_en
                if existing["pool_id"] is None and pool_id is not None:
                    existing["pool_id"] = pool_id
                if ev.max_rank < existing["max_rank"]:
                    existing["max_rank"] = ev.max_rank

        # 1. idioms_pool.db (candidate only)
        if self.idioms_db_path.exists():
            con = _open_sqlite_readonly(self.idioms_db_path)
            try:
                rows = con.execute(
                    "SELECT id, clean_phrase, definition_en, example_en FROM idioms WHERE status = 'candidate'"
                ).fetchall()
            finally:
                con.close()
            stats["raw_idioms_pool_candidates"] = len(rows)
            for pid, clean_phrase, def_en, ex_en in rows:
                add_candidate(clean_phrase, "idioms_pool", def_en or "", ex_en or "", pool_id=pid)

        # 2. WordNet multi-word verbs
        if self.include_wordnet:
            wn_verbs = self._wordnet_verbs if self._wordnet_verbs is not None else _default_wordnet_multiword_verbs()
            stats["raw_wordnet_verbs"] = len(wn_verbs)
            for ph in wn_verbs:
                add_candidate(ph, "wordnet_phrasal", _wordnet_definition(ph) if self._wordnet_verbs is None else "")

        # 3. Modern Family S1 V+RP phrasal verbs
        if self.include_modern_family_extract and mf_lines:
            mf_vp = extract_modern_family_phrasal_verbs(mf_lines)
            stats["raw_modern_family_vp"] = len(mf_vp)
            for ph in mf_vp:
                add_candidate(ph, "modern_family_vp")

        stats["passed_rank_filter"] = len(merged)
        return list(merged.values()), stats

    def scan(
        self,
        vocab_notes: Sequence[Dict[str, Any]],
        sentence_notes: Sequence[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Run full read-only scan over provided Anki notes and local corpora."""
        t0 = time.perf_counter()
        rank_map = load_frequency_ranks(self.freq_db_path)
        mf_lines = load_modern_family_lines(self.modern_family_path)

        candidates, pool_stats = self._collect_candidates(rank_map, mf_lines)

        # Prepare Anki coverage indexes
        vocab_keys: Set[str] = set()
        vocab_example_texts: List[str] = []
        for note in vocab_notes:
            fields = note.get("fields", {})
            raw_word = fields.get("단어", {}).get("value", "")
            for variant in expand_slash_variants(raw_word):
                ck = canonical_phrase_key(variant)
                if ck:
                    vocab_keys.add(ck)
            raw_ex = fields.get("예문", {}).get("value", "")
            if raw_ex:
                for part in raw_ex.split("|||"):
                    cleaned_ex = normalize_text(part)
                    if cleaned_ex:
                        vocab_example_texts.append(cleaned_ex)

        sentence_texts: List[str] = []
        for note in sentence_notes:
            raw_sent = note.get("fields", {}).get("문장", {}).get("value", "")
            cleaned_sent = normalize_text(raw_sent)
            if cleaned_sent:
                sentence_texts.append(cleaned_sent)

        sent_index = _build_inverted_index(sentence_texts)
        v_ex_index = _build_inverted_index(vocab_example_texts)
        mf_index = _build_inverted_index(mf_lines)

        gaps: List[Dict[str, Any]] = []
        covered_by_vocab_word = 0
        covered_by_sentence = 0
        covered_by_vocab_example = 0
        covered_samples: List[Dict[str, Any]] = []

        for cand in candidates:
            phrase = cand["phrase"]
            variants = expand_slash_variants(phrase) or [phrase]
            variant_keys = {canonical_phrase_key(v) for v in variants if canonical_phrase_key(v)}

            # 1) Direct Vocabulary headword match (canonicalized)
            if variant_keys & vocab_keys:
                covered_by_vocab_word += 1
                if len(covered_samples) < 30:
                    covered_samples.append({"phrase": phrase, "matched_in": "vocab_word"})
                continue

            # 2) Sentence / Grammar deck match (with inflection & possessive generalization)
            sent_hits = _find_matching_indices(phrase, sentence_texts, sent_index, limit=1)
            if sent_hits:
                covered_by_sentence += 1
                if len(covered_samples) < 30:
                    covered_samples.append({
                        "phrase": phrase,
                        "matched_in": "sentence",
                        "sample": sentence_texts[sent_hits[0]],
                    })
                continue

            # 3) Vocabulary.예문 field match (treated as covered per user policy)
            ex_hits = _find_matching_indices(phrase, vocab_example_texts, v_ex_index, limit=1)
            if ex_hits:
                covered_by_vocab_example += 1
                if len(covered_samples) < 30:
                    covered_samples.append({
                        "phrase": phrase,
                        "matched_in": "vocab_example",
                        "sample": vocab_example_texts[ex_hits[0]],
                    })
                continue

            # Uncovered Dark Matter Gap -> score with Modern Family S1 spoken attestation
            mf_hits = _find_matching_indices(phrase, mf_lines, mf_index)
            mf_quotes = [mf_lines[i] for i in mf_hits[:2]]
            gaps.append({
                "phrase": phrase,
                "canonical_key": cand["canonical_key"],
                "max_rank": cand["max_rank"],
                "token_ranks": cand["token_ranks"],
                "sources": cand["sources"],
                "modern_family_hits": len(mf_hits),
                "modern_family_examples": mf_quotes,
                "definition_en": cand["definition_en"],
                "example_en": cand["example_en"],
                "pool_id": cand["pool_id"],
            })

        gaps.sort(key=lambda x: (-x["modern_family_hits"], -len(x["sources"]), x["max_rank"], x["phrase"]))
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

        total_covered = covered_by_vocab_word + covered_by_sentence + covered_by_vocab_example
        mf_attested_gaps = sum(1 for g in gaps if g["modern_family_hits"] > 0)

        return {
            "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "config": {
                "max_rank": self.max_rank,
                "max_tokens": self.max_tokens,
                "include_wordnet": self.include_wordnet,
                "include_modern_family_extract": self.include_modern_family_extract,
                "vocab_examples_treated_as_covered": True,
                "read_only": True,
            },
            "summary": {
                "anki_vocab_notes": len(vocab_notes),
                "anki_vocab_examples": len(vocab_example_texts),
                "anki_sentence_notes": len(sentence_notes),
                "modern_family_lines": len(mf_lines),
                **pool_stats,
                "total_covered": total_covered,
                "covered_by_vocab_word": covered_by_vocab_word,
                "covered_by_sentence": covered_by_sentence,
                "covered_by_vocab_example": covered_by_vocab_example,
                "total_gaps": len(gaps),
                "modern_family_attested_gaps": mf_attested_gaps,
                "elapsed_ms": elapsed_ms,
            },
            "gaps": gaps,
            "covered_samples": covered_samples,
        }


def render_markdown_report(report: Dict[str, Any], top_n: int = 80) -> str:
    """Render human-readable Markdown audit report from scanner JSON output."""
    s = report["summary"]
    cfg = report["config"]
    gaps = report["gaps"]
    attested = [g for g in gaps if g["modern_family_hits"] > 0]
    unattested = [g for g in gaps if g["modern_family_hits"] == 0]

    lines = [
        "# 기초어 결합 구동사·다의어 암흑물질 감사 리포트 (Read-Only)",
        "",
        f"- 생성 시각: `{report['generated_at']}`",
        f"- 필터 기준: 모든 비-슬롯 구성 단어 Google 1T Rank ≤ `{cfg['max_rank']}`, 비-슬롯 토큰 2~`{cfg['max_tokens']}`개",
        "- 보유 인정 범위: `English Vocabulary.단어` + `English Vocabulary.예문` + `English Sentence/Grammar.문장`",
        "- 모드: **읽기 전용 (Anki 자동 등록 없음)**",
        "",
        "## 1. 스캔 요약",
        "",
        "| 항목 | 수치 |",
        "| :--- | ---: |",
        f"| Anki English Vocabulary 노트 | {s['anki_vocab_notes']:,} |",
        f"| Anki Vocabulary 예문 슬라이스 | {s['anki_vocab_examples']:,} |",
        f"| Anki English Sentence + Grammar 노트 | {s['anki_sentence_notes']:,} |",
        f"| 원천 후보 (`idioms_pool` candidate) | {s['raw_idioms_pool_candidates']:,} |",
        f"| 원천 후보 (WordNet 다중어 동사) | {s['raw_wordnet_verbs']:,} |",
        f"| 원천 후보 (Modern Family S1 `V+RP`) | {s['raw_modern_family_vp']:,} |",
        f"| Rank ≤ {cfg['max_rank']} 통합 고유 후보 | {s['passed_rank_filter']:,} |",
        f"| 기보유 제외 합계 | {s['total_covered']:,} |",
        f"| └ Vocabulary 표제어 일치 | {s['covered_by_vocab_word']:,} |",
        f"| └ Sentence/Grammar 문장 일치 | {s['covered_by_sentence']:,} |",
        f"| └ Vocabulary 예문 일치 | {s['covered_by_vocab_example']:,} |",
        f"| **최종 미보유 암흑물질 빈칸** | **{s['total_gaps']:,}** |",
        f"| └ Modern Family S1 구어 실증 빈칸 | **{s['modern_family_attested_gaps']:,}** |",
        f"| 스캔 소요 시간 | {s['elapsed_ms']} ms |",
        "",
        f"## 2. Modern Family S1 구어 실증 우선순위 빈칸 (상위 {min(top_n, len(attested))}건 / 전체 {len(attested)}건)",
        "",
        "| # | 표현 | MF S1 빈도 | 최대 단어 Rank | 출처 | 정의 / 실제 대사 예시 |",
        "| -: | :--- | -: | -: | :--- | :--- |",
    ]

    def _esc(text: str) -> str:
        return text.replace("|", "\\|").replace("\n", " ").strip()

    for idx, g in enumerate(attested[:top_n], 1):
        srcs = ", ".join(g["sources"])
        quote = g["modern_family_examples"][0] if g["modern_family_examples"] else ""
        detail = _esc(g["definition_en"])
        if quote:
            detail = f"{detail} — *\"{_esc(quote[:110])}\"*" if detail else f"*\"{_esc(quote[:110])}\"*"
        lines.append(
            f"| {idx} | `{_esc(g['phrase'])}` | {g['modern_family_hits']} | {g['max_rank']} | `{srcs}` | {detail} |"
        )

    lines.extend([
        "",
        f"## 3. 구어 미출현 고빈도 기초어 결합 빈칸 (최대 Rank 낮은 순 상위 {min(50, len(unattested))}건 / 전체 {len(unattested)}건)",
        "",
        "| # | 표현 | 최대 단어 Rank | 출처 | 정의 |",
        "| -: | :--- | -: | :--- | :--- |",
    ])
    for idx, g in enumerate(unattested[:50], 1):
        srcs = ", ".join(g["sources"])
        lines.append(
            f"| {idx} | `{_esc(g['phrase'])}` | {g['max_rank']} | `{srcs}` | {_esc(g['definition_en'][:120])} |"
        )

    lines.append("")
    return "\n".join(lines)
