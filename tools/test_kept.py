"""What is installed by hand is kept through updates (emkay_home/kept.py).

    python -m pytest tools/test_kept.py
"""
import importlib.util
import shutil
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("kept", Path(__file__).parent.parent / "emkay_home/kept.py")
kept = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kept)


def pkg(name, version="1.0", plugin=True, needs=(), url=None):
    return {"name": name, "version": version, "plugin": plugin, "needs": set(needs), "url": url}


class Core(kept.Core):
    """A container with packages of its own, and a PyPI where some don't fit."""

    def __init__(self, tmp, box):
        super().__init__(tmp / "home", tmp / box)
        self.box, self.ran, self.online = {"ovos-core": pkg("ovos-core", "3.0")}, [], True
        self.bad, self.brings = set(), {}
        self.mark.parent.mkdir(exist_ok=True)
        self.conf.mkdir(parents=True, exist_ok=True)

    def installed(self):
        return dict(self.box)

    def fetch(self, url):
        return "ovos-core==2.0\novos-new==5.0\n" if self.online else None

    def run(self, args):
        if not self.online:
            return "no network"
        lines = self.lines(args[1]) if args[0] == "-r" else [args[0]]
        self.ran.append(lines)
        names = [ln.split("#")[0].split("@")[0].split(">=")[0].split("/")[-1].strip() for ln in lines]
        if self.bad & set(names):
            return "needs another ovos-core"
        for n in names:
            self.box[n] = pkg(n, needs=self.brings.get(n, ()))
            for b in self.brings.get(n, ()):
                self.box[b] = pkg(b)
        return ""


@pytest.fixture
def first(tmp_path):
    c = Core(tmp_path, "one")
    c.list.write_text("# the house\novos-skill-a\n/x/mine  # emkay-home mine\n")
    c.start()
    return c


def names(core, state=None):
    return [i["name"] for i in kept.load(core.conf)["items"] if state in (None, i["state"])]


def test_the_houses_own_are_not_kept(first):
    first.look()
    assert set(first.box) == {"ovos-core", "ovos-skill-a", "mine"} and names(first) == []


def test_stopped_in_the_middle_of_the_first_start_the_houses_own_are_still_the_houses(tmp_path):
    """The house asks for a restart while ovos_core is installing, as a new Home Assistant app does."""
    c = Core(tmp_path, "one")
    c.list.write_text("ovos-skill-a\novos-skill-c\n")
    install = c.run

    def stopped(args):
        install(args)
        raise KeyboardInterrupt
    c.run = stopped
    with pytest.raises(KeyboardInterrupt):
        c.start()
    c.run = install
    c.note(busy=True)           # killed: nothing after it was run
    c.start()
    c.look()
    assert {"ovos-skill-a", "ovos-skill-c"} <= set(c.box) and names(c) == []


def test_installed_by_hand_it_comes_along_in_an_update(first, tmp_path):
    first.brings["ovos-skill-b"] = ["ovos-b-plugin"]
    first.run(["ovos-skill-b"])
    first.box["numpy"] = pkg("numpy", plugin=False)
    first.look()
    assert names(first) == ["ovos-skill-b"]          # not what it brought, not a mere Python package
    after = Core(tmp_path, "two")
    after.start()
    after.look()
    assert "ovos-skill-b" in after.box and names(after, "ok") == ["ovos-skill-b"]


def test_removed_it_is_forgotten_and_so_is_what_it_brought(first):
    first.brings["ovos-skill-b"] = ["ovos-b-plugin"]
    first.run(["ovos-skill-b"])
    first.look()
    del first.box["ovos-skill-b"]
    first.look()
    assert names(first) == []


def test_one_that_does_not_fit_is_left_out_and_tried_again(first, tmp_path):
    for n in ("ovos-skill-b", "ovos-skill-c"):
        first.run([n])
    first.look()
    second = Core(tmp_path, "two")
    second.bad = {"ovos-skill-b"}
    second.start()
    second.look()
    assert names(second, "failed") == ["ovos-skill-b"] and names(second, "ok") == ["ovos-skill-c"]
    assert kept.missing(second.conf) == ["ovos-skill-b"]
    third = Core(tmp_path, "three")
    third.start()
    third.look()
    assert names(third, "ok") == ["ovos-skill-b", "ovos-skill-c"] and kept.missing(third.conf) == []


def test_a_forgotten_one_is_not_tried_again(first, tmp_path):
    first.run(["ovos-skill-b"])
    first.look()
    second = Core(tmp_path, "two")
    second.bad = {"ovos-skill-b"}
    second.start()
    assert kept.forget(second.conf, "ovos-skill-b") and not kept.forget(second.conf, "ovos-skill-b")
    second.look()
    assert names(second) == []


