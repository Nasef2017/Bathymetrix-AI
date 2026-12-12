# -*- coding: utf-8 -*-
"""
authentication/sliderule_auth_dialog.py
QGIS GUI components (Qt5 / Qt6 compatible via qgis.PyQt) for SlideRule Earth GitHub authentication:
  1. SlideRuleDeviceAuthDialog  ("Connect to SlideRule")
  2. SlideRuleAuthSectionWidget (embedded cleanly at top of ATL24 Downloader dialog)
"""
from typing import Optional

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QFont, QPalette
from qgis.PyQt.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from .sliderule_auth_manager import (
    AuthMethod,
    AuthStatus,
    SlideRuleAuthError,
    SlideRuleAuthManager,
    get_auth_manager,
    validate_github_verification_url,
)


GITHUB_CREATE_PAT_URL = "https://github.com/settings/tokens/new?description=SlideRule+QGIS+Bathymetrix-AI&scopes=read:org"
GITHUB_MANAGE_APPS_URL = "https://github.com/settings/applications"
SLIDERULE_AUTH_DOCS_URL = "https://docs.slideruleearth.io/user-guide/articles/260120-private-clusters"

try:
    _PASSWORD_ECHO = QLineEdit.EchoMode.Password
except AttributeError:
    _PASSWORD_ECHO = QLineEdit.Password

try:
    _TEXT_SELECTABLE = Qt.TextInteractionFlag.TextSelectableByMouse
except AttributeError:
    _TEXT_SELECTABLE = Qt.TextSelectableByMouse

try:
    _ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter
except AttributeError:
    _ALIGN_CENTER = Qt.AlignCenter

try:
    _DIALOG_ACCEPTED = QDialog.DialogCode.Accepted
except AttributeError:
    _DIALOG_ACCEPTED = QDialog.Accepted


def _exec_dialog(dialog: QDialog) -> int:
    fn = getattr(dialog, "exec", None) or getattr(dialog, "exec_")
    return fn()


def _format_countdown(seconds: int) -> str:
    mins, secs = divmod(max(0, int(seconds)), 60)
    return f"{mins:02d}:{secs:02d}"


def _format_duration_human(seconds: int) -> str:
    hrs, rem = divmod(max(0, int(seconds)), 3600)
    mins = rem // 60
    if hrs > 0:
        return f"{hrs}h {mins:02d}m remaining"
    return f"{mins}m remaining"


