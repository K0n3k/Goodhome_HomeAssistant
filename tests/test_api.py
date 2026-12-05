"""Tests for the GoodHome cloud client, with a scripted aiohttp session."""
from __future__ import annotations

import asyncio
import json

import aiohttp
import pytest

from custom_components.goodhome.goodhome_api import (
    REQUEST_TIMEOUT,
    GoodHomeAPI,
    GoodHomeAuthError,
    GoodHomeConnectionError,
)


class Resp:
    """Minimal aiohttp response stand-in (used as an async context manager)."""

    def __init__(self, status, body=None, text=None, headers=None):
        self.status = status
        self._text = text if text is not None else ("" if body is None else json.dumps(body))
        self.headers = headers or {}

    async def text(self):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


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
                if isinstance(answer, BaseException):
                    raise answer
                return answer
        raise AssertionError(f"unexpected {method} {url}")

    def get(self, *args, **kwargs):
        raise AssertionError("request bypassed GoodHomeAPI._send")

    post = patch = get


SOCKET = Resp(200, text='96:0{"sid":"abc123","upgrades":[]}')
LOGIN = Resp(200, {"token": "t1", "id": "u1", "refresh_token": "r1"})
DEVICES = Resp(
    200,
    {"devices": [{"_id": "d1", "name": "Salon", "connected": True, "state": {"targetTemp": 19}}]},
    headers={"ETag": "e1"},
)


def make_api(script, *, logged_in=False) -> GoodHomeAPI:
    api = GoodHomeAPI(ScriptedSession(script), None, None, "a@b.c", "pw")
    if logged_in:
        api.user_id, api.token, api.refresh_token = "u1", "old-token", "r1"
    return api


async def test_login_stores_token() -> None:
    api = make_api({"/v1/auth/login": [LOGIN]})
    assert await api.login()
    assert (api.token, api.user_id, api.refresh_token) == ("t1", "u1", "r1")


@pytest.mark.parametrize("status", [400, 401, 403])
async def test_login_rejected(status) -> None:
    api = make_api({"/v1/auth/login": [Resp(status, {"error": "bad"})]})
    with pytest.raises(GoodHomeAuthError):
        await api.login()


@pytest.mark.parametrize("error", [aiohttp.ClientConnectionError("down"), asyncio.TimeoutError()])
async def test_login_unreachable(error) -> None:
    api = make_api({"/v1/auth/login": [error]})
    with pytest.raises(GoodHomeConnectionError):
        await api.login()


@pytest.mark.parametrize("body", [["not", "a", "dict"], {"id": "u1"}, {"token": ""}])
async def test_login_without_a_token_is_not_a_wrong_password(body) -> None:
    """A 200 without a token is a cloud hiccup: no re-login form for that."""
    api = make_api({"/v1/auth/login": [Resp(200, body)]})
    with pytest.raises(GoodHomeConnectionError):
        await api.login()


class UndecodableResp(Resp):
    async def text(self):
        raise UnicodeDecodeError("utf-8", bytes([0xFF]), 0, 1, "invalid start byte")


async def test_undecodable_answer_is_a_connection_error() -> None:
    api = make_api({"/v1/auth/login": [UndecodableResp(200)]})
    with pytest.raises(GoodHomeConnectionError):
        await api.login()


async def test_errors_never_carry_the_token() -> None:
    """repr() of an aiohttp ClientResponseError includes the request headers."""
    from aiohttp.client_reqrep import RequestInfo
    from multidict import CIMultiDict, CIMultiDictProxy
    from yarl import URL

    url = URL("https://shkf02.goodhome.com/v1/users/u1/devices")
    info = RequestInfo(url, "GET", CIMultiDictProxy(CIMultiDict({"access-token": "old-token"})), url)
    error = aiohttp.ClientResponseError(info, (), status=400, message="Bad header")
    api = make_api({"socket.io": [SOCKET], "/devices": [error]}, logged_in=True)
    with pytest.raises(GoodHomeConnectionError) as err:
        await api.get_devices()
    assert "old-token" not in str(err.value)
    assert "old-token" not in repr(err.value)
    assert "ClientResponseError" in str(err.value)


async def test_get_devices_uses_etag_cache() -> None:
    api = make_api({"/v1/auth/login": [LOGIN], "socket.io": [SOCKET], "/devices": [DEVICES, Resp(304)]})
    await api.login()
    first = await api.get_devices()
    assert first[0]["id"] == "d1"
    assert await api.get_devices() == first
    assert api._session.calls[-1][2]["headers"]["If-None-Match"] == "e1"


async def test_rejected_socket_handshake_renews_token() -> None:
    """An expired token is refused at the socket.io handshake: refresh and retry."""
    api = make_api(
        {
            "/v1/auth/refresh": [Resp(200, {"token": "t2"})],
            "socket.io": [Resp(401), SOCKET],
            "/devices": [DEVICES],
        },
        logged_in=True,
    )
    assert (await api.get_devices())[0]["id"] == "d1"
    assert api.token == "t2"


async def test_failed_refresh_falls_back_to_login() -> None:
    api = make_api(
        {
            "/v1/auth/refresh": [Resp(500)],
            "/v1/auth/login": [LOGIN],
            "socket.io": [SOCKET],
            "/devices": [Resp(401), DEVICES],
        },
        logged_in=True,
    )
    assert (await api.get_devices())[0]["id"] == "d1"
    assert api.token == "t1"


