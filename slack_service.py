import logging
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

try:
    from slack_sdk import WebClient
    from slack_sdk.errors import SlackApiError
except ImportError:
    WebClient = None  # type: ignore
    SlackApiError = Exception  # type: ignore

from config import SLACK_ADMIN_CHANNEL, SLACK_BOT_TOKEN, SLACK_ENABLED, SLACK_SUPPORT_CHANNEL

logger = logging.getLogger("akki_slack")

IST = timezone(timedelta(hours=5, minutes=30))

_PRIORITY_BADGES = {
    "urgent": "🚨 Urgent",
    "high": "🔴 High",
    "medium": "🟡 Medium",
    "low": "🟢 Low",
}


def _now_ist_str() -> str:
    return datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")


def is_slack_configured() -> bool:
    """Return True when Slack integration is enabled and credentials are present."""
    return bool(SLACK_ENABLED and SLACK_BOT_TOKEN and (SLACK_ADMIN_CHANNEL or SLACK_SUPPORT_CHANNEL) and WebClient is not None)


def _get_client() -> Optional[Any]:
    if not is_slack_configured():
        return None
    return WebClient(token=SLACK_BOT_TOKEN)


def send_slack_message(
    text: str,
    blocks: Optional[List[Dict[str, Any]]] = None,
    channel: Optional[str] = None,
) -> Dict[str, Any]:
    """Post a message to the configured Slack support channel without raising on failure."""
    if not SLACK_ENABLED:
        return {"success": False, "skipped": True, "error": "Slack integration is disabled."}
    if WebClient is None:
        return {"success": False, "skipped": True, "error": "slack-sdk is not installed."}
    if not SLACK_BOT_TOKEN:
        return {"success": False, "skipped": True, "error": "SLACK_BOT_TOKEN is not configured."}

    target_channel = (channel or SLACK_SUPPORT_CHANNEL or SLACK_ADMIN_CHANNEL).strip()
    if not target_channel:
        return {"success": False, "skipped": True, "error": "Target Slack channel is not configured."}

    try:
        client = WebClient(token=SLACK_BOT_TOKEN)
        kwargs: Dict[str, Any] = {"channel": target_channel, "text": text}
        if blocks:
            kwargs["blocks"] = blocks
        resp = client.chat_postMessage(**kwargs)
        return {
            "success": True,
            "channel": resp.get("channel", target_channel),
            "ts": resp.get("ts"),
        }
    except SlackApiError as e:
        err_msg = e.response.get("error", str(e)) if getattr(e, "response", None) else str(e)
        logger.warning(f"Slack API error posting to {target_channel}: {err_msg}")
        return {"success": False, "error": f"Slack API error: {err_msg}"}
    except Exception as e:
        logger.warning(f"Unexpected error posting to Slack: {e}")
        return {"success": False, "error": str(e)}


def send_support_message(
    issue_summary: str,
    customer_name: str = "Customer",
    customer_contact: str = "",
    order_id: str = "",
    category: str = "General Support",
    priority: str = "Medium",
    source: str = "Ask Akki AI Agent",
) -> Dict[str, Any]:
    """Send a structured customer support escalation message to #support-team."""
    clean_priority = (priority or "Medium").strip()
    priority_label = _PRIORITY_BADGES.get(clean_priority.lower(), clean_priority)
    clean_customer = (customer_name or "Customer").strip()
    clean_contact = (customer_contact or "Not provided").strip()
    clean_order = (order_id or "N/A").strip()
    clean_category = (category or "General Support").strip()
    clean_summary = (issue_summary or "").strip()

    fallback_text = (
        f"[{clean_priority.upper()}] {clean_category} from {clean_customer}"
        + (f" (Order: {clean_order})" if clean_order != "N/A" else "")
        + f": {clean_summary}"
    )

    blocks: List[Dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"📩 Support Request — {clean_category}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Customer:*\n{clean_customer}"},
                {"type": "mrkdwn", "text": f"*Contact:*\n{clean_contact}"},
                {"type": "mrkdwn", "text": f"*Order ID:*\n{clean_order}"},
                {"type": "mrkdwn", "text": f"*Priority:*\n{priority_label}"},
            ],
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Details:*\n{clean_summary}",
            },
        },
        {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": f"Source: *{source}* • {_now_ist_str()}"},
            ],
        },
    ]

    return send_slack_message(text=fallback_text, blocks=blocks, channel=SLACK_SUPPORT_CHANNEL)


