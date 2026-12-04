"""End-to-end MTProto checks using Telethon. Requires Telegram API credentials."""
from __future__ import annotations
import asyncio
import ipaddress
import socket
import time
from dataclasses import dataclass
from app.config import settings

@dataclass
class TestResult:
    success: bool
    latency_ms: float | None
    error: str | None = None


def _public_dns(server: str) -> bool:
    try:
        records = socket.getaddrinfo(server, None, type=socket.SOCK_STREAM)
        return bool(records) and all(ipaddress.ip_address(item[4][0]).is_global for item in records)
    except (OSError, ValueError):
        return False

async def test_mtproto(server: str, port: int, secret: str, timeout: float = 9.0) -> TestResult:
    if not settings.telegram_api_id or not settings.telegram_api_hash:
        return TestResult(False, None, "TELEGRAM_API_ID/HASH not configured")
    if not _public_dns(server):
        return TestResult(False, None, "Host does not resolve exclusively to public IP addresses")
    try:
        from telethon import TelegramClient, connection, functions
        from telethon.sessions import MemorySession
        if secret.lower().startswith("ee"):
            return TestResult(False, None, "FakeTLS (ee-secret) is not supported by the configured Telethon transport")
        transport = (connection.ConnectionTcpMTProxyRandomizedIntermediate
                     if secret.lower().startswith("dd")
                     else connection.ConnectionTcpMTProxyAbridged)
        client = TelegramClient(
            MemorySession(),
            settings.telegram_api_id,
            settings.telegram_api_hash,
            connection=transport,
            proxy=(server, port, secret),
            timeout=timeout,
            connection_retries=0,
            request_retries=0,
            auto_reconnect=False,
        )
        started = time.perf_counter()
        try:
            await asyncio.wait_for(client.connect(), timeout=timeout)
            if not client.is_connected():
                raise ConnectionError("Telethon did not establish a connection")
            await asyncio.wait_for(client(functions.help.GetConfigRequest()), timeout=timeout)
            latency = round((time.perf_counter() - started) * 1000, 1)
            return TestResult(True, latency)
        finally:
            await client.disconnect()
    except Exception as exc:
        return TestResult(False, None, f"{type(exc).__name__}: {str(exc)[:240]}")
