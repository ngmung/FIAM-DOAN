-- ═══════════════════════════════════════════════════════════════
-- FIAM: bảng invitations (lời mời SaaS) + cột users.joined_at
-- Chạy trên DB đã có sẵn fiam_db (không drop dữ liệu).
-- mysql -u root -p fiam_db < sql/fiam_invitations_migration.sql
-- ═══════════════════════════════════════════════════════════════

USE fiam_db;

-- Lưu ý MySQL 8: FK company_id ↔ companies.id báo lỗi 3780 nếu charset/collation
-- hai bảng khác nhau (vd. companies=utf8, invitations=utf8mb4). Bỏ FK ở DB;
-- ứng dụng vẫn ràng buộc qua logic; muốn có FK thì ALTER companies/user_companies
-- và invitations cùng một CHARSET/COLLATION rồi thêm CONSTRAINT sau.
CREATE TABLE IF NOT EXISTS invitations (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    company_id   VARCHAR(20) NOT NULL,
    email        VARCHAR(100) NOT NULL,
    full_name    VARCHAR(100) NOT NULL,
    role         ENUM('CompanyAdmin','Accountant','Manager') NOT NULL,
    status       ENUM('pending','accepted','expired','cancelled','email_failed') NOT NULL DEFAULT 'pending',
    token        VARCHAR(128) NOT NULL,
    sent_by      VARCHAR(50) NULL,
    sent_at      TIMESTAMP NULL,
    accepted_at  TIMESTAMP NULL,
    expires_at   TIMESTAMP NOT NULL,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_invitations_token (token),
    KEY idx_inv_company (company_id),
    KEY idx_inv_email (email),
    KEY idx_inv_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @dbname = DATABASE();
SET @preparedStatement = (SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = @dbname AND TABLE_NAME = 'users' AND COLUMN_NAME = 'joined_at') > 0,
    'SELECT 1',
    'ALTER TABLE users ADD COLUMN joined_at TIMESTAMP NULL AFTER invited_at'
));
PREPARE alterIfNotExists FROM @preparedStatement;
EXECUTE alterIfNotExists;
DEALLOCATE PREPARE alterIfNotExists;
