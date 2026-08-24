/**
 * Ghép hậu tố phân biệt cho workflow trùng tên. Backend chỉ lưu `name_dedupe_date`
 * ("yyyymmdd", trung tính ngôn ngữ); hậu tố "(ngày update: …)"/"（更新日: …）" được
 * render ở đây theo locale người xem (đổi live khi bấm chuyển ngữ).
 */
type TFn = (key: string, vars?: Record<string, string | number>) => string;

/** "20260706" → "2026-07-06"; giá trị khác giữ nguyên. */
function fmtDate(d: string): string {
  return /^\d{8}$/.test(d) ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}` : d;
}

export function withUpdateSuffix(
  name: string,
  dedupeDate: string | null | undefined,
  t: TFn,
): string {
  if (!dedupeDate) return name;
  return `${name} ${t("common.updateSuffix", { date: fmtDate(dedupeDate) })}`;
}
