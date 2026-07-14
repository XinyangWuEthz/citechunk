from citechunk import BoilerplateConfig, boilerplate_key, drop_boilerplate


def _rec(content, parent, rid="x"):
    return {"id": rid, "content": content, "parent_url": parent}


def test_drops_content_repeated_across_pages():
    footer = "This footer text is identical on every page of the whole site."
    records = []
    for i in range(6):
        records.append(
            _rec(
                f"Unique body number {i} with genuinely distinct content.",
                f"p{i}",
                f"u{i}",
            )
        )
        records.append(_rec(footer, f"p{i}", f"f{i}"))
    kept = drop_boilerplate(records)
    contents = [r["content"] for r in kept]
    assert footer not in contents
    assert any("Unique body number 3" in c for c in contents)
    assert len(kept) == 6


def test_keeps_same_title_distinct_content():
    # Per-page "References" sections: same heading, different content -> KEEP.
    records = [
        _rec(
            f"(1) Author {i}. A distinct title {i}. (2) Another work {i}.",
            f"p{i}",
            f"r{i}",
        )
        for i in range(6)
    ]
    assert len(drop_boilerplate(records)) == 6


def test_leading_prefix_collapses_nav_menu():
    config = BoilerplateConfig(
        leading_prefix=r"^back\b.*?\bback\b\s*", page_threshold=5
    )
    menu = "Home Kinetics Association Dissociation Regeneration Sensor chips"
    records = [_rec(f"back Page{i} back {menu}", f"p{i}", f"n{i}") for i in range(6)]
    assert drop_boilerplate(records, config) == []


def test_strip_digits_opt_in_ignores_numbers():
    config = BoilerplateConfig(strip_digits=True)
    assert boilerplate_key("Version 12 released", config) == boilerplate_key(
        "Version 34 released", config
    )


def test_digits_kept_by_default():
    config = BoilerplateConfig()
    assert boilerplate_key("Version 12 released", config) != boilerplate_key(
        "Version 34 released", config
    )
