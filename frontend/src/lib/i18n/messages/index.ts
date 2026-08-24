/**
 * Message registry. Each namespace lives in its own file exporting
 * `{ vi: {...}, ja: {...} }` with matching key shapes. Dictionaries per locale
 * are precomputed once at module load (messages are static).
 */
import type { Locale } from "../config";
import { LOCALES } from "../config";

import { common } from "./common";
import { auth } from "./auth";
import { dashboard } from "./dashboard";
import { companies } from "./companies";
import { companyDetail } from "./companyDetail";
import { console_ } from "./console";
import { workflow } from "./workflow";
import { workflowDetail } from "./workflowDetail";
import { approvals } from "./approvals";
import { approvalDetail } from "./approvalDetail";
import { activity } from "./activity";
import { audit } from "./audit";
import { usage } from "./usage";
import { knowledge } from "./knowledge";
import { caseStudies } from "./caseStudies";
import { scanCriteria } from "./scanCriteria";
import { ui } from "./ui";

/** namespace → { vi, ja } bundle. */
export const NAMESPACES = {
  common,
  auth,
  dashboard,
  companies,
  companyDetail,
  console: console_,
  workflow,
  workflowDetail,
  approvals,
  approvalDetail,
  activity,
  audit,
  usage,
  knowledge,
  caseStudies,
  scanCriteria,
  ui,
} as const;

export type Namespace = keyof typeof NAMESPACES;

type Dict = Record<string, unknown>;

function buildDict(locale: Locale): Dict {
  const out: Dict = {};
  for (const [ns, bundle] of Object.entries(NAMESPACES)) {
    out[ns] = (bundle as Record<Locale, unknown>)[locale];
  }
  return out;
}

/** Precomputed per-locale dictionaries: DICTS.vi.dashboard.title, … */
export const DICTS: Record<Locale, Dict> = Object.fromEntries(
  LOCALES.map((l) => [l, buildDict(l)]),
) as Record<Locale, Dict>;
