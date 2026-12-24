"""Login credentials and the keys derived from them."""

import hashlib
import hmac
import os
import re
import secrets

from . import config

# Published in this repository, so they protect nothing.
WEAK_PASSWORDS = {"", "kybergaming", "password", "changeme", "CHANGE_ME_TO_A_SECURE_PASSWORD"}
ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _persistent(name, create, owner):
    path = os.path.join(config.HOME, ".config/kyber", name)
    try:
        with open(path, encoding="utf-8") as f:
            value = f.read().strip()
        if value:
            return value, False
    except FileNotFoundError:
        pass
    value = create()
    config.write_atomic(path, value + "\n", 0o600, owner)
    return value, True


def resolve(owner=None):
    """Read AUTH_USER / AUTH_PASSWORD, or generate a password that survives updates."""
    user = os.environ.get("AUTH_USER", "").strip() or "gamer"
    if re.search(r"[:\x00-\x1f\x7f]", user):
        raise SystemExit("[setup] AUTH_USER cannot contain ':' or control characters.")
    password = os.environ.get("AUTH_PASSWORD", "")
    generated = password in WEAK_PASSWORDS
    if generated:
        password, _ = _persistent(
            "generated-password", lambda: "".join(secrets.choice(ALPHABET) for _ in range(20)), owner)
    elif len(password) < 10:
        print("[setup] WARNING: AUTH_PASSWORD is short. Use at least 10 characters "
              "if this server can be reached from the internet.")
    secret, _ = _persistent("secret", lambda: secrets.token_hex(32), owner)
    # Tokens stop working when the login changes.
    token_key = hmac.new(
        bytes.fromhex(secret), f"{user}:{password}".encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "user": user,
        "password": password,
        "generated": generated,
        "token_key": token_key,
        "kiosk_token": secrets.token_urlsafe(32),
    }
