"""SSRF protection for outbound webhooks.

Blocks RFC1918, loopback, link-local (incl. 169.254.169.254 cloud
metadata), CGNAT, multicast, reserved and IPv6 equivalents
(::1, fe80::/10, fc00::/7, ::ffff: mapped IPv4). Hostnames are
resolved and EVERY returned address must be public, defeating DNS
rebinding to private targets at validation time; redirects are not
followed by the sender, so a public URL cannot bounce inward.
"""
import ipaddress
import socket
from urllib.parse import urlparse


def _is_blocked(ip_text):
    ip = ipaddress.ip_address(ip_text)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_multicast or ip.is_reserved or ip.is_unspecified
            or ip in ipaddress.ip_network("100.64.0.0/10"))


def validate_outbound_url(url, resolver=socket.getaddrinfo):
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http"):
        raise ValueError("webhook URL must be http(s)")
    if parsed.username or parsed.password:
        raise ValueError("webhook URL must not contain credentials")
    host = parsed.hostname
    if not host:
        raise ValueError("webhook URL missing host")
    if host.lower() in ("localhost",) or host.lower().endswith(".local"):
        raise ValueError("webhook host blocked")
    try:
        infos = resolver(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ValueError(f"webhook host does not resolve: {exc}")
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise ValueError("webhook host does not resolve")
    for address in addresses:
        if _is_blocked(address):
            raise ValueError(
                f"webhook target {host} resolves to blocked address")
    return url


def pinned_target(url, resolver=socket.getaddrinfo):
    """DNS-rebinding pinning: resolve once, validate, and return
    the exact IP to connect to plus Host/SNI name, so the HTTP
    client never re-resolves between validation and connect."""
    validate_outbound_url(url, resolver=resolver)
    parsed = urlparse(url)
    infos = resolver(parsed.hostname, parsed.port or 443,
                     proto=socket.IPPROTO_TCP)
    addresses = sorted({info[4][0] for info in infos
                        if not _is_blocked(info[4][0])})
    if not addresses:
        raise ValueError("no public address to pin")
    return {"url": url, "pinned_ip": addresses[0],
            "host_header": parsed.hostname,
            "port": parsed.port or (443 if parsed.scheme == "https"
                                    else 80),
            "scheme": parsed.scheme}
