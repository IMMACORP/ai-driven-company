"use client";

/**
 * useSSE — subscribe `GET /events/stream` với reconnect exponential backoff.
 *
 * Backend đẩy event: workflow.*, agent.*, hitl.requested/resolved, budget.breaker...
 * ([06-agent-api-contract.md § SSE]). M0: hook khung; consumer (Activity Feed,
 * Workflow Monitor) gắn từ Milestone 1.
 */

import { useEffect, useRef, useState } from "react";

const SSE_URL = process.env.NEXT_PUBLIC_SSE_URL ?? "/events/stream";

export interface SSEMessage {
  type: string;
  data: unknown;
  id?: string;
}

export type SSEStatus = "connecting" | "open" | "closed";

interface UseSSEOptions {
  /** Lọc theo 1 workflow. */
  workflowId?: string;
  /** Danh sách event_types (comma) — undefined = tất cả. */
  eventTypes?: string[];
  /** Tự kết nối khi mount (default true). */
  enabled?: boolean;
}

export function useSSE(options: UseSSEOptions = {}) {
  const { workflowId, eventTypes, enabled = true } = options;
  const [status, setStatus] = useState<SSEStatus>("closed");
  const [lastMessage, setLastMessage] = useState<SSEMessage | null>(null);
  const retryRef = useRef(0);
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!enabled) return;

    let cancelled = false;
    let reconnectTimer: ReturnType<typeof setTimeout>;

    const connect = () => {
      if (cancelled) return;
      const params = new URLSearchParams();
      if (workflowId) params.set("workflow_id", workflowId);
      if (eventTypes?.length) params.set("event_types", eventTypes.join(","));
      const url = params.toString() ? `${SSE_URL}?${params}` : SSE_URL;

      setStatus("connecting");
      const es = new EventSource(url);
      esRef.current = es;

      es.onopen = () => {
        retryRef.current = 0;
        setStatus("open");
      };

      es.onmessage = (ev) => {
        let data: unknown = ev.data;
        try {
          data = JSON.parse(ev.data);
        } catch {
          /* keep raw string */
        }
        setLastMessage({ type: ev.type, data, id: ev.lastEventId });
      };

      es.onerror = () => {
        es.close();
        setStatus("closed");
        if (cancelled) return;
        // exponential backoff: 1s, 2s, 4s ... tối đa 30s
        const delay = Math.min(1000 * 2 ** retryRef.current, 30_000);
        retryRef.current += 1;
        reconnectTimer = setTimeout(connect, delay);
      };
    };

    connect();

    return () => {
      cancelled = true;
      clearTimeout(reconnectTimer);
      esRef.current?.close();
    };
  }, [workflowId, eventTypes?.join(","), enabled]); // eslint-disable-line react-hooks/exhaustive-deps

  return { status, lastMessage };
}
