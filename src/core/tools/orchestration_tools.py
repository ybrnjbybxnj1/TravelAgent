from typing import Type, Optional, Callable, Any
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field
from src.core.exceptions import SuspendExecution


class AskUserInput(BaseModel):
    question: str = Field(description="The question to ask the user")
    context: Optional[str] = Field(
        default=None, description="Additional context about why you're asking"
    )


class ProceedInput(BaseModel):
    next_agent: str = Field(
        description="Which agent to proceed to: 'research', 'planner', or 'complete'"
    )
    data: dict = Field(description="Data to pass to the next agent")


class AskUserTool(BaseTool):
    name: str = "ask_user"
    description: str = """Ask the user a question and wait for their response. Use this when you need information from the user.
    This will suspend execution and return control to the user interface."""
    args_schema: Type[BaseModel] = AskUserInput
    ask_callback: Optional[Callable[[str, Optional[str]], Any]] = None

    def _run(self, question: str, context: Optional[str] = None, **kwargs):
        if self.ask_callback:
            return self.ask_callback(question, context)
        return "No callback configured"

    async def _arun(self, question: str, context: Optional[str] = None, **kwargs):
        if self.ask_callback:
            return await self.ask_callback(question, context)
        return "No callback configured"


class ProceedTool(BaseTool):
    name: str = "proceed"
    description: str = """Proceed to the next stage of trip planning.
    Use this when you have all the information you need and are ready to move forward.

    Options for next_agent:
    - 'research': Start researching trip options (after gathering trip details)
    - 'planner': Create itinerary (after research is complete)
    - 'complete': Finalize the trip (after user approves itinerary)
    - 'restart': Start a new trip planning session (when user wants to plan a different trip)
    """
    args_schema: Type[BaseModel] = ProceedInput
    return_direct: bool = True

    def _run(self, next_agent: str, data: dict):
        return {"action": "proceed", "next_agent": next_agent, "data": data}


def get_orchestration_tools(ask_callback: Optional[Callable] = None):
    """
    Get orchestration tools with optional callback for ask_user.

    Args:
        ask_callback: Function called when ask_user is invoked.
                     Should raise SuspendExecution exception or return user's answer.
    """
    return [AskUserTool(ask_callback=ask_callback), ProceedTool()]
