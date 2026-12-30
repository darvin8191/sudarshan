"""
Telegram Alert Service for Order Notifications
Handles sending of order-related alerts to users via Telegram.

Uses httpx.Client (synchronous) to call the Telegram Bot API directly,
avoiding asyncio entirely. This prevents greenlet/eventlet conflicts
under Gunicorn + eventlet deployments.
"""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from database.auth_db import get_username_by_apikey
from database.telegram_db import (
    add_notification,
    get_all_telegram_users,
    get_bot_config,
    get_telegram_user_by_username,
)
from services.alerts.formatting import NOTICE_TYPES, AlertMessage, build_message

# SUDARSHAN M15.7: which report files may go to Telegram, and with which Bot API method.
from sudarshan.alerts import report_files

# SUDARSHAN M6.9: titles and lines for an exit, and an Exit all or a Cancel all that did not do
# it all.
from sudarshan.books.telegram_words import (
    alert_template,
    app_exit_lines,
    cancel_all_failed_line,
    cancel_all_left_lines,  # SUDARSHAN v0.25.0
    cancel_all_unsure_line,
    close_failed_line,
    is_app_exit,
    markdown_safe,
    not_sent_lines,
    placed_symbol_line,
    said_symbol,  # SUDARSHAN E31
    smart_order_action_lines,
)
from utils.logging import get_logger

logger = get_logger(__name__)

# Thread pool for non-blocking dispatch
alert_executor = ThreadPoolExecutor(max_workers=5, thread_name_prefix="telegram_alert")

# Synchronous HTTP client for Telegram Bot API calls (thread-safe)
_http_client = httpx.Client(timeout=30.0)

_MARKDOWN = re.compile(r"([_*`\[])")


def _escape_markdown(text: str) -> str:
    return _MARKDOWN.sub(r"\\\1", text)


def render_report(message: AlertMessage) -> str:
    """A bot report or a release notice in Telegram's Markdown, every line escaped."""
    lines = (_escape_markdown(line) for line in message.lines)
    return "\n".join([f"*{_escape_markdown(message.title)}*", *lines])


TELEGRAM_API_BASE = "https://api.telegram.org"
#: SUDARSHAN M15.7: one report file's whole upload and Telegram's answer (send_file_sync).
FILE_TIMEOUT_S = 30.0


def _post_message(url: str, payload: dict[str, Any]) -> httpx.Response:
    """SUDARSHAN D25: one sendMessage. A button Telegram does not take never costs the message: it
    is sent again without the button. Without a button this is the one POST it always was."""
    resp = _http_client.post(url, json=payload)
    refused = resp.status_code == 400 and "can't parse entities" not in resp.text
    if refused and payload.pop("reply_markup", None):
        logger.warning("Telegram refused a message with a button; sending it without")
        resp = _http_client.post(url, json=payload)
    return resp


