# -*- coding: utf-8 -*-
"""
authentication/sliderule_auth_manager.py
Reusable SlideRule Earth GitHub Device Flow & PAT session manager.

Official SlideRule Authenticator API:
  - Device Flow init : POST https://login.slideruleearth.io/auth/github/device
  - Device Flow poll : POST https://login.slideruleearth.io/auth/github/device/poll
  - PAT exchange     : POST https://login.slideruleearth.io/auth/github/pat
  - Token refresh    : GET  https://login.slideruleearth.io/auth/refresh/

Uses QgsNetworkAccessManager + QTimer for all GUI network interactions so the QGIS UI
never freezes and inherits native QGIS proxy & SSL/TLS certificate verification.
"""
import base64
from dataclasses import dataclass, field
import json
import re
import ssl
import time
from typing import Any, Callable, Dict, Optional
import urllib.error
import urllib.parse
import urllib.request

from qgis.PyQt.QtCore import QByteArray, QObject, QTimer, QUrl, pyqtSignal

try:
    from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest
except ImportError:
    QNetworkReply = None
    QNetworkRequest = None

try:
    from qgis.core import Qgis, QgsMessageLog, QgsNetworkAccessManager
except ImportError:
    Qgis = None
    QgsMessageLog = None
    QgsNetworkAccessManager = None

from .secure_token_storage import SecureTokenStorage


SLIDERULE_AUTH_BASE = "https://login.slideruleearth.io"
DEVICE_INIT_URL = f"{SLIDERULE_AUTH_BASE}/auth/github/device"
DEVICE_POLL_URL = f"{SLIDERULE_AUTH_BASE}/auth/github/device/poll"
PAT_AUTH_URL = f"{SLIDERULE_AUTH_BASE}/auth/github/pat"
TOKEN_REFRESH_URL = f"{SLIDERULE_AUTH_BASE}/auth/refresh/"

EXPIRY_SAFETY_MARGIN_SECONDS = 30
REQUEST_TIMEOUT_MS = 20000
MAX_CONSECUTIVE_POLL_FAILURES = 5


class AuthMethod:
    DEVICE_FLOW = "device_flow"
    PAT = "pat"


class AuthStatus:
    NOT_CONNECTED = "Not Connected"
    CONNECTING = "Connecting"
    WAITING_GITHUB = "Waiting for GitHub Authorization"
    CONNECTED = "Connected"
    SESSION_EXPIRED = "Session Expired"
    AUTH_FAILED = "Authentication Failed"


class SlideRuleAuthError(RuntimeError):
    """Sanitized, user-friendly authentication error (never embeds secrets)."""

    def __init__(self, message: str, code: str = "auth_error", http_status: int = 0):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


@dataclass
class SlideRuleSessionData:
    """Represents a validated SlideRule JWT session (distinct from GitHub PAT or device code)."""

    access_token: str
    expires_at: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    account: str = ""
    auth_method: str = AuthMethod.DEVICE_FLOW
    issued_at: float = field(default_factory=time.time)

    def is_expired(self, now: Optional[float] = None) -> bool:
        current = time.time() if now is None else now
        return current >= (float(self.expires_at) - EXPIRY_SAFETY_MARGIN_SECONDS)

    def remaining_seconds(self, now: Optional[float] = None) -> int:
        current = time.time() if now is None else now
        return max(0, int(self.expires_at - current))

    def needs_refresh(self, now: Optional[float] = None) -> bool:
        """
        Return True when the token has passed the midpoint of its lifetime
        and is not yet expired (matches SlideRule's half-life refresh policy).
        """
        current = time.time() if now is None else now
        if self.is_expired(current):
            return False
        exp = float(self.expires_at)
        issued = float(self.issued_at or current)
        if exp <= issued:
            return False
        midpoint = issued + ((exp - issued) * 0.5)
        return current >= midpoint

    def sliderule_refresh_threshold(self) -> int:
        now = time.time()
        exp = float(self.expires_at)
        if exp <= now:
            return int(now)
        return int(((exp - now) / 2.0) + now)

    def to_storage_dict(self) -> Dict[str, Any]:
        return {
            "access_token": self.access_token,
            "expires_at": float(self.expires_at),
            "metadata": self.metadata,
            "account": self.account,
            "auth_method": self.auth_method,
            "issued_at": float(self.issued_at),
        }

    @classmethod
    def from_storage_dict(cls, data: Dict[str, Any]) -> Optional["SlideRuleSessionData"]:
        token = str(data.get("access_token") or "").strip()
        exp = data.get("expires_at")
        if not token or exp is None:
            return None
        try:
            exp_val = float(exp)
        except (TypeError, ValueError):
            return None
        return cls(
            access_token=token,
            expires_at=exp_val,
            metadata=dict(data.get("metadata") or {}),
            account=str(data.get("account") or ""),
            auth_method=str(data.get("auth_method") or AuthMethod.DEVICE_FLOW),
            issued_at=float(data.get("issued_at") or time.time()),
        )


