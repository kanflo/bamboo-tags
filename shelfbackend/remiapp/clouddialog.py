"""The dialog for logging in to Bambu Cloud"""

import logging
import threading
import time

from remi import gui
from remi.gui import *

from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent
from client import ShelfClient
from settings import BackendSettings, SettingType, BAMBU_REGION
import messages
import compat  # Must be imported before pybambu # pyright: ignore[reportUnusedImport]
from pybambu.bambu_cloud import BambuCloud, CloudflareError, CodeRequiredError, CodeExpiredError, CodeIncorrectError, TfaCodeRequiredError


logger = logging.getLogger(__name__)


class CloudLoginDialog(SimpleSettings):
    """A dialog for logging in to Bambu Cloud with email and password. Bambu Cloud then asks for either
    a two factor authentication code or a code sent by email, which is entered in the code field.
    On success the Bambu token is saved in the backend settings, as are the email and password if the
    user wants that. The parent is notified via settings_closed(was_cancelled=False).
    When already logged in, the button logs out by clearing the token."""

    STATE_LOGGED_IN = "logged_in"
    STATE_CREDENTIALS = "credentials"
    STATE_TFA_CODE = "tfa_code"
    STATE_EMAIL_CODE = "email_code"

    def __init__(self, client: ShelfClient, parent: SimpleSettingsParent, width: str):
        SimpleSettings.__init__(self, client=client, parent=parent, dialog_key="cloud_login", title="Bambu Cloud Login", button_mode=ButtonMode.CANCEL_OK, width=width) # pyright: ignore[reportUnknownMemberType]
        assert self._right_button is not None
        self._right_button.set_text("Login") # pyright: ignore[reportUnknownMemberType]
        self._state: str = self.STATE_CREDENTIALS
        self._cloud: BambuCloud = BambuCloud(BAMBU_REGION, "", "", "")

        settings: BackendSettings = BackendSettings()
        settings.load()
        email: str = settings.get(SettingType.BAMBU_USER_EMAIL) or ""
        password: str = settings.get(SettingType.BAMBU_USER_PASSWORD) or ""

        self.add_string_setting("Email", "email", email)
        self.password_field: gui.Input = gui.Input("password", password, width=200, height=20)
        self._add_row("Password", "password", self.password_field)
        self.add_checkbox_setting("Save email and password", "save_credentials", len(email) > 0)
        self.add_string_setting("Code", "code", "")
        self._inputs["code"].set_enabled(False) # pyright: ignore[reportUnknownMemberType]

        response = self._client.exchange_message(messages.BambuGetCloudState())
        if isinstance(response, messages.BambuGetCloudStateResponse) and response.state == messages.BambuCloudState.LOGGED_IN:
            self._state = self.STATE_LOGGED_IN
            self._inputs["email"].set_enabled(False) # pyright: ignore[reportUnknownMemberType]
            self.password_field.set_enabled(False) # pyright: ignore[reportUnknownMemberType]
            self._inputs["save_credentials"].set_enabled(False) # pyright: ignore[reportUnknownMemberType]
            self._right_button.set_text("Log out") # pyright: ignore[reportUnknownMemberType]
            self.stop_spinner("Logged in to Bambu Cloud.")

    def _add_row(self, title: str, key: str, widget: gui.Widget):
        """Add a labeled row with a widget SimpleSettings has no helper for"""
        self.add_input(key, widget)
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]
        container.append(widget, key=key) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]

    def _set_credentials_enabled(self, enabled: bool):
        self._inputs["email"].set_enabled(enabled) # pyright: ignore[reportUnknownMemberType]
        self.password_field.set_enabled(enabled) # pyright: ignore[reportUnknownMemberType]
        self._inputs["code"].set_enabled(not enabled) # pyright: ignore[reportUnknownMemberType]

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def ok_button_pressed(self, emitter: gui.Button):
        """The Login/Verify button was pressed"""
        del emitter
        t = threading.Thread(target=self._login_thread)
        t.daemon = True
        t.start()

    def _login_thread(self):
        """Log in with email and password, or verify the code, depending on the state"""
        self.disable_buttons()
        try:
            if self._state == self.STATE_LOGGED_IN:
                self._logout()
            elif self._state == self.STATE_CREDENTIALS:
                self._login()
            else:
                self._verify_code()
        except CloudflareError:
            logger.error("Bambu Cloud login blocked by Cloudflare")
            self.stop_spinner("Blocked by Cloudflare, try again later.")
        except Exception as e:
            logger.error(f"Bambu Cloud login failed: {e}")
            self.stop_spinner("Login failed, check email and password." if self._state == self.STATE_CREDENTIALS else "Verification failed.")
        self.enable_buttons()

    def _logout(self):
        """Clear the token, then let the user log in again"""
        response = self._client.exchange_message(messages.UpdateSetting(SettingType.BAMBU_API_KEY, ""))
        if not isinstance(response, messages.UpdateSettingResponse) or not response.success:
            logger.error("Failed to clear the Bambu token in backend")
            self.stop_spinner("Failed to log out.")
            return
        logger.info("Logged out from Bambu Cloud")
        self._state = self.STATE_CREDENTIALS
        self._inputs["email"].set_enabled(True) # pyright: ignore[reportUnknownMemberType]
        self.password_field.set_enabled(True) # pyright: ignore[reportUnknownMemberType]
        self._inputs["save_credentials"].set_enabled(True) # pyright: ignore[reportUnknownMemberType]
        assert self._right_button is not None
        self._right_button.set_text("Login") # pyright: ignore[reportUnknownMemberType]
        self.stop_spinner("Logged out.")

    def _login(self):
        email = str(self.get_input_value("email")).strip()
        password = str(self.password_field.get_value())
        if len(email) == 0 or len(password) == 0:
            self.stop_spinner("Enter email and password.")
            return
        self.start_spinner("Logging in.")
        try:
            self._cloud.login(BAMBU_REGION, email, password)
        except TfaCodeRequiredError:
            self._ask_for_code(self.STATE_TFA_CODE, "Enter the code from your authenticator app.")
            return
        except CodeRequiredError:
            self._cloud.request_new_code()
            self._ask_for_code(self.STATE_EMAIL_CODE, "Enter the code sent to your email.")
            return
        # No code required, we got the token directly
        self._logged_in()

    def _ask_for_code(self, state: str, message: str):
        logger.info(f"Bambu Cloud requires a code ({state})")
        self._state = state
        self._set_credentials_enabled(False)
        self.set_input_value("code", "")
        assert self._right_button is not None
        self._right_button.set_text("Verify") # pyright: ignore[reportUnknownMemberType]
        self.stop_spinner(message)

    def _verify_code(self):
        code = str(self.get_input_value("code")).strip()
        if len(code) == 0:
            self.stop_spinner("Enter the code.")
            return
        self.start_spinner("Verifying code.")
        if self._state == self.STATE_TFA_CODE:
            self._cloud.login_with_2fa_code(code)
        else:
            try:
                self._cloud.login_with_verification_code(code)
            except CodeExpiredError:
                # pybambu has already requested a new code
                self.stop_spinner("The code has expired, a new code was sent to your email.")
                return
            except CodeIncorrectError:
                self.stop_spinner("Incorrect code, try again.")
                return
        self._logged_in()

    def _logged_in(self):
        """Save the token, and the credentials if the user wants that, then close the dialog"""
        token = self._cloud.auth_token
        if not isinstance(token, str) or len(token) == 0:
            # pybambu returns rather than raises on some unexpected responses
            logger.error(f"Bambu Cloud login did not return a token")
            self.stop_spinner("Login failed, no token received.")
            return
        logger.info("Logged in to Bambu Cloud")
        save_credentials = bool(self.get_input_value("save_credentials"))
        updates: list[tuple[SettingType, str]] = [
            (SettingType.BAMBU_API_KEY, token),
            (SettingType.BAMBU_USER_EMAIL, str(self.get_input_value("email")).strip() if save_credentials else ""),
            (SettingType.BAMBU_USER_PASSWORD, str(self.password_field.get_value()) if save_credentials else ""),
        ]
        for setting, value in updates:
            response = self._client.exchange_message(messages.UpdateSetting(setting, value))
            if not isinstance(response, messages.UpdateSettingResponse) or not response.success:
                logger.error(f"Failed to save setting {setting} in backend")
                self.stop_spinner("Logged in, but failed to save the token.")
                return
        self.stop_spinner("Logged in 🎉")
        time.sleep(1)
        if self.settings_parent is not None:
            self.settings_parent.settings_closed(self, self._dialog_key, was_cancelled=False) # pyright: ignore[reportUnknownMemberType]
        self.hide()
