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
<div id="root"></div>
<script>
const report = (name, ok, detail = '') =>
  fetch('/report?name=' + encodeURIComponent(name) + '&ok=' + (ok ? '1' : '0') +
        '&detail=' + encodeURIComponent(detail));

const assert = (cond, msg) => { if (!cond) throw new Error(msg); };

function testOuter() {
  const root = document.getElementById('root');
  root.innerHTML = '<div id="app" data-old="1"><input id="i" value="old"><span id="s">old</span></div>';
  const app = document.getElementById('app');
  const input = document.getElementById('i');
  const span = document.getElementById('s');
  const patched = document.patchElements(
    '<div id="app" data-new="2"><input id="i" value="new"><span id="s">new</span></div>',
    { mode: 'outer', selector: '#app' });
  assert(patched.length === 1 && patched[0] === app, 'target returned');
  assert(document.getElementById('app') === app, 'node preserved');
  assert(document.getElementById('i') === input, 'input preserved');
  assert(document.getElementById('s') === span, 'span preserved');
  assert(app.getAttribute('data-new') === '2', 'attr added');
  assert(!app.hasAttribute('data-old'), 'attr removed');
  assert(input.value === 'new', 'input value updated: ' + input.value);
  assert(span.textContent === 'new', 'text updated: ' + span.textContent);
}

function testInnerAndPropEvent() {
  const root = document.getElementById('root');
  root.innerHTML = '<div id="box"><p id="p">one</p><input id="v" value="a"></div>';
  const box = document.getElementById('box');
  const p = document.getElementById('p');
  const input = document.getElementById('v');
  let events = 0;
  const listener = () => events++;
  document.addEventListener('datastar-prop-change', listener);
  document.patchElements(
    '<div id="box"><p id="p">two</p><input id="v" value="b"></div>',
    { mode: 'outer', selector: '#box', propChangeEvent: 'datastar-prop-change' });
  document.removeEventListener('datastar-prop-change', listener);
  assert(document.getElementById('p') === p, 'p preserved');
  assert(document.getElementById('v') === input, 'input preserved');
  assert(p.textContent === 'two', 'p updated');
  assert(input.value === 'b', 'input updated');
  assert(events === 1, 'prop event count ' + events);
}

function testModes() {
  const root = document.getElementById('root');
  root.innerHTML = '<div id="host"><span id="a">a</span></div>';
  const host = document.getElementById('host');
  document.patchElements('<span id="b">b</span>', { mode: 'append', selector: '#host' });
  document.patchElements('<span id="z">z</span>', { mode: 'prepend', selector: '#host' });
  document.patchElements('<span id="before">bef</span>', { mode: 'before', selector: '#a' });
  document.patchElements('<span id="after">aft</span>', { mode: 'after', selector: '#a' });
  document.patchElements('<span id="rep">rep</span>', { mode: 'replace', selector: '#b' });
  document.patchElements('', { mode: 'remove', selector: '#z' });
  assert(!document.getElementById('z'), 'removed');
  assert(document.getElementById('rep'), 'replaced');
  assert(document.getElementById('before').nextElementSibling.id === 'a', 'before');
  assert(document.getElementById('a').nextElementSibling.id === 'after', 'after');
  assert(document.getElementById('after').nextElementSibling.id === 'rep', 'rep position');
  assert(host.firstElementChild.id === 'before', 'prepend/after parent');
}

function testSvgAndNoSelector() {
  const root = document.getElementById('root');
  root.innerHTML = '<div id="svg-host"></div>';
  document.patchElements('<circle id="c" cx="1"></circle>', { mode: 'outer', selector: '#svg-host', namespaceName: 'svg' });
  // selector target is an HTML div; morph tags differ so target is replaced by svg root? Instead test inner into svg.
  root.innerHTML = '<svg id="svg-root"></svg>';
  document.patchElements('<circle id="c" cx="5" r="3"></circle>', { mode: 'inner', selector: '#svg-root', namespaceName: 'svg' });
  const c = document.getElementById('c');
  assert(c && c.namespaceURI === 'http://www.w3.org/2000/svg', 'svg namespace');

  root.innerHTML = '<div id="byid"><span id="t">x</span></div>';
  document.patchElements('<div id="byid"><span id="t">y</span></div>', { mode: 'outer' });
  assert(document.getElementById('t').textContent === 'y', 'no selector id target');
}

function testElementMorph() {
  const root = document.getElementById('root');
  root.innerHTML = '<div id="m"><span id="ms">old</span></div>';
  const m = document.getElementById('m');
  const ms = document.getElementById('ms');
  const template = document.createElement('template');
  template.innerHTML = '<span id="ms">new</span><em id="me">extra</em>';
  const result = m.morph(template.content, { mode: 'inner' });
  assert(result === m, 'morph returns element');
  assert(document.getElementById('ms') === ms, 'morph preserves child');
  assert(ms.textContent === 'new', 'morph updates child');
  assert(document.getElementById('me'), 'morph adds child');
}

function testShadowRoot() {
  const root = document.getElementById('root');
  root.innerHTML = '<div id="host-el"></div>';
  const host = document.getElementById('host-el');
  const shadow = host.attachShadow({ mode: 'open' });
  shadow.innerHTML = '<span id="ss">old</span>';
  const ss = shadow.getElementById('ss');
  const template = document.createElement('template');
  template.innerHTML = '<span id="ss">new</span>';
  const result = shadow.morph(template.content, { mode: 'inner', bypassMorphOwnership: true });
  assert(result === shadow, 'shadow morph returns root');
  assert(shadow.getElementById('ss') === ss, 'shadow child preserved');
  assert(ss.textContent === 'new', 'shadow text updated');
}

function testStream() {
  const root = document.getElementById('root');
  root.innerHTML = '<div id="stream"><span id="counter">0</span></div>';
  const start = performance.now();
  for (let i = 1; i <= 1000; i++) {
    document.patchElements(
      '<div id="stream"><span id="counter">' + i + '</span></div>',
      { mode: 'outer', selector: '#stream' });
  }
  const elapsed = performance.now() - start;
  assert(document.getElementById('counter').textContent === '1000', 'stream final');
  return elapsed.toFixed(1);
}

(async () => {
  const tests = [
    ['outer', testOuter],
    ['inner_event', testInnerAndPropEvent],
    ['modes', testModes],
    ['svg_no_selector', testSvgAndNoSelector],
    ['element_morph', testElementMorph],
    ['shadow', testShadowRoot],
    ['stream', testStream],
  ];
  for (const [name, fn] of tests) {
    try {
      const detail = await fn();
      await report(name, true, detail || '');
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
    profile = '/tmp/content-shell-morph-profile'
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
    finished = done_event.wait(60)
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
    expected = {'outer', 'inner_event', 'modes', 'svg_no_selector', 'element_morph', 'shadow', 'stream'}
    if not finished or set(reports) != expected or not all(v[0] for v in reports.values()):
        print('FAIL', reports, flush=True)
        return 1
    print('PASS', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
