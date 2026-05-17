-- ═══════════════════════════════════════════════════════════════
-- FIAM DATABASE — SCHEMA HOÀN CHỈNH
-- Version: 4.0 (Multi-tenant + Company Registration + Email Invite)
-- Last Updated: 2026-04
-- ═══════════════════════════════════════════════════════════════
-- Cài đặt database từ ĐẦU cho dự án FIAM.
-- Chạy file này 1 lần duy nhất để tạo mới toàn bộ database.
-- 
-- Luồng đăng ký:
--   1. User đăng ký → role=NULL, status='active'
--   2. User tạo hồ sơ công ty → company.status='pending'
--   3. SuperAdmin duyệt → user thành CompanyAdmin
--   4. CompanyAdmin mời Kế toán/Quản lý qua email
-- ═══════════════════════════════════════════════════════════════

SET SQL_SAFE_UPDATES = 0;

-- ── 1. TẠO DATABASE ────────────────────────────────────────────
CREATE DATABASE IF NOT EXISTS fiam_db
    DEFAULT CHARACTER SET utf8mb4
    DEFAULT COLLATE utf8mb4_unicode_ci;

USE fiam_db;


-- ═══════════════════════════════════════════════════════════════
-- BẢNG: users
-- ═══════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS users (
    id                   INT AUTO_INCREMENT PRIMARY KEY,
    username             VARCHAR(50) UNIQUE NOT NULL,
    password             VARCHAR(255) NULL,                -- NULL nếu chưa đặt pw (user được mời qua email)
    full_name            VARCHAR(100) NOT NULL,
    email                VARCHAR(100) UNIQUE NOT NULL,
    phone                VARCHAR(20) NULL,
    role                 ENUM('SuperAdmin','CompanyAdmin','Accountant','Manager') NULL,
    initials             VARCHAR(5) NULL,
    status               ENUM('active','pending','inactive','invited') DEFAULT 'active',
    
    -- Email invite
    invite_token         VARCHAR(100) NULL,
    invite_token_expires TIMESTAMP NULL,
    invited_by           VARCHAR(50) NULL,
    invited_at           TIMESTAMP NULL,
    joined_at            TIMESTAMP NULL,
    
    created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    INDEX idx_username (username),
    INDEX idx_email (email),
    INDEX idx_invite_token (invite_token),
    INDEX idx_status (status)
);


-- ═══════════════════════════════════════════════════════════════
-- BẢNG: companies
-- ═══════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS companies (
    id               VARCHAR(20) PRIMARY KEY,
    name             VARCHAR(200) NOT NULL,
    tax              VARCHAR(20),
    city             VARCHAR(100),
    address          TEXT NULL,
    phone            VARCHAR(20) NULL,
    email            VARCHAR(100) NULL,
    industry         VARCHAR(100),
    customers        INT DEFAULT 0,
    status           ENUM('pending','active','inactive','rejected') DEFAULT 'pending',
    owner_user_id    INT NULL,
    rejected_reason  TEXT NULL,
    approved_by      VARCHAR(50) NULL,
    approved_at      TIMESTAMP NULL,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    INDEX idx_status (status),
    INDEX idx_owner (owner_user_id)
);


-- ═══════════════════════════════════════════════════════════════
-- BẢNG: user_companies (many-to-many)
-- ═══════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS user_companies (
    user_id     INT NOT NULL,
    company_id  VARCHAR(20) NOT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (user_id, company_id),
    FOREIGN KEY (user_id)    REFERENCES users(id)     ON DELETE CASCADE,
    FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE CASCADE
);


-- ═══════════════════════════════════════════════════════════════
-- BẢNG: audit_log
-- ═══════════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS audit_log (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    username   VARCHAR(50),
    action     VARCHAR(100),
    detail     TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    INDEX idx_username (username),
    INDEX idx_action (action),
    INDEX idx_created (created_at)
);


-- ═══════════════════════════════════════════════════════════════
-- BẢNG: login_sessions (JWT-like token server-side; API / Streamlit)
-- ═══════════════════════════════════════════════════════════════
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


-- ═══════════════════════════════════════════════════════════════
-- DỮ LIỆU MẪU
-- ═══════════════════════════════════════════════════════════════

-- ── 1. SuperAdmin gốc ──
INSERT IGNORE INTO users (username, password, full_name, email, role, initials, status) VALUES
('superadmin', 'Super@123', 'Super Administrator', 'superadmin@fiam.vn', 'SuperAdmin', 'SA', 'active');

