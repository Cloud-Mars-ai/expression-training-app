"""Real TLS loopback using a temporary certificate trusted only by this test."""
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
import runpy
import secrets
import socket
import ssl
import sys
import tempfile
import threading
import unittest
from zipfile import ZipFile

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'cloud')]
from build import DIST, VERSION
from run_server import create_server, http_app
from scripts.check_service import post, probe


class HttpsTests(unittest.TestCase):
    def test_probe_rejects_missing_credentials_or_non_https(self):
        for url, token in [('https://localhost/mcp', ''), ('http://localhost/mcp', 'test'),
                           ('https://localhost/mcp?invalid', 'test'), ('https://user@localhost/mcp', 'test')]:
            with self.assertRaises(ValueError):
                probe(url, token)

    def test_real_mcp_tls_probe_and_rpk_client(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = ec.generate_private_key(ec.SECP256R1())
            name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'localhost')])
            now = datetime.now(timezone.utc)
            cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                    .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
                    .not_valid_after(now + timedelta(hours=1))
                    .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address('127.0.0.1'))]), False)
                    .sign(key, hashes.SHA256()))
            crt, pem = root / 'test.crt', root / 'test.pem'
            crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption()))
            ctx = ssl.create_default_context(cafile=str(crt))
            token = secrets.token_hex(24)
            ready = threading.Event()

            class Server(uvicorn.Server):
                async def startup(self, sockets=None):
                    await super().startup(sockets)
                    ready.set()

            class SDK:
                def http_post(self, url, params=None, headers=None, body=None):
                    return post(url, headers, body, ctx)

            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                url = f'https://127.0.0.1:{sock.getsockname()[1]}/mcp'
                server = Server(uvicorn.Config(http_app(create_server(root), token), log_level='error', ws='none',
                                               ssl_keyfile=str(pem), ssl_certfile=str(crt)))
                thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
                thread.start()
                try:
                    self.assertTrue(ready.wait(10))
                    probe(url, token, ctx)
                    with self.assertRaisesRegex(RuntimeError, '401'):
                        probe(url, 'invalid', ctx)
                    with ZipFile(DIST / f'spaced-review-{VERSION}.rpk') as archive:
                        entry = runpy.run_path(archive.extract('main.py', tmp))
                    client = entry['McpHttpClient'](url, token, SDK())
                    self.assertTrue(client.configured())
                    result = client.call_tool('next_review', {'user_id': 'shiyu-qa-001'})
                    self.assertEqual(result['due_count'], 0)
                    self.assertEqual(result['recommended']['skill_id'], 'S2')
                finally:
                    server.should_exit = True
                    thread.join(5)
                    self.assertFalse(thread.is_alive())
