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
<div id="root">
  <div id="app"><input id="i" value="old"><span id="s">old</span><button id="btn" data-on:click="@post('/patch')">go</button></div>
</div>
<script src="/datastar.js"></script>
<script>
const report = (name, ok, detail = '') =>
  fetch('/report?name=' + encodeURIComponent(name) + '&ok=' + (ok ? '1' : '0') +
        '&detail=' + encodeURIComponent(detail));
const assert = (cond, msg) => { if (!cond) throw new Error(msg); };

const app = document.getElementById('app');
const input = document.getElementById('i');
const span = document.getElementById('s');
const seenEvents = [];
document.addEventListener('datastar-fetch', (e) => {
  if (e.detail?.type) seenEvents.push(e.detail.type);
});

(async () => {
  try {
    document.getElementById('btn').click();
    const deadline = Date.now() + 5000;
    while (Date.now() < deadline) {
      if (span.textContent === 'new' && input.value === 'new' && window.__scriptRan) break;
      await new Promise((r) => setTimeout(r, 20));
    }
    assert(document.getElementById('app') === app, 'app preserved');
    assert(document.getElementById('i') === input, 'input preserved');
    assert(document.getElementById('s') === span, 'span preserved');
    assert(input.value === 'new', 'input value: ' + input.value);
    assert(span.textContent === 'new', 'span text: ' + span.textContent);
    assert(window.__scriptRan === true, 'script ran');
    assert(seenEvents.includes('started') && seenEvents.includes('finished'), 'events: ' + seenEvents.join(','));
    await report('datastar_e2e', true, seenEvents.join(','));
  } catch (e) {
    await report('datastar_e2e', false, e && e.message ? e.message : String(e));
  }
  await fetch('/done');
})();
</script>
"""

reports = {}
done_event = threading.Event()
BUNDLE_PATH = '/tmp/datastar.js'


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def _body(self):
        n = int(self.headers.get('Content-Length', '0'))
        return self.rfile.read(n).decode('utf-8', 'replace') if n else ''

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == '/':
            payload = HTML.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif path == '/datastar.js':
            with open(BUNDLE_PATH, 'rb') as f:
                payload = f.read()
            self.send_response(200)
            self.send_header('Content-Type', 'text/javascript')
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
        if path == '/patch':
            if self.headers.get('Datastar-Request') != 'true':
                print('missing Datastar-Request header', flush=True)
            payload = (
                'event: datastar-patch-elements\n'
                'data: mode outer\n'
                'data: selector #app\n'
                'data: elements <div id="app"><input id="i" value="new"><span id="s">new</span>'
                '<script>window.__scriptRan=true</script></div>\n\n'
            ).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif path == '/report':
            self.send_response(204)
            self.send_header('Content-Length', '0')
            self.end_headers()
        else:
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.end_headers()


def main():
    global BUNDLE_PATH
    shell = sys.argv[1]
    BUNDLE_PATH = sys.argv[2] if len(sys.argv) > 2 else '/tmp/datastar.js'
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = '/tmp/content-shell-datastar-profile'
    os.makedirs(profile, exist_ok=True)
    cmd = [
        shell,
        '--no-sandbox',
        '--disable-gpu',
        '--disable-dev-shm-usage',
        '--enable-blink-features=ElementPatch,EventSourceExtended',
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
    if not finished or not reports.get('datastar_e2e', (False,))[0]:
        print('FAIL', reports, flush=True)
        return 1
    print('PASS', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
