"""The dialog for logging in to Bambu Cloud, ported from remiapp/clouddialog.py"""

import asyncio
import logging

from nicegui import run, ui

from settings import BackendSettings, SettingType, BAMBU_REGION
import messages
import compat  # Must be imported before pybambu # pyright: ignore[reportUnusedImport]
from pybambu.bambu_cloud import BambuCloud, CloudflareError, CodeRequiredError, CodeExpiredError, CodeIncorrectError, TfaCodeRequiredError
from webapp.backendlink import link
from webapp.common import update_setting
from webapp.widgets import FormDialog

logger = logging.getLogger(__name__)


class CloudLoginDialog:
    """Log in to Bambu Cloud with email and password. Bambu Cloud then asks for either a two factor
    authentication code or a code sent by email, which is entered in the code field. On success the
    Bambu token is saved in the backend settings, as are the email and password if the user wants
    that. When already logged in, the button logs out by clearing the token."""

    STATE_LOGGED_IN = "logged_in"
    STATE_CREDENTIALS = "credentials"
    STATE_TFA_CODE = "tfa_code"
    STATE_EMAIL_CODE = "email_code"

    def __init__(self, host: ui.element):
        self.state = self.STATE_CREDENTIALS
        self.cloud = BambuCloud(BAMBU_REGION, "", "", "")
        settings = BackendSettings()
        settings.load()
        email = settings.get(SettingType.BAMBU_USER_EMAIL) or ""
        password = settings.get(SettingType.BAMBU_USER_PASSWORD) or ""

        self.d = FormDialog(host, "Bambu Cloud login")
        with self.d.body:
            self.email = ui.input("Email", value=email).props("type=email autocomplete=username").classes("w-full")
            self.password = ui.input("Password", value=password, password=True, password_toggle_button=True) \
                .props("autocomplete=current-password").classes("w-full")
            self.save_credentials = ui.checkbox("Save email and password", value=len(email) > 0)
            self.code = ui.input("Code").props("inputmode=numeric autocomplete=one-time-code").classes("w-full")
            self.code.visible = False
        self.d.add_close_button()
        self.button = self.d.add_button("Login", self.ok, primary=True)

    async def open(self):
        self.d.open()
        response = await run.io_bound(link.client.exchange_message, messages.BambuGetCloudState())
        if isinstance(response, messages.BambuGetCloudStateResponse) and response.state == messages.BambuCloudState.LOGGED_IN:
            self.state = self.STATE_LOGGED_IN
            self._set_credentials_enabled(False)
            self.save_credentials.disable()
            self.button.text = "Log out"
            self.d.done("Logged in to Bambu Cloud.")

    def _set_credentials_enabled(self, enabled: bool):
        self.email.set_enabled(enabled)
        self.password.set_enabled(enabled)

    async def ok(self):
        self.d.set_buttons_enabled(False)
        try:
            if self.state == self.STATE_LOGGED_IN:
                await self._logout()
            elif self.state == self.STATE_CREDENTIALS:
                await self._login()
            else:
                await self._verify_code()
        except CloudflareError:
            logger.error("Bambu Cloud login blocked by Cloudflare")
            self.d.done("Blocked by Cloudflare, try again later.")
        except Exception as e:
            logger.error(f"Bambu Cloud login failed: {e}")
            self.d.done("Login failed, check email and password." if self.state == self.STATE_CREDENTIALS else "Verification failed.")
        self.d.set_buttons_enabled(True)

    async def _logout(self):
        if not await run.io_bound(update_setting, link.client, SettingType.BAMBU_API_KEY, ""):
            self.d.done("Failed to log out.")
            return
        logger.info("Logged out from Bambu Cloud")
        self.state = self.STATE_CREDENTIALS
        self._set_credentials_enabled(True)
        self.save_credentials.enable()
        self.button.text = "Login"
        self.d.done("Logged out.")

    async def _login(self):
        email = str(self.email.value or "").strip()
        password = str(self.password.value or "")
        if len(email) == 0 or len(password) == 0:
            self.d.done("Enter email and password.")
            return
        self.d.busy("Logging in.")
        try:
            await run.io_bound(self.cloud.login, BAMBU_REGION, email, password)
        except TfaCodeRequiredError:
            self._ask_for_code(self.STATE_TFA_CODE, "Enter the code from your authenticator app.")
            return
        except CodeRequiredError:
            await run.io_bound(self.cloud.request_new_code)
            self._ask_for_code(self.STATE_EMAIL_CODE, "Enter the code sent to your email.")
            return
        # No code required, we got the token directly
        await self._logged_in()

    def _ask_for_code(self, state: str, message: str):
        logger.info(f"Bambu Cloud requires a code ({state})")
        self.state = state
        self._set_credentials_enabled(False)
        self.code.value = ""
        self.code.visible = True
        self.button.text = "Verify"
        self.d.done(message)

    async def _verify_code(self):
        code = str(self.code.value or "").strip()
        if len(code) == 0:
            self.d.done("Enter the code.")
            return
        self.d.busy("Verifying code.")
        if self.state == self.STATE_TFA_CODE:
            await run.io_bound(self.cloud.login_with_2fa_code, code)
        else:
            try:
                await run.io_bound(self.cloud.login_with_verification_code, code)
            except CodeExpiredError:
                # pybambu has already requested a new code
                self.d.done("The code has expired, a new code was sent to your email.")
                return
            except CodeIncorrectError:
                self.d.done("Incorrect code, try again.")
                return
        await self._logged_in()

    async def _logged_in(self):
        """Save the token, and the credentials if the user wants that, then close the dialog"""
        token = self.cloud.auth_token
        if not isinstance(token, str) or len(token) == 0:
            # pybambu returns rather than raises on some unexpected responses
            logger.error("Bambu Cloud login did not return a token")
            self.d.done("Login failed, no token received.")
            return
        logger.info("Logged in to Bambu Cloud")
        save = bool(self.save_credentials.value)
        updates = [
            (SettingType.BAMBU_API_KEY, token),
            (SettingType.BAMBU_USER_EMAIL, str(self.email.value or "").strip() if save else ""),
            (SettingType.BAMBU_USER_PASSWORD, str(self.password.value or "") if save else ""),
        ]
        for setting, value in updates:
            if not await run.io_bound(update_setting, link.client, setting, value):
                logger.error(f"Failed to save setting {setting} in backend")
                self.d.done("Logged in, but failed to save the token.")
                return
        self.d.done("Logged in 🎉")
        await asyncio.sleep(1)
        self.d.close()
