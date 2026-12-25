import json
import os

import httpx

from utils.httpx_client import get_httpx_client
from utils.logging import get_logger

logger = get_logger(__name__)

# SUDARSHAN: Upstox answers UDAPI100058 when an account's segments are off: an account inactive
# for 24 months, or a segment turned off with its kill switch. That refusal comes back as this
# code, so Select Broker can name the cause and the step.
ACCOUNT_INACTIVE = "account_inactive"
INACTIVE_CODES = ("UDAPI100058",)

# SUDARSHAN M2.20: the token exchange has limits of its own, auto-login's (5 s to connect, 15 s for
# the answer). The shared client's 120 s kept the browser on a blank page for two minutes when
# Upstox took the request and never answered, as long as the login slot lasts. A request that got
# no answer comes back as this code, so Select Broker can say it.
TOKEN_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
NO_ANSWER = "broker_no_answer"


def authenticate_broker(code):
    try:
        BROKER_API_KEY = os.getenv("BROKER_API_KEY")
        BROKER_API_SECRET = os.getenv("BROKER_API_SECRET")
        REDIRECT_URL = os.getenv("REDIRECT_URL")

        if not all([BROKER_API_KEY, BROKER_API_SECRET, REDIRECT_URL]):
            logger.error(
                "Broker API key, secret, or redirect URL is not set in environment variables."
            )
            return None, "Configuration error: Missing API credentials."

        url = "https://api.upstox.com/v2/login/authorization/token"
        data = {
            "code": code,
            "client_id": BROKER_API_KEY,
            "client_secret": BROKER_API_SECRET,
            "redirect_uri": REDIRECT_URL,
            "grant_type": "authorization_code",
        }

        client = get_httpx_client()
        response = client.post(url, data=data, timeout=TOKEN_TIMEOUT)  # SUDARSHAN M2.20

        if response.status_code == 200:
            response_data = response.json()
            access_token = response_data.get("access_token")
            if access_token:
                logger.debug("Successfully authenticated with Upstox and received access token.")
                return access_token, None
            else:
                error_msg = "Authentication succeeded but no access token was returned."
                logger.error(f"{error_msg} Response: {response_data}")
                return None, error_msg
        else:
            error_msg = "Upstox API authentication failed."
            try:
                error_detail = response.json()
                errors = error_detail.get("errors", [])
                detailed_message = "; ".join(
                    [err.get("message", "Unknown error") for err in errors]
                )
                error_msg = f"Upstox API Error: {detailed_message}"
                logger.error(
                    f"{error_msg} | Status: {response.status_code}, Response: {response.text}"
                )
                # SUDARSHAN: the no-active-segment refusal is told apart (ACCOUNT_INACTIVE)
                if any(
                    (err.get("errorCode") or err.get("error_code")) in INACTIVE_CODES
                    for err in errors
                    if isinstance(err, dict)
                ):
                    return None, ACCOUNT_INACTIVE
            except json.JSONDecodeError:
                logger.error(
                    f"{error_msg} | Status: {response.status_code}, Response: {response.text}"
                )
            return None, error_msg

    except httpx.RequestError:
        logger.exception("An HTTP request error occurred during Upstox authentication.")
        return None, NO_ANSWER  # SUDARSHAN M2.20: told apart, never the exception's own words

    except Exception:
        logger.exception("An unexpected error occurred during Upstox authentication.")
        return None, "An unexpected error occurred during authentication."
