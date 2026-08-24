-- 010_rls_optional.sql
-- OPTIONAL — enable when multi-tenant / multi-user is required
-- Default single-tenant: skip this migration

-- Example pattern (commented out):
--
-- ALTER TABLE workflows ENABLE ROW LEVEL SECURITY;
-- CREATE POLICY workflows_tenant ON workflows
--     USING (tenant_id = current_setting('app.tenant_id')::UUID);

SELECT 1 AS rls_placeholder;

COMMENT ON SCHEMA public IS 'RLS policies not enabled — single-tenant MVP';
