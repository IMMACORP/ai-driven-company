"use client";

import { useEffect, useState } from "react";
import { subscribeInFlight } from "@/lib/api-client";
import { useI18n } from "@/lib/i18n";
import { Spinner } from "./Feedback";

/**
 * Overlay toàn màn hình hiển thị spinner khi có request API (mutation) đang chờ.
 * Điều khiển bởi bộ đếm in-flight trong api-client — page không cần tự quản lý.
 *
 * - SHOW_DELAY: chờ một chút trước khi hiện để tránh nháy với call cực nhanh.
 * - MIN_VISIBLE: khi đã hiện thì giữ tối thiểu khoảng này để mắt kịp thấy,
 *   kể cả khi mutation trả về ngay lập tức.
 */
const SHOW_DELAY = 80;
const MIN_VISIBLE = 500;

export function LoadingOverlay() {
  const { t } = useI18n();
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    let showTimer: ReturnType<typeof setTimeout> | null = null;
    let hideTimer: ReturnType<typeof setTimeout> | null = null;
    let shown = false;
    let shownAt = 0;

    const clearShow = () => {
      if (showTimer) {
        clearTimeout(showTimer);
        showTimer = null;
      }
    };
    const clearHide = () => {
      if (hideTimer) {
        clearTimeout(hideTimer);
        hideTimer = null;
      }
    };

    const unsubscribe = subscribeInFlight((count) => {
      if (count > 0) {
        clearHide();
        if (!shown && !showTimer) {
          showTimer = setTimeout(() => {
            showTimer = null;
            shown = true;
            shownAt = performance.now();
            setVisible(true);
          }, SHOW_DELAY);
        }
      } else {
        clearShow();
        if (shown && !hideTimer) {
          const wait = Math.max(0, MIN_VISIBLE - (performance.now() - shownAt));
          hideTimer = setTimeout(() => {
            hideTimer = null;
            shown = false;
            setVisible(false);
          }, wait);
        }
      }
    });

    return () => {
      clearShow();
      clearHide();
      unsubscribe();
    };
  }, []);

  if (!visible) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={t("common.state.processing")}
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/20 backdrop-blur-[1px]"
    >
      <div className="flex flex-col items-center gap-3 rounded-2xl border border-border-strong bg-surface px-8 py-6 shadow-lg">
        <Spinner size={32} className="text-primary" />
        <p className="text-sm font-medium text-fg">{t("common.state.processing")}</p>
      </div>
    </div>
  );
}
