from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

class CardStatusResponse(BaseModel):
    anki_connected: bool
    gateway: str = "Anki Manager Gateway v2"
    anki_url: str

class SentenceItem(BaseModel):
    sentence: str
    translation: Optional[str] = ""

class SentenceCreateRequest(BaseModel):
    sentence: str
    translation: Optional[str] = ""
    auto_enrich: bool = True
    generate_audio: bool = True
    use_free_router: bool = True  # True면 무료 등급 모델부터 시도 (기본 활성화)
    tags: List[str] = Field(default_factory=list)

class SentenceBulkCreateRequest(BaseModel):
    items: List[SentenceItem]
    auto_enrich: bool = True
    generate_audio: bool = True

class VocabItem(BaseModel):
    word: str
    meaning: Optional[str] = ""
    pos: Optional[str] = ""
    synonyms: Optional[str] = "" # Received for compatibility, strictly cleared internally
    example: Optional[str] = ""
    explanation: Optional[str] = "" # Ignored (설명 필드 제거)

class VocabCreateRequest(BaseModel):
    word: str
    meaning: Optional[str] = ""
    pos: Optional[str] = ""
    synonyms: Optional[str] = "" # Ignored, set to ""
    example: Optional[str] = ""
    explanation: Optional[str] = "" # Ignored (설명 필드 제거)
    auto_enrich: bool = True
    generate_audio: bool = True
    use_free_router: bool = True  # True면 무료 등급 모델부터 시도 (기본 활성화)
    tags: List[str] = Field(default_factory=list)

class VocabBulkCreateRequest(BaseModel):
    items: List[VocabItem]
    auto_enrich: bool = False
    generate_audio: bool = True

class GrammarCreateRequest(BaseModel):
    sentence: str                      # 완성 문장 (정답이 들어간 형태)
    answer: str                        # 문장 속에서 빈칸이 될 부분
    distractors: List[str] = Field(default_factory=list)  # 주어진 오답 (예: 학습자가 실제로 쓴 틀린 형태), 최대 3개
    translation: Optional[str] = ""    # 해설. 비면 생성
    explanation: Optional[str] = ""    # Ignored (설명 필드 제거)
    auto_enrich: bool = True
    generate_audio: bool = True
    tags: List[str] = Field(default_factory=list)

class KnowledgeCreateRequest(BaseModel):
    """learning 저장소(study.py)가 보내는 지식 카드. 내용은 보내는 쪽이 정하고 보강하지 않는다."""
    question: str                      # 질문 (앞면, 중복 판정 기준)
    answer: str                        # 정답
    explanation: Optional[str] = ""    # 설명 (왜 그런지, 흔한 실수)
    topic: Optional[str] = ""          # 주제 (과목명)
    source: Optional[str] = ""         # 출처 (자료명 p.N)
    tags: List[str] = Field(default_factory=list)

class SuggestRequest(BaseModel):
    """한국어 → 영어 표현 후보 요청 (텔레그램 봇). kind를 비우면 끝 문장부호로 정한다."""
    text: str
    kind: Optional[str] = None         # "vocab" | "sentence" (중국어는 아직 vocab만)
    lang: str = "en"                   # "en" | "zh"
    use_free_router: bool = True

class ZhVocabCreateRequest(BaseModel):
    """중국어 단어 카드 (텔레그램 봇). 비어 있는 뜻·병음·품사·예문은 중국어 지침으로 채운다."""
    word: str                          # 간체 단어 (앞면, 중복 판정 기준)
    meaning: Optional[str] = ""
    pinyin: Optional[str] = ""
    pos: Optional[str] = ""
    example: Optional[str] = ""
    auto_enrich: bool = True
    generate_audio: bool = True
    use_free_router: bool = True
    tags: List[str] = Field(default_factory=list)

class SuggestCandidate(BaseModel):
    en: str = ""                       # 영어 표현 (lang=en일 때 카드 앞면)
    zh: str = ""                       # 간체 표현 (lang=zh일 때 카드 앞면)
    pinyin: str = ""                   # 성조 부호 병음 (lang=zh)
    ko: str = ""                       # 이 표현의 한국어 뜻 (단어 카드 '뜻')
    note: str = ""                     # 쓰임·뉘앙스 한 줄 (고를 때만 보여준다)

class SuggestResponse(BaseModel):
    success: bool
    lang: str = "en"
    kind: str = "vocab"
    source: str = ""
    candidates: List[SuggestCandidate] = Field(default_factory=list)
    error: Optional[str] = None

class CardResponse(BaseModel):
    success: bool
    note_id: Optional[int] = None
    duplicate: bool = False
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

class BulkCardResponse(BaseModel):
    success: bool
    count: int = 0
    total: int = 0
    skipped: int = 0  # 중복 등으로 추가할 수 없어 건너뛴 노트 수
    error: Optional[str] = None
