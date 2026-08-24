-- 005_users.sql — account đăng nhập demo.
-- Username: sale-agents  ·  Password: sample@123
-- Hash PBKDF2-SHA256 (200k iters) sinh bởi app/core/security.hash_password.
-- Đổi mật khẩu: chạy `uv run python scripts/seed_admin_user.py` (sinh salt mới).

INSERT INTO users (username, password_hash, display_name, role)
VALUES (
    'sale-agents',
    'pbkdf2_sha256$200000$33907b23de73f59cd6f8d6570c684ee4$01c80cc79265595057fd36752ea9011ddf6399570d2a7e9311b7860127ba45d6',
    'Sales Agent',
    'sales_agent'
)
ON CONFLICT (username) DO UPDATE SET
    password_hash = EXCLUDED.password_hash,
    display_name  = EXCLUDED.display_name,
    role          = EXCLUDED.role,
    is_active     = TRUE;
