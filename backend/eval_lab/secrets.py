"""Secret storage for API keys.

Order of lookup for a secret named ``ref``:
1. Environment variable ``EVAL_SECRET_<REF>`` (upper-cased, non-alphanumerics -> ``_``).
2. The OS secret store via ``keyring`` (Windows Credential Manager on Windows).

Pre-rename installations used ``NEXORA_SECRET_*`` and the ``nexora-eval-lab`` keyring
service. Those are read as a fallback and copied forward on first read; the shim can be
removed once no pre-rename installation remains.

Secrets are never written to the database, settings.json or logs. The API only ever
reports whether a secret is configured.
"""
from __future__ import annotations

import logging
import os
import re

log = logging.getLogger(__name__)
SERVICE = "eval-lab"
LEGACY_SERVICE = "nexora-eval-lab"
_memory_store: dict[str, str] = {}  # fallback used only when no keyring backend exists (tests)


def _env_name(ref: str) -> str:
    return "EVAL_SECRET_" + re.sub(r"[^A-Za-z0-9]", "_", ref).upper()


def _legacy_env_name(ref: str) -> str:
    return "NEXORA_SECRET_" + re.sub(r"[^A-Za-z0-9]", "_", ref).upper()


def _keyring():
    try:
        import keyring
        from keyring.backends import fail

        kr = keyring.get_keyring()
        if isinstance(kr, fail.Keyring):
            return None
        return keyring
    except Exception:
        return None


def backend_name() -> str:
    kr = _keyring()
    return type(kr.get_keyring()).__name__ if kr else "in-memory (not persistent; set EVAL_SECRET_* env vars)"


def get_secret(ref: str | None) -> str | None:
    if not ref:
        return None
    v = os.environ.get(_env_name(ref))
    if v:
        return v
    legacy_env = os.environ.get(_legacy_env_name(ref))
    if legacy_env:
        return legacy_env
    kr = _keyring()
    if kr:
        try:
            v = kr.get_password(SERVICE, ref)
            if v:
                return v
        except Exception:
            log.warning("Keyring read failed for a secret (name withheld)")
        try:
            v = kr.get_password(LEGACY_SERVICE, ref)
            if v:
                try:
                    kr.set_password(SERVICE, ref, v)
                except Exception:
                    pass
                return v
        except Exception:
            pass
    return _memory_store.get(ref)


def set_secret(ref: str, value: str) -> str:
    kr = _keyring()
    if kr:
        kr.set_password(SERVICE, ref, value)
        try:
            kr.delete_password(LEGACY_SERVICE, ref)
        except Exception:
            pass
        return "keyring"
    _memory_store[ref] = value
    return "memory"


def delete_secret(ref: str) -> None:
    kr = _keyring()
    if kr:
        for service in (SERVICE, LEGACY_SERVICE):
            try:
                kr.delete_password(service, ref)
            except Exception:
                pass
    _memory_store.pop(ref, None)


def has_secret(ref: str | None) -> bool:
    return bool(get_secret(ref))


def redact(text: str, *secrets: str | None) -> str:
    for s in secrets:
        if s and len(s) >= 4:
            text = text.replace(s, "***")
    return re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}", r"\1***", text)


class RedactingFilter(logging.Filter):
    """Belt-and-braces: strip anything that looks like a bearer token / sk- key from logs."""

    _pat = re.compile(r"(?i)(bearer\s+[A-Za-z0-9._\-]{8,}|sk-[A-Za-z0-9_\-]{8,}|hf_[A-Za-z0-9]{8,})")

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        if self._pat.search(msg):
            record.msg = self._pat.sub("***REDACTED***", msg)
            record.args = ()
        return True
