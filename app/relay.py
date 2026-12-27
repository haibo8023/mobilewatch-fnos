"""SOCKS5 HTTP/HTTPS relay with per-request capture and local TLS inspection."""
import asyncio
import collections
import datetime
import gzip
import hashlib
import h11
import ipaddress
import os
from pathlib import Path
import socket
import ssl
import threading
import time
import zlib

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

rows = None
body_root = None
settings = None
security = None
blocked_networks = []
remote_tls = ssl.create_default_context()
remote_tls.set_alpn_protocols(['http/1.1'])
# OpenSSL 3 rejects pre-RFC5746 servers by default. This separate context
# retains normal certificate and hostname verification and is used only for
# explicitly configured legacy hosts.
legacy_tls = ssl.create_default_context()
legacy_tls.set_alpn_protocols(['http/1.1'])
legacy_tls.options |= getattr(ssl, 'OP_LEGACY_SERVER_CONNECT', 0x4)


def header_list(headers):
    return [[key.decode('latin1'), value.decode('latin1')] for key, value in headers]


def header(headers, name):
    name = name.lower().encode()
    return next((value.decode('latin1') for key, value in headers
                 if key.lower() == name), '')


def pem_key(key):
    return key.private_bytes(serialization.Encoding.PEM,
                             serialization.PrivateFormat.TraditionalOpenSSL,
                             serialization.NoEncryption())


class Security:
    """Persistent local CA and an in-memory cache of per-host TLS contexts."""

    def __init__(self, state):
        self.directory = state / 'ca'
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.ca_key_path = self.directory / 'ca-key.pem'
        self.ca_cert_path = self.directory / 'mobilewatch-ca.cer'
        self.leaf_key_path = self.directory / 'leaf-key.pem'
        self.contexts = collections.OrderedDict()
        self.lock = threading.Lock()
        self._load_or_create_ca()
        if self.leaf_key_path.exists():
            self.leaf_key = serialization.load_pem_private_key(
                self.leaf_key_path.read_bytes(), password=None)
        else:
            self.leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            self.leaf_key_path.write_bytes(pem_key(self.leaf_key))
            self.leaf_key_path.chmod(0o600)

    def _load_or_create_ca(self):
        if self.ca_key_path.exists() and self.ca_cert_path.exists():
            self.ca_key = serialization.load_pem_private_key(
                self.ca_key_path.read_bytes(), password=None)
            self.ca_cert = x509.load_pem_x509_certificate(self.ca_cert_path.read_bytes())
            return
        if self.ca_key_path.exists() or self.ca_cert_path.exists():
            raise RuntimeError('CA key/certificate pair is incomplete')
        self.ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = datetime.datetime.now(datetime.timezone.utc)
        name = x509.Name([
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Mobile Watch'),
            x509.NameAttribute(NameOID.COMMON_NAME, 'Mobile Watch Local CA'),
        ])
        self.ca_cert = (x509.CertificateBuilder()
                        .subject_name(name).issuer_name(name)
                        .public_key(self.ca_key.public_key())
                        .serial_number(x509.random_serial_number())
                        .not_valid_before(now - datetime.timedelta(days=1))
                        .not_valid_after(now + datetime.timedelta(days=3650))
                        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                        .add_extension(x509.SubjectKeyIdentifier.from_public_key(
                            self.ca_key.public_key()), critical=False)
                        .add_extension(x509.KeyUsage(
                            digital_signature=True, key_encipherment=False,
                            content_commitment=False, data_encipherment=False,
                            key_agreement=False, key_cert_sign=True, crl_sign=True,
                            encipher_only=False, decipher_only=False), critical=True)
                        .sign(self.ca_key, hashes.SHA256()))
        self.ca_key_path.write_bytes(pem_key(self.ca_key))
        self.ca_key_path.chmod(0o600)
        self.ca_cert_path.write_bytes(self.ca_cert.public_bytes(serialization.Encoding.PEM))
        self.ca_cert_path.chmod(0o600)

    def context(self, host):
        host = host.strip('[]').rstrip('.').lower()
        with self.lock:
            if host in self.contexts:
                self.contexts.move_to_end(host)
                return self.contexts[host]
            try:
                address = ipaddress.ip_address(host)
                san = x509.IPAddress(address)
                common_name = str(address)
            except ValueError:
                san = x509.DNSName(host)
                common_name = host[:64]
            now = datetime.datetime.now(datetime.timezone.utc)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
            cert = (x509.CertificateBuilder().subject_name(name)
                    .issuer_name(self.ca_cert.subject)
                    .public_key(self.leaf_key.public_key())
                    .serial_number(x509.random_serial_number())
                    .not_valid_before(now - datetime.timedelta(days=1))
                    .not_valid_after(now + datetime.timedelta(days=397))
                    .add_extension(x509.SubjectAlternativeName([san]), critical=False)
                    .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                                   critical=False)
                    .add_extension(x509.KeyUsage(
                        digital_signature=True, key_encipherment=True,
                        content_commitment=False, data_encipherment=False,
                        key_agreement=False, key_cert_sign=False, crl_sign=False,
                        encipher_only=False, decipher_only=False), critical=True)
                    .sign(self.ca_key, hashes.SHA256()))
            digest = hashlib.sha256(host.encode('idna')).hexdigest()[:24]
            cert_path = self.directory / ('leaf-' + digest + '.pem')
            cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            cert_path.chmod(0o600)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.set_alpn_protocols(['http/1.1'])
            context.load_cert_chain(cert_path, self.leaf_key_path)
            self.contexts[host] = context
            if len(self.contexts) > 256:
                self.contexts.popitem(last=False)
            return context


