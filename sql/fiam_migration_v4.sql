-- ═══════════════════════════════════════════════════════════════
-- FIAM MIGRATION v3 → v4
-- Thêm chức năng: Email Invite User
-- ═══════════════════════════════════════════════════════════════
-- Chạy file này NGAY BÂY GIỜ trên database fiam_db hiện tại
-- (đã có schema v3 với companies.status = pending/active/inactive/rejected)
-- ═══════════════════════════════════════════════════════════════

SET SQL_SAFE_UPDATES = 0;
USE fiam_db;

-- ── 1. Thêm status 'invited' vào ENUM của users ──
ALTER TABLE users
    MODIFY COLUMN status ENUM('active','pending','inactive','invited') DEFAULT 'active';

-- ── 2. Cho phép password NULL (user mời chưa đặt pw) ──
ALTER TABLE users MODIFY COLUMN password VARCHAR(255) NULL;

-- ── 3. Procedure thêm cột an toàn ──
DROP PROCEDURE IF EXISTS add_col_if_not_exists;

DELIMITER //
CREATE PROCEDURE add_col_if_not_exists(
    IN p_table VARCHAR(64),
    IN p_col   VARCHAR(64),
    IN p_def   VARCHAR(500)
)
BEGIN
    IF NOT EXISTS (
        SELECT * FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = 'fiam_db'
          AND TABLE_NAME   = p_table
          AND COLUMN_NAME  = p_col
    ) THEN
        SET @s = CONCAT('ALTER TABLE ', p_table, ' ADD COLUMN ', p_col, ' ', p_def);
        PREPARE stmt FROM @s;
        EXECUTE stmt;
        DEALLOCATE PREPARE stmt;
    END IF;
END //
DELIMITER ;

-- ── 4. Thêm 4 cột invite cho users ──
CALL add_col_if_not_exists('users', 'invite_token',         'VARCHAR(100) NULL');
CALL add_col_if_not_exists('users', 'invite_token_expires', 'TIMESTAMP NULL');
CALL add_col_if_not_exists('users', 'invited_by',           'VARCHAR(50) NULL');
CALL add_col_if_not_exists('users', 'invited_at',           'TIMESTAMP NULL');

-- ── 5. Tạo INDEX cho tìm kiếm nhanh ──
DROP PROCEDURE IF EXISTS create_index_if_not_exists;

DELIMITER //
CREATE PROCEDURE create_index_if_not_exists(
    IN p_table VARCHAR(64),
    IN p_index VARCHAR(64),
    IN p_col   VARCHAR(64)
)
BEGIN
    IF NOT EXISTS (
        SELECT * FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = 'fiam_db'
          AND TABLE_NAME   = p_table
          AND INDEX_NAME   = p_index
    ) THEN
        SET @s = CONCAT('CREATE INDEX ', p_index, ' ON ', p_table, '(', p_col, ')');
        PREPARE stmt FROM @s;
        EXECUTE stmt;
        DEALLOCATE PREPARE stmt;
    END IF;
END //
DELIMITER ;

CALL create_index_if_not_exists('users', 'idx_invite_token', 'invite_token');

-- ── 6. Dọn dẹp procedure ──
DROP PROCEDURE IF EXISTS add_col_if_not_exists;
DROP PROCEDURE IF EXISTS create_index_if_not_exists;

-- ── 7. Kiểm tra ──
SELECT '=== BẢNG USERS SAU MIGRATION ===' AS info;
DESCRIBE users;

SELECT '✅ Migration v4 hoàn tất! Sẵn sàng cho chức năng Email Invite.' AS result;