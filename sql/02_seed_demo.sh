#!/bin/bash
# Seed 3 tenant demo: PB2025, MK2025, SP2025
# Chỉ chạy khi FIAM_SEED_DEMO_TENANTS=true trong db.environment (docker-compose).
# Mặc định: false — không seed để tránh tenant demo tự xuất hiện lại sau rebuild.
set -e

if [ "${FIAM_SEED_DEMO_TENANTS:-false}" != "true" ]; then
    echo "[seed] FIAM_SEED_DEMO_TENANTS != true — bỏ qua 3 tenant demo."
    exit 0
fi

echo "[seed] FIAM_SEED_DEMO_TENANTS=true — đang seed 3 tenant demo..."

mysql -u root -p"${MYSQL_ROOT_PASSWORD}" "${MYSQL_DATABASE:-fiam_db}" <<'ENDSQL'

-- 2. 3 công ty demo
INSERT IGNORE INTO companies (id, name, tax, city, industry, customers, status) VALUES
('PB2025', 'CÔNG TY TNHH VẬT LIỆU XÂY DỰNG PHƯƠNG BẮC', '2301165009', 'Bắc Ninh', 'Vật liệu xây dựng', 203, 'active'),
('MK2025', 'CÔNG TY TNHH MINH KHUÊ',                     '0101234567', 'Hà Nội',   'Thương mại',        150, 'active'),
('SP2025', 'CÔNG TY TNHH SV PAN',                         '0309876543', 'TP.HCM',  'Sản xuất',          180, 'active');

-- 3. Admin + Kế toán + Quản lý cho 3 công ty
INSERT IGNORE INTO users (username, password, full_name, email, role, initials, status) VALUES
('admin_pb',  'Admin@123', 'Nguyễn Văn Admin PB',  'admin_pb@fiam.vn',  'CompanyAdmin', 'AP', 'active'),
('ketoan_pb', 'Kt@123456', 'Trần Thị Kế Toán PB',  'ketoan_pb@fiam.vn', 'Accountant',   'KP', 'active'),
('quanly_pb', 'Ql@123456', 'Lê Văn Quản Lý PB',    'quanly_pb@fiam.vn', 'Manager',      'QP', 'active'),
('admin_mk',  'Admin@123', 'Nguyễn Văn Admin MK',  'admin_mk@fiam.vn',  'CompanyAdmin', 'AM', 'active'),
('ketoan_mk', 'Kt@123456', 'Trần Thị Kế Toán MK',  'ketoan_mk@fiam.vn', 'Accountant',   'KM', 'active'),
('quanly_mk', 'Ql@123456', 'Lê Văn Quản Lý MK',    'quanly_mk@fiam.vn', 'Manager',      'QM', 'active'),
('admin_sp',  'Admin@123', 'Nguyễn Văn Admin SP',  'admin_sp@fiam.vn',  'CompanyAdmin', 'AS', 'active'),
('ketoan_sp', 'Kt@123456', 'Trần Thị Kế Toán SP',  'ketoan_sp@fiam.vn', 'Accountant',   'KS', 'active'),
('quanly_sp', 'Ql@123456', 'Lê Văn Quản Lý SP',    'quanly_sp@fiam.vn', 'Manager',      'QS', 'active');

-- 4. Gán user vào công ty
INSERT IGNORE INTO user_companies (user_id, company_id)
SELECT u.id, 'PB2025' FROM users u WHERE u.username IN ('admin_pb', 'ketoan_pb', 'quanly_pb');
INSERT IGNORE INTO user_companies (user_id, company_id)
SELECT u.id, 'MK2025' FROM users u WHERE u.username IN ('admin_mk', 'ketoan_mk', 'quanly_mk');
INSERT IGNORE INTO user_companies (user_id, company_id)
SELECT u.id, 'SP2025' FROM users u WHERE u.username IN ('admin_sp', 'ketoan_sp', 'quanly_sp');

ENDSQL

echo "[seed] 3 tenant demo đã được seed (PB2025, MK2025, SP2025)."
