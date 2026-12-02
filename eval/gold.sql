-- 정답 SQL (questions.csv의 gold_sql 칸 = 아래 블록 ID)
-- 규칙
--   · 블록은 `-- [ID] 질문` 줄로 시작하고 다음 블록 전까지가 SQL 1개
--   · 지표 정의는 kb/metrics.md를 그대로 따른다 (블록 주석에 M 번호 표기)
--   · 비율은 % 소수 첫째 자리, 금액은 원 단위 정수로 반올림
--   · 채점은 SQL 문장이 아니라 실행 결과를 비교한다 (eval/evaluate.py)
--   · `-- answer: 컬럼, ...` = 채점에 쓰는 답 컬럼 (없으면 마지막 컬럼)

-- [A01] 9월 15일 DAU 알려줘 · M01
SELECT COUNT(DISTINCT user_id) AS dau
FROM sessions
WHERE DATE(start_at) = '2026-09-15';

-- [A02] 8월 전체 매출 얼마야? · M10
SELECT SUM(amount_krw) AS revenue_krw
FROM payments
WHERE paid_at >= '2026-08-01' AND paid_at < '2026-09-01';

-- [A03] 7월에 가입한 유저 수는? · M04
SELECT COUNT(*) AS signups
FROM users
WHERE signup_at >= '2026-07-01' AND signup_at < '2026-08-01';

-- [A04] 상품별 가격 목록 보여줘
SELECT product_name, category, price_krw
FROM products
ORDER BY product_id;

-- [A05] 지금까지 진행한 이벤트 목록과 기간 알려줘
-- answer: start_date, end_date
SELECT event_name, start_date, end_date
FROM events
ORDER BY start_date;

-- [A06] 9월 결제 유저 수는? · M11
SELECT COUNT(DISTINCT user_id) AS paying_users
FROM payments
WHERE paid_at >= '2026-09-01' AND paid_at < '2026-10-01';

-- [B01] 9월 플랫폼별 ARPPU 비교해줘 · M14 = 매출 / 결제 유저 수
SELECT u.platform,
       COUNT(DISTINCT p.user_id)                          AS paying_users,
       SUM(p.amount_krw)                                  AS revenue_krw,
       ROUND(SUM(p.amount_krw) / COUNT(DISTINCT p.user_id)) AS arppu_krw
FROM payments p
JOIN users u ON u.user_id = p.user_id
WHERE p.paid_at >= '2026-09-01' AND p.paid_at < '2026-10-01'
GROUP BY u.platform
ORDER BY arppu_krw DESC;

-- [B02] 8월 국가별 결제율 보여줘 · M12 = 결제 유저 수 / 같은 기간 활성 유저 수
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

-- [B03] 7월 가입자의 유입 채널별 D7 리텐션은? · M07 = 가입일 + 7일 '당일' 접속 비율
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

-- [B04] 9월 일별 평균 세션 시간 추이 보여줘 · M09 (분)
SELECT DATE(start_at)                                            AS dt,
       ROUND(AVG(TIMESTAMPDIFF(SECOND, start_at, end_at)) / 60, 1) AS avg_session_min
FROM sessions
WHERE start_at >= '2026-09-01' AND start_at < '2026-10-01'
GROUP BY DATE(start_at)
ORDER BY dt;

-- [B05] 전체 기간 상품 카테고리별 매출 비중은? · M10
SELECT pr.category,
       SUM(p.amount_krw)                                          AS revenue_krw,
       ROUND(100 * SUM(p.amount_krw) / SUM(SUM(p.amount_krw)) OVER (), 1) AS share_pct
FROM payments p
JOIN products pr ON pr.product_id = p.product_id
GROUP BY pr.category
ORDER BY revenue_krw DESC;

-- [B06] 9월 1일 기준 휴면 유저 수는? · M20
-- 기준일 이전에 접속한 적 있는 유저 중, 기준일 직전 14일(8/18 ~ 8/31) 동안 세션이 없는 유저
SELECT COUNT(*) AS dormant_users
FROM (
    SELECT user_id, MAX(start_at) AS last_start
    FROM sessions
    WHERE start_at < '2026-09-01'
    GROUP BY user_id
) t
WHERE last_start < '2026-09-01' - INTERVAL 14 DAY;

-- [C01] v1.3 패치 전후 2주 신규 가입자의 튜토리얼 완료율 비교해줘 · M15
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

-- [C02] 여름 이벤트 기간 DAU를 직전 2주와 비교해줘 · M01 (일평균 DAU)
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

-- [C03] 여름 이벤트 기간에 참여자와 비참여자의 ARPPU 차이는? · M14, M17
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

-- [C04] 추석 이벤트 기간 재화 상품 일평균 매출을 직전 2주와 비교해줘 · M10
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

-- [C05] 7월 가입자와 8월 가입자의 D1·D7 리텐션 비교해줘 · M06, M07
-- answer: d1_retention_pct, d7_retention_pct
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

-- [C06] 7월 가입자 중 여름 이벤트 참여자와 비참여자의 첫 결제 소요일 비교해줘 · M18, M17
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
