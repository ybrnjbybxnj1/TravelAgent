from typing import Dict, List, Any, Optional
from datetime import datetime
from collections import defaultdict
from src.core.utils.json_utils import safe_json_dumps


class SharedMemory:
    def __init__(self):
        self.blackboard: Dict[str, Any] = {}
        self.agent_outputs: Dict[str, List[Dict]] = defaultdict(list)
        self.conversation_history: List[Dict] = []
        self.current_context: Dict[str, Any] = {}

    def write(self, key: str, value: Any, agent_name: str = "system") -> None:
        self.blackboard[key] = {
            "value": value,
            "updated_by": agent_name,
            "timestamp": datetime.now().isoformat()
        }

    def read(self, key: str) -> Optional[Any]:
        entry = self.blackboard.get(key)
        return entry["value"] if entry else None

    def read_with_metadata(self, key: str) -> Optional[Dict]:
        return self.blackboard.get(key)

    def delete(self, key: str) -> None:
        if key in self.blackboard:
            del self.blackboard[key]

    def get_all_keys(self) -> List[str]:
        return list(self.blackboard.keys())

    def add_agent_output(self, agent_name: str, output: Dict) -> None:
        output["timestamp"] = datetime.now().isoformat()
        self.agent_outputs[agent_name].append(output)

    def get_agent_outputs(self, agent_name: str) -> List[Dict]:
        return self.agent_outputs.get(agent_name, [])

    def get_all_agent_outputs(self) -> Dict[str, List[Dict]]:
        return dict(self.agent_outputs)

    def add_message(self, role: str, content: str, metadata: Optional[Dict] = None) -> None:
        message = {
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "metadata": metadata or {}
        }
        self.conversation_history.append(message)

    def get_conversation_history(self, limit: Optional[int] = None) -> List[Dict]:
        if limit:
            return self.conversation_history[-limit:]
        return self.conversation_history

    def update_context(self, updates: Dict[str, Any]) -> None:
        self.current_context.update(updates)

    def get_context(self) -> Dict[str, Any]:
        return self.current_context.copy()

    def clear_context(self) -> None:
        self.current_context = {}

    def get_state_snapshot(self) -> Dict[str, Any]:
        return {
            "blackboard": self.blackboard.copy(),
            "agent_outputs": dict(self.agent_outputs),
            "conversation_history": self.conversation_history.copy(),
            "current_context": self.current_context.copy(),
            "timestamp": datetime.now().isoformat()
        }

    def export_to_json(self) -> str:
        return safe_json_dumps(self.get_state_snapshot(), indent=2)

    def clear_all(self) -> None:
        self.blackboard = {}
        self.agent_outputs = defaultdict(list)
        self.conversation_history = []
        self.current_context = {}
