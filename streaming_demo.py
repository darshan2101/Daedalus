"""
Streaming Demo — Pure Python SSE (no external process needed)

Implements both SSE server and client in pure asyncio.
Demonstrates the same streaming concept without Node.js subprocess issues.

Usage: python streaming_demo.py
"""

import asyncio
import json
from aiohttp import web, ClientSession

PORT = 3100

# ═══════════════════════════════════════════════════════════════════════════
# SERVER (aiohttp web server — emulates the Node.js SSE server)
# ═══════════════════════════════════════════════════════════════════════════

# Simulated work items to stream as progress events
STREAM_EVENTS = [
    {"type": "connected", "message": "SSE connection established"},
    {"type": "progress",  "message": "Processing item 1/5", "progress": 20},
    {"type": "progress",  "message": "Processing item 2/5", "progress": 40},
    {"type": "progress",  "message": "Processing item 3/5", "progress": 60},
    {"type": "progress",  "message": "Processing item 4/5", "progress": 80},
    {"type": "progress",  "message": "Processing item 5/5", "progress": 100},
    {"type": "complete",  "message": "All items processed"},
]

async def sse_handler(request):
    """SSE endpoint — streams events with delays."""
    resp = web.StreamResponse(
        status=200,
        headers={
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
        }
    )
    await resp.prepare(request)
    print(f"  [Server] Client connected to /events")

    for evt in STREAM_EVENTS:
        # Write SSE format: event: type\ndata: {...}\n\n
        sse_line = f"event: {evt['type']}\ndata: {json.dumps(evt)}\n\n"
        await resp.write(sse_line.encode('utf-8'))
        await asyncio.sleep(0.5)  # simulate work between events

    # Close stream
    await resp.write(b"event: close\ndata: {\"message\":\"Stream ended\"}\n\n")
    await resp.write_eof()
    print(f"  [Server] Stream complete, connection closed")
    return resp

async def health_handler(request):
    return web.json_response({"status": "ok", "service": "sse-demo"})

# ═══════════════════════════════════════════════════════════════════════════
# CLIENT — consumes SSE stream
# ═══════════════════════════════════════════════════════════════════════════

async def sse_client(url: str) -> list:
    """Consume SSE stream and return list of parsed events."""
    print(f"[Client] Connecting to {url}...")
    received = []

    async with ClientSession() as session:
        async with session.get(url) as resp:
            print(f"[Client] HTTP {resp.status} | Content-Type: {resp.content_type}")
            print(f"[Client] --- Stream Start ---\n")

            event_type = None
            async for raw in resp.content:
                line = raw.decode('utf-8').rstrip()

                if line.startswith('event: '):
                    event_type = line[7:]
                elif line.startswith('data: '):
                    data_str = line[6:]
                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        data = data_str

                    label = event_type or 'data'
                    if isinstance(data, dict) and 'message' in data:
                        print(f"  [{label:>10}] {data['message']}")
                    else:
                        print(f"  [{label:>10}] {data}")
                    received.append({"event": label, "data": data})
                    event_type = None
                # empty lines and comments are ignored

            print(f"\n[Client] --- Stream End ---")

    return received

# ═══════════════════════════════════════════════════════════════════════════
# ORCHESTRATOR — runs server + client concurrently
# ═══════════════════════════════════════════════════════════════════════════

async def run_demo():
    print("=" * 60)
    print("  STREAMING DEMO: SSE Server → Python Client (Pure asyncio)")
    print("=" * 60)

    # 1. Start aiohttp server in background
    app = web.Application()
    app.router.add_get('/events', sse_handler)
    app.router.add_get('/health', health_handler)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, 'localhost', PORT)
    await site.start()
    print(f"[Setup] Server started on http://localhost:{PORT}")
    print(f"[Setup] Endpoints: GET /events (SSE), GET /health (JSON)")
    print()

    # 2. Run client after brief delay
    await asyncio.sleep(0.5)
    events_url = f"http://localhost:{PORT}/events"
    received = await sse_client(events_url)

    # 3. Cleanup server
    await runner.cleanup()
    print(f"[Setup] Server stopped")

    # 4. Summary
    print("\n" + "=" * 60)
    print("  EVENTS RECEIVED")
    print("=" * 60)
    for evt in received:
        ev_type = evt['event']
        data = evt['data']
        if isinstance(data, dict):
            msg = data.get('message', json.dumps(data))
        else:
            msg = data
        print(f"    {ev_type:>12} → {msg}")
    print(f"\n  Total: {len(received)} events")

    # 5. Conceptual explanation
    print("\n" + "=" * 60)
    print("  CONCEPTS DEMONSTRATED")
    print("=" * 60)
    print("""
1. SSE (Server-Sent Events) Protocol
   - HTTP response with Content-Type: text/event-stream
   - Events formatted as: "event: type\\ndata: {...}\\n\\n"
   - One-way: server → client only (unlike WebSocket)
   - Auto-reconnect in browsers via EventSource API

2. Server-Side Streaming (aiohttp StreamResponse)
   - resp.prepare() sends headers, keeps connection open
   - resp.write() sends chunks — drain() flushes immediately
   - asyncio.sleep() between events simulates real work
   - write_eof() cleanly closes the stream

3. Client-Side Consumption (aiohttp async iterator)
   - async for line in resp.content — reads line by line
   - Parse SSE format: event:, data:, comments (:)
   - Non-blocking — can process each event as it arrives

4. Why SSE Over WebSocket?
   - Simpler: plain HTTP, no upgrade handshake
   - One-way is enough for: logs, progress, notifications
   - Built-in browser reconnection (EventSource)
   - Works through proxies/CDNs better

5. Node.js Equivalents (same concepts, different syntax):
   - Server: http.createServer + res.write() (no framework needed)
   - Client: 'eventsource' npm package or fetch + ReadableStream
   - Express: res.set('Content-Type', 'text/event-stream') + res.write()
""")
    print("=" * 60)


if __name__ == '__main__':
    asyncio.run(run_demo())