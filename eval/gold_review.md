# 정답 SQL 검토

> `uv run python eval/run_gold.py`로 생성. SQL 원본은 [gold.sql](gold.sql), 앱 계정(atd_reader)으로 실행한 결과.

## A01

- **A01** (formal) 9월 15일 DAU 알려줘
- **A01v** (casual) 9월 15일에 접속한 사람 몇 명이야?

```sql
SELECT COUNT(DISTINCT user_id) AS dau
FROM sessions
WHERE DATE(start_at) = '2026-09-15';
```

| dau |
|---|
| 975 |

## A02

- **A02** (formal) 8월 전체 매출 얼마야?
- **A02v** (casual) 8월에 총 얼마 벌었어?

```sql
SELECT SUM(amount_krw) AS revenue_krw
FROM payments
WHERE paid_at >= '2026-08-01' AND paid_at < '2026-09-01';
```

| revenue_krw |
|---|
| 14649420 |

## A03

- **A03** (formal) 7월에 가입한 유저 수는?

```sql
SELECT COUNT(*) AS signups
FROM users
WHERE signup_at >= '2026-07-01' AND signup_at < '2026-08-01';
```

| signups |
|---|
| 5235 |

## A04

- **A04** (formal) 상품별 가격 목록 보여줘

```sql
SELECT product_name, category, price_krw
FROM products
ORDER BY product_id;
```

| product_name | category | price_krw |
|---|---|---|
| 스타터 패키지 | package | 4900 |
| 성장 패키지 | package | 19900 |
| 여름 한정 패키지 | package | 29900 |
| 다이아 300 | currency | 3300 |
| 다이아 1,000 | currency | 9900 |
| 다이아 5,000 | currency | 49000 |
| 시즌 패스 | pass | 13200 |

## A05

- **A05** (formal) 지금까지 진행한 이벤트 목록과 기간 알려줘

```sql
SELECT event_name, start_date, end_date
FROM events
ORDER BY start_date;
```

| event_name | start_date | end_date |
|---|---|---|
| 여름 이벤트 | 2026-08-01 | 2026-08-14 |
| 추석 이벤트 | 2026-09-21 | 2026-09-28 |

## A06

- **A06** (formal) 9월 결제 유저 수는?
- **A06v** (casual) 9월에 한 번이라도 결제한 사람 몇 명?

```sql
SELECT COUNT(DISTINCT user_id) AS paying_users
FROM payments
WHERE paid_at >= '2026-09-01' AND paid_at < '2026-10-01';
```

| paying_users |
|---|
| 250 |

## B01

- **B01** (formal) 9월 플랫폼별 ARPPU 비교해줘
- **B01v** (casual) 9월에 iOS랑 안드에서 결제한 사람들 1인당 얼마씩 썼는지 비교해줘

```sql
SELECT u.platform,
       COUNT(DISTINCT p.user_id)                          AS paying_users,
       SUM(p.amount_krw)                                  AS revenue_krw,
       ROUND(SUM(p.amount_krw) / COUNT(DISTINCT p.user_id)) AS arppu_krw
FROM payments p
JOIN users u ON u.user_id = p.user_id
WHERE p.paid_at >= '2026-09-01' AND p.paid_at < '2026-10-01'
GROUP BY u.platform
ORDER BY arppu_krw DESC;
```

| platform | paying_users | revenue_krw | arppu_krw |
|---|---|---|---|
| ios | 138 | 5664900 | 41050 |
| android | 112 | 3542200 | 31627 |

## B02

- **B02** (formal) 8월 국가별 결제율 보여줘

```sql
WITH active AS (
    SELECT DISTINCT s.user_id, u.country
    FROM sessions s
    JOIN users u ON u.user_id = s.user_id
    WHERE s.start_at >= '2026-08-01' AND s.start_at < '2026-09-01'
),
payer AS (
    SELECT DISTINCT user_id
    FROM payments
    WHERE paid_at >= '2026-08-01' AND paid_at < '2026-09-01'
)
SELECT a.country,
       COUNT(*)                                  AS active_users,
       COUNT(pa.user_id)                         AS paying_users,
       ROUND(100 * COUNT(pa.user_id) / COUNT(*), 1) AS pur_pct
FROM active a
LEFT JOIN payer pa ON pa.user_id = a.user_id
GROUP BY a.country
ORDER BY pur_pct DESC;
```

