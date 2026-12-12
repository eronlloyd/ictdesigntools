"""Subnet calculations for IPv4 and IPv6, built on the stdlib ``ipaddress`` module."""

import ipaddress
from dataclasses import dataclass

from ..errors import ICTDesignError

type Interface = ipaddress.IPv4Interface | ipaddress.IPv6Interface


class SubnetError(ICTDesignError):
    """Raised when the input cannot be parsed as an address or network."""


@dataclass(frozen=True, slots=True)
class SubnetResult:
    query: str
    version: int
    address: str
    network: str
    prefixlen: int
    netmask: str
    hostmask: str
    broadcast: str | None
    first_host: str
    last_host: str
    total_addresses: int
    usable_hosts: int
    address_type: str
    reverse_zone: str
    address_binary: str | None
    netmask_binary: str | None
    compressed: str | None
    exploded: str | None


def parse(query: str) -> Interface:
    """Parse ``10.0.0.1/24``, ``10.0.0.1 255.255.255.0``, ``2001:db8::/32`` and similar.

    An address without a prefix is treated as a single host (/32 or /128).
    """
    text = " ".join(query.split())
    if not text:
        raise SubnetError("Enter an IP address or network.")
    parts = text.replace(" /", "/").replace("/ ", "/").split(" ")
    if len(parts) > 2:
        raise SubnetError("Use the form address/prefix, e.g. 192.168.1.10/24.")
    text = "/".join(parts)
    try:
        return ipaddress.ip_interface(text)
    except ValueError as exc:
        raise SubnetError(f"“{query.strip()}” is not a valid IP address or network.") from exc


def _address_type(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str:
    # Order matters: the more specific categories come first.
    checks = [
        ("is_loopback", "Loopback"),
        ("is_link_local", "Link-local"),
        ("is_multicast", "Multicast"),
        ("is_unspecified", "Unspecified"),
        ("is_reserved", "Reserved"),
        ("is_private", "Private"),
        ("is_global", "Public"),
    ]
    for attr, label in checks:
        if getattr(addr, attr, False):
            return label
    return "Special-purpose"


def _binary(addr: ipaddress.IPv4Address) -> str:
    bits = f"{int(addr):032b}"
    return ".".join(bits[i : i + 8] for i in range(0, 32, 8))


def _reverse_zone(net: ipaddress.IPv4Network | ipaddress.IPv6Network) -> str:
    """Smallest reverse-DNS zone that covers the whole network."""
    labels = net.network_address.reverse_pointer.split(".")
    if net.version == 4:
        # labels: [d, c, b, a, "in-addr", "arpa"]; keep whole octets inside the prefix.
        keep = net.prefixlen // 8
        return ".".join(labels[4 - keep :]) if keep else "in-addr.arpa"
    keep = net.prefixlen // 4  # one label per nibble
    return ".".join(labels[32 - keep :]) if keep else "ip6.arpa"


def calculate(query: str | Interface) -> SubnetResult:
    """Details of an address and its network, from text (see ``parse``) or an interface."""
    if isinstance(query, str):
        iface = parse(query)
    else:
        iface, query = query, str(query)
    net = iface.network
    total = net.num_addresses

    if net.version == 4 and net.prefixlen < 31:
        first, last = net.network_address + 1, net.broadcast_address - 1
        usable = total - 2
    else:
        # /31 point-to-point (RFC 3021), /32 host routes, and all IPv6 prefixes
        # have no reserved network/broadcast addresses.
        first, last = net.network_address, net.broadcast_address
        usable = total

    is_v4 = net.version == 4
    return SubnetResult(
        query=query.strip(),
        version=net.version,
        address=str(iface.ip),
        network=str(net),
        prefixlen=net.prefixlen,
        netmask=str(net.netmask),
        hostmask=str(net.hostmask),
        broadcast=str(net.broadcast_address) if is_v4 else None,
        first_host=str(first),
        last_host=str(last),
        total_addresses=total,
        usable_hosts=usable,
        address_type=_address_type(iface.ip),
        reverse_zone=_reverse_zone(net),
        address_binary=_binary(iface.ip) if is_v4 else None,
        netmask_binary=_binary(net.netmask) if is_v4 else None,
        compressed=None if is_v4 else iface.ip.compressed,
        exploded=None if is_v4 else iface.ip.exploded,
    )
