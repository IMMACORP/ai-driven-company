-- 030_companies_contact_email.sql
-- Email liên hệ của công ty thành cột hạng nhất (trước đây chỉ nằm trong enrichment JSONB
-- → list company/approve không hiện được cột email và không lọc nhanh "có email" được).
-- Nguồn ghi: agent điều tra (investigation_service), discovery của workflow, sửa tay (PATCH).

ALTER TABLE companies
    ADD COLUMN IF NOT EXISTS contact_email TEXT;

-- Backfill từ enrichment: contact_email → email đầu tiên trong emails[].
UPDATE companies
   SET contact_email = NULLIF(TRIM(COALESCE(enrichment->>'contact_email', enrichment->'emails'->>0)), '')
 WHERE contact_email IS NULL
   AND enrichment IS NOT NULL;

-- Lọc nhanh "có email / chưa có email" ở màn list.
CREATE INDEX IF NOT EXISTS idx_companies_has_email
    ON companies ((contact_email IS NOT NULL));
