import pytest

from cited_agent.registry import Source, SourceRegistry


def test_assigns_sequential_ids():
    registry = SourceRegistry()
    assert registry.add("https://a", "A", "x").id == "S1"
    assert registry.add("https://b", "B", "y").id == "S2"


def test_repeated_url_keeps_id_and_merges_new_snippet():
    registry = SourceRegistry()
    registry.add("https://a", "A", "first  snippet")
    source = registry.add("https://a", "A again", "second snippet")
    assert source.id == "S1"
    assert source.title == "A"
    assert source.content == "first snippet ... second snippet"
    assert registry.add("https://a", "A", "second snippet").content == source.content
    assert len(registry.all()) == 1


def test_from_sources_rejects_duplicate_ids():
    with pytest.raises(ValueError, match="Duplicate source id 'S1'"):
        SourceRegistry.from_sources([Source("S1", "u1", "t", "c"), Source("S1", "u2", "t", "c")])
