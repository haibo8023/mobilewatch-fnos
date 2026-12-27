import asyncio
import collections
from pathlib import Path
import gzip
import h11
import json
import os
import tempfile
import threading
import unittest

from app import relay


class Queue(collections.deque):
    def __init__(self):
        super().__init__()
        self.lock = threading.RLock()


async def send(connection, writer, item):
    data = connection.send(item)
    if data:
        writer.write(data)
        await writer.drain()


class RelayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        relay.rows = Queue()
        relay.body_root = Path(self.temporary.name)
        relay.settings = {'maxBodyBytes': 1024}
        self.upstream_requests = []

        async def upstream(reader, writer):
            connection = h11.Connection(h11.SERVER)
            try:
                while True:
                    request = await relay.event(connection, reader)
                    if not isinstance(request, h11.Request):
                        return
                    body = b''
                    target = request.target.decode()
                    if any(key.lower() == b'expect' and value.lower() == b'100-continue'
                           for key, value in request.headers):
                        await send(connection, writer, h11.InformationalResponse(status_code=100, headers=[]))
                    if target == '/early':
                        payload = b'early'
                        await send(connection, writer, h11.Response(
                            status_code=413,
                            headers=[('Content-Length', str(len(payload))), ('Connection', 'close')]))
                        await send(connection, writer, h11.Data(data=payload))
                        await send(connection, writer, h11.EndOfMessage())
                        return
                    while True:
                        item = await relay.event(connection, reader)
                        if isinstance(item, h11.Data):
                            body += item.data
                        if isinstance(item, h11.EndOfMessage):
                            break
                    self.upstream_requests.append((target, body, request.headers))
                    if target == '/first':
                        payload = gzip.compress(json.dumps({'ok': True, 'text': '完整响应'}).encode())
                        headers = [('Content-Type', 'application/json; charset=utf-8'),
                                   ('Content-Encoding', 'gzip'), ('Set-Cookie', 'a=1; HttpOnly'),
                                   ('Set-Cookie', 'b=2; Secure'), ('Content-Length', str(len(payload)))]
                    else:
                        payload = body
                        headers = [('Content-Type', 'application/octet-stream'),
                                   ('Content-Length', str(len(payload)))]
                    await send(connection, writer, h11.Response(status_code=200, headers=headers))
                    await send(connection, writer, h11.Data(data=payload))
                    await send(connection, writer, h11.EndOfMessage())
                    connection.start_next_cycle()
            except (h11.RemoteProtocolError, ConnectionError):
                return
            finally:
                writer.close()

        self.upstream_server = await asyncio.start_server(upstream, '127.0.0.1', 0)
        upstream_port = self.upstream_server.sockets[0].getsockname()[1]

        async def proxy(reader, writer):
            remote_reader, remote_writer = await asyncio.open_connection('127.0.0.1', upstream_port)
            try:
                await relay.proxy_http(reader, writer, remote_reader, remote_writer,
                                       'example.test', 80, False)
            finally:
                remote_writer.close()
                writer.close()

        self.proxy_server = await asyncio.start_server(proxy, '127.0.0.1', 0)
        self.proxy_port = self.proxy_server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.proxy_server.close()
        self.upstream_server.close()
        await self.proxy_server.wait_closed()
        await self.upstream_server.wait_closed()
        self.temporary.cleanup()

    async def test_keepalive_bodies_headers_and_capture_limit(self):
        reader, writer = await asyncio.open_connection('127.0.0.1', self.proxy_port)
        connection = h11.Connection(h11.CLIENT)

        await send(connection, writer, h11.Request(method='GET', target='/first',
                                                  headers=[('Host', 'example.test')]))
        await send(connection, writer, h11.EndOfMessage())
        response = await relay.event(connection, reader)
        self.assertIsInstance(response, h11.Response)
        compressed = b''
        while True:
            item = await relay.event(connection, reader)
            if isinstance(item, h11.Data):
                compressed += item.data
            if isinstance(item, h11.EndOfMessage):
                break
        self.assertEqual(json.loads(gzip.decompress(compressed))['text'], '完整响应')
        connection.start_next_cycle()

        payload = b'x' * 2000
        await send(connection, writer, h11.Request(
            method='POST', target='/echo',
            headers=[('Host', 'example.test'), ('Content-Length', str(len(payload)))]))
        await send(connection, writer, h11.Data(data=payload))
        await send(connection, writer, h11.EndOfMessage())
        response = await relay.event(connection, reader)
        self.assertEqual(response.status_code, 200)
        echoed = b''
        while True:
            item = await relay.event(connection, reader)
            if isinstance(item, h11.Data):
                echoed += item.data
            if isinstance(item, h11.EndOfMessage):
                break
        self.assertEqual(echoed, payload, 'capture truncation must not truncate forwarding')
        writer.close()
        await writer.wait_closed()

        self.assertEqual(len(relay.rows), 2, 'one row per request, not per TCP connection')
        latest = relay.rows[0][5]
        first = relay.rows[1][5]
        self.assertEqual(latest['requestBodyMeta']['size'], 2000)
        self.assertEqual(latest['requestBodyMeta']['stored'], 1024)
        self.assertTrue(latest['requestBodyMeta']['truncated'])
        self.assertTrue(latest['responseBodyMeta']['truncated'])
        self.assertEqual(first['url'], 'http://example.test/first')
        self.assertEqual(len([x for x in first['responseHeaders'] if x[0].lower() == 'set-cookie']), 2)
        body_path = relay.body_root / (first['id'] + '-response.bin')
        preview, decoded = relay.read_preview(body_path, 'gzip')
        self.assertTrue(decoded)
        self.assertEqual(json.loads(preview)['text'], '完整响应')

    async def test_local_ca_and_host_certificate(self):
        state = Path(self.temporary.name) / 'security'
        security = relay.Security(state)
        self.assertTrue(security.ca_cert.subject)
        security.context('example.com')
        certificates = [path for path in (state / 'ca').glob('leaf-*.pem')
                        if path.name != 'leaf-key.pem']
        self.assertEqual(len(certificates), 1)
        from cryptography import x509
        certificate = x509.load_pem_x509_certificate(certificates[0].read_bytes())
        san = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        self.assertEqual(san.value.get_values_for_type(x509.DNSName), ['example.com'])
        self.assertFalse(certificate.extensions.get_extension_for_class(
            x509.BasicConstraints).value.ca)
        if os.name == 'posix':
            self.assertEqual((state / 'ca' / 'ca-key.pem').stat().st_mode & 0o077, 0)

    async def test_expect_continue(self):
        reader, writer = await asyncio.open_connection('127.0.0.1', self.proxy_port)
        connection = h11.Connection(h11.CLIENT)
        await send(connection, writer, h11.Request(
            method='POST', target='/expect',
            headers=[('Host', 'example.test'), ('Content-Length', '4'),
                     ('Expect', '100-continue')]))
        interim = await asyncio.wait_for(relay.event(connection, reader), 3)
        self.assertIsInstance(interim, h11.InformationalResponse)
        self.assertEqual(interim.status_code, 100)
        await send(connection, writer, h11.Data(data=b'test'))
        await send(connection, writer, h11.EndOfMessage())
        response = await asyncio.wait_for(relay.event(connection, reader), 3)
        self.assertEqual(response.status_code, 200)
        while not isinstance(await relay.event(connection, reader), h11.EndOfMessage):
            pass
        writer.close()
        await writer.wait_closed()
        self.assertIn(('/expect', b'test', self.upstream_requests[0][2]), self.upstream_requests)
        self.assertNotIn('error', relay.rows[0][5])

    async def test_early_final_response_cancels_upload(self):
        reader, writer = await asyncio.open_connection('127.0.0.1', self.proxy_port)
        connection = h11.Connection(h11.CLIENT)
        await send(connection, writer, h11.Request(
            method='POST', target='/early',
            headers=[('Host', 'example.test'), ('Content-Length', '100000')]))
        await send(connection, writer, h11.Data(data=b'abc'))
        response = await asyncio.wait_for(relay.event(connection, reader), 3)
        self.assertEqual(response.status_code, 413)
        payload = b''
        while True:
            item = await relay.event(connection, reader)
            if isinstance(item, h11.Data):
                payload += item.data
            if isinstance(item, h11.EndOfMessage):
                break
        self.assertEqual(payload, b'early')
        writer.close()
        await writer.wait_closed()
        self.assertTrue(relay.rows[0][5]['earlyResponse'])

    def test_template_blocked_rule_is_found_without_fixed_index(self):
        config = json.loads((Path(__file__).parent / 'app/proxy-template.json').read_text())
        rule = next(rule for rule in config['route']['rules'] if 'ip_cidr' in rule)
        self.assertIn('100.64.0.0/10', rule['ip_cidr'])
        self.assertEqual(config['route']['rules'][0]['action'], 'sniff')

    def test_legacy_tls_is_scoped_to_configured_domains(self):
        self.assertTrue(relay.domain_matches('api.spdbccc.com.cn', ['*.spdbccc.com.cn']))
        self.assertTrue(relay.domain_matches('spdbccc.com.cn', ['*.spdbccc.com.cn']))
        self.assertFalse(relay.domain_matches('spdbccc.com.cn.evil.example', ['*.spdbccc.com.cn']))
        self.assertFalse(relay.domain_matches('example.com', ['*.spdbccc.com.cn']))
        self.assertEqual(relay.legacy_tls.verify_mode, relay.ssl.CERT_REQUIRED)
        self.assertTrue(relay.legacy_tls.check_hostname)
        self.assertTrue(relay.legacy_tls.options & getattr(relay.ssl, 'OP_LEGACY_SERVER_CONNECT', 0x4))
        self.assertFalse(relay.remote_tls.options & getattr(relay.ssl, 'OP_LEGACY_SERVER_CONNECT', 0x4))

    def test_domain_settings_normalization(self):
        self.assertEqual(relay.normalize_domains([
            ' Example.COM. ', 'example.com', '*.spdbccc.com.cn', 'xn--fiq228c.example',
        ]), ['example.com', '*.spdbccc.com.cn', 'xn--fiq228c.example'])
        for invalid in ('', '*', 'bad..example', '*.bad..example', 'a_b.example',
                        'example.com/path', '-bad.example', 'bad-.example'):
            with self.assertRaises(ValueError, msg=invalid):
                relay.normalize_domains([invalid])
        with self.assertRaises(ValueError):
            relay.normalize_domains('example.com')


if __name__ == '__main__':
    unittest.main()
