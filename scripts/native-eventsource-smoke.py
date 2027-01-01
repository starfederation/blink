#!/usr/bin/env python3
import http.server
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse

HTML = r"""<!doctype html>
<meta charset="utf-8">
<style>#gone { display: block; }</style>
<form id="f"><input name="foo" value="bar"><button id="sub" name="go" value="1" type="submit">go</button></form>
<div id="bound"><span>bound</span></div>
<script>
const report = (name, ok, detail = '') =>
  fetch('/report?name=' + encodeURIComponent(name) + '&ok=' + (ok ? '1' : '0') +
        '&detail=' + encodeURIComponent(detail));
const assert = (cond, msg) => { if (!cond) throw new Error(msg); };
const decoder = new TextDecoder();

function testResponse() {
  return new Promise((resolve, reject) => {
    let closeReason = '';
    const es = new EventSource('/json', {
      method: 'POST',
      headers: { 'X-Test': 'resp', 'Content-Type': 'text/plain' },
      body: 'hello-body',
      responseMode: 'any',
      retry: { policy: 'never' },
    });
    es.addEventListener('response', (evt) => {
      try {
        assert(evt.status === 200, 'status ' + evt.status);
        assert(evt.ok === true, 'ok');
        assert(evt.headers.get('X-Reply') === 'ok', 'header');
        const data = JSON.parse(decoder.decode(evt.body));
        assert(data.method === 'POST', 'method ' + data.method);
        assert(data.body === 'hello-body', 'body ' + data.body);
        assert(data.header === 'resp', 'header ' + data.header);
      } catch (e) {
        es.close();
        reject(e);
      }
    });
    es.addEventListener('close', (evt) => {
      closeReason = evt.reason;
      try {
        assert(closeReason === 'completed', 'close reason ' + closeReason);
        resolve();
      } catch (e) {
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
        assert(lines[0] === 'method=PUT', lines[0]);
        assert(lines[1] === 'body=sse-body', lines[1]);
        assert(lines[2] === 'header=sse', lines[2]);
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
    let retries = 0;
    const es = new EventSource('/reconnect', {
      method: 'POST',
      headers: { 'Content-Type': 'text/plain' },
      body: 'reconnect-body',
      retry: { policy: 'always', interval: 50, scaler: 1, maxCount: 2 },
    });
    es.addEventListener('retry', (evt) => {
      retries++;
      if (evt.attempt !== 1 || evt.delay !== 50 || evt.reason !== 'end') {
        reject(new Error('retry ' + JSON.stringify({ attempt: evt.attempt, delay: evt.delay, reason: evt.reason })));
      }
    });
    es.onmessage = (evt) => {
      messages++;
      if (evt.data === 'first') return;
      if (evt.data === 'second') {
        es.close();
        try {
          assert(retries === 1, 'retries ' + retries);
          resolve();
        } catch (e) {
          reject(e);
        }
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

function testForm() {
  return new Promise((resolve, reject) => {
    const form = document.getElementById('f');
    const es = new EventSource('/json', {
      method: 'POST',
      form,
      submitter: document.getElementById('sub'),
      responseMode: 'any',
      retry: { policy: 'never' },
    });
    es.addEventListener('response', (evt) => {
      try {
        const data = JSON.parse(decoder.decode(evt.body));
        assert(data.method === 'POST', 'method ' + data.method);
        const parts = data.body.split('&');
        assert(parts.includes('foo=bar'), 'foo in ' + data.body);
        assert(parts.includes('go=1'), 'submitter in ' + data.body);
        resolve();
      } catch (e) {
        reject(e);
      }
    });
    es.addEventListener('error', () => reject(new Error('form error')));
  });
}

function testCancelKey() {
  return new Promise((resolve, reject) => {
    const first = new EventSource('/slow', {
      cancelKey: 'same',
      responseMode: 'any',
      retry: { policy: 'never' },
    });
    let firstClosed = false;
    first.addEventListener('close', (evt) => {
      firstClosed = true;
      if (evt.reason !== 'cancelled') {
        reject(new Error('first close reason ' + evt.reason));
      }
    });
    const second = new EventSource('/json', {
      method: 'POST',
      body: 'x',
      cancelKey: 'same',
      responseMode: 'any',
      retry: { policy: 'never' },
    });
    second.addEventListener('response', () => {});
    second.addEventListener('close', () => {
      second.close();
      try {
        assert(firstClosed, 'first canceled');
        resolve();
      } catch (e) {
        reject(e);
      }
    });
  });
}

function testDisconnect() {
  return new Promise((resolve, reject) => {
    const bound = document.getElementById('bound');
    const es = new EventSource('/slow', {
      cancelOnDisconnect: bound,
      responseMode: 'any',
      retry: { policy: 'never' },
    });
    es.addEventListener('close', (evt) => {
      try {
        assert(evt.reason === 'disconnected', 'reason ' + evt.reason);
        resolve();
      } catch (e) {
        reject(e);
      }
    });
    setTimeout(() => bound.remove(), 50);
  });
}

(async () => {
  const tests = [
    ['response', testResponse],
    ['sse', testSSE],
    ['reconnect', testReconnect],
    ['form', testForm],
    ['cancel_key', testCancelKey],
    ['disconnect', testDisconnect],
  ];
  for (const [name, fn] of tests) {
    try {
      await Promise.race([
        fn(),
        new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), 8000)),
      ]);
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

    def _sse(self, payload):
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == '/':
            payload = HTML.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif path == '/json':
            payload = json.dumps({
                'method': 'GET',
                'body': '',
                'header': self.headers.get('X-Test', ''),
            }).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('X-Reply', 'ok')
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

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._body()
        if path == '/json':
            payload = json.dumps({
                'method': self.command,
                'body': body,
                'header': self.headers.get('X-Test', ''),
            }).encode()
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
            self._sse(payload)
        elif path == '/reconnect':
            last = self.headers.get('Last-Event-ID', '')
            payload = b'data: second\n\n' if last == 'evt-1' else b'id: evt-1\ndata: first\n\n'
            self._sse(payload)
        else:
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.end_headers()

    def do_PUT(self):
        self.do_POST()

    def do_DELETE(self):
        self.do_POST()


def main():
    shell = sys.argv[1]
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    # /slow endpoint: hangs to test cancellation.
    orig_get = Handler.do_GET

    def do_get(self):
        if urllib.parse.urlparse(self.path).path == '/slow':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            try:
                time.sleep(3)
            except Exception:
                pass
            return
        orig_get(self)

    Handler.do_GET = do_get
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = '/tmp/content-shell-eventsource-v2-profile'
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
    time.sleep(0.3)
    proc.terminate()
    try:
        out, _ = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    server.shutdown()
    if out:
        sys.stderr.write(out.decode('utf-8', 'replace')[-3000:])
    expected = {'response', 'sse', 'reconnect', 'form', 'cancel_key', 'disconnect'}
    if not finished or set(reports) != expected or not all(v[0] for v in reports.values()):
        print('FAIL', reports, flush=True)
        return 1
    print('PASS', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
