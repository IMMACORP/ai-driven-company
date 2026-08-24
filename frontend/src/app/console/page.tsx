"use client";

import { useEffect, useRef, useState, type ChangeEvent } from "react";
import Link from "next/link";
import {
  assistantChat,
  assistantConfirm,
  getJob,
  getRuntimeSettings,
  setRuntimeSettings,
  startExcelImport,
  startSensesScan,
  stopScan,
  uploadExcelFile,
  excelTemplateUrl,
  type ProposedAction,
} from "@/lib/api-client";
import {
  PageHeader,
  Card,
  Badge,
  Checkbox,
  IconBolt,
  IconArrowRight,
  IconPlus,
  IconUsers,
  IconCheck,
  IconSpinner,
} from "@/components/ui";
import { cn } from "@/lib/cn";
import { useI18n } from "@/lib/i18n";
import { withUpdateSuffix } from "@/lib/displayName";

interface Msg {
  id: string;
  role: "user" | "agent";
  text: string;
  action?: ProposedAction | null;
  result?: Record<string, any> | null;
  confirmed?: boolean;
  /** Panel tương tác đặc biệt (không phải bong bóng chat thường). */
  panel?: "import" | "scan";
}

/** Số công ty scan mặc định gợi ý ở Console (backend chặn 1..200). */
const SCAN_LIMIT_DEFAULT = 10;
const SCAN_LIMIT_MAX = 200;

let _seq = 0;
const nextId = () => `m${++_seq}-${Date.now()}`;

const STORAGE_KEY = "agent-console-thread";

