# -*- coding: utf-8 -*-
"""
providers/sliderule_compat.py
Small version-aware compatibility layer across verified SlideRule Python client versions
(individually tested: 5.4.3, 5.8.1, and 5.9.1; minimum supported: >= 5.4.3).
"""
import importlib.metadata as importlib_metadata
import inspect
import re
import sys
from typing import Any, Optional, Tuple


MIN_SUPPORTED_SLIDERULE = "5.4.3"
MIN_VERIFIED_SLIDERULE = MIN_SUPPORTED_SLIDERULE
MAX_VERIFIED_SLIDERULE = "5.9.1"
TESTED_SLIDERULE_VERSIONS: Tuple[str, ...] = ("5.4.3", "5.8.1", "5.9.1")
VERIFIED_SLIDERULE_RANGE = f"{MIN_SUPPORTED_SLIDERULE} - {MAX_VERIFIED_SLIDERULE}"
SLIDERULE_SUPPORTED_ATL24_RELEASE = "003"


def _parse_ver_tuple(ver_str: Optional[str]) -> Optional[Tuple[int, ...]]:
    if not ver_str:
        return None
    nums = [int(x) for x in re.findall(r"\d+", str(ver_str))]
    return tuple(nums[:3]) if nums else None


def check_sliderule_version_compatibility(version_str: Optional[str]) -> Tuple[str, str]:
    """
    Distinguish minimum supported version (>=5.4.3), individually tested versions
    (5.4.3, 5.8.1, 5.9.1), and out-of-range client versions.
    Returns (status, warning_message).
    """
    tested_list = ", ".join(TESTED_SLIDERULE_VERSIONS)
    if not version_str:
        return (
            "unknown",
            f"Installed SlideRule client version could not be determined. "
            f"Minimum supported: {MIN_SUPPORTED_SLIDERULE}; individually tested: {tested_list}.",
        )

    parsed = _parse_ver_tuple(version_str)
    min_t = _parse_ver_tuple(MIN_SUPPORTED_SLIDERULE)
    max_t = _parse_ver_tuple(MAX_VERIFIED_SLIDERULE)
    if parsed is None or min_t is None or max_t is None:
        return (
            "unknown",
            f"Unrecognized SlideRule client version '{version_str}'. "
            f"Verified compatibility range: {VERIFIED_SLIDERULE_RANGE} (tested: {tested_list}).",
        )

    if parsed < min_t:
        return (
            "below_minimum",
            f"Installed SlideRule client v{version_str} is below minimum supported v{MIN_SUPPORTED_SLIDERULE}. "
            f"Individually tested versions: {tested_list}.",
        )
    if parsed > max_t:
        return (
            "above_verified",
            f"Installed SlideRule client v{version_str} is outside the verified compatibility range "
            f"({VERIFIED_SLIDERULE_RANGE}; individually tested: {tested_list}). Behavior may differ.",
        )

    clean_ver = str(version_str).strip()
    if clean_ver in TESTED_SLIDERULE_VERSIONS:
        return ("tested", "")

    return (
        "within_range_untested",
        f"Installed SlideRule client v{version_str} is within supported range {VERIFIED_SLIDERULE_RANGE}, "
        f"but only {tested_list} were individually tested.",
    )


def sanitize_sliderule_text(text: Any) -> str:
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


def get_sliderule_client_version(sr_module: Any = None) -> Optional[str]:
    """Return installed SlideRule Python client version string if detectable."""
    try:
        return importlib_metadata.version("sliderule")
    except Exception:
        pass
    pkg = sys.modules.get("sliderule") or sr_module
    if pkg is not None:
        ver = getattr(pkg, "__version__", None)
        if ver:
            return str(ver)
    return None


def create_sliderule_session(
    sr_module: Any,
    *,
    domain: str = "slideruleearth.io",
    cluster: str = "sliderule",
    verbose: bool = False,
    rethrow: bool = True,
    ssl_verify: bool = True,
) -> Any:
    """
    Construct a sliderule.Session safely across client versions:
    - In 5.4.3: Session.__init__ does not accept `is_public` and skips auth when cluster=='sliderule'.
    - In 5.8.1/5.9.1+: Session.__init__ accepts `is_public`. Passing `is_public=True` is REQUIRED
      in 5.9.1+ to prevent Session.__init__ from invoking blocking console GitHub auth before
      Bathymetrix-AI attaches the QGIS-managed JWT (`ps_access_token`).
    - TLS verification is strictly enforced (ssl_verify must remain True).
    """
    if not ssl_verify:
        raise ValueError("TLS certificate verification must remain enabled for SlideRule sessions.")
    if sr_module is None or not hasattr(sr_module, "Session"):
        raise ImportError("Invalid sliderule module: Session class is unavailable.")

    kwargs: dict[str, Any] = {
        "domain": domain,
        "cluster": cluster,
        "verbose": verbose,
        "rethrow": rethrow,
        "ssl_verify": True,
    }
    try:
        sig = inspect.signature(sr_module.Session.__init__)
        if "is_public" in sig.parameters:
            kwargs["is_public"] = True
    except (TypeError, ValueError):
        pass

    return sr_module.Session(**kwargs)


def bind_global_sliderule_session(session_obj: Any) -> None:
    """Bind the active Session instance on sliderule module globals for earthdata/checksession helpers."""
    submodule = sys.modules.get("sliderule.sliderule")
    package = sys.modules.get("sliderule")
    if submodule is not None:
        submodule.slideruleSession = session_obj
    if package is not None:
        package.slideruleSession = session_obj


def classify_sliderule_error(exc: Exception) -> str:
    """
    Classify SlideRule client/HTTP exceptions consistently across 5.4.3 and 5.8.1/5.9.1+:
    - 5.4.3 formats 401/403 as 'HTTP error <401>' / 'HTTP error <403>'.
    - 5.8.1/5.9.1+ format both 401 and 403 as 'Invalid access token'.
    """
    msg = str(exc).lower()
    if "401" in msg or "expired" in msg or "invalid access token" in msg:
        return "auth_expired"
    if "403" in msg or "unauthorized" in msg or "authorization" in msg:
        return "auth_rejected"
    if "503" in msg or "502" in msg or "500" in msg or "heavy load" in msg:
        return "server_unavailable"
    if "ssl" in msg or "certificate" in msg:
        return "ssl_error"
    return "other"
