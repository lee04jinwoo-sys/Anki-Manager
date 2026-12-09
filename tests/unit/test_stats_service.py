"""통계 계산(순수 함수). revlog 행: (id_ms, cid, usn, ease, ivl, lastIvl, factor, time_ms, type)."""
import datetime as dt

from backend.services import stats_service as st

ROLL = 4  # Anki 하루 경계 (새벽 4시)


def ts(y, m, d, h=12, mi=0):
    return int(dt.datetime(y, m, d, h, mi).timestamp() * 1000)


def rev(when, ease=3, last_ivl=30, rtype=1, time_ms=6000):
    return (when, 1, 0, ease, 40, last_ivl, 2500, time_ms, rtype)


def test_day_key_respects_rollover():
    assert st.day_key(ts(2026, 10, 10, 3, 59), ROLL) == "2026-10-09"
    assert st.day_key(ts(2026, 10, 10, 4, 0), ROLL) == "2026-10-10"


def test_daily_counts_exclude_manual_entries_and_sum_minutes():
    rows = [rev(ts(2026, 10, 9), time_ms=60000), rev(ts(2026, 10, 9), time_ms=30000),
            rev(ts(2026, 10, 9), ease=0, rtype=4)]  # 수동 초기화 기록은 제외
    daily = st.daily_activity(rows, ROLL)
    assert daily == {"2026-10-09": {"reviews": 2, "minutes": 1.5}}


def test_streaks():
    today = dt.date(2026, 10, 10)
    days = {"2026-10-10", "2026-10-09", "2026-10-08", "2026-10-01", "2026-09-30", "2026-09-29", "2026-09-28"}
    s = st.streaks(days, today)
    assert s == {"current": 3, "longest": 4}
    # 오늘 아직 안 했으면 어제까지 이어진 연속을 현재 연속으로 본다
    s2 = st.streaks(days - {"2026-10-10"}, today)
    assert s2["current"] == 2


def test_retention_uses_review_type_only_and_splits_maturity():
    rows = [
        rev(ts(2026, 10, 1), ease=3, last_ivl=30),   # 성숙 통과
        rev(ts(2026, 10, 1), ease=1, last_ivl=30),   # 성숙 실패
        rev(ts(2026, 10, 1), ease=4, last_ivl=5),    # 새싹 통과
        rev(ts(2026, 10, 1), ease=1, last_ivl=-600, rtype=0),  # 학습 단계 → 제외
        rev(ts(2026, 10, 1), ease=0, rtype=4),       # 수동 → 제외
    ]
    r = st.retention(rows)
    assert r == {"young": {"reviews": 1, "passed": 1, "rate": 100.0},
                 "mature": {"reviews": 2, "passed": 1, "rate": 50.0},
                 "all": {"reviews": 3, "passed": 2, "rate": 66.7}}


def test_retention_empty_rate_is_none():
    assert st.retention([])["all"] == {"reviews": 0, "passed": 0, "rate": None}


def test_weekly_retention_buckets_by_week_ending_today():
    today = dt.date(2026, 10, 10)
    rows = [rev(ts(2026, 10, 10), ease=3), rev(ts(2026, 10, 2), ease=1), rev(ts(2026, 10, 3), ease=3)]
    weeks = st.weekly_retention(rows, ROLL, today, weeks=2)
    assert [w["week_end"] for w in weeks] == ["2026-10-03", "2026-10-10"]
    assert weeks[1]["mature"]["rate"] == 100.0       # 10/4~10/10
    assert weeks[0]["mature"]["reviews"] == 2         # 9/27~10/3
    assert weeks[0]["mature"]["rate"] == 50.0


def test_infer_rollover_hour_picks_best_match():
    rows = [rev(ts(2026, 10, 10, 2)), rev(ts(2026, 10, 10, 5)), rev(ts(2026, 10, 10, 13))]
    # 4시 경계: 02시는 전날 → 10/09:1, 10/10:2
    assert st.infer_rollover_hour(rows, {"2026-10-09": 1, "2026-10-10": 2}) == 4
    assert st.infer_rollover_hour([], {}) == 4  # 정보가 없으면 Anki 기본값


def test_heatmap_fills_365_days_ending_today():
    today = dt.date(2026, 10, 10)
    hm = st.heatmap({"2026-10-10": {"reviews": 5, "minutes": 2.0}}, today, days=365)
    assert len(hm) == 365
    assert hm[-1] == {"date": "2026-10-10", "reviews": 5, "minutes": 2.0}
    assert hm[0] == {"date": "2025-10-11", "reviews": 0, "minutes": 0.0}


def test_deck_growth_history_aggregates_monthly_cumulative_and_added():
    today = dt.date(2026, 12, 8)
    vocab_cids = [
        ts(2026, 9, 15, 10),
        ts(2026, 9, 20, 10),
        ts(2026, 11, 1, 3, 59),  # rollover 4시 이전 → 2026-10-31 (10월)
        ts(2026, 12, 5, 12),
    ]
    sentence_cids = [
        ts(2026, 11, 2, 12),
        ts(2026, 11, 10, 12),
        ts(2026, 12, 7, 12),
    ]
    series = st.deck_growth_history(vocab_cids, sentence_cids, ROLL, today)
    assert [p["month"] for p in series] == ["2026-09", "2026-10", "2026-11", "2026-12"]
    assert series[0] == {"month": "2026-09", "vocabulary": 2, "sentence": 0, "vocabulary_added": 2, "sentence_added": 0}
    assert series[1] == {"month": "2026-10", "vocabulary": 3, "sentence": 0, "vocabulary_added": 1, "sentence_added": 0}
    assert series[2] == {"month": "2026-11", "vocabulary": 3, "sentence": 2, "vocabulary_added": 0, "sentence_added": 2}
    assert series[3] == {"month": "2026-12", "vocabulary": 4, "sentence": 3, "vocabulary_added": 1, "sentence_added": 1}


def test_deck_growth_history_empty_returns_empty_list():
    assert st.deck_growth_history([], [], ROLL, dt.date(2026, 12, 8)) == []


def test_deck_growth_daily_uses_snapshots_for_net_change_and_falls_back_to_created():
    today = dt.date(2026, 12, 8)
    vocab_cids = [ts(2026, 12, 6, 10), ts(2026, 12, 6, 14), ts(2026, 12, 8, 12)]
    sent_cids = [ts(2026, 12, 7, 12)]
    snapshots = {
        "2026-12-07": {"vocabulary": 100, "sentence": 50},
        "2026-12-08": {"vocabulary": 97, "sentence": 52},  # vocab 순감소(-3), sentence 순증가(+2)
    }
    daily = st.deck_growth_daily(vocab_cids, sent_cids, ROLL, today, days=3, snapshots=snapshots)
    assert [d["date"] for d in daily] == ["2026-12-06", "2026-12-07", "2026-12-08"]
    # 12/06, 12/07은 전일 스냅샷이 없으므로 카드 생성일 기준 fallback
    assert daily[0] == {"date": "2026-12-06", "vocabulary_delta": 2, "sentence_delta": 0, "source": "created"}
    assert daily[1] == {"date": "2026-12-07", "vocabulary_delta": 0, "sentence_delta": 1, "source": "created"}
    # 12/08은 12/07과 12/08 연속 스냅샷이 있으므로 실제 순변화(음수 포함)
    assert daily[2] == {"date": "2026-12-08", "vocabulary_delta": -3, "sentence_delta": 2, "source": "snapshot"}
