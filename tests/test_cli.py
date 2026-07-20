import json

import pytest

from citechunk import cli as cli_module
from citechunk.cli import main


def test_cli_ingest_html_dir_offline(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "kinetics.html").write_text(
        "<h1 id='k'>Kinetics</h1>"
        "<p>Overview of binding kinetics and rate constants discussed here.</p>"
        "<h2 id='one'>1:1 model</h2>"
        "<p>k_obs equals k_on times C plus k_off for a 1:1 interaction.</p>",
        encoding="utf-8",
    )
    out = tmp_path / "corpus.json"
    code = main(
        [
            "ingest",
            "--title",
            "Docs",
            "--base-url",
            "https://e.com",
            "--html-dir",
            str(pages),
            "--id-prefix",
            "docs-",
            "--out",
            str(out),
        ]
    )
    assert code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert any(str(r["url"]).endswith("#one") for r in data["records"])
    assert all(str(r["id"]).startswith("docs-") for r in data["records"])


def test_cli_ingest_html_and_markdown_dir(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "kinetics.html").write_text(
        "<h1 id='k'>Kinetics</h1>"
        "<p>Overview of binding kinetics and rate constants discussed here.</p>",
        encoding="utf-8",
    )
    (pages / "guide.md").write_text(
        "# Getting Started\n\n"
        "This markdown guide explains the whole setup process in real detail.\n\n"
        "## Install\n\n"
        "Run the installer and confirm it completed before continuing further.\n",
        encoding="utf-8",
    )
    out = tmp_path / "corpus.json"
    code = main(
        [
            "ingest",
            "--title",
            "Docs",
            "--base-url",
            "https://e.com",
            "--html-dir",
            str(pages),
            "--out",
            str(out),
        ]
    )
    assert code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    urls = [str(r["url"]) for r in data["records"]]
    # Records from the HTML file...
    assert any("/kinetics.html" in u for u in urls)
    # ...and from the Markdown file.
    assert any("/guide.md" in u for u in urls)
    # Markdown title comes from its h1, not the file stem.
    md_records = [r for r in data["records"] if "/guide.md" in str(r["url"])]
    assert md_records
    assert any(r["parent_title"] == "Getting Started" for r in md_records)


def test_cli_config_mode_jsonl(tmp_path, monkeypatch):
    config = tmp_path / "sources.toml"
    config.write_text(
        '[[source]]\ntitle = "Docs"\nbase_url = "https://e.com"\nid_prefix = "d-"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        cli_module,
        "ingest_source",
        lambda source, **kw: [{"id": "d-1", "content": "hi"}],
    )
    out_dir = tmp_path / "out"
    code = main(
        ["ingest", "--config", str(config), "--out-dir", str(out_dir), "--jsonl"]
    )
    assert code == 0
    written = out_dir / "d.jsonl"
    assert written.exists()
    line = written.read_text(encoding="utf-8").splitlines()[0]
    assert json.loads(line)["id"] == "d-1"


def test_cli_flags_reach_source(tmp_path, monkeypatch):
    config = tmp_path / "sources.toml"
    config.write_text(
        '[[source]]\ntitle = "Docs"\nbase_url = "https://e.com"\n',
        encoding="utf-8",
    )
    captured = {}

    def fake_ingest(source, **kw):
        captured["source"] = source
        captured["kw"] = kw
        return []

    monkeypatch.setattr(cli_module, "ingest_source", fake_ingest)
    code = main(
        [
            "ingest",
            "--config",
            str(config),
            "--out-dir",
            str(tmp_path / "out"),
            "--delay",
            "1.5",
            "--retries",
            "7",
            "--no-robots",
            "--overlap",
            "42",
            "--short-policy",
            "drop",
            "--max-chunk-chars",
            "500",
            "--min-chunk-chars",
            "10",
            "--id-prefix",
            "cli-",
            "--cache-dir",
            str(tmp_path / "cache"),
            "--refresh",
        ]
    )
    assert code == 0
    source = captured["source"]
    assert source.delay == 1.5
    assert source.retries == 7
    assert source.respect_robots is False
    assert source.overlap == 42
    assert source.short_policy == "drop"
    assert source.max_chunk_chars == 500
    assert source.min_chunk_chars == 10
    assert source.id_prefix == "cli-"
    assert captured["kw"]["cache_dir"] == str(tmp_path / "cache")
    assert captured["kw"]["refresh"] is True


def test_cli_explicit_zero_delay_overrides_toml(tmp_path, monkeypatch):
    config = tmp_path / "sources.toml"
    config.write_text(
        '[[source]]\ntitle = "Docs"\nbase_url = "https://e.com"\ndelay = 0.5\n',
        encoding="utf-8",
    )
    captured = {}

    def fake_ingest(source, **kw):
        captured["source"] = source
        return []

    monkeypatch.setattr(cli_module, "ingest_source", fake_ingest)
    code = main(
        [
            "ingest",
            "--config",
            str(config),
            "--out-dir",
            str(tmp_path / "out"),
            "--delay",
            "0",
        ]
    )
    assert code == 0
    assert captured["source"].delay == 0.0


def test_cli_config_mode_rejects_colliding_output_names(tmp_path, monkeypatch):
    config = tmp_path / "sources.toml"
    config.write_text(
        '[[source]]\ntitle = "Docs: v1"\nbase_url = "https://a.com"\n'
        '[[source]]\ntitle = "Docs v1"\nbase_url = "https://b.com"\n',
        encoding="utf-8",
    )
    ingested = []
    monkeypatch.setattr(
        cli_module, "ingest_source", lambda source, **kw: ingested.append(source)
    )
    with pytest.raises(SystemExit):
        main(["ingest", "--config", str(config), "--out-dir", str(tmp_path / "out")])
    # The collision is rejected up front: nothing was fetched or written.
    assert ingested == []
    assert not (tmp_path / "out").exists()