| country | active_users | paying_users | pur_pct |
|---|---|---|---|
| JP | 780 | 78 | 10.0 |
| TW | 572 | 48 | 8.4 |
| US | 376 | 31 | 8.2 |
| KR | 2158 | 166 | 7.7 |

## B03

- **B03** (formal) 7월 가입자의 유입 채널별 D7 리텐션은?
- **B03v** (casual) 7월에 가입한 사람들, 어디서 왔는지별로 가입 7일째에 몇 % 남아있어?

```sql
WITH active_day AS (
    SELECT DISTINCT user_id, DATE(start_at) AS d
    FROM sessions
)
SELECT u.channel,
       COUNT(*)                                 AS cohort_users,
       COUNT(a.user_id)                         AS retained_d7,
       ROUND(100 * COUNT(a.user_id) / COUNT(*), 1) AS d7_retention_pct
FROM users u
LEFT JOIN active_day a
       ON a.user_id = u.user_id
      AND a.d = DATE(u.signup_at) + INTERVAL 7 DAY
WHERE u.signup_at >= '2026-07-01' AND u.signup_at < '2026-08-01'
GROUP BY u.channel
ORDER BY d7_retention_pct DESC;
```

| channel | cohort_users | retained_d7 | d7_retention_pct |
|---|---|---|---|
| organic | 1728 | 510 | 29.5 |
| event | 899 | 207 | 23.0 |
| ads | 2608 | 382 | 14.6 |

## B04

- **B04** (formal) 9월 일별 평균 세션 시간 추이 보여줘
- **B04v** (casual) 9월에 한 번 접속하면 평균 몇 분씩 했는지 날짜별로 보여줘

```sql
SELECT DATE(start_at)                                            AS dt,
       ROUND(AVG(TIMESTAMPDIFF(SECOND, start_at, end_at)) / 60, 1) AS avg_session_min
FROM sessions
WHERE start_at >= '2026-09-01' AND start_at < '2026-10-01'
GROUP BY DATE(start_at)
ORDER BY dt;
```

| dt | avg_session_min |
|---|---|
| 2026-09-01 | 15.6 |
| 2026-09-02 | 15.5 |
| 2026-09-03 | 15.6 |
| 2026-09-04 | 16.1 |
| 2026-09-05 | 15.2 |
| 2026-09-06 | 15.9 |
| 2026-09-07 | 15.6 |
| 2026-09-08 | 15.5 |
| 2026-09-09 | 15.4 |
| 2026-09-10 | 15.4 |
| 2026-09-11 | 15.8 |
| 2026-09-12 | 15.5 |
| 2026-09-13 | 15.2 |
| 2026-09-14 | 15.4 |
| 2026-09-15 | 15.8 |
| 2026-09-16 | 15.7 |
| 2026-09-17 | 15.4 |
| 2026-09-18 | 15.5 |
| 2026-09-19 | 15.6 |
| 2026-09-20 | 15.6 |
| 2026-09-21 | 16.0 |
| 2026-09-22 | 15.1 |
| 2026-09-23 | 15.8 |
| 2026-09-24 | 15.7 |
| 2026-09-25 | 15.7 |
| 2026-09-26 | 15.9 |
| 2026-09-27 | 15.5 |
| 2026-09-28 | 16.0 |

## B05

- **B05** (formal) 전체 기간 상품 카테고리별 매출 비중은?

```sql
SELECT pr.category,
       SUM(p.amount_krw)                                          AS revenue_krw,
       ROUND(100 * SUM(p.amount_krw) / SUM(SUM(p.amount_krw)) OVER (), 1) AS share_pct
FROM payments p
JOIN products pr ON pr.product_id = p.product_id
GROUP BY pr.category
ORDER BY revenue_krw DESC;
```

| category | revenue_krw | share_pct |
|---|---|---|
| currency | 19798100 | 59.0 |
| package | 11006220 | 32.8 |
| pass | 2745600 | 8.2 |

## B06

- **B06** (formal) 9월 1일 기준 휴면 유저 수는?

```sql
-- 기준일 이전에 접속한 적 있는 유저 중, 기준일 직전 14일(8/18 ~ 8/31) 동안 세션이 없는 유저
SELECT COUNT(*) AS dormant_users
FROM (
    SELECT user_id, MAX(start_at) AS last_start
    FROM sessions
    WHERE start_at < '2026-09-01'
    GROUP BY user_id
) t
WHERE last_start < '2026-09-01' - INTERVAL 14 DAY;
```