class SlideRuleDeviceAuthDialog(QDialog):
    """
    Non-blocking GitHub Device Flow authorization dialog.
    Displays the SlideRule-provided user_code and opens the official verification URI
    in the user's default web browser.
    """

    def __init__(self, auth_manager: Optional[SlideRuleAuthManager] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.auth_manager = auth_manager or get_auth_manager()
        self._verification_url = ""
        self._user_code = ""
        self._completed = False

        self.setWindowTitle("Connect to SlideRule")
        self.setMinimumWidth(460)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        desc = QLabel(
            "Sign in with your GitHub account to securely access ICESat-2 ATL24 "
            "bathymetric data through SlideRule Earth."
        )
        desc.setWordWrap(True)
        layout.addWidget(desc)

        # Theme-neutral verification code container
        self.code_frame = QFrame(self)
        self.code_frame.setFrameShape(QFrame.Shape.StyledPanel if hasattr(QFrame, "Shape") else QFrame.StyledPanel)
        code_layout = QVBoxLayout(self.code_frame)
        code_layout.setContentsMargins(14, 12, 14, 12)

        code_hint = QLabel("Temporary verification code:")
        code_hint.setAlignment(_ALIGN_CENTER)
        code_layout.addWidget(code_hint)

        self.code_label = QLabel("---- ----")
        code_font = QFont("Consolas" if hasattr(QFont, "Monospace") else "monospace", 20)
        code_font.setBold(True)
        code_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing if hasattr(QFont, "SpacingType") else QFont.AbsoluteSpacing, 3.0)
        self.code_label.setFont(code_font)
        self.code_label.setAlignment(_ALIGN_CENTER)
        self.code_label.setTextInteractionFlags(_TEXT_SELECTABLE)
        code_layout.addWidget(self.code_label)

        self.timer_label = QLabel("Requesting authorization code…")
        self.timer_label.setAlignment(_ALIGN_CENTER)
        code_layout.addWidget(self.timer_label)

        layout.addWidget(self.code_frame)

        self.status_label = QLabel("Connecting to SlideRule authentication service…")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        # Primary Controls: Copy Code | Open GitHub | Retry | Cancel
        btn_row = QHBoxLayout()
        self.copy_btn = QPushButton("Copy Code")
        self.copy_btn.setEnabled(False)
        self.copy_btn.clicked.connect(self._copy_code)
        btn_row.addWidget(self.copy_btn)

        self.open_btn = QPushButton("Open GitHub")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_github)
        btn_row.addWidget(self.open_btn)

        self.retry_btn = QPushButton("Retry")
        self.retry_btn.setVisible(False)
        self.retry_btn.clicked.connect(self._start_flow)
        btn_row.addWidget(self.retry_btn)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)
        layout.addLayout(btn_row)

        footer = QLabel(
            "Authentication is handled by SlideRule Earth through GitHub. "
            "Bathymetrix-AI never asks for your GitHub password."
        )
        footer.setWordWrap(True)
        pal_col = self.palette().color(QPalette.ColorRole.PlaceholderText if hasattr(QPalette, "ColorRole") else QPalette.Mid).name()
        footer.setStyleSheet(f"font-size: 11px; color: {pal_col};")
        layout.addWidget(footer)

        # Connect signals
        self.auth_manager.deviceCodeReceived.connect(self._on_device_code)
        self.auth_manager.countdownTick.connect(self._on_countdown)
        self.auth_manager.statusChanged.connect(self._on_status_changed)
        self.auth_manager.authenticated.connect(self._on_authenticated)
        self.auth_manager.authFailed.connect(self._on_auth_failed)

        self._start_flow()

    def _disconnect_signals(self) -> None:
        for sig, slot in (
            (self.auth_manager.deviceCodeReceived, self._on_device_code),
            (self.auth_manager.countdownTick, self._on_countdown),
            (self.auth_manager.statusChanged, self._on_status_changed),
            (self.auth_manager.authenticated, self._on_authenticated),
            (self.auth_manager.authFailed, self._on_auth_failed),
        ):
            try:
                sig.disconnect(slot)
            except (TypeError, RuntimeError):
                pass

    def _start_flow(self) -> None:
        self._user_code = ""
        self._verification_url = ""
        self.code_label.setText("---- ----")
        self.timer_label.setText("Requesting authorization code…")
        self.copy_btn.setEnabled(False)
        self.open_btn.setEnabled(False)
        self.retry_btn.setVisible(False)
        self.auth_manager.start_device_flow()

    def _on_device_code(self, info: dict) -> None:
        self._user_code = str(info.get("user_code") or "")
        raw_url = str(info.get("verification_uri_complete") or info.get("verification_uri") or "")
        try:
            self._verification_url = validate_github_verification_url(raw_url) if raw_url else ""
        except SlideRuleAuthError:
            self._verification_url = ""
        self.code_label.setText(self._user_code or "----")
        self.copy_btn.setEnabled(bool(self._user_code))
        self.open_btn.setEnabled(bool(self._verification_url))
        self.retry_btn.setVisible(False)

    def _on_countdown(self, remaining_sec: int) -> None:
        self.timer_label.setText(f"Remaining authorization time: {_format_countdown(remaining_sec)}")

    def _on_status_changed(self, _status: str, message: str) -> None:
        self.status_label.setText(message)

    def _on_authenticated(self, _session_data) -> None:
        self._completed = True
        self._disconnect_signals()
        self.accept()

    def _on_auth_failed(self, _code: str, message: str) -> None:
        self.status_label.setText(message)
        self.timer_label.setText("Authorization did not complete.")
        self.copy_btn.setEnabled(False)
        self.open_btn.setEnabled(False)
        self.retry_btn.setVisible(True)

    def _copy_code(self) -> None:
        if not self._user_code:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._user_code)
            self.status_label.setText(f"Verification code '{self._user_code}' copied to clipboard.")

    def _open_github(self) -> None:
        if self._verification_url:
            try:
                safe_url = validate_github_verification_url(self._verification_url)
            except SlideRuleAuthError:
                self.status_label.setText("Blocked untrusted verification URL.")
                return
            QDesktopServices.openUrl(QUrl(safe_url))
            self.status_label.setText(
                "Opened GitHub in your browser. Waiting for GitHub authorization…"
            )

    def reject(self) -> None:
        if not self._completed:
            self.auth_manager.cancel_active_auth()
        self._disconnect_signals()
        super().reject()

    def closeEvent(self, event) -> None:
        if not self._completed:
            self.auth_manager.cancel_active_auth()
        self._disconnect_signals()
        super().closeEvent(event)


