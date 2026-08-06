// streaming_server.js - Minimal SSE Server
const http = require('http');
const PORT = 3100; // avoid conflicts with anything on 3000

const events = [
  { type: 'connected',   message: 'SSE connection established' },
  { type: 'progress',   message: 'Processing item 1/5', progress: 20 },
  { type: 'progress',   message: 'Processing item 2/5', progress: 40 },
  { type: 'progress',   message: 'Processing item 3/5', progress: 60 },
  { type: 'progress',   message: 'Processing item 4/5', progress: 80 },
  { type: 'progress',   message: 'Processing item 5/5', progress: 100 },
  { type: 'complete',   message: 'All items processed' },
];

const server = http.createServer(async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');

  if (req.url === '/events') {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'Connection': 'keep-alive',
    });

    console.log('[Node] Client connected');

    // Send each event with 500ms delay
    for (const evt of events) {
      res.write(`event: ${evt.type}\n`);
      res.write(`data: ${JSON.stringify(evt)}\n\n`);
      await new Promise(r => setTimeout(r, 500));
    }

    // Close connection after all events sent
    res.write(`event: close\ndata: {"message":"Stream ended"}\n\n`);
    res.end();
    console.log('[Node] Stream complete, connection closed');
  } else if (req.url === '/health') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ status: 'ok', service: 'sse-demo' }));
  } else {
    res.writeHead(404);
    res.end('Not found');
  }
});

server.listen(PORT, () => {
  console.log(`[Node] SSE server on http://localhost:${PORT}`);
});
