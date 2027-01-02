"""Validate a direct Neon database URL, without loading or printing credentials."""
from urllib.parse import parse_qs, unquote, urlsplit
import re

def neon_params(url):
    try:
        u = urlsplit(url)
        options = parse_qs(u.query, keep_blank_values=True, strict_parsing=True)
        host = u.hostname or ""
        database = unquote(u.path.removeprefix("/"))
        username, password = unquote(u.username or ""), unquote(u.password or "")
        if (u.scheme not in ("postgresql", "postgres") or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.neon\.tech", host)
                or "-pooler." in host or u.port not in (None, 5432) or not username or not password or not database
                or "/" in database or u.fragment or set(options) - {"sslmode", "channel_binding", "sslrootcert"}
                or any(len(v) != 1 for v in options.values())
                or options.get("sslmode") not in (["require"], ["verify-full"])
                or options.get("channel_binding", ["require"]) != ["require"]):
            raise ValueError
        if "sslrootcert" in options and options["sslmode"] != ["verify-full"]:
            raise ValueError
        values = dict(host=host, port=5432, dbname=database, user=username, password=password,
                      sslmode=options["sslmode"][0], channel_binding="require", connect_timeout=15)
        if "sslrootcert" in options:
            values["sslrootcert"] = options["sslrootcert"][0]
        return values
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Use a direct Neon PostgreSQL URL with TLS and channel binding. Do not paste credentials into chat.") from None
