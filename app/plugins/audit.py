"""Plugin action audit — never stores secrets."""
from __future__ import annotations

from datetime import datetime, timezone
import threading

from app.core.secrets import redact_secrets
from app.plugins.models import PluginAuditEntry

_MAX = 400


class PluginAuditLog:
    def __init__(self) -> None:
        self._entries: list[PluginAuditEntry] = []
        self._lock = threading.RLock()

    def record(
        self, *, plugin_id: str, action: str, status: str,
        user_id: str | None = None, detail: str = ""
    ) -> None:
        with self._lock:
            self._entries.append(
                PluginAuditEntry(
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    plugin_id=plugin_id,
                    user_id=user_id,
                    action=action,
                    status=status,
                    detail=redact_secrets(detail)[:300],
                )
            )
            if len(self._entries) > _MAX:
                self._entries = self._entries[-_MAX:]

    def for_plugin(self, plugin_id: str, limit: int = 50) -> list[PluginAuditEntry]:
        with self._lock:
            items = [e.model_copy(deep=True) for e in self._entries if e.plugin_id == plugin_id]
        return items[-limit:]

    def all(self, limit: int = 100) -> list[PluginAuditEntry]:
        with self._lock:
            return [e.model_copy(deep=True) for e in self._entries[-limit:]]

    def delete_user(self, user_id: str) -> int:
        """Remove retained in-memory audit events when an account is erased."""
        with self._lock:
            before = len(self._entries)
            self._entries = [entry for entry in self._entries if entry.user_id != user_id]
            return before - len(self._entries)
