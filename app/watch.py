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
import socket
import subprocess
import threading
import time

import relay
from debug_event import event

rows = collections.deque(maxlen=300)
state = Path(os.environ['TRIM_PKGVAR'])
config = state / 'settings.json'
os.umask(0o077)
if not config.exists():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect(('1.1.1.1', 53))
        addr = sock.getsockname()[0]
    if not ipaddress.ip_address(addr).is_private:
        raise ValueError('Set a private LAN IP in settings.json')
    config.write_text(json.dumps(dict(lan=addr, clients=[str(ipaddress.ip_network(addr+'/24', strict=False))],
                                      password=secrets.token_urlsafe(24)), indent=2))
settings = json.loads(config.read_text())
lan = str(ipaddress.IPv4Address(settings['lan']))
allowed = [ipaddress.ip_network(n) for n in settings['clients']]
if not all(n.is_private for n in allowed) or len(settings['password'])<16:
    raise ValueError('Invalid client networks or proxy password')
restore = state / 'restore.json'
if restore.exists():
    rows.extend(json.loads(restore.read_text()))
    restore.unlink()


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def valid(self):
        addr = ipaddress.ip_address(self.client_address[0])
        host = self.headers.get('Host','')
        if host.count(':') != 1 or host.split(':')[0] not in [lan,'localhost','127.0.0.1',*settings.get('hosts',[])]:
            return False
        return addr.is_loopback or any(addr in n for n in allowed)

    def do_POST(self):
        if not self.valid():
            return self.send_error(403)
        action = self.headers.get('X-Watch-Action')
        if self.path == '/clear' and action == 'clear':
            rows.clear()
        elif self.path == '/event' and action == 'event' and self.client_address[0]=='127.0.0.1' and self.headers.get('Host') in ('127.0.0.1:28889','localhost:28889'):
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
        path = self.path.split('?')[0]
        if path not in ('/','/data'):
            return self.send_error(404)
        api = path=='/data'
        body = json.dumps(list(rows.copy())).encode() if api else Path('index.html').read_bytes()
        self.send_response(200)
        self.send_header('Content-Type',('application/json' if api else 'text/html')+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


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
    port = settings.get('webPort',28889)
    servers = [Server((host,port),Page) for host in ('127.0.0.1',lan)]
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
            if m and m.group(2)!='80':
                rows.appendleft([time.strftime('%H:%M:%S'),*m.groups()])
            if not thread.is_alive():
                raise RuntimeError('HTTP relay stopped')
        raise SystemExit(proc.wait())
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()


if __name__=='__main__':
    run()