| dormant_users |
|---|
| 6143 |

## C01

- **C01** (formal) v1.3 패치 전후 2주 신규 가입자의 튜토리얼 완료율 비교해줘
- **C01v** (casual) 1.3 패치하고 튜토리얼 끝까지 하는 신규 비율 좀 올랐어? 패치 전후 2주씩 비교해줘

```sql
-- 패치 전 2주 = 8/6 ~ 8/19 가입, 패치 후 2주 = 8/20 ~ 9/2 가입 (v1.3 배포일 8/20 기준)
WITH patch AS (
    SELECT release_date FROM patches WHERE version = 'v1.3'
),
cohort AS (
    SELECT u.user_id,
           CASE WHEN DATE(u.signup_at) < patch.release_date THEN '패치 전' ELSE '패치 후' END AS grp
    FROM users u, patch
    WHERE DATE(u.signup_at) BETWEEN patch.release_date - INTERVAL 14 DAY
                                AND patch.release_date + INTERVAL 13 DAY
)
SELECT c.grp,
       COUNT(*)                                 AS signups,
       COUNT(t.user_id)                         AS completed,
       ROUND(100 * COUNT(t.user_id) / COUNT(*), 1) AS completion_pct
FROM cohort c
LEFT JOIN tutorial_steps t ON t.user_id = c.user_id AND t.step_no = 5
GROUP BY c.grp
ORDER BY c.grp;
```

| grp | signups | completed | completion_pct |
|---|---|---|---|
| 패치 전 | 760 | 395 | 52.0 |
| 패치 후 | 570 | 365 | 64.0 |

## C02

- **C02** (formal) 여름 이벤트 기간 DAU를 직전 2주와 비교해줘
- **C02v** (casual) 여름 이벤트 때 하루 접속자 늘었어? 이벤트 직전 2주랑 비교해서

```sql
-- 이벤트 기간 = 8/1 ~ 8/14, 직전 2주 = 7/18 ~ 7/31
WITH ev AS (
    SELECT start_date, end_date FROM events WHERE event_name = '여름 이벤트'
),
daily AS (
    SELECT DATE(start_at) AS d, COUNT(DISTINCT user_id) AS dau
    FROM sessions
    GROUP BY DATE(start_at)
)
SELECT CASE WHEN daily.d >= ev.start_date THEN '이벤트 기간' ELSE '직전 2주' END AS period,
       COUNT(*)              AS days,
       ROUND(AVG(daily.dau), 1) AS avg_dau
FROM daily, ev
WHERE daily.d BETWEEN ev.start_date - INTERVAL 14 DAY AND ev.end_date
GROUP BY period
ORDER BY period DESC;
```

| period | days | avg_dau |
|---|---|---|
| 직전 2주 | 14 | 1116.4 |
| 이벤트 기간 | 14 | 1368.0 |

## C03

- **C03** (formal) 여름 이벤트 기간에 참여자와 비참여자의 ARPPU 차이는?
- **C03v** (casual) 여름 이벤트 참여한 사람이랑 안 한 사람, 결제한 사람 1인당 쓴 돈 얼마나 차이 나?

```sql
-- 이벤트 기간(8/1 ~ 8/14)에 결제한 유저를 여름 이벤트 참여 여부로 나눈다
WITH ev AS (
    SELECT event_id, start_date, end_date FROM events WHERE event_name = '여름 이벤트'
)
SELECT CASE WHEN ep.user_id IS NULL THEN '비참여' ELSE '참여' END AS grp,
       COUNT(DISTINCT p.user_id)                            AS paying_users,
       SUM(p.amount_krw)                                    AS revenue_krw,
       ROUND(SUM(p.amount_krw) / COUNT(DISTINCT p.user_id)) AS arppu_krw
FROM payments p
JOIN ev ON DATE(p.paid_at) BETWEEN ev.start_date AND ev.end_date
LEFT JOIN event_participation ep ON ep.user_id = p.user_id AND ep.event_id = ev.event_id
GROUP BY grp
ORDER BY grp DESC;
```

| grp | paying_users | revenue_krw | arppu_krw |
|---|---|---|---|
| 참여 | 175 | 7718690 | 44107 |
| 비참여 | 73 | 1936330 | 26525 |

## C04

