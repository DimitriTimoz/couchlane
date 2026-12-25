"""Self-signed certificate for the stream server and the control API."""

import base64
import hashlib
import os
import re
import socket
import subprocess

from . import config

# Apple platforms refuse certificates valid for more than 825 days.
VALID_DAYS = 825
RENEW_BEFORE_DAYS = 60
ORGANIZATION = "Couchlane"


def cert_der(path=None):
    with open(path or config.TLS_CERT, encoding="ascii", errors="ignore") as f:
        m = re.search(r"-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----", f.read(), re.S)
    if not m:
        raise ValueError("no certificate found")
    return base64.b64decode("".join(m[1].split()))


def fingerprint():
    try:
        return hashlib.sha256(cert_der()).hexdigest()
    except (OSError, ValueError):
        return None


def _openssl(*args):
    return subprocess.run(["openssl", *args], capture_output=True, text=True)


def _names():
    names = ["localhost", "couchlane.local", "kyber.local", socket.gethostname()]
    names += re.split(r"[\s,]+", os.environ.get("COUCHLANE_TLS_NAMES", ""))
    names.append(os.environ.get("DOMAIN", ""))
    addresses = ["127.0.0.1", "::1"]
    res = subprocess.run(["hostname", "-I"], capture_output=True, text=True)
    if res.returncode == 0:
        addresses += res.stdout.split()
    dns, ips = [], []
    for name in names + addresses:
        name = name.strip()
        if re.fullmatch(r"\d+(\.\d+){3}|[0-9a-fA-F:]*:[0-9a-fA-F:]*", name):
            ips.append(name)
        elif re.fullmatch(r"[A-Za-z0-9*]([A-Za-z0-9.-]*[A-Za-z0-9])?", name):
            dns.append(name)
    return list(dict.fromkeys(dns)), list(dict.fromkeys(ips))


def ensure_certificate(owner):
    cert, key = config.TLS_CERT, config.TLS_KEY
    os.makedirs(os.path.dirname(cert), exist_ok=True)
    have_key = os.path.isfile(key) and os.path.getsize(key) > 0
    if have_key and os.path.isfile(cert):
        valid = _openssl("x509", "-in", cert, "-noout",
                         "-checkend", str(RENEW_BEFORE_DAYS * 86400)).returncode == 0
        info = _openssl("x509", "-in", cert, "-noout", "-subject", "-issuer").stdout
        subject, issuer = (re.sub(r"^\w+\s*=\s*", "", x).strip() for x in (info + "\n\n").split("\n")[:2])
        ours = subject == issuer and re.search(r"O\s*=\s*(Kyber|Couchlane)", subject) is not None
        if valid:
            return
        if not ours:
            print(f"[setup] WARNING: the certificate in {cert} expires soon or is invalid. "
                  "It was not created by Couchlane, so it has to be renewed by hand.")
            return
    dns, ips = _names()
    san = ",".join([f"DNS:{n}" for n in dns] + [f"IP:{a}" for a in ips])
    # Keep the key when renewing: clients that remember this server stay connected.
    key_args = ["-key", key] if have_key else ["-newkey", "rsa:2048", "-nodes", "-keyout", key]
    tmp = cert + ".new"
    res = _openssl("req", "-x509", *key_args, "-out", tmp, "-days", str(VALID_DAYS),
                   "-subj", f"/O={ORGANIZATION}/CN=couchlane.local", "-addext", f"subjectAltName={san}")
    if res.returncode != 0:
        raise SystemExit(f"[setup] Could not create the TLS certificate: {res.stderr.strip()[-300:]}")
    os.replace(tmp, cert)
    os.chmod(cert, 0o644)
    os.chmod(key, 0o600)
    for path in (cert, key):
        try:
            os.chown(path, *owner)
        except OSError as e:
            print(f"[setup] WARNING: cannot change the owner of {path}: {e}")
    print("[setup] Created a self-signed TLS certificate.")