class BodyCapture:
    """Stream a body to private storage while retaining a bounded preview file."""

    def __init__(self, record_id, side, headers):
        self.path = body_root / (record_id + '-' + side + '.bin')
        self.file = None
        self.size = 0
        self.stored = 0
        self.truncated = False
        self.failed = False
        self.limit = max(1024, int(settings.get('maxBodyBytes', 64 * 1024 * 1024)))
        self.hash = hashlib.sha256()
        self.content_type = header(headers, 'content-type')
        self.content_encoding = header(headers, 'content-encoding')

    def write(self, data):
        if not data:
            return
        self.size += len(data)
        self.hash.update(data)
        if self.failed:
            return
        try:
            if self.file is None:
                self.file = self.path.open('wb')
            count = min(len(data), max(0, self.limit - self.stored))
            if count:
                self.file.write(data[:count])
                self.stored += count
            self.truncated = self.stored < self.size
        except OSError:
            self.failed = True

    def close(self):
        if self.file:
            self.file.close()
            self.file = None

    def metadata(self):
        return {
            'size': self.size,
            'stored': self.stored,
            'truncated': self.truncated,
            'available': self.stored > 0 and not self.failed,
            'sha256': self.hash.hexdigest(),
            'contentType': self.content_type,
            'contentEncoding': self.content_encoding,
        }


def read_preview(path, content_encoding='', limit=1024 * 1024):
    """Read a bounded body preview, decoding common content encodings."""
    encoding = content_encoding.lower().strip()
    if encoding in ('', 'identity'):
        with path.open('rb') as source:
            return source.read(limit), False
    if encoding == 'gzip':
        with gzip.open(path, 'rb') as source:
            return source.read(limit), True
    if encoding == 'deflate':
        raw = path.read_bytes()
        try:
            data = zlib.decompressobj().decompress(raw, limit)
        except zlib.error:
            data = zlib.decompressobj(-zlib.MAX_WBITS).decompress(raw, limit)
        return data[:limit], True
    raise ValueError('Unsupported content encoding: ' + encoding)


async def event(connection, reader):
    while True:
        item = connection.next_event()
        if item is not h11.NEED_DATA:
            return item
        data = await asyncio.wait_for(reader.read(65536), 180)
        connection.receive_data(data)


async def send(connection, writer, item):
    data = connection.send(item)
    if data:
        writer.write(data)
        await writer.drain()


async def raw_pipe(source, destination):
    try:
        while data := await asyncio.wait_for(source.read(65536), 180):
            destination.write(data)
            await destination.drain()
    except (asyncio.TimeoutError, ConnectionError, ssl.SSLError):
        pass
    finally:
        try:
            destination.write_eof()
        except (OSError, RuntimeError):
            pass


async def raw_tunnel(client_reader, client_writer, remote_reader, remote_writer,
                     initial=b'', remote_initial=b''):
    if initial:
        remote_writer.write(initial)
        await remote_writer.drain()
    if remote_initial:
        client_writer.write(remote_initial)
        await client_writer.drain()
    await asyncio.gather(raw_pipe(client_reader, remote_writer),
                         raw_pipe(remote_reader, client_writer))


def request_url(request, host, port, encrypted):
    target = request.target.decode('latin1')
    if target.startswith(('http://', 'https://')):
        return target
    authority = header(request.headers, 'host') or host
    if ':' not in authority and ((encrypted and port != 443) or (not encrypted and port != 80)):
        authority += ':' + str(port)
    scheme = 'https' if encrypted else 'http'
    if target == '*':
        return scheme + '://' + authority + '/*'
    return scheme + '://' + authority + (target if target.startswith('/') else '/' + target)


