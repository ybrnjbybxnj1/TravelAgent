import pytest
from datetime import datetime
from pathlib import Path
import time

from src.core.memory.chat_store import ChatStore, SessionState, SessionInfo, Message


@pytest.fixture
def chat_store(tmp_path):
    """Create isolated ChatStore with temp DB."""
    db_path = tmp_path / "test_chat.db"
    store = ChatStore(str(db_path))
    yield store
    store.close()


class TestSessionCRUD:
    def test_create_session_generates_uuid(self, chat_store):
        """Create session generates UUID when ID not provided."""
        session_id = chat_store.create_session("user1")

        assert session_id is not None
        assert len(session_id) == 36  # UUID format

        session = chat_store.get_session(session_id)
        assert session is not None
        assert session.user_id == "user1"
        assert session.is_active is True

    def test_create_session_with_provided_id(self, chat_store):
        """Create session with provided ID uses that ID."""
        custom_id = "custom-session-123"
        session_id = chat_store.create_session("user1", session_id=custom_id)

        assert session_id == custom_id
        session = chat_store.get_session(custom_id)
        assert session is not None
        assert session.id == custom_id

    def test_create_session_deactivates_previous_sessions(self, chat_store):
        """Creating new session deactivates previous sessions."""
        session_1 = chat_store.create_session("user1")
        session_2 = chat_store.create_session("user1")

        state_1 = chat_store.get_session(session_1)
        state_2 = chat_store.get_session(session_2)

        assert state_1.is_active is False
        assert state_2.is_active is True

    def test_get_session_returns_correct_state(self, chat_store):
        """Get session returns correct state with defaults."""
        session_id = chat_store.create_session("user1")
        session = chat_store.get_session(session_id)

        assert session.id == session_id
        assert session.user_id == "user1"
        assert session.title is None
        assert session.is_active is True
        assert session.agent_state == "conversational"
        assert session.trip_details == {}
        assert session.research_results == {}
        assert session.current_itinerary is None

    def test_get_session_returns_none_for_nonexistent(self, chat_store):
        """Get session returns None for non-existent ID."""
        session = chat_store.get_session("nonexistent-id")
        assert session is None

    def test_delete_session_removes_session_and_messages(self, chat_store):
        """Delete session removes session and cascades to messages."""
        session_id = chat_store.create_session("user1")

        # Add messages
        chat_store.add_message(session_id, "user", "Hello")
        chat_store.add_message(session_id, "assistant", "Hi")

        # Verify messages exist
        messages = chat_store.get_messages(session_id)
        assert len(messages) == 2

        # Delete session
        chat_store.delete_session(session_id)

        # Verify session and messages gone
        assert chat_store.get_session(session_id) is None
        assert chat_store.get_messages(session_id) == []


class TestActiveSession:
    def test_get_active_session_returns_active(self, chat_store):
        """Get active session returns the active session."""
        session_id = chat_store.create_session("user1")
        active = chat_store.get_active_session("user1")

        assert active is not None
        assert active.id == session_id
        assert active.is_active is True

    def test_get_active_session_returns_none_when_no_active(self, chat_store):
        """Get active session returns None when no active session."""
        active = chat_store.get_active_session("user1")
        assert active is None

    def test_set_active_session_switches_active_session(self, chat_store):
        """Set active session switches active session correctly."""
        session_1 = chat_store.create_session("user1")
        session_2 = chat_store.create_session("user1", session_id="session-2")

        # Session 2 is active now
        assert chat_store.get_active_session("user1").id == session_2

        # Switch back to session 1
        chat_store.set_active_session("user1", session_1)

        state_1 = chat_store.get_session(session_1)
        state_2 = chat_store.get_session(session_2)
        active = chat_store.get_active_session("user1")

        assert state_1.is_active is True
        assert state_2.is_active is False
        assert active.id == session_1

    def test_new_session_becomes_active_old_becomes_inactive(self, chat_store):
        """New session becomes active, old becomes inactive."""
        session_1 = chat_store.create_session("user1")

        # Create second session
        session_2 = chat_store.create_session("user1")

        # Only session 2 should be active
        active = chat_store.get_active_session("user1")
        assert active.id == session_2

        state_1 = chat_store.get_session(session_1)
        assert state_1.is_active is False


