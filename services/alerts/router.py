"""Turning order events into alerts, and alerts into deliveries.

Both steps are run by ``subscribers/alert_subscriber.py`` on the event bus:

1. ``alert_for`` reads an order event and, if it belongs to an alert group,
   returns the ``AlertRaisedEvent`` to publish.
2. ``receivers`` names the channels that group is routed to, switched on, so
   the alert is published only when somebody wants it and handed only to
   those channels.
"""

from __future__ import annotations

from collections.abc import Iterable

from events.alert_events import AlertRaisedEvent
from events.base import OrderEvent
from services.alerts.categories import CATEGORY_BY_TOPIC
from services.alerts.channels.base import AlertChannel
from services.alerts.settings import settings_for

#: SUDARSHAN M6.8: a refusal nobody else would hear of is told as an alert of its own. A failure
#: marked ``nothing_sent`` where it is made (an exit the exit guard sent nothing for while another
#: for that position is on its way, a Cancel all whose orders could not be read, an order the risk
#: settings refused) says nothing was sent, and why. Every other failure still raises nothing.
#: Telegram alone hears it, while it is switched on, as it did before the alert router: its words
#: for such a refusal are SUDARSHAN's (services/telegram_alert_service.py, not_sent_lines and
#: alert_template). It is no group on the /alerts page, so no group routing applies to it.
NOTHING_SENT = "orders_not_sent"
NOTHING_SENT_TOPICS: tuple[str, ...] = ("order.failed",)
NOTHING_SENT_CHANNELS = frozenset({"telegram"})


def _nothing_sent(event: OrderEvent) -> bool:
    """SUDARSHAN M6.8: whether ``event`` is a failure marked as having sent nothing."""
    response = event.response_data
    return (
        event.topic in NOTHING_SENT_TOPICS
        and isinstance(response, dict)
        and response.get("nothing_sent") is True
    )


def alert_for(event: OrderEvent) -> AlertRaisedEvent | None:
    """The alert an order event raises, or None when it raises none."""
    category = CATEGORY_BY_TOPIC.get(event.topic)
    if category is None:
        if not _nothing_sent(event):  # SUDARSHAN M6.8
            return None
        category = NOTHING_SENT
    return AlertRaisedEvent(
        mode=event.mode,
        api_type=event.api_type,
        request_data=event.request_data,
        response_data=event.response_data,
        api_key=event.api_key,
        category=category,
        source_topic=event.topic,
    )


def receivers(category: str, channels: Iterable[AlertChannel]) -> list[AlertChannel]:
    """The channels that are on and receive ``category``, in registry order.

    A channel may still decline an alert it is given, by its own rules: a
    stopped Telegram bot, an unpaired WhatsApp device.
    """
    if category == NOTHING_SENT:  # SUDARSHAN M6.8: Telegram alone, while it is switched on
        return [
            channel
            for channel in channels
            if channel.name in NOTHING_SENT_CHANNELS and settings_for(channel).enabled
        ]
    return [channel for channel in channels if settings_for(channel).receives(category)]


def deliver(channel: AlertChannel, alert: AlertRaisedEvent) -> bool:
    """Hand ``alert`` to ``channel`` if the trader routed its group there.

    Returns:
        Whether the channel was given the alert.
    """
    if not receivers(alert.category, (channel,)):
        return False
    channel.deliver(alert)
    return True
