import asyncio
import collections
import copy
import http.server
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socketserver
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit
import zlib

import relay
from debug_event import event


state = Path(os.environ['TRIM_PKGVAR'])
config = state / 'settings.json'
os.umask(0o077)


def body_path(record_id, side):
    if not re.fullmatch(r'[0-9a-f]{12}', record_id) or side not in ('request', 'response'):
        raise ValueError('Invalid body reference')
    return state / 'bodies' / (record_id + '-' + side + '.bin')


def remove_bodies(row):
    info = row[5] if len(row) > 5 and isinstance(row[5], dict) else {}
    record_id = info.get('id', '')
    for side in ('request', 'response'):
        try:
            body_path(record_id, side).unlink(missing_ok=True)
        except (ValueError, OSError):
            pass


class Records(collections.deque):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lock = threading.RLock()

    def appendleft(self, row):
        while len(row) < 5:
            row.append('')
        if len(row) == 5:
            row.append({})
        row[5].setdefault('id', secrets.token_hex(6))
        with self.lock:
            evicted = self[-1] if self.maxlen and len(self) == self.maxlen else None
            super().appendleft(row)
        if evicted is not None:
            remove_bodies(evicted)

    def clear(self):
        with self.lock:
            snapshot = list(self)
            super().clear()
        for row in snapshot:
            remove_bodies(row)

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(list(self))


rows = Records(maxlen=300)
if not config.exists():
    config.write_text(json.dumps(dict(password=secrets.token_urlsafe(24)), indent=2))
settings = json.loads(config.read_text())
if len(settings['password']) < 16:
    raise ValueError('Invalid proxy password')
settings.setdefault('httpsDecrypt', True)
settings.setdefault('maxBodyBytes', 64 * 1024 * 1024)
restore = state / 'restore.json'
if restore.exists():
    rows.extend(json.loads(restore.read_text()))
    restore.unlink()
body_directory = state / 'bodies'
if body_directory.exists():
    shutil.rmtree(body_directory)
body_directory.mkdir(mode=0o700, parents=True, exist_ok=True)


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def route(self):
        path = urlsplit(self.path).path
        if isinstance(self.server, Gateway):
            prefix = '/app/mobilewatch'
            if path == prefix:
                return '/'
            if path.startswith(prefix + '/'):
                return path[len(prefix):]
        return path

    def valid(self):
        if isinstance(self.server, Gateway):
            return self.route() in ('/', '/data', '/clear', '/body', '/ca', '/settings')
        return (self.client_address[0] == '127.0.0.1' and self.path == '/event'
                and self.headers.get('Host') in ('127.0.0.1:28889', 'localhost:28889'))

    def send_body(self, status, body, content_type, extra=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options',
                         'SAMEORIGIN' if isinstance(self.server, Gateway) else 'DENY')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def send_json(self, value):
        self.send_body(200, json.dumps(value, ensure_ascii=False).encode(),
                       'application/json; charset=utf-8')

    def do_POST(self):
        if not self.valid():
            return self.send_error(403)
        action = self.headers.get('X-Watch-Action')
        path = self.route()
        if path == '/clear' and action == 'clear':
            rows.clear()
        elif path == '/settings' and action == 'settings' and isinstance(self.server, Gateway):
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 16384:
                    return self.send_error(413)
                value = json.loads(self.rfile.read(size))
                updates = {}
                if 'httpsDecrypt' in value:
                    if not isinstance(value['httpsDecrypt'], bool):
                        return self.send_error(400)
                    updates['httpsDecrypt'] = value['httpsDecrypt']
                for field in ('httpsBypass', 'legacyTlsDomains'):
                    if field in value:
                        updates[field] = relay.normalize_domains(value[field])
                if not updates:
                    return self.send_error(400)
                candidate = dict(settings)
                candidate.update(updates)
                temporary = config.with_suffix('.tmp')
                temporary.write_text(json.dumps(candidate, indent=2))
                temporary.replace(config)
                settings.update(updates)
            except (KeyError, TypeError, ValueError, AttributeError, OSError):
                return self.send_error(400)
        elif self.path == '/event' and action == 'event' and not isinstance(self.server, Gateway):
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 16384:
                    return self.send_error(413)
                self.connection.settimeout(3)
                rows.appendleft(event(json.loads(self.rfile.read(size))))
            except (KeyError, TypeError, ValueError, AttributeError, RecursionError, TimeoutError):
                return self.send_error(400)
        else:
            return self.send_error(403)
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        if not self.valid():
            return self.send_error(403)
        path = self.route()
        if path == '/':
            self.send_body(200, Path('index.html').read_bytes(), 'text/html; charset=utf-8')
        elif path == '/data':
            self.send_json(rows.snapshot())
        elif path == '/settings':
            self.send_json({
                'httpsDecrypt': settings.get('httpsDecrypt', True),
                'httpsBypass': settings.get('httpsBypass', []),
                'legacyTlsDomains': settings.get('legacyTlsDomains', []),
                'maxBodyBytes': settings.get('maxBodyBytes'),
                'caAvailable': (state / 'ca' / 'mobilewatch-ca.cer').is_file(),
            })
        elif path == '/ca':
            certificate = state / 'ca' / 'mobilewatch-ca.cer'
            if not certificate.is_file():
                return self.send_error(503)
            self.send_body(200, certificate.read_bytes(), 'application/x-x509-ca-cert', {
                'Content-Disposition': 'attachment; filename="mobilewatch-ca.cer"',
            })
        elif path == '/body':
            self.body()
        else:
            self.send_error(404)

    def body(self):
        query = parse_qs(urlsplit(self.path).query)
        record_id = query.get('id', [''])[0]
        side = query.get('side', [''])[0]
        try:
            path = body_path(record_id, side)
        except ValueError:
            return self.send_error(400)
        key = side + 'BodyMeta'
        match = next((row for row in rows.snapshot()
                      if len(row) > 5 and isinstance(row[5], dict)
                      and row[5].get('id') == record_id), None)
        if not match or key not in match[5] or not path.is_file():
            return self.send_error(404)
        metadata = match[5][key]
        if query.get('download') == ['1']:
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Disposition',
                             'attachment; filename="' + record_id + '-' + side + '.bin"')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(path.stat().st_size))
            self.end_headers()
            with path.open('rb') as source:
                shutil.copyfileobj(source, self.wfile, 1024 * 256)
            return
        try:
            content, decoded = relay.read_preview(
                path, metadata.get('contentEncoding', ''))
        except (OSError, EOFError, ValueError, zlib.error):
            return self.send_error(415, 'Cannot decode this body; download the original bytes instead')
        self.send_body(200, content, 'application/octet-stream', {
            'X-Watch-Decoded': '1' if decoded else '0',
            'X-Watch-Body-Size': str(metadata.get('size', 0)),
            'X-Watch-Truncated': '1' if metadata.get('truncated') else '0',
        })