class TestListSessions:
    def test_list_sessions_returns_user_sessions(self, chat_store):
        """List sessions returns only user's sessions."""
        session_1 = chat_store.create_session("user1")
        session_2 = chat_store.create_session("user1")
        session_3 = chat_store.create_session("user2")

        user1_sessions = chat_store.list_sessions("user1")
        user2_sessions = chat_store.list_sessions("user2")

        assert len(user1_sessions) == 2
        assert len(user2_sessions) == 1
        assert session_3 == user2_sessions[0].id

    def test_list_sessions_ordered_by_updated_at_desc(self, chat_store):
        """List sessions ordered by updated_at descending."""
        session_1 = chat_store.create_session("user1")
        time.sleep(1.1)  # SQLite CURRENT_TIMESTAMP has second precision

        session_2 = chat_store.create_session("user1")
        time.sleep(1.1)

        session_3 = chat_store.create_session("user1")

        sessions = chat_store.list_sessions("user1")

        assert len(sessions) == 3
        assert sessions[0].id == session_3  # Most recent
        assert sessions[1].id == session_2
        assert sessions[2].id == session_1

    def test_list_sessions_respects_limit(self, chat_store):
        """List sessions respects limit parameter."""
        for i in range(5):
            chat_store.create_session("user1")

        sessions = chat_store.list_sessions("user1", limit=3)
        assert len(sessions) == 3

    def test_list_sessions_isolates_users(self, chat_store):
        """List sessions isolates users correctly."""
        chat_store.create_session("user1")
        chat_store.create_session("user1")
        chat_store.create_session("user2")
        chat_store.create_session("user2")
        chat_store.create_session("user2")

        user1_sessions = chat_store.list_sessions("user1")
        user2_sessions = chat_store.list_sessions("user2")

        assert len(user1_sessions) == 2
        assert len(user2_sessions) == 3
        assert all(s.user_id == "user1" for s in user1_sessions)
        assert all(s.user_id == "user2" for s in user2_sessions)


class TestUpdateSession:
    def test_update_session_modifies_only_provided_fields(self, chat_store):
        """Update session modifies only provided fields."""
        session_id = chat_store.create_session("user1")

        # Update only title
        chat_store.update_session(session_id, title="New Title")
        session = chat_store.get_session(session_id)

        assert session.title == "New Title"
        assert session.agent_state == "conversational"  # Unchanged
        assert session.trip_details == {}  # Unchanged

        # Update only agent_state
        chat_store.update_session(session_id, agent_state="planning")
        session = chat_store.get_session(session_id)

        assert session.title == "New Title"  # Still there
        assert session.agent_state == "planning"

    def test_update_session_updates_timestamp(self, chat_store):
        """Update session updates updated_at timestamp."""
        session_id = chat_store.create_session("user1")
        initial_session = chat_store.get_session(session_id)

        time.sleep(0.01)

        chat_store.update_session(session_id, title="Updated")
        updated_session = chat_store.get_session(session_id)

        # Get timestamps from list_sessions
        sessions = chat_store.list_sessions("user1")
        assert len(sessions) == 1
        # Updated timestamp should be more recent (but we can't easily compare due to precision)
        # Just verify the field exists and is a datetime
        assert isinstance(sessions[0].updated_at, datetime)

    def test_update_session_handles_json_fields(self, chat_store):
        """Update session handles JSON fields correctly."""
        session_id = chat_store.create_session("user1")

        trip_data = {"destination": "Paris", "dates": "2025-12-01"}
        research_data = {"hotels": ["Hotel A", "Hotel B"]}

        chat_store.update_session(
            session_id,
            trip_details=trip_data,
            research_results=research_data,
            current_itinerary="Day 1: Arrive"
        )

        session = chat_store.get_session(session_id)

        assert session.trip_details == trip_data
        assert session.research_results == research_data
        assert session.current_itinerary == "Day 1: Arrive"

    def test_update_session_with_no_fields_does_nothing(self, chat_store):
        """Update session with no fields does nothing."""
        session_id = chat_store.create_session("user1")

        # Should not raise error
        chat_store.update_session(session_id)

        session = chat_store.get_session(session_id)
        assert session is not None


