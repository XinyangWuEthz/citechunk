import pytest

from citechunk import load_sources


def _write(tmp_path, body):
    path = tmp_path / "sources.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_load_sources_parses_entry(tmp_path):
    path = _write(
        tmp_path,
        "\n".join(
            [
                "[[source]]",
                'title = "Docs"',
                'base_url = "https://e.com"',
                'id_prefix = "docs-"',
                'sitemap_url = "https://e.com/map"',
                "max_chunk_chars = 1000",
                "[source.metadata]",
                'source_type = "external_reference"',
                "authority_tier = 4",
            ]
        ),
    )
    (source,) = load_sources(path)
    assert source.title == "Docs"
    assert source.base_url == "https://e.com"
    assert source.id_prefix == "docs-"
    assert source.sitemap_url == "https://e.com/map"
    assert source.max_chunk_chars == 1000
    assert source.metadata["source_type"] == "external_reference"
    assert source.metadata["authority_tier"] == 4
    assert source.boilerplate_config().page_threshold == 5


def test_load_sources_requires_title(tmp_path):
    path = _write(tmp_path, '[[source]]\nbase_url = "https://e.com"\n')
    with pytest.raises(ValueError):
        load_sources(path)


def test_load_sources_rejects_bool_as_int(tmp_path):
    path = _write(
        tmp_path,
        '[[source]]\ntitle = "X"\nbase_url = "https://e.com"\nmax_chunk_chars = true\n',
    )
    with pytest.raises(ValueError):
        load_sources(path)
