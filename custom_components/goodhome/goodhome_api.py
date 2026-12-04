"""GoodHome API Client."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

import requests

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://shkf02.goodhome.com"
USER_AGENT = "GoodHome/2010301 CFNetwork/3826.600.41 Darwin/24.6.0"
REQUEST_TIMEOUT = 10
TOKEN_LIFETIME = 86400  # Le token expire au bout de 24h
TOKEN_REFRESH_MARGIN = 3600  # Rafraîchir 1h avant l'expiration


class GoodHomeError(Exception):
    """Base error raised by the GoodHome API client."""


class GoodHomeAuthError(GoodHomeError):
    """Credentials were rejected or the token could not be renewed."""


class GoodHomeConnectionError(GoodHomeError):
    """The GoodHome cloud is unreachable or answered unexpectedly."""


class _Unauthorized(Exception):
    """Internal signal: the current token was rejected (HTTP 401)."""


class GoodHomeAPI:
    """Class to communicate with GoodHome API.

    All public methods are blocking and meant to run in an executor. Calls are
    serialized with a lock because they share the token and socket.io session.
    """

    def __init__(self, user_id, token, email=None, password=None):
        """Initialize the API client."""
        self.user_id = user_id
        self.token = token
        self.refresh_token = None
        self.email = email
        self.password = password
        self.sid = None
        self.token_expiry = None
        self._session = requests.Session()
        self._lock = threading.RLock()
        # Cache pour ETag/Last-Modified (gestion du 304)
        self._cache: dict[str, Any] = {}
        self._etags: dict[str, str] = {}
        self._last_modified: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Authentification
    # ------------------------------------------------------------------

    @staticmethod
    def _base_headers() -> dict[str, str]:
        return {
            "accept": "application/json",
            "user-agent": USER_AGENT,
            "accept-language": "fr-FR,fr;q=0.9",
            "accept-encoding": "gzip, deflate, br",
        }

    def _send(self, method: str, url: str, **kwargs) -> requests.Response:
        """Send one HTTP request without following redirects.

        The token travels in custom headers (access-token, authorization) and
        the login in the body: requests would forward them to whatever host a
        redirect points to. GoodHome never redirects these calls, so any 3xx
        other than 304 (cache) is refused.
        """
        response = self._session.request(
            method, url, allow_redirects=False, timeout=REQUEST_TIMEOUT, **kwargs
        )
        if 300 <= response.status_code < 400 and response.status_code != 304:
            raise GoodHomeConnectionError(
                f"GoodHome answered with an unexpected redirect (HTTP {response.status_code})"
            )
        return response

    def _is_token_expired(self) -> bool:
        """Check if token is expired or about to expire."""
        if self.token_expiry is None:
            return False
        return time.time() > (self.token_expiry - TOKEN_REFRESH_MARGIN)

    def _post_auth(self, path: str, payload: dict) -> dict:
        """POST to an auth endpoint and return the JSON body."""
        try:
            response = self._send(
                "POST",
                f"{BASE_URL}{path}",
                headers={**self._base_headers(), "content-type": "application/json"},
                json=payload,
            )
        except requests.RequestException as err:
            raise GoodHomeConnectionError(f"Cannot reach GoodHome: {err}") from err

        if response.status_code in (400, 401, 403):
            raise GoodHomeAuthError(f"GoodHome rejected {path} (HTTP {response.status_code})")
        if not response.ok:
            raise GoodHomeConnectionError(f"GoodHome {path} failed (HTTP {response.status_code})")
        try:
            result = response.json()
        except ValueError as err:
            raise GoodHomeConnectionError(f"Invalid JSON from GoodHome {path}") from err
        if "token" not in result:
            raise GoodHomeAuthError(f"No token in GoodHome {path} response")
        return result

    def login(self) -> bool:
        """Login with email and password to get a new token.

        Raises GoodHomeAuthError if the credentials are rejected and
        GoodHomeConnectionError if the cloud can't be reached.
        """
        if not self.email or not self.password:
            raise GoodHomeAuthError("Email and password are required to log in")

        with self._lock:
            result = self._post_auth(
                "/v1/auth/login", {"email": self.email, "password": self.password}
            )
            self.token = result["token"]
            self.user_id = result.get("id")
            self.refresh_token = result.get("refresh_token")
            self.token_expiry = time.time() + TOKEN_LIFETIME
            self.sid = None
        _LOGGER.info("Successfully logged in to GoodHome")
        return True

    def refresh_access_token(self) -> bool:
        """Refresh the access token, falling back to a full login."""
        with self._lock:
            if self.refresh_token:
                try:
                    result = self._post_auth(
                        "/v1/auth/refresh", {"refresh_token": self.refresh_token}
                    )
                except GoodHomeError as err:
                    _LOGGER.warning("Token refresh failed (%s), attempting full login", err)
                else:
                    self.token = result["token"]
                    self.refresh_token = result.get("refresh_token", self.refresh_token)
                    self.token_expiry = time.time() + TOKEN_LIFETIME
                    self.sid = None
                    _LOGGER.info("Successfully refreshed GoodHome token")
                    return True
            return self.login()

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------

    @staticmethod
    def _generate_t_param() -> str:
        """Generate a t parameter similar to Socket.io."""
        alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
        num = int(time.time() * 1000)
        result = ""
        for _ in range(7):
            result = alphabet[num % 64] + result
            num //= 64
        return result

    def _connect_socket(self) -> None:
        """Establish a Socket.io session (required by the cloud before API calls)."""
        headers = {
            **self._base_headers(),
            "accept": "*/*",
            "authorization": f"Bearer {self.token}",
        }
        base = f"{BASE_URL}/socket.io-v2/?EIO=3&transport=polling&userId={self.user_id}"

        response = self._send("GET", f"{base}&t={self._generate_t_param()}", headers=headers)
        if response.status_code == 401:
            raise _Unauthorized
        if not response.ok:
            raise GoodHomeConnectionError(
                f"Socket.io handshake failed (HTTP {response.status_code})"
            )

        marker = '"sid":"'
        text = response.text
        start = text.find(marker)
        if start == -1:
            raise GoodHomeConnectionError("No session id in Socket.io handshake")
        start += len(marker)
        self.sid = text[start : text.find('"', start)]

        # Maintenir la connexion
        self._send("GET", f"{base}&t={self._generate_t_param()}&sid={self.sid}", headers=headers)

    def _attempt(self, method, url, json, extra_headers) -> requests.Response:
        try:
            self._connect_socket()
            headers = {
                **self._base_headers(),
                # Utilisé par l'app officielle au lieu de Authorization: Bearer
                "access-token": self.token,
                **(extra_headers or {}),
            }
            if json is not None:
                headers["content-type"] = "application/json"
            response = self._send(method, url, headers=headers, json=json)
        except requests.RequestException as err:
            raise GoodHomeConnectionError(f"Error talking to GoodHome: {err}") from err
        if response.status_code == 401:
            raise _Unauthorized
        return response

    def _request(self, method, url, *, json=None, extra_headers=None) -> requests.Response:
        """Send a request, renewing the token once if it was rejected."""
        with self._lock:
            if not self.token or self._is_token_expired():
                self.refresh_access_token()
            try:
                return self._attempt(method, url, json, extra_headers)
            except _Unauthorized:
                _LOGGER.info("GoodHome token rejected, renewing it")
            self.refresh_access_token()
            try:
                return self._attempt(method, url, json, extra_headers)
            except _Unauthorized as err:
                raise GoodHomeAuthError("GoodHome rejected the renewed token") from err

    def _get_cached(self, cache_key: str, url: str, parse: Callable[[Any], Any]) -> Any:
        """GET with ETag / Last-Modified support (HTTP 304)."""
        with self._lock:
            return self._get_cached_locked(cache_key, url, parse)

    def _get_cached_locked(self, cache_key: str, url: str, parse: Callable[[Any], Any]) -> Any:
        conditional = {}
        if cache_key in self._cache:
            if cache_key in self._etags:
                conditional["If-None-Match"] = self._etags[cache_key]
            if cache_key in self._last_modified:
                conditional["If-Modified-Since"] = self._last_modified[cache_key]

        response = self._request("GET", url, extra_headers=conditional)

        if response.status_code == 304 and cache_key in self._cache:
            return self._cache[cache_key]
        if not response.ok:
            raise GoodHomeConnectionError(f"GET {url} failed (HTTP {response.status_code})")

        try:
            result = parse(response.json())
        except ValueError as err:
            raise GoodHomeConnectionError(f"Invalid JSON from {url}") from err

        if "ETag" in response.headers:
            self._etags[cache_key] = response.headers["ETag"]
        if "Last-Modified" in response.headers:
            self._last_modified[cache_key] = response.headers["Last-Modified"]
        self._cache[cache_key] = result
        return result

    def _invalidate_cache(self, device_id=None) -> None:
        """Invalidate cache for a device or all devices."""
        if device_id:
            cache_key = f"device_{device_id}"
            self._cache.pop(cache_key, None)
            self._etags.pop(cache_key, None)
            self._last_modified.pop(cache_key, None)
        else:
            self._cache.clear()
            self._etags.clear()
            self._last_modified.clear()

    # ------------------------------------------------------------------
    # Lecture
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_device(device: dict) -> dict:
        return {
            "id": device.get("_id"),
            "name": device.get("name"),
            "type": device.get("type"),
            "connected": device.get("connected", False),
            "state": device.get("state", {}),
        }

    def get_devices(self) -> list[dict]:
        """Get all devices. Raises GoodHomeError on failure."""
        return self._get_cached(
            f"devices_{self.user_id}",
            f"{BASE_URL}/v1/users/{self.user_id}/devices",
            lambda data: [self._parse_device(d) for d in data.get("devices", [])],
        )

    def get_device(self, device_id) -> dict:
        """Get a specific device. Raises GoodHomeError on failure."""
        return self._get_cached(
            f"device_{device_id}",
            f"{BASE_URL}/v1/devices/{device_id}/",
            self._parse_device,
        )

    # ------------------------------------------------------------------
    # Écriture
    # ------------------------------------------------------------------

    def _patch_state(self, device_id, parameters: dict) -> bool:
        """PATCH device parameters. Returns True on success."""
        url = f"{BASE_URL}/v1/devices/{device_id}/state"
        try:
            response = self._request("PATCH", url, json={"parameters": parameters})
        except GoodHomeError as err:
            _LOGGER.error("Failed to set %s on device %s: %s", parameters, device_id, err)
            return False
        finally:
            self._invalidate_cache(device_id)

        if not response.ok:
            _LOGGER.error(
                "Failed to set %s on device %s: HTTP %s",
                parameters,
                device_id,
                response.status_code,
            )
            return False
        _LOGGER.info("Set %s on device %s", parameters, device_id)
        return True

    def set_temperature(self, device_id, temperature) -> bool:
        """Set target temperature (override mode) for a device."""
        return self._patch_state(
            device_id, {"overrideTemp": temperature, "targetMode": 8}
        )

    def set_mode(self, device_id, mode) -> bool:
        """Set targetMode for a device."""
        return self._patch_state(device_id, {"targetMode": mode})

    def identify_device(self, device_id) -> bool:
        """Make the device beep for identification."""
        return self._patch_state(device_id, {"ping": 1})

    def set_parameter(self, device_id, parameter_name, value) -> bool:
        """Set a generic parameter (bool stays bool, int stays int)."""
        return self._patch_state(device_id, {parameter_name: value})

    def set_parameters(self, device_id, parameters: dict) -> bool:
        """Set several parameters in one request."""
        return self._patch_state(device_id, dict(parameters))

    def set_setpoint(self, device_id, temp_type, temperature) -> bool:
        """Set a temperature setpoint (comfTemp, ecoTemp, antifTemp)."""
        return self._patch_state(device_id, {temp_type: round(float(temperature), 1)})
