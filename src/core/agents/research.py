from typing import Dict, Any, Callable, Optional
from langgraph.prebuilt import create_react_agent
from src.core.agents.base import BaseAgent
from src.core.tools.travel_tools import get_all_tools
from src.core.tools.memory_tool import MemoryTool
from src.core.tools.orchestration_tools import get_orchestration_tools
from src.core.exceptions import SuspendExecution


class ResearchAgent(BaseAgent):
    def __init__(self, chat_store, user_id: str, ask_callback: Optional[Callable] = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.chat_store = chat_store
        self.user_id = user_id
        self.memory_tool = MemoryTool(chat_store, user_id)
        self.ask_callback = ask_callback

        self.tools = get_all_tools() + self.memory_tool.get_tools() + \
            get_orchestration_tools(self.ask_callback)
        self.agent = self._create_agent()

    def get_system_prompt(self) -> str:
        return """You are a travel research specialist.

Before calling ANY tool, you MUST first explain your reasoning in a text response.

YOUR WORKFLOW:
1. THINK: What research is needed? Explain your plan.
2. Use tools to search:
   - Flights between origin and destination
   - Hotels at destination
   - Weather forecast
   - Points of interest
   - Exchange rates
3. Need clarification? → ask_user
4. Research complete? → proceed with next_agent='planner', data={{all research results}}

CRITICAL:
- Before EVERY tool call, write your reasoning first
- proceed requires BOTH next_agent='planner' AND data with research results
- Be thorough"""

    def _create_agent(self):
        agent = create_react_agent(
            self.llm,
            self.tools,
            prompt=self.get_system_prompt()
        )
        return agent

    async def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        trip_details = input_data.get("trip_details", {})
        conversation_history = input_data.get("conversation_history", [])

        context = f"""Trip Details: {trip_details}

Research the following for this trip:
1. Flights from {trip_details.get('origin_city')} to {trip_details.get('destination_city')}
2. Hotels in {trip_details.get('destination_city')}
3. Weather forecast
4. Points of interest

Then proceed to the planner."""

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
                    messages.append(("user", "You must use a tool. Call proceed when done with next_agent='planner' and data with all research results."))
                else:
                    break

            return {
                "agent": self.name,
                "status": "researching",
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
                "error": str(e)
            }
