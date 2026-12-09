"""작업 알림 문구에 이모지를 넣지 않는다 (상태는 화면의 아이콘과 색이 보여준다)."""
import re
import time
from pathlib import Path

from backend.services.jobs import JobManager

EMOJI = re.compile(r"[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")


def _run(fn):
    m = JobManager()
    m.start("테스트", fn, success_message="끝났습니다.")
    deadline = time.time() + 5
    while m.is_running and time.time() < deadline:
        time.sleep(0.01)
    return m.snapshot()


def test_success_message_has_no_emoji():
    s = _run(lambda: None)
    assert s.current_step == "끝났습니다."
    assert not any(EMOJI.search(l.message) for l in s.logs)


def test_error_message_has_no_emoji():
    def boom():
        raise RuntimeError("x")

    s = _run(boom)
    assert s.status == "error"
    assert not any(EMOJI.search(l.message) for l in s.logs)


def test_job_sources_emit_no_emoji():
    root = Path(__file__).resolve().parents[2]
    for rel in ("backend/services/jobs.py", "backend/routers/corpus.py"):
        assert not EMOJI.search((root / rel).read_text(encoding="utf-8")), rel
