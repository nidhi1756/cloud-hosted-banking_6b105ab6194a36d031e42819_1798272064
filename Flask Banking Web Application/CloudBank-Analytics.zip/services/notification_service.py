"""Notification management service (modular for future Amazon SNS integration)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from flask import current_app

from services.repository import get_repository

VALID_NOTIFICATION_TYPES = {"DEPOSIT", "WITHDRAWAL", "TRANSFER", "SECURITY", "ACCOUNT"}


def _parse_iso(value: str) -> datetime:
    cleaned = (value or "").replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.now(timezone.utc)


def _relative_time(dt: datetime, now: datetime | None = None) -> str:
    ref = now or datetime.now(timezone.utc)
    delta_secs = max(0, int((ref - dt).total_seconds()))
    if delta_secs < 60:
        return "Just now"
    if delta_secs < 3600:
        return f"{delta_secs // 60}m ago"
    if delta_secs < 86400:
        return f"{delta_secs // 3600}h ago"
    days = delta_secs // 86400
    if days < 7:
        return f"{days}d ago"
    return dt.strftime("%b %d, %Y")


def _dispatch_sns_placeholder(_notification: dict[str, Any]) -> None:
    """Extension hook for Amazon SNS publishing in Phase 10 (no-op in local mode)."""
    return None


def create_notification(
    user_id: str,
    notif_type: str,
    title: str,
    message: str,
    reference_id: str | None = None,
) -> dict[str, Any]:
    """Create and persist a banking or security notification for user_id."""
    normalized_type = (notif_type or "ACCOUNT").strip().upper()
    if normalized_type not in VALID_NOTIFICATION_TYPES:
        normalized_type = "ACCOUNT"

    record = {
        "notification_id": f"NTF-{uuid.uuid4().hex[:12].upper()}",
        "user_id": user_id,
        "notif_type": normalized_type,
        "title": title.strip()[:120],
        "message": message.strip()[:300],
        "reference_id": reference_id,
        "is_read": 0,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    repo = get_repository(current_app.config)
    saved = repo.create_notification(record)
    _dispatch_sns_placeholder(saved)
    return saved


def list_user_notifications(user_id: str) -> tuple[list[dict[str, Any]], int]:
    """Fetch user-owned notifications (newest first) along with unread count."""
    repo = get_repository(current_app.config)
    raw_items = repo.get_notifications_by_user(user_id)
    unread_count = repo.get_unread_notification_count(user_id)

    formatted: list[dict[str, Any]] = []
    for item in raw_items:
        dt = _parse_iso(item.get("created_at", ""))
        ntype = str(item.get("notif_type", "ACCOUNT")).upper()
        icon_kind = ntype.lower() if ntype in VALID_NOTIFICATION_TYPES else "account"
        formatted.append(
            {
                "notification_id": item["notification_id"],
                "notif_type": ntype,
                "icon_kind": icon_kind,
                "title": item["title"],
                "message": item["message"],
                "reference_id": item.get("reference_id") or "",
                "is_read": bool(item.get("is_read")),
                "relative_time": _relative_time(dt),
                "formatted_datetime": dt.strftime("%b %d, %Y %I:%M %p UTC"),
            }
        )
    return formatted, unread_count


def mark_as_read(user_id: str, notification_id: str) -> bool:
    """Mark a single notification as read if owned by user_id."""
    repo = get_repository(current_app.config)
    return repo.mark_notification_read(user_id, notification_id)


def mark_all_as_read(user_id: str) -> int:
    """Mark all notifications for user_id as read."""
    repo = get_repository(current_app.config)
    return repo.mark_all_notifications_read(user_id)


def delete_user_notification(user_id: str, notification_id: str) -> bool:
    """Delete a notification if owned by user_id."""
    repo = get_repository(current_app.config)
    return repo.delete_notification(user_id, notification_id)
