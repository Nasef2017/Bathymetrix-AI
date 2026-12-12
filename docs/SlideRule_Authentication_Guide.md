# SlideRule GitHub Authentication Guide — Bathymetrix-AI

> Bathymetrix-AI v9.0 public release.

> **Scope Notice:** Downloading ICESat-2 ATL24 data through SlideRule requires GitHub authentication. All other Bathymetrix-AI processing tools remain accessible without authentication.

## Studio v9.0 connection entry

Click **Connected** or **Not Connected** at the top right of Studio from any step to open the shared SlideRule authentication dialog. The Toolbox downloader retains its own entry to the same connection manager. The green indicator confirms a session, not a successful data request, point count or bathymetric accuracy. See [Connections and data](Connections_and_Data.md).

## Overview

Bathymetrix-AI integrates with the official **SlideRule Earth Authenticator** (`https://login.slideruleearth.io`) inside **2.2 ICESat-2 Data Downloader (ATL24)** (`sdb_tools:sliderule_icesat2_downloader`), accessing NASA Earthdata / NSIDC ICESat-2 products through SlideRule Earth.

### Supported Authentication Methods

1. **GitHub Sign-in (Device Flow — Default & Recommended)**
   - Click **Sign in with GitHub** inside the `SlideRule Authentication` panel at the top of the ATL24 Downloader dialog.
   - Bathymetrix-AI requests a short-lived authorization code (`POST /auth/github/device`), opens GitHub in your default web browser (`QDesktopServices`), and polls asynchronously via `QgsNetworkAccessManager` (`POST /auth/github/device/poll`).
   - Your GitHub username, password, and two-factor codes are never requested or stored by Bathymetrix-AI.
   - Upon authorization, SlideRule issues a temporary JWT (`ps_access_token`) with server-provided expiration metadata (`exp`, expiration determined by the service).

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

## Compatibility and troubleshooting

Use the QGIS 4 bundled Python environment and check the installed SlideRule client with **Check libraries**. The plugin requires SlideRule 5.4.3 or later, subject to compatibility. If the login succeeds but a download fails, inspect the request extent, dates, filters and network status. If the session expires, reconnect; do not create a new token unless needed. Local inputs remain available without sign-in. Service access is subject to the provider's terms and availability.

[Studio guide](Studio_Guide.md) · [Connections and data](Connections_and_Data.md) · [Key References](Key_References.md)
