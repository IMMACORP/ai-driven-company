# MCP Server — `japan-corp-api`

Placeholder skeleton (M0.1). Server thật build ở **Milestone 2**:
`lookup_corporate_registry` (gBizINFO free), `search_houjin_directory`,
`find_company_homepage`, `dedupe_leads` ([agents/04-agent-tools-mcp.md],
[agents/11-lead-sources.md]).

- Runtime: FastMCP (stdio), spawn từ backend qua `MCP_JAPAN_CORP_COMMAND`.
- Nguồn FREE P1: houjin.info + gBizINFO + Google CSE fallback.
