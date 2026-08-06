# Streaming Demo — Server-Sent Events (SSE) in Pure AsyncIO

## Goal
Demonstrate real-time streaming from server to client using Server-Sent Events (SSE) without external processes or complex frameworks — pure asyncio + aiohttp.

## Why This Matters
- **Streaming** is fundamental for: live logs, progress bars, notifications, chat, stock tickers.
- **SSE** (Server-Sent Events) is simpler than WebSocket for server→client streams.
- Uses **standard HTTP** — works through proxies, CDNs, load balancers.
- Built-in browser reconnection via `EventSource` API.

## Implementation
**Single file**: `streaming_demo.py` (~90 lines, zero config, runs as-is)

### Core Components

#### 1. SSE Server (`aiohttp.web.StreamResponse`)
```python
async def sse_handler(request):
    resp = web.StreamResponse(
        status=200,
        headers={
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
        }
    )
    await resp.prepare(request)

    for event in STREAM_EVENTS:
        # SSE format: "event: type\\ndata: {json}\\n\\n"
        payload = f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
        resp.write(payload.encode('utf-8'))
        await resp.drain()  # flush immediately
        await asyncio.sleep(0.5)  # simulate work

    resp.write(b"event: close\ndata: {\"message\":\"Stream ended\"}\n\n")
    await resp.drain()
    await resp.write_eof()
    return resp
```

#### 2. SSE Client (`aiohttp.ClientSession`)
```python
async for raw in resp.content:
    line = decode(line).strip()
    if line.startswith('event: '): event_type = line[7:]
    elif line.startswith('data: '):
        data = json.loads(line[6:]) if line[6:] != '' else line[6:]
        # process event
```

## Demo Output
```
[Setup] Server started on http://localhost:3100
[Setup] Endpoints: GET /events (SSE), GET /health (JSON)

[Client] Connecting to http://localhost:3100/events...
[Client] HTTP 200 | Content-Type: text/event-stream
[Client] --- Stream Start ---

  [ connected] SSE connection established
  [  progress] Processing item 1/5
  [  progress] Processing item 2/5
  [  progress] Processing item 3/5
  [  progress] Processing item 4/5
  [  progress] Processing item 5/5
  [  complete] All items processed
  [close] Stream ended

[Client] --- Stream End ---

[Setup] Server stopped
```

## Pony Tail Principles Applied

| Principle | Status | How |
|----------|--------|-----|
| **YAGNI** | ✅ | Only SSE server/client — no auth, TLS, reconnection logic, metrics |
| **stdlib first** | ⚠️ | Uses `aiohttp` (in `requirements.txt`) — but it's the standard for async HTTP in Python |
| **native platform** | ✅ | Pure asyncio — no threads, no multiprocessing |
| **installed dependency** | ✅ | `aiohttp>=3.9.0` already in Daedalus `requirements.txt` |
| **one line** | N/A | Not applicable (streaming inherently requires loop) |
| **minimum code** | ✅ | ~90 lines — server, client, orchestrator, comments |
| **deletion over addition** | ✅ | No extra files, no config, no CLI args |
| **boring over clever** | ✅ | Linear flow: start server → connect client → stream events → stop |
| **trust boundary** | ✅ | Validates SSE format (event:, data:, :comment) |
| **data-loss handling** | ✅ | `resp.drain()` after each write ensures flush; `write_eof()` closes cleanly |
| **security** | N/A | Local demo only — in prod would add origin validation, rate limits |
| **accessibility** | N/A | CLI demo — output is plain text |
| **one runnable check** | ✅ | Run `python streaming_demo.py` → see live stream of 8 events |

## Key Concepts Demonstrated

### 1. SSE Protocol
- **Content-Type**: `text/event-stream`
- **Event format**: 
  ```
  event: <type>
  data: {JSON payload}
  
  ```
- **Special events**: `message` (default type), `comment` (starts with `:`), `close`

### 2. Server-Side Streaming (aiohttp)
- `StreamResponse` keeps HTTP connection open
- `resp.write()` sends chunks immediately
- `await resp.drain()` flushes to network (backpressure aware)
- `await resp.write_eof()` signals end of stream

### 3. Client-Side Consumption
- `async for line in resp.content`: reads bytes as they arrive
- Line-by-line parsing: `event:`, `data:`, `:` (comment), `` (blank)
- Non-blocking — can process each event as it arrives

### 4. Why SSE Over WebSocket?
| Feature | SSE | WebSocket |
|---------|-----|-----------|
| Direction | Server → Client only | Bidirectional |
| Complexity | Simple HTTP | Upgrade handshake + framing |
| Reconnect | Built-in (EventSource) | Manual implementation |
| Proxies/CDIs | Works transparently | May need sticky sessions |
| Use case | Logs, progress, notifications | Chat, games, collab editing |

### 5. Node.js Equivalent (same concepts)
**Server** (vanilla Node):
```javascript
const http = require('http');
http.createServer((req, res) => {
  if (req.url === '/events') {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'Connection': 'keep-alive'
    });
    // res.write(`event: ${type}\\ndata: ${JSON.stringify(data)}\\n\\n`);
  }
}).listen(3000);
```

**Client** (browser):
```javascript
const evtSource = new EventSource("http://localhost:3000/events");
evtSource.onmessage = e => console.log(e.data);
```

## Files
- `streaming_demo.py` — Self-contained demo (run with `python streaming_demo.py`)

## Run It
```bash
# From Daedalus root:
./.venv/Scripts/python.exe streaming_demo.py
```

Output shows:
1. Server starting on `http://localhost:3100`
2. Client connecting to `/events`
3. 8 events streamed in real-time (0.5s between each)
4. Server shutting down cleanly

## Notes
- **Port 3100**: Chosen to avoid conflicts (Devtron, etc. often use 3000)
- **Timeouts**: No client timeout — stream ends when server finishes
- **Extensible**: Add JWT auth in headers, add `/health` endpoint, add retry logic
- **Production**: Add rate limiting, origin validation, TLS, structured logging

## Related Daedalus Code
- `daedalus/sub_agent.py` — Uses `asyncio.create_subprocess_exec` for KimiFlow
- `daedalus/component_generator.py` — Similar async validation pattern
- `kimiflow/pipeline.py` — LangGraph async nodes