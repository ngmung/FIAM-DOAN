-- ═══════════════════════════════════════════════════════════════
-- FIAM Migration v5: company_type (owner vs client)
-- Mục đích: Phân biệt workspace nội bộ (owner) và công ty khách
--           hàng (client) trong bảng companies.
-- ═══════════════════════════════════════════════════════════════

SET SQL_SAFE_UPDATES = 0;
USE fiam_db;

-- ── 1. Thêm cột company_type nếu chưa có ──────────────────────
DROP PROCEDURE IF EXISTS _add_col_if_not_exists;
DELIMITER //
CREATE PROCEDURE _add_col_if_not_exists(
    IN p_table VARCHAR(64),
    IN p_col   VARCHAR(64),
    IN p_def   VARCHAR(500)
)
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME   = p_table
          AND COLUMN_NAME  = p_col
    ) THEN
        SET @ddl = CONCAT('ALTER TABLE `', p_table, '` ADD COLUMN `', p_col, '` ', p_def);
        PREPARE stmt FROM @ddl;
        EXECUTE stmt;
        DEALLOCATE PREPARE stmt;
    END IF;
END //
DELIMITER ;

-- Thêm company_type với DEFAULT 'client' (an toàn với dữ liệu cũ)
CALL _add_col_if_not_exists(
    'companies',
    'company_type',
    "ENUM('owner','client') NOT NULL DEFAULT 'client'"
);

DROP PROCEDURE IF EXISTS _add_col_if_not_exists;

-- ── 2. Đánh dấu owner cho mỗi user ───────────────────────────
-- Logic: Với mỗi user_id có company, công ty đăng ký SỚM NHẤT
--        (created_at MIN) và không có owner_user_id khác là owner.
-- Điều kiện bổ sung: company phải do chính user_id đó đăng ký
--                   (owner_user_id = user_id hoặc là công ty đầu tiên).

-- 2a. Đặt tất cả về 'client' trước (reset sạch)
UPDATE companies SET company_type = 'client';

-- 2b. Set 'owner' cho công ty đầu tiên của mỗi user
--     (công ty có created_at nhỏ nhất trong nhóm cùng owner_user_id)
UPDATE companies c
INNER JOIN (
    SELECT owner_user_id, MIN(created_at) AS min_created
    FROM companies
    WHERE owner_user_id IS NOT NULL
    GROUP BY owner_user_id
) earliest ON c.owner_user_id = earliest.owner_user_id
           AND c.created_at   = earliest.min_created
SET c.company_type = 'owner';

-- 2c. Fallback: Nếu một user có company_type='client' nhưng không có
--     công ty nào là 'owner', lấy công ty có id nhỏ nhất làm owner.
--     (Xử lý trường hợp created_at bị trùng)
UPDATE companies c
INNER JOIN (
    SELECT MIN(id) AS min_id, owner_user_id
    FROM companies
    WHERE owner_user_id IS NOT NULL
      AND owner_user_id NOT IN (
          SELECT DISTINCT owner_user_id
          FROM companies
          WHERE company_type = 'owner'
            AND owner_user_id IS NOT NULL
      )
    GROUP BY owner_user_id
) no_owner ON c.id = no_owner.min_id
SET c.company_type = 'owner';

-- ── 3. Kiểm tra kết quả ───────────────────────────────────────
SELECT '=== PHÂN LOẠI CÔNG TY SAU MIGRATION ===' AS info;
SELECT
    id,
    name,
    company_type,
    owner_user_id,
    status,
    created_at
FROM companies
ORDER BY company_type DESC, owner_user_id, created_at;

SELECT
    company_type,
    COUNT(*) AS so_luong
FROM companies
GROUP BY company_type;

SELECT '✅ Migration v5 hoàn tất! company_type đã được phân loại.' AS result;