async def test_handshake_without_session_id() -> None:
    api = make_api({"socket.io": [Resp(200, text='96:0{"sid":"abc')]}, logged_in=True)
    with pytest.raises(GoodHomeConnectionError):
        await api.get_devices()


async def test_server_error_raises() -> None:
    api = make_api({"socket.io": [SOCKET], "/devices": [Resp(502)]}, logged_in=True)
    with pytest.raises(GoodHomeConnectionError):
        await api.get_devices()


async def test_command_payloads() -> None:
    api = make_api({"socket.io": [SOCKET], "/state": [Resp(200, {})]}, logged_in=True)

    def last_body():
        return api._session.calls[-1][2]["json"]

    assert await api.set_temperature("d1", 21.5)
    assert last_body() == {"parameters": {"overrideTemp": 21.5, "targetMode": 8}}
    assert await api.set_setpoint("d1", "ecoTemp", "17.04")
    assert last_body() == {"parameters": {"ecoTemp": 17.0}}
    assert await api.set_parameter("d1", "window", True)
    assert last_body() == {"parameters": {"window": True}}
    assert await api.set_mode("d1", 9)
    assert last_body() == {"parameters": {"targetMode": 9}}
    assert await api.identify_device("d1")
    assert last_body() == {"parameters": {"ping": 1}}
    assert await api.set_parameters("d1", {"noprog": False, "targetMode": 0})
    assert last_body() == {"parameters": {"noprog": False, "targetMode": 0}}


async def test_command_forces_a_fresh_device_list() -> None:
    """After a command, the next poll must not send If-None-Match."""
    api = make_api(
        {"socket.io": [SOCKET], "/devices": [DEVICES], "/state": [Resp(200, {})]}, logged_in=True
    )
    await api.get_devices()
    await api.set_mode("d1", 9)
    await api.get_devices()
    assert "If-None-Match" not in api._session.calls[-1][2]["headers"]


async def test_command_failure_returns_false() -> None:
    api = make_api({"socket.io": [SOCKET], "/state": [Resp(500)]}, logged_in=True)
    assert await api.set_mode("d1", 9) is False


async def test_calls_are_serialized() -> None:
    """Commands share the token and socket session: one call at a time."""
    api = make_api({"socket.io": [SOCKET], "/state": [Resp(200, {})], "/devices": [DEVICES]}, logged_in=True)
    results = await asyncio.gather(api.set_mode("d1", 1), api.get_devices(), api.set_mode("d1", 2))
    assert results[0] is True and results[2] is True
    # Each call does handshake + keep-alive + request, never interleaved
    methods = [(m, u.rsplit("/", 1)[-1]) for m, u, _ in api._session.calls]
    assert len(methods) == 9
    for i in range(0, 9, 3):
        assert methods[i][1] == methods[i + 1][1] == ""  # socket.io-v2/


async def test_requests_never_follow_redirects() -> None:
    api = make_api({"/v1/auth/login": [LOGIN], "socket.io": [SOCKET], "/devices": [DEVICES], "/state": [Resp(200, {})]})
    await api.login()
    await api.get_devices()
    await api.set_mode("d1", 1)
    assert api._session.calls
    for _, _, kwargs in api._session.calls:
        assert kwargs["allow_redirects"] is False
        assert kwargs["timeout"].total == REQUEST_TIMEOUT


REDIRECT = Resp(302, headers={"Location": "https://elsewhere.example/"})


async def test_redirected_login_is_refused() -> None:
    api = make_api({"/v1/auth/login": [REDIRECT]})
    with pytest.raises(GoodHomeConnectionError) as err:
        await api.login()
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
async def test_redirected_requests_are_refused(script) -> None:
    api = make_api(script, logged_in=True)
    with pytest.raises(GoodHomeConnectionError):
        await api.get_devices()


async def test_redirected_command_reports_failure() -> None:
    api = make_api({"socket.io": [SOCKET], "/state": [Resp(302)]}, logged_in=True)
    assert await api.set_parameter("d1", "window", True) is False


class HangingResp(Resp):
    """A cloud that accepts the connection and never answers."""

    async def __aenter__(self):
        await asyncio.sleep(3600)


@pytest.fixture
def short_deadline(monkeypatch):
    monkeypatch.setattr("custom_components.goodhome.goodhome_api.OPERATION_TIMEOUT", 0.05, raising=False)


async def test_slow_cloud_poll_gives_up(short_deadline) -> None:
    api = make_api({"socket.io": [HangingResp(200)]}, logged_in=True)
    with pytest.raises(GoodHomeConnectionError):
        await asyncio.wait_for(api.get_devices(), 2)


async def test_slow_cloud_login_gives_up(short_deadline) -> None:
    api = make_api({"/v1/auth/login": [HangingResp(200)]})
    with pytest.raises(GoodHomeConnectionError):
        await asyncio.wait_for(api.login(), 2)


async def test_command_behind_a_stuck_call_gives_up(short_deadline) -> None:
    """A command waiting for the lock counts against its own deadline."""
    api = make_api({"socket.io": [HangingResp(200)], "/state": [Resp(200, {})]}, logged_in=True)
    poll = asyncio.ensure_future(api.get_devices())
    await asyncio.sleep(0)  # the poll takes the lock
    assert await asyncio.wait_for(api.set_mode("d1", 9), 1) is False
    with pytest.raises(GoodHomeConnectionError):
        await asyncio.wait_for(poll, 2)
