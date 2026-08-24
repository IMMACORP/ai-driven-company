"use client";

import { useEffect, useRef, useState } from "react";
import { nodeLabel } from "@/lib/status";
import { useI18n } from "@/lib/i18n";
import type { Locale } from "@/lib/i18n";
import { Dialog, Button, IconSearch } from "@/components/ui";
import { cn } from "@/lib/cn";

interface GraphHistory {
  current_node?: string;
  is_interrupted?: boolean;
  nodes?: { node: string; status: string; completed_at?: string }[];
}

type Edge = { to: string; label?: string };
type GNode = { node: string; edges: Edge[] };

const END = "__END__";

/**
 * Toàn bộ Main Outbound Graph v2.6 ([design-docs/agents/05-agent-graph-flow.md]).
 * Vẽ đủ mọi node + nhánh (kể cả chưa đi) bằng mermaid; highlight node & edge đã chạy.
 * Router (route_after_*) là conditional edge trong code → gộp vào edge node nguồn.
 * Nhãn tránh ký tự `<`/`>` (mermaid parser dễ vỡ).
 */
const GRAPH: GNode[] = [
  { node: "ingest_lead", edges: [{ to: "senses_structurer", label: "batchItem" }, { to: "profiler", label: "manualSeed" }] },
  { node: "senses_structurer", edges: [{ to: "profiler", label: "hotWarm" }, { to: "cold_pool", label: "cold" }, { to: END, label: "duplicate" }] },
  { node: "profiler", edges: [{ to: "keigo_copywriter", label: "fitGte60" }, { to: "nurture_pool", label: "fit4059" }, { to: "archive", label: "fit039" }] },
  { node: "keigo_copywriter", edges: [{ to: "critic_gate" }] },
  { node: "critic_gate", edges: [{ to: "compliance_guard", label: "passAuto" }, { to: "hitl_mail_gate", label: "needsApproval" }, { to: "keigo_copywriter", label: "blockRevise" }, { to: "human_escalation", label: "revisionGte3" }] },
  { node: "hitl_mail_gate", edges: [{ to: "compliance_guard", label: "approveEdit" }, { to: "keigo_copywriter", label: "rejectRevise" }, { to: "human_escalation", label: "rejectGte3" }, { to: "hitl_mail_gate", label: "waitInterrupt" }] },
  { node: "compliance_guard", edges: [{ to: "outbound_sender", label: "clear" }, { to: "human_escalation", label: "suppressed" }] },
  { node: "outbound_sender", edges: [{ to: "wait_response" }] },
  { node: "wait_response", edges: [{ to: "conversation_handler", label: "reply" }, { to: "followup_scheduler", label: "noReply" }, { to: END, label: "touchTimeout" }] },
  { node: "followup_scheduler", edges: [{ to: "keigo_copywriter", label: "nextTouch" }] },
  { node: "conversation_handler", edges: [{ to: "pitch_architect", label: "interested" }, { to: "hitl_mail_gate", label: "replyNeedsApproval" }, { to: "archive", label: "decline" }] },
  { node: "pitch_architect", edges: [{ to: "hitl_proposal_gate" }] },
  { node: "hitl_proposal_gate", edges: [{ to: "notify_closer", label: "approved" }, { to: "pitch_architect", label: "rejected" }, { to: "hitl_proposal_gate", label: "waitInterrupt" }] },
  { node: "notify_closer", edges: [{ to: END, label: "genbaHuman" }] },
  { node: "cold_pool", edges: [{ to: END }] },
  { node: "nurture_pool", edges: [{ to: END }] },
  { node: "archive", edges: [{ to: END }] },
  { node: "human_escalation", edges: [{ to: END }] },
];

