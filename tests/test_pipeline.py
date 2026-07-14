from citechunk import FetchedPage, Source, build_records


def test_build_records_end_to_end():
    page = FetchedPage(
        url="https://e.com/kinetics",
        title="Kinetics",
        html=(
            "<h1 id='top'>Kinetics</h1>"
            "<p>Overview of binding kinetics and rate constants here.</p>"
            "<h2 id='one'>1:1 model</h2>"
            "<p>k_obs = k_on times C plus k_off for a 1:1 interaction here.</p>"
        ),
    )
    source = Source(
        title="Docs",
        base_url="https://e.com",
        id_prefix="docs-",
        metadata={"source_type": "reference"},
    )
    records = build_records([page], source)
    assert records
    ids = [r["id"] for r in records]
    assert len(ids) == len(set(ids))
    assert all(r["source_type"] == "reference" for r in records)
    assert all(str(r["url"]).startswith("https://e.com/kinetics#") for r in records)


def test_build_records_drops_repeated_footer():
    footer = (
        "<h2 id='foot'>Footer</h2>"
        "<p>Site footer identical on every single page of this whole website.</p>"
    )
    pages = [
        FetchedPage(
            url=f"https://e.com/p{i}",
            title=f"Page {i}",
            html=(
                f"<h1 id='t'>Page {i}</h1>"
                f"<p>Unique body number {i} on a distinct topic here in detail.</p>"
                f"{footer}"
            ),
        )
        for i in range(6)
    ]
    records = build_records(pages, Source(title="Docs", base_url="https://e.com"))
    assert not any("Site footer identical" in str(r["content"]) for r in records)
    assert any("Unique body number 3" in str(r["content"]) for r in records)
