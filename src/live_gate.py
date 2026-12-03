"""Safeguards for the app's LIVE mode (a real API key behind a password, with a per-session limit).

Pure functions so they can be tested without Streamlit. Live mode is OFF unless BOTH an API key
and an APP_PASSWORD exist in the environment or st.secrets. The key is never displayed or logged.
"""
import hmac
import os

from src import config

MAX_LIVE_QUESTIONS = 5


def lookup(name: str, secrets) -> str:
    """A setting from st.secrets (if a secrets file exists) or the environment; '' if absent."""
    try:
        value = secrets[name]
    except Exception:  # no secrets file, or no such key
        value = None
    return str(value or os.getenv(name) or "")


def live_available(secrets) -> bool:
    """Live mode needs a repository that allows it, a key and a configured password."""
    return config.LIVE_ENABLED and bool(lookup("ANTHROPIC_API_KEY", secrets)) and bool(lookup("APP_PASSWORD", secrets))


def password_ok(entered: str, secrets) -> bool:
    """Constant-time comparison with the configured password; never true if none is configured."""
    expected = lookup("APP_PASSWORD", secrets)
    return bool(expected) and hmac.compare_digest(entered.encode(), expected.encode())


def remaining(used: int, limit: int = MAX_LIVE_QUESTIONS) -> int:
    return max(0, limit - used)
