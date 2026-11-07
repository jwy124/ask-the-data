-- 게임 DW 스키마 (kb/schema.md와 동일하게 유지할 것)
-- load.py가 대상 DB를 새로 만든 뒤 이 파일을 실행한다.

CREATE TABLE users (
    user_id    INT PRIMARY KEY,
    email      VARCHAR(100) NOT NULL,
    signup_at  DATETIME NOT NULL,
    platform   ENUM('android', 'ios') NOT NULL,
    country    CHAR(2) NOT NULL,
    channel    ENUM('organic', 'ads', 'event') NOT NULL,
    INDEX idx_users_signup (signup_at)
);

CREATE TABLE sessions (
    session_id BIGINT PRIMARY KEY,
    user_id    INT NOT NULL,
    start_at   DATETIME NOT NULL,
    end_at     DATETIME NOT NULL,
    INDEX idx_sessions_start (start_at),
    INDEX idx_sessions_user_start (user_id, start_at),
    FOREIGN KEY (user_id) REFERENCES users (user_id)
);

CREATE TABLE tutorial_steps (
    user_id      INT NOT NULL,
    step_no      TINYINT NOT NULL,
    completed_at DATETIME NOT NULL,
    PRIMARY KEY (user_id, step_no),
    FOREIGN KEY (user_id) REFERENCES users (user_id)
);

CREATE TABLE products (
    product_id   INT PRIMARY KEY,
    product_name VARCHAR(50) NOT NULL,
    category     ENUM('package', 'currency', 'pass') NOT NULL,
    price_krw    INT NOT NULL
);

CREATE TABLE payments (
    payment_id BIGINT PRIMARY KEY,
    user_id    INT NOT NULL,
    product_id INT NOT NULL,
    paid_at    DATETIME NOT NULL,
    amount_krw INT NOT NULL,
    INDEX idx_payments_paid (paid_at),
    INDEX idx_payments_user_paid (user_id, paid_at),
    FOREIGN KEY (user_id) REFERENCES users (user_id),
    FOREIGN KEY (product_id) REFERENCES products (product_id)
);

CREATE TABLE events (
    event_id   INT PRIMARY KEY,
    event_name VARCHAR(50) NOT NULL,
    start_date DATE NOT NULL,
    end_date   DATE NOT NULL
);

CREATE TABLE event_participation (
    user_id        INT NOT NULL,
    event_id       INT NOT NULL,
    joined_at      DATETIME NOT NULL,
    reward_claimed BOOLEAN NOT NULL,
    PRIMARY KEY (user_id, event_id),
    FOREIGN KEY (user_id) REFERENCES users (user_id),
    FOREIGN KEY (event_id) REFERENCES events (event_id)
);

CREATE TABLE patches (
    patch_id     INT PRIMARY KEY,
    version      VARCHAR(10) NOT NULL,
    release_date DATE NOT NULL,
    summary      VARCHAR(200) NOT NULL
);
