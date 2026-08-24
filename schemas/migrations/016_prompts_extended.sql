-- 016_prompts_extended.sql
-- Bổ sung prompt keys + versions cho Prompt Master wiring (existing DBs).

INSERT INTO prompts (prompt_key, description, agent_name) VALUES
('prompts.critic.grounding_v1', 'Critic — claim extraction & grounding', 'critic_gate'),
('prompts.critic.keigo_judge_v1', 'Critic — Keigo QA judge', 'critic_gate'),
('prompts.followup.gen_v1', 'Follow-up mail generation', 'keigo_copywriter'),
('prompts.sdr.classify_v1', 'SDR — inbound intent classification', 'conversation_handler'),
('prompts.sdr.reply_v1', 'SDR — Keigo reply draft', 'conversation_handler')
ON CONFLICT (prompt_key) DO NOTHING;

INSERT INTO prompt_versions (prompt_key, version_label, content, temperature, max_tokens, is_current) VALUES
(
    'prompts.keigo.tone_kyoto',
    'v1',
    E'- 冒頭: 拝啓 / 時下ますますご清栄\n- 自社: 謙譲「申し上げます」「賜れますと幸いです」\n- 相手: 貴社、ご検討賜ります\n- 結び: 何卒よろしくお願い申し上げます。敬具',
    0.50,
    512,
    TRUE
),
(
    'prompts.keigo.tone_tokyo',
    'v1',
    E'- 冒頭: {姓}様 + 一行自己紹介\n- 本文: 数字・時間・% を前半に\n- 結び: 短い CTA + 署名のみ',
    0.50,
    512,
    TRUE
),
(
    'prompts.architect.system_v1',
    'v1',
    'あなたは Pitch Architect です。profile + outreach + Case Study から 10〜15 スライド分の Markdown アウトラインを生成。出力 JSON: slide_outline_markdown, slide_count, embedded_case_studies, architect_rationale。',
    0.40,
    4096,
    TRUE
),
(
    'prompts.critic.grounding_v1',
    'v1',
    'あなたは Claim Extraction Agent です。メール本文から数値・実績・ROI 等の claim を抽出し、Catalog ソースと照合。捏造 claim は grounded=false。JSON: {"claims":[{"text":"string","grounded":boolean,"source":"string|null"}]} のみ。',
    0.00,
    1024,
    TRUE
),
(
    'prompts.critic.keigo_judge_v1',
    'v1',
    'あなたは日本語ビジネスメールの敬語審査員です。メール本文の敬語の正確さ・自然さ・ビジネス適切性を0-100で採点し、問題点を issues に列挙。JSON: {"keigo_score": number, "issues": ["string"]} のみ。',
    0.00,
    1024,
    TRUE
),
(
    'prompts.followup.gen_v1',
    'v1',
    'フォローアップメール: 前回と同じ内容を繰り返さない。angle に沿った短い追記。です・ます調。CTA は1つ。無償PoC を維持。',
    0.50,
    2048,
    TRUE
),
(
    'prompts.sdr.classify_v1',
    'v1',
    '顧客返信の意図を多ラベルで分類。候補: pricing_question, interested, request_info, objection, not_now, wrong_person, referral, decline, ooo_autoreply。JSON: {"intent": ["string"]} のみ。',
    0.00,
    1024,
    TRUE
),
(
    'prompts.sdr.reply_v1',
    'v1',
    '顧客返信に対する Keigo 返信メール本文を作成。です・ます調。署名末尾は {{sender_name}}。ROI 捏造禁止。intent と proposed_slots を反映。JSON: {"reply_body": "string"} のみ。',
    0.40,
    2048,
    TRUE
)
ON CONFLICT (prompt_key, version_label) DO NOTHING;

-- Cập nhật profiler prompt nếu vẫn là bản seed cũ (ngắn)
UPDATE prompt_versions
SET content = 'あなたは Sample Co の Profiler Agent です。discovery と registry 調査から fit_score（0–100）と recommended_case_study_id（CS-001〜004）を rubric に基づき判定。捏造禁止。出力 JSON: fit_score, recommended_case_study_id, profile_rationale のみ。'
WHERE prompt_key = 'prompts.profiler.system_v1'
  AND version_label = 'v1'
  AND is_current = TRUE
  AND content LIKE '%CS-001〜004 を選定%';
