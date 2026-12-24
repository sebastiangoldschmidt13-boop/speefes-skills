"""Small client for Roblox Studio's built-in MCP server (stdio, one JSON message per line)."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import base64, glob, json, os, queue, subprocess, threading, time


def server():
    L = os.environ.get('LOCALAPPDATA', ''); c = glob.glob(os.path.join(L, 'Roblox', 'Versions', '*', 'StudioMCP.exe')) + ['/Applications/RobloxStudio.app/Contents/MacOS/StudioMCP']
    for p in sorted(c, key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True):
        if os.path.exists(p): return p
    raise OSError('Roblox Studio is not installed: StudioMCP was not found')


class Studio:
    def __init__(s, log=None):
        s.p = subprocess.Popen([server()], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(log, 'wb') if log else subprocess.DEVNULL)
        s.n = 0; s.q = queue.Queue(); threading.Thread(target=s._read, daemon=True).start()
        s.info = s.ask('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'speefe-rblx-explainer', 'version': '1'}}, 30)
        s._send({'jsonrpc': '2.0', 'method': 'notifications/initialized'}); s.id = None

    def _read(s):
        for l in s.p.stdout:
            try: s.q.put(json.loads(l))
            except ValueError: pass
        s.q.put(None)

    def _send(s, m): s.p.stdin.write((json.dumps(m) + '\n').encode()); s.p.stdin.flush()

    def ask(s, method, params=None, wait=60):
        s.n += 1; n = s.n; s._send({'jsonrpc': '2.0', 'id': n, 'method': method, 'params': params or {}}); end = time.time() + wait
        while True:
            try: m = s.q.get(timeout=max(.01, end - time.time()))
            except queue.Empty: raise TimeoutError(f'Studio gave no answer to {method} in {wait} s')
            if m is None: raise OSError('the Studio MCP server closed')
            if m.get('id') == n and 'method' not in m:
                if 'error' in m: raise RuntimeError(m['error'].get('message'))
                return m['result']

    def tool(s, name, wait=60, **a):
        r = s.ask('tools/call', {'name': name, 'arguments': a}, wait); t = '\n'.join(c.get('text', '') for c in r.get('content', []) if c['type'] == 'text')
        if r.get('isError'): raise RuntimeError(f'{name}: {t}')
        return t, [base64.b64decode(c['data']) for c in r.get('content', []) if c['type'] == 'image']

    def close(s):
        try: s.p.stdin.close(); s.p.wait(5)
        except Exception: s.p.kill()
