"""Optional read-only SNMPv3 sysUpTime probe. No scanning or write operations."""

import asyncio
import ipaddress
import time

from .probes import ProbeResult


async def check_snmp(address, port, timeout, settings):
    if not settings or not settings.snmp_username:
        return ProbeResult("unknown", None, "SNMPv3 credentials are not configured")
    try:
        from pysnmp.hlapi.v3arch.asyncio import (
            ContextData,
            ObjectIdentity,
            ObjectType,
            SnmpEngine,
            Udp6TransportTarget,
            UdpTransportTarget,
            UsmUserData,
            get_cmd,
            usmAesCfb128Protocol,
            usmHMAC192SHA256AuthProtocol,
        )
    except ImportError:
        return ProbeResult("unknown", None, "Install the optional SNMP dependencies")
    engine = None
    started = time.perf_counter()
    try:
        async with asyncio.timeout(timeout):
            transport = (
                Udp6TransportTarget
                if ipaddress.ip_address(address).version == 6
                else UdpTransportTarget
            )
            target = await transport.create((address, port or 161), timeout=timeout, retries=0)
            engine = SnmpEngine()
            credentials = UsmUserData(
                settings.snmp_username,
                settings.snmp_auth_key,
                settings.snmp_priv_key,
                authProtocol=usmHMAC192SHA256AuthProtocol,
                privProtocol=usmAesCfb128Protocol,
            )
            error, status, _, values = await get_cmd(
                engine,
                credentials,
                target,
                ContextData(),
                ObjectType(ObjectIdentity("1.3.6.1.2.1.1.3.0")),
                lookupMib=False,
            )
            if error or status or not values:
                return ProbeResult("down", None, "SNMPv3 query failed")
            ticks = int(values[0][1])
            return ProbeResult(
                "up",
                round((time.perf_counter() - started) * 1000, 2),
                f"SNMPv3 sysUpTime: {ticks / 100:.0f} seconds",
            )
    except (TimeoutError, OSError, ValueError, TypeError):
        return ProbeResult("down", None, "SNMPv3 check failed")
    except Exception:
        return ProbeResult("unknown", None, "SNMPv3 probe could not complete")
    finally:
        if engine is not None:
            engine.close_dispatcher()