def _decode_jwt_claims(jwt_token: str) -> Dict[str, Any]:
    """Safely decode JWT payload claims (unverified local claim extraction only)."""
    try:
        parts = jwt_token.split(".")
        if len(parts) < 2:
            return {}
        payload_b64 = parts[1]
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
        claims = json.loads(decoded.decode("utf-8"))
        return claims if isinstance(claims, dict) else {}
    except Exception:
        return {}


def _extract_account_identifier(metadata: Dict[str, Any], claims: Dict[str, Any]) -> str:
    for source in (metadata, claims):
        for key in ("sub", "login", "username", "preferred_username", "user"):
            val = source.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def _parse_session_response(result: Dict[str, Any], auth_method: str) -> SlideRuleSessionData:
    if not isinstance(result, dict):
        raise SlideRuleAuthError("SlideRule returned a malformed authentication response.", code="malformed_response")

    status = str(result.get("status") or "").lower()
    token = str(result.get("token") or "").strip()
    if status != "success" or not token:
        err_msg = result.get("error_description") or result.get("error") or "Authentication did not complete."
        raise SlideRuleAuthError(str(err_msg), code=str(result.get("error") or "auth_failed"))

    metadata = dict(result.get("metadata") or {})
    claims = _decode_jwt_claims(token)
    exp_raw = metadata.get("exp") or claims.get("exp") or result.get("exp")
    if exp_raw is None:
        raise SlideRuleAuthError(
            "SlideRule authentication response omitted required token expiration metadata.",
            code="missing_exp",
        )
    try:
        expires_at = float(exp_raw)
    except (TypeError, ValueError) as exc:
        raise SlideRuleAuthError(f"Invalid SlideRule token expiration timestamp: {exc}", code="invalid_exp") from None

    if "exp" not in metadata:
        metadata["exp"] = int(expires_at)

    account = _extract_account_identifier(metadata, claims)
    iat_raw = claims.get("iat") or metadata.get("iat")
    try:
        issued_at = float(iat_raw) if iat_raw is not None else time.time()
    except (TypeError, ValueError):
        issued_at = time.time()
    return SlideRuleSessionData(
        access_token=token,
        expires_at=expires_at,
        metadata=metadata,
        account=account,
        auth_method=auth_method,
        issued_at=issued_at,
    )


def sanitize_auth_text(text: Any) -> str:
    """Redact Bearer tokens, JWTs, GitHub PATs, passwords, and Authorization headers."""
    raw = "" if text is None else str(text)
    if not raw:
        return ""
    sanitized = re.sub(r"(?i)(authorization\s*[:=]\s*['\"]?bearer\s+)[^\s'\",;]+", r"\1[REDACTED]", raw)
    sanitized = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}", r"\1[REDACTED]", sanitized)
    sanitized = re.sub(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}", "[REDACTED_JWT]", sanitized)
    sanitized = re.sub(r"\b(?:gh[pousr]_[A-Za-z0-9_]{10,}|github_pat_[A-Za-z0-9_]{10,})\b", "[REDACTED_TOKEN]", sanitized)
    sanitized = re.sub(
        r"(?i)(['\"]?(?:pat|access_token|refresh_token|password|authorization)['\"]?\s*[:=]\s*['\"]?)([^'\"\s,}&]+)",
        r"\1[REDACTED]",
        sanitized,
    )
    return sanitized


def _log_sanitized(message: str, is_error: bool = False) -> None:
    if QgsMessageLog is not None and Qgis is not None:
        level = getattr(Qgis, "Warning", 1) if is_error else getattr(Qgis, "Info", 0)
        QgsMessageLog.logMessage(sanitize_auth_text(message), "Bathymetrix-AI", level)


