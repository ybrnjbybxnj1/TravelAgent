import os
import asyncio
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from src.core.orchestrator import Orchestrator
from src.core.events import EventType, Event
from src.core.memory.chat_store import ChatStore


class TelegramBot:
    def __init__(self):
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN environment variable not set")

        self.bot = Bot(token=token)
        self.dp = Dispatcher()
        self.user_contexts = {}
        self.orchestrators = {}
        self.user_sessions = {}
        self.chat_store = ChatStore()
        self._status_messages: dict[int, types.Message] = {}
        self._response_messages: dict[int, types.Message] = {}
        self.setup_handlers()

    def get_orchestrator(self, user_id: str):
        if user_id not in self.orchestrators:
            orchestrator = Orchestrator(ask_callback=self.ask_user_async, chat_store=self.chat_store)
            orchestrator.on(EventType.AGENT_START, self.on_agent_start)
            orchestrator.on(EventType.AGENT_END, self.on_agent_end)
            orchestrator.on(EventType.AGENT_THINKING, self.on_thinking)
            orchestrator.on(EventType.TOOL_CALL, self.on_tool_call)
            orchestrator.on(EventType.TOOL_RESULT, self.on_tool_result)
            self.orchestrators[user_id] = orchestrator

            # Get or create session
            session = self.chat_store.get_active_session(user_id)
            if session:
                self.user_sessions[user_id] = session.id
            else:
                session_id = self.chat_store.create_session(user_id)
                self.user_sessions[user_id] = session_id

        return self.orchestrators[user_id]

    def on_agent_start(self, event: Event):
        print(f"\n{'='*80}")
        print(f"🤖 {event.agent_name} starting")
        print(f"{'='*80}")

        if hasattr(self, '_current_message') and self._current_message:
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

            asyncio.create_task(self._send_status(f"{emoji} {text}"))

    def on_agent_end(self, event: Event):
        print(f"✅ {event.agent_name} complete")

        if hasattr(self, '_current_message') and self._current_message:
            asyncio.create_task(self._delete_status())

    def on_thinking(self, event: Event):
        print(f"💭 [{event.agent_name}] {event.data.get('thought', '')}")

    def on_tool_call(self, event: Event):
        print(f"🔧 Tool: {event.data.get('tool', 'unknown')}")
        print(f"   Input: {event.data.get('input', {})}")

    def on_tool_result(self, event: Event):
        print(f"   ✓ Output: {event.data.get('output', '')[:150]}...")

    async def _send_status(self, text: str):
        """Send or update status message to user"""
        if not hasattr(self, '_current_message') or not self._current_message:
            return

        user_id = self._current_message.from_user.id
        chat_id = self._current_message.chat.id

        await self.bot.send_chat_action(chat_id, "typing")

        if hasattr(self, '_status_messages') and user_id in self._status_messages:
            try:
                await self._status_messages[user_id].edit_text(text)
            except:
                msg = await self._current_message.answer(text)
                self._status_messages[user_id] = msg
        else:
            if not hasattr(self, '_status_messages'):
                self._status_messages = {}
            msg = await self._current_message.answer(text)
            self._status_messages[user_id] = msg

    async def _delete_status(self):
        if not hasattr(self, '_current_message') or not self._current_message:
            return

        user_id = self._current_message.from_user.id

        if hasattr(self, '_status_messages') and user_id in self._status_messages:
            try:
                await self._status_messages[user_id].delete()
            except:
                pass
            del self._status_messages[user_id]

    async def _send_or_edit_response(
        self,
        user_id: int,
        chat_id: int,
        text: str,
        message_obj: types.Message = None,
        force_new: bool = False,
        parse_mode: str | None = None
    ) -> types.Message:
        """Send new message or edit existing response message.

        Args:
            user_id: User ID
            chat_id: Chat ID
            text: Message text
            message_obj: Message object to use for sending (if not provided, uses bot.send_message)
            force_new: If True, always send new message
            parse_mode: Message parse mode (e.g. "Markdown")

        Returns:
            The sent or edited message object
        """
        # Always send new message if forced
        if force_new:
            if message_obj:
                msg = await message_obj.answer(text, parse_mode=parse_mode)
            else:
                msg = await self.bot.send_message(chat_id, text, parse_mode=parse_mode)
            self._response_messages[user_id] = msg
            return msg

        # Try to edit existing message
        if user_id in self._response_messages:
            try:
                await self._response_messages[user_id].edit_text(text, parse_mode=parse_mode)
                return self._response_messages[user_id]
            except Exception as e:
                # Edit failed, send new message
                print(f"Failed to edit message: {e}")
                pass

        # Send new message
        if message_obj:
            msg = await message_obj.answer(text, parse_mode=parse_mode)
        else:
            msg = await self.bot.send_message(chat_id, text, parse_mode=parse_mode)
        self._response_messages[user_id] = msg
        return msg

    async def ask_user_async(self, question: str, _context=None):
        if not hasattr(self, '_current_message') or not self._current_message:
            return "No active conversation"

        message = self._current_message
        user_id = message.from_user.id

        await self._send_or_edit_response(
            user_id,
            message.chat.id,
            question,
            message_obj=message,
            force_new=True
        )
        self.user_contexts[user_id] = {
            'waiting_for_answer': True,
            'answer': None
        }

        timeout = 300
        elapsed = 0
        while self.user_contexts.get(user_id, {}).get('waiting_for_answer') and elapsed < timeout:
            await asyncio.sleep(0.1)
            elapsed += 0.1

        if elapsed >= timeout:
            return "Timeout waiting for response"

        return self.user_contexts[user_id].get('answer', '')

    def setup_handlers(self):
        @self.dp.message(Command("start"))
        async def start_command(message: types.Message):
            await message.answer(
                "👋 Welcome to Trip Planner Bot!\n\n"
                "Tell me about your trip naturally. For example:\n"
                "- I want to plan a 5 day trip from Moscow to London\n"
                "- Help me plan a vacation to Paris next month\n\n"
                "Use /new to start planning a different trip anytime."
            )

        @self.dp.message(Command("sessions"))
        async def sessions_command(message: types.Message):
            user_id = str(message.from_user.id)
            sessions = self.chat_store.list_sessions(user_id, limit=10)
            if not sessions:
                await message.answer("No previous sessions found.")
                return

            text = "📋 Your sessions:\n\n"
            for i, s in enumerate(sessions):
                active = "✅" if s.is_active else ""
                text += f"{i+1}. {s.title or 'Untitled'} {active}\n"
                text += f"   State: {s.agent_state}\n"
                text += f"   /restore_{s.id[:8]}\n\n"
            await message.answer(text)

        @self.dp.message(F.text.startswith("/restore_"))
        async def restore_command(message: types.Message):
            user_id = str(message.from_user.id)
            user_id_int = message.from_user.id
            session_prefix = message.text[9:]  # Remove "/restore_"

            sessions = self.chat_store.list_sessions(user_id, limit=50)
            session = next((s for s in sessions if s.id.startswith(session_prefix)), None)

            if not session:
                await message.answer("Session not found.")
                return

            self.chat_store.set_active_session(user_id, session.id)
            if user_id in self.orchestrators:
                del self.orchestrators[user_id]  # Force reload

            # Clear response messages
            if user_id_int in self._response_messages:
                del self._response_messages[user_id_int]

            self.user_sessions[user_id] = session.id
            await message.answer(f"✅ Restored session: {session.title or 'Untitled'}\nState: {session.agent_state}")

        @self.dp.message(Command("new"))
        async def new_command(message: types.Message):
            user_id = str(message.from_user.id)
            user_id_int = message.from_user.id

            # Create new session
            session_id = self.chat_store.create_session(user_id)
            self.user_sessions[user_id] = session_id

            # Clear orchestrator to force reload
            if user_id in self.orchestrators:
                del self.orchestrators[user_id]

            # Clear response messages
            if user_id_int in self._response_messages:
                del self._response_messages[user_id_int]

            await message.answer("🔄 Starting a new trip planning session. Tell me about your trip!")

        @self.dp.message(F.text)
        async def handle_message(message: types.Message):
            user_id = message.from_user.id
            message_text = message.text

            if self.user_contexts.get(user_id, {}).get('waiting_for_answer'):
                self.user_contexts[user_id]['answer'] = message_text
                self.user_contexts[user_id]['waiting_for_answer'] = False
                return

            self._current_message = message

            try:
                orchestrator = self.get_orchestrator(str(user_id))

                # Store user message in chat store
                session_id = self.user_sessions.get(str(user_id))
                if session_id:
                    self.chat_store.add_message(session_id, "user", message_text)

                result = await orchestrator.send_message(str(user_id), message_text)

                # Store assistant response in chat store
                if session_id and result.get("response"):
                    self.chat_store.add_message(session_id, "assistant", result.get("response"))
                elif session_id and result.get("itinerary"):
                    self.chat_store.add_message(session_id, "assistant", result.get("itinerary"))

                if result.get("status") == "collecting":
                    if result.get("response"):
                        await self._send_or_edit_response(
                            user_id,
                            message.chat.id,
                            result["response"],
                            message_obj=message,
                            force_new=False
                        )

                elif result.get("status") == "researching":
                    await self._send_or_edit_response(
                        user_id,
                        message.chat.id,
                        "🔍 Researching your trip options...",
                        message_obj=message,
                        force_new=False
                    )

                elif result.get("status") == "awaiting_feedback":
                    itinerary = result.get("itinerary", "")
                    if itinerary:
                        chunks = [itinerary[i:i+4000]
                                  for i in range(0, len(itinerary), 4000)]
                        for i, chunk in enumerate(chunks):
                            try:
                                if i == 0:
                                    # Edit last message for first chunk
                                    await self._send_or_edit_response(
                                        user_id,
                                        message.chat.id,
                                        f"✨ Here's your itinerary:\n\n{chunk}",
                                        message_obj=message,
                                        force_new=False,
                                        parse_mode="Markdown"
                                    )
                                else:
                                    # Send new messages for subsequent chunks
                                    await self._send_or_edit_response(
                                        user_id,
                                        message.chat.id,
                                        chunk,
                                        message_obj=message,
                                        force_new=True,
                                        parse_mode="Markdown"
                                    )
                            except Exception as e:
                                print(f"Markdown parse error: {e}")
                                if i == 0:
                                    await self._send_or_edit_response(
                                        user_id,
                                        message.chat.id,
                                        f"✨ Here's your itinerary:\n\n{chunk}",
                                        message_obj=message,
                                        force_new=False
                                    )
                                else:
                                    await self._send_or_edit_response(
                                        user_id,
                                        message.chat.id,
                                        chunk,
                                        message_obj=message,
                                        force_new=True
                                    )

                elif result.get("status") == "complete":
                    await self._send_or_edit_response(
                        user_id,
                        message.chat.id,
                        "✨ Trip planning complete!",
                        message_obj=message,
                        force_new=True
                    )

                elif result.get("status") == "restarted":
                    await self._send_or_edit_response(
                        user_id,
                        message.chat.id,
                        f"🔄 {result.get('response', 'Starting over!')}",
                        message_obj=message,
                        force_new=True
                    )

                elif result.get("status") == "error":
                    await self._send_or_edit_response(
                        user_id,
                        message.chat.id,
                        f"❌ Error: {result.get('error', 'Unknown error')}",
                        message_obj=message,
                        force_new=True
                    )

            except Exception as e:
                print(f"\n{'='*80}")
                print(f"ERROR in Telegram bot handler:")
                print(f"{'='*80}")
                print(f"Exception: {e}")
                import traceback
                traceback.print_exc()
                print(f"{'='*80}\n")
                await self._send_or_edit_response(
                    user_id,
                    message.chat.id,
                    "❌ Error occurred",
                    message_obj=message,
                    force_new=True
                )

            finally:
                self._current_message = None

    async def start(self):
        me = await self.bot.get_me()
        print(f"🤖 Telegram bot starting as @{me.username}")
        try:
            await self.dp.start_polling(self.bot)
        finally:
            await self.bot.session.close()

    def run(self):
        try:
            asyncio.run(self.start())
        except KeyboardInterrupt:
            print("\n🛑 Bot stopped")
