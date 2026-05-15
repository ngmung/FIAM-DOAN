-- Bổ sung bảng login_sessions cho DB đã cài fiam_schema_FULL cũ (thiếu bảng).
-- Chạy: mysql -uroot -p... fiam_db < sql/fiam_login_sessions.sql
-- hoặc: Get-Content .\sql\fiam_login_sessions.sql -Raw | docker exec -i fiam_db mysql -uroot -p...

SET SQL_SAFE_UPDATES = 0;
USE fiam_db;

CREATE TABLE IF NOT EXISTS login_sessions (
    token       VARCHAR(64) NOT NULL PRIMARY KEY,
    user_id     INT NOT NULL,
    username    VARCHAR(50) NOT NULL,
    role        VARCHAR(50) NULL,
    company_id  VARCHAR(20) NULL,
    expires_at  DATETIME NOT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    INDEX idx_login_sessions_user (user_id),
    INDEX idx_login_sessions_expires (expires_at),
    CONSTRAINT fk_login_sessions_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

SELECT 'login_sessions OK' AS result;
