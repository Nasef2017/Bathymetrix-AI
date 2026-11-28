# -*- coding: utf-8 -*-
"""
authentication/secure_token_storage.py
Encrypted credential storage for Bathymetrix-AI SlideRule sessions.

Storage backend priority:
  1. QGIS Authentication Manager (QgsAuthManager) - cross-platform (Windows/macOS/Linux).
  2. Windows Credential Manager via Win32 Advapi32 (when running on Windows without an unlocked QgsAuthManager).
  3. In-memory only (when persistence is disabled or unavailable).

Tokens are never persisted to plain-text files, unencrypted QSettings, project files,
processing parameters, or log outputs.
"""
import ctypes
from ctypes import wintypes
import json
import sys
from typing import Optional

try:
    from qgis.core import QgsApplication, QgsAuthMethodConfig
except ImportError:  # Allows standalone mocked unit testing outside QGIS
    QgsApplication = None
    QgsAuthMethodConfig = None


QGIS_AUTH_CONFIG_ID = "bmx_sr_jwt1"
QGIS_AUTH_CONFIG_NAME = "Bathymetrix-AI SlideRule Session"
QGIS_AUTH_URI = "https://login.slideruleearth.io"
WINCRED_TARGET = "Bathymetrix-AI/SlideRuleSession"


class _WindowsCredentialVault:
    """Minimal ctypes bridge to Windows Credential Manager (Advapi32.dll)."""

    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    @classmethod
    def _available(cls) -> bool:
        return sys.platform == "win32" and hasattr(ctypes, "windll")

    @classmethod
    def write(cls, target: str, account: str, secret_payload: str) -> bool:
        if not cls._available():
            return False
        try:
            advapi32 = ctypes.windll.advapi32
            advapi32.CredWriteW.argtypes = [ctypes.POINTER(cls._CREDENTIALW), wintypes.DWORD]
            advapi32.CredWriteW.restype = wintypes.BOOL

            blob_bytes = secret_payload.encode("utf-8")
            blob_arr = (ctypes.c_ubyte * len(blob_bytes))(*blob_bytes)

            cred = cls._CREDENTIALW()
            cred.Flags = 0
            cred.Type = cls.CRED_TYPE_GENERIC
            cred.TargetName = target
            cred.Comment = "Bathymetrix-AI SlideRule encrypted session"
            cred.CredentialBlobSize = len(blob_bytes)
            cred.CredentialBlob = ctypes.cast(blob_arr, ctypes.POINTER(ctypes.c_ubyte))
            cred.Persist = cls.CRED_PERSIST_LOCAL_MACHINE
            cred.AttributeCount = 0
            cred.Attributes = None
            cred.TargetAlias = None
            cred.UserName = account or "sliderule"
            return bool(advapi32.CredWriteW(ctypes.byref(cred), 0))
        except Exception:
            return False

    @classmethod
    def read(cls, target: str) -> Optional[str]:
        if not cls._available():
            return None
        pcred = ctypes.POINTER(cls._CREDENTIALW)()
        try:
            advapi32 = ctypes.windll.advapi32
            advapi32.CredReadW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.POINTER(ctypes.POINTER(cls._CREDENTIALW)),
            ]
            advapi32.CredReadW.restype = wintypes.BOOL
            advapi32.CredFree.argtypes = [ctypes.c_void_p]
            advapi32.CredFree.restype = None

            if not advapi32.CredReadW(target, cls.CRED_TYPE_GENERIC, 0, ctypes.byref(pcred)):
                return None
            cred = pcred.contents
            if not cred.CredentialBlob or cred.CredentialBlobSize <= 0:
                return None
            raw = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            return raw.decode("utf-8")
        except Exception:
            return None
        finally:
            if pcred:
                try:
                    ctypes.windll.advapi32.CredFree(pcred)
                except Exception:
                    pass

    @classmethod
    def delete(cls, target: str) -> bool:
        if not cls._available():
            return False
        try:
            advapi32 = ctypes.windll.advapi32
            advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
            advapi32.CredDeleteW.restype = wintypes.BOOL
            return bool(advapi32.CredDeleteW(target, cls.CRED_TYPE_GENERIC, 0))
        except Exception:
            return False


