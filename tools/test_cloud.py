"""A house in the cloud (cloud/README.md): who gets in, and what it leaves alone. python -m pytest tools/test_cloud.py"""
import asyncio
import hashlib
import json
import sys
from pathlib import Path

import pytest
from tornado.httpclient import AsyncHTTPClient, HTTPRequest
from tornado.httpserver import HTTPServer
from tornado.testing import bind_unused_port

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import app, house, media, netscan, settings, speakers  # noqa: E402

KEY, PASSWORD = "k" * 30, "a long password"


@pytest.fixture
def cloud(monkeypatch, tmp_path):
    for name, value in {"CLOUD": True, "ADDRESS": "203.0.113.7", "KEY_SHA256": hashlib.sha256(KEY.encode()).hexdigest(),
                        "PASSWORD_MIN": 10, "DATA": tmp_path}.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(house, "set_ovos_lang", lambda lang: None)
    monkeypatch.setattr(app.speech, "lang_changed", lambda: None)
    app.WRONG.clear()
    yield
    app.WRONG.clear()


def ask(*requests):
    """[(path, body or None, who asks)] -> [(code, answer)], from one running house."""
    async def run():
        sock, port = bind_unused_port()
        server = HTTPServer(app.make_app())
        server.add_sockets([sock])
        out = []
        for path, body, ip in requests:
            r = await AsyncHTTPClient().fetch(HTTPRequest(
                f"http://127.0.0.1:{port}{path}", method="GET" if body is None else "POST",
                body=None if body is None else json.dumps(body),
                headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": ip}), raise_error=False)
            out.append((r.code, json.loads(r.body) if r.code == 200 else None))
        server.stop()
        return out
    return asyncio.run(run())


def setup(ip="198.51.100.1", **body):
    return "/api/setup", {"lang": "en-us", "password": PASSWORD, **body}, ip


def test_only_the_key_opens_it_the_first_time(cloud):
    info, none, wrong, short, right, again = ask(
        ("/api/info", None, "198.51.100.1"), setup(), setup(key="x" * 30), setup(key=KEY, password="short"), setup(key=KEY), setup(key=KEY))
    assert info[1]["needs_key"] and info[1]["password_min"] == 10 and info[1]["ca"] is None
    assert [a[0] for a in (none, wrong, short, right, again)] == [403, 403, 400, 200, 409]


def test_no_key_set_is_closed_not_open(cloud, monkeypatch):
    monkeypatch.setattr(settings, "KEY_SHA256", "")
    assert [a[0] for a in ask(setup(), setup(key=""))] == [403, 403]


def test_guessing_gets_slower_for_the_one_who_guesses(cloud):
    ask(setup(key=KEY))
    wrong = ("/api/login", {"password": "no"}, "198.51.100.9")
    codes = [a[0] for a in ask(*[wrong] * 6, ("/api/login", {"password": PASSWORD}, "198.51.100.9"),
                               ("/api/login", {"password": PASSWORD}, "198.51.100.1"))]
    assert codes == [403] * 5 + [429, 429, 200]


def test_many_guesses_at_once_are_no_way_around(cloud):
    ask(setup(key=KEY))

    async def run():
        sock, port = bind_unused_port()
        server = HTTPServer(app.make_app())
        server.add_sockets([sock])
        client = AsyncHTTPClient(force_instance=True, max_clients=40)
        rs = await asyncio.gather(*[client.fetch(HTTPRequest(
            f"http://127.0.0.1:{port}/api/login", method="POST", body=json.dumps({"password": f"no{i}"}),
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "198.51.100.9"}), raise_error=False) for i in range(30)])
        server.stop()
        return [r.code for r in rs]
    assert asyncio.run(run()).count(403) == 5


def test_an_ipv6_home_is_one(cloud):
    class H:
        class request:
            headers, remote_ip = {"X-Forwarded-For": "2001:db8:1:2:aaaa::1"}, "127.0.0.1"
    assert app._who(H) == "2001:db8:1:2::/64"


def test_nobody_asks_to_join_from_the_internet(cloud):
    assert ask(("/api/join", {"name": "me"}, "198.51.100.9"))[0][0] == 403


def test_the_qr_code_goes_straight_to_https(cloud):
    assert app.new_invite("Phone", "203.0.113.7")["url"].startswith("https://203.0.113.7/pair#t=")


def test_an_emkay_that_only_gives_a_made_up_name_gets_an_answer():
    from emkay_home import peers
    heard = []

    class Connector:
        def answer(self, device, sdp):
            heard.append(sdp)
            return "answer"

        def accept(self, device, sdp):
            heard.append(sdp)
    c = Connector()
    peers.answer_strangers(c)
    line = "a=candidate:1 1 udp 2113937151 3f0c1f1e-0000-4000-8000-0123456789ab.local 50000 typ host generation 0"
    assert c.answer("d", line) == "answer"
    c.accept("d", line.replace("3f0c1f1e-0000-4000-8000-0123456789ab.local", "10.0.0.7"))
    assert heard == ["a=candidate:1 1 udp 2113937151 192.0.2.1 50000 typ host generation 0",
                     "a=candidate:1 1 udp 2113937151 10.0.0.7 50000 typ host generation 0"]
    peers.answer_strangers(None)


def test_it_leaves_the_network_alone(cloud, monkeypatch):
    def never(*_):
        raise AssertionError("it looked around")
    for m in (netscan, speakers):
        monkeypatch.setattr(m, "_start_now", never)
        asyncio.run(m.start())
        assert not m.running()
    assert media.config()["host"] == "127.0.0.1" and media.public_url() == "https://203.0.113.7/media"


def test_at_home_nothing_changed(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DATA", tmp_path)
    monkeypatch.setattr(house, "set_ovos_lang", lambda lang: None)
    monkeypatch.setattr(app.speech, "lang_changed", lambda: None)
    app.WRONG.clear()
    info, first = ask(("/api/info", None, "192.168.1.9"), setup(password="sixsix"))
    assert "needs_key" not in info[1] and info[1]["password_min"] == 6 and first[0] == 200
    assert app.new_invite("Phone", "192.168.1.2")["url"].startswith("http://192.168.1.2/#t=")
    assert media.config()["host"] == "0.0.0.0"
