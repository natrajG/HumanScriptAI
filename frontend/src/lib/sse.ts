/**
 * Incremental Server-Sent Events parser (WHATWG spec subset) for POST streams read via fetch().
 * Handles events split across chunks, multiple events per chunk, CRLF/CR/LF line endings
 * (sse-starlette uses CRLF), multi-line `data:` fields and `:` comment lines (keep-alive pings).
 */

export interface SSEMessage {
  event: string;
  data: string;
  id?: string;
}

export class SSEParser {
  private buffer = "";
  private dataLines: string[] = [];
  private eventName = "";
  private lastId: string | undefined;
  private hasData = false;

  /** Feed a decoded text chunk; returns the events completed by this chunk. */
  feed(chunk: string): SSEMessage[] {
    this.buffer += chunk;
    const out: SSEMessage[] = [];
    let start = 0;
    for (let i = 0; i < this.buffer.length; i++) {
      const ch = this.buffer[i];
      if (ch !== "\n" && ch !== "\r") continue;
      if (ch === "\r") {
        // A trailing CR might be the first half of CRLF split across chunks: wait for more input.
        if (i === this.buffer.length - 1) break;
        const line = this.buffer.slice(start, i);
        if (this.buffer[i + 1] === "\n") i++;
        start = i + 1;
        this.processLine(line, out);
      } else {
        const line = this.buffer.slice(start, i);
        start = i + 1;
        this.processLine(line, out);
      }
    }
    this.buffer = this.buffer.slice(start);
    return out;
  }

  /** Flush a final event that was not terminated by a blank line (stream ended). */
  flush(): SSEMessage[] {
    const out: SSEMessage[] = [];
    if (this.buffer.length) {
      const rest = this.buffer.replace(/\r$/, "");
      this.buffer = "";
      if (rest) this.processLine(rest, out);
    }
    this.dispatch(out);
    return out;
  }

  private processLine(line: string, out: SSEMessage[]) {
    if (line === "") {
      this.dispatch(out);
      return;
    }
    if (line.startsWith(":")) return; // comment / ping
    const colon = line.indexOf(":");
    let field = line;
    let value = "";
    if (colon !== -1) {
      field = line.slice(0, colon);
      value = line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
    }
    switch (field) {
      case "event":
        this.eventName = value;
        break;
      case "data":
        this.dataLines.push(value);
        this.hasData = true;
        break;
      case "id":
        if (!value.includes("\0")) this.lastId = value;
        break;
      default:
        break; // "retry" and unknown fields are ignored
    }
  }

  private dispatch(out: SSEMessage[]) {
    if (this.hasData) {
      out.push({ event: this.eventName || "message", data: this.dataLines.join("\n"), id: this.lastId });
    }
    this.dataLines = [];
    this.eventName = "";
    this.hasData = false;
  }
}

/** Iterate SSE messages from a fetch() response body. */
export async function* readSSE(body: ReadableStream<Uint8Array>, signal?: AbortSignal): AsyncGenerator<SSEMessage> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = new SSEParser();
  try {
    while (true) {
      if (signal?.aborted) return;
      const { value, done } = await reader.read();
      if (done) break;
      for (const msg of parser.feed(decoder.decode(value, { stream: true }))) yield msg;
    }
    for (const msg of parser.feed(decoder.decode())) yield msg;
    for (const msg of parser.flush()) yield msg;
  } finally {
    try {
      await reader.cancel();
    } catch {
      /* already closed */
    }
    reader.releaseLock();
  }
}

/** Parse an SSE `data` payload as JSON, falling back to the raw string. */
export function parseSSEData<T = unknown>(data: string): T {
  try {
    return JSON.parse(data) as T;
  } catch {
    return data as unknown as T;
  }
}