- **C04** (formal) 추석 이벤트 기간 재화 상품 일평균 매출을 직전 2주와 비교해줘

```sql
-- 이벤트 기간 = 9/21 ~ 9/28 (8일), 직전 2주 = 9/7 ~ 9/20 (14일) → 기간 길이가 달라 일평균으로 비교
WITH ev AS (
    SELECT start_date, end_date FROM events WHERE event_name = '추석 이벤트'
),
periods AS (
    SELECT '직전 2주' AS period, start_date - INTERVAL 14 DAY AS d_from, start_date - INTERVAL 1 DAY AS d_to FROM ev
    UNION ALL
    SELECT '이벤트 기간', start_date, end_date FROM ev
)
SELECT pe.period,
       DATEDIFF(pe.d_to, pe.d_from) + 1                                AS days,
       SUM(p.amount_krw)                                               AS revenue_krw,
       ROUND(SUM(p.amount_krw) / (DATEDIFF(pe.d_to, pe.d_from) + 1)) AS avg_daily_revenue_krw
FROM periods pe
JOIN payments p ON DATE(p.paid_at) BETWEEN pe.d_from AND pe.d_to
JOIN products pr ON pr.product_id = p.product_id AND pr.category = 'currency'
GROUP BY pe.period, pe.d_from, pe.d_to
ORDER BY pe.d_from;
```

| period | days | revenue_krw | avg_daily_revenue_krw |
|---|---|---|---|
| 직전 2주 | 14 | 3117300 | 222664 |
| 이벤트 기간 | 8 | 2421900 | 302738 |

## C05

- **C05** (formal) 7월 가입자와 8월 가입자의 D1·D7 리텐션 비교해줘
- **C05v** (casual) 7월 가입자랑 8월 가입자 중에 가입 다음날이랑 7일째에 다시 들어온 비율 비교해줘

```sql
WITH active_day AS (
    SELECT DISTINCT user_id, DATE(start_at) AS d
    FROM sessions
)
SELECT DATE_FORMAT(u.signup_at, '%Y-%m')          AS signup_month,
       COUNT(*)                                    AS cohort_users,
       ROUND(100 * COUNT(a1.user_id) / COUNT(*), 1) AS d1_retention_pct,
       ROUND(100 * COUNT(a7.user_id) / COUNT(*), 1) AS d7_retention_pct
FROM users u
LEFT JOIN active_day a1 ON a1.user_id = u.user_id AND a1.d = DATE(u.signup_at) + INTERVAL 1 DAY
LEFT JOIN active_day a7 ON a7.user_id = u.user_id AND a7.d = DATE(u.signup_at) + INTERVAL 7 DAY
WHERE u.signup_at >= '2026-07-01' AND u.signup_at < '2026-09-01'
GROUP BY signup_month
ORDER BY signup_month;
```

| signup_month | cohort_users | d1_retention_pct | d7_retention_pct |
|---|---|---|---|
| 2026-07 | 5235 | 40.1 | 21.0 |
| 2026-08 | 1568 | 41.5 | 23.2 |

## C06

- **C06** (formal) 7월 가입자 중 여름 이벤트 참여자와 비참여자의 첫 결제 소요일 비교해줘

```sql
-- 7월 가입자(전원 출시 후 가입, 전원 이벤트 참여 기회 있음) 중 결제 유저, 가입일 → 첫 결제일 평균 일수
WITH first_pay AS (
    SELECT user_id, MIN(paid_at) AS first_paid_at
    FROM payments
    GROUP BY user_id
)
SELECT CASE WHEN ep.user_id IS NULL THEN '비참여' ELSE '참여' END AS grp,
       COUNT(*)                                                AS paying_users,
       ROUND(AVG(DATEDIFF(fp.first_paid_at, u.signup_at)), 1) AS avg_days_to_first_pay
FROM first_pay fp
JOIN users u ON u.user_id = fp.user_id
LEFT JOIN event_participation ep
       ON ep.user_id = fp.user_id
      AND ep.event_id = (SELECT event_id FROM events WHERE event_name = '여름 이벤트')
WHERE u.signup_at >= '2026-07-01' AND u.signup_at < '2026-08-01'
GROUP BY grp
ORDER BY grp DESC;
```

| grp | paying_users | avg_days_to_first_pay |
|---|---|---|
| 참여 | 147 | 10.7 |
| 비참여 | 207 | 6.3 |
