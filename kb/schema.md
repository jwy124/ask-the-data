# 게임 DW 스키마 (합성 데이터)

- 게임: 「아르카디아 크로니클」 (가상의 모바일 수집형 RPG)
- 데이터 기간: **2026-07-01 ~ 2026-09-28 (90일)**, 유저 약 1만 명
  - 예외: 사전예약 가입자는 `users.signup_at`이 2026-06월 (접속·결제 기록은 모두 7/1 이후)
- 모든 시각은 KST, 금액은 원(KRW)
- 게임 설정·운영 타임라인·상품 목록 전체는 [docs/scenario.md](../docs/scenario.md) 참고

## 심어 둔 패턴 (요약 — 상세는 scenario.md)

| 시점 | 사건 | 데이터에 넣을 효과 |
|---|---|---|
| 2026-08-01 ~ 08-14 | 여름 이벤트 | DAU 약 +20%, 패키지 매출 증가 |
| 2026-08-20 | v1.3 패치 (튜토리얼 개편) | 신규 가입자 튜토리얼 완료율 약 52% → 64% |
| 2026-09-21 ~ 09-28 | 추석 이벤트 | 재화 상품 매출 증가 |
| 상시 | 유입 채널 차이 | organic > event > ads 순으로 D7 리텐션 높음 |
| 상시 | 사전예약 가입자 | 가입일과 첫 접속일이 다른 유저 존재 ('신규 유저' 정의 모호성) |

## 테이블

### users — 유저 정보
| 컬럼 | 타입 | 설명 |
|---|---|---|
| user_id | INT PK | 유저 ID |
| email | VARCHAR(100) | 이메일 **(민감 정보: 조회 차단·마스킹 대상)** |
| signup_at | DATETIME | 가입 시각 (사전예약 가입자는 첫 접속보다 이를 수 있음) |
| platform | ENUM('android','ios') | 가입 플랫폼 |
| country | CHAR(2) | 국가 코드 (KR, JP, US, TW) |
| channel | ENUM('organic','ads','event') | 유입 채널 |

### sessions — 접속 기록
| 컬럼 | 타입 | 설명 |
|---|---|---|
| session_id | BIGINT PK | 세션 ID |
| user_id | INT FK → users | 유저 ID |
| start_at | DATETIME | 접속 시작 |
| end_at | DATETIME | 접속 종료 |

### tutorial_steps — 튜토리얼 단계 완료 기록
| 컬럼 | 타입 | 설명 |
|---|---|---|
| user_id | INT FK → users | 유저 ID |
| step_no | TINYINT | 단계 번호 (1~5, **5단계 기록이 있으면 튜토리얼 완료**) |
| completed_at | DATETIME | 단계 완료 시각 |

### products — 상품
| 컬럼 | 타입 | 설명 |
|---|---|---|
| product_id | INT PK | 상품 ID |
| product_name | VARCHAR(50) | 상품명 |
| category | ENUM('package','currency','pass') | 패키지 / 재화 / 시즌 패스 |
| price_krw | INT | 정가 |

### payments — 결제
| 컬럼 | 타입 | 설명 |
|---|---|---|
| payment_id | BIGINT PK | 결제 ID |
| user_id | INT FK → users | 유저 ID |
| product_id | INT FK → products | 상품 ID |
| paid_at | DATETIME | 결제 시각 |
| amount_krw | INT | 실제 결제 금액 (이벤트 할인 반영) |

### events — 이벤트
| 컬럼 | 타입 | 설명 |
|---|---|---|
| event_id | INT PK | 이벤트 ID |
| event_name | VARCHAR(50) | 이벤트명 |
| start_date | DATE | 시작일 |
| end_date | DATE | 종료일 (포함) |

### event_participation — 이벤트 참여
| 컬럼 | 타입 | 설명 |
|---|---|---|
| user_id | INT FK → users | 유저 ID |
| event_id | INT FK → events | 이벤트 ID |
| joined_at | DATETIME | 최초 참여 시각 |
| reward_claimed | BOOLEAN | 보상 수령 여부 |

### patches — 패치 이력
| 컬럼 | 타입 | 설명 |
|---|---|---|
| patch_id | INT PK | 패치 ID |
| version | VARCHAR(10) | 버전 (예: v1.3) |
| release_date | DATE | 배포일 |
| summary | VARCHAR(200) | 주요 변경 내용 |

## 데이터에 없는 것 (미정의 지표 질문의 근거)
캐릭터 레벨, 길드, 광고비, 만족도 설문, 이탈 예측 점수는 **존재하지 않는다.** 이에 대한 질문에는 "정의된 지표/데이터가 없습니다"로 답해야 한다.