def _get_json_sync(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 20) -> tuple:
    """HTTPS-only synchronous GET helper for token refresh (TLS always verified)."""
    if not url.lower().startswith("https://"):
        raise SlideRuleAuthError("Only HTTPS authentication endpoints are permitted.", code="insecure_url")

    req_headers = {
        "Accept": "application/json",
        "User-Agent": "Bathymetrix-AI-QGIS",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    tls_ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=tls_ctx) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                data = json.loads(raw) if raw else {}
            except ValueError:
                data = {}
            return resp.status, data
    except urllib.error.HTTPError as http_err:
        raw = ""
        try:
            raw = http_err.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {"error": sanitize_auth_text(raw or http_err.reason)}
        return int(http_err.code), data
    except urllib.error.URLError as url_err:
        raise SlideRuleAuthError(
            f"Could not reach SlideRule authentication service: {sanitize_auth_text(url_err.reason)}",
            code="network_error",
        ) from None
    except Exception as exc:
        raise SlideRuleAuthError(
            f"Authentication network request failed: {sanitize_auth_text(exc)}",
            code="network_error",
        ) from None


def _post_json_sync(url: str, payload: Optional[Dict[str, Any]] = None, timeout: int = 20) -> tuple:
    """HTTPS-only synchronous POST helper for non-interactive/worker contexts (TLS always verified)."""
    if not url.lower().startswith("https://"):
        raise SlideRuleAuthError("Only HTTPS authentication endpoints are permitted.", code="insecure_url")

    body_bytes = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body_bytes,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Bathymetrix-AI-QGIS",
        },
        method="POST",
    )
    tls_ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=tls_ctx) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                data = json.loads(raw) if raw else {}
            except ValueError:
                data = {}
            return resp.status, data
    except urllib.error.HTTPError as http_err:
        raw = ""
        try:
            raw = http_err.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {"error": sanitize_auth_text(raw or http_err.reason)}
        return int(http_err.code), data
    except urllib.error.URLError as url_err:
        raise SlideRuleAuthError(
            f"Could not reach SlideRule authentication service: {sanitize_auth_text(url_err.reason)}",
            code="network_error",
        ) from None
    except Exception as exc:
        raise SlideRuleAuthError(
            f"Authentication network request failed: {sanitize_auth_text(exc)}",
            code="network_error",
        ) from None


