"""The Home Assistant app's versions and its changelog (tools/app_release.py)."""
import datetime

import app_release as rel


def test_a_version_is_its_date():
    day = datetime.date(2026, 12, 2)
    assert rel.next_version(day, []) == "2026.12.2"
    assert rel.next_version(day, ["2026.12.2"]) == "2026.12.2.1"
    assert rel.next_version(day, ["2026.12.2", "2026.12.2.1"]) == "2026.12.2.2"


def test_what_was_merged_is_what_is_new():
    one = rel.changelog("", "2026.12.2", ["The front (#120)", "By hand"])
    assert one == f"{rel.FIRST}\n## 2026.12.2\n\n- The front ([#120]({rel.PULLS}/120))\n- By hand\n"
    two = rel.changelog(one, "2026.12.3", ["More (#121)"])
    assert two.index("2026.12.3") < two.index("2026.12.2\n") and two.count(rel.FIRST) == 1


def test_what_someone_wrote_comes_before_the_titles():
    text = rel.changelog(f"{rel.FIRST}\n## Next\n\nHello.\n\n- One\n\n## 2026.12.2\n\n- Old\n", "2026.12.3", ["Not this (#1)"])
    assert text == f"{rel.FIRST}\n## 2026.12.3\n\nHello.\n\n- One\n\n## 2026.12.2\n\n- Old\n"


def test_everything_the_image_copies_is_a_part():
    """What the Dockerfile takes from the repo makes a new version when it changes."""
    lines = (rel.ROOT / rel.APP / "Dockerfile").read_text().splitlines()
    copied = [w for ln in lines if ln.startswith("COPY ") and "--from" not in ln for w in ln.split()[1:-1]]
    parts = [p for p in rel.PARTS if not p.startswith(":!")]
    missing = [c for c in copied if c not in ("README.md", "LICENSE")
               and not any(c == p or c.startswith(p + "/") for p in parts)]
    assert copied and not missing
