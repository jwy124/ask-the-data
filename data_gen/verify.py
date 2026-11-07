"""합성 데이터 검증 — data_gen/out/*.csv가 docs/scenario.md의 수치를 재현하는지 확인한다.

생성기 내부 값은 쓰지 않고, CSV만 읽어 kb/metrics.md의 정의대로 다시 계산한다.
실행: uv run python data_gen/verify.py   (하나라도 실패하면 exit 1)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent / "out"
LAST_DAY = pd.Timestamp("2026-09-28")
results: list[tuple[str, str, str, bool]] = []


def check(name: str, value: str, target: str, ok: bool) -> None:
    results.append((name, value, target, bool(ok)))


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def load() -> dict[str, pd.DataFrame]:
    dt = {"users": ["signup_at"], "sessions": ["start_at", "end_at"], "tutorial_steps": ["completed_at"],
          "payments": ["paid_at"], "event_participation": ["joined_at"]}
    names = ["users", "sessions", "tutorial_steps", "products", "payments", "events", "event_participation", "patches"]
    return {n: pd.read_csv(OUT / f"{n}.csv", parse_dates=dt.get(n, [])) for n in names}


def between(s: pd.Series, lo: str, hi: str) -> pd.Series:
    """날짜 lo ~ hi (둘 다 포함)"""
    d = s.dt.normalize()
    return (d >= pd.Timestamp(lo)) & (d <= pd.Timestamp(hi))


def main() -> None:
    t = load()
    users, sess, tut, pay, part = t["users"], t["sessions"], t["tutorial_steps"], t["payments"], t["event_participation"]
    pay = pay.merge(t["products"][["product_id", "category"]], on="product_id")
    sess["date"] = sess.start_at.dt.normalize()
    users["signup_date"] = users.signup_at.dt.normalize()

    # ── 규모·구성 ─────────────────────────────────────────────────────
    check("유저 수", f"{len(users):,}", "약 10,000", 9000 <= len(users) <= 11000)
    cshare = users.country.value_counts(normalize=True)
    check("국가 비중 KR/JP/TW/US", " / ".join(pct(cshare[c]) for c in ["KR", "JP", "TW", "US"]),
          "약 55/20/15/10, KR 최다", cshare.idxmax() == "KR" and abs(cshare["KR"] - 0.55) < 0.03)
    chs = users[users.signup_at >= "2026-07-01"].channel.value_counts(normalize=True)
    check("출시 후 유입 채널 최다", f"{chs.idxmax()} {pct(chs.max())}", "ads", chs.idxmax() == "ads")

    prereg = users[users.signup_at < "2026-07-01"]
    first_sess = sess.groupby("user_id").start_at.min()
    never = 1 - prereg.user_id.isin(first_sess.index).mean()
    check("사전예약 가입자", f"{len(prereg):,}명", "약 2,000명", 1800 <= len(prereg) <= 2200)
    check("사전예약자 중 미접속", pct(never), "약 15%", abs(never - 0.15) < 0.03)
    check("사전예약 첫 접속 7/1 이후", str(first_sess[prereg.user_id[prereg.user_id.isin(first_sess.index)]].min().date()),
          "≥ 2026-07-01", first_sess[first_sess.index.isin(prereg.user_id)].min() >= pd.Timestamp("2026-07-01"))

    # ── DAU (M01) ────────────────────────────────────────────────────
    dau = sess.groupby("date").user_id.nunique()
    peak = dau.idxmax()
    check("DAU 최고일", f"{peak.date()} ({dau.max():,})", "출시 첫 주", peak <= pd.Timestamp("2026-07-07"))
    jul, sep = dau[dau.index.month == 7].mean(), dau[(dau.index.month == 9) & (dau.index < "2026-09-21")].mean()
    check("DAU 감소 (7월 평균 → 9/1~20 평균)", f"{jul:,.0f} → {sep:,.0f}", "완만히 감소", sep < jul)
    ev = dau["2026-08-01":"2026-08-14"].mean()
    pre = dau["2026-07-18":"2026-07-31"].mean()
    lift = ev / pre - 1
    check("여름 이벤트 DAU vs 직전 2주 (C02)", f"{pre:,.0f} → {ev:,.0f} ({lift:+.1%})", "약 +20%", abs(lift - 0.20) < 0.04)

    # 요일 효과: 출시 2주·이벤트 기간 제외, log(DAU) ~ 추세 + 주말 회귀
    m = dau[(dau.index >= "2026-07-15")
            & ~((dau.index >= "2026-08-01") & (dau.index <= "2026-08-21"))
            & (dau.index < "2026-09-21")]
    X = np.column_stack([np.ones(len(m)), (m.index - m.index[0]).days, (m.index.day_of_week >= 5).astype(float),
                         ((m.index - m.index[0]).days) ** 2])
    coef = np.linalg.lstsq(X, np.log(m.values), rcond=None)[0]
    wk = np.exp(coef[2]) - 1
    check("주말 DAU vs 평일", f"{wk:+.1%}", "약 +10%", abs(wk - 0.10) < 0.04)

    # ── 리텐션 (M06/M07) — 7월 가입 코호트, 채널별 (B03) ─────────────────
    act = sess[["user_id", "date"]].drop_duplicates()
    act_set = set(zip(act.user_id, act.date))

    def ret(df: pd.DataFrame, k: int) -> float:
        return np.mean([(u, d + pd.Timedelta(days=k)) in act_set for u, d in zip(df.user_id, df.signup_date)])

    july = users[between(users.signup_at, "2026-07-01", "2026-07-31")]
    targets = {"organic": 0.30, "event": 0.22, "ads": 0.15}
    d7 = {c: ret(july[july.channel == c], 7) for c in targets}
    for c, tg in targets.items():
        check(f"7월 가입자 D7 리텐션 · {c} (B03)", pct(d7[c]), f"약 {pct(tg)}", abs(d7[c] - tg) < 0.03)
    check("D7 순서 organic > event > ads", " > ".join(pct(d7[c]) for c in targets), "순서 유지",
          d7["organic"] > d7["event"] > d7["ads"])
    aug = users[between(users.signup_at, "2026-08-01", "2026-08-31")]
    for name, df in [("7월", july), ("8월", aug)]:
        check(f"{name} 가입자 D1 / D7 (C05)", f"{pct(ret(df, 1))} / {pct(ret(df, 7))}", "D1 > D7", ret(df, 1) > ret(df, 7))
    june_d7 = ret(prereg, 7)
    check("사전예약(6월) 코호트 D7", pct(june_d7), "참고 (가입일 기준이라 낮음)", True)

    # ── 튜토리얼 (M15/M16) — 패치 전후 2주 (C01, C04) ───────────────────
    def funnel(df: pd.DataFrame) -> list[float]:
        reached = tut[tut.user_id.isin(df.user_id)].groupby("step_no").user_id.nunique()
        return [reached.get(s, 0) / len(df) for s in range(1, 6)]

    before = users[between(users.signup_at, "2026-08-06", "2026-08-19")]
    after = users[between(users.signup_at, "2026-08-20", "2026-09-02")]
    fb, fa = funnel(before), funnel(after)
    check("튜토리얼 완료율 패치 전 2주 (C01)", f"{pct(fb[4])} (n={len(before)})", "약 52%", abs(fb[4] - 0.52) < 0.03)
    check("튜토리얼 완료율 패치 후 2주 (C01)", f"{pct(fa[4])} (n={len(after)})", "약 64%", abs(fa[4] - 0.64) < 0.03)
    fj = funnel(july)
    check("7월 가입자 튜토리얼 완료율", pct(fj[4]), "약 52%", abs(fj[4] - 0.52) < 0.03)
    drop_b = [fb[i] - fb[i + 1] for i in range(4)]
    drop_a = [fa[i] - fa[i + 1] for i in range(4)]
    check("패치 전 최대 이탈 구간 (C04)", f"{int(np.argmax(drop_b)) + 2}단계", "3단계", np.argmax(drop_b) == 1)
    check("3단계 이탈 감소 (C04)", f"{pct(drop_b[1])} → {pct(drop_a[1])}", "감소", drop_a[1] < drop_b[1])
    check("단계별 도달률 단조 감소", "OK" if all(np.diff(fb) <= 0) and all(np.diff(fa) <= 0) else "X", "OK",
          all(np.diff(fb) <= 0) and all(np.diff(fa) <= 0))

    # ── 결제 (M10~M14) ───────────────────────────────────────────────
    pay_u = pay.merge(users[["user_id", "platform", "country"]], on="user_id")
    sess_u = sess.merge(users[["user_id", "platform", "country"]], on="user_id")

    def pur_arppu(month: int, key: str) -> pd.DataFrame:
        p = pay_u[pay_u.paid_at.dt.month == month]
        s = sess_u[sess_u.start_at.dt.month == month]
        g = pd.DataFrame({"active": s.groupby(key).user_id.nunique(), "pu": p.groupby(key).user_id.nunique(),
                          "rev": p.groupby(key).amount_krw.sum()})
        g["pur"], g["arppu"] = g.pu / g.active, g.rev / g.pu
        return g

    sep_p = pur_arppu(9, "platform")
    check("9월 ARPPU iOS > Android (B01)", f"{sep_p.arppu['ios']:,.0f} vs {sep_p.arppu['android']:,.0f}",
          "iOS가 높음", sep_p.arppu["ios"] > sep_p.arppu["android"])
    check("9월 결제율 iOS > Android", f"{pct(sep_p.pur['ios'])} vs {pct(sep_p.pur['android'])}",
          "iOS가 높음", sep_p.pur["ios"] > sep_p.pur["android"])
    for mo in (7, 8, 9):
        g = pur_arppu(mo, "platform")
        check(f"{mo}월 플랫폼 우위 유지", f"ARPPU {g.arppu['ios']:,.0f}/{g.arppu['android']:,.0f}",
              "iOS > Android", g.arppu["ios"] > g.arppu["android"] and g.pur["ios"] > g.pur["android"])
    aug_c = pur_arppu(8, "country")
    check("8월 국가별 결제율 (B02)", " / ".join(f"{c} {pct(aug_c.pur[c])}" for c in ["KR", "JP", "TW", "US"]),
          "참고", True)
    pu_all = pay_u.groupby("country").user_id.nunique()
    arppu_c = pay_u.groupby("country").amount_krw.sum() / pu_all
    check("전체 기간 ARPPU 국가 최고", f"{arppu_c.idxmax()} {arppu_c.max():,.0f}", "JP", arppu_c.idxmax() == "JP")
    for mo in (7, 8, 9):
        g = pur_arppu(mo, "country")
        check(f"{mo}월 ARPPU 국가 최고", f"{g.arppu.idxmax()}", "JP", g.arppu.idxmax() == "JP")
    mpur = [pur_arppu(mo, "platform") for mo in (7, 8, 9)]
    tot_pur = [g.pu.sum() / g.active.sum() for g in mpur]
    check("월 결제율 (참고)", " / ".join(pct(x) for x in tot_pur), "약 3~10%", all(0.03 <= x <= 0.10 for x in tot_pur))
    mrev = pay.groupby(pay.paid_at.dt.month).amount_krw.sum()
    check("월 매출 (참고)", " / ".join(f"{mrev[m] / 1e6:,.1f}M" for m in (7, 8, 9)), "참고", True)

    first_pay = pay.sort_values("paid_at").groupby("user_id").head(1)
    top_first = first_pay.product_id.value_counts()
    check("첫 결제 최다 상품", f"product_id={top_first.idxmax()} ({pct(top_first.max() / len(first_pay))})",
          "스타터(1)", top_first.idxmax() == 1)
    check("스타터 계정당 1회", str(pay[pay.product_id == 1].groupby("user_id").size().max()), "1",
          pay[pay.product_id == 1].groupby("user_id").size().max() == 1)

    # ── 여름 이벤트 (C03, C06) ───────────────────────────────────────
    sp = pay[pay.product_id == 3]
    check("여름 한정 패키지 판매 기간", f"{sp.paid_at.min().date()} ~ {sp.paid_at.max().date()}", "8/1 ~ 8/14",
          between(sp.paid_at, "2026-08-01", "2026-08-14").all())
    check("여름 한정 패키지 금액", ", ".join(map(str, sp.amount_krw.unique())), "20930 (30% 할인)",
          set(sp.amount_krw) == {20930})
    pkg_ev = pay[(pay.category == "package") & between(pay.paid_at, "2026-08-01", "2026-08-14")].amount_krw.sum()
    pkg_pre = pay[(pay.category == "package") & between(pay.paid_at, "2026-07-18", "2026-07-31")].amount_krw.sum()
    check("패키지 매출 이벤트 vs 직전 2주", f"{pkg_pre / 1e6:.1f}M → {pkg_ev / 1e6:.1f}M", "증가", pkg_ev > pkg_pre)

    summer_ids = set(part[part.event_id == 1].user_id)
    ev_pay = pay[between(pay.paid_at, "2026-08-01", "2026-08-14")]
    ev_pay = ev_pay.assign(part=ev_pay.user_id.isin(summer_ids))
    g = ev_pay.groupby("part").agg(rev=("amount_krw", "sum"), pu=("user_id", "nunique"))
    a_in, a_out = g.rev[True] / g.pu[True], g.rev[False] / g.pu[False]
    check("이벤트 기간 ARPPU 참여 vs 비참여 (C03)", f"{a_in:,.0f} vs {a_out:,.0f}", "참여자가 높음", a_in > a_out)
    ev_active = set(sess[between(sess.start_at, "2026-08-01", "2026-08-14")].user_id)
    check("여름 이벤트 참여율 (M17)", pct(len(summer_ids) / len(ev_active)), "참고", True)

    fp = first_pay.merge(users[["user_id", "signup_at"]], on="user_id")
    fp["days"] = (fp.paid_at.dt.normalize() - fp.signup_at.dt.normalize()).dt.days
    fp["part"] = fp.user_id.isin(summer_ids)
    fpd = fp.groupby("part").days.agg(["mean", "median", "size"])
    check("첫 결제 소요일 참여 vs 비참여 (C06)",
          f"평균 {fpd['mean'][True]:.1f} vs {fpd['mean'][False]:.1f}일", "차이 존재", fpd["mean"][True] != fpd["mean"][False])

    # ── 추석 이벤트 ──────────────────────────────────────────────────
    cur = pay[pay.category == "currency"]
    cur_ev = cur[between(cur.paid_at, "2026-09-21", "2026-09-28")].amount_krw.sum() / 8
    cur_pre = cur[between(cur.paid_at, "2026-09-07", "2026-09-20")].amount_krw.sum() / 14
    check("재화 일매출 추석 vs 직전 2주", f"{cur_pre / 1e3:,.0f}K → {cur_ev / 1e3:,.0f}K ({cur_ev / cur_pre - 1:+.0%})",
          "증가", cur_ev > cur_pre * 1.3)

    # ── 휴면 (M20) — 9/1, 9/28 기준 (B06) ──────────────────────────────
    for base in ["2026-09-01", "2026-09-28"]:
        b = pd.Timestamp(base)
        before_b = sess[sess.start_at < b]
        last = before_b.groupby("user_id").start_at.max()
        dormant = (last < b - pd.Timedelta(days=14)).sum()
        check(f"휴면 유저 {base} 기준", f"{dormant:,}명 ({pct(dormant / len(last))})", "상당수 (≥ 40%)",
              dormant / len(last) >= 0.40)

    # ── 무결성 ───────────────────────────────────────────────────────
    ok_range = (sess.start_at >= "2026-07-01").all() and (sess.end_at <= LAST_DAY + pd.Timedelta(days=1)).all()
    check("세션 기간 7/1 ~ 9/28", "OK" if ok_range else "X", "OK", ok_range)
    check("세션 end > start", "OK" if (sess.end_at > sess.start_at).all() else "X", "OK", (sess.end_at > sess.start_at).all())
    s2 = sess.sort_values(["user_id", "start_at"])
    overlap = (s2.groupby("user_id").start_at.shift(-1) < s2.end_at).sum()
    check("유저별 세션 겹침", f"{overlap}건", "0건", overlap == 0)
    sl = (sess.end_at - sess.start_at).dt.total_seconds() / 60
    check("평균 세션 시간 (M09)", f"{sl.mean():.1f}분", "참고 (10~25분)", 10 <= sl.mean() <= 25)
    tut_ok = tut.merge(first_sess.rename("fs"), left_on="user_id", right_index=True)
    check("튜토리얼은 첫 접속 이후", "OK" if (tut_ok.completed_at >= tut_ok.fs).all() else "X", "OK",
          (tut_ok.completed_at >= tut_ok.fs).all())
    order_ok = (tut.sort_values(["user_id", "step_no"]).groupby("user_id").completed_at.diff().dropna() > pd.Timedelta(0)).all()
    check("튜토리얼 단계 시각 순서", "OK" if order_ok else "X", "OK", order_ok)
    steps_ok = (tut.groupby("user_id").step_no.agg(["max", "size"]).pipe(lambda d: d["max"] == d["size"])).all()
    check("튜토리얼 단계 건너뜀 없음", "OK" if steps_ok else "X", "OK", steps_ok)
    pj = part.merge(t["events"], on="event_id")
    in_win = ((pj.joined_at.dt.normalize() >= pd.to_datetime(pj.start_date))
              & (pj.joined_at.dt.normalize() <= pd.to_datetime(pj.end_date))).all()
    check("이벤트 참여 시각이 기간 내", "OK" if in_win else "X", "OK", in_win)
    pay_day = set(zip(pay.user_id, pay.paid_at.dt.normalize()))
    check("결제일에 접속 기록 존재", "OK" if pay_day <= act_set else "X", "OK", pay_day <= act_set)
    check("결제는 가입 이후", "OK" if (fp.days >= 0).all() else "X", "OK", (fp.days >= 0).all())

    # ── 출력 ─────────────────────────────────────────────────────────
    w = max(len(r[0]) for r in results)
    for name, value, target, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{w}}  {value:<40}  목표: {target}")
    n_fail = sum(not r[3] for r in results)
    print(f"\n{len(results) - n_fail}/{len(results)} 통과")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
