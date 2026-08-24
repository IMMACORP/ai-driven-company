-- 033_backfill_company_website.sql
-- Trang chủ tìm được khi điều tra CHÍNH LÀ website công ty, nhưng trước đây nó chỉ nằm
-- trong enrichment.homepage_url → cột `website` rỗng và màn chi tiết hiện "—".
-- Từ nay investigation_service ghi thẳng vào `website`; migration này vá dữ liệu cũ.
UPDATE companies
SET website = enrichment->>'homepage_url'
WHERE COALESCE(website, '') = ''
  AND COALESCE(enrichment->>'homepage_url', '') <> '';
