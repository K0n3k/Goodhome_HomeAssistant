"""Tests for the GoodHome cloud client, with a scripted HTTP session."""
from __future__ import annotations

import json

import pytest
import requests

from custom_components.goodhome.goodhome_api import (
    REQUEST_TIMEOUT,
    GoodHomeAPI,
    GoodHomeAuthError,
    GoodHomeConnectionError,
)


class Resp:
    """Minimal requests.Response stand-in."""

    def __init__(self, status, body=None, text=None, headers=None):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else json.dumps(body or {})
        self.headers = headers or {}
        self.ok = 200 <= status < 400

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body


class ScriptedSession:
    """Answers by URL fragment; the last answer of a list repeats."""

    def __init__(self, script):
        self.script = script
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url.split("?")[0], kwargs))
        for fragment, answers in self.script.items():
            if fragment in url:
                answer = answers[0] if len(answers) == 1 else answers.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f"unexpected {method} {url}")

    def get(self, *args, **kwargs):
        raise AssertionError("request bypassed GoodHomeAPI._send")

    post = get


SOCKET = Resp(200, text='96:0{"sid":"abc123","upgrades":[]}')
LOGIN = Resp(200, {"token": "t1", "id": "u1", "refresh_token": "r1"})
DEVICES = Resp(
    200,
    {"devices": [{"_id": "d1", "name": "Salon", "connected": True, "state": {"targetTemp": 19}}]},
    headers={"ETag": "e1"},
)


def make_api(script, *, logged_in=False) -> GoodHomeAPI:
    api = GoodHomeAPI(None, None, "a@b.c", "pw")
    api._session = ScriptedSession(script)
    if logged_in:
        api.user_id, api.token, api.refresh_token = "u1", "old-token", "r1"
    return api


def test_login_stores_token() -> None:
    api = make_api({"/v1/auth/login": [LOGIN]})
    assert api.login()
    assert (api.token, api.user_id, api.refresh_token) == ("t1", "u1", "r1")


@pytest.mark.parametrize("status", [400, 401, 403])
def test_login_rejected(status) -> None:
    api = make_api({"/v1/auth/login": [Resp(status, {"error": "bad"})]})
    with pytest.raises(GoodHomeAuthError):
        api.login()


def test_login_unreachable() -> None:
    api = make_api({"/v1/auth/login": [requests.ConnectionError("down")]})
    with pytest.raises(GoodHomeConnectionError):
        api.login()


def test_get_devices_uses_etag_cache() -> None:
    api = make_api({"/v1/auth/login": [LOGIN], "socket.io": [SOCKET], "/devices": [DEVICES, Resp(304)]})
    api.login()
    first = api.get_devices()
    assert first[0]["id"] == "d1"
    assert api.get_devices() == first
    assert api._session.calls[-1][2]["headers"]["If-None-Match"] == "e1"


def test_rejected_socket_handshake_renews_token() -> None:
    """An expired token is refused at the socket.io handshake: refresh and retry."""
    api = make_api(
        {
            "/v1/auth/refresh": [Resp(200, {"token": "t2"})],
            "socket.io": [Resp(401), SOCKET],
            "/devices": [DEVICES],
        },
        logged_in=True,
    )
    assert api.get_devices()[0]["id"] == "d1"
    assert api.token == "t2"


def test_failed_refresh_falls_back_to_login() -> None:
    api = make_api(
        {
            "/v1/auth/refresh": [Resp(500)],
            "/v1/auth/login": [LOGIN],
            "socket.io": [SOCKET],
            "/devices": [Resp(401), DEVICES],
        },
        logged_in=True,
    )
    assert api.get_devices()[0]["id"] == "d1"
    assert api.token == "t1"


def test_server_error_raises() -> None:
    api = make_api({"socket.io": [SOCKET], "/devices": [Resp(502)]}, logged_in=True)
    with pytest.raises(GoodHomeConnectionError):
        api.get_devices()


def test_command_payloads() -> None:
    api = make_api({"socket.io": [SOCKET], "/state": [Resp(200, {})]}, logged_in=True)

    def last_body():
        return api._session.calls[-1][2]["json"]

    assert api.set_temperature("d1", 21.5)
    assert last_body() == {"parameters": {"overrideTemp": 21.5, "targetMode": 8}}
    assert api.set_setpoint("d1", "ecoTemp", "17.04")
    assert last_body() == {"parameters": {"ecoTemp": 17.0}}
    assert api.set_parameter("d1", "window", True)
    assert last_body() == {"parameters": {"window": True}}
    assert api.set_mode("d1", 9)
    assert last_body() == {"parameters": {"targetMode": 9}}
    assert api.identify_device("d1")
    assert last_body() == {"parameters": {"ping": 1}}
    assert api.set_parameters("d1", {"noprog": False, "targetMode": 0})
    assert last_body() == {"parameters": {"noprog": False, "targetMode": 0}}


def test_command_failure_returns_false() -> None:
    api = make_api({"socket.io": [SOCKET], "/state": [Resp(500)]}, logged_in=True)
    assert api.set_mode("d1", 9) is False


def test_requests_never_follow_redirects() -> None:
    api = make_api({"/v1/auth/login": [LOGIN], "socket.io": [SOCKET], "/devices": [DEVICES], "/state": [Resp(200, {})]})
    api.login()
    api.get_devices()
    api.set_mode("d1", 1)
    assert api._session.calls
    for _, _, kwargs in api._session.calls:
        assert kwargs["allow_redirects"] is False
        assert kwargs["timeout"] == REQUEST_TIMEOUT


REDIRECT = Resp(302, headers={"Location": "https://elsewhere.example/"})


def test_redirected_login_is_refused() -> None:
    api = make_api({"/v1/auth/login": [REDIRECT]})
    with pytest.raises(GoodHomeConnectionError) as err:
        api.login()
    assert "elsewhere" not in str(err.value)
    assert len(api._session.calls) == 1


@pytest.mark.parametrize(
    "script",
    [
        {"socket.io": [REDIRECT]},
        {"socket.io": [SOCKET], "/devices": [Resp(301, headers={"Location": "x"})]},
        {"socket.io": [SOCKET, Resp(307, headers={"Location": "x"})]},
    ],
    ids=["handshake", "api-call", "keep-alive"],
)
def test_redirected_requests_are_refused(script) -> None:
    api = make_api(script, logged_in=True)
    with pytest.raises(GoodHomeConnectionError):
        api.get_devices()


def test_redirected_command_reports_failure() -> None:
    api = make_api({"socket.io": [SOCKET], "/state": [Resp(302)]}, logged_in=True)
    assert api.set_parameter("d1", "window", True) is False