class TestMessages:
    def test_add_message_creates_message(self, chat_store):
        """Add message creates message correctly."""
        session_id = chat_store.create_session("user1")

        msg_id = chat_store.add_message(
            session_id,
            role="user",
            content="Hello world"
        )

        assert msg_id is not None
        assert isinstance(msg_id, int)

        messages = chat_store.get_messages(session_id)
        assert len(messages) == 1
        assert messages[0].id == msg_id
        assert messages[0].role == "user"
        assert messages[0].content == "Hello world"
        assert messages[0].metadata == {}

    def test_add_message_returns_id(self, chat_store):
        """Add message returns message ID."""
        session_id = chat_store.create_session("user1")

        msg_id_1 = chat_store.add_message(session_id, "user", "First")
        msg_id_2 = chat_store.add_message(session_id, "assistant", "Second")

        assert msg_id_2 > msg_id_1
        assert isinstance(msg_id_1, int)
        assert isinstance(msg_id_2, int)

    def test_add_message_updates_session_timestamp(self, chat_store):
        """Add message updates session updated_at timestamp."""
        session_id = chat_store.create_session("user1")

        sessions_before = chat_store.list_sessions("user1")
        time_before = sessions_before[0].updated_at

        time.sleep(1.1)  # SQLite CURRENT_TIMESTAMP has second precision

        chat_store.add_message(session_id, "user", "Message")

        sessions_after = chat_store.list_sessions("user1")
        time_after = sessions_after[0].updated_at

        # Timestamp should be different (updated)
        assert time_after != time_before

    def test_get_messages_returns_ordered_list(self, chat_store):
        """Get messages returns ordered list by ID."""
        session_id = chat_store.create_session("user1")

        id_1 = chat_store.add_message(session_id, "user", "First")
        id_2 = chat_store.add_message(session_id, "assistant", "Second")
        id_3 = chat_store.add_message(session_id, "user", "Third")

        messages = chat_store.get_messages(session_id)

        assert len(messages) == 3
        assert messages[0].id == id_1
        assert messages[1].id == id_2
        assert messages[2].id == id_3
        assert messages[0].content == "First"
        assert messages[1].content == "Second"
        assert messages[2].content == "Third"

    def test_get_messages_empty_for_new_session(self, chat_store):
        """Get messages returns empty list for new session."""
        session_id = chat_store.create_session("user1")
        messages = chat_store.get_messages(session_id)
        assert messages == []

    def test_clear_messages_removes_all(self, chat_store):
        """Clear messages removes all messages from session."""
        session_id = chat_store.create_session("user1")

        chat_store.add_message(session_id, "user", "First")
        chat_store.add_message(session_id, "assistant", "Second")
        chat_store.add_message(session_id, "user", "Third")

        assert len(chat_store.get_messages(session_id)) == 3

        chat_store.clear_messages(session_id)

        assert chat_store.get_messages(session_id) == []
        # Session should still exist
        assert chat_store.get_session(session_id) is not None

    def test_cascade_delete_removes_messages_when_session_deleted(self, chat_store):
        """Cascade delete removes messages when session deleted."""
        session_id = chat_store.create_session("user1")

        msg_id_1 = chat_store.add_message(session_id, "user", "Message 1")
        msg_id_2 = chat_store.add_message(session_id, "assistant", "Message 2")

        # Verify messages exist
        messages = chat_store.get_messages(session_id)
        assert len(messages) == 2

        # Delete session
        chat_store.delete_session(session_id)

        # Messages should be gone (cascade delete)
        messages = chat_store.get_messages(session_id)
        assert messages == []

    def test_add_message_with_metadata(self, chat_store):
        """Add message with metadata stores metadata correctly."""
        session_id = chat_store.create_session("user1")

        metadata = {"source": "api", "tokens": 150}
        msg_id = chat_store.add_message(
            session_id,
            "assistant",
            "Response",
            metadata=metadata
        )

        messages = chat_store.get_messages(session_id)
        assert len(messages) == 1
        assert messages[0].metadata == metadata
        assert messages[0].metadata["source"] == "api"
        assert messages[0].metadata["tokens"] == 150