async def proxy_http(client_reader, client_writer, remote_reader, remote_writer,
                     host, port, encrypted):
    client = h11.Connection(h11.SERVER)
    remote = h11.Connection(h11.CLIENT)
    while True:
        request = await event(client, client_reader)
        if not isinstance(request, h11.Request):
            return
        record_id = os.urandom(6).hex()
        method = request.method.decode('ascii', 'replace')
        info = {
            'id': record_id,
            'transport': 'TCP',
            'protocol': 'HTTPS' if encrypted else 'HTTP',
            'method': method,
            'url': request_url(request, host, port, encrypted),
            'target': request.target.decode('latin1'),
            'httpVersion': request.http_version.decode('ascii'),
            'requestHeaders': header_list(request.headers),
            'startedAt': time.time(),
        }
        row = [time.strftime('%H:%M:%S'), host, str(port), method, '', info]
        rows.appendleft(row)
        request_body = BodyCapture(record_id, 'request', request.headers)
        response_body = None
        upload_task = None
        response_task = None
        started = time.monotonic()

        async def upload():
            try:
                while True:
                    item = await event(client, client_reader)
                    if isinstance(item, h11.Data):
                        request_body.write(item.data)
                    await send(remote, remote_writer, item)
                    if isinstance(item, h11.EndOfMessage):
                        return
            finally:
                with rows.lock:
                    info['requestBodyMeta'] = request_body.metadata()
                request_body.close()

        async def download():
            nonlocal response_body
            try:
                while True:
                    item = await event(remote, remote_reader)
                    if isinstance(item, h11.InformationalResponse):
                        await send(client, client_writer, item)
                        continue
                    if not isinstance(item, h11.Response):
                        raise h11.RemoteProtocolError('Expected an HTTP response')
                    with rows.lock:
                        row[4] = str(item.status_code)
                        info.update(status=item.status_code,
                                    reason=item.reason.decode('latin1'),
                                    responseHeaders=header_list(item.headers),
                                    headerMs=round((time.monotonic() - started) * 1000, 1))
                    response_body = BodyCapture(record_id, 'response', item.headers)
                    await send(client, client_writer, item)
                    if item.status_code == 101 or (method == 'CONNECT' and 200 <= item.status_code < 300):
                        info['upgraded'] = True
                        return 'upgrade'
                    break
                while True:
                    item = await event(remote, remote_reader)
                    if isinstance(item, h11.Data):
                        response_body.write(item.data)
                    await send(client, client_writer, item)
                    if isinstance(item, h11.EndOfMessage):
                        return 'response'
            finally:
                if response_body:
                    with rows.lock:
                        info['responseBodyMeta'] = response_body.metadata()
                    response_body.close()
                with rows.lock:
                    info['durationMs'] = round((time.monotonic() - started) * 1000, 1)

        try:
            await send(remote, remote_writer, request)
            upload_task = asyncio.create_task(upload())
            response_task = asyncio.create_task(download())
            done, _ = await asyncio.wait((upload_task, response_task),
                                         return_when=asyncio.FIRST_COMPLETED)
            if upload_task in done and not response_task.done():
                await upload_task
                outcome = await response_task
            else:
                outcome = await response_task
                if not upload_task.done():
                    # An early final response means the upload and connection cannot be reused.
                    info['earlyResponse'] = True
                    upload_task.cancel()
                    await asyncio.gather(upload_task, return_exceptions=True)
                    return
                await upload_task
            if outcome == 'upgrade':
                initial = client.trailing_data[0]
                remote_initial = remote.trailing_data[0]
                await raw_tunnel(client_reader, client_writer,
                                 remote_reader, remote_writer, initial, remote_initial)
                return
            if (client.our_state is h11.MUST_CLOSE or client.their_state is h11.MUST_CLOSE
                    or remote.our_state is h11.MUST_CLOSE or remote.their_state is h11.MUST_CLOSE):
                return
            client.start_next_cycle()
            remote.start_next_cycle()
        except Exception as exc:
            with rows.lock:
                info['error'] = type(exc).__name__ + ': ' + str(exc)[:240]
                info['durationMs'] = round((time.monotonic() - started) * 1000, 1)
            return
        finally:
            for task in (upload_task, response_task):
                if task and not task.done():
                    task.cancel()
            await asyncio.gather(*(task for task in (upload_task, response_task) if task),
                                 return_exceptions=True)
            request_body.close()
            if response_body:
                response_body.close()


def domain_matches(host, patterns):
    host = host.lower().rstrip('.')
    for item in patterns:
        if not isinstance(item, str):
            continue
        item = item.strip().lower().rstrip('.')
        if item.startswith('*.'):
            item = item[2:]
        if item and (host == item or host.endswith('.' + item)):
            return True
    return False


