
import ipaddress
import os
import socket
from urllib.parse import urlsplit


# Cloud metadata endpoints must never be reachable through provider URLs.
BLOCKED_IPS = {
    ipaddress.ip_address("169.254.169.254"),
    ipaddress.ip_address("100.100.100.200"),
}


def _allowed_private_hosts() -> set[str]:
    configured = os.getenv("LLM_ALLOWED_PRIVATE_HOSTS", "")
    return {
        host.strip().lower()
        for host in configured.split(",")
        if host.strip()
    }


def _is_blocked_ip(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if address in BLOCKED_IPS:
        return True

    return (
        address.is_link_local
        or address.is_multicast
        or address.is_unspecified
    )

def validate_provider_url(
    url: str,
    *,
    allow_ollama_private: bool = False,
) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("A valid provider URL is required.")

    try:
        parsed = urlsplit(url.strip())
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        raise ValueError("Invalid provider URL.") from None

    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Provider URL must use HTTP or HTTPS.")

    if not hostname:
        raise ValueError("Provider URL must include a hostname.")

    if parsed.username or parsed.password:
        raise ValueError("Provider URL must not contain embedded credentials.")

    if parsed.query or parsed.fragment:
        raise ValueError("Provider URL must not contain a query string or fragment.")

    hostname = hostname.rstrip(".").lower()

    if hostname == "metadata.google.internal":
        raise ValueError("Provider URL points to a blocked internal host.")

    allowed_private = _allowed_private_hosts()
    explicitly_allowed = hostname in allowed_private

    try:
        literal_ip = ipaddress.ip_address(hostname)
        addresses = [literal_ip]
    except ValueError:
        try:
            records = socket.getaddrinfo(
                hostname,
                port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
            addresses = list({
                ipaddress.ip_address(record[4][0])
                for record in records
            })
        except (OSError, ValueError):
            raise ValueError("Provider hostname could not be resolved.") from None

    if not addresses:
        raise ValueError("Provider hostname could not be resolved.")

    for address in addresses:
        if _is_blocked_ip(address):
            raise ValueError("Provider URL resolves to a blocked IP address.")

        if address.is_loopback:
            if allow_ollama_private:
                continue

            raise ValueError("Loopback provider hosts are not allowed.")

        if address.is_private:
            if explicitly_allowed:
                continue

            raise ValueError(
                "Private provider hosts must be explicitly allowlisted."
            )

        if not address.is_global:
            raise ValueError("Provider URL resolves to a non-public IP address.")

    if parsed.scheme == "http":
        is_local = all(
            address.is_private or address.is_loopback
            for address in addresses
        )

        if not (allow_ollama_private and is_local) and not explicitly_allowed:
            raise ValueError(
                "Public provider URLs must use HTTPS."
            )

    return url.strip()
