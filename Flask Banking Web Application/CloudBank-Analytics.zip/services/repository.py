"""Storage repository abstraction for CloudBank Analytics.

Provides a clean interface so local SQLite development storage and
AWS DynamoDB production storage (Phase 10) share the same contract.
"""

from __future__ import annotations

import os
import sqlite3
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any


class EmailAlreadyExistsError(Exception):
    """Raised when attempting to register an already-used email address."""


class InsufficientBalanceError(Exception):
    """Raised when an account lacks funds for a withdrawal or transfer."""


class DuplicateTransactionError(Exception):
    """Raised when an idempotency key matches an already processed request."""


class AccountNotFoundError(Exception):
    """Raised when a target banking account does not exist."""


class InvalidTransferError(Exception):
    """Raised when transfer constraints (such as self-transfer) are violated."""


class BaseRepository(ABC):
    """Abstract persistence interface for users, accounts, transactions, and notifications."""

    @abstractmethod
    def create_user_with_account(
        self,
        user: dict[str, Any],
        account: dict[str, Any],
        welcome_notification: dict[str, Any] | None = None,
    ) -> None:
        """Persist a new user, their initial banking account, and optional alert."""

    @abstractmethod
    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        """Fetch a user record by normalized email address."""

    @abstractmethod
    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        """Fetch a user record by user_id."""

    @abstractmethod
    def get_account_by_user_id(self, user_id: str) -> dict[str, Any] | None:
        """Fetch the primary banking account for a user."""

    @abstractmethod
    def get_account_by_number(self, account_number: str) -> dict[str, Any] | None:
        """Fetch an account (with owner name) by account number."""

    @abstractmethod
    def update_last_login(self, user_id: str, timestamp: str | None = None) -> None:
        """Record the timestamp of the latest successful sign-in."""

    @abstractmethod
    def update_user_profile(
        self, user_id: str, full_name: str, email: str, phone: str
    ) -> dict[str, Any]:
        """Update permitted profile fields (never account identifiers or balance)."""

    @abstractmethod
    def update_user_password(self, user_id: str, password_hash: str) -> None:
        """Persist a new Werkzeug-hashed password for user_id."""

    @abstractmethod
    def get_transactions_by_user(
        self, user_id: str, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """Fetch transactions belonging solely to user_id, newest first."""

    @abstractmethod
    def query_transactions_by_user(
        self,
        user_id: str,
        search_q: str = "",
        tx_filter: str = "all",
        date_from: str = "",
        date_to: str = "",
        sort_dir: str = "desc",
        page: int = 1,
        per_page: int | None = 10,
    ) -> tuple[list[dict[str, Any]], int]:
        """Filter, sort, and paginate transactions belonging solely to user_id."""

    @abstractmethod
    def create_transaction(self, tx: dict[str, Any]) -> None:
        """Insert a transaction record."""

    @abstractmethod
    def execute_deposit(
        self,
        user_id: str,
        amount_paise: int,
        description: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Atomically credit account balance and record a deposit transaction."""

    @abstractmethod
    def execute_withdrawal(
        self,
        user_id: str,
        amount_paise: int,
        description: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Atomically debit account balance if sufficient and record a withdrawal."""

    @abstractmethod
    def execute_transfer(
        self,
        sender_user_id: str,
        recipient_account_number: str,
        amount_paise: int,
        description: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        """Atomically debit sender, credit recipient, and record both ledger entries."""

    @abstractmethod
    def get_notifications_by_user(
        self, user_id: str, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """Fetch notifications belonging solely to user_id, newest first."""

    @abstractmethod
    def get_unread_notification_count(self, user_id: str) -> int:
        """Return count of unread notifications for user_id."""

    @abstractmethod
    def create_notification(self, notification: dict[str, Any]) -> dict[str, Any]:
        """Persist a new notification for a customer."""

    @abstractmethod
    def mark_notification_read(self, user_id: str, notification_id: str) -> bool:
        """Mark a single user-owned notification as read."""

    @abstractmethod
    def mark_all_notifications_read(self, user_id: str) -> int:
        """Mark all notifications belonging to user_id as read."""

    @abstractmethod
    def delete_notification(self, user_id: str, notification_id: str) -> bool:
        """Delete a single user-owned notification."""


class LocalSQLiteRepository(BaseRepository):
    """SQLite-backed local storage for development and automated testing."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    phone TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_login_at TEXT
                );

                CREATE TABLE IF NOT EXISTS accounts (
                    account_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL UNIQUE,
                    account_number TEXT NOT NULL UNIQUE,
                    account_type TEXT NOT NULL DEFAULT 'Digital Savings',
                    balance_paise INTEGER NOT NULL DEFAULT 0,
                    currency TEXT NOT NULL DEFAULT 'INR',
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS transactions (
                    transaction_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    account_id TEXT NOT NULL,
                    tx_type TEXT NOT NULL,
                    amount_paise INTEGER NOT NULL,
                    counterparty_account TEXT,
                    description TEXT,
                    status TEXT NOT NULL DEFAULT 'SUCCESS',
                    reference_id TEXT,
                    idempotency_key TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE,
                    FOREIGN KEY (account_id) REFERENCES accounts (account_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_transactions_user_created
                ON transactions (user_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS notifications (
                    notification_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    notif_type TEXT NOT NULL,
                    reference_id TEXT,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
                );
                """
            )

            # Safe migrations for existing local SQLite DBs
            acc_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(accounts)").fetchall()
            }
            if "account_type" not in acc_cols:
                conn.execute(
                    "ALTER TABLE accounts ADD COLUMN account_type TEXT NOT NULL DEFAULT 'Digital Savings';"
                )

            ntf_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(notifications)").fetchall()
            }
            if "reference_id" not in ntf_cols:
                conn.execute("ALTER TABLE notifications ADD COLUMN reference_id TEXT;")

            # Safe migration for existing Phase 4-5 SQLite DBs
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(transactions)").fetchall()
            }
            if "reference_id" not in cols:
                conn.execute("ALTER TABLE transactions ADD COLUMN reference_id TEXT;")
            if "idempotency_key" not in cols:
                conn.execute("ALTER TABLE transactions ADD COLUMN idempotency_key TEXT;")

            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_user_idempotency
                ON transactions (user_id, idempotency_key)
                WHERE idempotency_key IS NOT NULL;
                """
            )

    def create_user_with_account(
        self,
        user: dict[str, Any],
        account: dict[str, Any],
        welcome_notification: dict[str, Any] | None = None,
    ) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                INSERT INTO users (user_id, full_name, email, phone, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user["user_id"],
                    user["full_name"],
                    user["email"],
                    user["phone"],
                    user["password_hash"],
                    user["created_at"],
                ),
            )
            conn.execute(
                """
                INSERT INTO accounts (
                    account_id, user_id, account_number, balance_paise, currency, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    account["account_id"],
                    account["user_id"],
                    account["account_number"],
                    int(account["balance_paise"]),
                    account.get("currency", "INR"),
                    account.get("status", "ACTIVE"),
                    account["created_at"],
                ),
            )
            if welcome_notification:
                conn.execute(
                    """
                    INSERT INTO notifications (
                        notification_id, user_id, title, message, notif_type, is_read, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        welcome_notification["notification_id"],
                        welcome_notification["user_id"],
                        welcome_notification["title"],
                        welcome_notification["message"],
                        welcome_notification["notif_type"],
                        0,
                        welcome_notification["created_at"],
                    ),
                )
            conn.commit()
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            if "email" in str(exc).lower() or "users.email" in str(exc).lower():
                raise EmailAlreadyExistsError("An account with this email already exists.") from exc
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?",
                (email.strip().lower(),),
            ).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_account_by_user_id(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_account_by_number(self, account_number: str) -> dict[str, Any] | None:
        cleaned = (account_number or "").strip().upper()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT a.*, u.full_name AS owner_name
                FROM accounts a
                JOIN users u ON u.user_id = a.user_id
                WHERE UPPER(a.account_number) = ?
                """,
                (cleaned,),
            ).fetchone()
            return dict(row) if row else None

    def update_last_login(self, user_id: str, timestamp: str | None = None) -> None:
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET last_login_at = ? WHERE user_id = ?",
                (ts, user_id),
            )
            conn.commit()

    def update_user_profile(
        self, user_id: str, full_name: str, email: str, phone: str
    ) -> dict[str, Any]:
        normalized_email = email.strip().lower()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conflict = conn.execute(
                "SELECT user_id FROM users WHERE email = ? AND user_id != ?",
                (normalized_email, user_id),
            ).fetchone()
            if conflict:
                raise EmailAlreadyExistsError("That email address is already in use.")

            conn.execute(
                """
                UPDATE users
                SET full_name = ?, email = ?, phone = ?
                WHERE user_id = ?
                """,
                (full_name, normalized_email, phone, user_id),
            )
            updated = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            conn.commit()
            return dict(updated)
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            if "email" in str(exc).lower():
                raise EmailAlreadyExistsError("That email address is already in use.") from exc
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_user_password(self, user_id: str, password_hash: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE user_id = ?",
                (password_hash, user_id),
            )
            conn.commit()

    def get_transactions_by_user(
        self, user_id: str, limit: int | None = None
    ) -> list[dict[str, Any]]:
        query = (
            "SELECT * FROM transactions WHERE user_id = ? "
            "ORDER BY created_at DESC"
        )
        params: list[Any] = [user_id]
        if limit is not None:
            query += " LIMIT ?"
            params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def query_transactions_by_user(
        self,
        user_id: str,
        search_q: str = "",
        tx_filter: str = "all",
        date_from: str = "",
        date_to: str = "",
        sort_dir: str = "desc",
        page: int = 1,
        per_page: int | None = 10,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]

        normalized_filter = (tx_filter or "all").strip().lower()
        if normalized_filter == "deposit":
            clauses.append("tx_type = 'DEPOSIT'")
        elif normalized_filter == "withdrawal":
            clauses.append("tx_type = 'WITHDRAWAL'")
        elif normalized_filter == "transfer":
            clauses.append("tx_type IN ('TRANSFER_OUT', 'TRANSFER_IN')")

        cleaned_q = (search_q or "").strip().lower()
        if cleaned_q:
            like_pattern = f"%{cleaned_q}%"
            clauses.append(
                "(LOWER(transaction_id) LIKE ? OR LOWER(COALESCE(description, '')) LIKE ? "
                "OR LOWER(COALESCE(reference_id, '')) LIKE ?)"
            )
            params.extend([like_pattern, like_pattern, like_pattern])

        if date_from:
            clauses.append("substr(created_at, 1, 10) >= ?")
            params.append(date_from)

        if date_to:
            clauses.append("substr(created_at, 1, 10) <= ?")
            params.append(date_to)

        where_sql = " AND ".join(clauses)
        order_sql = "ASC" if str(sort_dir).lower() == "asc" else "DESC"

        with self._connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM transactions WHERE {where_sql}",
                params,
            ).fetchone()
            total_count = int(total_row["cnt"]) if total_row else 0

            sql = f"SELECT * FROM transactions WHERE {where_sql} ORDER BY created_at {order_sql}"
            query_params = list(params)
            if per_page is not None:
                safe_page = max(1, int(page))
                safe_per_page = max(1, int(per_page))
                offset = (safe_page - 1) * safe_per_page
                sql += " LIMIT ? OFFSET ?"
                query_params.extend([safe_per_page, offset])

            rows = conn.execute(sql, query_params).fetchall()
            return [dict(r) for r in rows], total_count

    def create_transaction(self, tx: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO transactions (
                    transaction_id, user_id, account_id, tx_type, amount_paise,
                    counterparty_account, description, status, reference_id, idempotency_key, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tx["transaction_id"],
                    tx["user_id"],
                    tx["account_id"],
                    tx["tx_type"],
                    int(tx["amount_paise"]),
                    tx.get("counterparty_account"),
                    tx.get("description", ""),
                    tx.get("status", "SUCCESS"),
                    tx.get("reference_id"),
                    tx.get("idempotency_key"),
                    tx["created_at"],
                ),
            )
            conn.commit()

    def _check_idempotency(
        self, conn: sqlite3.Connection, user_id: str, idempotency_key: str | None
    ) -> None:
        if not idempotency_key:
            return
        existing = conn.execute(
            "SELECT transaction_id FROM transactions WHERE user_id = ? AND idempotency_key = ?",
            (user_id, idempotency_key),
        ).fetchone()
        if existing:
            raise DuplicateTransactionError(
                "Duplicate submission detected. This transaction has already been processed."
            )

    def execute_deposit(
        self,
        user_id: str,
        amount_paise: int,
        description: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            self._check_idempotency(conn, user_id, idempotency_key)

            acc_row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?", (user_id,)
            ).fetchone()
            if not acc_row:
                raise AccountNotFoundError("Banking account not found.")

            conn.execute(
                "UPDATE accounts SET balance_paise = balance_paise + ? WHERE account_id = ?",
                (int(amount_paise), acc_row["account_id"]),
            )
            updated_acc = dict(
                conn.execute(
                    "SELECT * FROM accounts WHERE account_id = ?", (acc_row["account_id"],)
                ).fetchone()
            )

            now_iso = datetime.now(timezone.utc).isoformat()
            tx_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"
            ref_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
            tx_record = {
                "transaction_id": tx_id,
                "user_id": user_id,
                "account_id": acc_row["account_id"],
                "tx_type": "DEPOSIT",
                "amount_paise": int(amount_paise),
                "counterparty_account": None,
                "description": description or "Account Deposit",
                "status": "SUCCESS",
                "reference_id": ref_id,
                "idempotency_key": idempotency_key,
                "created_at": now_iso,
            }
            conn.execute(
                """
                INSERT INTO transactions (
                    transaction_id, user_id, account_id, tx_type, amount_paise,
                    counterparty_account, description, status, reference_id, idempotency_key, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tx_record["transaction_id"],
                    tx_record["user_id"],
                    tx_record["account_id"],
                    tx_record["tx_type"],
                    tx_record["amount_paise"],
                    tx_record["counterparty_account"],
                    tx_record["description"],
                    tx_record["status"],
                    tx_record["reference_id"],
                    tx_record["idempotency_key"],
                    tx_record["created_at"],
                ),
            )
            conn.execute(
                """
                INSERT INTO notifications (
                    notification_id, user_id, title, message, notif_type, reference_id, is_read, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    f"NTF-{uuid.uuid4().hex[:12].upper()}",
                    user_id,
                    "Deposit Successful",
                    f"Your deposit of ₹{amount_paise / 100:,.2f} was successful (Ref: {ref_id}).",
                    "DEPOSIT",
                    ref_id,
                    now_iso,
                ),
            )
            conn.commit()
            return updated_acc, tx_record
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            if "idempotency" in str(exc).lower():
                raise DuplicateTransactionError(
                    "Duplicate submission detected. This transaction has already been processed."
                ) from exc
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def execute_withdrawal(
        self,
        user_id: str,
        amount_paise: int,
        description: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            self._check_idempotency(conn, user_id, idempotency_key)

            acc_row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?", (user_id,)
            ).fetchone()
            if not acc_row:
                raise AccountNotFoundError("Banking account not found.")

            cursor = conn.execute(
                """
                UPDATE accounts
                SET balance_paise = balance_paise - ?
                WHERE account_id = ? AND balance_paise >= ?
                """,
                (int(amount_paise), acc_row["account_id"], int(amount_paise)),
            )
            if cursor.rowcount == 0:
                raise InsufficientBalanceError(
                    "Insufficient account balance for this withdrawal."
                )

            updated_acc = dict(
                conn.execute(
                    "SELECT * FROM accounts WHERE account_id = ?", (acc_row["account_id"],)
                ).fetchone()
            )

            now_iso = datetime.now(timezone.utc).isoformat()
            tx_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"
            ref_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
            tx_record = {
                "transaction_id": tx_id,
                "user_id": user_id,
                "account_id": acc_row["account_id"],
                "tx_type": "WITHDRAWAL",
                "amount_paise": int(amount_paise),
                "counterparty_account": None,
                "description": description or "Account Withdrawal",
                "status": "SUCCESS",
                "reference_id": ref_id,
                "idempotency_key": idempotency_key,
                "created_at": now_iso,
            }
            conn.execute(
                """
                INSERT INTO transactions (
                    transaction_id, user_id, account_id, tx_type, amount_paise,
                    counterparty_account, description, status, reference_id, idempotency_key, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tx_record["transaction_id"],
                    tx_record["user_id"],
                    tx_record["account_id"],
                    tx_record["tx_type"],
                    tx_record["amount_paise"],
                    tx_record["counterparty_account"],
                    tx_record["description"],
                    tx_record["status"],
                    tx_record["reference_id"],
                    tx_record["idempotency_key"],
                    tx_record["created_at"],
                ),
            )
            conn.execute(
                """
                INSERT INTO notifications (
                    notification_id, user_id, title, message, notif_type, reference_id, is_read, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    f"NTF-{uuid.uuid4().hex[:12].upper()}",
                    user_id,
                    "Withdrawal Completed",
                    f"Your withdrawal of ₹{amount_paise / 100:,.2f} was completed (Ref: {ref_id}).",
                    "WITHDRAWAL",
                    ref_id,
                    now_iso,
                ),
            )
            conn.commit()
            return updated_acc, tx_record
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            if "idempotency" in str(exc).lower():
                raise DuplicateTransactionError(
                    "Duplicate submission detected. This transaction has already been processed."
                ) from exc
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def execute_transfer(
        self,
        sender_user_id: str,
        recipient_account_number: str,
        amount_paise: int,
        description: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        cleaned_acc = (recipient_account_number or "").strip().upper()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            self._check_idempotency(conn, sender_user_id, idempotency_key)

            sender_acc = conn.execute(
                """
                SELECT a.*, u.full_name AS owner_name
                FROM accounts a
                JOIN users u ON u.user_id = a.user_id
                WHERE a.user_id = ?
                """,
                (sender_user_id,),
            ).fetchone()
            if not sender_acc:
                raise AccountNotFoundError("Sender account not found.")

            recipient_acc = conn.execute(
                """
                SELECT a.*, u.full_name AS owner_name
                FROM accounts a
                JOIN users u ON u.user_id = a.user_id
                WHERE UPPER(a.account_number) = ?
                """,
                (cleaned_acc,),
            ).fetchone()
            if not recipient_acc:
                raise AccountNotFoundError(
                    "Recipient account number not found. Please verify and try again."
                )

            if recipient_acc["account_id"] == sender_acc["account_id"]:
                raise InvalidTransferError(
                    "Self-transfer is not allowed. Please enter a different recipient account."
                )

            debit_cursor = conn.execute(
                """
                UPDATE accounts
                SET balance_paise = balance_paise - ?
                WHERE account_id = ? AND balance_paise >= ?
                """,
                (int(amount_paise), sender_acc["account_id"], int(amount_paise)),
            )
            if debit_cursor.rowcount == 0:
                raise InsufficientBalanceError(
                    "Insufficient account balance for this transfer."
                )

            credit_cursor = conn.execute(
                """
                UPDATE accounts
                SET balance_paise = balance_paise + ?
                WHERE account_id = ?
                """,
                (int(amount_paise), recipient_acc["account_id"]),
            )
            if credit_cursor.rowcount == 0:
                raise AccountNotFoundError("Unable to credit recipient account.")

            updated_sender = dict(
                conn.execute(
                    "SELECT * FROM accounts WHERE account_id = ?", (sender_acc["account_id"],)
                ).fetchone()
            )

            now_iso = datetime.now(timezone.utc).isoformat()
            ref_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
            sender_tx_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"
            recipient_tx_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"
            remark = description or f"Transfer to {recipient_acc['account_number']}"

            sender_tx = {
                "transaction_id": sender_tx_id,
                "user_id": sender_user_id,
                "account_id": sender_acc["account_id"],
                "tx_type": "TRANSFER_OUT",
                "amount_paise": int(amount_paise),
                "counterparty_account": recipient_acc["account_number"],
                "description": remark,
                "status": "SUCCESS",
                "reference_id": ref_id,
                "idempotency_key": idempotency_key,
                "created_at": now_iso,
            }
            recipient_tx = {
                "transaction_id": recipient_tx_id,
                "user_id": recipient_acc["user_id"],
                "account_id": recipient_acc["account_id"],
                "tx_type": "TRANSFER_IN",
                "amount_paise": int(amount_paise),
                "counterparty_account": sender_acc["account_number"],
                "description": f"From {sender_acc['owner_name']} ({sender_acc['account_number']})",
                "status": "SUCCESS",
                "reference_id": ref_id,
                "idempotency_key": None,
                "created_at": now_iso,
            }

            for tx in (sender_tx, recipient_tx):
                conn.execute(
                    """
                    INSERT INTO transactions (
                        transaction_id, user_id, account_id, tx_type, amount_paise,
                        counterparty_account, description, status, reference_id, idempotency_key, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tx["transaction_id"],
                        tx["user_id"],
                        tx["account_id"],
                        tx["tx_type"],
                        tx["amount_paise"],
                        tx["counterparty_account"],
                        tx["description"],
                        tx["status"],
                        tx["reference_id"],
                        tx["idempotency_key"],
                        tx["created_at"],
                    ),
                )

            conn.execute(
                """
                INSERT INTO notifications (
                    notification_id, user_id, title, message, notif_type, reference_id, is_read, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    f"NTF-{uuid.uuid4().hex[:12].upper()}",
                    sender_user_id,
                    "Money Transfer Sent",
                    f"Sent ₹{amount_paise / 100:,.2f} to {recipient_acc['owner_name']} ({recipient_acc['account_number']}) • Ref: {ref_id}.",
                    "TRANSFER",
                    ref_id,
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO notifications (
                    notification_id, user_id, title, message, notif_type, reference_id, is_read, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    f"NTF-{uuid.uuid4().hex[:12].upper()}",
                    recipient_acc["user_id"],
                    "Money Transfer Received",
                    f"Received ₹{amount_paise / 100:,.2f} from {sender_acc['owner_name']} ({sender_acc['account_number']}) • Ref: {ref_id}.",
                    "TRANSFER",
                    ref_id,
                    now_iso,
                ),
            )

            conn.commit()
            recipient_info = {
                "account_number": recipient_acc["account_number"],
                "owner_name": recipient_acc["owner_name"],
            }
            return updated_sender, sender_tx, recipient_info
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            if "idempotency" in str(exc).lower():
                raise DuplicateTransactionError(
                    "Duplicate transfer detected. This transfer has already been processed."
                ) from exc
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_notifications_by_user(
        self, user_id: str, limit: int | None = None
    ) -> list[dict[str, Any]]:
        query = (
            "SELECT * FROM notifications WHERE user_id = ? "
            "ORDER BY created_at DESC"
        )
        params: list[Any] = [user_id]
        if limit is not None:
            query += " LIMIT ?"
            params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def query_transactions_by_user(
        self,
        user_id: str,
        search_q: str = "",
        tx_filter: str = "all",
        date_from: str = "",
        date_to: str = "",
        sort_dir: str = "desc",
        page: int = 1,
        per_page: int | None = 10,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]

        normalized_filter = (tx_filter or "all").strip().lower()
        if normalized_filter == "deposit":
            clauses.append("tx_type = 'DEPOSIT'")
        elif normalized_filter == "withdrawal":
            clauses.append("tx_type = 'WITHDRAWAL'")
        elif normalized_filter == "transfer":
            clauses.append("tx_type IN ('TRANSFER_OUT', 'TRANSFER_IN')")

        cleaned_q = (search_q or "").strip().lower()
        if cleaned_q:
            like_pattern = f"%{cleaned_q}%"
            clauses.append(
                "(LOWER(transaction_id) LIKE ? OR LOWER(COALESCE(description, '')) LIKE ? "
                "OR LOWER(COALESCE(reference_id, '')) LIKE ?)"
            )
            params.extend([like_pattern, like_pattern, like_pattern])

        if date_from:
            clauses.append("substr(created_at, 1, 10) >= ?")
            params.append(date_from)

        if date_to:
            clauses.append("substr(created_at, 1, 10) <= ?")
            params.append(date_to)

        where_sql = " AND ".join(clauses)
        order_sql = "ASC" if str(sort_dir).lower() == "asc" else "DESC"

        with self._connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM transactions WHERE {where_sql}",
                params,
            ).fetchone()
            total_count = int(total_row["cnt"]) if total_row else 0

            sql = f"SELECT * FROM transactions WHERE {where_sql} ORDER BY created_at {order_sql}"
            query_params = list(params)
            if per_page is not None:
                safe_page = max(1, int(page))
                safe_per_page = max(1, int(per_page))
                offset = (safe_page - 1) * safe_per_page
                sql += " LIMIT ? OFFSET ?"
                query_params.extend([safe_per_page, offset])

            rows = conn.execute(sql, query_params).fetchall()
            return [dict(r) for r in rows], total_count

    def get_unread_notification_count(self, user_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
                (user_id,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def create_notification(self, notification: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO notifications (
                    notification_id, user_id, title, message, notif_type, reference_id, is_read, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    notification["notification_id"],
                    notification["user_id"],
                    notification["title"],
                    notification["message"],
                    notification["notif_type"],
                    notification.get("reference_id"),
                    int(notification.get("is_read", 0)),
                    notification["created_at"],
                ),
            )
            conn.commit()
        return notification

    def mark_notification_read(self, user_id: str, notification_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE notification_id = ? AND user_id = ?",
                (notification_id, user_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def mark_all_notifications_read(self, user_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
                (user_id,),
            )
            conn.commit()
            return cur.rowcount

    def delete_notification(self, user_id: str, notification_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM notifications WHERE notification_id = ? AND user_id = ?",
                (notification_id, user_id),
            )
            conn.commit()
            return cur.rowcount > 0


def get_repository(app_config: dict[str, Any]) -> BaseRepository:
    """Return the configured repository implementation."""
    backend = str(app_config.get("STORAGE_BACKEND", "local")).lower()
    if backend == "dynamodb":
        raise NotImplementedError("DynamoDB repository will be enabled in Phase 10.")
    return LocalSQLiteRepository(app_config["LOCAL_DB_PATH"])
