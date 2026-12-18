import { describe, expect, it, vi } from "vitest";
import { parseSSEStream } from "./taskEventStream";

function streamFrom(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

describe("SSE parser", () => {
  it("parses fields split across chunks, multiline data, CRLF and comments", async () => {
    /** 验证 SSE 在任意网络分块下仍能解析多行数据、事件 ID 和心跳注释。 */
    const comments: string[] = [];
    const messages = [];
    for await (const message of parseSSEStream(
      streamFrom([
        ": keep-",
        "alive\r\nid: 4\r\nevent: task.started\r\ndata: {\"sequence_no\":4,\r\n",
        "data: \"payload\":true}\r\n\r\n",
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
        data: "{\"sequence_no\":4,\n\"payload\":true}",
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
});
