"""Generate the Kyber stream server configuration from the template."""

import hashlib
import json
import os
import re

from . import config


def toml_string(value):
    # TOML basic strings use the JSON escapes. DEL is the only extra forbidden character.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def drop_tables(text, prefix):
    """Remove every [prefix...] and [[prefix...]] table."""
    out, skipping = [], False
    for line in text.splitlines():
        m = re.match(r"\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*(#.*)?$", line)
        if m:
            skipping = m[1] == prefix or m[1].startswith(prefix + ".")
        if not skipping:
            out.append(line)
    return "\n".join(out).rstrip() + "\n"


def set_value(text, table, key, value):
    """Set ``key`` in ``[table]``, creating either when missing."""
    lines, current, header = text.splitlines(), None, None
    for i, line in enumerate(lines):
        m = re.match(r"\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*(#.*)?$", line)
        if m:
            current = m[1]
            if current == table:
                header = i
        elif current == table and re.match(rf"\s*{re.escape(key)}\s*=", line):
            lines[i] = f"{key} = {value}"
            return "\n".join(lines) + "\n"
    if header is None:
        lines += ["", f"[{table}]", f"{key} = {value}"]
    else:
        lines.insert(header + 1, f"{key} = {value}")
    return "\n".join(lines) + "\n"


def render(template, creds, report, basic_auth=True):
    text = drop_tables(template, "kycontroller.auth")
    text = set_value(text, "kyavserver", "encoder", toml_string(report["encoder"]))
    text = set_value(text, "kyavserver", "grab_backend", toml_string(report["grab_backend"]))
    bitrate = os.environ.get("COUCHLANE_MINIMUM_BITRATE", "").strip()
    if bitrate:
        if bitrate.isdigit() and int(bitrate) > 0:
            text = set_value(text, "kyavserver", "minimum_bitrate", bitrate)
        else:
            print("[setup] COUCHLANE_MINIMUM_BITRATE must be a number of bits per second, ignoring it.")
    text = set_value(text, "kycontroller", "port", str(config.STREAM_PORT))
    text = set_value(text, "kycontroller", "tls_cert", toml_string(config.TLS_CERT))
    text = set_value(text, "kycontroller", "tls_key", toml_string(config.TLS_KEY))
    digest = hashlib.sha256(creds["password"].encode("utf-8")).hexdigest()
    # Every method must be listed. Kyber enables the ones that are missing, and its
    # default JWT key is public.
    text += "\n[kycontroller.auth.basic]\n"
    text += f"enabled = {'true' if basic_auth else 'false'}\n"
    if basic_auth:
        text += "\n[[kycontroller.auth.basic.logins]]\n"
        text += f"username = {toml_string(creds['user'])}\npassword = {toml_string(digest)}\n"
    text += "\n[kycontroller.auth.jwt]\nenabled = true\nalgorithm = \"HS256\"\n"
    text += f"key = {{ plain = {toml_string(creds['token_key'])} }}\n"
    text += "\n[kycontroller.auth.oidc]\nenabled = false\n"
    return text
