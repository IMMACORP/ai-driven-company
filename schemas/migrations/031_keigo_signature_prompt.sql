-- 031_keigo_signature_prompt.sql
-- Chữ ký mail hết fix cứng trong code: chuyển vào Prompt Master `prompts.keigo.system_v1`
-- dưới section '## 署名'. Backend cắt section này khỏi system prompt (LLM không tự viết
-- chữ ký) rồi gắn khối đó vào cuối thân mail → sale sửa chữ ký ở màn Prompts.
--
-- Thêm section vào version HIỆN HÀNH bằng cách tạo version mới (giữ lịch sử prompt).
-- Idempotent: đã có '## 署名' → bỏ qua. DB mới (chưa seed) → không có gì để nâng cấp,
-- seeder 003_prompts.sql đã kèm sẵn section.

DO $$
DECLARE
    cur_content TEXT;
    cur_temp    NUMERIC(3, 2);
    cur_tokens  INTEGER;
    new_label   TEXT;
BEGIN
    SELECT content, temperature, max_tokens
      INTO cur_content, cur_temp, cur_tokens
      FROM prompt_versions
     WHERE prompt_key = 'prompts.keigo.system_v1' AND is_current;

    IF cur_content IS NULL OR position('## 署名' IN cur_content) > 0 THEN
        RETURN;
    END IF;

    SELECT 'v' || (count(*) + 1) INTO new_label
      FROM prompt_versions WHERE prompt_key = 'prompts.keigo.system_v1';

    UPDATE prompt_versions SET is_current = FALSE
     WHERE prompt_key = 'prompts.keigo.system_v1' AND is_current;

    INSERT INTO prompt_versions (
        prompt_key, version_label, content, temperature, max_tokens, is_current, created_by
    ) VALUES (
        'prompts.keigo.system_v1',
        new_label,
        cur_content || E'\n\n## 署名\n{{sender_name}}\nセール＆ マーケティング',
        COALESCE(cur_temp, 0.50),
        COALESCE(cur_tokens, 2048),
        TRUE,
        'migration_031'
    );
END $$;
