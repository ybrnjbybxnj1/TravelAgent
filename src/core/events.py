from typing import Callable, Dict, Any, List
from enum import Enum
from dataclasses import dataclass
from datetime import datetime


class EventType(Enum):
    AGENT_START = "agent_start"
    AGENT_END = "agent_end"
    AGENT_THINKING = "agent_thinking"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    USER_MESSAGE = "user_message"
    ASSISTANT_MESSAGE = "assistant_message"
    ERROR = "error"
    STATE_CHANGE = "state_change"


@dataclass
class Event:
    type: EventType
    agent_name: str
    data: Dict[str, Any]
    timestamp: datetime = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


class EventEmitter:
    def __init__(self):
        self.listeners: Dict[EventType, List[Callable]] = {}

    def on(self, event_type: EventType, callback: Callable[[Event], None]):
        if event_type not in self.listeners:
            self.listeners[event_type] = []
        self.listeners[event_type].append(callback)

    def emit(self, event: Event):
        if event.type in self.listeners:
            for callback in self.listeners[event.type]:
                try:
                    callback(event)
                except Exception as e:
                    print(f"Error in event listener: {e}")

    def emit_event(self, event_type: EventType, agent_name: str, data: Dict[str, Any]):
        event = Event(type=event_type, agent_name=agent_name, data=data)
        self.emit(event)