export default function ConsolePage() {
  const { t, locale } = useI18n();

  const CHIPS: { label: string; prompt: string; send: boolean; action?: "import" | "scan" }[] = [
    { label: t("console.chips.createLead"), prompt: t("console.chipPrompts.createLead"), send: false },
    // Scan chạy trực tiếp theo bộ tiêu chí (location/tham số từ profile) — không qua prompt hardcode.
    { label: t("console.chips.runScan"), prompt: "", send: false, action: "scan" },
    { label: t("console.chips.importExcel"), prompt: "", send: false, action: "import" },
    { label: t("console.chips.dispatchFollowup"), prompt: t("console.chipPrompts.dispatchFollowup"), send: true },
    { label: t("console.chips.askStatus"), prompt: t("console.chipPrompts.askStatus"), send: true },
  ];

  const INTRO: Msg = {
    id: "intro",
    role: "agent",
    text: t("console.intro"),
  };

  // Khởi tạo = INTRO ở cả server & client lần render đầu (tránh hydration mismatch);
  // nạp lại lịch sử từ sessionStorage sau khi mount (giữ thread khi đổi route / reload tab).
  const [msgs, setMsgs] = useState<Msg[]>([INTRO]);
  const [loaded, setLoaded] = useState(false);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [adaptiveThinking, setAdaptiveThinking] = useState(true);
  const [savingThinking, setSavingThinking] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    getRuntimeSettings()
      .then((s) => setAdaptiveThinking(s.adaptive_thinking))
      .catch(() => {});
  }, []);

  useEffect(() => {
    try {
      const saved = sessionStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as Msg[];
        if (Array.isArray(parsed) && parsed.length) {
          setMsgs(parsed);
          // Sau reload / điều hướng lại: tiếp tục poll job chưa kết thúc để trạng thái
          // vẫn cập nhật (running → cancelled/completed) thay vì đứng yên.
          const TERMINAL = new Set(["completed", "failed", "cancelled"]);
          for (const x of parsed) {
            const r = x.result;
            if (r?.kind === "job" && r.job_id && !TERMINAL.has(r.status)) {
              void pollJob(x.id, r.job_id, { kind: "job", job_type: r.job_type, job_id: r.job_id });
            }
          }
        }
      }
    } catch {
      /* ignore corrupt storage */
    }
    setLoaded(true);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (loaded) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(msgs));
  }, [msgs, loaded]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [msgs, busy]);

  async function toggleThinking(checked: boolean) {
    setSavingThinking(true);
    try {
      const r = await setRuntimeSettings({ adaptive_thinking: checked });
      setAdaptiveThinking(r.adaptive_thinking);
    } finally {
      setSavingThinking(false);
    }
  }

  async function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    const history = msgs
      .filter((m) => m.id !== "intro")
      .map((m) => ({ role: m.role === "agent" ? "assistant" : "user", content: m.text }));
    setMsgs((m) => [...m, { id: nextId(), role: "user", text: trimmed }]);
    setInput("");
    setBusy(true);
    try {
      const res = await assistantChat({ message: trimmed, history, locale });
      setMsgs((m) => [
        ...m,
        {
          id: nextId(),
          role: "agent",
          text: res.reply,
          action: res.proposed_action,
          result: res.tool_result,
        },
      ]);
    } catch (e) {
      setMsgs((m) => [...m, { id: nextId(), role: "agent", text: t("console.error", { message: (e as Error).message }) }]);
    } finally {
      setBusy(false);
    }
  }

  function clearThread() {
    setMsgs([INTRO]);
    try {
      sessionStorage.removeItem(STORAGE_KEY);
    } catch {
      /* ignore */
    }
  }

  /** Mở panel import Excel tương tác (tải mẫu / upload / chạy demo). */
  function openImportPanel() {
    setMsgs((m) =>
      m[m.length - 1]?.panel === "import"
        ? m
        : [...m, { id: nextId(), role: "agent", text: t("console.importPanel.intro"), panel: "import" }],
    );
  }

  /** Mở panel scan (nhập số công ty muốn quét lần này). */
  function openScanPanel() {
    setMsgs((m) =>
      m[m.length - 1]?.panel === "scan"
        ? m
        : [...m, { id: nextId(), role: "agent", text: t("console.scanPanel.intro"), panel: "scan" }],
    );
  }

  /** Chạy Senses scan theo bộ tiêu chí (location/tham số lấy từ profile mặc định). */
  async function startScan(limit: number) {
    setBusy(true);
    const resultId = nextId();
    try {
      const res = await startSensesScan(null, limit);
      const base = { kind: "job", job_type: "senses_scan", job_id: res.job_id };
      setMsgs((m) => [
        ...m,
        { id: resultId, role: "agent", text: t("console.jobStarted"), result: { ...base, status: res.status } },
      ]);
      void pollJob(resultId, res.job_id, base);
    } catch (e) {
      setMsgs((m) => [...m, { id: nextId(), role: "agent", text: t("console.executeError", { message: (e as Error).message }) }]);
    } finally {
      setBusy(false);
    }
  }

  /** Dừng scan đang chạy — đánh dấu 'đang dừng', poll sẽ cập nhật 'đã dừng'. */
  async function stopScanJob(jobId: string) {
    try {
      await stopScan(jobId);
      setMsgs((m) =>
        m.map((x) => (x.result?.job_id === jobId ? { ...x, result: { ...x.result, stopping: true } } : x)),
      );
    } catch (e) {
      setMsgs((m) => [...m, { id: nextId(), role: "agent", text: t("console.executeError", { message: (e as Error).message }) }]);
    }
  }

  /** Khởi chạy job import Excel (file người dùng upload hoặc file mặc định = demo). */
  async function startImport(filePath: string | null) {
    setBusy(true);
    const resultId = nextId();
    try {
      const res = await startExcelImport(filePath);
      const base = { kind: "job", job_type: "excel_import", job_id: res.job_id };
      setMsgs((m) => [
        ...m,
        { id: resultId, role: "agent", text: t("console.jobStarted"), result: { ...base, status: res.status } },
      ]);
      void pollJob(resultId, res.job_id, base);
    } catch (e) {
      setMsgs((m) => [...m, { id: nextId(), role: "agent", text: t("console.executeError", { message: (e as Error).message }) }]);
    } finally {
      setBusy(false);
    }
  }

  async function confirm(msgId: string, action: ProposedAction) {
    setBusy(true);
    try {
      const res = await assistantConfirm(action);
      const job = res.tool_result?.kind === "job" ? res.tool_result : null;
      const resultId = nextId();
      setMsgs((m) =>
        m.map((x) => (x.id === msgId ? { ...x, confirmed: true } : x)).concat({
          id: resultId,
          role: "agent",
          // Job chạy nền → chưa xong; chỉ hành động đồng bộ mới "thực thi xong".
          text: job ? t("console.jobStarted") : t("console.executed"),
          result: res.tool_result,
        }),
      );
      if (job?.job_id) void pollJob(resultId, job.job_id, res.tool_result);
    } catch (e) {
      setMsgs((m) => [...m, { id: nextId(), role: "agent", text: t("console.executeError", { message: (e as Error).message }) }]);
    } finally {
      setBusy(false);
    }
  }

  /** Poll job nền tới khi completed/failed, cập nhật message tại chỗ. */
  async function pollJob(msgId: string, jobId: string, base: Record<string, any>) {
    const TERMINAL = new Set(["completed", "failed", "cancelled"]);
    for (let i = 0; i < 160; i++) {
      await new Promise((r) => setTimeout(r, 3000));
      let job;
      try {
        job = await getJob(jobId, { silent: true });
      } catch {
        continue; // lỗi tạm thời → thử lại
      }
      const done = TERMINAL.has(job.status);
      setMsgs((m) =>
        m.map((x) => {
          if (x.id !== msgId) return x;
          const isStopping = x.result?.stopping && !done; // đã bấm Dừng, chờ job chốt
          const text =
            job.status === "failed"
              ? t("console.jobFailed")
              : job.status === "cancelled"
                ? t("console.jobCancelled")
                : job.status === "completed"
                  ? t("console.jobCompleted")
                  : isStopping
                    ? t("console.jobStopping")
                    : t("console.jobRunning");
          // Giữ cờ `stopping` (đã bấm Dừng) qua các lần poll cho tới khi job chốt 'cancelled'.
          return { ...x, text, result: { ...x.result, ...base, ...job } };
        }),
      );
      if (done) break;
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={t("console.title")}
        description={t("console.description")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="primary" dot pulse>P1</Badge>
            <button
              onClick={clearThread}
              disabled={busy || msgs.length <= 1}
              className="rounded-lg border border-border bg-surface px-2.5 py-1 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-fg disabled:opacity-40"
            >
              {t("console.clearThread")}
            </button>
          </div>
        }
      />

      <Card className="flex h-[64vh] flex-col overflow-hidden">
        {/* Thread */}
        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4 sm:px-5">
          {msgs.map((m) => (
            <Message
              key={m.id}
              m={m}
              onConfirm={confirm}
              onImport={startImport}
              onScan={startScan}
              onStop={stopScanJob}
              busy={busy}
            />
          ))}
          {busy && (
            <div className="flex items-center gap-2 text-xs text-subtle">
              <span className="h-1.5 w-1.5 animate-ping rounded-full bg-primary" /> {t("console.processing")}
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Composer */}
        <div className="border-t border-border bg-surface px-4 py-3 sm:px-5">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            {CHIPS.map((c) => (
              <button
                key={c.label}
                onClick={() => {
                  if (c.action === "import") openImportPanel();
                  else if (c.action === "scan") openScanPanel();
                  else if (c.send) send(c.prompt);
                  else {
                    setInput(c.prompt);
                    inputRef.current?.focus();
                  }
                }}
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1.5 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-fg disabled:opacity-50"
              >
                <IconPlus size={13} /> {c.label}
              </button>
            ))}
            <Checkbox
              label={t("console.adaptiveThinking")}
              checked={adaptiveThinking}
              disabled={savingThinking || busy}
              onChange={(e) => toggleThinking(e.target.checked)}
              title={t("console.adaptiveThinkingHint")}
              className="shrink-0"
            />
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
            className="flex items-center gap-2 rounded-lg border border-border bg-bg px-3 py-1.5"
          >
            <input
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={t("console.inputPlaceholder")}
              className="flex-1 bg-transparent py-1.5 text-sm text-fg outline-none placeholder:text-subtle"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              aria-label={t("console.send")}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-primary-fg transition-opacity disabled:opacity-40"
            >
              <IconArrowRight size={16} />
            </button>
          </form>
        </div>
      </Card>
    </div>
  );
}

function Message({
  m,
  onConfirm,
  onImport,
  onScan,
  onStop,
  busy,
}: {
  m: Msg;
  onConfirm: (id: string, a: ProposedAction) => void;
  onImport: (filePath: string | null) => void;
  onScan: (limit: number) => void;
  onStop: (jobId: string) => void;
  busy: boolean;
}) {
  const { t } = useI18n();
  const isUser = m.role === "user";
  return (
    <div className={cn("flex gap-2.5", isUser && "flex-row-reverse")}>
      <span
        className={cn(
          "mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-medium",
          isUser ? "bg-surface-2 text-muted" : "bg-primary-soft text-primary",
        )}
      >
        {isUser ? t("console.you") : <IconBolt size={15} />}
      </span>
      <div className={cn("min-w-0 max-w-[88%]", isUser && "text-right")}>
        <div
          className={cn(
            "inline-block rounded-lg px-3 py-2 text-sm leading-relaxed",
            isUser ? "bg-surface-2 text-fg" : "text-fg",
          )}
        >
          {m.text}
        </div>
        {m.action && !m.confirmed && <ConfirmCard action={m.action} onConfirm={() => onConfirm(m.id, m.action!)} busy={busy} />}
        {m.action && m.confirmed && (
          <div className="mt-1 text-xs text-subtle">{t("console.confirmed")}</div>
        )}
        {m.panel === "import" && <ImportExcelPanel onImport={onImport} busy={busy} />}
        {m.panel === "scan" && <ScanPanel onScan={onScan} busy={busy} />}
        {m.result && <ResultCard result={m.result} onStop={onStop} />}
      </div>
    </div>
  );
}

function ConfirmCard({ action, onConfirm, busy }: { action: ProposedAction; onConfirm: () => void; busy: boolean }) {
  const { t } = useI18n();
  return (
    <div className="mt-2 rounded-lg border border-warning/40 bg-warning-soft px-3 py-2.5 text-left">
      <div className="flex items-center gap-1.5 text-xs font-medium text-warning-fg">
        {t("console.confirmAction")} · <code className="rounded bg-warning/10 px-1">{action.tool}</code>
      </div>
      <div className="mt-1 text-[13px] text-fg">{action.summary || action.tool}</div>
      {Object.keys(action.args ?? {}).length > 0 && (
        <pre className="mt-1.5 overflow-x-auto rounded bg-bg/60 px-2 py-1.5 text-[11px] text-muted">
          {JSON.stringify(action.args, null, 2)}
        </pre>
      )}
      <button
        onClick={onConfirm}
        disabled={busy}
        className="mt-2 inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-fg disabled:opacity-50"
      >
        {t("console.execute")} <IconArrowRight size={14} />
      </button>
    </div>
  );
}

/** Panel scan: nhập số công ty muốn quét lần này rồi chạy (crawl → điều tra). */
function ScanPanel({ onScan, busy }: { onScan: (limit: number) => void; busy: boolean }) {
  const { t } = useI18n();
  const [value, setValue] = useState(String(SCAN_LIMIT_DEFAULT));
  const [started, setStarted] = useState(false);

  const limit = Number(value);
  const valid = Number.isInteger(limit) && limit >= 1 && limit <= SCAN_LIMIT_MAX;
  const disabled = busy || started || !valid;

  return (
    <div className="mt-2 rounded-lg border border-border bg-surface px-3.5 py-3 text-left">
      <div className="text-[13px] font-medium text-fg">{t("console.scanPanel.title")}</div>
      <div className="mt-1 text-xs text-muted">{t("console.scanPanel.limitLabel", { max: SCAN_LIMIT_MAX })}</div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (disabled) return;
          setStarted(true);
          onScan(limit);
        }}
        className="mt-1.5 flex flex-wrap items-center gap-2"
      >
        <input
          type="number"
          min={1}
          max={SCAN_LIMIT_MAX}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          disabled={busy || started}
          className="w-24 rounded-md border border-border bg-bg px-2.5 py-1.5 text-xs text-fg outline-none focus:border-primary disabled:opacity-40"
        />
        <button
          type="submit"
          disabled={disabled}
          className="inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-fg transition-opacity disabled:opacity-40"
        >
          {t("console.scanPanel.run")} <IconArrowRight size={14} />
        </button>
      </form>
      <div className="mt-2 text-[11px] text-subtle">{t("console.scanPanel.hint")}</div>
    </div>
  );
}

