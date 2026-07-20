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


def test_load_sources_parses_new_keys(tmp_path):
    path = _write(
        tmp_path,
        "\n".join(
            [
                "[[source]]",
                'title = "Docs"',
                'base_url = "https://e.com"',
                "delay = 0.25",
                "retries = 5",
                "respect_robots = false",
                "overlap = 200",
                'short_policy = "keep"',
                'cache_dir = ".cache"',
            ]
        ),
    )
    (source,) = load_sources(path)
    assert source.delay == 0.25
    assert source.retries == 5
    assert source.respect_robots is False
    assert source.overlap == 200
    assert source.short_policy == "keep"
    assert source.cache_dir == ".cache"


def test_load_sources_new_keys_default(tmp_path):
    path = _write(tmp_path, '[[source]]\ntitle = "X"\nbase_url = "https://e.com"\n')
    (source,) = load_sources(path)
    assert source.delay == 0.0
    assert source.retries == 2
    assert source.respect_robots is True
    assert source.overlap == 0
    assert source.short_policy == "merge"
    assert source.cache_dir is None


def test_load_sources_accepts_int_delay_as_float(tmp_path):
    path = _write(
        tmp_path, '[[source]]\ntitle = "X"\nbase_url = "https://e.com"\ndelay = 1\n'
    )
    (source,) = load_sources(path)
    assert source.delay == 1.0
    assert isinstance(source.delay, float)


def test_load_sources_rejects_bad_short_policy(tmp_path):
    path = _write(
        tmp_path,
        '[[source]]\ntitle = "X"\nbase_url = "https://e.com"\n'
        'short_policy = "explode"\n',
    )
    with pytest.raises(ValueError, match="short_policy"):
        load_sources(path)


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


def test_load_sources_rejects_negative_retries_naming_file(tmp_path):
    path = _write(
        tmp_path,
        '[[source]]\ntitle = "X"\nbase_url = "https://e.com"\nretries = -1\n',
    )
    with pytest.raises(ValueError, match="retries"):
        load_sources(path)


def test_load_sources_rejects_min_above_max(tmp_path):
    path = _write(
        tmp_path,
        '[[source]]\ntitle = "X"\nbase_url = "https://e.com"\n'
        "max_chunk_chars = 100\nmin_chunk_chars = 200\n",
    )
    with pytest.raises(ValueError, match="min_chunk_chars"):
        load_sources(path)