class Gateway(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):
        import socketserver
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def run():
    cfg = json.loads(Path('proxy-template.json').read_text())
    cfg['inbounds'][0]['password'] = settings['password']
    cfg['inbounds'][0]['listen_port'] = settings.get('proxyPort', 28888)
    blocked_networks = next(rule for rule in cfg['route']['rules'] if 'ip_cidr' in rule)
    blocked_networks['ip_cidr'].extend(settings.get('block', []))
    for row in Path('/proc/net/if_inet6').read_text().splitlines():
        address = ipaddress.IPv6Address(int(row.split()[0], 16))
        if address.is_global:
            blocked_networks['ip_cidr'].append(str(ipaddress.ip_network((address, 64), strict=False)))
    servers = [Server(('127.0.0.1', 28889), Page)]
    # fnOS authenticates the session before passing requests to this socket.
    sock_path = Path('mobilewatch.sock')
    if sock_path.is_socket():
        sock_path.unlink()
    servers.append(Gateway(str(sock_path.absolute()), Page))
    sock_path.chmod(0o666)
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    thread = threading.Thread(target=lambda: asyncio.run(relay.serve(
        rows, state, settings, blocked_networks['ip_cidr'])), daemon=True)
    thread.start()
    proc = subprocess.Popen(['./sing-box', 'run', '-c', 'stdin'], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    signal.signal(signal.SIGTERM, lambda *_: proc.terminate())
    try:
        proc.stdin.write(json.dumps(cfg))
        proc.stdin.close()
        for line in proc.stdout:
            line = re.sub(r'\x1b\[[0-9;]*m', '', line)
            match = re.search(r'inbound (?:packet )?connection to ([a-zA-Z0-9_.:\[\]-]+):(\d+)', line)
            if match:
                udp = 'inbound packet connection to ' in line
                # HTTP and HTTPS records are produced once by the request-aware relay.
                if not udp and match.group(2) in ('80', '443'):
                    continue
                rows.appendleft([time.strftime('%H:%M:%S'), *match.groups(), '', '',
                                 {'transport': 'UDP' if udp else 'TCP'}])
            if not thread.is_alive():
                raise RuntimeError('HTTP relay stopped')
        raise SystemExit(proc.wait())
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()


if __name__ == '__main__':
    run()