class SecureTokenStorage:
    """
    Stores serialized SlideRule session payloads cleanly in OS/QGIS encrypted storage,
    or keeps them strictly in process memory when persistence is disabled.
    """

    def __init__(self):
        self._memory_payload: Optional[str] = None

    @staticmethod
    def _qgis_auth_manager():
        if QgsApplication is None:
            return None
        try:
            am = QgsApplication.authManager()
            if am is None or am.isDisabled():
                return None
            return am
        except Exception:
            return None

    def _save_qgis_auth(self, account: str, payload_json: str, interactive: bool) -> bool:
        am = self._qgis_auth_manager()
        if am is None or QgsAuthMethodConfig is None:
            return False
        try:
            if not am.masterPasswordIsSet():
                if not interactive:
                    return False
                if not am.setMasterPassword(True):
                    return False

            available = am.availableAuthMethodConfigs()
            existing = QGIS_AUTH_CONFIG_ID in available
            cfg = QgsAuthMethodConfig()
            if existing:
                am.loadAuthenticationConfig(QGIS_AUTH_CONFIG_ID, cfg, True)
            else:
                cfg.setId(QGIS_AUTH_CONFIG_ID)

            cfg.setName(QGIS_AUTH_CONFIG_NAME)
            cfg.setMethod("Basic")
            cfg.setUri(QGIS_AUTH_URI)
            cfg.setConfig("username", account or "sliderule")
            cfg.setConfig("password", payload_json)
            if not cfg.isValid():
                return False
            if existing:
                return bool(am.updateAuthenticationConfig(cfg))
            return bool(am.storeAuthenticationConfig(cfg))
        except Exception:
            return False

    def _load_qgis_auth(self) -> Optional[str]:
        am = self._qgis_auth_manager()
        if am is None or QgsAuthMethodConfig is None:
            return None
        try:
            if not am.masterPasswordIsSet():
                return None
            available = am.availableAuthMethodConfigs()
            if QGIS_AUTH_CONFIG_ID not in available:
                return None
            cfg = QgsAuthMethodConfig()
            if not am.loadAuthenticationConfig(QGIS_AUTH_CONFIG_ID, cfg, True) or not cfg.isValid():
                return None
            raw = cfg.config("password", "")
            return raw or None
        except Exception:
            return None

    def _delete_qgis_auth(self) -> bool:
        am = self._qgis_auth_manager()
        if am is None:
            return False
        try:
            available = am.availableAuthMethodConfigs()
            if QGIS_AUTH_CONFIG_ID in available:
                return bool(am.removeAuthenticationConfig(QGIS_AUTH_CONFIG_ID))
        except Exception:
            pass
        return False

    def is_persistent_available(self) -> bool:
        return bool(self._qgis_auth_manager() is not None or _WindowsCredentialVault._available())

    def save(self, payload: dict, persist: bool = True, interactive_unlock: bool = True) -> str:
        """
        Save session payload dict.
        Returns backend name used: 'qgis_auth', 'win_cred', or 'memory'.
        """
        serialized = json.dumps(payload, separators=(",", ":"))
        self._memory_payload = serialized
        if not persist:
            self.clear_persistent_only()
            return "memory"

        account = str(payload.get("account") or "sliderule")
        if sys.platform == "win32" and _WindowsCredentialVault.write(WINCRED_TARGET, account, serialized):
            # Prefer Windows Credential Manager on Windows so users don't face extra master-password prompts
            self._save_qgis_auth(account, serialized, interactive=False)
            return "win_cred"
        if self._save_qgis_auth(account, serialized, interactive=interactive_unlock):
            return "qgis_auth"
        if _WindowsCredentialVault.write(WINCRED_TARGET, account, serialized):
            return "win_cred"
        return "memory"

    def load(self) -> Optional[dict]:
        """Load session payload from memory or secure persistent storage."""
        for candidate in (
            self._memory_payload,
            _WindowsCredentialVault.read(WINCRED_TARGET) if sys.platform == "win32" else None,
            self._load_qgis_auth(),
        ):
            if candidate:
                try:
                    data = json.loads(candidate)
                    if isinstance(data, dict) and data.get("access_token"):
                        self._memory_payload = candidate
                        return data
                except (ValueError, TypeError):
                    continue
        return None

    def clear_persistent_only(self) -> None:
        if sys.platform == "win32":
            _WindowsCredentialVault.delete(WINCRED_TARGET)
        self._delete_qgis_auth()

    def clear(self) -> None:
        """Clear both in-memory and persistent stored session data."""
        self._memory_payload = None
        self.clear_persistent_only()
