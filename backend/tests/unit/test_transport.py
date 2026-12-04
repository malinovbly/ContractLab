import asyncio
import ipaddress
import json
import socket
import ssl
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from contractlab.adapters.transport import SafeTransport, TargetPolicy, safe_path, validate_target
from contractlab.domain.openapi import InputError


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hits = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.hits.append(self.path)
        body = json.dumps({"ok": True, "host": self.headers["Host"]}).encode()
        status = 302 if self.path == "/redirect" else 200
        if self.path == "/large":
            body = b'{"data":"' + b"x" * 1048576 + b'"}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if self.path == "/redirect":
            self.send_header("Location", "/redirected")
        if self.path == "/encoded":
            self.send_header("Content-Encoding", "gzip")
        if self.path == "/headers":
            self.send_header("X-Large", "x" * 17000)
        self.end_headers()
        try:
            if self.path == "/slow":
                for byte in body:
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(0.05)
            else:
                self.wfile.write(body)
        except BrokenPipeError, ConnectionResetError, ssl.SSLError:
            pass


@pytest.fixture
def target():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join()


def transport(target, context=None):
    port = target.server_address[1]
    scheme = "https" if context else "http"
    url = f"{scheme}://127.0.0.1:{port}"
    return url, SafeTransport(
        [TargetPolicy(url, "/", ("127.0.0.1",), True)],
        mode="test",
        demo_ports={port},
        tls_context=context,
    )


def test_real_peer_host_and_redirect_off(target):
    base, client = transport(target)
    response = asyncio.run(client.get(base, "/ok"))
    assert response.status == 200 and response.body["host"] == base.removeprefix("http://")
    response = asyncio.run(client.get(base, "/redirect"))
    assert response.status == 302 and "/redirected" not in Handler.hits


@pytest.mark.parametrize(
    "path,code",
    [
        ("/large", "response_limit"),
        ("/encoded", "content_encoding"),
        ("/headers", "header_limit"),
        ("/slow", "request_deadline"),
    ],
)
def test_stream_caps_and_total_deadline(target, path, code):
    base, client = transport(target)
    started = time.monotonic()
    with pytest.raises(InputError) as error:
        asyncio.run(client.get(base, path, deadline=0.2 if path == "/slow" else 3))
    assert error.value.code == code
    if path == "/slow":
        assert time.monotonic() - started < 1


def test_all_dns_answers_are_checked(target, monkeypatch):
    base, client = transport(target)
    real = socket.getaddrinfo

    def poisoned(host, port, *args, **kwargs):
        return real(host, port, *args, **kwargs) + [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))
        ]

    monkeypatch.setattr(socket, "getaddrinfo", poisoned)
    with pytest.raises(InputError) as error:
        asyncio.run(client.get(base, "/ok"))
    assert error.value.code == "dns_not_allowed"


def test_tls_verification_uses_original_identity(target, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ContractLab synthetic TLS target")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(minutes=1))
        .not_valid_after(datetime.now(UTC) + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_file = tmp_path / "cert.pem"
    key_file = tmp_path / "key.pem"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert_file, key_file)
    target.socket = server_context.wrap_socket(target.socket, server_side=True)
    context = ssl.create_default_context(cafile=str(cert_file))
    base, client = transport(target, context)
    assert asyncio.run(client.get(base, "/ok")).status == 200
    untrusted = SafeTransport(client.policies, mode="test", demo_ports=client.demo_ports)
    with pytest.raises(InputError) as error:
        asyncio.run(untrusted.get(base, "/ok"))
    assert error.value.code == "target_transport"


@pytest.mark.parametrize(
    "path",
    [
        "//evil.example/",
        "/../secret",
        "/%2e%2e/secret",
        "/%252e%252e/secret",
        "/a%2fb",
        "/a\\b",
        "/a?x=1",
        "/https://evil",
        "/a#fragment",
    ],
)
def test_path_join_cannot_escape_origin_or_prefix(path):
    with pytest.raises(InputError):
        safe_path("http://127.0.0.1:9999/api", path)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:9000",
        "http://localhost:9000",
        "http://2130706433:9000",
        "http://[::1]:9000",
        "http://user:password@127.0.0.1:9000",
        "file:///tmp/x",
        "http://127.0.0.1:9000/#x",
    ],
)
def test_private_targets_never_gain_production_exception(url):
    policy = TargetPolicy("http://127.0.0.1:9000", "/", ("127.0.0.1",), True)
    with pytest.raises(InputError):
        validate_target(url, [policy], mode="production", demo_ports={9000})