def test_one_bad_line_in_the_list_does_not_take_the_rest_down(tmp_path):
    c = Core(tmp_path, "one")
    c.list.write_text("ovos-skill-a\n/x/mine  # emkay-home mine\n")
    c.bad = {"mine"}
    c.start()
    assert "ovos-skill-a" in c.box and kept.missing(c.conf) == ["mine"]
    assert c.lines(c.state) == c.lines(c.list)      # so ovos-docker doesn't try all at once again


def test_without_the_network_they_wait(first, tmp_path):
    first.run(["ovos-skill-b"])
    first.look()
    second = Core(tmp_path, "two")
    second.online = False
    second.start()
    assert not second.lines(second.state) or second.lines(second.state) == first.lines(first.state)
    second.look()
    assert names(second, "ok") == ["ovos-skill-b"]   # nothing is forgotten or called unfit
    second.online = True
    second.look()
    assert "ovos-skill-b" in second.box


def test_what_ovos_docker_installs_late_is_the_houses(tmp_path):
    c = Core(tmp_path, "one")
    c.list.write_text("ovos-skill-a\n")
    c.online = False
    c.start()
    c.look()
    c.online = True                                  # its entrypoint, when the network is there
    c.run(["-r", str(c.list)])
    c.state.parent.mkdir(parents=True, exist_ok=True)
    c.state.write_text(c.list.read_text())
    for _ in range(3):
        c.look()
    assert names(c) == []
    c.run(["ovos-skill-b"])
    c.look()
    assert names(c) == ["ovos-skill-b"]


def test_a_restart_installs_nothing_again(first):
    first.ran.clear()
    first.start()
    assert first.ran == []


def test_a_new_line_in_the_list_is_the_houses(first):
    first.list.write_text(first.list.read_text() + "ovos-skill-z\n")
    first.start()
    first.look()
    assert "ovos-skill-z" in first.box and names(first) == []


def test_what_the_house_has_is_held(first):
    hold = first.hold().splitlines()
    assert "ovos-core==3.0" in hold and "ovos-core==2.0" not in hold and "ovos-new==5.0" in hold


def test_what_is_installed_by_hand_is_not_held(first):
    """So it can be updated, and ovos-core lets it be removed again."""
    first.run(["ovos-skill-b"])
    first.look()
    hold = (first.conf / kept.HOLD).read_text()
    assert "ovos-core==3.0" in hold and "ovos-skill-a==1.0" in hold and "ovos-skill-b" not in hold


def test_the_store_shows_what_fits(first, monkeypatch):
    import json
    store = [{"package": "ovos-skill-a", "status": "works"},                                   # there already
             {"package": "ovos-skill-fits", "status": "works", "where": ["home"]},
             {"package": "ovos_skill_old", "status": "works"},                                  # would change the house
             {"package": "ovos-skill-browser", "status": "works", "where": ["emkay"]},
             {"package": "ovos-skill-broken", "status": "works", "status_by_where": {"home": "broken"}},
             {"package": "ovos-calendar-plugin-x", "kind": "calendar", "status": "works"},     # not ovos_core's
             {"package": "ovos-skill-gone", "status": "works"}]                                 # not on PyPI
    monkeypatch.setattr(first, "fetch", lambda url: json.dumps(store) if url == kept.STORE else "")
    monkeypatch.setattr(first, "newest", lambda n: None if n.endswith("gone") else "2.0a1")
    tried = []
    monkeypatch.setattr(first, "try_out", lambda spec: tried.append(spec) or ("needs an older ovos-workshop" if "old" in spec else ""))
    first.look()
    first.look_through_store()
    assert [r["package"] for r in kept.shown(store, kept.fits(first.conf))] == ["ovos-skill-fits"]
    assert tried == ["ovos-skill-fits==2.0a1", "ovos-skill-old==2.0a1"]
    first.look_through_store()
    assert len(tried) == 2                      # nothing changed: not looked through again
    first.box["ovos-core"] = pkg("ovos-core", "4.0")
    first.look()
    first.look_through_store()
    assert len(tried) == 4


def test_before_the_store_is_looked_through_nothing_is_shown():
    assert kept.shown([{"package": "ovos-skill-a", "status": "works"}], {}) == []


def test_how_it_is_installed_again():
    git = {"url": "https://github.com/a/b", "vcs_info": {"vcs": "git", "requested_revision": "dev"}}
    assert kept.spec_of(pkg("b", url=git)) == "b @ git+https://github.com/a/b@dev"
    assert kept.spec_of(pkg("b", url={"url": "file:///x", "dir_info": {}})) is None
    assert kept.spec_of(pkg("b")) == "b"


# --- the skills came with the image (core/Dockerfile) ---------------------------------

def image(tmp_path, box, *lines, needs=()):
    c = Core(tmp_path, box)
    c.image.write_text("# the image's\n" + "\n".join(lines) + "\n")
    for ln in lines:
        c.box[kept.name_of(ln)] = pkg(kept.name_of(ln), needs=dict(needs).get(kept.name_of(ln), ()))
    c.removed = []
    c.remove = lambda names: [c.removed.append(n) or c.box.pop(n) for n in names]
    return c


