from typing import Dict, Any, Callable
from langchain_openai import ChatOpenAI
from src.core.events import EventEmitter, EventType, Event
from src.core.memory.shared import SharedMemory
from src.core.memory.chat_store import ChatStore, SessionState
from src.core.agents.research import ResearchAgent
from src.core.agents.planner import PlannerAgent
from src.core.agents.conversational import ConversationalAgent
from src.core.exceptions import SuspendExecution
from enum import Enum


class AgentState(Enum):
    CONVERSATIONAL = "conversational"
    RESEARCH = "research"
    PLANNER = "planner"
    COMPLETE = "complete"


class Orchestrator:
    def __init__(
        self,
        model: str = "gpt-4",
        temperature: float = 0.7,
        ask_callback: Callable = None,
        chat_store: ChatStore | None = None
    ):
        self.events = EventEmitter()
        self.shared_memory = SharedMemory()
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.ask_callback = ask_callback
        self.chat_store = chat_store
        self._session_id: str | None = None

        self.state = AgentState.CONVERSATIONAL
        self.trip_details = {}
        self.research_results = {}
        self.current_itinerary = None
        self.user_id = None

        self.conversational_agent = None
        self.research_agent = None
        self.planner_agent = None

        self.conversational_history = []
        self.research_history = []
        self.planner_history = []

    def on(self, event_type: EventType, callback: Callable[[Event], None]):
        self.events.on(event_type, callback)

    def emit(self, event_type: EventType, agent_name: str, data: Dict[str, Any]):
        self.events.emit_event(event_type, agent_name, data)

    def bind_session(self, session_id: str) -> bool:
        """Bind to existing session and restore state. Returns True if session exists."""
        if not self.chat_store:
            return False

        session_state = self.chat_store.get_session(session_id)
        if not session_state:
            return False

        self._session_id = session_id
        self.state = AgentState(session_state.agent_state)
        self.trip_details = session_state.trip_details
        self.research_results = session_state.research_results
        self.current_itinerary = session_state.current_itinerary

        return True

    def _persist_state(self) -> None:
        """Persist current session state to chat store."""
        if not self.chat_store or not self._session_id:
            return

        self.chat_store.update_session(
            session_id=self._session_id,
            agent_state=self.state.value,
            trip_details=self.trip_details,
            research_results=self.research_results,
            current_itinerary=self.current_itinerary
        )

    def reset_session(self):
        """Reset the planning session to start fresh"""
        self.state = AgentState.CONVERSATIONAL
        self.trip_details = {}
        self.research_results = {}
        self.current_itinerary = None
        self.conversational_history = []
        self.research_history = []
        self.planner_history = []

        if self.chat_store and self._session_id:
            self.chat_store.clear_messages(self._session_id)
            self._persist_state()

    async def send_message(
        self,
        user_id: str,
        message: str,
        session_id: str | None = None
    ) -> Dict[str, Any]:
        if not self.user_id:
            self.user_id = user_id
            self.conversational_agent = ConversationalAgent(
                chat_store=self.chat_store,
                user_id=user_id,
                ask_callback=self.ask_callback,
                name="ConversationalAgent",
                shared_memory=self.shared_memory,
                llm=self.llm
            )
            self.research_agent = ResearchAgent(
                chat_store=self.chat_store,
                user_id=user_id,
                ask_callback=self.ask_callback,
                name="ResearchAgent",
                shared_memory=self.shared_memory,
                llm=self.llm
            )
            self.planner_agent = PlannerAgent(
                chat_store=self.chat_store,
                user_id=user_id,
                ask_callback=self.ask_callback,
                name="PlannerAgent",
                shared_memory=self.shared_memory,
                llm=self.llm
            )

        # Bind to session if provided
        if session_id:
            self._session_id = session_id

        # Persist user message
        if self.chat_store and self._session_id:
            self.chat_store.add_message(self._session_id, "user", message)

        self.emit(EventType.USER_MESSAGE, "System", {"message": message})

        try:
            # Route to appropriate agent
            if self.state == AgentState.CONVERSATIONAL:
                result = await self.run_conversational(message)
            elif self.state == AgentState.RESEARCH:
                result = await self.run_research(message)
            elif self.state == AgentState.PLANNER:
                result = await self.run_planner(message)
            else:
                result = {"status": "error", "message": "Invalid state"}

            # Persist assistant response
            if self.chat_store and self._session_id:
                response_content = result.get("response") or result.get("itinerary", "")
                if response_content:
                    self.chat_store.add_message(self._session_id, "assistant", response_content)

            # Persist state changes
            self._persist_state()

            return result
        except SuspendExecution as e:
            # Persist the question before re-raising
            if self.chat_store and self._session_id:
                self.chat_store.add_message(self._session_id, "assistant", e.question)
            self._persist_state()
            raise

    async def run_conversational(self, message: str) -> Dict[str, Any]:
        self.emit(EventType.AGENT_START,
                  "ConversationalAgent", {"message": message})

        try:
            result = await self.conversational_agent.process({
                "message": message,
                "current_details": self.trip_details,
                "conversation_history": self.conversational_history
            })
        except SuspendExecution as e:
            if e.messages:
                self.conversational_history = e.messages
            raise

        if result.get("messages"):
            self.conversational_history = result.get("messages")

        self.emit_reasoning_traces(
            "ConversationalAgent", result.get("messages", []))

        self.emit(EventType.AGENT_END, "ConversationalAgent",
                  {"status": result.get("status")})

        if result.get("data"):
            self.trip_details.update(result.get("data"))

        if result.get("status") == "proceed":
            next_agent = result.get("next_agent")
            if next_agent == "research":
                self.state = AgentState.RESEARCH
                return await self.run_research("")
            elif next_agent == "complete":
                self.state = AgentState.COMPLETE
                return {"status": "complete"}
        else:
            return {
                "status": "collecting",
                "response": result.get("response", "")
            }

    async def run_research(self, message: str) -> Dict[str, Any]:
        if message:
            self.emit(EventType.USER_MESSAGE,
                      "ResearchAgent", {"message": message})

        self.emit(EventType.AGENT_START, "ResearchAgent",
                  {"trip_details": self.trip_details})

        result = await self.research_agent.process({
            "trip_details": self.trip_details,
            "message": message,
            "conversation_history": self.research_history
        })

        if result.get("messages"):
            self.research_history = result.get("messages")

        self.emit_reasoning_traces(
            "ResearchAgent",
            result.get("messages", [])
        )

        self.emit(EventType.AGENT_END, "ResearchAgent",
                  {"status": result.get("status")})

        if result.get("data"):
            self.research_results.update(result.get("data"))

        if result.get("status") == "error":
            return {
                "status": "error",
                "error": result.get("error", "Research failed")
            }

        if result.get("status") == "proceed":
            next_agent = result.get("next_agent")
            if next_agent == "planner":
                self.state = AgentState.PLANNER
                return await self.run_planner("")

        return {
            "status": "researching",
            "response": result.get("response", "Researching...")
        }

    async def run_planner(self, message: str) -> Dict[str, Any]:
        self.emit(EventType.AGENT_START, "PlannerAgent", {
            "trip_details": self.trip_details,
            "research": self.research_results
        })

        result = await self.planner_agent.process({
            "trip_request": self.trip_details,
            "research_data": self.research_results,
            "user_feedback": message,
            "conversation_history": self.planner_history
        })

        if result.get("messages"):
            self.planner_history = result.get("messages")

        self.emit_reasoning_traces(
            "PlannerAgent",
            result.get("messages", [])
        )

        self.emit(
            EventType.AGENT_END, "PlannerAgent",
            {"status": result.get("status")}
        )

        # Check if planner wants to restart
        if result.get("status") == "proceed":
            next_agent = result.get("next_agent")
            if next_agent == "restart":
                self.reset_session()
                return {
                    "status": "restarted",
                    "response": "Starting a new trip planning session. Tell me about your trip!"
                }

        self.current_itinerary = result.get("itinerary", "")

        return {
            "status": "awaiting_feedback",
            "itinerary": self.current_itinerary
        }

    def emit_reasoning_traces(self, agent_name: str, messages: list):
        for msg in messages:
            if hasattr(msg, 'type') and msg.type == 'ai':
                if hasattr(msg, 'content') and msg.content:
                    self.emit(EventType.AGENT_THINKING, agent_name, {
                        "thought": msg.content
                    })

            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                for tool_call in msg.tool_calls:
                    self.emit(EventType.TOOL_CALL, agent_name, {
                        "tool": tool_call.get('name', 'unknown'),
                        "input": tool_call.get('args', {})
                    })

            if hasattr(msg, 'type') and msg.type == 'tool':
                tool_name = msg.name if hasattr(msg, 'name') else 'unknown'
                self.emit(EventType.TOOL_RESULT, agent_name, {
                    "tool": tool_name,
                    "output": str(msg.content)[:200]
                })
