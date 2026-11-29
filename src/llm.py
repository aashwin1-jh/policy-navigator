"""The only module that talks to Claude: structured calls, cited calls, audit log.

API notes (Claude 5.5 models): no temperature/top_p/top_k (non-default values are rejected);
no thinking setting (adaptive by default). Structured output uses messages.parse(output_format=...).
Citations (document blocks with citations enabled) cannot be combined with structured output.
"""
import json
import os
import sys
from datetime import datetime, timezone

import anthropic
from dotenv import load_dotenv
from pydantic import ValidationError

from src import config


class RefusalError(RuntimeError):
    """The model declined (safety classifier)."""


class CallError(RuntimeError):
    """No valid answer after one retry."""


def get_client() -> anthropic.Anthropic:
    """Create the client. The key comes from .env or the environment and is never printed."""
    load_dotenv()
    if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")):
        sys.exit("No API key found. Open the .env file in the project folder and paste your key "
                 "after ANTHROPIC_API_KEY= (no quotes), then save.")
    return anthropic.Anthropic()


def audit(entry: dict) -> None:
    """Append one line to the audit log."""
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    entry["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with config.AUDIT_LOG_PATH.open("a") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _use_fallback(model: str) -> bool:
    return config.USE_REFUSAL_FALLBACK and model in config.FALLBACK_MODELS


def _log(resp, step: str, model: str, attempt: int, extra: dict) -> str:
    """Audit one response; returns the model that actually served it."""
    usage = getattr(resp, "usage", None)
    served = getattr(resp, "model", None) or model
    audit({"step": step, "model": model, "served_by": served, "fallback_used": served != model,
           "attempt": attempt, "input_tokens": getattr(usage, "input_tokens", None),
           "output_tokens": getattr(usage, "output_tokens", None), "stop_reason": resp.stop_reason,
           "request_id": getattr(resp, "_request_id", None), **extra})
    return served


def _check_stop(resp, step: str) -> None:
    if resp.stop_reason == "refusal":
        cat = getattr(getattr(resp, "stop_details", None), "category", None)
        raise RefusalError(f"{step} refused ({cat})")
    if resp.stop_reason == "max_tokens":
        raise CallError(f"{step} hit max_tokens")


def call_structured(*, step: str, model: str, system: str, user: str, output_model,
                    client=None, extra: dict = None, meta: dict = None):
    """Validated pydantic object back from Claude; retries once if malformed."""
    client = client or get_client()
    kwargs = dict(model=model, max_tokens=config.MAX_TOKENS, system=system,
                  messages=[{"role": "user", "content": user}], output_format=output_model)
    last = None
    for attempt in (1, 2):
        try:
            if _use_fallback(model):
                resp = client.beta.messages.parse(betas=[config.FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                resp = client.messages.parse(**kwargs)
        except ValidationError as err:
            last = err
            audit({"step": step, "model": model, "attempt": attempt, "error": "validation_error", **(extra or {})})
            continue
        served = _log(resp, step, model, attempt, extra or {})
        _check_stop(resp, step)
        if resp.parsed_output is not None:
            if meta is not None:
                meta.update(served_by=served, fallback_used=served != model)
            return resp.parsed_output
        last = "no parsed output"
    raise CallError(f"{step}: no valid structured output ({last})")


def call_cited(*, step: str, model: str, system: str, content: list, client=None,
               extra: dict = None, meta: dict = None):
    """One Messages call whose user content includes document blocks with citations enabled."""
    client = client or get_client()
    kwargs = dict(model=model, max_tokens=config.MAX_TOKENS, system=system,
                  messages=[{"role": "user", "content": content}])
    if _use_fallback(model):
        resp = client.beta.messages.create(betas=[config.FALLBACK_BETA], fallbacks="default", **kwargs)
    else:
        resp = client.messages.create(**kwargs)
    served = _log(resp, step, model, 1, extra or {})
    _check_stop(resp, step)
    if meta is not None:
        meta.update(served_by=served, fallback_used=served != model)
    return resp