def test_with_the_skills_in_the_image_nothing_is_fetched(tmp_path):
    c = image(tmp_path, "one", "ovos-skill-a", "ovos-skill-b>=0.2")
    c.online = False
    c.list.write_text("ovos-skill-a\novos-skill-b>=0.2\n")
    c.start()
    c.look()
    assert c.ran == [] and c.removed == [] and names(c) == [] and kept.missing(c.conf) == []
    assert c.lines(c.state) == c.lines(c.list)      # ovos-docker's entrypoint has nothing to install either


def test_what_the_list_has_besides_the_image_is_installed(tmp_path):
    c = image(tmp_path, "one", "ovos-skill-a")
    c.list.write_text("ovos-skill-a\novos-skill-z\n/x/mine  # emkay-home mine\n")
    c.bad = {"mine"}
    c.start()
    c.look()
    assert c.ran == [["ovos-skill-z"], ["/x/mine"]] and kept.missing(c.conf) == ["mine"] and names(c) == []


def test_without_the_network_it_waits_and_ovos_starts(tmp_path):
    c = image(tmp_path, "one", "ovos-skill-a")
    c.online = False
    c.list.write_text("ovos-skill-a\novos-skill-z\n")
    c.start()
    c.look()
    assert "ovos-skill-z" not in c.box and c.lines(c.state) == c.lines(c.list)
    c.online = True
    c.look()
    c.look()
    assert "ovos-skill-z" in c.box and kept.missing(c.conf) == [] and names(c) == []


def test_what_was_taken_off_the_list_stays_away(tmp_path):
    c = image(tmp_path, "one", "ovos-skill-a", "ovos-skill-gone", "ovos-teacher-core", "ovos-skill-by-hand",
              needs={"ovos-skill-a": ["ovos-teacher-core"]})
    c.list.write_text("ovos-skill-a\n")
    kept.save(c.conf, {"items": [{"name": "ovos-skill-by-hand", "spec": "ovos-skill-by-hand", "version": "1.0", "state": "ok"}]})
    c.start()
    assert c.removed == ["ovos-skill-gone"]         # not what another needs, nor what was installed by hand
    c.box["ovos-skill-gone"] = pkg("ovos-skill-gone")       # fetched again from the store
    c.look()
    c.start()
    assert c.removed == ["ovos-skill-gone"] and "ovos-skill-gone" in names(c)


def test_installed_by_hand_it_comes_along_to_a_new_image(tmp_path):
    c = image(tmp_path, "one", "ovos-skill-a")
    c.list.write_text("ovos-skill-a\n")
    c.start()
    c.run(["ovos-skill-b"])
    c.look()
    after = image(tmp_path, "two", "ovos-skill-a")
    after.start()
    after.look()
    assert after.ran == [["ovos-skill-b"]] and names(after, "ok") == ["ovos-skill-b"]


def dist(folder, name, version="1.0"):
    info = folder / f"{name.replace('-', '_')}-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n")
    (info / "entry_points.txt").write_text(f"[opm.skill]\n{name}.emkay = {name.replace('-', '_')}:Skill\n")


@pytest.fixture
def reads(tmp_path, monkeypatch):
    """A folder of packages, and how often their metadata was read."""
    monkeypatch.setattr(kept, "_seen", (None, {}))
    count, real = [], kept.metadata.distributions

    def distributions(**kw):
        count.append(1)
        return real(**kw)
    monkeypatch.setattr(kept.metadata, "distributions", distributions)
    site = tmp_path / "site-packages"
    site.mkdir()
    dist(site, "ovos-core", "3.0")
    return site, count


def test_with_nothing_installed_in_between_the_packages_are_read_once(reads):
    site, count = reads
    first = kept.installed([str(site)])
    assert kept.installed([str(site)]) == first
    assert set(first) == {"ovos-core"} and first["ovos-core"]["ids"] == ["ovos-core.emkay"]
    assert len(count) == 1


def test_a_new_package_is_seen(reads):
    site, count = reads
    kept.installed([str(site)])
    dist(site, "ovos-skill-new")
    assert set(kept.installed([str(site)])) == {"ovos-core", "ovos-skill-new"}
    assert len(count) == 2


def test_a_removed_or_updated_package_is_seen(reads):
    site, count = reads
    dist(site, "ovos-skill-gone")
    assert "ovos-skill-gone" in kept.installed([str(site)])
    shutil.rmtree(site / "ovos_skill_gone-1.0.dist-info")
    assert "ovos-skill-gone" not in kept.installed([str(site)])
    shutil.rmtree(site / "ovos_core-3.0.dist-info")
    dist(site, "ovos-core", "3.1")
    assert kept.installed([str(site)])["ovos-core"]["version"] == "3.1"
    assert len(count) == 3
