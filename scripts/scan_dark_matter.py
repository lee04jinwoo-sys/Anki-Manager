"""CLI for the read-only Basic-Word Phrasal/Idiom Dark Matter Scanner.

Queries live AnkiConnect (default http://127.0.0.1:18765) strictly in read-only mode
and writes JSON + Markdown audit reports without modifying any Anki deck or SQLite DB.

Usage:
    .venv/bin/python scripts/scan_dark_matter.py
    .venv/bin/python scripts/scan_dark_matter.py --max-rank 2500 --anki-url http://127.0.0.1:18765
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from config import MODEL_GRAMMAR, MODEL_SENTENCE, MODEL_VOCAB  # noqa: E402
from core.dark_matter_scanner import (  # noqa: E402
    DEFAULT_ANKI_URL,
    DEFAULT_FREQ_DB,
    DEFAULT_IDIOMS_DB,
    DEFAULT_MF_JSON,
    AnkiReadOnlyClient,
    DarkMatterScanner,
    render_markdown_report,
)


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Read-only Dark Matter Scanner for Anki English decks")
    ap.add_argument("--anki-url", default=DEFAULT_ANKI_URL, help="Read-only AnkiConnect URL")
    ap.add_argument("--max-rank", type=int, default=2500, help="Max Google 1T rank per constituent word")
    ap.add_argument("--max-tokens", type=int, default=5, help="Max non-slot constituent tokens")
    ap.add_argument("--freq-db", type=Path, default=DEFAULT_FREQ_DB)
    ap.add_argument("--idioms-db", type=Path, default=DEFAULT_IDIOMS_DB)
    ap.add_argument("--modern-family", type=Path, default=DEFAULT_MF_JSON)
    ap.add_argument("--out-json", type=Path, default=BASE_DIR / "data" / "eval" / "dark_matter_report.json")
    ap.add_argument("--out-md", type=Path, default=BASE_DIR / "data" / "eval" / "dark_matter_report.md")
    ap.add_argument("--top-md", type=int, default=80, help="Max Modern Family attested rows in Markdown")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    client = AnkiReadOnlyClient(url=args.anki_url)

    vocab_notes = client.fetch_notes(f'note:"{MODEL_VOCAB}"')
    sentence_notes = client.fetch_notes(f'note:"{MODEL_SENTENCE}" OR note:"{MODEL_GRAMMAR}"')

    scanner = DarkMatterScanner(
        freq_db_path=args.freq_db,
        idioms_db_path=args.idioms_db,
        modern_family_path=args.modern_family,
        max_rank=args.max_rank,
        max_tokens=args.max_tokens,
    )
    report = scanner.scan(vocab_notes=vocab_notes, sentence_notes=sentence_notes)

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    args.out_md.write_text(render_markdown_report(report, top_n=args.top_md), encoding="utf-8")

    s = report["summary"]
    print(
        f"Scan complete ({s['elapsed_ms']} ms): "
        f"vocab={s['anki_vocab_notes']}, sentence+grammar={s['anki_sentence_notes']}, "
        f"candidates(rank<={args.max_rank})={s['passed_rank_filter']}, "
        f"covered={s['total_covered']} "
        f"(word={s['covered_by_vocab_word']}, sent={s['covered_by_sentence']}, ex={s['covered_by_vocab_example']}), "
        f"gaps={s['total_gaps']} (MF-attested={s['modern_family_attested_gaps']})"
    )
    print(f"JSON: {args.out_json}")
    print(f"MD:   {args.out_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
