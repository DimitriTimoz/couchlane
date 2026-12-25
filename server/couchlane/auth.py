"""Authentication of the control API.

Accepted credentials, always in the Authorization header so they never end up in
logs or browser history:

- ``Basic``: the login user and password
- ``Bearer``: a token created by ``/api/auth/login`` (also accepted by Kyber's stream server)
- ``Kiosk``: the secret of the on-screen hub, valid only from this machine
"""

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import threading
import time

from . import config

AUDIENCE = "kyber"
# Kyber gives a user with this prefix a controller and nothing else.
GUEST = "guest:"
DOWNLOAD_AUDIENCE = "kyber-download"
TOKEN_SECONDS = 12 * 3600
REMEMBER_SECONDS = 30 * 86400
DOWNLOAD_SECONDS = 300


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def equal(a, b):
    """Constant-time comparison that also works for accents and other non-ASCII text."""
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


class RateLimiter:
    """Slow down password guessing: a few failures per address, then a pause."""

    def __init__(self, limit=10, window=300, max_entries=10000):
        self.limit, self.window, self.max_entries = limit, window, max_entries
        self._failures = {}
        self._lock = threading.Lock()

    def _recent(self, key, now):
        times = [t for t in self._failures.get(key, ()) if now - t < self.window]
        if times:
            self._failures[key] = times
        else:
            self._failures.pop(key, None)
        return times

    def retry_after(self, key):
        now = time.monotonic()
        with self._lock:
            times = self._recent(key, now)
            return int(self.window - (now - times[0])) + 1 if len(times) >= self.limit else 0

    def fail(self, key):
        now = time.monotonic()
        with self._lock:
            if len(self._failures) >= self.max_entries:
                for k in list(self._failures):
                    self._recent(k, now)
                while len(self._failures) >= self.max_entries:
                    self._failures.pop(next(iter(self._failures)))
            self._recent(key, now)
            self._failures.setdefault(key, []).append(now)

    def reset(self, key):
        with self._lock:
            self._failures.pop(key, None)


def is_loopback(address):
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback


def is_forwarded(headers):
    return any(headers.get(h) for h in ("X-Forwarded-For", "X-Real-IP", "Forwarded"))


def client_key(peer, headers):
    """Address used for rate limiting. Proxy headers count only from a local proxy."""
    address = peer
    if is_loopback(peer):
        forwarded = headers.get("X-Forwarded-For", "")
        if forwarded:
            # The last entry is the one our proxy added, earlier ones can be forged.
            address = forwarded.split(",")[-1].strip()
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return address
    ip = getattr(ip, "ipv4_mapped", None) or ip
    # One IPv6 customer owns a whole /64.
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)


class Authenticator:
    def __init__(self, credentials):
        self.user = credentials["user"]
        self._password = credentials["password"]
        self._key = credentials["token_key"].encode("utf-8")
        self._kiosk = credentials["kiosk_token"]
        self.limiter = RateLimiter()

    @classmethod
    def load(cls):
        creds = config.read_json(config.CREDENTIALS_FILE)
        if not creds:
            raise SystemExit(f"[control] {config.CREDENTIALS_FILE} is missing. Run 'couchlane setup' first.")
        return cls(creds)

    def check_password(self, user, password):
        # Evaluate both, so timing does not reveal whether the user exists.
        ok_user, ok_password = equal(user, self.user), equal(password, self._password)
        return ok_user and ok_password

    # Tokens are standard HS256 JWTs because Kyber's stream server validates them too.
    def _sign(self, claims):
        head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
        body = _b64(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
        signature = hmac.new(self._key, f"{head}.{body}".encode("ascii"), hashlib.sha256).digest()
        return f"{head}.{body}.{_b64(signature)}"

    def _verify(self, token, audience):
        try:
            head, body, signature = token.split(".")
            expected = hmac.new(self._key, f"{head}.{body}".encode("ascii"), hashlib.sha256).digest()
            if not hmac.compare_digest(_unb64(signature), expected):
                return None
            claims = json.loads(_unb64(body))
            if claims.get("aud") != audience or float(claims.get("exp", 0)) <= time.time():
                return None
            return claims
        except (ValueError, TypeError, AttributeError, binascii.Error):
            return None

    def issue_token(self, remember=False):
        expires = int(time.time()) + (REMEMBER_SECONDS if remember else TOKEN_SECONDS)
        return self._sign({"sub": self.user, "aud": AUDIENCE, "exp": expires}), expires

    def issue_guest(self, invitation, expires):
        """A login for the stream server only, see guests.py."""
        return self._sign({"sub": GUEST + invitation, "aud": AUDIENCE, "exp": expires})

    def guest(self, token):
        """The invitation that this login belongs to, or None."""
        subject = str((self._verify(token, AUDIENCE) or {}).get("sub"))
        return subject[len(GUEST):] if subject.startswith(GUEST) else None

    def issue_download(self, path):
        """A link the browser can open directly: one file, five minutes."""
        return self._sign({"aud": DOWNLOAD_AUDIENCE, "path": path,
                           "exp": int(time.time()) + DOWNLOAD_SECONDS})

    def download_path(self, ticket):
        claims = self._verify(ticket, DOWNLOAD_AUDIENCE)
        return claims.get("path") if claims else None

    def authenticate(self, peer, headers):
        """Return (allowed, attempted). ``attempted`` is True when credentials were sent."""
        scheme, _, value = headers.get("Authorization", "").partition(" ")
        value = value.strip()
        scheme = scheme.lower()
        if not value:
            return False, False
        if scheme == "basic":
            try:
                user, sep, password = base64.b64decode(value, validate=True).decode("utf-8").partition(":")
            except (ValueError, binascii.Error):
                return False, True
            return bool(sep) and self.check_password(user, password), True
        if scheme == "bearer":
            # Signatures cannot be guessed, so an expired token is not a login attempt.
            claims = self._verify(value, AUDIENCE)
            return claims is not None and claims.get("sub") == self.user, False
        if scheme == "kiosk":
            local = is_loopback(peer) and not is_forwarded(headers)
            return local and equal(value, self._kiosk), True
        return False, True
