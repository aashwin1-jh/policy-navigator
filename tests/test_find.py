import json

import pytest

from src import config, find
from tests.conftest import SECTIONS, section


@pytest.fixture
def index_with_chunks(tmp_path, monkeypatch):
    """The small index plus a long eCFR section stored as three chunks."""
    long = [section(f"ecfr-42-71:71.51#{i}", "policy", "ecfr", "42 CFR Part 71 - Foreign Quarantine",
                    f"§ 71.51 Dogs and cats. (part {i} of 3)", f"Importers of dogs must microchip every animal, part {i}.") for i in (1, 2, 3)]
    path = tmp_path / "sections.jsonl"
    path.write_text("\n".join(json.dumps(s) for s in SECTIONS + long))
    monkeypatch.setattr(config, "INDEX_PATH", path)
    return path


def test_results_are_whole_documents_not_slices(index_with_chunks):
    units, grouped = find.load_units()
    dogs = units["ecfr-42-71:71.51"]
    assert dogs["section_count"] == 3 and dogs["heading"] == "§ 71.51 Dogs and cats." and "part 1 of 3" not in dogs["label"]
    assert len(grouped["gg-1"]) == 2 and units["gg-1"]["source_name"] == "Funding notice"
    hits = find.find("dogs microchip")
    assert [h["id"] for h in hits] == ["ecfr-42-71:71.51"]                      # three matching chunks -> one result


def test_full_text_keeps_reading_order_and_headings(index_with_chunks):
    text = find.unit_text("ecfr-42-71:71.51")
    assert text.index("part 1") < text.index("part 2") < text.index("part 3") and text.startswith("§ 71.51 Dogs and cats. (part 1 of 3)")


@pytest.mark.parametrize("query", ["70.6", "§ 70.6", "42 CFR 70.6", "what does section 70.6 say?"])
def test_exact_section_jump_understands_common_ways_of_writing_a_citation(index_with_chunks, query):
    assert [u["id"] for u in find.jump_to_section(query)] == ["ecfr-42-70:70.6"]


def test_jump_does_nothing_for_other_numbers(index_with_chunks):
    assert find.jump_to_section("2026") == [] and find.jump_to_section("section 99.9") == [] and find.jump_to_section("quarantine") == []


def test_filters_apply_before_ranking(index_with_chunks):
    assert {r["collection"] for r in find.find("program funding award", collection="funding")} == {"funding"}
    assert {r["source_type"] for r in find.find("quarantine report", source_types=["ecfr"])} == {"ecfr"}
    assert find.find("tuberculosis", source_types=["ecfr"]) == []


def test_snippet_is_centered_on_the_match_and_highlights_word_forms(index_with_chunks):
    r = find.find("reporting death")[0]
    assert r["id"] == "ecfr-42-70:70.11" and "**report**" in r["snippet"] and "**death**" in r["snippet"]   # 'reporting' marks 'report'
    long = "Intro words. " * 40 + "The Director may authorize quarantine of persons. " + "Tail words. " * 40
    s = find.snippet(long, "quarantine")
    assert s.startswith("...") and s.endswith("...") and "quarantine" in s and len(s) < 300


def test_highlight_leaves_numbers_exact_and_never_nests_markers():
    assert find.highlight("Section 70.6 and 70.60", "70.6") == "Section **70.6** and 70.60"
    assert "****" not in find.highlight("report reports reported", "report reported")


def test_newest_first_sorts_by_date_and_stats_count_documents(index_with_chunks):
    dated = find.find("program notice meeting", newest_first=True)
    assert [r["date"] for r in dated] == sorted([r["date"] for r in dated], reverse=True)
    s = find.stats()
    assert s["documents"] == 6 and s["sections"] == 9 and s["by_type"]["eCFR section"] == 4
