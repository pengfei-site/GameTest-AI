import { ApiError, apiStreamRequest } from "./api";
import type { AITaskEvent } from "./taskApi";

export type SSEMessage = {
  event: string;
  id: string;
  data: string;
  retry?: number;
};

export type TaskEventStreamHandlers = {
  onEvent: (event: AITaskEvent) => void | Promise<void>;
  onConnected?: () => void;
  onComment?: (comment: string) => void;
  onError?: (error: unknown) => void;
};

const TERMINAL_STATUSES = new Set([
  "succeeded",
  "partial",
  "failed",
  "cancelled",
]);
const TERMINAL_EVENTS = new Set([
  "task.succeeded",
  "task.partial",
  "task.failed",
  "task.cancelled",
  "task.dispatch_failed",
]);

/** 按 SSE 规范解析任意网络分块，支持 CRLF、多行 data、注释和 retry。 */
export async function* parseSSEStream(
  stream: ReadableStream<Uint8Array>,
  onComment?: (comment: string) => void,
): AsyncGenerator<SSEMessage> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let data: string[] = [];
  let event = "";
  let id = "";
  let retry: number | undefined;

  const consumeLine = (line: string): SSEMessage | null => {
    if (line === "") {
      const message =
        data.length > 0
          ? { event: event || "message", id, data: data.join("\n"), retry }
          : null;
      data = [];
      event = "";
      retry = undefined;
      return message;
    }
    if (line.startsWith(":")) {
      onComment?.(line.slice(1).replace(/^ /, ""));
      return null;
    }
    const separator = line.indexOf(":");
    const field = separator < 0 ? line : line.slice(0, separator);
    let value = separator < 0 ? "" : line.slice(separator + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "data") data.push(value);
    else if (field === "event") event = value;
    else if (field === "id" && !value.includes("\0")) id = value;
    else if (field === "retry" && /^\d+$/.test(value)) retry = Number(value);
    return null;
  };

  try {
    while (true) {
      const result = await reader.read();
      buffer += decoder.decode(result.value, { stream: !result.done });
      let boundary = buffer.search(/[\r\n]/);
      while (boundary >= 0) {
        if (
          buffer[boundary] === "\r" &&
          boundary === buffer.length - 1 &&
          !result.done
        ) {
          break;
        }
        const line = buffer.slice(0, boundary);
        const delimiterLength =
          buffer[boundary] === "\r" && buffer[boundary + 1] === "\n" ? 2 : 1;
        buffer = buffer.slice(boundary + delimiterLength);
        const message = consumeLine(line);
        if (message) yield message;
        boundary = buffer.search(/[\r\n]/);
      }
      if (result.done) {
        if (buffer.length > 0) {
          const message = consumeLine(buffer);
          buffer = "";
          if (message) yield message;
        }
        const finalMessage = consumeLine("");
        if (finalMessage) yield finalMessage;
        break;
      }
    }
  } finally {
    reader.releaseLock();
  }
}

function isTerminalEvent(event: AITaskEvent): boolean {
  const payload = event.payload;
  const nextStatus = payload.to_status ?? payload.status;
  return (
    TERMINAL_EVENTS.has(event.event_type) ||
    (typeof nextStatus === "string" && TERMINAL_STATUSES.has(nextStatus))
  );
}

function waitForRetry(delay: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) {
      resolve();
      return;
    }
    const timer = setTimeout(finish, delay);
    function finish() {
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    }
    signal.addEventListener("abort", finish, { once: true });
  });
}

/** 建立可中止的 SSE 订阅；以持久化事件序号续传并丢弃重复事件。 */
export function subscribeTaskEventStream(
  projectId: string,
  taskId: string,
  handlers: TaskEventStreamHandlers,
  options: { afterSequence?: number; signal?: AbortSignal } = {},
): { close: () => void; done: Promise<void> } {
  const controller = new AbortController();
  const abortFromParent = () => controller.abort();
  options.signal?.addEventListener("abort", abortFromParent, { once: true });
  if (options.signal?.aborted) controller.abort();

  const done = (async () => {
    let cursor = Math.max(0, options.afterSequence ?? 0);
    let retryDelay = 1000;
    let serverRetryDelay: number | null = null;
    const maximumRetryDelay = 15000;
    const path =
      "/projects/" +
      encodeURIComponent(projectId) +
      "/tasks/" +
      encodeURIComponent(taskId) +
      "/events/stream?after_sequence=" +
      cursor;

    while (!controller.signal.aborted) {
      try {
        const headers = new Headers();
        if (cursor > 0) headers.set("Last-Event-ID", String(cursor));
        const response = await apiStreamRequest(path, {
          method: "GET",
          headers,
          signal: controller.signal,
        });
        if (
          !response.headers.get("content-type")?.includes("text/event-stream")
        ) {
          throw new Error("任务事件流返回了非 SSE 响应。");
        }
        if (!response.body)
          throw new Error("任务事件流响应不包含可读取的数据流。");
        handlers.onConnected?.();

        for await (const message of parseSSEStream(
          response.body,
          handlers.onComment,
        )) {
          if (controller.signal.aborted) return;
          if (message.retry !== undefined) {
            serverRetryDelay = Math.max(
              250,
              Math.min(message.retry, maximumRetryDelay),
            );
          }
          let payload: Record<string, unknown>;
          try {
            payload = JSON.parse(message.data) as Record<string, unknown>;
          } catch {
            throw new Error("任务事件流包含无效 JSON 数据。");
          }
          const sequence = Number(message.id || payload.sequence_no);
          if (!Number.isSafeInteger(sequence) || sequence < 1) {
            throw new Error("任务事件缺少有效的持久化序号。");
          }
          if (sequence <= cursor) continue;

          const event: AITaskEvent = {
            id: String(payload.id ?? message.id),
            task_id: String(payload.task_id ?? taskId),
            sequence_no: sequence,
            event_type:
              message.event || String(payload.event_type ?? "message"),
            payload: (payload.payload ?? {}) as Record<string, unknown>,
            created_at: String(payload.created_at ?? new Date().toISOString()),
          };
          await handlers.onEvent(event);
          cursor = sequence;
          if (serverRetryDelay === null) retryDelay = 1000;
          if (isTerminalEvent(event)) return;
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        handlers.onError?.(error);
        if (
          error instanceof ApiError &&
          error.status >= 400 &&
          error.status < 500 &&
          error.status !== 408 &&
          error.status !== 429
        ) {
          return;
        }
      }

      if (controller.signal.aborted) return;
      await waitForRetry(serverRetryDelay ?? retryDelay, controller.signal);
      if (serverRetryDelay === null) {
        retryDelay = Math.min(retryDelay * 2, maximumRetryDelay);
      }
    }
  })().finally(() => {
    options.signal?.removeEventListener("abort", abortFromParent);
  });

  return {
    close: () => controller.abort(),
    done,
  };
}