def notify_order_placed(order: Dict[str, Any]) -> Dict[str, Any]:
    """Automatically notify SLACK_ADMIN_CHANNEL when a new order is placed."""
    order_code = order.get("order_code") or f"ORD-{order.get('id', '')}"
    customer_name = order.get("customer_name") or "Guest Customer"
    phone = order.get("phone") or "Not provided"
    total_amount = order.get("total_amount", 0)
    payment_method = order.get("payment_method") or "Cash on Delivery"
    shipping_address = order.get("shipping_address") or "N/A"
    courier = order.get("courier_partner") or "Delhivery Express"
    tracking = order.get("tracking_number") or "Pending"
    items = order.get("items") or []

    item_lines = [
        f"• {it.get('title', 'Item')} × {it.get('quantity', 1)} (₹{it.get('price', 0)})"
        for it in items[:10]
    ]
    if len(items) > 10:
        item_lines.append(f"• ...and {len(items) - 10} more item(s)")
    items_text = "\n".join(item_lines) if item_lines else "No item details"

    fallback_text = f"🛍️ New Order Placed: {order_code} | {customer_name} | ₹{total_amount} ({payment_method})"

    blocks: List[Dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"🛍️ New Order Placed — {order_code}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Customer:*\n{customer_name}"},
                {"type": "mrkdwn", "text": f"*Phone:*\n{phone}"},
                {"type": "mrkdwn", "text": f"*Total Amount:*\n₹{total_amount}"},
                {"type": "mrkdwn", "text": f"*Payment:*\n{payment_method}"},
                {"type": "mrkdwn", "text": f"*Courier / AWB:*\n{courier} ({tracking})"},
                {"type": "mrkdwn", "text": f"*Status:*\n{order.get('status', 'Order Placed')}"},
            ],
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Items:*\n{items_text}\n\n*Shipping Address:*\n{shipping_address}",
            },
        },
        {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": f"Automated Order Alert • {_now_ist_str()}"},
            ],
        },
    ]

    return send_slack_message(
        text=fallback_text,
        blocks=blocks,
        channel=SLACK_ADMIN_CHANNEL or SLACK_SUPPORT_CHANNEL,
    )


def notify_order_cancelled(order: Dict[str, Any], reason: str = "") -> Dict[str, Any]:
    """Automatically notify SLACK_ADMIN_CHANNEL when an order is cancelled."""
    order_code = order.get("order_code") or f"ORD-{order.get('id', '')}"
    customer_name = order.get("customer_name") or "Guest Customer"
    phone = order.get("phone") or "Not provided"
    total_amount = order.get("total_amount", 0)
    cancel_reason = reason or order.get("cancellation_reason") or "Cancelled by customer"

    fallback_text = f"❌ Order Cancelled: {order_code} | {customer_name} | ₹{total_amount} | Reason: {cancel_reason}"

    blocks: List[Dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"❌ Order Cancelled — {order_code}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Customer:*\n{customer_name}"},
                {"type": "mrkdwn", "text": f"*Phone:*\n{phone}"},
                {"type": "mrkdwn", "text": f"*Order Amount:*\n₹{total_amount}"},
                {"type": "mrkdwn", "text": f"*Status:*\n{order.get('status', 'Cancelled')}"},
            ],
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Cancellation Reason:*\n{cancel_reason}",
            },
        },
        {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": f"Automated Order Alert • {_now_ist_str()}"},
            ],
        },
    ]

    return send_slack_message(
        text=fallback_text,
        blocks=blocks,
        channel=SLACK_ADMIN_CHANNEL or SLACK_SUPPORT_CHANNEL,
    )
