"""Pinned-IP HTTPX transport with verified Host/SNI and a total monotonic deadline."""

import asyncio
import ipaddress
import json
import re
import socket
import ssl
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx

from contractlab.domain.openapi import InputError

FORBIDDEN_HEADERS = {
    "host",
    "connection",
    "content-length",
    "transfer-encoding",
    "proxy-authorization",
    "accept-encoding",
    "cookie",
    "upgrade",
    "te",
    "trailer",
}


@dataclass(frozen=True)
class TargetPolicy:
    origin: str
    prefix: str
    ips: tuple[str, ...]
    demo: bool = False


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.fragment
    ):
        raise InputError("target_url", message="Требуется HTTP(S) URL без userinfo и fragment")
    if parts.hostname.endswith(".") or "\\" in url or any(ord(c) < 33 for c in url):
        raise InputError("target_url")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname.lower()
    return f"{parts.scheme}://{host}:{port}"


def validate_target(
    url: str, policies: list[TargetPolicy], *, mode: str, demo_ports: set[int]
) -> TargetPolicy:
    try:
        origin = origin_of(url)
        parts = urlsplit(url)
        if parts.query:
            raise InputError("target_query")
        for policy in policies:
            if origin != origin_of(policy.origin):
                continue
            prefix = policy.prefix.rstrip("/") or "/"
            path = parts.path or "/"
            if path != prefix and not path.startswith(prefix.rstrip("/") + "/"):
                continue
            if policy.demo:
                if (
                    mode not in {"demo", "test"}
                    or parts.hostname != "127.0.0.1"
                    or parts.port not in demo_ports
                ):
                    raise InputError("demo_target_forbidden")
            elif any(not ipaddress.ip_address(ip).is_global for ip in policy.ips):
                raise InputError("private_target")
            if not policy.ips:
                raise InputError("empty_ip_allowlist")
            return policy
    except (ValueError, UnicodeError) as exc:
        if isinstance(exc, InputError):
            raise
        raise InputError("target_url") from exc
    raise InputError("target_not_allowed", message="Цель отсутствует в администраторской allowlist")


def safe_path(base: str, path: str) -> str:
    if not path.startswith("/") or path.startswith("//") or len(path) > 2048:
        raise InputError("unsafe_path")
    decoded = path
    for _ in range(3):
        decoded_next = unquote(decoded)
        if decoded_next == decoded:
            break
        decoded = decoded_next
    if any(x in decoded for x in ["\\", "?", "#", "://", "//"]) or any(
        ord(c) < 32 for c in decoded
    ):
        raise InputError("unsafe_path")
    if any(part in {".", ".."} for part in decoded.split("/")):
        raise InputError("unsafe_path")
    if re.search(r"%(2f|5c|00|25)", path, re.I):
        raise InputError("encoded_path_separator")
    return base.rstrip("/") + path


@dataclass
class TargetResponse:
    status: int
    body: Any
    content_type: str
    elapsed_ms: int


class SafeTransport:
    def __init__(
        self,
        policies: list[TargetPolicy],
        *,
        mode: str,
        demo_ports: set[int],
        tls_context: ssl.SSLContext | None = None,
    ):
        self.policies, self.mode, self.demo_ports = policies, mode, demo_ports
        self.tls_context = tls_context or ssl.create_default_context()

    async def get(
        self,
        base: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        deadline: float = 10.0,
        body_cap: int = 1048576,
    ) -> TargetResponse:
        started = time.monotonic()
        if deadline <= 0:
            raise InputError("request_deadline")
        try:
            async with asyncio.timeout(min(deadline, 10)):
                policy = validate_target(
                    base, self.policies, mode=self.mode, demo_ports=self.demo_ports
                )
                final = safe_path(base, path)
                validate_target(
                    final.split("?", 1)[0],
                    self.policies,
                    mode=self.mode,
                    demo_ports=self.demo_ports,
                )
                parsed = urlsplit(final)
                hostname = parsed.hostname
                port = parsed.port or (443 if parsed.scheme == "https" else 80)
                addresses = await asyncio.to_thread(
                    socket.getaddrinfo, hostname, port, type=socket.SOCK_STREAM
                )
                ips = {str(ipaddress.ip_address(row[4][0])) for row in addresses}
                if not ips or not ips <= set(policy.ips):
                    raise InputError("dns_not_allowed")
                ip = sorted(ips)[0]
                request_headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
                for key, value in (headers or {}).items():
                    if (
                        key.lower() in FORBIDDEN_HEADERS
                        or not re.fullmatch(r"[A-Za-z0-9-]{1,100}", key)
                        or "\r" in value
                        or "\n" in value
                    ):
                        raise InputError("unsafe_header")
                    request_headers[key] = value
                host = parsed.netloc
                request_headers["Host"] = host
                url = httpx.URL(final).copy_with(host=ip)
                if query and (len(query) > 30 or len(json.dumps(query)) > 8192):
                    raise InputError("query_limit")
                async with httpx.AsyncClient(
                    trust_env=False,
                    follow_redirects=False,
                    verify=self.tls_context,
                    timeout=httpx.Timeout(5.0),
                    limits=httpx.Limits(max_connections=1),
                ) as client:
                    async with client.stream(
                        "GET",
                        url,
                        params=query,
                        headers=request_headers,
                        extensions={"sni_hostname": hostname},
                    ) as response:
                        stream = response.extensions.get("network_stream")
                        peer = stream.get_extra_info("server_addr") if stream else None
                        if not peer or str(ipaddress.ip_address(peer[0])) != ip:
                            raise InputError("peer_mismatch")
                        if sum(len(k) + len(v) for k, v in response.headers.raw) > 16384:
                            raise InputError("header_limit")
                        if (
                            response.headers.get("content-encoding", "identity").lower()
                            != "identity"
                        ):
                            raise InputError("content_encoding")
                        body = bytearray()
                        async for chunk in response.aiter_raw():
                            body.extend(chunk)
                            if len(body) > body_cap:
                                raise InputError("response_limit")
                        content_type = (
                            response.headers.get("content-type", "")
                            .split(";", 1)[0]
                            .strip()
                            .lower()
                        )
                        if response.status_code == 204 and not body:
                            data = None
                        elif content_type == "application/json":
                            try:
                                data = json.loads(
                                    body,
                                    parse_constant=lambda _: (_ for _ in ()).throw(
                                        ValueError("constant")
                                    ),
                                )
                            except (ValueError, UnicodeError, RecursionError) as exc:
                                raise InputError("invalid_response_json") from exc
                        else:
                            raise InputError("response_content_type")
                        return TargetResponse(
                            response.status_code,
                            data,
                            content_type,
                            int((time.monotonic() - started) * 1000),
                        )
        except TimeoutError as exc:
            raise InputError("request_deadline") from exc
        except httpx.HTTPError as exc:
            raise InputError("target_transport") from exc
