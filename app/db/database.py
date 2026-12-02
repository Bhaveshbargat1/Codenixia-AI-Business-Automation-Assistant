"""SQLite database initialization and repository helpers."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Lightweight SQLite repository for leads, chat history, and automation logs."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection with row_factory set to sqlite3.Row."""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create required tables if they do not exist."""
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS leads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    phone TEXT DEFAULT '',
                    interest TEXT NOT NULL,
                    message TEXT DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'form',
                    ai_score TEXT NOT NULL DEFAULT 'Pending',
                    ai_summary TEXT DEFAULT '',
                    recommended_offering TEXT DEFAULT '',
                    drafted_email TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'New',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    intent_detected INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS automation_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workflow_name TEXT NOT NULL,
                    trigger_event TEXT NOT NULL,
                    lead_id INTEGER,
                    status TEXT NOT NULL,
                    details TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def create_lead(
        self,
        *,
        name: str,
        email: str,
        phone: str,
        interest: str,
        message: str,
        source: str = "form",
    ) -> int:
        """Insert a new lead and return its ID."""
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO leads (name, email, phone, interest, message, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name.strip(), email.strip(), phone.strip(), interest.strip(), message.strip(), source, _utc_now()),
            )
            return int(cursor.lastrowid)

    def update_lead_ai_enrichment(
        self,
        lead_id: int,
        *,
        ai_score: str,
        ai_summary: str,
        recommended_offering: str,
        drafted_email: str,
    ) -> None:
        """Store AI qualification results on a lead record."""
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE leads
                SET ai_score = ?, ai_summary = ?, recommended_offering = ?, drafted_email = ?
                WHERE id = ?
                """,
                (ai_score, ai_summary, recommended_offering, drafted_email, lead_id),
            )

    def update_lead_status(self, lead_id: int, status: str) -> bool:
        """Update a lead's pipeline status. Returns True if a row was updated."""
        with self.connect() as conn:
            cursor = conn.execute("UPDATE leads SET status = ? WHERE id = ?", (status, lead_id))
            return cursor.rowcount > 0

    def get_lead(self, lead_id: int) -> dict[str, Any] | None:
        """Fetch a single lead by ID."""
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
            return dict(row) if row else None

    def list_leads(self, limit: int = 100) -> list[dict[str, Any]]:
        """List leads ordered by newest first."""
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM leads ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def add_chat_message(
        self,
        *,
        session_id: str,
        role: str,
        content: str,
        intent_detected: bool = False,
    ) -> int:
        """Persist a chat message and return its ID."""
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO chat_messages (session_id, role, content, intent_detected, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, role, content, int(intent_detected), _utc_now()),
            )
            return int(cursor.lastrowid)

    def get_chat_history(self, session_id: str, limit: int = 12) -> list[dict[str, Any]]:
        """Return recent messages for a session in chronological order."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT role, content, intent_detected, created_at
                FROM chat_messages
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
            return [dict(r) for r in reversed(rows)]

    def list_recent_chats(self, limit: int = 40) -> list[dict[str, Any]]:
        """Return recent chat messages across all sessions for admin inspection."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, role, content, intent_detected, created_at
                FROM chat_messages
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_automation_log(
        self,
        *,
        workflow_name: str,
        trigger_event: str,
        lead_id: int | None,
        status: str,
        details: str,
    ) -> int:
        """Record an automation workflow execution step."""
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO automation_logs (workflow_name, trigger_event, lead_id, status, details, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (workflow_name, trigger_event, lead_id, status, details, _utc_now()),
            )
            return int(cursor.lastrowid)

    def list_automation_logs(self, limit: int = 60) -> list[dict[str, Any]]:
        """List recent automation workflow logs."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM automation_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_metrics(self) -> dict[str, int]:
        """Compute summary KPI counts for the admin dashboard."""
        with self.connect() as conn:
            total_leads = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
            hot_leads = conn.execute("SELECT COUNT(*) FROM leads WHERE ai_score = 'Hot'").fetchone()[0]
            total_chats = conn.execute("SELECT COUNT(*) FROM chat_messages WHERE role = 'user'").fetchone()[0]
            automation_runs = conn.execute("SELECT COUNT(*) FROM automation_logs").fetchone()[0]
            return {
                "total_leads": int(total_leads),
                "hot_leads": int(hot_leads),
                "total_chats": int(total_chats),
                "automation_runs": int(automation_runs),
            }

    def get_business_forms_report_context(self, limit: int = 15) -> str:
        """Build a live summary of submitted business forms, pipeline status, and automation runs."""
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
            if total == 0:
                return "Total Business Forms Submitted: 0 (no leads or inquiries have been submitted yet)."

            score_rows = conn.execute(
                "SELECT ai_score, COUNT(*) AS cnt FROM leads GROUP BY ai_score"
            ).fetchall()
            status_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM leads GROUP BY status"
            ).fetchall()
            interest_rows = conn.execute(
                "SELECT interest, COUNT(*) AS cnt FROM leads GROUP BY interest ORDER BY cnt DESC"
            ).fetchall()
            auto_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM automation_logs GROUP BY status"
            ).fetchall()
            recent_leads = conn.execute(
                """
                SELECT id, name, interest, source, ai_score, status, ai_summary, message, created_at
                FROM leads
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        scores = ", ".join(f"{r['ai_score']}: {r['cnt']}" for r in score_rows)
        statuses = ", ".join(f"{r['status']}: {r['cnt']}" for r in status_rows)
        interests = ", ".join(f"{r['interest']} ({r['cnt']})" for r in interest_rows)
        auto_summary = ", ".join(f"{r['status']}: {r['cnt']}" for r in auto_rows) or "None"

        lines = [
            f"Total Business Forms Submitted: {total}",
            f"Lead Scores Breakdown: {scores}",
            f"Pipeline Status Breakdown: {statuses}",
            f"Top Requested Offerings: {interests}",
            f"Automation Workflow Runs: {auto_summary}",
            "Recent Submitted Forms:",
        ]
        for row in recent_leads:
            msg_preview = (row["message"] or "").strip()[:120] or "No message"
            summary_preview = (row["ai_summary"] or "Pending").strip()
            lines.append(
                f"- Form #{row['id']} | {row['name']} | Interest: {row['interest']} | "
                f"Score: {row['ai_score']} | Status: {row['status']} | "
                f"Message: \"{msg_preview}\" | AI Summary: {summary_preview} | At: {row['created_at']}"
            )
        return "\n".join(lines)
