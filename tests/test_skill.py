"""The topic-review skill file: valid front matter, only real connector tools, and the no-interpretation rules."""
import asyncio
import re

import yaml

from src import config, mcp_server

SKILL = config.ROOT / "skills" / "topic-review" / "SKILL.md"


def parts():
    head, body = re.match(r"---\n(.*?)\n---\n(.*)", SKILL.read_text(), re.S).groups()
    return yaml.safe_load(head), body


def test_front_matter_has_the_name_and_a_description_that_says_when_to_use_it():
    meta, _ = parts()
    assert meta["name"] == "topic-review" and set(meta) == {"name", "description"}
    assert "Use when" in meta["description"] and len(meta["description"]) < 1024


def test_the_skill_uses_exactly_the_connectors_real_tools():
    _, body = parts()
    real = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
    assert real == {"list_topics", "search_documents", "get_document", "get_saved_summary"}
    used = {name for name in re.findall(r"`([a-z]+_[a-z_]+)`", body)}
    assert used == real                                   # every real tool is used, and no tool is invented


def test_the_skill_carries_the_scope_refusal_and_verification_rules():
    _, body = parts()
    for phrase in ("That is outside what I can do", "These sources do not address this.", "Not legal advice",
                   "word for word", "Never turn `shall` into `must`", "Never use outside knowledge", "qualified person"):
        assert phrase in body, phrase


def test_the_skill_does_not_contain_secrets_or_company_data():
    text = SKILL.read_text().lower()
    assert "sk-ant" not in text and "api_key" not in text and "password" not in text