class TelegramAlertService:
    """Service for sending order-related alerts via Telegram"""

    def __init__(self):
        self.enabled = True
        self.alert_templates = {
            "placeorder": "*Order Placed*\n{details}",
            "placesmartorder": "*Smart Order Placed*\n{details}",
            "basketorder": "*Basket Order Executed*\n{details}",
            "splitorder": "*Split Order Executed*\n{details}",
            "optionsorder": "*Options Order Executed*\n{details}",
            "optionsmultiorder": "*Options Multi-Order Executed*\n{details}",
            "modifyorder": "*Order Modified*\n{details}",
            "cancelorder": "*Order Cancelled*\n{details}",
            "cancelallorder": "*All Orders Cancelled*\n{details}",
            "closeposition": "*Position Closed*\n{details}",
        }

    def format_order_details(
        self, order_type: str, order_data: dict[str, Any], response: dict[str, Any]
    ) -> str:
        """Format order details for Telegram message"""
        try:
            details = []
            timestamp = datetime.now().strftime("%H:%M:%S")

            # Add mode indicator at the top
            mode = response.get("mode", "live")
            if mode == "analyze":
                details.append("*ANALYZE MODE - No Real Order*")
                details.append("─────────────────────")
            else:
                details.append("*LIVE MODE - Real Order*")
                details.append("─────────────────────")

            # SUDARSHAN M6.9: the app's own Exit says what it sent, in both modes, in its words.
            if is_app_exit(order_type, order_data):
                details.extend(app_exit_lines(order_data, response))
                details.append(f"Time: {timestamp}")
                return "\n".join(details)

            # SUDARSHAN M5.13: refused by the risk settings, nothing sent: what and why.
            refused = not_sent_lines(order_type, order_data, response)
            if refused is not None:
                details.extend(refused)
                details.append(f"Time: {timestamp}")
                if order_data.get("strategy"):  # SUDARSHAN E59: whose order it was, as below
                    details.insert(0, f"Strategy: *{order_data.get('strategy')}*")
                return "\n".join(details)

            if order_type == "placeorder":
                details.extend(
                    [
                        # SUDARSHAN M6.9: a contract in words, as the fill line after it says it.
                        placed_symbol_line(order_data),
                        f"Action: {order_data.get('action', 'N/A')}",
                        f"Quantity: {order_data.get('quantity', 'N/A')}",
                        f"Price Type: {order_data.get('pricetype', 'N/A')}",
                        f"Exchange: {order_data.get('exchange', 'N/A')}",
                        f"Product: {order_data.get('product', 'N/A')}",
                    ]
                )
                if response.get("status") == "success":
                    details.append(f"Order ID: `{response.get('orderid', 'N/A')}`")
                else:
                    details.append(f"Error: {response.get('message', 'Failed')}")

            elif order_type == "placesmartorder":
                details.extend(
                    [
                        placed_symbol_line(order_data),  # SUDARSHAN E31: a contract in words
                        # SUDARSHAN M6.9: a position size of 0 says what it sent, not the
                        # request's placeholder side and quantity.
                        *smart_order_action_lines(order_data, response),
                        f"Exchange: {order_data.get('exchange', 'N/A')}",
                    ]
                )
                if response.get("status") == "success":
                    details.append(f"Order ID: `{response.get('orderid', 'N/A')}`")

            elif order_type == "basketorder":
                if response.get("status") == "success":
                    results = response.get("results", [])
                    success_count = len([r for r in results if r.get("status") == "success"])
                    failed_count = len([r for r in results if r.get("status") != "success"])
                    details.extend(
                        [
                            f"Total Orders: {len(results)}",
                            f"Successful: {success_count}",
                            f"Failed: {failed_count}",
                        ]
                    )
                    # Add first few order details
                    for result in results[:3]:  # Show first 3 orders
                        status_emoji = "[OK]" if result.get("status") == "success" else "[FAILED]"
                        details.append(
                            # SUDARSHAN E31: a contract in words, here and in the lines below.
                            f"{status_emoji} {said_symbol(result.get('symbol', 'N/A'), mark='')}: {result.get('orderid', result.get('message', 'N/A'))}"
                        )
                    if len(results) > 3:
                        details.append(f"... and {len(results) - 3} more")

            elif order_type == "splitorder":
                details.append(placed_symbol_line(order_data))  # SUDARSHAN E31
                results = response.get("results", [])
                success_count = len([r for r in results if r.get("status") == "success"])
                failed_count = len([r for r in results if r.get("status") != "success"])
                details.extend(
                    [
                        f"Total Quantity: {response.get('total_quantity', 'N/A')}",
                        f"Split Size: {response.get('split_size', 'N/A')}",
                        f"Total Orders: {len(results)}",
                        f"Successful: {success_count}",
                        f"Failed: {failed_count}",
                    ]
                )
                if failed_count > 0 and success_count == 0:
                    details.append("All orders rejected")
                elif failed_count > 0:
                    details.append("Partial fill")
                    # Show first failure reason
                    first_fail = next((r for r in results if r.get("status") != "success"), None)
                    if first_fail and first_fail.get("message"):
                        details.append(f"Reason: {first_fail['message']}")

            elif order_type == "modifyorder":
                details.extend(
                    [
                        f"Order ID: `{order_data.get('orderid', 'N/A')}`",
                        placed_symbol_line(order_data),  # SUDARSHAN E31
                        f"New Quantity: {order_data.get('quantity', 'N/A')}",
                        f"New Price: {order_data.get('price', 'N/A')}",
                    ]
                )
                if response.get("status") == "success":
                    details.append("Modification Successful")
                else:
                    details.append(f"Error: {response.get('message', 'Failed')}")

            elif order_type == "cancelorder":
                details.extend([f"Order ID: `{order_data.get('orderid', 'N/A')}`"])
                if response.get("status") == "success":
                    details.append("Cancellation Successful")
                else:
                    details.append(f"Error: {response.get('message', 'Failed')}")

            elif order_type == "cancelallorder":
                if response.get("status") == "success":
                    canceled = response.get("canceled_orders", [])
                    failed = response.get("failed_cancellations", [])
                    details.extend(
                        [
                            f"Cancelled: {len(canceled)} orders",
                            f"Failed: {len(failed)} orders",
                        ]
                    )
                    # SUDARSHAN M6.9: the failed ones that may have gone through anyway.
                    if unsure := cancel_all_unsure_line(response):
                        details.append(unsure)
                    # SUDARSHAN v0.25.0: the orders it left working, and Upstox's reasons.
                    details.extend(cancel_all_left_lines(response))
                    if canceled and len(canceled) <= 5:
                        details.append(f"Order IDs: {', '.join(canceled[:5])}")
                else:
                    # SUDARSHAN M6.9: why it did not go through (the orders could not be read, say).
                    details.append(cancel_all_failed_line(response))

            elif order_type == "closeposition":
                if response.get("status") == "success":
                    # Individual position close includes symbol details
                    if order_data.get("symbol"):
                        details.extend(
                            [
                                placed_symbol_line(order_data),  # SUDARSHAN E31
                                f"Exchange: {order_data.get('exchange', 'N/A')}",
                                f"Product: {order_data.get('product', 'N/A')}",
                                f"Order ID: `{response.get('orderid', 'N/A')}`",
                            ]
                        )
                    else:
                        closed = response.get("closed_positions", 0)
                        failed = response.get("failed_closures", 0)
                        if closed or failed:
                            details.extend(
                                [
                                    f"Closed: {closed} positions",
                                    f"Failed: {failed} positions",
                                ]
                            )
                        else:
                            details.append("All positions closed successfully")
                        # SUDARSHAN M6.9: what Exit all could not check (the open orders, say).
                        if response.get("note"):
                            details.append(markdown_safe(str(response["note"])))
                else:
                    # SUDARSHAN M6.9: Exit all's own sentence under its own title, not "Error: ...".
                    details.append(close_failed_line(order_data, response))

            elif order_type == "optionsorder":
                details.append(f"Underlying: `{order_data.get('underlying', 'N/A')}`")
                if response.get("status") == "success":
                    results = response.get("results", [])
                    success_count = len([r for r in results if r.get("status") == "success"])
                    failed_count = len([r for r in results if r.get("status") != "success"])
                    if results:
                        details.extend(
                            [
                                f"Total Orders: {len(results)}",
                                f"Successful: {success_count}",
                                f"Failed: {failed_count}",
                            ]
                        )
                        for result in results[:5]:
                            status_emoji = "[OK]" if result.get("status") == "success" else "[FAILED]"
                            details.append(
                                f"{status_emoji} {said_symbol(result.get('symbol', 'N/A'))} {result.get('action', '')} → {result.get('orderid', result.get('message', 'N/A'))}"
                            )
                    else:
                        # Single order (non-split)
                        details.extend(
                            [
                                f"Symbol: {said_symbol(response.get('symbol', order_data.get('symbol', 'N/A')))}",
                                f"Action: {order_data.get('action', 'N/A')}",
                                f"Quantity: {order_data.get('quantity', 'N/A')}",
                                f"Order ID: `{response.get('orderid', 'N/A')}`",
                            ]
                        )
                else:
                    details.append(f"Error: {response.get('message', 'Failed')}")

            elif order_type == "optionsmultiorder":
                details.append(f"Underlying: `{order_data.get('underlying', 'N/A')}`")
                if response.get("status") == "success":
                    results = response.get("results", [])
                    success_count = len([r for r in results if r.get("status") == "success"])
                    failed_count = len([r for r in results if r.get("status") != "success"])
                    details.extend(
                        [
                            f"Total Legs: {len(results)}",
                            f"Successful: {success_count}",
                            f"Failed: {failed_count}",
                        ]
                    )
                    for result in results:
                        status_emoji = "[OK]" if result.get("status") == "success" else "[FAILED]"
                        symbol = said_symbol(result.get("symbol", "N/A"))
                        action = result.get("action", "")
                        oid = result.get("orderid", result.get("message", "N/A"))
                        details.append(f"{status_emoji} {symbol} {action} → {oid}")
                    if response.get("underlying_ltp"):
                        details.append(f"Underlying LTP: {response.get('underlying_ltp')}")
                else:
                    details.append(f"Error: {response.get('message', 'Failed')}")

            details.append(f"Time: {timestamp}")

            # Add strategy if available
            if order_data.get("strategy"):
                details.insert(0, f"Strategy: *{order_data.get('strategy')}*")

            return "\n".join(details)

        except Exception as e:
            logger.exception(f"Error formatting order details: {e}")
            return f"Order Type: {order_type}\nStatus: {response.get('status', 'unknown')}"

    def _get_bot_token(self) -> str | None:
        """Get bot token from database config."""
        try:
            config = get_bot_config()
            if config and config.get("bot_token"):
                return config["bot_token"]
        except Exception as e:
            logger.error(f"Failed to get bot token: {e}")
        return None

    def is_bot_active(self) -> bool:
        """Whether the Telegram bot is currently started.

        The persisted bot config (`is_active`) is the source of truth — it is set
        True on start_bot() and False on stop_bot(). Automatic alerts (order
        events, Flow alerts) and the agent's replies in Telegram are sent
        through a separate HTTP path that does not depend on the polling bot,
        so without this gate they would keep firing while the bot is stopped
        (GitHub issue #1577). Explicit, human-initiated
        sends (the /telegram admin test/broadcast buttons, the /notify API) do
        not use this gate.
        """
        try:
            config = get_bot_config()
            return bool(config and config.get("is_active"))
        except Exception as e:
            logger.exception(f"Failed to read bot config for alert gating: {e}")
            return False

    def send_alert_sync(
        self,
        telegram_id: int,
        message: str,
        reply_markup: dict[str, Any] | None = None,  # SUDARSHAN D25: a button that opens the app
    ) -> bool:
        """
        Send alert via synchronous HTTP call to Telegram Bot API.

        Uses httpx.Client directly — no asyncio, no greenlet boundary crossing.
        Safe under Gunicorn + eventlet.
        """
        try:
            bot_token = self._get_bot_token()
            if not bot_token:
                logger.error("No bot token configured, queueing notification")
                add_notification(telegram_id, message, priority=8)
                return False

            url = f"{TELEGRAM_API_BASE}/bot{bot_token}/sendMessage"
            payload = {
                "chat_id": telegram_id,
                "text": message,
                "parse_mode": "Markdown",
            }
            if reply_markup:  # SUDARSHAN D25
                payload["reply_markup"] = reply_markup

            resp = _post_message(url, payload)

            if resp.status_code == 200:
                logger.info(f"Telegram notification sent to {telegram_id}")
                return True

            # If Markdown parsing fails (bad entities), retry as plain text
            if resp.status_code == 400 and "can't parse entities" in resp.text:
                logger.warning(
                    f"Telegram Markdown parse error, retrying as plain text: {resp.text}"
                )
                payload.pop("parse_mode")
                resp = _post_message(url, payload)
                if resp.status_code == 200:
                    logger.info(f"Telegram notification sent (plain text) to {telegram_id}")
                    return True

            logger.error(
                f"Telegram API error {resp.status_code}: {resp.text}"
            )
            add_notification(telegram_id, message, priority=8)
            return False

        except httpx.TimeoutException:
            logger.error("Timeout sending telegram notification")
            add_notification(telegram_id, message, priority=8)
            return False
        except Exception as e:
            logger.exception(f"Error sending telegram alert: {e}")
            add_notification(telegram_id, message, priority=8)
            return False

    # SUDARSHAN M15.7: one report file to one chat, for POST /api/v1/telegram/notify-file.
    def send_file_sync(
        self, telegram_id: int, file_name: str, data: bytes, caption: str = ""
    ) -> bool:
        """Send one file to one chat: sendDocument for a PDF or a CSV, sendPhoto for a PNG.

        The bytes are the caller's (the route takes them from its request; nothing is read from
        disk). One multipart POST on this module's httpx client with a 30 s timeout and no
        asyncio: a green socket wait under eventlet, one pool thread under gthread. The bot token
        stays in this process and is never logged (it is part of the URL). A file is never queued
        for later: False means Telegram did not take it.
        """
        kind = report_files.kind_of(file_name)
        if kind is None:
            logger.error("A file whose name cannot be sent to Telegram was not sent")
            return False
        bot_token = self._get_bot_token()
        if not bot_token:
            logger.error("No bot token configured; the file was not sent")
            return False
        form = {"chat_id": str(telegram_id)}
        if caption:
            form["caption"] = caption
        try:
            resp = _http_client.post(
                f"{TELEGRAM_API_BASE}/bot{bot_token}/{kind.method}",
                data=form,
                files={kind.field: (file_name, data, kind.mime)},
                timeout=FILE_TIMEOUT_S,
            )
        except httpx.TimeoutException:
            logger.error("Timeout sending a file to Telegram")
            return False
        except httpx.HTTPError:
            logger.error("Telegram could not be reached to send a file")
            return False
        except Exception:
            logger.exception("Error sending a file to Telegram")
            return False
        if resp.status_code == 200:
            logger.info(f"Telegram file sent to {telegram_id}")
            return True
        logger.error(f"Telegram API error {resp.status_code} for a file: {resp.text[:300]}")
        return False

    def send_order_alert(
        self,
        order_type: str,
        order_data: dict[str, Any],
        response: dict[str, Any],
        api_key: str | None = None,
        username: str | None = None,
    ):
        """
        Send order alert to telegram user (non-blocking)

        Args:
            order_type: Type of order (placeorder, basketorder, etc.)
            order_data: Original order data
            response: Order response
            api_key: API key to identify user
            username: The trader, when the alert names one, as a bot report
                does; else found from the API key
        """
        try:
            logger.info(
                f"Telegram alert triggered for {order_type}, response: {response.get('status', 'unknown')}"
            )

            # Skip if alerts are disabled
            if not self.enabled:
                logger.debug("Telegram alerts are disabled globally")
                return

            # Skip if the bot is stopped — stopping the bot must also stop
            # outbound order alerts (GitHub issue #1577).
            if not self.is_bot_active():
                logger.debug("Telegram bot is stopped; skipping order alert")
                return

            # Get username from API key
            api_key_used = api_key or order_data.get("apikey")

            if not username and api_key_used:
                logger.debug(
                    f"Looking up username for API key (first 10 chars): {api_key_used[:10] if api_key_used else 'None'}..."
                )
                username = get_username_by_apikey(api_key_used)
                logger.debug(f"Username lookup result: {username}")
            elif not username:
                logger.warning("No API key provided for telegram alert")

            if not username:
                logger.warning(
                    f"No username found for telegram alert - api_key present: {bool(api_key_used)}, api_key_length: {len(api_key_used) if api_key_used else 0}"
                )
                # Try to get username from session if available
                try:
                    from flask import has_request_context, session

                    if has_request_context() and session.get("user"):
                        username = session.get("user")
                        logger.info(f"Using username from session: {username}")
                except Exception:
                    pass

                if not username:
                    return

            # Get telegram user
            telegram_user = get_telegram_user_by_username(username)
            if not telegram_user:
                logger.info(f"No telegram user linked for username: {username}")
                return
            if not telegram_user.get("notifications_enabled"):
                logger.info(f"Notifications disabled for telegram user: {username}")
                return

            logger.info(
                f"Sending telegram alert to user {username} (telegram_id: {telegram_user['telegram_id']})"
            )

            # Format message
            if order_type in NOTICE_TYPES:
                message = render_report(build_message(order_type, order_data, response))
            else:
                template = self.alert_templates.get(order_type, "*Order Update*\n{details}")
                # SUDARSHAN M6.9: an Exit all or a Cancel all that did not do it all says so.
                template = alert_template(order_type, order_data, response, template)
                details = self.format_order_details(order_type, order_data, response)
                message = template.format(details=details)

            # Send alert in thread pool (non-blocking)
            telegram_id = telegram_user["telegram_id"]
            logger.info(f"Queueing alert via thread pool for telegram_id: {telegram_id}")
            alert_executor.submit(self.send_alert_sync, telegram_id, message)

            logger.info(f"Telegram alert queued successfully for {order_type}")

        except Exception as e:
            # Log error but don't raise - we don't want to affect order processing
            logger.error(f"Error queuing telegram alert: {e}", exc_info=True)

    # Backward compatibility wrapper
    _send_alert_sync_wrapper = send_alert_sync

    def send_broadcast_alert(self, message: str, filters: dict | None = None):
        """Send broadcast alert to multiple users"""
        try:
            users = get_all_telegram_users(filters)

            for user in users:
                if user.get("notifications_enabled"):
                    telegram_id = user["telegram_id"]
                    alert_executor.submit(self._send_alert_sync_wrapper, telegram_id, message)

        except Exception as e:
            logger.exception(f"Error sending broadcast alert: {e}")

    def toggle_alerts(self, enabled: bool):
        """Enable or disable telegram alerts"""
        self.enabled = enabled
        logger.info(f"Telegram alerts {'enabled' if enabled else 'disabled'}")


# Initialize global instance
telegram_alert_service = TelegramAlertService()
