/**
 * Tên app hiển thị — override qua env NEXT_PUBLIC_APP_NAME (vd stack demo đặt tên
 * khác). Bỏ trống → mặc định "AI Revenue Squad". Next inline NEXT_PUBLIC_* lúc
 * build/start nên đổi cần rebuild frontend.
 */
export const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME?.trim() || "AI Revenue Squad";

/** Tổ chức (footer/tiêu đề tab). Chưa đưa vào env — proper noun cố định. */
export const APP_ORG = "Sample Co";