class SlideRuleAuthManager(QObject):
    """
    Coordinates GitHub Device Flow and optional GitHub PAT authentication against
    https://login.slideruleearth.io using non-blocking Qt networking & timers.
    """

    statusChanged = pyqtSignal(str, str)
    deviceCodeReceived = pyqtSignal(dict)
    countdownTick = pyqtSignal(int)
    authenticated = pyqtSignal(object)
    authFailed = pyqtSignal(str, str)
    cancelled = pyqtSignal()

    def __init__(self, storage: Optional[SecureTokenStorage] = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.storage = storage or SecureTokenStorage()
        self._session: Optional[SlideRuleSessionData] = None
        self._persist_enabled: bool = True
        self._status: str = AuthStatus.NOT_CONNECTED
        self._status_message: str = "Please sign in with GitHub to access SlideRule Earth."

        # Device flow state
        self._flow_active: bool = False
        self._device_code: str = ""
        self._poll_interval_sec: int = 5
        self._device_expires_at: float = 0.0
        self._consecutive_poll_errors: int = 0
        self._active_reply = None
        self._pending_callback: Optional[Callable[[int, Dict[str, Any], Dict[str, str], str], None]] = None

        self._poll_timer = QTimer(self)
        self._poll_timer.setSingleShot(True)
        self._poll_timer.timeout.connect(self._send_poll_request)

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)

        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_request_timeout)

        # Load persisted session silently if available
        self.refresh_status_from_storage()

    @property
    def status(self) -> str:
        return self._status

    @property
    def status_message(self) -> str:
        return self._status_message

    @property
    def session(self) -> Optional[SlideRuleSessionData]:
        return self._session

    @property
    def persist_enabled(self) -> bool:
        return self._persist_enabled

    def set_persist_enabled(self, enabled: bool) -> None:
        self._persist_enabled = bool(enabled)

    def _set_status(self, status: str, message: str) -> None:
        self._status = status
        self._status_message = message
        self.statusChanged.emit(status, message)

    def refresh_status_from_storage(self) -> str:
        """Inspect active memory and secure persistent storage for a valid SlideRule session."""
        if self._session is None:
            raw = self.storage.load()
            if raw:
                loaded = SlideRuleSessionData.from_storage_dict(raw)
                if loaded is not None:
                    self._session = loaded

        if self._session is None:
            if not self._flow_active:
                self._set_status(AuthStatus.NOT_CONNECTED, "Please sign in with GitHub to access SlideRule Earth.")
            return self._status

        if self._session.is_expired():
            self._set_status(AuthStatus.SESSION_EXPIRED, "Your SlideRule session has expired. Please sign in again.")
            return self._status

        acct = f" ({self._session.account})" if self._session.account else ""
        self._set_status(AuthStatus.CONNECTED, f"Successfully connected to SlideRule Earth{acct}.")
        return self._status

    def get_valid_session(self) -> Optional[SlideRuleSessionData]:
        self.refresh_status_from_storage()
        if self._session is not None and not self._session.is_expired():
            return self._session
        return None

    def refresh_session_sync(self, timeout: int = 20) -> Optional[SlideRuleSessionData]:
        """
        Attempt synchronous JWT refresh via GET https://login.slideruleearth.io/auth/refresh/
        using the active session's Bearer JWT. Never exposes tokens in logs or exceptions.
        """
        current = self.get_valid_session()
        if current is None:
            return None

        status_code, data = _get_json_sync(
            TOKEN_REFRESH_URL,
            headers={"Authorization": f"Bearer {current.access_token}"},
            timeout=timeout,
        )
        if status_code in (401, 403):
            self.invalidate_session(clear_persistent=False, reason="SlideRule session could not be refreshed. Please sign in again.")
            raise SlideRuleAuthError("SlideRule session refresh rejected.", code="session_expired", http_status=status_code)
        if status_code != 200 or not isinstance(data, dict):
            raise SlideRuleAuthError(
                f"SlideRule token refresh failed (HTTP {status_code}).",
                code="refresh_failed",
                http_status=status_code,
            )

        new_token = str(data.get("token") or "").strip()
        if not new_token:
            raise SlideRuleAuthError("SlideRule token refresh omitted new token.", code="malformed_response")

        claims = _decode_jwt_claims(new_token)
        meta = dict(data.get("metadata") or current.metadata or {})
        exp_raw = data.get("exp") or meta.get("exp") or claims.get("exp")
        if exp_raw is None:
            raise SlideRuleAuthError("SlideRule token refresh omitted expiration timestamp.", code="missing_exp")
        try:
            expires_at = float(exp_raw)
        except (TypeError, ValueError) as exc:
            raise SlideRuleAuthError(f"Invalid refreshed expiration timestamp: {exc}", code="invalid_exp") from None
        meta["exp"] = int(expires_at)

        iat_raw = claims.get("iat") or meta.get("iat")
        try:
            issued_at = float(iat_raw) if iat_raw is not None else time.time()
        except (TypeError, ValueError):
            issued_at = time.time()

        refreshed = SlideRuleSessionData(
            access_token=new_token,
            expires_at=expires_at,
            metadata=meta,
            account=current.account or _extract_account_identifier(meta, claims),
            auth_method=current.auth_method,
            issued_at=issued_at,
        )
        self._session = refreshed
        self.storage.save(refreshed.to_storage_dict(), persist=self._persist_enabled, interactive_unlock=False)
        acct = f" ({refreshed.account})" if refreshed.account else ""
        self._set_status(AuthStatus.CONNECTED, f"Successfully connected to SlideRule Earth{acct}.")
        return refreshed

    def ensure_fresh_session(self, timeout: int = 20) -> Optional[SlideRuleSessionData]:
        """
        Centralized Bathymetrix-AI token refresh manager across all SlideRule client versions
        (5.4.3 - 5.9.1+): refreshes proactively when past token half-life and persists
        the refreshed JWT to SecureTokenStorage.
        """
        current = self.get_valid_session()
        if current is None:
            return None
        if not current.needs_refresh():
            return current
        try:
            refreshed = self.refresh_session_sync(timeout=timeout)
            return refreshed or current
        except SlideRuleAuthError as exc:
            if exc.code == "session_expired":
                raise
            _log_sanitized(f"SlideRule proactive token refresh skipped ({exc.code}): {exc}", is_error=True)
            return current if not current.is_expired() else None

    def invalidate_session(self, clear_persistent: bool = False, reason: str = "") -> None:
        """Invalidate current session (e.g. after HTTP 401)."""
        self._session = None
        if clear_persistent:
            self.storage.clear()
        msg = reason or "Your SlideRule session has expired. Please sign in again."
        self._set_status(AuthStatus.SESSION_EXPIRED, msg)

    def disconnect(self) -> None:
        """Stop pending flows and erase active and locally persisted credentials."""
        self.cancel_active_auth(emit_signal=False)
        self._session = None
        self.storage.clear()
        _log_sanitized("SlideRule local session cleared by user.")
        self._set_status(AuthStatus.NOT_CONNECTED, "Disconnected from SlideRule Earth. Local credentials removed.")

    def cancel_active_auth(self, emit_signal: bool = True) -> None:
        """Cancel any in-flight device authorization or HTTP request cleanly."""
        was_active = self._flow_active or self._active_reply is not None
        self._flow_active = False
        self._device_code = ""
        self._poll_timer.stop()
        self._countdown_timer.stop()
        self._timeout_timer.stop()
        self._pending_callback = None

        if self._active_reply is not None:
            reply = self._active_reply
            self._active_reply = None
            try:
                reply.abort()
            except Exception:
                pass
            try:
                reply.deleteLater()
            except Exception:
                pass

        if emit_signal and was_active:
            self._set_status(AuthStatus.NOT_CONNECTED, "GitHub authorization was cancelled.")
            self.cancelled.emit()

    def cleanup(self) -> None:
        """Release all timers and pending network replies on dialog close or plugin unload."""
        self.cancel_active_auth(emit_signal=False)

    # ------------------------------------------------------------------
    # Qt Asynchronous Networking (QgsNetworkAccessManager)
    # ------------------------------------------------------------------
    def _post_json_async(
        self,
        url: str,
        payload: Optional[Dict[str, Any]],
        callback: Callable[[int, Dict[str, Any], Dict[str, str], str], None],
    ) -> None:
        if QgsNetworkAccessManager is None or QNetworkRequest is None:
            # Headless unit-test fallback
            try:
                status, data = _post_json_sync(url, payload)
                callback(status, data, {}, "")
            except SlideRuleAuthError as exc:
                callback(0, {}, {}, str(exc))
            return

        if not url.lower().startswith("https://"):
            callback(0, {}, {}, "Only HTTPS endpoints are permitted.")
            return

        if self._active_reply is not None:
            try:
                self._active_reply.abort()
                self._active_reply.deleteLater()
            except Exception:
                pass
            self._active_reply = None

        req = QNetworkRequest(QUrl(url))
        try:
            req.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        except AttributeError:
            req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        req.setRawHeader(b"Accept", b"application/json")
        req.setRawHeader(b"User-Agent", b"Bathymetrix-AI-QGIS")

        nam = QgsNetworkAccessManager.instance()
        body = QByteArray(json.dumps(payload or {}).encode("utf-8"))
        self._pending_callback = callback
        reply = nam.post(req, body)
        self._active_reply = reply
        self._timeout_timer.start(REQUEST_TIMEOUT_MS)
        reply.finished.connect(lambda r=reply: self._on_async_finished(r))

    def _on_request_timeout(self) -> None:
        reply = self._active_reply
        cb = self._pending_callback
        self._active_reply = None
        self._pending_callback = None
        if reply is not None:
            try:
                reply.abort()
                reply.deleteLater()
            except Exception:
                pass
        if cb is not None:
            cb(0, {}, {}, "Connection to SlideRule authentication service timed out.")

    def _on_async_finished(self, reply) -> None:
        if reply is not self._active_reply:
            try:
                reply.deleteLater()
            except Exception:
                pass
            return

        self._timeout_timer.stop()
        cb = self._pending_callback
        self._active_reply = None
        self._pending_callback = None

        try:
            try:
                http_code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            except AttributeError:
                http_code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
            status_code = int(http_code) if http_code is not None else 0

            headers_map = {}
            for hdr_name in reply.rawHeaderList():
                try:
                    k = bytes(hdr_name).decode("latin1").lower()
                    v = bytes(reply.rawHeader(hdr_name)).decode("latin1")
                    headers_map[k] = v
                except Exception:
                    pass

            net_err_str = ""
            try:
                no_err = QNetworkReply.NetworkError.NoError
            except AttributeError:
                no_err = QNetworkReply.NoError
            if reply.error() != no_err and status_code == 0:
                net_err_str = reply.errorString() or "Network connection error."

            raw_bytes = bytes(reply.readAll())
            data: Dict[str, Any] = {}
            if raw_bytes:
                try:
                    parsed = json.loads(raw_bytes.decode("utf-8", errors="replace"))
                    if isinstance(parsed, dict):
                        data = parsed
                except ValueError:
                    data = {}
        finally:
            try:
                reply.deleteLater()
            except Exception:
                pass

        if cb is not None:
            cb(status_code, data, headers_map, net_err_str)

    # ------------------------------------------------------------------
    # Device Flow (Section 5)
    # ------------------------------------------------------------------
    def start_device_flow(self) -> None:
        """Initiate GitHub Device Flow via POST https://login.slideruleearth.io/auth/github/device."""
        self.cancel_active_auth(emit_signal=False)
        self._flow_active = True
        self._consecutive_poll_errors = 0
        self._set_status(AuthStatus.CONNECTING, "Requesting temporary authorization code from SlideRule…")
        self._post_json_async(DEVICE_INIT_URL, {}, self._handle_device_init_response)

    def _handle_device_init_response(
        self, status_code: int, data: Dict[str, Any], headers: Dict[str, str], net_error: str
    ) -> None:
        if not self._flow_active:
            return

        if net_error or status_code == 0:
            self._fail_flow("network_error", net_error or "Unable to reach SlideRule authentication service.")
            return
        if status_code >= 500:
            self._fail_flow("server_error", f"SlideRule authentication service returned server error (HTTP {status_code}).")
            return
        if status_code >= 400:
            desc = data.get("error_description") or data.get("error") or f"HTTP {status_code}"
            self._fail_flow("init_rejected", f"Could not start GitHub login: {desc}")
            return

        device_code = str(data.get("device_code") or "").strip()
        user_code = str(data.get("user_code") or "").strip()
        verification_uri = str(data.get("verification_uri") or "").strip()
        verification_uri_complete = data.get("verification_uri_complete")
        expires_in = data.get("expires_in")
        interval = data.get("interval")

        if (
            not device_code
            or not user_code
            or not verification_uri
            or expires_in is None
            or interval is None
        ):
            self._fail_flow("malformed_response", "SlideRule returned an incomplete device authorization response.")
            return

        try:
            expires_sec = int(expires_in)
            interval_sec = max(1, int(interval))
        except (TypeError, ValueError):
            self._fail_flow("malformed_response", "SlideRule returned invalid timer parameters.")
            return

        if not verification_uri_complete:
            verification_uri_complete = f"{verification_uri}?user_code={urllib.parse.quote(user_code)}"

        self._device_code = device_code
        self._poll_interval_sec = interval_sec
        self._device_expires_at = time.time() + expires_sec

        info = {
            "user_code": user_code,
            "verification_uri": verification_uri,
            "verification_uri_complete": str(verification_uri_complete),
            "expires_in": expires_sec,
            "interval": interval_sec,
        }
        self._set_status(
            AuthStatus.WAITING_GITHUB,
            "Waiting for GitHub authorization. Complete the verification in your web browser.",
        )
        self.deviceCodeReceived.emit(info)
        self._countdown_timer.start()
        self.countdownTick.emit(expires_sec)
        self._poll_timer.start(self._poll_interval_sec * 1000)

    def _on_countdown_tick(self) -> None:
        if not self._flow_active:
            self._countdown_timer.stop()
            return
        rem = max(0, int(self._device_expires_at - time.time()))
        self.countdownTick.emit(rem)
        if rem <= 0:
            self._fail_flow("expired_token", "The authorization code has expired. Please retry to get a new code.")

    def _send_poll_request(self) -> None:
        if not self._flow_active or not self._device_code:
            return
        if time.time() >= self._device_expires_at:
            self._fail_flow("expired_token", "The authorization code has expired. Please retry to get a new code.")
            return
        self._post_json_async(DEVICE_POLL_URL, {"device_code": self._device_code}, self._handle_poll_response)

    def _handle_poll_response(
        self, status_code: int, data: Dict[str, Any], headers: Dict[str, str], net_error: str
    ) -> None:
        if not self._flow_active:
            return

        if net_error or status_code == 0:
            self._consecutive_poll_errors += 1
            if self._consecutive_poll_errors >= MAX_CONSECUTIVE_POLL_FAILURES:
                self._fail_flow("network_error", net_error or "Lost connection while waiting for GitHub authorization.")
                return
            backoff = min(30, self._poll_interval_sec * self._consecutive_poll_errors)
            self._poll_timer.start(backoff * 1000)
            return

        # Handle HTTP 429 Rate Limiting cleanly
        if status_code == 429:
            retry_after = headers.get("retry-after")
            try:
                wait_sec = max(self._poll_interval_sec + 5, int(retry_after)) if retry_after else self._poll_interval_sec + 5
            except ValueError:
                wait_sec = self._poll_interval_sec + 5
            self._poll_interval_sec = min(60, wait_sec)
            self._poll_timer.start(self._poll_interval_sec * 1000)
            return

        if status_code >= 500:
            self._fail_flow("server_error", f"SlideRule authentication server error (HTTP {status_code}).")
            return

        if status_code == 400:
            err_code = str(data.get("error") or "invalid_request")
            desc = data.get("error_description") or "Authorization request was rejected or expired."
            self._fail_flow(err_code, f"GitHub authorization failed: {desc}")
            return

        if status_code == 202 or str(data.get("status") or "").lower() == "pending":
            self._consecutive_poll_errors = 0
            err_code = str(data.get("error") or "")
            if err_code == "slow_down":
                self._poll_interval_sec = min(60, self._poll_interval_sec + 5)
            elif isinstance(data.get("interval"), (int, float)):
                self._poll_interval_sec = max(1, int(data["interval"]))
            self._poll_timer.start(self._poll_interval_sec * 1000)
            return

        if status_code == 200 and str(data.get("status") or "").lower() == "success":
            try:
                session_data = _parse_session_response(data, AuthMethod.DEVICE_FLOW)
            except SlideRuleAuthError as exc:
                self._fail_flow(exc.code, str(exc))
                return
            self._complete_authentication(session_data)
            return

        err_code = str(data.get("error") or "unexpected_response")
        desc = data.get("error_description") or data.get("error") or f"Unexpected HTTP {status_code} response."
        self._fail_flow(err_code, str(desc))

    # ------------------------------------------------------------------
    # Optional PAT Flow (Section 9)
    # ------------------------------------------------------------------
    def authenticate_with_pat_async(self, pat: str) -> None:
        """Exchange a user-supplied GitHub PAT asynchronously for a SlideRule JWT."""
        clean_pat = (pat or "").strip()
        if not clean_pat:
            self.authFailed.emit("empty_pat", "Please enter a valid GitHub Personal Access Token.")
            return
        self.cancel_active_auth(emit_signal=False)
        self._flow_active = True
        self._set_status(AuthStatus.CONNECTING, "Verifying GitHub PAT with SlideRule Earth…")
        self._post_json_async(PAT_AUTH_URL, {"pat": clean_pat}, self._handle_pat_response)

    def _handle_pat_response(
        self, status_code: int, data: Dict[str, Any], headers: Dict[str, str], net_error: str
    ) -> None:
        if not self._flow_active:
            return
        self._flow_active = False

        if net_error or status_code == 0:
            self._fail_flow("network_error", net_error or "Could not reach SlideRule authentication service.")
            return
        if status_code == 429:
            self._fail_flow("rate_limited", "SlideRule authentication service rate limit reached. Please wait a moment and retry.")
            return
        if status_code >= 500:
            self._fail_flow("server_error", f"SlideRule authentication service unavailable (HTTP {status_code}).")
            return
        if status_code in (400, 401, 403):
            desc = data.get("error_description") or data.get("error") or "Invalid or expired GitHub Personal Access Token."
            self._fail_flow("invalid_pat", f"PAT authentication failed: {desc}")
            return

        try:
            session_data = _parse_session_response(data, AuthMethod.PAT)
        except SlideRuleAuthError as exc:
            self._fail_flow(exc.code, str(exc))
            return
        self._complete_authentication(session_data)

    def authenticate_with_pat_sync(self, pat: str, persist: bool = False) -> SlideRuleSessionData:
        """
        Synchronous GitHub PAT -> SlideRule JWT exchange for non-interactive/worker execution
        (e.g. SLIDERULE_GITHUB_TOKEN env var). SSL verification is always enforced.
        """
        clean_pat = (pat or "").strip()
        if not clean_pat:
            raise SlideRuleAuthError("GitHub Personal Access Token is empty.", code="empty_pat")

        status_code, data = _post_json_sync(PAT_AUTH_URL, {"pat": clean_pat}, timeout=20)
        if status_code == 429:
            raise SlideRuleAuthError("SlideRule authentication rate limit exceeded.", code="rate_limited", http_status=429)
        if status_code >= 500:
            raise SlideRuleAuthError(
                "SlideRule authentication service is temporarily unavailable.",
                code="server_error",
                http_status=status_code,
            )
        if status_code in (400, 401, 403):
            desc = data.get("error_description") or data.get("error") or "Invalid or expired GitHub PAT."
            raise SlideRuleAuthError(f"GitHub PAT rejected by SlideRule: {desc}", code="invalid_pat", http_status=status_code)
        if status_code != 200:
            raise SlideRuleAuthError(
                f"Unexpected authentication HTTP status {status_code}.", code="http_error", http_status=status_code
            )

        session_data = _parse_session_response(data, AuthMethod.PAT)
        self._session = session_data
        self.storage.save(session_data.to_storage_dict(), persist=persist, interactive_unlock=False)
        acct = f" ({session_data.account})" if session_data.account else ""
        self._set_status(AuthStatus.CONNECTED, f"Successfully connected to SlideRule Earth{acct}.")
        return session_data

    def _complete_authentication(self, session_data: SlideRuleSessionData) -> None:
        self._flow_active = False
        self._device_code = ""
        self._poll_timer.stop()
        self._countdown_timer.stop()
        self._session = session_data

        backend = self.storage.save(
            session_data.to_storage_dict(),
            persist=self._persist_enabled,
            interactive_unlock=True,
        )
        _log_sanitized(f"SlideRule authentication succeeded (storage backend: {backend}).")
        acct = f" ({session_data.account})" if session_data.account else ""
        self._set_status(AuthStatus.CONNECTED, f"Successfully connected to SlideRule Earth{acct}.")
        self.authenticated.emit(session_data)

    def _fail_flow(self, code: str, message: str) -> None:
        self._flow_active = False
        self._device_code = ""
        self._poll_timer.stop()
        self._countdown_timer.stop()
        safe_msg = sanitize_auth_text(message)
        _log_sanitized(f"SlideRule authentication failed [{code}]: {safe_msg}", is_error=True)
        self._set_status(AuthStatus.AUTH_FAILED, safe_msg)
        self.authFailed.emit(code, safe_msg)


