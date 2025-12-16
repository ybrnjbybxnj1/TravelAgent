from dataclasses import dataclass
from datetime import datetime
import sqlite3
import json
import uuid
from pathlib import Path


@dataclass
class SessionInfo:
    id: str
    user_id: str
    title: str | None
    is_active: bool
    agent_state: str
    created_at: datetime
    updated_at: datetime


@dataclass
class SessionState:
    id: str
    user_id: str
    title: str | None
    is_active: bool
    agent_state: str
    trip_details: dict
    research_results: dict
    current_itinerary: str | None


@dataclass
class Message:
    id: int
    session_id: str
    role: str
    content: str
    metadata: dict
    created_at: datetime


class ChatStore:
    def __init__(self, db_path: str = "./data/chat.db"):
        """Initialize with SQLite. Creates tables if not exist."""
        db_file = Path(db_path)
        db_file.parent.mkdir(parents=True, exist_ok=True)

        self.conn = sqlite3.connect(
            db_path,
            check_same_thread=False,
            isolation_level=None  # autocommit mode for WAL
        )
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")

        self._create_tables()

    def _create_tables(self) -> None:
        """Create schema if not exists."""
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT,
                is_active INTEGER DEFAULT 1,
                agent_state TEXT DEFAULT 'conversational',
                trip_details TEXT DEFAULT '{}',
                research_results TEXT DEFAULT '{}',
                current_itinerary TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_user
            ON sessions(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_sessions_active
            ON sessions(user_id, is_active);

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata TEXT DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_messages_session
            ON messages(session_id);

            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id TEXT NOT NULL,
                preference_type TEXT NOT NULL,
                preference_value TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, preference_type)
            );

            CREATE INDEX IF NOT EXISTS idx_preferences_user
            ON user_preferences(user_id);
        """)

    def create_session(self, user_id: str, session_id: str | None = None) -> str:
        """Create new session. Marks all other user sessions as inactive. Returns session_id."""
        sid = session_id or str(uuid.uuid4())

        # Deactivate other sessions
        self.conn.execute(
            "UPDATE sessions SET is_active = 0 WHERE user_id = ?",
            (user_id,)
        )

        # Create new session
        self.conn.execute(
            """INSERT INTO sessions (id, user_id, is_active)
               VALUES (?, ?, 1)""",
            (sid, user_id)
        )

        return sid

    def get_session(self, session_id: str) -> SessionState | None:
        """Get full session state."""
        cursor = self.conn.execute(
            """SELECT id, user_id, title, is_active, agent_state,
                      trip_details, research_results, current_itinerary
               FROM sessions WHERE id = ?""",
            (session_id,)
        )
        row = cursor.fetchone()
        if not row:
            return None

        return SessionState(
            id=row[0],
            user_id=row[1],
            title=row[2],
            is_active=bool(row[3]),
            agent_state=row[4],
            trip_details=json.loads(row[5]),
            research_results=json.loads(row[6]),
            current_itinerary=row[7]
        )

    def get_active_session(self, user_id: str) -> SessionState | None:
        """Get user's active session. Returns None if no active session."""
        cursor = self.conn.execute(
            """SELECT id, user_id, title, is_active, agent_state,
                      trip_details, research_results, current_itinerary
               FROM sessions WHERE user_id = ? AND is_active = 1
               LIMIT 1""",
            (user_id,)
        )
        row = cursor.fetchone()
        if not row:
            return None

        return SessionState(
            id=row[0],
            user_id=row[1],
            title=row[2],
            is_active=bool(row[3]),
            agent_state=row[4],
            trip_details=json.loads(row[5]),
            research_results=json.loads(row[6]),
            current_itinerary=row[7]
        )

    def list_sessions(self, user_id: str, limit: int = 50) -> list[SessionInfo]:
        """List user's sessions, ordered by updated_at desc."""
        cursor = self.conn.execute(
            """SELECT id, user_id, title, is_active, agent_state,
                      created_at, updated_at
               FROM sessions WHERE user_id = ?
               ORDER BY updated_at DESC LIMIT ?""",
            (user_id, limit)
        )

        return [
            SessionInfo(
                id=row[0],
                user_id=row[1],
                title=row[2],
                is_active=bool(row[3]),
                agent_state=row[4],
                created_at=datetime.fromisoformat(row[5]),
                updated_at=datetime.fromisoformat(row[6])
            )
            for row in cursor.fetchall()
        ]

    def update_session(
        self,
        session_id: str,
        title: str | None = None,
        agent_state: str | None = None,
        trip_details: dict | None = None,
        research_results: dict | None = None,
        current_itinerary: str | None = None
    ) -> None:
        """Update session fields. Only provided fields are updated."""
        updates = []
        params = []

        if title is not None:
            updates.append("title = ?")
            params.append(title)

        if agent_state is not None:
            updates.append("agent_state = ?")
            params.append(agent_state)

        if trip_details is not None:
            updates.append("trip_details = ?")
            params.append(json.dumps(trip_details))

        if research_results is not None:
            updates.append("research_results = ?")
            params.append(json.dumps(research_results))

        if current_itinerary is not None:
            updates.append("current_itinerary = ?")
            params.append(current_itinerary)

        if not updates:
            return

        # Always update updated_at
        updates.append("updated_at = CURRENT_TIMESTAMP")
        params.append(session_id)

        query = f"UPDATE sessions SET {', '.join(updates)} WHERE id = ?"
        self.conn.execute(query, params)

    def set_active_session(self, user_id: str, session_id: str) -> None:
        """Set session as active, deactivate others for user."""
        self.conn.execute(
            "UPDATE sessions SET is_active = 0 WHERE user_id = ?",
            (user_id,)
        )
        self.conn.execute(
            "UPDATE sessions SET is_active = 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (session_id,)
        )

    def delete_session(self, session_id: str) -> None:
        """Delete session and its messages."""
        self.conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        metadata: dict | None = None
    ) -> int:
        """Add message. Returns message id."""
        cursor = self.conn.execute(
            """INSERT INTO messages (session_id, role, content, metadata)
               VALUES (?, ?, ?, ?)""",
            (session_id, role, content, json.dumps(metadata or {}))
        )

        # Update session timestamp
        self.conn.execute(
            "UPDATE sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (session_id,)
        )

        return cursor.lastrowid

    def get_messages(self, session_id: str) -> list[Message]:
        """Get all messages for session, ordered by id."""
        cursor = self.conn.execute(
            """SELECT id, session_id, role, content, metadata, created_at
               FROM messages WHERE session_id = ?
               ORDER BY id""",
            (session_id,)
        )

        return [
            Message(
                id=row[0],
                session_id=row[1],
                role=row[2],
                content=row[3],
                metadata=json.loads(row[4]),
                created_at=datetime.fromisoformat(row[5])
            )
            for row in cursor.fetchall()
        ]

    def clear_messages(self, session_id: str) -> None:
        """Delete all messages for session."""
        self.conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))

    def store_user_preference(
        self,
        user_id: str,
        preference_type: str,
        preference_value: str
    ) -> None:
        """Store or update user preference. Uses REPLACE to update existing preferences."""
        self.conn.execute(
            """INSERT OR REPLACE INTO user_preferences (user_id, preference_type, preference_value)
               VALUES (?, ?, ?)""",
            (user_id, preference_type, preference_value)
        )

    def get_user_preferences(self, user_id: str) -> list[dict]:
        """Get all preferences for user."""
        cursor = self.conn.execute(
            """SELECT preference_type, preference_value, created_at
               FROM user_preferences WHERE user_id = ?
               ORDER BY created_at DESC""",
            (user_id,)
        )

        return [
            {
                "preference_type": row[0],
                "preference_data": json.loads(row[1]),
                "timestamp": row[2]
            }
            for row in cursor.fetchall()
        ]

    def close(self) -> None:
        """Close database connection."""
        self.conn.close()
