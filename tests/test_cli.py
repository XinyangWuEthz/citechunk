import json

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
