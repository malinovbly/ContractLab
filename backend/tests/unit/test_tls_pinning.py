import asyncio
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

from contractlab.adapters.transport import SafeTransport, TargetPolicy, validate_target
from contractlab.domain.openapi import InputError


def test_real_pinned_connection_preserves_dns_host_sni_and_ignores_rebound_dns(
    tmp_path, monkeypatch
):
    name = "pinned.contractlab.test"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    identity = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(identity)
        .issuer_name(identity)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(minutes=1))
        .not_valid_after(datetime.now(UTC) + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_file = tmp_path / "certificate.pem"
    key_file = tmp_path / "key.pem"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    sni = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = json.dumps({"host": self.headers["Host"]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_file, key_file)
    context.set_servername_callback(lambda sock, hostname, ctx: sni.append(hostname))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    original = socket.getaddrinfo
    lookups = []

    def rebound(host, port, *args, **kwargs):
        lookups.append(host)
        if host == name:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]
        return original(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", rebound)
    client = SafeTransport(
        [TargetPolicy(f"https://127.0.0.1:{port}", "/", ("127.0.0.1",), True)],
        mode="test",
        demo_ports={port},
        tls_context=ssl.create_default_context(cafile=str(cert_file)),
    )
    try:
        with pytest.raises(InputError):
            validate_target(
                f"https://{name}:{port}", client.policies, mode="test", demo_ports={port}
            )
        response = asyncio.run(
            client._exchange(
                f"https://{name}:{port}/ok", "127.0.0.1", None, None, 1048576, time.monotonic()
            )
        )
        assert response.status == 200 and response.body["host"] == f"{name}:{port}"
        assert sni == [name] and name not in lookups
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
