"""SyslogConnector: asyncio UDP/TCP syslog server.

Supports RFC 3164 (BSD), RFC 5424 (structured), and CEF-formatted
messages. Parsing is permissive: if a line does not match any known
format it is still forwarded as raw text with ``format: "unknown"``.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from typing import Any, Optional

from connectors.base import BaseConnector, ConnectorState

_RFC5424_RE = re.compile(
    r"^<(?P<pri>\d{1,3})>(?P<ver>\d)\s+(?P<ts>\S+)\s+(?P<host>\S+)\s+"
    r"(?P<app>\S+)\s+(?P<procid>\S+)\s+(?P<msgid>\S+)\s+(?P<rest>.*)$"
)
_RFC3164_RE = re.compile(
    r"^<(?P<pri>\d{1,3})>(?P<ts>[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+"
    r"(?P<host>\S+)\s+(?P<tag>[^:\[\s]+)(?:\[(?P<pid>\d+)\])?:?\s*(?P<msg>.*)$"
)
_CEF_RE = re.compile(
    r"CEF:(?P<ver>\d+)\|(?P<vendor>[^|]*)\|(?P<product>[^|]*)\|"
    r"(?P<pver>[^|]*)\|(?P<sig>[^|]*)\|(?P<name>[^|]*)\|(?P<sev>[^|]*)\|(?P<ext>.*)$"
)


def parse_syslog_line(line: str) -> dict[str, Any]:
    """Parse one syslog line into a structured dict.

    Never raises. Unknown formats yield ``{"format": "unknown", "message": line}``.
    """
    line = line.strip()
    if not line:
        return {"format": "empty", "message": ""}

    cef = _CEF_RE.search(line)
    if cef:
        ext_fields = _parse_cef_extension(cef.group("ext"))
        return {
            "format": "cef",
            "cef_version": cef.group("ver"),
            "vendor": cef.group("vendor"),
            "product": cef.group("product"),
            "product_version": cef.group("pver"),
            "signature_id": cef.group("sig"),
            "name": cef.group("name"),
            "severity": cef.group("sev"),
            "extension": ext_fields,
            "message": line,
        }

    m = _RFC5424_RE.match(line)
    if m:
        pri = int(m.group("pri"))
        return {
            "format": "rfc5424",
            "facility": pri >> 3,
            "severity_num": pri & 0x07,
            "version": m.group("ver"),
            "timestamp": m.group("ts"),
            "hostname": m.group("host"),
            "app_name": m.group("app"),
            "proc_id": m.group("procid"),
            "msg_id": m.group("msgid"),
            "message": m.group("rest"),
        }

    m = _RFC3164_RE.match(line)
    if m:
        pri = int(m.group("pri"))
        return {
            "format": "rfc3164",
            "facility": pri >> 3,
            "severity_num": pri & 0x07,
            "timestamp": m.group("ts"),
            "hostname": m.group("host"),
            "tag": m.group("tag"),
            "pid": m.group("pid"),
            "message": m.group("msg"),
        }

    return {"format": "unknown", "message": line}


def _parse_cef_extension(ext: str) -> dict[str, str]:
    """Parse CEF extension `key=value key2=value2` segment."""
    out: dict[str, str] = {}
    if not ext:
        return out
    # A key is a non-space token ending with '='; value extends until the
    # next ` key=` boundary. This handles spaces inside values.
    tokens = re.split(r"\s+(?=[A-Za-z0-9_]+=)", ext.strip())
    for tok in tokens:
        if "=" in tok:
            k, _, v = tok.partition("=")
            out[k.strip()] = v.strip()
    return out


class _UDPProtocol(asyncio.DatagramProtocol):
    def __init__(self, connector: "SyslogConnector") -> None:
        self._connector = connector

    def datagram_received(self, data: bytes, addr: tuple[Any, ...]) -> None:
        try:
            text = data.decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            return
        asyncio.create_task(self._connector._dispatch(text, peer=addr, transport="udp"))


class SyslogConnector(BaseConnector):
    name = "syslog"

    def __init__(
        self,
        handler,
        *,
        host: str = "0.0.0.0",
        udp_port: int = 514,
        tcp_port: int = 514,
        enable_udp: bool = True,
        enable_tcp: bool = True,
        name: Optional[str] = None,
    ) -> None:
        super().__init__(handler, name=name)
        self._host = host
        self._udp_port = udp_port
        self._tcp_port = tcp_port
        self._enable_udp = enable_udp
        self._enable_tcp = enable_tcp
        self._udp_transport: Optional[asyncio.DatagramTransport] = None
        self._tcp_server: Optional[asyncio.base_events.Server] = None

    async def start(self) -> None:
        self.status.state = ConnectorState.STARTING
        loop = asyncio.get_running_loop()
        try:
            if self._enable_udp:
                self._udp_transport, _ = await loop.create_datagram_endpoint(
                    lambda: _UDPProtocol(self),
                    local_addr=(self._host, self._udp_port),
                )
            if self._enable_tcp:
                self._tcp_server = await asyncio.start_server(
                    self._handle_tcp, host=self._host, port=self._tcp_port
                )
            self.status.state = ConnectorState.RUNNING
            self.status.extra = {
                "host": self._host,
                "udp_port": self._udp_port if self._enable_udp else None,
                "tcp_port": self._tcp_port if self._enable_tcp else None,
            }
        except Exception as exc:  # noqa: BLE001
            self.status.state = ConnectorState.ERROR
            self.status.last_error = repr(exc)
            raise

    async def stop(self) -> None:
        if self._udp_transport is not None:
            try:
                self._udp_transport.close()
            except Exception:  # noqa: BLE001
                pass
            self._udp_transport = None
        if self._tcp_server is not None:
            try:
                self._tcp_server.close()
                await self._tcp_server.wait_closed()
            except Exception:  # noqa: BLE001
                pass
            self._tcp_server = None
        self.status.state = ConnectorState.STOPPED

    async def _handle_tcp(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer = writer.get_extra_info("peername")
        try:
            while not reader.at_eof():
                try:
                    line = await reader.readline()
                except Exception:  # noqa: BLE001
                    break
                if not line:
                    break
                text = line.decode("utf-8", errors="replace")
                await self._dispatch(text, peer=peer, transport="tcp")
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass

    async def _dispatch(self, text: str, *, peer: Any, transport: str) -> None:
        parsed = parse_syslog_line(text)
        parsed["_received_at"] = datetime.now(timezone.utc).isoformat()
        meta = {"peer": repr(peer), "transport": transport}
        await self._emit(parsed, meta=meta)
