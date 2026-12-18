import { afterEach, describe, expect, it, vi } from "vitest";
import { apiStreamRequest } from "./api";
import { parseSSEStream, subscribeTaskEventStream } from "./taskEventStream";

vi.mock("./api", () => {
  class MockApiError extends Error {
    constructor(
      message: string,
      public readonly status: number,
    ) {
      super(message);
    }
  }
  return {
    ApiError: MockApiError,
    apiStreamRequest: vi.fn(),
  };
});

function streamFrom(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

function eventFrame(
  sequence: number,
  eventType: string,
  payload: object = {},
  retry?: number,
) {
  return (
    "id: " +
    sequence +
    "\nevent: " +
    eventType +
    (retry === undefined ? "" : "\nretry: " + retry) +
    "\ndata: " +
    JSON.stringify({
      id: "event-" + sequence,
      task_id: "task-1",
      sequence_no: sequence,
      event_type: eventType,
      payload,
      created_at: "2026-12-18T00:00:00Z",
    }) +
    "\n\n"
  );
}

function eventResponse(frames: string[]) {
  return new Response(streamFrom(frames), {
    status: 200,
    headers: { "Content-Type": "text/event-stream; charset=utf-8" },
  });
}

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("SSE parser and task event stream", () => {
  it("parses fields split across chunks, multiline data, CRLF and comments", async () => {
    /** 验证 SSE 在任意网络分块下仍能解析多行数据、事件 ID 和心跳注释。 */
    const comments: string[] = [];
    const messages = [];
    for await (const message of parseSSEStream(
      streamFrom([
        ": keep-",
        'alive\r\nid: 4\r\nevent: task.started\r\ndata: {"sequence_no":4,\r\n',
        'data: "payload":true}\r\n\r\n',
      ]),
      (comment) => comments.push(comment),
    )) {
      messages.push(message);
    }
    expect(comments).toEqual(["keep-alive"]);
    expect(messages).toEqual([
      {
        event: "task.started",
        id: "4",
        data: '{"sequence_no":4,\n"payload":true}',
        retry: undefined,
      },
    ]);
  });

  it("supports retry fields and ignores invalid retry values and NUL IDs", async () => {
    /** 验证 retry 仅接受非负整数，并忽略包含 NUL 的 SSE ID。 */
    const messages = [];
    for await (const message of parseSSEStream(
      streamFrom(["id: 8\0bad\nretry: 1000\nretry: fast\ndata: ok\n\n"]),
    )) {
      messages.push(message);
    }
    expect(messages).toHaveLength(1);
    expect(messages[0]).toMatchObject({ id: "", data: "ok", retry: 1000 });
  });

  it("does not emit an event without data", async () => {
    /** 验证只有注释或 ID 的心跳帧不会伪造业务事件。 */
    const onComment = vi.fn();
    const messages = [];
    for await (const message of parseSSEStream(
      streamFrom([": heartbeat\nid: 9\n\n"]),
      onComment,
    )) {
      messages.push(message);
    }
    expect(onComment).toHaveBeenCalledWith("heartbeat");
    expect(messages).toEqual([]);
  });

  it("does not advance the resume cursor when asynchronous event recovery fails", async () => {
    /** 验证异步事件补读失败后重连仍从最后确认序号恢复，不会跳过缺失事件。 */
    vi.useFakeTimers();
    const fetchStream = vi.mocked(apiStreamRequest);
    fetchStream
      .mockResolvedValueOnce(eventResponse([eventFrame(1, "task.started")]))
      .mockResolvedValueOnce(
        eventResponse([
          eventFrame(1, "task.started"),
          eventFrame(2, "task.failed", { to_status: "failed" }),
        ]),
      );
    const accepted: number[] = [];
    let firstDelivery = true;
    const onError = vi.fn();
    const subscription = subscribeTaskEventStream("project-1", "task-1", {
      onEvent: async (event) => {
        if (event.sequence_no === 1 && firstDelivery) {
          firstDelivery = false;
          throw new Error("REST event recovery failed");
        }
        accepted.push(event.sequence_no);
      },
      onError,
    });

    await vi.advanceTimersByTimeAsync(0);
    expect(accepted).toEqual([]);
    expect(onError).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1000);
    await subscription.done;

    expect(accepted).toEqual([1, 2]);
    expect(fetchStream).toHaveBeenCalledTimes(2);
    expect(String(fetchStream.mock.calls[1]?.[0])).toContain(
      "after_sequence=0",
    );
    expect(
      new Headers(fetchStream.mock.calls[1]?.[1]?.headers).get("Last-Event-ID"),
    ).toBeNull();
  });

  it("resumes with Last-Event-ID and drops duplicate events after reconnecting", async () => {
    /** 验证断线重连携带最后确认序号，重复事件被丢弃且终态事件停止连接。 */
    vi.useFakeTimers();
    const fetchStream = vi.mocked(apiStreamRequest);
    fetchStream
      .mockResolvedValueOnce(
        eventResponse([
          eventFrame(5, "task.started"),
          eventFrame(6, "task.attempt_started", {}, 250),
        ]),
      )
      .mockResolvedValueOnce(
        eventResponse([
          eventFrame(6, "task.attempt_started"),
          eventFrame(7, "task.failed", { to_status: "failed" }),
        ]),
      );
    const received: number[] = [];
    const onConnected = vi.fn();
    const subscription = subscribeTaskEventStream(
      "project-1",
      "task-1",
      {
        onEvent: (event) => {
          received.push(event.sequence_no);
        },
        onConnected,
      },
      { afterSequence: 4 },
    );

    await vi.advanceTimersByTimeAsync(0);
    expect(received).toEqual([5, 6]);
    await vi.advanceTimersByTimeAsync(249);
    expect(fetchStream).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    await subscription.done;

    expect(received).toEqual([5, 6, 7]);
    expect(onConnected).toHaveBeenCalledTimes(2);
    expect(fetchStream).toHaveBeenCalledTimes(2);
    const secondRequest = fetchStream.mock.calls[1]?.[1];
    expect(new Headers(secondRequest?.headers).get("Last-Event-ID")).toBe("6");
    expect(String(fetchStream.mock.calls[0]?.[0])).toContain(
      "after_sequence=4",
    );
  });
});
