"""Optional explicit permitted network scope; pin network connections to validated IPs."""

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

from .probes import ProbeResult


class ScopeDenied(Exception):
    pass


async def scoped_probe(
    kind, address, port, timeout, allowed_cidrs, tls_warning_days=14, snmp_settings=None
):
    from .probes import run_probe

    networks = [ipaddress.ip_network(v.strip()) for v in allowed_cidrs.split(",") if v.strip()]
    if not networks:
        if kind == "snmp":
            return ProbeResult("unknown", None, "SNMP requires configured authorized scope")
        if kind == "tls":
            return await run_probe(kind, address, port, timeout, tls_warning_days=tls_warning_days)
        return await run_probe(kind, address, port, timeout)
    host = urlsplit(address).hostname if kind == "http" else address
    if not host:
        return ProbeResult("unknown", None, "Destination missing")
    try:
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            records = await asyncio.wait_for(
                asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM), timeout
            )
            addresses = list(dict.fromkeys(ipaddress.ip_address(r[4][0]) for r in records))

        def permitted(ip):
            candidate = (
                ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped else ip
            )
            return not (
                candidate.is_unspecified or candidate.is_multicast or candidate.is_link_local
            ) and any(candidate.version == net.version and candidate in net for net in networks)

        if not addresses or not all(permitted(ip) for ip in addresses):
            raise ScopeDenied
        if kind == "dns":
            return ProbeResult("up", None, f"Resolved {len(addresses)} authorized address(es)")
        if kind == "snmp":
            from .snmp import check_snmp

            return await check_snmp(str(addresses[0]), port, timeout, snmp_settings)
        return await run_probe(
            kind,
            address,
            port,
            timeout,
            pinned_ip=str(addresses[0]),
            tls_warning_days=tls_warning_days,
        )
    except ScopeDenied:
        return ProbeResult("unknown", None, "Destination outside authorized network scope")
    except (OSError, ValueError, TimeoutError):
        return ProbeResult("unknown", None, "Could not verify authorized destination")
