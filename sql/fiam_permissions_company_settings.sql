-- FIAM: ma trận quyền theo user + cấu hình mở rộng công ty (JSON text)
-- Chạy trên MySQL sau các migration trước.

SET @dbname = DATABASE();

-- ── user_fiam_permissions: ghi đè so với mặc định theo role ─────────────
CREATE TABLE IF NOT EXISTS user_fiam_permissions (
    company_id      VARCHAR(20) NOT NULL,
    user_id         INT NOT NULL,
    permission_key  VARCHAR(64) NOT NULL,
    allowed         TINYINT(1) NOT NULL DEFAULT 1,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (company_id, user_id, permission_key),
    CONSTRAINT fk_ufp_company FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE CASCADE,
    CONSTRAINT fk_ufp_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ── companies.extra_settings: JSON string (prefs UI / AI) ───────────────
SET @preparedStatement = (
    SELECT IF(
        (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
         WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = 'companies' AND COLUMN_NAME = 'extra_settings') > 0,
        'SELECT 1',
        'ALTER TABLE companies ADD COLUMN extra_settings TEXT NULL COMMENT ''JSON: fiscalYear, currency, AI prefs'''
    )
);
PREPARE alterIfNotExists FROM @preparedStatement;
EXECUTE alterIfNotExists;
DEALLOCATE PREPARE alterIfNotExists;
