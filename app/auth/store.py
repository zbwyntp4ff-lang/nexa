"""JSON-file persistence for auth entities (matches LocalMemoryStore style)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import threading
from pathlib import Path

from app.auth.models import (
    DeviceLoginRecord,
    EmailVerificationRecord,
    OAuthStateRecord,
    PasskeyChallengeRecord,
    SessionRecord,
    UserRecord,
)


class AuthStore:
    """Thread-safe JSON store for users, verification codes, and sessions."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        self._users: dict[str, UserRecord] = {}
        self._by_email: dict[str, str] = {}
        self._by_username: dict[str, str] = {}
        self._by_oauth: dict[str, str] = {}  # "provider:subject" -> user_id
        self._verifications: dict[str, EmailVerificationRecord] = {}
        self._sessions: dict[str, SessionRecord] = {}
        self._devices: dict[str, DeviceLoginRecord] = {}
        self._oauth_states: dict[str, OAuthStateRecord] = {}
        self._passkey_challenges: dict[str, PasskeyChallengeRecord] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            # Never silently treat an unreadable/corrupt account database as
            # an empty store: that makes every existing login look invalid
            # and can overwrite the only copy on the next account write.
            raise RuntimeError(
                f"Cannot load NEXA auth store at {self._path}: {exc}"
            ) from exc
        dirty = False
        for entry in raw.get("users", []):
            user = UserRecord.model_validate(entry)
            # Repair emails corrupted by paste artifacts (e.g. leading "•").
            from app.auth.service import normalize_email

            cleaned = normalize_email(user.email)
            if cleaned and cleaned != user.email:
                user.email = cleaned
                dirty = True
            email_key = user.email.lower()
            username_key = user.username.lower()
            oauth_key = (
                f"{user.oauth_provider}:{user.oauth_subject}"
                if user.oauth_provider and user.oauth_subject
                else None
            )
            if email_key in self._by_email and self._by_email[email_key] != user.id:
                raise RuntimeError("Auth store contains duplicate normalized email identities.")
            if username_key in self._by_username and self._by_username[username_key] != user.id:
                raise RuntimeError("Auth store contains duplicate normalized usernames.")
            if oauth_key and oauth_key in self._by_oauth and self._by_oauth[oauth_key] != user.id:
                raise RuntimeError("Auth store contains duplicate OAuth identities.")
            self._users[user.id] = user.model_copy(deep=True)
            self._by_email[email_key] = user.id
            self._by_username[username_key] = user.id
            if oauth_key:
                self._by_oauth[oauth_key] = user.id
        for entry in raw.get("verifications", []):
            item = EmailVerificationRecord.model_validate(entry)
            self._verifications[item.id] = item
        for entry in raw.get("sessions", []):
            item = SessionRecord.model_validate(entry)
            self._sessions[item.id] = item
        legacy_device_tokens = False
        for entry in raw.get("devices", []):
            item = DeviceLoginRecord.model_validate(entry)
            if item.session_token:
                # An approved device login cannot survive a server restart:
                # discard legacy plaintext bearer tokens from disk.
                legacy_device_tokens = True
                continue
            self._devices[item.device_code] = item
        for entry in raw.get("oauth_states", []):
            item = OAuthStateRecord.model_validate(entry)
            self._oauth_states[item.state] = item
        for entry in raw.get("passkey_challenges", []):
            item = PasskeyChallengeRecord.model_validate(entry)
            self._passkey_challenges[item.challenge] = item
        if dirty or legacy_device_tokens:
            self._flush()

    def _flush(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "users": [u.model_dump(mode="json") for u in self._users.values()],
            "verifications": [v.model_dump(mode="json") for v in self._verifications.values()],
            "sessions": [s.model_dump(mode="json") for s in self._sessions.values()],
            "devices": [d.model_dump(mode="json") for d in self._devices.values()],
            "oauth_states": [s.model_dump(mode="json") for s in self._oauth_states.values()],
            "passkey_challenges": [
                c.model_dump(mode="json") for c in self._passkey_challenges.values()
            ],
        }
        encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{self._path.name}.", suffix=".tmp", dir=self._path.parent
        )
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self._path)
            try:
                os.chmod(self._path, 0o600)
            except OSError:
                pass
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    # --- users ------------------------------------------------------------
    def create_user(
        self, user: UserRecord, *, single_user: bool = False
    ) -> str | None:
        """Atomically reserve a unique email/username and persist a new user.

        Returns email_exists, username_exists, or registration_closed on conflict; returns
        None after a successful insert. Check and insert share one lock.
        """
        with self._lock:
            if user.email.lower() in self._by_email:
                return "email_exists"
            if user.username.lower() in self._by_username:
                return "username_exists"
            if single_user and self._users:
                return "registration_closed"
            self._users[user.id] = user.model_copy(deep=True)
            self._by_email[user.email.lower()] = user.id
            self._by_username[user.username.lower()] = user.id
            if user.oauth_provider and user.oauth_subject:
                self._by_oauth[f"{user.oauth_provider}:{user.oauth_subject}"] = user.id
            self._flush()
            return None

    def save_user(self, user: UserRecord) -> UserRecord:
        """Persist a user without stealing another account's identity indexes."""
        with self._lock:
            email_key = user.email.lower()
            username_key = user.username.lower()
            oauth_key = (
                f"{user.oauth_provider}:{user.oauth_subject}"
                if user.oauth_provider and user.oauth_subject
                else None
            )
            for key, index, label in (
                (email_key, self._by_email, "email"),
                (username_key, self._by_username, "username"),
                (oauth_key, self._by_oauth, "OAuth identity"),
            ):
                if key is not None:
                    owner_id = index.get(key)
                    if owner_id is not None and owner_id != user.id:
                        raise ValueError(f"User {label} is already assigned to another account.")

            # Callers often mutate a UserRecord before save_user; the object
            # already stored in _users may therefore contain the new values.
            # Remove stale index entries by owner ID rather than reading that
            # possibly-mutated object as the previous version.
            for key, owner_id in list(self._by_email.items()):
                if owner_id == user.id and key != email_key:
                    self._by_email.pop(key, None)
            for key, owner_id in list(self._by_username.items()):
                if owner_id == user.id and key != username_key:
                    self._by_username.pop(key, None)
            for key, owner_id in list(self._by_oauth.items()):
                if owner_id == user.id and key != oauth_key:
                    self._by_oauth.pop(key, None)

            self._users[user.id] = user.model_copy(deep=True)
            self._by_email[email_key] = user.id
            self._by_username[username_key] = user.id
            if oauth_key:
                self._by_oauth[oauth_key] = user.id
            self._flush()
        return user.model_copy(deep=True)

    def claim_first_owner(self, user_id: str) -> UserRecord | None:
        """Atomically grant bootstrap ownership to exactly one account."""
        with self._lock:
            user = self._users.get(user_id)
            if user is None or any(item.is_owner for item in self._users.values()):
                return None
            from app.auth.models import utcnow

            user.is_owner = True
            user.updated_at = utcnow()
            self._users[user_id] = user
            self._flush()
            return user.model_copy(deep=True)

    def delete_user(self, user_id: str) -> bool:
        """Remove the user and related auth artifacts (sessions already revoked separately)."""
        with self._lock:
            user = self._users.pop(user_id, None)
            if user is None:
                return False
            self._by_email.pop(user.email.lower(), None)
            self._by_username.pop(user.username.lower(), None)
            if user.oauth_provider and user.oauth_subject:
                self._by_oauth.pop(f"{user.oauth_provider}:{user.oauth_subject}", None)
            self._verifications = {
                vid: v for vid, v in self._verifications.items() if v.user_id != user_id
            }
            self._sessions = {
                sid: s for sid, s in self._sessions.items() if s.user_id != user_id
            }
            self._devices = {
                code: d for code, d in self._devices.items() if d.user_id != user_id
            }
            self._passkey_challenges = {
                challenge: item
                for challenge, item in self._passkey_challenges.items()
                if item.user_id != user_id
            }
            self._flush()
            return True

    def get_user_by_oauth(self, provider: str, subject: str) -> UserRecord | None:
        with self._lock:
            uid = self._by_oauth.get(f"{provider}:{subject}")
            user = self._users.get(uid) if uid else None
            return user.model_copy(deep=True) if user else None

    def get_user(self, user_id: str) -> UserRecord | None:
        with self._lock:
            user = self._users.get(user_id)
            return user.model_copy(deep=True) if user else None

    def get_user_by_email(self, email: str) -> UserRecord | None:
        with self._lock:
            uid = self._by_email.get(email.strip().lower())
            user = self._users.get(uid) if uid else None
            return user.model_copy(deep=True) if user else None

    def get_user_by_username(self, username: str) -> UserRecord | None:
        with self._lock:
            uid = self._by_username.get(username.strip().lower())
            user = self._users.get(uid) if uid else None
            return user.model_copy(deep=True) if user else None

    def list_users(self) -> list[UserRecord]:
        with self._lock:
            return [user.model_copy(deep=True) for user in self._users.values()]

    def has_owner(self) -> bool:
        with self._lock:
            return any(u.is_owner for u in self._users.values())

    # --- verifications ----------------------------------------------------
    def save_verification(self, record: EmailVerificationRecord) -> EmailVerificationRecord:
        with self._lock:
            self._verifications[record.id] = record.model_copy(deep=True)
            self._flush()
        return record.model_copy(deep=True)

    def get_verification(self, verification_id: str) -> EmailVerificationRecord | None:
        with self._lock:
            record = self._verifications.get(verification_id)
            return record.model_copy(deep=True) if record else None

    def consume_verification_attempt(
        self, verification_id: str, supplied_code_hash: str, *, now
    ) -> str:
        """Atomically validate and consume a one-time email code.

        A code can succeed at most once even when several requests race.
        Invalid attempts are also counted under the same lock.
        """
        with self._lock:
            record = self._verifications.get(verification_id)
            if record is None:
                return "missing"
            if record.used_at is not None:
                return "used"
            if record.expires_at <= now:
                return "expired"
            if record.attempts >= record.max_attempts:
                return "attempts_exceeded"

            record.attempts += 1
            if not hmac.compare_digest(record.code_hash, supplied_code_hash):
                self._verifications[verification_id] = record
                self._flush()
                return (
                    "attempts_exceeded"
                    if record.attempts >= record.max_attempts
                    else "invalid"
                )

            record.used_at = now
            self._verifications[verification_id] = record
            self._flush()
            return "ok"

    def list_verifications_for_user(
        self, user_id: str, *, purpose: str | None = None
    ) -> list[EmailVerificationRecord]:
        with self._lock:
            items = [
                v.model_copy(deep=True)
                for v in self._verifications.values()
                if v.user_id == user_id
            ]
        if purpose:
            items = [v for v in items if v.purpose == purpose]
        return sorted(items, key=lambda v: v.created_at, reverse=True)

    # --- sessions ---------------------------------------------------------
    def save_session(self, session: SessionRecord) -> SessionRecord:
        with self._lock:
            self._sessions[session.id] = session.model_copy(deep=True)
            self._flush()
        return session.model_copy(deep=True)

    def get_session(self, session_id: str) -> SessionRecord | None:
        with self._lock:
            session = self._sessions.get(session_id)
            return session.model_copy(deep=True) if session else None

    def get_session_by_token_hash(self, token_hash: str) -> SessionRecord | None:
        with self._lock:
            for session in self._sessions.values():
                if session.token_hash == token_hash:
                    return session.model_copy(deep=True)
        return None

    def revoke_session(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                return
            from app.auth.models import utcnow

            session.revoked_at = utcnow()
            self._sessions[session_id] = session
            self._flush()

    def revoke_all_sessions_for_user(self, user_id: str) -> int:
        with self._lock:
            from app.auth.models import utcnow

            now = utcnow()
            count = 0
            for session in self._sessions.values():
                if session.user_id == user_id and session.revoked_at is None:
                    session.revoked_at = now
                    count += 1
            if count:
                self._flush()
            return count

    # --- device login -----------------------------------------------------
    def save_device(self, record: DeviceLoginRecord) -> DeviceLoginRecord:
        with self._lock:
            self._devices[record.device_code] = record.model_copy(deep=True)
            self._flush()
        return record.model_copy(deep=True)

    def get_device(self, device_code: str) -> DeviceLoginRecord | None:
        with self._lock:
            record = self._devices.get(device_code)
            return record.model_copy(deep=True) if record else None

    def get_device_by_user_code(self, user_code: str) -> DeviceLoginRecord | None:
        code = user_code.strip().upper().replace(" ", "")
        with self._lock:
            for item in self._devices.values():
                if item.user_code.replace("-", "") == code.replace("-", ""):
                    return item.model_copy(deep=True)
        return None

    def consume_device_session_token(
        self, device_code: str, *, now
    ) -> tuple[str, DeviceLoginRecord | None, str | None]:
        """Atomically expire or consume an approved device's one-time session token."""
        with self._lock:
            record = self._devices.get(device_code)
            if record is None:
                return "missing", None, None

            if record.expires_at <= now and record.status in {"pending", "approved"}:
                if record.session_token:
                    token_hash = hashlib.sha256(
                        record.session_token.encode("utf-8")
                    ).hexdigest()
                    for session in self._sessions.values():
                        if session.token_hash == token_hash and session.revoked_at is None:
                            session.revoked_at = now
                record.session_token = None
                record.status = "expired"
                self._flush()
                return "expired", record.model_copy(deep=True), None

            if record.status == "pending":
                return "pending", record.model_copy(deep=True), None
            if record.status == "denied":
                return "denied", record.model_copy(deep=True), None
            if record.status == "expired":
                return "expired", record.model_copy(deep=True), None
            if record.status != "approved" or not record.session_token or not record.user_id:
                return "not_ready", record.model_copy(deep=True), None

            token = record.session_token
            record.session_token = None
            self._flush()
            return "approved", record.model_copy(deep=True), token

    # --- oauth state ------------------------------------------------------
    def save_oauth_state(self, record: OAuthStateRecord) -> OAuthStateRecord:
        with self._lock:
            self._oauth_states[record.state] = record.model_copy(deep=True)
            self._flush()
        return record.model_copy(deep=True)

    def pop_oauth_state(self, state: str) -> OAuthStateRecord | None:
        with self._lock:
            item = self._oauth_states.pop(state, None)
            if item:
                self._flush()
            return item

    # --- passkey challenges -----------------------------------------------
    def save_passkey_challenge(self, record: PasskeyChallengeRecord) -> PasskeyChallengeRecord:
        with self._lock:
            self._passkey_challenges[record.challenge] = record.model_copy(deep=True)
            self._flush()
        return record.model_copy(deep=True)

    def pop_passkey_challenge(self, challenge: str) -> PasskeyChallengeRecord | None:
        with self._lock:
            item = self._passkey_challenges.pop(challenge, None)
            if item:
                self._flush()
            return item

    def find_user_by_passkey(self, credential_id: str) -> UserRecord | None:
        with self._lock:
            for user in self._users.values():
                for pk in user.passkeys:
                    if pk.credential_id == credential_id:
                        return user.model_copy(deep=True)
        return None
