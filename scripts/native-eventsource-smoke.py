#!/usr/bin/env python3
import http.server
import os
import subprocess
import sys
import threading
import time
import urllib.parse

HTML = r"""<!doctype html>
<meta charset="utf-8">
<script>
const report = (name, ok, detail = '') =>
  fetch('/report?name=' + encodeURIComponent(name) + '&ok=' + (ok ? '1' : '0') +
        '&detail=' + encodeURIComponent(detail));

function withTimeout(promise, ms) {
  return Promise.race([
    promise,
    new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), ms)),
  ]);
}

function testResponse() {
  return new Promise((resolve, reject) => {
    const es = new EventSource('/json', {
      method: 'POST',
      headers: { 'X-Test': 'resp', 'Content-Type': 'text/plain' },
      body: 'hello-body',
      responseMode: 'any',
      retry: { policy: 'never' },
    });
    es.addEventListener('response', async (evt) => {
      try {
        const r = evt.response;
        if (r.status !== 200) throw new Error('status ' + r.status);
        if (r.headers.get('X-Reply') !== 'ok') throw new Error('missing reply header');
        const data = await r.json();
        if (data.method !== 'POST') throw new Error('method ' + data.method);
        if (data.body !== 'hello-body') throw new Error('body ' + data.body);
        if (data.header !== 'resp') throw new Error('header ' + data.header);
        es.close();
        resolve();
      } catch (e) {
        es.close();
        reject(e);
      }
    });
    es.addEventListener('error', () => reject(new Error('error event')));
  });
}

function testSSE() {
  return new Promise((resolve, reject) => {
    const es = new EventSource('/sse', {
      method: 'PUT',
      headers: { 'X-Test': 'sse' },
      body: 'sse-body',
      retry: { policy: 'never' },
    });
    es.onmessage = (evt) => {
      try {
        const lines = evt.data.split('\n');
        if (lines[0] !== 'method=PUT') throw new Error(lines[0]);
        if (lines[1] !== 'body=sse-body') throw new Error(lines[1]);
        if (lines[2] !== 'header=sse') throw new Error(lines[2]);
        es.close();
        resolve();
      } catch (e) {
        es.close();
        reject(e);
      }
    };
    es.onerror = () => reject(new Error('error event'));
  });
}

function testReconnect() {
  return new Promise((resolve, reject) => {
    let messages = 0;
    const es = new EventSource('/reconnect', {
      method: 'POST',
      headers: { 'Content-Type': 'text/plain' },
      body: 'reconnect-body',
      retry: { policy: 'always', interval: 50, scaler: 1, maxCount: 2 },
    });
    es.onmessage = (evt) => {
      messages++;
      if (evt.data === 'first') return;
      if (evt.data === 'second') {
        es.close();
        resolve();
        return;
      }
      es.close();
      reject(new Error('data ' + evt.data));
    };
    es.onerror = () => {
      if (messages > 1) {
        es.close();
        reject(new Error('stopped retrying'));
      }
    };
  });
}

(async () => {
  const tests = [
    ['response', testResponse],
    ['sse', testSSE],
    ['reconnect', testReconnect],
  ];
  for (const [name, fn] of tests) {
    try {
      await withTimeout(fn(), 8000);
      await report(name, true);
    } catch (e) {
      await report(name, false, e && e.message ? e.message : String(e));
    }
  }
  await fetch('/done');
})();
</script>
"""

reports = {}
done_event = threading.Event()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def _body(self):
        n = int(self.headers.get('Content-Length', '0'))
        return self.rfile.read(n).decode('utf-8', 'replace') if n else ''

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._body()
        if path == '/json':
            payload = (
                '{"method":"%s","body":"%s","header":"%s"}'
                % (
                    self.command,
                    body,
                    self.headers.get('X-Test', ''),
                )
            ).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('X-Reply', 'ok')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif path == '/sse':
            payload = (
                'data: method=%s\ndata: body=%s\ndata: header=%s\n\n'
                % (self.command, body, self.headers.get('X-Test', ''))
            ).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif path == '/reconnect':
            last = self.headers.get('Last-Event-ID', '')
            if last == 'evt-1':
                payload = b'data: second\n\n'
            else:
                payload = b'id: evt-1\ndata: first\n\n'
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif path == '/report':
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            name = qs.get('name', [''])[0]
            ok = qs.get('ok', ['0'])[0] == '1'
            detail = qs.get('detail', [''])[0]
            reports[name] = (ok, detail)
            print('REPORT %s ok=%s %s' % (name, ok, detail), flush=True)
            self.send_response(204)
            self.send_header('Content-Length', '0')
            self.end_headers()
        elif path == '/done':
            self.send_response(204)
            self.send_header('Content-Length', '0')
            self.end_headers()
            done_event.set()
        else:
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.end_headers()

    do_PUT = do_POST
    do_DELETE = do_POST

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == '/':
            payload = HTML.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif path == '/report':
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            name = qs.get('name', [''])[0]
            ok = qs.get('ok', ['0'])[0] == '1'
            detail = qs.get('detail', [''])[0]
            reports[name] = (ok, detail)
            print('REPORT %s ok=%s %s' % (name, ok, detail), flush=True)
            self.send_response(204)
            self.send_header('Content-Length', '0')
            self.end_headers()
        elif path == '/done':
            self.send_response(204)
            self.send_header('Content-Length', '0')
            self.end_headers()
            done_event.set()
        else:
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.end_headers()


def main():
    shell = sys.argv[1]
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = '/tmp/content-shell-eventsource-profile'
    os.makedirs(profile, exist_ok=True)
    cmd = [
        shell,
        '--no-sandbox',
        '--disable-gpu',
        '--disable-dev-shm-usage',
        '--enable-blink-features=EventSourceExtended',
        '--user-data-dir=' + profile,
        'http://127.0.0.1:%d/' % port,
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    finished = done_event.wait(30)
    time.sleep(0.5)
    proc.terminate()
    try:
        out, _ = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    server.shutdown()
    if out:
        sys.stderr.write(out.decode('utf-8', 'replace')[-4000:])
    expected = {'response', 'sse', 'reconnect'}
    if not finished or set(reports) != expected or not all(v[0] for v in reports.values()):
        print('FAIL', reports, flush=True)
        return 1
    print('PASS', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
