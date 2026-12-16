"""Authenticated SEAM messages for direct private IPv4 links."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from ipaddress import IPv4Address, IPv4Network
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

PRIVATE = tuple(IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
PREFIX = "SEAM2/"


def private_host(host: str) -> bool:
    try:
        address = IPv4Address(host)
    except ValueError:
        return False
    return host == "127.0.0.1" or any(address in block for block in PRIVATE)


def challenge() -> str:
    return PREFIX + secrets.token_hex(32)


def cipher(key: str) -> Fernet:
    # Only high-entropy machine tokens are supported, never user passwords.
    digest = hashlib.sha256(b"SEAM-LAN-v2\0" + key.encode("ascii")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def seal(key: str, context: str, body: dict[str, Any]) -> str:
    payload = json.dumps([context, body], separators=(",", ":"), allow_nan=False)
    return cipher(key).encrypt(payload.encode()).decode("ascii")


def unseal(key: str, context: str, raw: str) -> dict[str, Any]:
    try:
        packet = json.loads(cipher(key).decrypt(raw.encode("ascii")))
    except (InvalidToken, ValueError, RecursionError) as exc:
        raise ValueError("Message authentication failed") from exc
    if (
        not isinstance(packet, list)
        or len(packet) != 2
        or packet[0] != context
        or not isinstance(packet[1], dict)
    ):
        raise ValueError("Unexpected message")
    return packet[1]
