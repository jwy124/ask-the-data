"""합성 게임 로그 생성기 — docs/scenario.md의 사건·수치를 재현한다.

실행: uv run python data_gen/generate.py   → data_gen/out/*.csv
검증: uv run python data_gen/verify.py     → 시나리오 목표 수치 재현 여부 확인

모델 개요 (유저 1명 = 아래 값들을 가진 확률 과정)
- 첫 접속일 first_day: 출시 후 가입자는 가입 당일, 사전예약자는 7/1 이후 분산(15%는 영영 접속 안 함)
- 수명 L: 첫 접속 후 며칠까지 '살아 있는지'. P(L >= k) = (1+k)^-beta (채널마다 beta가 다름)
- 접속 성향 q: 살아 있는 날 접속할 확률. 요일·이벤트 배수를 곱한다
  → D7 리텐션 = q 평균 x 8^-beta 이므로, beta를 시나리오의 D7 목표에서 거꾸로 계산한다
- 튜토리얼: 첫 세션에서 단계별 통과 확률로 진행. v1.3(8/20) 이후 첫 접속자는 3단계 통과율 상승
- 결제: 결제자 여부·결제 빈도·씀씀이(s)를 유저별로 뽑고, 접속한 날에만 결제
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 20260928
OUT = Path(__file__).parent / "out"

# ── 기간 ─────────────────────────────────────────────────────────────
LAUNCH = pd.Timestamp("2026-07-01")
N_DAYS = 90  # 2026-07-01 ~ 2026-09-28
DAYS = pd.date_range(LAUNCH, periods=N_DAYS)


def day_idx(s: str) -> int:
    return (pd.Timestamp(s) - LAUNCH).days


SUMMER = (day_idx("2026-08-01"), day_idx("2026-08-14"))   # 여름 이벤트 (포함)
CHUSEOK = (day_idx("2026-09-21"), day_idx("2026-09-28"))  # 추석 이벤트 (포함)
PATCH_V13 = day_idx("2026-08-20")                          # 튜토리얼 개편
IS_WEEKEND = np.array([d.day_of_week >= 5 for d in DAYS])
IN_SUMMER = (np.arange(N_DAYS) >= SUMMER[0]) & (np.arange(N_DAYS) <= SUMMER[1])
IN_CHUSEOK = (np.arange(N_DAYS) >= CHUSEOK[0]) & (np.arange(N_DAYS) <= CHUSEOK[1])

# ── 유저 구성 (scenario §1, §2) ───────────────────────────────────────
N_PREREG = 2000          # 사전예약 가입자 (6월 가입)
N_POST = 8000            # 출시 후 가입자
PREREG_NEVER = 0.15      # 사전예약자 중 출시 후에도 접속 안 하는 비율
COUNTRIES = ["KR", "JP", "TW", "US"]
COUNTRY_P = [0.55, 0.20, 0.15, 0.10]
IOS_SHARE = {"KR": 0.30, "JP": 0.50, "TW": 0.35, "US": 0.55}
CHANNELS = ["organic", "ads", "event"]
CHANNEL_P_NORMAL = [0.33, 0.50, 0.17]   # 광고 유입이 가장 많다 (scenario §3)
CHANNEL_P_EVENT = [0.28, 0.37, 0.35]    # 이벤트 기간엔 event 채널 유입 증가
CHANNEL_P_PREREG = [0.50, 0.30, 0.20]

# ── 활동 (scenario §3) ────────────────────────────────────────────────
TARGET_D7 = {"organic": 0.30, "event": 0.22, "ads": 0.15}
Q_A, Q_B = 5.5, 4.5                     # 접속 성향 q ~ Beta(5.5, 4.5), 평균 0.55
Q_MEAN = Q_A / (Q_A + Q_B)
BETA = {c: math.log(Q_MEAN / d7) / math.log(8) for c, d7 in TARGET_D7.items()}
WEEKEND_RATIO = 1.10                    # 주말 DAU 평일 대비 +10%
WEEKDAY_MULT = 7 / (5 + 2 * WEEKEND_RATIO)  # 주 평균 배수가 1이 되도록
DAY_MULT = np.where(IS_WEEKEND, WEEKDAY_MULT * WEEKEND_RATIO, WEEKDAY_MULT)
SUMMER_ALIVE_MULT = 1.10                # 여름 이벤트: 살아 있는 유저 접속 확률 배수
SUMMER_REVIVE_P = 0.11                  # 여름 이벤트: 최근 이탈 유저 복귀 확률 (14일 출석 보상)
SUMMER_REVIVE_WINDOW = 30               # 이벤트 시작 전 30일 이내 이탈자만 복귀 대상
SUMMER_SESSION_LEN_MULT = 1.10          # 이벤트 기간 세션 시간 소폭 증가
Q_CAP = 0.97
SUMMER_SIGNUP_MULT = 1.3                # 여름 이벤트 기간 신규 가입 배수

# ── 신규 가입 일정 ────────────────────────────────────────────────────
def signup_weights() -> np.ndarray:
    d = np.arange(N_DAYS)
    w = 20.0 * np.exp(-d / 8.0) + 1.6      # 출시 첫 주 최고, 이후 완만히 감소
    w *= np.where(IS_WEEKEND, 1.15, 1.0)
    w *= np.where(IN_SUMMER, SUMMER_SIGNUP_MULT, 1.0)
    w *= np.where(IN_CHUSEOK, 1.25, 1.0)
    return w / w.sum()


# ── 튜토리얼 (scenario §2: 52% → 64%, 3단계 이탈 최대) ─────────────────
STEP_PASS_PRE = [0.97, 0.92, 0.68, 0.92, 0.94]    # 곱 ≈ 0.525
STEP_PASS_POST = [0.97, 0.92, 0.83, 0.92, 0.94]   # 곱 ≈ 0.641 (3단계 보스 난이도 하향)
TUT_BLOCK = 100                          # 튜토리얼 층화 추출 블록 크기
STEP_MINUTES = [(1.0, 2.5), (1.5, 3.0), (3.0, 6.0), (1.5, 3.0), (1.0, 2.5)]

# ── 상품 (scenario §4) ───────────────────────────────────────────────
PRODUCTS = pd.DataFrame([
    (1, "스타터 패키지", "package", 4900),
    (2, "성장 패키지", "package", 19900),
    (3, "여름 한정 패키지", "package", 29900),
    (4, "다이아 300", "currency", 3300),
    (5, "다이아 1,000", "currency", 9900),
    (6, "다이아 5,000", "currency", 49000),
    (7, "시즌 패스", "pass", 13200),
], columns=["product_id", "product_name", "category", "price_krw"])
PRICE = dict(zip(PRODUCTS.product_id, PRODUCTS.price_krw))
SUMMER_PKG_AMOUNT = round(29900 * 0.7)   # 30% 할인 → 20,930원
STARTER, GROWTH, SUMMER_PKG, DIA300, DIA1000, DIA5000, PASS = range(1, 8)
# (기본 가중치, 씀씀이 s에 대한 지수) — 씀씀이가 클수록 비싼 상품 비중 증가
PRODUCT_W = {GROWTH: (0.14, 0.5), DIA300: (0.30, -0.5), DIA1000: (0.22, 0.5),
             DIA5000: (0.05, 1.5), PASS: (0.14, 0.0)}

# ── 결제 성향 (scenario §3: iOS > Android, JP ARPPU 최고) ──────────────
PAYER_BASE = 0.12
PAYER_PLATFORM = {"ios": 1.40, "android": 0.85}
PAYER_COUNTRY = {"KR": 1.00, "JP": 1.15, "TW": 0.90, "US": 0.95}
SPEND_PLATFORM = {"ios": 1.45, "android": 1.00}
SPEND_COUNTRY = {"KR": 1.00, "JP": 2.00, "TW": 0.85, "US": 0.90}
SPEND_SIGMA = 0.45                     # 씀씀이 개인차 (클수록 큰손 영향 커짐)
BUY_P_BASE = 0.11
BUY_P_CAP = 0.6
SUMMER_PARTICIPANT_BUY_MULT = 1.8
SUMMER_PARTICIPANT_MULTI_BUY = 0.35   # 참여자는 하루 2건 결제 확률 증가 (기본 0.15)
CHUSEOK_BUY_MULT = 1.3
CHUSEOK_CURRENCY_W_MULT = 2.5          # 다이아 구매 보너스 +50% → 재화 상품 선택 증가

# ── 세션 시각 ────────────────────────────────────────────────────────
START_HOURS = np.arange(7, 23)          # 07시 ~ 22시 시작 (자정 넘김 없음)
HOUR_W = np.array([2, 3, 3, 3, 4, 5, 4, 3, 3, 4, 5, 6, 8, 9, 8, 5], float)
HOUR_P = HOUR_W / HOUR_W.sum()


def fmt(ts: pd.Timestamp | None) -> str | None:
    return None if ts is None else ts.strftime("%Y-%m-%d %H:%M:%S")


def main(seed: int = SEED) -> None:
    rng = np.random.default_rng(seed)
    pyr = random.Random(seed)
    n = N_PREREG + N_POST

    # ── users ────────────────────────────────────────────────────────
    country = rng.choice(COUNTRIES, size=n, p=COUNTRY_P)
    ios = rng.random(n) < np.array([IOS_SHARE[c] for c in country])
    platform = np.where(ios, "ios", "android")

    # 가입일: 사전예약(6월) + 출시 후(일별 가중치)
    pre_june_day = rng.choice(30, size=N_PREREG, p=_norm(3 * np.exp(-np.arange(30) / 5) + 1))
    post_day = np.sort(rng.choice(N_DAYS, size=N_POST, p=signup_weights()))
    signup_day = np.concatenate([pre_june_day - 30, post_day])   # 6월은 음수 (-30 = 6/1)
    is_prereg = np.arange(n) < N_PREREG

    channel = np.empty(n, dtype=object)
    channel[is_prereg] = rng.choice(CHANNELS, size=N_PREREG, p=CHANNEL_P_PREREG)
    post_event_day = IN_SUMMER[post_day] | IN_CHUSEOK[post_day]
    channel[~is_prereg] = np.where(
        post_event_day,
        rng.choice(CHANNELS, size=N_POST, p=CHANNEL_P_EVENT),
        rng.choice(CHANNELS, size=N_POST, p=CHANNEL_P_NORMAL),
    )

    signup_min = rng.integers(7 * 60, 22 * 60 + 30, size=n)       # 07:00 ~ 22:29
    signup_at = [LAUNCH + pd.Timedelta(days=int(d), minutes=int(m)) for d, m in zip(signup_day, signup_min)]

    # 첫 접속일
    first_day = np.where(is_prereg, -1, signup_day)
    pre_login = rng.random(N_PREREG) >= PREREG_NEVER
    pre_first = np.minimum(rng.geometric(0.4, size=N_PREREG) - 1, 20)
    first_day[:N_PREREG] = np.where(pre_login, pre_first, -1)

    # ── 활동 매트릭스 ────────────────────────────────────────────────
    q = rng.beta(Q_A, Q_B, size=n)
    beta = np.array([BETA[c] for c in channel])
    u = 1.0 - rng.random(n)                                        # (0, 1]
    life = np.floor(u ** (-1.0 / beta) - 1.0).clip(0, 10_000).astype(int)

    days = np.arange(N_DAYS)[None, :]
    offset = days - first_day[:, None]
    started = (first_day[:, None] >= 0) & (offset >= 0)
    alive = started & (offset <= life[:, None])

    mult = np.broadcast_to(DAY_MULT, (n, N_DAYS)).copy()
    mult[:, IN_SUMMER] *= SUMMER_ALIVE_MULT
    p_active = np.minimum(q[:, None] * mult, Q_CAP)
    active = alive & (rng.random((n, N_DAYS)) < p_active)

    # 여름 이벤트 복귀: 이벤트 시작 전 30일 이내 이탈 + 이벤트 2주 전까지 첫 접속한 유저
    death_day = first_day + life
    revive = (
        (first_day >= 0) & (first_day <= SUMMER[0] - 14)
        & (death_day < SUMMER[0]) & (death_day >= SUMMER[0] - SUMMER_REVIVE_WINDOW)
        & (rng.random(n) < SUMMER_REVIVE_P)
    )
    rev_p = np.minimum(q[:, None] * 0.7 * DAY_MULT[None, :], Q_CAP)
    rev_active = revive[:, None] & IN_SUMMER[None, :] & (rng.random((n, N_DAYS)) < rev_p)
    active |= rev_active
    active[np.arange(n)[first_day >= 0], first_day[first_day >= 0]] = True   # 첫 접속일은 항상 접속

    # ── 튜토리얼 ─────────────────────────────────────────────────────
    tut_rows, tut_minutes = [], np.zeros(n)
    tut_offsets: dict[int, list[float]] = {}
    # 층화 추출: 첫 접속 순 100명 블록마다 u를 [0,1)에 고르게 깔아 어느 2주 구간이든 목표 비율에 가깝게 한다.
    # k단계 도달 ⇔ u < 1~k단계 통과율의 곱
    tut_u = np.zeros(n)
    for post in (False, True):
        ids = np.flatnonzero((first_day >= 0) & ((first_day >= PATCH_V13) == post))
        ids = ids[np.argsort(first_day[ids], kind="stable")]
        for b in range(0, len(ids), TUT_BLOCK):
            blk = ids[b:b + TUT_BLOCK]
            tut_u[blk] = rng.permutation((np.arange(len(blk)) + rng.random(len(blk))) / len(blk))
    for uid in np.flatnonzero(first_day >= 0):
        rates = STEP_PASS_POST if first_day[uid] >= PATCH_V13 else STEP_PASS_PRE
        reach = np.cumprod(rates)
        t, offs = 0.0, []
        for lo_hi, r in zip(STEP_MINUTES, reach):
            if tut_u[uid] >= r:
                break
            t += pyr.uniform(*lo_hi)
            offs.append(t)
        tut_offsets[uid] = offs
        tut_minutes[uid] = t

    # ── sessions ─────────────────────────────────────────────────────
    sess_rows = []
    day_sessions: dict[tuple[int, int], list[tuple[pd.Timestamp, pd.Timestamp]]] = {}
    users_idx, days_idx = np.nonzero(active)
    for uid, d in zip(users_idx.tolist(), days_idx.tolist()):
        base = LAUNCH + pd.Timedelta(days=d)
        day_end = base + pd.Timedelta(hours=23, minutes=59, seconds=59)
        n_sess = min(1 + rng.poisson(0.7), 4)
        is_first = d == first_day[uid]

        starts: list[pd.Timestamp] = []
        if is_first and not is_prereg[uid]:
            starts.append(signup_at[uid] + pd.Timedelta(minutes=pyr.randint(1, 10)))
            n_sess -= 1
            min_hour = starts[0].hour + 1
        else:
            min_hour = 7
        hours = [h for h in START_HOURS if h >= min_hour]
        if n_sess > 0 and hours:
            hp = HOUR_P[START_HOURS >= min_hour]
            picks = rng.choice(hours, size=min(n_sess, len(hours)), replace=False, p=hp / hp.sum())
            starts += [base + pd.Timedelta(hours=int(h), minutes=pyr.randint(0, 39)) for h in sorted(picks)]
        starts.sort()

        out, prev_end = [], None
        for i, st in enumerate(starts):
            if prev_end is not None and st < prev_end + pd.Timedelta(minutes=5):
                st = prev_end + pd.Timedelta(minutes=pyr.randint(5, 30))
            if st > base + pd.Timedelta(hours=23, minutes=30):
                break
            dur = float(np.clip(rng.lognormal(math.log(13), 0.6), 2, 80))
            if IN_SUMMER[d]:
                dur *= SUMMER_SESSION_LEN_MULT
            if is_first and i == 0:
                dur = max(dur, tut_minutes[uid] + pyr.uniform(1, 5))
            en = min(st + pd.Timedelta(seconds=int(dur * 60)), day_end)
            out.append((st, en))
            prev_end = en
        day_sessions[(uid, d)] = out
        for st, en in out:
            sess_rows.append((uid + 1, fmt(st), fmt(en)))

        if is_first:
            st0 = out[0][0]
            for step_no, m in enumerate(tut_offsets[uid], start=1):
                tut_rows.append((uid + 1, step_no, fmt(st0 + pd.Timedelta(seconds=int(m * 60)))))

    # ── event_participation ──────────────────────────────────────────
    is_payer = rng.random(n) < (
        PAYER_BASE
        * np.array([PAYER_PLATFORM[p] for p in platform])
        * np.array([PAYER_COUNTRY[c] for c in country])
        * (0.6 + 0.8 * q)
    )
    part_rows = []
    summer_part = np.zeros(n, bool)
    for event_id, (lo, hi), base_p, claim_days in [(1, SUMMER, 0.25, 7), (2, CHUSEOK, 0.20, 4)]:
        win = active[:, lo:hi + 1]
        any_active = win.any(axis=1)
        p_join = np.clip(base_p + 0.45 * q + 0.15 * is_payer, 0, 0.95)
        joined = any_active & (rng.random(n) < p_join)
        for uid in np.flatnonzero(joined):
            d = lo + int(np.argmax(win[uid]))
            st, en = day_sessions[(uid, d)][0]
            j = min(st + pd.Timedelta(minutes=pyr.randint(0, 5)), en)
            claimed = int(win[uid].sum() >= claim_days)
            part_rows.append((uid + 1, event_id, fmt(j), claimed))
        if event_id == 1:
            summer_part = joined

    # ── payments ─────────────────────────────────────────────────────
    buy_p = BUY_P_BASE * rng.lognormal(0, 0.5, size=n)
    spend = (rng.lognormal(0, SPEND_SIGMA, size=n)
             * np.array([SPEND_COUNTRY[c] for c in country])
             * np.array([SPEND_PLATFORM[p] for p in platform]))
    pay_rows = []
    for uid in np.flatnonzero(is_payer):
        bought_starter = bought_summer = False
        n_bought = 0
        pass_months: set[int] = set()
        for d in np.flatnonzero(active[uid]).tolist():
            p = buy_p[uid] * spend[uid] ** 0.3
            if IN_SUMMER[d] and summer_part[uid]:
                p *= SUMMER_PARTICIPANT_BUY_MULT
            if IN_CHUSEOK[d]:
                p *= CHUSEOK_BUY_MULT
            if pyr.random() >= min(p, BUY_P_CAP):
                continue
            multi = SUMMER_PARTICIPANT_MULTI_BUY if IN_SUMMER[d] and summer_part[uid] else 0.15
            n_buy = 2 if pyr.random() < multi else 1
            month = DAYS[d].month
            for _ in range(n_buy):
                if n_bought == 0 and pyr.random() < 0.85:
                    pid = STARTER       # 첫 결제는 대부분 스타터 패키지
                else:
                    cand, w = [], []
                    if not bought_starter:
                        cand.append(STARTER); w.append(0.10)
                    for pid_, (bw, ex) in PRODUCT_W.items():
                        if pid_ == PASS and month in pass_months:
                            continue
                        ww = bw * spend[uid] ** ex
                        if IN_CHUSEOK[d] and PRODUCTS.category[pid_ - 1] == "currency":
                            ww *= CHUSEOK_CURRENCY_W_MULT
                        cand.append(pid_); w.append(ww)
                    if IN_SUMMER[d] and not bought_summer:
                        cand.append(SUMMER_PKG)
                        w.append((0.45 if summer_part[uid] else 0.20) * spend[uid] ** 0.8)
                    pid = pyr.choices(cand, weights=w)[0]
                n_bought += 1
                bought_starter |= pid == STARTER
                bought_summer |= pid == SUMMER_PKG
                if pid == PASS:
                    pass_months.add(month)
                st, en = pyr.choice(day_sessions[(uid, d)])
                span = max(int((en - st).total_seconds()), 1)
                paid_at = st + pd.Timedelta(seconds=pyr.randint(0, span))
                amount = SUMMER_PKG_AMOUNT if pid == SUMMER_PKG else PRICE[pid]
                pay_rows.append((uid + 1, pid, fmt(paid_at), amount))

    # ── 저장 ─────────────────────────────────────────────────────────
    OUT.mkdir(parents=True, exist_ok=True)
    domains = ["example.com", "example.net", "example.org"]
    users = pd.DataFrame({
        "user_id": np.arange(1, n + 1),
        "email": [f"player{i + 1:05d}@{domains[i % 3]}" for i in range(n)],
        "signup_at": [fmt(t) for t in signup_at],
        "platform": platform,
        "country": country,
        "channel": channel,
    })
    sessions = pd.DataFrame(sess_rows, columns=["user_id", "start_at", "end_at"])
    sessions = sessions.sort_values(["start_at", "user_id"], kind="stable").reset_index(drop=True)
    sessions.insert(0, "session_id", np.arange(1, len(sessions) + 1))
    tutorial = pd.DataFrame(tut_rows, columns=["user_id", "step_no", "completed_at"])
    payments = pd.DataFrame(pay_rows, columns=["user_id", "product_id", "paid_at", "amount_krw"])
    payments = payments.sort_values(["paid_at", "user_id"], kind="stable").reset_index(drop=True)
    payments.insert(0, "payment_id", np.arange(1, len(payments) + 1))
    events = pd.DataFrame([
        (1, "여름 이벤트", "2026-08-01", "2026-08-14"),
        (2, "추석 이벤트", "2026-09-21", "2026-09-28"),
    ], columns=["event_id", "event_name", "start_date", "end_date"])
    participation = pd.DataFrame(part_rows, columns=["user_id", "event_id", "joined_at", "reward_claimed"])
    patches = pd.DataFrame([
        (1, "v1.0", "2026-07-01", "정식 출시"),
        (2, "v1.1", "2026-07-15", "버그 수정 및 밸런스 조정"),
        (3, "v1.2", "2026-08-01", "여름 이벤트 콘텐츠 추가"),
        (4, "v1.3", "2026-08-20", "튜토리얼 개편: 3단계 보스 난이도 하향, 안내 강화"),
        (5, "v1.4", "2026-09-21", "추석 이벤트 콘텐츠 추가"),
    ], columns=["patch_id", "version", "release_date", "summary"])

    tables = {"users": users, "sessions": sessions, "tutorial_steps": tutorial, "products": PRODUCTS,
              "payments": payments, "events": events, "event_participation": participation,
              "patches": patches}
    for name, df in tables.items():
        df.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8")
        print(f"{name:20s} {len(df):>8,} rows")


def _norm(w: np.ndarray) -> np.ndarray:
    return w / w.sum()


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED, help="난수 시드 (기본값으로 생성한 데이터가 정본)")
    main(ap.parse_args().seed)
