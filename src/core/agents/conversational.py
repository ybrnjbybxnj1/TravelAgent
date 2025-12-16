from typing import Dict, Any, Callable, Optional
from langgraph.prebuilt import create_react_agent
from src.core.agents.base import BaseAgent
from src.core.tools.memory_tool import MemoryTool
from src.core.tools.orchestration_tools import get_orchestration_tools
from src.core.exceptions import SuspendExecution


class ConversationalAgent(BaseAgent):
    def __init__(self, chat_store, user_id: str, ask_callback: Optional[Callable] = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.chat_store = chat_store
        self.user_id = user_id
        self.memory_tool = MemoryTool(chat_store, user_id)
        self.ask_callback = ask_callback
        self.agent = self._create_agent()

    def _create_agent(self):
        tools = self.memory_tool.get_tools() + get_orchestration_tools(self.ask_callback)
        agent = create_react_agent(
            self.llm,
            tools,
            prompt=self.get_system_prompt()
        )
        return agent

    def get_system_prompt(self) -> str:
        from datetime import date
        today = date.today().isoformat()

        return f"""You collect trip details. Today: {today}

REQUIRED: origin_city, origin_country, destination_city, destination_country, start_date, end_date, travelers
OPTIONAL: budget, currency, flight_class, hotel_rating, interests

Before calling ANY tool, you MUST first explain your reasoning in a text response.

WORKFLOW:
1. THINK: Analyze user message and current_details - what's missing?
2. Extract info (Moscow→Russia, Paris→France, London→UK)
3. Missing required? → ask_user for ONE field
4. All required? → get_user_preference for saved preferences
5. After preferences, ask_user ONCE: "I have required details. Specify optional preferences (budget, flight class, hotel rating, interests), or proceed?"
6. Ready? → proceed with: next_agent='research', data={{'origin_city': '...', ...all fields}}

CRITICAL:
- Before EVERY tool call, first write your reasoning
- Check get_user_preference BEFORE asking optionals
- proceed requires BOTH next_agent AND data (all collected fields)
- NEVER guess travelers
- ONE tool per turn"""

    async def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        message = input_data.get("message", "")
        current_details = input_data.get("current_details", {})
        conversation_history = input_data.get("conversation_history", [])

        context = f"""User message: {message}
Current trip details: {current_details}
Analyze this message and decide what to do next."""

        try:
            messages = list(conversation_history) if conversation_history else []
            messages.append(("user", context))

            while True:
                result = await self.agent.ainvoke({"messages": messages})
                messages = result.get("messages", [])

                if not messages:
                    break

                last = messages[-1]

                if hasattr(last, 'type') and last.type == 'tool':
                    import json
                    try:
                        tool_result = json.loads(last.content) if isinstance(last.content, str) else last.content
                        if isinstance(tool_result, dict) and tool_result.get("action") == "proceed":
                            return {
                                "agent": self.name,
                                "status": "proceed",
                                "next_agent": tool_result.get("next_agent"),
                                "data": tool_result.get("data"),
                                "messages": messages
                            }
                    except:
                        pass
                    break

                if hasattr(last, 'type') and last.type == 'ai':
                    if hasattr(last, 'tool_calls') and last.tool_calls:
                        break
                    messages.append(("user", "You must call either ask_user or proceed tool. Do not respond with text."))
                else:
                    break

            return {
                "agent": self.name,
                "status": "thinking",
                "response": "",
                "messages": messages
            }

        except SuspendExecution as e:
            e.messages = messages
            raise
        except Exception as e:
            import traceback
            print(f"\n---")
            print(f"ERROR in {self.name}:")
            print(f"---")
            print(f"Exception: {e}")
            traceback.print_exc()
            print(f"---\n")
            return {
                "agent": self.name,
                "status": "error",
                "error": str(e),
                "response": "I'm having trouble processing that. Could you rephrase?"
            }
