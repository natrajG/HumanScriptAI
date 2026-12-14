import { describe, expect, it } from "vitest";
import { SSEParser, parseSSEData, readSSE } from "./sse";

describe("SSEParser", () => {
  it("parses multiple events in a single chunk", () => {
    const p = new SSEParser();
    const out = p.feed('event: status\ndata: {"step":"retrieving"}\n\nevent: token\ndata: "Hello"\n\n');
    expect(out).toEqual([
      { event: "status", data: '{"step":"retrieving"}', id: undefined },
      { event: "token", data: '"Hello"', id: undefined },
    ]);
  });

  it("handles events split across chunk boundaries, including CRLF split", () => {
    const p = new SSEParser();
    expect(p.feed("event: tok")).toEqual([]);
    expect(p.feed('en\r\ndata: "a')).toEqual([]);
    expect(p.feed('b"\r')).toEqual([]);
    expect(p.feed("\n\r\n")).toEqual([{ event: "token", data: '"ab"', id: undefined }]);
  });

  it("ignores comments/pings and joins multi-line data", () => {
    const p = new SSEParser();
    const out = p.feed(": ping - 2024\n\ndata: line1\ndata: line2\nid: 7\n\n");
    expect(out).toEqual([{ event: "message", data: "line1\nline2", id: "7" }]);
  });

  it("flushes an unterminated final event", () => {
    const p = new SSEParser();
    expect(p.feed("event: error\ndata: {\"message\":\"x\"}")).toEqual([]);
    expect(p.flush()).toEqual([{ event: "error", data: '{"message":"x"}', id: undefined }]);
  });

  it("parseSSEData decodes JSON and falls back to raw text", () => {
    expect(parseSSEData<string>('"tok"')).toBe("tok");
    expect(parseSSEData<{ a: number }>('{"a":1}')).toEqual({ a: 1 });
    expect(parseSSEData("not json")).toBe("not json");
  });
});

describe("readSSE", () => {
  it("iterates events from a byte stream with arbitrary chunking", async () => {
    const text = 'event: status\ndata: {"step":"drafting"}\n\nevent: token\ndata: "Hé"\n\nevent: proposal\ndata: {"html":"<p>x</p>"}\n\n';
    const bytes = new TextEncoder().encode(text);
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        for (let i = 0; i < bytes.length; i += 5) c.enqueue(bytes.slice(i, i + 5));
        c.close();
      },
    });
    const events = [];
    for await (const m of readSSE(stream)) events.push(m);
    expect(events.map((e) => e.event)).toEqual(["status", "token", "proposal"]);
    expect(parseSSEData(events[1].data)).toBe("Hé");
  });
});