def normalize_domains(values):
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError('Expected at most 100 domain patterns')
    result = []
    for item in values:
        if not isinstance(item, str):
            raise ValueError('Domain pattern must be a string')
        item = item.strip().lower().rstrip('.')
        wildcard = item.startswith('*.')
        if wildcard:
            item = item[2:]
        if not item or '*' in item or len(item) > 253:
            raise ValueError('Invalid domain pattern')
        item = item.encode('idna').decode('ascii')
        labels = item.split('.')
        if any(not label or len(label) > 63 or not label[0].isalnum()
               or not label[-1].isalnum()
               or any(not (char.isalnum() or char == '-') for char in label)
               for label in labels):
            raise ValueError('Invalid domain pattern: ' + item)
        item = ('*.' if wildcard else '') + item
        if item not in result:
            result.append(item)
    return result


def bypass(host):
    return domain_matches(host, settings.get('httpsBypass', []))


def legacy_server(host):
    return domain_matches(host, settings.get('legacyTlsDomains', []))


def allowed_address(value):
    address = ipaddress.ip_address(value)
    if not address.is_global or address.is_multicast:
        return False
    return not any(address in network for network in blocked_networks)


async def client(reader, writer):
    remote_writer = None
    row = None
    try:
        async with asyncio.timeout(15):
            read = reader.readexactly
            version, count = await read(2)
            if version != 5 or 0 not in await read(count):
                return
            writer.write(b'\x05\x00')
            await writer.drain()
            if await read(3) != b'\x05\x01\x00':
                return
            kind = (await read(1))[0]
            if kind == 3:
                host = (await read((await read(1))[0])).decode('idna')
            elif kind in (1, 4):
                host = str(ipaddress.ip_address(await read(4 if kind == 1 else 16)))
            else:
                return
            port = int.from_bytes(await read(2), 'big')
            if port not in (80, 443):
                return
            encrypted = port == 443
            inspect_tls = encrypted and settings.get('httpsDecrypt', True) and not bypass(host)
            addresses = await asyncio.get_running_loop().getaddrinfo(
                host, port, type=socket.SOCK_STREAM)
            address = next(item[4][0] for item in addresses if allowed_address(item[4][0]))
            upstream_tls = legacy_tls if inspect_tls and legacy_server(host) else remote_tls
            remote_reader, remote_writer = await asyncio.open_connection(
                address, port,
                ssl=upstream_tls if inspect_tls else None,
                server_hostname=host if inspect_tls else None)
            # Prepare the leaf before the SOCKS reply. Otherwise the ClientHello can
            # arrive in StreamReader's buffer while the certificate is generated,
            # and start_tls() will wait forever for bytes it cannot see.
            context = await asyncio.to_thread(security.context, host) if inspect_tls else None
            writer.write(b'\x05\x00\x00\x01' + bytes(6))
            await writer.drain()
            if inspect_tls:
                await writer.start_tls(context, ssl_handshake_timeout=30)
        if encrypted and not inspect_tls:
            info = {'transport': 'TCP', 'protocol': 'HTTPS',
                    'encrypted': True, 'httpsDecrypt': False}
            row = [time.strftime('%H:%M:%S'), host, str(port), '', '', info]
            rows.appendleft(row)
            await raw_tunnel(reader, writer, remote_reader, remote_writer)
        else:
            await proxy_http(reader, writer, remote_reader, remote_writer,
                             host, port, encrypted)
    except Exception as exc:
        if row is None and 'host' in locals():
            row = [time.strftime('%H:%M:%S'), host, str(port), '', '',
                   {'transport': 'TCP', 'protocol': 'HTTPS' if port == 443 else 'HTTP',
                    'httpsDecrypt': bool(locals().get('inspect_tls'))}]
            rows.appendleft(row)
        if row:
            with rows.lock:
                row[5]['error'] = type(exc).__name__ + ': ' + str(exc)[:240]
            print('Relay error for %s:%s: %s' % (host, port, repr(exc)), flush=True)
        if remote_writer is None:
            try:
                writer.write(b'\x05\x01\x00\x01' + bytes(6))
                await writer.drain()
            except (ConnectionError, OSError):
                pass
    finally:
        if remote_writer:
            remote_writer.close()
        writer.close()
        try:
            await writer.wait_closed()
        except (ConnectionError, OSError, ssl.SSLError):
            pass


async def serve(queue, state, config, blocked=()):
    global rows, body_root, settings, security, blocked_networks
    rows = queue
    body_root = state / 'bodies'
    body_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    settings = config
    blocked_networks = [ipaddress.ip_network(item) for item in blocked]
    security = Security(state)
    server = await asyncio.start_server(client, '127.0.0.1', 29884)
    await server.serve_forever()
