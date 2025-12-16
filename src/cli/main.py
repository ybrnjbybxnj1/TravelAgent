import asyncio
from src.core.orchestrator import Orchestrator
from src.core.events import EventType, Event
from src.core.memory.chat_store import ChatStore


class TripPlannerCLI:
    def __init__(self):
        self.chat_store = ChatStore()
        self.system = Orchestrator(ask_callback=self.ask_user, chat_store=self.chat_store)
        self.user_id = "cli_user"

        # Get or create session
        session = self.chat_store.get_active_session(self.user_id)
        if session:
            self.session_id = session.id
            self.system.bind_session(session.id)
        else:
            self.session_id = self.chat_store.create_session(self.user_id)

        self.setup_logging()

    async def ask_user(self, question: str, _context: str = None):
        print(f"\nAssistant: {question}\n")
        return await asyncio.to_thread(input, "You: ")

    def setup_logging(self):
        self.system.on(EventType.AGENT_START, self.on_agent_start)
        self.system.on(EventType.AGENT_END, self.on_agent_end)
        self.system.on(EventType.AGENT_THINKING, self.on_thinking)
        self.system.on(EventType.TOOL_CALL, self.on_tool_call)
        self.system.on(EventType.TOOL_RESULT, self.on_tool_result)
        self.system.on(EventType.ERROR, self.on_error)

    def on_agent_start(self, event: Event):
        print(f"\n{'='*80}")
        agent_emoji = {
            "ConversationalAgent": "🤔",
            "ResearchAgent": "🔍",
            "PlannerAgent": "📝"
        }
        emoji = agent_emoji.get(event.agent_name, "🤖")
        status_text = {
            "ConversationalAgent": "Thinking about your trip...",
            "ResearchAgent": "Researching options...",
            "PlannerAgent": "Creating your itinerary..."
        }
        text = status_text.get(event.agent_name, "Processing...")
        print(f"{emoji} {event.agent_name}: {text}")
        print(f"{'='*80}")

    def on_agent_end(self, event: Event):
        print(f"✅ {event.agent_name} complete")

    def on_thinking(self, event: Event):
        print(f"💭 [{event.agent_name}] {event.data.get('thought', '')}")

    def on_tool_call(self, event: Event):
        print(f"🔧 Tool: {event.data.get('tool', 'unknown')}")
        print(f"   Input: {event.data.get('input', {})}")

    def on_tool_result(self, event: Event):
        print(f"   ✓ Output: {event.data.get('output', '')[:150]}...")

    def on_error(self, event: Event):
        print(f"❌ Error: {event.data.get('error', 'Unknown error')}")

    async def run(self):
        print("\n" + "="*80)
        print("                    TRIP PLANNER")
        print("="*80)
        print("\nTell me about your trip naturally!")
        print("Type 'quit' to exit, 'new' to start over")
        print("Type 'sessions' to list sessions, 'restore <n>' to restore\n")
        print("-"*80 + "\n")

        while True:
            user_input = input("You: ").strip()

            if user_input.lower() in ['quit', 'exit', 'q']:
                print("\nGoodbye!")
                break

            if user_input.lower() == 'sessions':
                sessions = self.chat_store.list_sessions(self.user_id, limit=10)
                if not sessions:
                    print("\nNo previous sessions found.\n")
                    continue

                print("\n📋 Your sessions:\n")
                for i, s in enumerate(sessions):
                    active = " (active)" if s.is_active else ""
                    print(f"  {i+1}. {s.title or 'Untitled'}{active}")
                    print(f"     State: {s.agent_state}")
                    print(f"     ID: {s.id[:8]}...")
                print("\nUse 'restore <number>' to restore a session.\n")
                continue

            if user_input.lower().startswith('restore '):
                try:
                    idx = int(user_input.split()[1]) - 1
                    sessions = self.chat_store.list_sessions(self.user_id, limit=10)
                    if 0 <= idx < len(sessions):
                        session = sessions[idx]
                        self.chat_store.set_active_session(self.user_id, session.id)
                        self.session_id = session.id
                        self.system = Orchestrator(ask_callback=self.ask_user, chat_store=self.chat_store)
                        self.system.bind_session(session.id)
                        self.setup_logging()
                        print(f"\n✅ Restored session: {session.title or 'Untitled'}")
                        print(f"   State: {session.agent_state}\n")
                    else:
                        print("\n❌ Invalid session number.\n")
                except (ValueError, IndexError):
                    print("\n❌ Usage: restore <number>\n")
                continue

            if user_input.lower() == 'new':
                self.session_id = self.chat_store.create_session(self.user_id)
                self.system = Orchestrator(ask_callback=self.ask_user, chat_store=self.chat_store)
                self.system.bind_session(self.session_id)
                self.setup_logging()
                print("\n🔄 Starting a new trip planning session. Tell me about your trip!\n")
                continue

            if not user_input:
                continue

            try:
                result = await self.system.send_message(self.user_id, user_input, session_id=self.session_id)

                if result.get("status") == "collecting":
                    if result.get("response"):
                        print(f"\nAssistant: {result['response']}\n")

                elif result.get("status") == "researching":
                    print(f"\n🔍 {result.get('response', 'Researching your trip options...')}\n")

                elif result.get("status") == "awaiting_feedback":
                    itinerary = result.get("itinerary", "")
                    if itinerary:
                        print(f"\n{'='*80}")
                        print("✨ Here's your itinerary:")
                        print(f"{'='*80}\n")
                        print(itinerary)
                        print(f"\n{'='*80}\n")

                elif result.get("status") == "complete":
                    print("\n✨ Trip planning complete!\n")

                elif result.get("status") == "restarted":
                    print(f"\n🔄 {result.get('response', 'Starting over!')}\n")

                elif result.get("status") == "error":
                    print(f"\n❌ Error: {result.get('error', 'Unknown error')}\n")

            except Exception as e:
                print(f"\n❌ Error: {e}\n")


def main():
    cli = TripPlannerCLI()
    asyncio.run(cli.run())


if __name__ == "__main__":
    main()
