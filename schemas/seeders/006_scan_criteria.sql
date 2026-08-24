-- 006_scan_criteria.sql
-- Profile ICP mặc định `icp_default` — chép từ giá trị đang hardcode ở
-- tools/internal/prefilter.py (_EXCLUDE_NAME_KEYWORDS, _ICP_INDUSTRY_KEYWORDS) và
-- graph/nodes/profiler.py (firmographic 20–500, legacy KW). Seed để hành vi ngày đầu KHÔNG đổi.

INSERT INTO scan_criteria (criteria_key, name, description) VALUES
('icp_default', 'ICP mặc định (SME 製造/物流/老舗 DX)',
 'SME Nhật có nhu cầu tự động hóa; quét houjin theo 愛知/東京/岐阜.')
ON CONFLICT (criteria_key) DO NOTHING;

INSERT INTO scan_criteria_versions (criteria_key, version_label, config, is_current, created_by) VALUES
(
    'icp_default',
    'v1',
    CAST($json$
    {
      "discovery_source": "gbizinfo",
      "company_size":  { "employee_min": 20, "employee_max": 500, "weight": 1.0 },
      "founded":       { "year_min": null, "year_max": null, "prefer_legacy": true, "weight": 0.8 },
      "location":      { "prefectures": ["愛知県", "東京都", "岐阜県"], "cities": [], "weight": 1.0 },
      "domain": {
        "industries": ["製造", "工業", "製作", "金属", "機械", "物流", "運輸", "倉庫", "卸", "小売",
                       "商事", "商会", "食品", "建設", "印刷", "サービス",
                       "コンサル", "AI", "DX", "SaaS", "システム", "ソフト", "IT"],
        "exclude_industries": [],
        "exclude_name_keywords": ["病院", "クリニック", "医院", "学校", "大学", "学園", "宗教法人",
                                  "神社", "寺", "農業協同組合", "農協", "漁協", "生活協同組合", "生協",
                                  "公社", "財団法人", "社団法人", "市役所", "町役場", "役所", "独立行政法人"],
        "weight": 1.0
      },
      "painpoints": {
        "keywords": ["FAX", "ファックス", "Excel", "手入力", "紙", "伝票", "オンプレ", "在庫", "受発注", "見積"],
        "predict": true,
        "weight": 1.2
      }
    }
    $json$ AS jsonb),
    TRUE,
    'seed'
)
ON CONFLICT (criteria_key, version_label) DO NOTHING;
