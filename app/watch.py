import asyncio
import collections
import http.server
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socketserver
import subprocess
import threading
import time

import relay
from debug_event import event

class Records(collections.deque):
    def appendleft(self, row):
        while len(row) < 5:
            row.append('')
        if len(row) == 5:
            row.append({})
        row[5]['id'] = secrets.token_hex(6)
        super().appendleft(row)


rows = Records(maxlen=300)
state = Path(os.environ['TRIM_PKGVAR'])
config = state / 'settings.json'
os.umask(0o077)
if not config.exists():
    config.write_text(json.dumps(dict(password=secrets.token_urlsafe(24)), indent=2))
settings = json.loads(config.read_text())
if len(settings['password'])<16:
    raise ValueError('Invalid proxy password')
restore = state / 'restore.json'
if restore.exists():
    rows.extend(json.loads(restore.read_text()))
    restore.unlink()


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def route(self):
        path = self.path.split('?', 1)[0]
        if isinstance(self.server, Gateway):
            prefix = '/app/mobilewatch'
            if path == prefix:
                return '/'
            if path.startswith(prefix + '/'):
                return path[len(prefix):]
        return path

    def valid(self):
        if isinstance(self.server, Gateway):
            return self.route() in ('/', '/data', '/clear')
        return (self.client_address[0]=='127.0.0.1' and self.path=='/event'
                and self.headers.get('Host') in ('127.0.0.1:28889','localhost:28889'))

    def do_POST(self):
        if not self.valid():
            return self.send_error(403)
        action = self.headers.get('X-Watch-Action')
        if self.route() == '/clear' and action == 'clear':
            rows.clear()
        elif self.path == '/event' and action == 'event' and not isinstance(self.server, Gateway):
            try:
                size = int(self.headers.get('Content-Length','0'))
                if not 0 < size <= 16384:
                    return self.send_error(413)
                self.connection.settimeout(3)
                rows.appendleft(event(json.loads(self.rfile.read(size))))
            except (KeyError,TypeError,ValueError,AttributeError,RecursionError,TimeoutError):
                return self.send_error(400)
        else:
            return self.send_error(403)
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        if not self.valid():
            return self.send_error(403)
        path = self.route()
        if path not in ('/','/data'):
            return self.send_error(404)
        api = path=='/data'
        body = json.dumps(list(rows.copy())).encode() if api else Path('index.html').read_bytes()
        self.send_response(200)
        self.send_header('Content-Type',('application/json' if api else 'text/html')+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','SAMEORIGIN' if isinstance(self.server, Gateway) else 'DENY')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Gateway(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):
        import socketserver
        socketserver.TCPServer.server_bind(self)
        self.server_name,self.server_port = self.server_address[:2]


def run():
    cfg = json.loads(Path('proxy-template.json').read_text())
    cfg['inbounds'][0]['password'] = settings['password']
    cfg['inbounds'][0]['listen_port'] = settings.get('proxyPort',28888)
    cfg['route']['rules'][2]['ip_cidr'].extend(settings.get('block',[]))
    for row in Path('/proc/net/if_inet6').read_text().splitlines():
        address = ipaddress.IPv6Address(int(row.split()[0],16))
        if address.is_global:
            cfg['route']['rules'][2]['ip_cidr'].append(str(ipaddress.ip_network((address,64),strict=False)))
    servers = [Server(('127.0.0.1',28889),Page)]
    # fnOS authenticates the session before passing requests to this socket.
    sock_path = Path('mobilewatch.sock')
    if sock_path.is_socket():
        sock_path.unlink()
    servers.append(Gateway(str(sock_path.absolute()), Page))
    sock_path.chmod(0o666)
    for server in servers:
        threading.Thread(target=server.serve_forever,daemon=True).start()
    thread=threading.Thread(target=lambda:asyncio.run(relay.serve(rows)),daemon=True)
    thread.start()
    proc = subprocess.Popen(['./sing-box','run','-c','stdin'],stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace')
    signal.signal(signal.SIGTERM,lambda *_:proc.terminate())
    try:
        proc.stdin.write(json.dumps(cfg))
        proc.stdin.close()
        for line in proc.stdout:
            line=re.sub(r'\x1b\[[0-9;]*m','',line)
            m=re.search(r'inbound (?:packet )?connection to ([a-zA-Z0-9_.:\[\]-]+):(\d+)',line)
            if m:
                udp = 'inbound packet connection to ' in line
                if udp or m.group(2)!='80':
                    rows.appendleft([time.strftime('%H:%M:%S'), *m.groups(), '', '',
                                     {'transport': 'UDP' if udp else 'TCP'}])
            if not thread.is_alive():
                raise RuntimeError('HTTP relay stopped')
        raise SystemExit(proc.wait())
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()


if __name__=='__main__':
    run()
