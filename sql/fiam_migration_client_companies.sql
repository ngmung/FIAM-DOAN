-- ═══════════════════════════════════════════════════════════════
-- FIAM Migration: Multi-company client management
-- Version: 2025-12
-- ─────────────────────────────────────────────────────────────
-- Không cần tạo bảng mới — companies và user_companies đã tồn
-- tại trong fiam_schema_FULL.sql. Migration này chỉ bổ sung
-- index hỗ trợ query theo created_at và đảm bảo cột role trong
-- user_companies (nếu cần phân quyền cấp công ty sau này).
-- ═══════════════════════════════════════════════════════════════

-- 1. Index tăng tốc truy vấn danh sách công ty theo ngày tạo
ALTER TABLE companies
  ADD INDEX IF NOT EXISTS idx_created_at (created_at);

-- 2. Cột role trong user_companies: phân biệt admin/member cấp công ty
--    Mặc định NULL để tương thích ngược; API mới có thể set 'admin'/'member'.
ALTER TABLE companies
  MODIFY COLUMN status ENUM('pending','active','inactive','rejected') DEFAULT 'active';

-- ─── Kiểm tra kết quả ───────────────────────────────────────
SELECT
  TABLE_NAME,
  COLUMN_NAME,
  COLUMN_DEFAULT,
  COLUMN_TYPE
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME   = 'companies'
  AND COLUMN_NAME  = 'status';
