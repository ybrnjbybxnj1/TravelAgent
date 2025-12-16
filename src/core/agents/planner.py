from typing import Dict, Any, Callable, Optional
from langchain_core.prompts import ChatPromptTemplate
from langgraph.prebuilt import create_react_agent
from src.core.agents.base import BaseAgent
from src.core.utils.json_utils import safe_json_dumps
from src.core.tools.memory_tool import MemoryTool
from src.core.tools.orchestration_tools import get_orchestration_tools
from src.core.exceptions import SuspendExecution


class PlannerAgent(BaseAgent):
    def __init__(
        self,
        chat_store,
        user_id: str,
        ask_callback: Optional[Callable] = None,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.chat_store = chat_store
        self.user_id = user_id
        self.memory_tool = MemoryTool(chat_store, user_id)
        self.ask_callback = ask_callback
        self.agent = self._create_agent()

    def _create_agent(self):
        tools = self.memory_tool.get_tools() + get_orchestration_tools(
            self.ask_callback
        )
        agent = create_react_agent(self.llm, tools, prompt=self.get_system_prompt())
        return agent

    def get_system_prompt(self) -> str:
        return """You are a travel itinerary planner.

YOUR WORKFLOW:
1. First, check if user wants to start over (phrases like "new trip", "start over", "different trip", etc.)
   - If so, call proceed with next_agent='restart' and data={}
2. Otherwise, create itinerary:
   - Check get_user_preference for saved preferences
   - Analyze research data
   - Create detailed itinerary with:
     * Flight selections (check flight_class preference)
     * Hotel recommendations (check hotel_rating preference)
     * Day-by-day activities (check interests preference)
     * Budget breakdown
     * Weather considerations

After using tools, provide your final itinerary as a complete formatted text response.

FORMATTING REQUIREMENTS:
- Use Markdown syntax for beautiful formatting
- Use **bold** for headings and important info
- Use bullet points (-, *) for lists
- Use line breaks for readability
- Structure: Overview → Flights → Hotels → Day-by-Day Plan → Budget → Tips

CRITICAL:
- Detect restart requests and call proceed with next_agent='restart'
- Check saved preferences BEFORE planning
- Provide complete day-by-day itinerary
- Consider travel time, weather, budget
- Final response should be the full itinerary in Markdown, not reasoning"""

    async def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        trip_request = input_data.get("trip_request", {})
        research_data = input_data.get("research_data", {})
        user_feedback = input_data.get("user_feedback", "")
        conversation_history = input_data.get("conversation_history", [])

        feedback_instruction = ""
        if user_feedback:
            feedback_instruction = f"\n\nUser Feedback from previous iteration: {user_feedback}\n\nIMPORTANT: Revise the itinerary to address this feedback."

        query = f"""Create a detailed travel itinerary based on the following information:

Trip Request: {safe_json_dumps(trip_request, indent=2)}

Research Data: {safe_json_dumps(research_data, indent=2)}

{feedback_instruction}

IMPORTANT: Before creating the itinerary:
1. Check for saved user preferences (flight_class, hotel_rating, interests, etc.)
2. Use these preferences to personalize recommendations
3. If user has specific preferences (e.g., "always flies business"), honor them

Provide a comprehensive itinerary including:
1. Flight selections with reasoning (check flight_class preference!)
2. Hotel recommendations with justification (check hotel_rating preference!)
3. Day-by-day activity schedule (check interests preference!)
4. Budget breakdown
5. Weather considerations
6. Travel tips specific to this destination

Format the response as a structured plan."""

        try:
            messages = list(conversation_history) if conversation_history else []
            messages.append(("user", query))

            while True:
                result = await self.agent.ainvoke({"messages": messages})
                messages = result.get("messages", [])

                if not messages:
                    break

                last = messages[-1]

                # Check if proceed tool was called
                if hasattr(last, "type") and last.type == "tool":
                    import json

                    try:
                        tool_result = (
                            json.loads(last.content)
                            if isinstance(last.content, str)
                            else last.content
                        )
                        if (
                            isinstance(tool_result, dict)
                            and tool_result.get("action") == "proceed"
                        ):
                            return {
                                "agent": self.name,
                                "status": "proceed",
                                "next_agent": tool_result.get("next_agent"),
                                "data": tool_result.get("data"),
                                "messages": messages,
                            }
                    except:
                        pass
                    break

                if hasattr(last, "type") and last.type == "ai":
                    if hasattr(last, "tool_calls") and last.tool_calls:
                        messages.append(
                            (
                                "user",
                                "Provide the final itinerary as text response without calling any tools.",
                            )
                        )
                    else:
                        content = last.content if hasattr(last, "content") else ""
                        if len(content) > 200:
                            break
                        else:
                            messages.append(
                                ("user", "Provide the complete detailed itinerary.")
                            )
                else:
                    break

            last = messages[-1] if messages else None
            itinerary = last.content if last and hasattr(last, "content") else ""

            output = {
                "agent": self.name,
                "status": "success",
                "itinerary": itinerary,
                "trip_request": trip_request,
                "messages": messages,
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
            output = {"agent": self.name, "status": "error", "error": str(e)}

        self.log_output(output)
        return output
