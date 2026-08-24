-- 020_users.sql
-- Tài khoản đăng nhập (login nội bộ). Mật khẩu hash PBKDF2 (app/core/security.py),
-- KHÔNG lưu plaintext. Account demo seed ở schemas/seeders/004_users.sql.

CREATE TABLE IF NOT EXISTS users (
    user_id       UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,                    -- pbkdf2_sha256$iters$salt_hex$hash_hex
    display_name  TEXT,
    role          TEXT NOT NULL DEFAULT 'sales_agent',
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- set_updated_at() đã tạo ở 003_workflows.sql
CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE PROCEDURE set_updated_at();