class SlideRuleAuthSectionWidget(QGroupBox):
    """
    Embedded 'SlideRule Authentication' section placed near the top of the ATL24 Downloader dialog.
    Supports GitHub Device Flow (default & recommended) and optional PAT (advanced),
    preserving light/dark QGIS themes cleanly.
    """

    def __init__(self, auth_manager: Optional[SlideRuleAuthManager] = None, parent: Optional[QWidget] = None):
        super().__init__("SlideRule Authentication", parent)
        self.auth_manager = auth_manager or get_auth_manager()

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(10, 12, 10, 10)

        # Row 1: Method Selection
        method_row = QHBoxLayout()
        method_row.addWidget(QLabel("Authentication Method:"))
        self.rb_device = QRadioButton("GitHub Sign-in (Recommended)")
        self.rb_pat = QRadioButton("Personal Access Token (Advanced)")
        self.rb_device.setChecked(True)
        self._method_group = QButtonGroup(self)
        self._method_group.addButton(self.rb_device, 0)
        self._method_group.addButton(self.rb_pat, 1)
        method_row.addWidget(self.rb_device)
        method_row.addWidget(self.rb_pat)
        method_row.addStretch(1)
        main_layout.addLayout(method_row)

        # Row 2: Connection Status + Account
        status_row = QHBoxLayout()
        status_row.addWidget(QLabel("Connection Status:"))
        self.status_badge = QLabel("Not Connected")
        self.status_badge.setStyleSheet("padding: 2px 8px; border-radius: 3px; font-weight: bold;")
        status_row.addWidget(self.status_badge)
        self.account_label = QLabel("")
        status_row.addWidget(self.account_label, 1)
        main_layout.addLayout(status_row)

        self.detail_label = QLabel("")
        self.detail_label.setWordWrap(True)
        main_layout.addWidget(self.detail_label)

        # Row 3: Remember toggle + Primary Action Buttons
        controls_row = QHBoxLayout()
        self.remember_cb = QCheckBox("Remember my session securely")
        self.remember_cb.setChecked(self.auth_manager.persist_enabled)
        self.remember_cb.toggled.connect(self.auth_manager.set_persist_enabled)
        controls_row.addWidget(self.remember_cb)
        controls_row.addStretch(1)

        self.signin_btn = QPushButton("Sign in with GitHub")
        self.signin_btn.clicked.connect(self.launch_device_sign_in)
        controls_row.addWidget(self.signin_btn)

        self.retry_btn = QPushButton("Retry")
        self.retry_btn.clicked.connect(self._retry_auth)
        controls_row.addWidget(self.retry_btn)

        self.disconnect_btn = QPushButton("Disconnect")
        self.disconnect_btn.clicked.connect(self._disconnect_clicked)
        controls_row.addWidget(self.disconnect_btn)

        self.manage_btn = QPushButton("Manage Authentication")
        self.manage_btn.setCheckable(True)
        self.manage_btn.toggled.connect(self._toggle_manage_drawer)
        controls_row.addWidget(self.manage_btn)

        main_layout.addLayout(controls_row)

        # Optional Advanced PAT Container
        self.pat_panel = QWidget(self)
        pat_layout = QVBoxLayout(self.pat_panel)
        pat_layout.setContentsMargins(0, 4, 0, 0)
        pat_layout.setSpacing(6)

        pat_input_row = QHBoxLayout()
        pat_input_row.addWidget(QLabel("GitHub PAT:"))
        self.pat_input = QLineEdit()
        self.pat_input.setEchoMode(_PASSWORD_ECHO)
        self.pat_input.setPlaceholderText("Enter GitHub Personal Access Token (minimum scope: read:org)")
        pat_input_row.addWidget(self.pat_input, 1)

        self.pat_signin_btn = QPushButton("Sign in with PAT")
        self.pat_signin_btn.clicked.connect(self._sign_in_with_pat)
        pat_input_row.addWidget(self.pat_signin_btn)
        pat_layout.addLayout(pat_input_row)

        pat_links = QLabel(
            f'Recommended limited expiry (e.g. 90 days) &amp; <code>read:org</code> scope only. '
            f'<a href="{GITHUB_CREATE_PAT_URL}">Create a GitHub PAT</a> | '
            f'<a href="{GITHUB_MANAGE_APPS_URL}">Manage Existing GitHub Tokens</a> | '
            f'<a href="{SLIDERULE_AUTH_DOCS_URL}">SlideRule Auth Docs</a>'
        )
        pat_links.setOpenExternalLinks(True)
        pat_links.setWordWrap(True)
        pat_layout.addWidget(pat_links)
        main_layout.addWidget(self.pat_panel)

        # Manage Authentication Info Drawer
        self.manage_panel = QLabel(
            "SlideRule Earth issues a short-lived JWT (~24 hours) via GitHub authentication. "
            "Disconnecting clears locally stored credentials and active session state in Bathymetrix-AI. "
            f'To revoke GitHub access entirely, visit <a href="{GITHUB_MANAGE_APPS_URL}">GitHub Authorized Apps</a>.'
        )
        self.manage_panel.setOpenExternalLinks(True)
        self.manage_panel.setWordWrap(True)
        self.manage_panel.setVisible(False)
        main_layout.addWidget(self.manage_panel)

        # Connect manager & toggle events
        self.rb_device.toggled.connect(self._sync_mode_visibility)
        self.auth_manager.statusChanged.connect(self._on_status_changed)
        self.auth_manager.authenticated.connect(self._on_authenticated)
        self.auth_manager.authFailed.connect(self._on_auth_failed)

        self._sync_mode_visibility()
        self.auth_manager.refresh_status_from_storage()
        self._render_status(self.auth_manager.status, self.auth_manager.status_message)

    def _sync_mode_visibility(self) -> None:
        is_pat = self.rb_pat.isChecked()
        self.pat_panel.setVisible(is_pat)
        self.signin_btn.setVisible(not is_pat)

    def _toggle_manage_drawer(self, checked: bool) -> None:
        self.manage_panel.setVisible(bool(checked))

    def launch_device_sign_in(self) -> bool:
        """Open the Connect to SlideRule modal dialog on the GUI thread."""
        self.auth_manager.set_persist_enabled(self.remember_cb.isChecked())
        dlg = SlideRuleDeviceAuthDialog(self.auth_manager, self)
        res = _exec_dialog(dlg)
        self.auth_manager.refresh_status_from_storage()
        return res == _DIALOG_ACCEPTED

    def _sign_in_with_pat(self) -> None:
        pat = self.pat_input.text().strip()
        if not pat:
            QMessageBox.warning(self, "SlideRule Authentication", "Please enter a GitHub Personal Access Token.")
            return
        self.auth_manager.set_persist_enabled(self.remember_cb.isChecked())
        self.pat_signin_btn.setEnabled(False)
        self.auth_manager.authenticate_with_pat_async(pat)
        self.pat_input.clear()

    def _retry_auth(self) -> None:
        if self.rb_pat.isChecked():
            if self.pat_input.text().strip():
                self._sign_in_with_pat()
            else:
                self.pat_input.setFocus()
        else:
            self.launch_device_sign_in()

    def _disconnect_clicked(self) -> None:
        self.pat_input.clear()
        self.auth_manager.disconnect()

    def _on_authenticated(self, _session_data) -> None:
        self.pat_signin_btn.setEnabled(True)
        self.pat_input.clear()
        self._render_status(self.auth_manager.status, self.auth_manager.status_message)

    def _on_auth_failed(self, _code: str, message: str) -> None:
        self.pat_signin_btn.setEnabled(True)
        self._render_status(AuthStatus.AUTH_FAILED, message)

    def _on_status_changed(self, status: str, message: str) -> None:
        self._render_status(status, message)

    def _render_status(self, status: str, message: str) -> None:
        palette_styles = {
            AuthStatus.NOT_CONNECTED: ("#6C757D", "#FFFFFF"),
            AuthStatus.CONNECTING: ("#2E86C1", "#FFFFFF"),
            AuthStatus.WAITING_GITHUB: ("#D68910", "#FFFFFF"),
            AuthStatus.CONNECTED: ("#1E8449", "#FFFFFF"),
            AuthStatus.SESSION_EXPIRED: ("#B9770E", "#FFFFFF"),
            AuthStatus.AUTH_FAILED: ("#C0392B", "#FFFFFF"),
        }
        bg, fg = palette_styles.get(status, ("#6C757D", "#FFFFFF"))
        self.status_badge.setText(status)
        self.status_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; padding: 2px 8px; border-radius: 3px; font-weight: bold;"
        )
        self.detail_label.setText(message)

        sess = self.auth_manager.session
        if status == AuthStatus.CONNECTED and sess is not None:
            parts = []
            if sess.account:
                parts.append(f"GitHub: @{sess.account}")
            parts.append(_format_duration_human(sess.remaining_seconds()))
            self.account_label.setText(" • ".join(parts))
        else:
            self.account_label.setText("")

        is_connected = status == AuthStatus.CONNECTED
        self.disconnect_btn.setEnabled(is_connected or sess is not None)
        self.retry_btn.setVisible(status in (AuthStatus.AUTH_FAILED, AuthStatus.SESSION_EXPIRED))
        self.signin_btn.setText("Re-authenticate" if is_connected else "Sign in with GitHub")

    def cleanup(self) -> None:
        self.pat_input.clear()
        for sig, slot in (
            (self.auth_manager.statusChanged, self._on_status_changed),
            (self.auth_manager.authenticated, self._on_authenticated),
            (self.auth_manager.authFailed, self._on_auth_failed),
        ):
            try:
                sig.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
