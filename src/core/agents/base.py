from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from src.core.memory.shared import SharedMemory


class BaseAgent(ABC):
    def __init__(
        self,
        name: str,
        shared_memory: SharedMemory,
        llm: Optional[ChatOpenAI] = None,
        temperature: float = 0.7,
    ):
        self.name = name
        self.shared_memory = shared_memory
        self.llm = llm or ChatOpenAI(model="gpt-4", temperature=temperature)

    @abstractmethod
    def get_system_prompt(self) -> str:
        pass

    @abstractmethod
    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        pass

    def log_output(self, output: Dict[str, Any]) -> None:
        self.shared_memory.add_agent_output(self.name, output)

    def add_message(
        self, role: str, content: str, metadata: Optional[Dict] = None
    ) -> None:
        self.shared_memory.add_message(role, content, metadata)