# ----------------------------------------------------------------------
# SlideRule Client Session Integration Helper (Section 5.4)
# ------------------------------------------------------------------
def apply_jwt_to_sliderule_session(session_obj: Any, session_data: SlideRuleSessionData) -> Any:
    """
    Attach a SlideRule-issued JWT access token to a sliderule.Session instance.
    Never supplies a SlideRule JWT where a GitHub PAT is expected.
    Sets ps_token_exp to the token's expiration so SlideRule 5.4.3's legacy
    __buildauthheader does not duplicate Bathymetrix-AI's centralized refresh.
    """
    if session_obj is None:
        raise ValueError("sliderule Session instance must not be None.")
    if not session_data or not session_data.access_token:
        raise SlideRuleAuthError("Missing SlideRule JWT access token.", code="missing_jwt")
    if session_data.is_expired():
        raise SlideRuleAuthError("Your SlideRule session has expired. Please sign in again.", code="session_expired")

    session_obj.ps_access_token = session_data.access_token
    session_obj.ps_metadata = dict(session_data.metadata or {"exp": int(session_data.expires_at)})
    session_obj.ps_token_exp = int(session_data.expires_at)
    return session_obj


_GLOBAL_MANAGER: Optional[SlideRuleAuthManager] = None


def get_auth_manager() -> SlideRuleAuthManager:
    global _GLOBAL_MANAGER
    if _GLOBAL_MANAGER is None:
        _GLOBAL_MANAGER = SlideRuleAuthManager()
    return _GLOBAL_MANAGER


def shutdown_auth_manager() -> None:
    global _GLOBAL_MANAGER
    if _GLOBAL_MANAGER is not None:
        _GLOBAL_MANAGER.cleanup()
        _GLOBAL_MANAGER = None
