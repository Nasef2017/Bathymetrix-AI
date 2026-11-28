# SlideRule GitHub Authentication Guide — Bathymetrix-AI

> **Scope Notice:** Downloading ICESat-2 ATL24 data through SlideRule requires GitHub authentication. All other Bathymetrix-AI processing tools remain accessible without authentication.

## Overview

Bathymetrix-AI integrates with the official **SlideRule Earth Authenticator** (`https://login.slideruleearth.io`) inside **2.2 ICESat-2 Data Downloader (ATL24)** (`sdb_tools:sliderule_icesat2_downloader`), accessing NASA Earthdata / NSIDC ICESat-2 products through SlideRule Earth.

### Supported Authentication Methods

1. **GitHub Sign-in (Device Flow — Default & Recommended)**
   - Click **Sign in with GitHub** inside the `SlideRule Authentication` panel at the top of the ATL24 Downloader dialog.
   - Bathymetrix-AI requests a short-lived authorization code (`POST /auth/github/device`), opens GitHub in your default web browser (`QDesktopServices`), and polls asynchronously via `QgsNetworkAccessManager` (`POST /auth/github/device/poll`).
   - Your GitHub username, password, and two-factor codes are never requested or stored by Bathymetrix-AI.
   - Upon authorization, SlideRule issues a temporary JWT (`ps_access_token`) with server-provided expiration metadata (`exp`, typically ~24 hours).

2. **Personal Access Token (PAT — Optional Advanced / Automated Workflows)**
   - Select **Personal Access Token (Advanced)** in the dialog (or export `SLIDERULE_GITHUB_TOKEN` in non-interactive Python Console / Batch / CI workflows).
   - Minimum recommended GitHub scope: **`read:org`** with a limited expiration (for example **90 days**).
   - Bathymetrix-AI exchanges the PAT over HTTPS via `POST https://login.slideruleearth.io/auth/github/pat` and never passes raw SlideRule JWTs to GitHub PAT parameters.

## Secure Credential Storage

When **Remember my session securely** is enabled:
- Cross-platform: Encrypted **QGIS Authentication Manager** (`QgsAuthManager`) config (`bmx_sr_jwt1`).
- Windows: Native **Windows Credential Manager** (`Bathymetrix-AI/SlideRuleSession`) when available without requiring extra master-password prompts.
- When disabled (or persistent vault unavailable), the SlideRule JWT stays strictly in process memory for the current QGIS session.

The authentication implementation is designed not to persist credentials in plain-text files, `QSettings`, QGIS project files, processing parameters, processing history, or logs. Do not include real credentials in shared diagnostic information.

## Disconnecting & Revocation

- Clicking **Disconnect** clears active memory and removes all locally stored credentials in Bathymetrix-AI.
- Local disconnect does **not** revoke GitHub's OAuth app authorization remotely; manage remote GitHub access directly at `https://github.com/settings/applications`.

## Compatibility & Reference Environment

- Minimum supported SlideRule Python client: **`>=5.4.3`**; individually tested versions: **`5.4.3`** (in QGIS 4.0.2), **`5.8.1`** (isolated Python 3.12), and **`5.9.1`** (isolated Python 3.12) via `providers/sliderule_compat.py` (strict `ssl_verify=True`, `is_public=True` session initialization before JWT attachment on `>=5.8.1`, and out-of-range client warnings).
- Token refresh (`/auth/refresh/`) is managed centrally by `SlideRuleAuthManager.ensure_fresh_session()` / `refresh_session_sync()` with secure storage persistence and strict TLS verification, while avoiding duplicate client-side refresh on `5.4.3`. Exception messages are sanitized before logging so tokens, PATs, passwords, and `Authorization` headers are never written to logs.
- Uses `qgis.PyQt` (`QAction` and Qt5/Qt6 enum shims); plugin metadata declares QGIS `3.22` – `4.99`. The verified runtime reference environment is **QGIS 4.0.2 (`Qt 6.11.0`, `Python 3.12.13`) on Windows**; untested QGIS 3.x releases or non-Windows platforms should be validated before deployment.