-- ── 2. 3 công ty demo ──
INSERT IGNORE INTO companies (id, name, tax, city, industry, customers, status) VALUES
('PB2025', 'CÔNG TY TNHH VẬT LIỆU XÂY DỰNG PHƯƠNG BẮC', '2301165009', 'Bắc Ninh',  'Vật liệu xây dựng', 203, 'active'),
('MK2025', 'CÔNG TY TNHH MINH KHUÊ',                     '0101234567', 'Hà Nội',    'Thương mại',        150, 'active'),
('SP2025', 'CÔNG TY TNHH SV PAN',                         '0309876543', 'TP.HCM',   'Sản xuất',          180, 'active');

-- ── 3. Admin + Kế toán + Quản lý cho 3 công ty ──
INSERT IGNORE INTO users (username, password, full_name, email, role, initials, status) VALUES
-- Phương Bắc
('admin_pb',  'Admin@123', 'Nguyễn Văn Admin PB',   'admin_pb@fiam.vn',  'CompanyAdmin', 'AP', 'active'),
('ketoan_pb', 'Kt@123456', 'Trần Thị Kế Toán PB',   'ketoan_pb@fiam.vn', 'Accountant',   'KP', 'active'),
('quanly_pb', 'Ql@123456', 'Lê Văn Quản Lý PB',     'quanly_pb@fiam.vn', 'Manager',      'QP', 'active'),
-- Minh Khuê
('admin_mk',  'Admin@123', 'Nguyễn Văn Admin MK',   'admin_mk@fiam.vn',  'CompanyAdmin', 'AM', 'active'),
('ketoan_mk', 'Kt@123456', 'Trần Thị Kế Toán MK',   'ketoan_mk@fiam.vn', 'Accountant',   'KM', 'active'),
('quanly_mk', 'Ql@123456', 'Lê Văn Quản Lý MK',     'quanly_mk@fiam.vn', 'Manager',      'QM', 'active'),
-- SV Pan
('admin_sp',  'Admin@123', 'Nguyễn Văn Admin SP',   'admin_sp@fiam.vn',  'CompanyAdmin', 'AS', 'active'),
('ketoan_sp', 'Kt@123456', 'Trần Thị Kế Toán SP',   'ketoan_sp@fiam.vn', 'Accountant',   'KS', 'active'),
('quanly_sp', 'Ql@123456', 'Lê Văn Quản Lý SP',     'quanly_sp@fiam.vn', 'Manager',      'QS', 'active');

-- ── 4. Gán user vào công ty ──
INSERT IGNORE INTO user_companies (user_id, company_id)
SELECT u.id, 'PB2025' FROM users u WHERE u.username IN ('admin_pb', 'ketoan_pb', 'quanly_pb');
INSERT IGNORE INTO user_companies (user_id, company_id)
SELECT u.id, 'MK2025' FROM users u WHERE u.username IN ('admin_mk', 'ketoan_mk', 'quanly_mk');
INSERT IGNORE INTO user_companies (user_id, company_id)
SELECT u.id, 'SP2025' FROM users u WHERE u.username IN ('admin_sp', 'ketoan_sp', 'quanly_sp');


-- ═══════════════════════════════════════════════════════════════
-- KIỂM TRA
-- ═══════════════════════════════════════════════════════════════
SELECT '✅ Database fiam_db đã cài đặt hoàn tất!' AS msg;
SELECT COUNT(*) AS total_users     FROM users;
SELECT COUNT(*) AS total_companies FROM companies;
SELECT COUNT(*) AS total_mappings  FROM user_companies;

SELECT role, COUNT(*) AS cnt FROM users GROUP BY role;
SELECT status, COUNT(*) AS cnt FROM users GROUP BY status;


-- ═══════════════════════════════════════════════════════════════
-- TÀI KHOẢN MẪU ĐỂ ĐĂNG NHẬP
-- ═══════════════════════════════════════════════════════════════
-- | Username    | Password   | Role         | Công ty        |
-- |-------------|------------|--------------|----------------|
-- | superadmin  | Super@123  | SuperAdmin   | (tất cả)       |
-- | admin_pb    | Admin@123  | CompanyAdmin | Phương Bắc     |
-- | ketoan_pb   | Kt@123456  | Accountant   | Phương Bắc     |
-- | quanly_pb   | Ql@123456  | Manager      | Phương Bắc     |
-- | admin_mk    | Admin@123  | CompanyAdmin | Minh Khuê      |
-- | ketoan_mk   | Kt@123456  | Accountant   | Minh Khuê      |
-- | quanly_mk   | Ql@123456  | Manager      | Minh Khuê      |
-- | admin_sp    | Admin@123  | CompanyAdmin | SV Pan         |
-- | ketoan_sp   | Kt@123456  | Accountant   | SV Pan         |
-- | quanly_sp   | Ql@123456  | Manager      | SV Pan         |