function ImportExcelPanel({ onImport, busy }: { onImport: (filePath: string | null) => void; busy: boolean }) {
  const { t } = useI18n();
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [uploaded, setUploaded] = useState<{ file_path: string; filename: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [started, setStarted] = useState<null | "file" | "demo">(null);

  async function onPick(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // cho phép chọn lại cùng file
    if (!file) return;
    setError(null);
    setUploading(true);
    try {
      const res = await uploadExcelFile(file);
      setUploaded({ file_path: res.file_path, filename: res.filename });
    } catch (err) {
      setUploaded(null);
      setError(t("console.importPanel.uploadError", { message: (err as Error).message }));
    } finally {
      setUploading(false);
    }
  }

  const disabled = busy || uploading || started !== null;

  return (
    <div className="mt-2 rounded-lg border border-border bg-surface px-3.5 py-3 text-left">
      <div className="text-[13px] font-medium text-fg">{t("console.importPanel.title")}</div>

      {/* Bước 1 — tải file mẫu */}
      <div className="mt-3 text-xs text-muted">{t("console.importPanel.step1")}</div>
      <a
        href={excelTemplateUrl}
        download
        className="mt-1.5 inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-fg transition-colors hover:bg-surface-2"
      >
        <IconArrowRight size={13} className="rotate-90" /> {t("console.importPanel.downloadTemplate")}
      </a>

      {/* Bước 2 — upload file đã điền */}
      <div className="mt-3 text-xs text-muted">{t("console.importPanel.step2")}</div>
      <input ref={fileRef} type="file" accept=".xlsx,.xlsm,.xls" onChange={onPick} className="hidden" />
      <div className="mt-1.5 flex flex-wrap items-center gap-2">
        <button
          onClick={() => fileRef.current?.click()}
          disabled={disabled}
          className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-fg transition-colors hover:bg-surface-2 disabled:opacity-40"
        >
          {uploading ? <IconSpinner size={13} /> : <IconPlus size={13} />}{" "}
          {uploaded ? t("console.importPanel.changeFile") : t("console.importPanel.chooseFile")}
        </button>
        {uploaded && (
          <span className="inline-flex items-center gap-1 text-xs text-success">
            <IconCheck size={13} /> {t("console.importPanel.uploaded", { name: uploaded.filename })}
          </span>
        )}
      </div>
      {error && <div className="mt-1.5 text-xs text-danger">{error}</div>}

      <button
        onClick={() => {
          setStarted("file");
          onImport(uploaded!.file_path);
        }}
        disabled={disabled || !uploaded}
        className="mt-2.5 inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-fg transition-opacity disabled:opacity-40"
      >
        {t("console.importPanel.runImport")} <IconArrowRight size={14} />
      </button>

      {/* Option demo — dùng file mặc định */}
      <div className="mt-3 flex items-center gap-2 text-[11px] uppercase tracking-wide text-subtle">
        <span className="h-px flex-1 bg-border" /> {t("console.importPanel.demoDivider")} <span className="h-px flex-1 bg-border" />
      </div>
      <button
        onClick={() => {
          setStarted("demo");
          onImport(null);
        }}
        disabled={disabled}
        title={t("console.importPanel.demoHint")}
        className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-fg disabled:opacity-40"
      >
        <IconBolt size={13} /> {t("console.importPanel.runDemo")}
      </button>
    </div>
  );
}

function ResultCard({ result, onStop }: { result: Record<string, any>; onStop?: (jobId: string) => void }) {
  const { t } = useI18n();
  const kind = result.kind;
  if (kind === "workflows") {
    return (
      <div className="mt-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-left">
        <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted">
          <IconUsers size={14} /> {t("console.result.companies", { count: result.total })}
        </div>
        <ul className="space-y-1">
          {(result.data ?? []).map((w: any) => (
            <li key={w.workflow_id}>
              <Link
                href={`/workflow?id=${w.workflow_id}`}
                className="flex items-center justify-between gap-2 rounded-md px-2 py-1.5 text-[13px] hover:bg-surface-2"
              >
                <span className="truncate text-fg">{withUpdateSuffix(w.company_name, w.name_dedupe_date, t)}</span>
                <span className="shrink-0 text-xs text-subtle">
                  {w.fit_score ?? "—"} · {w.pipeline_status}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  if (kind === "workflow_created") {
    return (
      <ResultLink
        title={withUpdateSuffix(result.company_name, result.name_dedupe_date, t)}
        sub={`${result.pipeline_status}${result.fit_score != null ? ` · fit ${result.fit_score}` : ""}`}
        href={`/workflow?id=${result.workflow_id}`}
      />
    );
  }
  if (kind === "job") {
    const status = result.status as string | undefined;
    const running = !status || status === "pending" || status === "running" || status === "accepted";
    const failed = status === "failed";
    const cancelled = status === "cancelled";
    const stopping = running && !!result.stopping; // đã bấm Dừng, chờ job chốt 'cancelled'
    const tone = failed ? "danger" : cancelled ? "neutral" : running ? "warning" : "success";
    const label = failed
      ? t("console.job.failed")
      : cancelled
        ? t("console.job.cancelled")
        : stopping
          ? t("console.job.stopping")
          : running
            ? t("console.job.running")
            : t("console.job.completed");
    const isScan = result.job_type === "senses_scan";
    const hasCounts = !isScan && (result.leads_found != null || result.workflows_spawned != null);
    // Chỉ scan (senses_scan) mới dừng được; ẩn nút khi đã đang dừng (tránh hiện cả 2 trạng thái).
    const canStop = running && !stopping && onStop && isScan && result.job_id;
    return (
      <div className="mt-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-left text-[13px] text-muted">
        <div className="flex items-center gap-1.5">
          {t("console.job.label")} <span className="font-medium text-fg">{result.job_type}</span>
          <Badge tone={tone} dot pulse={running}>
            {label}
          </Badge>
          {canStop && (
            <button
              onClick={() => onStop!(result.job_id)}
              className="ml-auto inline-flex items-center gap-1 rounded-md border border-danger/40 px-2 py-0.5 text-[11px] font-medium text-danger transition-colors hover:bg-danger/10"
            >
              {t("console.job.stop")}
            </button>
          )}
        </div>
        <div className="mt-0.5 text-xs text-subtle">job_id: {result.job_id}</div>
        {hasCounts && (
          <div className="mt-1 text-xs text-muted">
            {t("console.job.leads")}: <span className="text-fg">{result.leads_found ?? 0}</span> · {t("console.job.workflows")}:{" "}
            <span className="text-fg">{result.workflows_spawned ?? 0}</span>
          </div>
        )}
        {isScan && <ScanFlow result={result} running={running} />}
        {result.error_message && <div className="mt-1 text-xs text-danger">{result.error_message}</div>}
      </div>
    );
  }
  if (kind === "followups") {
    // Bất đồng bộ: BE xử lý nền → chỉ biết số tới hạn, hiển thị "đang gửi N".
    return (
      <div className="mt-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-left text-[13px] text-muted">
        {result.background
          ? t("console.followups.processing", { count: result.due_found })
          : (
            <>
              {t("console.followups.sentPrefix")} <span className="font-medium text-fg">{result.dispatched}</span> {t("console.followups.sentSuffix")}
              <span className="text-subtle"> {t("console.followups.due", { count: result.due_found })}</span>
            </>
          )}
      </div>
    );
  }
  return null;
}

/** Flow của scan leads: crawl → investigate → create workflow → hitl.
 *
 * Scan chỉ chạy 2 bước đầu (tìm + tạo company, rồi điều tra web). Tạo workflow và HITL
 * phê duyệt là bước sau, người dùng tự khởi động ở trang Công ty → hiện mờ "chưa thực hiện".
 */
function ScanFlow({ result, running }: { result: Record<string, any>; running: boolean }) {
  const { t } = useI18n();
  // stage: crawl → investigate → done. Job cũ (trước migration) không có stage → coi như crawl.
  const stage = (result.stage as string | null) ?? "crawl";
  const reached = stage === "done" ? 2 : stage === "investigate" ? 1 : 0;

  const state = (idx: number): "done" | "running" | "pending" =>
    idx < reached ? "done" : idx === reached && running ? "running" : "pending";

  const steps = [
    { label: t("console.flow.crawl"), count: t("console.flow.companies", { count: result.companies_created ?? 0 }), state: state(0) },
    { label: t("console.flow.investigate"), count: t("console.flow.investigated", { count: result.companies_investigated ?? 0 }), state: state(1) },
    { label: t("console.flow.createWorkflow"), count: t("console.flow.notStarted"), state: "todo" as const },
    { label: t("console.flow.hitl"), count: t("console.flow.notStarted"), state: "todo" as const },
  ];

  return (
    <div className="mt-2 space-y-1 border-t border-border pt-2">
      {steps.map((s, i) => (
        <div key={i} className="flex items-center gap-2 text-xs">
          <span
            className={cn(
              "inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border",
              s.state === "done" && "border-success/40 bg-success/10 text-success",
              s.state === "running" && "border-warning/40 bg-warning/10 text-warning",
              (s.state === "pending" || s.state === "todo") && "border-border text-subtle",
            )}
          >
            {s.state === "done" ? (
              <IconCheck size={10} />
            ) : s.state === "running" ? (
              <IconSpinner size={10} />
            ) : (
              <span className="text-[9px]">{i + 1}</span>
            )}
          </span>
          <span className={cn("truncate", s.state === "todo" ? "text-subtle" : "text-fg")}>{s.label}</span>
          <span className="ml-auto shrink-0 text-subtle">{s.count}</span>
        </div>
      ))}
      <div className="pt-0.5 text-[11px] text-subtle">
        {t("console.flow.manualHint")}{" "}
        <Link href="/companies" className="text-primary hover:underline">
          {t("console.flow.openCompanies")}
        </Link>
      </div>
    </div>
  );
}

function ResultLink({ title, sub, href }: { title: string; sub: string; href: string }) {
  return (
    <Link
      href={href}
      className="mt-2 flex items-center justify-between gap-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-left hover:bg-surface-2"
    >
      <div className="min-w-0">
        <div className="truncate text-[13px] font-medium text-fg">{title}</div>
        <div className="text-xs text-subtle">{sub}</div>
      </div>
      <IconArrowRight size={16} className="shrink-0 text-subtle" />
    </Link>
  );
}