const esc = (s: string) => s.replace(/"/g, "'");

type Colors = Record<string, string>;
type TFn = (key: string, vars?: Record<string, string | number>) => string;

function buildMermaid(hist: GraphHistory, c: Colors, locale: Locale, t: TFn): string {
  const seq = (hist.nodes ?? []).map((n) => n.node);
  const executed = new Set(seq);
  const current = hist.current_node;
  const paused = !!hist.is_interrupted;
  const last = seq[seq.length - 1];
  const takenPairs = new Set<string>();
  for (let i = 0; i < seq.length - 1; i++) takenPairs.add(`${seq[i]}>${seq[i + 1]}`);

  const L: string[] = ["flowchart TD"];
  L.push(`  START([START])`);
  for (const n of GRAPH) L.push(`  ${n.node}["${esc(nodeLabel(n.node, locale))}"]`);
  L.push(`  ENDN([END])`);

  const takenIdx: number[] = [];
  let idx = 0;
  let endReached = false;
  const pushEdge = (from: string, toId: string, taken: boolean, label?: string) => {
    L.push(label ? `  ${from} -->|"${esc(label)}"| ${toId}` : `  ${from} --> ${toId}`);
    if (taken) takenIdx.push(idx);
    idx++;
  };

  pushEdge("START", "ingest_lead", executed.has("ingest_lead"));
  for (const n of GRAPH) {
    for (const e of n.edges) {
      const toId = e.to === END ? "ENDN" : e.to;
      const taken =
        e.to === END ? !paused && n.node === last && executed.has(n.node) : takenPairs.has(`${n.node}>${e.to}`);
      if (e.to === END && taken) endReached = true;
      pushEdge(n.node, toId, taken, e.label ? t(`workflowDetail.edge.${e.label}`) : undefined);
    }
  }

  const groups: Record<string, string[]> = { done: [], cur: [], paused: [], idle: [] };
  const clsOf = (node: string) =>
    node === current ? (paused ? "paused" : "cur") : executed.has(node) ? "done" : "idle";
  for (const n of GRAPH) groups[clsOf(n.node)].push(n.node);
  groups[executed.has("ingest_lead") ? "done" : "idle"].push("START");
  groups[endReached ? "done" : "idle"].push("ENDN");

  L.push(`  classDef done fill:${c.primarySoft},stroke:${c.primary},color:${c.primary},stroke-width:1.5px;`);
  L.push(`  classDef cur fill:${c.primarySoft},stroke:${c.primary},color:${c.primary},stroke-width:3px;`);
  L.push(`  classDef paused fill:${c.infoSoft},stroke:${c.info},color:${c.info},stroke-width:2.5px;`);
  L.push(`  classDef idle fill:${c.surface},stroke:${c.border},color:${c.subtle},stroke-dasharray:4 3;`);
  for (const [k, arr] of Object.entries(groups)) if (arr.length) L.push(`  class ${arr.join(",")} ${k};`);
  // NOTE: linkStyle KHÔNG được kết thúc bằng giá trị hex (#xxxxxx) — mermaid parser
  // vỡ khi hex đứng ngay trước ';'. Kết thúc bằng stroke-width (px) là an toàn.
  if (takenIdx.length) L.push(`  linkStyle ${takenIdx.join(",")} stroke:${c.primary},stroke-width:2.5px;`);

  return L.join("\n");
}

let _uid = 0;

const ZOOM_MIN = 0.5;
const ZOOM_MAX = 3;
const ZOOM_STEP = 0.25;

/**
 * Render mermaid + zoom. Tái dùng cho cả graph inline (không zoom) lẫn trong popup
 * (có toolbar zoom). Zoom = set width SVG theo hệ số; container cuộn để xem phần tràn.
 */
function GraphCanvas({
  hist,
  showZoom = false,
  fit = false,
  headerAction,
  containerClassName,
}: {
  hist: GraphHistory;
  showZoom?: boolean;
  /** Co graph vừa khung (cả rộng lẫn cao) để hiện TOÀN CẢNH, bỏ qua zoom tay. */
  fit?: boolean;
  headerAction?: React.ReactNode;
  containerClassName?: string;
}) {
  const { t, locale } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState(false);
  const [themeTick, setThemeTick] = useState(0);
  const [zoom, setZoom] = useState(1);
  // Kích thước gốc (px) của SVG theo viewBox — nền để nhân hệ số. zoomRef để render
  // effect áp zoom hiện tại mà không phụ thuộc `zoom` (tránh re-render mermaid).
  const baseWidthRef = useRef(0);
  const baseHeightRef = useRef(0);
  const zoomRef = useRef(1);

  // Đặt lại kích thước SVG: fit → co vừa khung (min tỉ lệ rộng/cao); zoom → nhân hệ số.
  const layout = () => {
    const cont = ref.current;
    const svgEl = cont?.querySelector("svg") as SVGSVGElement | null;
    const baseW = baseWidthRef.current;
    if (!cont || !svgEl || !baseW) return;
    let scale = zoomRef.current;
    if (fit) {
      const availW = cont.clientWidth || baseW;
      const availH = cont.clientHeight || baseHeightRef.current || baseW;
      const s = Math.min(availW / baseW, availH / (baseHeightRef.current || baseW));
      scale = Number.isFinite(s) && s > 0 ? s : 1;
    }
    svgEl.style.width = `${baseW * scale}px`;
    svgEl.style.maxWidth = "none";
    svgEl.style.height = "auto";
  };

  // Áp lại kích thước khi đổi zoom (không re-render mermaid).
  useEffect(() => {
    zoomRef.current = zoom;
    layout();
  }, [zoom]);

  // fit: refit khi khung đổi kích thước (resize cửa sổ, toggle sidebar…).
  useEffect(() => {
    if (!fit || !ref.current) return;
    const ro = new ResizeObserver(() => layout());
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, [fit]);

  // Re-render khi đổi light/dark để màu classDef khớp theme.
  useEffect(() => {
    const obs = new MutationObserver(() => setThemeTick((t) => t + 1));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);

  useEffect(() => {
    if (!hist?.nodes?.length) return;
    let cancelled = false;
    (async () => {
      try {
        const mermaid = (await import("mermaid")).default;
        const cs = getComputedStyle(document.documentElement);
        const v = (name: string, fb: string) => cs.getPropertyValue(name).trim() || fb;
        const colors: Colors = {
          primary: v("--primary", "#4f46e5"),
          primarySoft: v("--primary-soft", "#eef0fe"),
          info: v("--info", "#2563eb"),
          infoSoft: v("--info-soft", "#e8f0fe"),
          border: v("--border", "#e6e8ec"),
          surface: v("--surface", "#ffffff"),
          subtle: v("--subtle", "#8a929e"),
        };
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "loose",
          theme: "base",
          themeVariables: {
            fontSize: "12px",
            lineColor: colors.border,
            edgeLabelBackground: colors.surface,
            tertiaryTextColor: colors.subtle,
          },
          flowchart: { htmlLabels: false, curve: "basis", nodeSpacing: 26, rankSpacing: 32, padding: 6 },
        });
        const src = buildMermaid(hist, colors, locale, t);
        const { svg } = await mermaid.render(`mmd-gf-${_uid++}`, src);
        if (!cancelled && ref.current) {
          ref.current.innerHTML = svg;
          setErr(false);
          // Ghi lại kích thước gốc từ viewBox rồi layout (mermaid vừa thay innerHTML
          // nên style width bị reset).
          const svgEl = ref.current.querySelector("svg") as SVGSVGElement | null;
          if (svgEl) {
            const vb = svgEl.viewBox?.baseVal;
            baseWidthRef.current = vb?.width || svgEl.getBoundingClientRect().width;
            baseHeightRef.current = vb?.height || svgEl.getBoundingClientRect().height;
            layout();
          }
        }
      } catch {
        if (!cancelled) setErr(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [hist, themeTick, locale, t]);

  const clamp = (z: number) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(z * 100) / 100));
  const zbtn =
    "inline-flex h-7 w-7 items-center justify-center rounded-md border border-border bg-surface text-sm text-muted transition-colors hover:bg-surface-2 hover:text-fg disabled:opacity-40";

  return (
    <div>
      <div className="flex items-center justify-between gap-2">
        <Legend />
        <div className="flex shrink-0 items-center gap-1">
          {showZoom && (
            <>
              <button
                type="button"
                onClick={() => setZoom((z) => clamp(z - ZOOM_STEP))}
                disabled={zoom <= ZOOM_MIN}
                aria-label={t("workflowDetail.graph.zoomOut")}
                title={t("workflowDetail.graph.zoomOut")}
                className={zbtn}
              >
                −
              </button>
              <button
                type="button"
                onClick={() => setZoom(1)}
                aria-label={t("workflowDetail.graph.zoomReset")}
                title={t("workflowDetail.graph.zoomReset")}
                className="min-w-[3rem] rounded-md border border-border bg-surface px-2 py-1 text-center text-xs tabular-nums text-muted transition-colors hover:bg-surface-2 hover:text-fg"
              >
                {Math.round(zoom * 100)}%
              </button>
              <button
                type="button"
                onClick={() => setZoom((z) => clamp(z + ZOOM_STEP))}
                disabled={zoom >= ZOOM_MAX}
                aria-label={t("workflowDetail.graph.zoomIn")}
                title={t("workflowDetail.graph.zoomIn")}
                className={zbtn}
              >
                +
              </button>
            </>
          )}
          {headerAction}
        </div>
      </div>
      <div
        ref={ref}
        className={cn("mt-2 [&_svg]:mx-auto [&_svg]:h-auto [&_svg]:max-w-none", containerClassName)}
      />
      {err && <p className="mt-2 text-xs text-danger">{t("workflowDetail.graph.renderError")}</p>}
    </div>
  );
}

export function GraphFlow({ hist }: { hist: GraphHistory | null }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);

  if (!hist?.nodes?.length) {
    return <p className="text-sm text-muted">{t("workflowDetail.graph.noHistory")}</p>;
  }

  const expandBtn = (
    <button
      type="button"
      onClick={() => setOpen(true)}
      aria-label={t("workflowDetail.graph.expand")}
      title={t("workflowDetail.graph.expand")}
      className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-2.5 py-1 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-fg"
    >
      <IconSearch size={13} /> {t("workflowDetail.graph.expand")}
    </button>
  );

  return (
    <>
      {/* Inline: fit TOÀN CẢNH trong khung cao cố định + nút mở popup để đọc chi tiết */}
      <GraphCanvas
        hist={hist}
        fit
        headerAction={expandBtn}
        containerClassName="h-[360px] overflow-hidden"
      />

      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={t("workflowDetail.graph.popupTitle")}
        className="!max-w-[95vw]"
        footer={
          <Button variant="ghost" onClick={() => setOpen(false)}>
            {t("common.action.close")}
          </Button>
        }
      >
        {/* Popup: graph lớn + toolbar zoom. Chỉ mount khi mở → render mermaid on-demand */}
        <GraphCanvas hist={hist} showZoom containerClassName="max-h-[78vh] overflow-auto" />
      </Dialog>
    </>
  );
}

function Legend() {
  const { t } = useI18n();
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-subtle">
      <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-primary" /> {t("workflowDetail.graph.legendExecuted")}</span>
      <span className="flex items-center gap-1"><span className="h-2 w-2 animate-ping rounded-full bg-info" /> {t("workflowDetail.graph.legendPaused")}</span>
      <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full border border-dashed border-border" /> {t("workflowDetail.graph.legendIdle")}</span>
      <span className="flex items-center gap-1"><span className="text-primary">──</span> {t("workflowDetail.graph.legendTakenEdge")}</span>
    </div>
  );
}
