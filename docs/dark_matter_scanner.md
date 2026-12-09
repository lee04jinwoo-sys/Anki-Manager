# 기초어 결합 구동사·다의어 암흑물질 스캐너 (`DarkMatterScanner`)

## 1. 목적 및 범위
- 단순 unigram 사전 차집합(`frequency_corpus.db` Rank ≤ 2,500 − `English Vocabulary`)은 2,500개 중 341개(13.6%)만 단어장에 있어 기초 기능어·일상어 노이즈가 대량 발생한다.
- 대신 **모든 비-슬롯 구성 단어가 Google 1T unigram Rank ≤ 2,500**이면서 `English Vocabulary`(표제어·예문)와 `English Sentence`/`English Grammar`(문장)에 없는 고빈도 구동사·관용구·다의어 결합 표현(암흑물질 빈칸)을 탐지한다.
- **엄격한 읽기 전용(Read-Only)**: `AnkiReadOnlyClient`는 `version`, `deckNames`, `modelNames`, `findNotes`, `notesInfo` 외 모든 쓰기 액션(`addNote`, `updateNoteFields`, `addTags`, `deleteNotes`, `sync`)을 `PermissionError`로 차단한다. 로컬 SQLite DB(`frequency_corpus.db`, `idioms_pool.db`)도 `?immutable=1` URI로 열어 `-wal`/`-shm` 파일을 생성하지 않는다.

## 2. 아키텍처
| 모듈 | 역할 |
| :--- | :--- |
| `core/expression_matcher.py` | HTML 엔티티/스마트 따옴표 정규화, ~110개 불규칙 동사표(`cloze_core_irregulars.js` 동기화), 소유격 슬롯(`one's`/`A's`/`someone's`/`sb's` → `my/your/his/her/its/our/their/<X>'s`), 목적어 슬롯(`A/B/C/sb/sth/someone/something`), 분리형 구동사(`put off` ↔ `put it off`), 수여동사 간접목적어(`give me the low-down`), 슬래시 대안 확장, 표제어 동치 키(`canonical_phrase_key`) |
| `core/link_manager.py` | `PatternMatcher`가 `core/expression_matcher.py`를 공용 사용하도록 연동 (`STATUS.md`에 기록된 `lose one's cool` ↔ `lost his cool`, `to A's delight` ↔ `to her delight`, `take off one's glasses` ↔ `took off her glasses` 링크 누락 해결) |
| `core/dark_matter_scanner.py` | 3개 후보 풀(`idioms_pool.db` `candidate` + WordNet `pos='v'` 다중어 동사 + `modern_family_s1.json` `V+RP`) 통합, 하이픈 분리·표제어화 기반 Rank ≤ 2,500 필터, 3-char 역색인 기반 Anki 보유 판정(`vocab_word` / `sentence` / `vocab_example`), Modern Family S1 구어 실증 점수화 및 Markdown/JSON 리포트 생성 |
| `scripts/scan_dark_matter.py` | 읽기 전용 CLI (`--anki-url http://127.0.0.1:18765`, `--max-rank 2500`, 출력 `data/eval/dark_matter_report.{json,md}`) |

## 3. 실서버 읽기 전용 스캔 실측 (2026-12-08, `http://127.0.0.1:18765`)
- **소요 시간**: `6,596.8 ms` (AnkiConnect 조회 별도 포함 총 CLI 실행 약 20초)
- **Anki 조회 규모**: `English Vocabulary` 8,220노트 (예문 슬라이스 14,158개), `English Sentence` + `English Grammar` 9,882노트
- **후보 풀 → 필터 결과**:
  - 원천 후보: `idioms_pool` candidate `4,485` + WordNet 다중어 동사 `2,829` + Modern Family S1 `V+RP` `80`
  - Rank ≤ 2,500 통합 고유 후보: **`2,046`건**
  - 기보유 제외: **`633`건** (`vocab_word` 200, `sentence` 336, `vocab_example` 97)
  - **최종 미보유 암흑물질 빈칸**: **`1,413`건** (이 중 Modern Family S1 구어 실증 **`64`건**)
- 개인 Anki 예문이 포함된 감사 결과 파일은 `.gitignore` 규칙에 따라 `data/eval/dark_matter_report.json` 및 `data/eval/dark_matter_report.md`에 로컬 보관한다.

## 4. 시행착오 및 검증 한계
1. **TDD 중 포착한 수여동사 간접목적어 누락**: 1차 구현에서 `get / give the low-down`이 `"She gave me the low-down on the project."`와 매칭 실패(32/33). `give/tell/show` 등 수여동사 뒤 관사 앞 선택적 대명사 간접목적어(`me/you/him/her/us/them`) 허용을 추가해 33/33 통과.
2. **기존 `idioms_pool.db` 랭크 결함**: `corpus_service.clean_text()`가 하이픈을 분리하지 않아 `double-cross`, `flat-out`, `self-made man` 등이 `999999`로 저장되어 있었음. 스캐너는 하이픈 분리 후 개별 토큰 랭크를 재산출한다.
3. **분리형 구동사 갭 오매칭 한계**: 정규식 기반 0~3어 갭 허용으로 인해 Modern Family S1 실증 64건 중 3건(`look out` ← `"look like a scene out"`, `lost on` ← `"lost his monocle on"`, `bug out` ← `"bugs got out"`, 약 4.7%)에서 비구동사 문맥이 대사 예시로 잡혔다. 구문 파서(dependency parser)를 도입하지 않은 정규식 매처의 구조적 한계이며, 리포트에서 대사 예시를 함께 노출해 육안 검토로 걸러낼 수 있게 했다.
4. **미검증 영역**: 기존 `links.db` 실서버 전체 재스캔(`LinkManager.scan_and_rebuild_links()`)은 읽기 전용 원칙에 따라 실행하지 않았으며, 신규 `PatternMatcher` 통합은 단위 테스트(`test_link_scan.py`, `test_dark_matter_scanner.py`)로만 검증했다.
