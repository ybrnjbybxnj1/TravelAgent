# Architecture deep dive

## System design

### Orchestrator pattern

The orchestrator is the central coordinator implementing a state machine that controls agent transitions and manages system state.

**File** is `src/core/orchestrator.py`

**Responsibilities**
- State machine management (CONVERSATIONAL → RESEARCH → PLANNER → COMPLETE)
- Agent lifecycle (initialization, invocation, cleanup)
- Session persistence (SQLite via ChatStore)
- Event emission for observability
- Error handling and recovery

**State machine**

```
┌─────────────────┐
│  CONVERSATIONAL │
│  - Collect trip │
│    details      │
└────────┬────────┘
         │ proceed(next_agent='research')
         v
┌─────────────────┐
│    RESEARCH     │
│  - Search APIs  │
│  - Gather data  │
└────────┬────────┘
         │ proceed(next_agent='planner')
         v
┌─────────────────┐
│    PLANNER      │
│  - Create plan  │
│  - Format output│
└────────┬────────┘
         │ User: "looks good" / "start new trip"
         v
┌─────────────────┐
│    COMPLETE     │
│  or             │
│  → restart      │
└─────────────────┘
```

**Key methods**

```python
async def send_message(user_id: str, message: str, session_id: str | None):
    # Routes to appropriate agent based on current state
    if self.state == AgentState.CONVERSATIONAL:
        result = await self.run_conversational(message)
    elif self.state == AgentState.RESEARCH:
        result = await self.run_research(message)
    elif self.state == AgentState.PLANNER:
        result = await self.run_planner(message)
```

**State persistence**

```python
def _persist_state(self):
    # Saves to SQLite via ChatStore
    self.chat_store.update_session(
        session_id=self._session_id,
        agent_state=self.state.value,
        trip_details=self.trip_details,
        research_results=self.research_results,
        current_itinerary=self.current_itinerary
    )
```

**Session restoration**

```python
def bind_session(self, session_id: str) -> bool:
    # Restores state from previous session
    session_state = self.chat_store.get_session(session_id)
    if not session_state:
        return False

    self.state = AgentState(session_state.agent_state)
    self.trip_details = session_state.trip_details
    self.research_results = session_state.research_results
    return True
```

### Agent base class

**File** is `src/core/agents/base.py`

All agents inherit from `BaseAgent`:

```python
class BaseAgent(ABC):
    def __init__(self, name: str, shared_memory: SharedMemory, llm: ChatOpenAI):
        self.name = name
        self.shared_memory = shared_memory
        self.llm = llm

    @abstractmethod
    def get_system_prompt(self) -> str:
        # Agent-specific prompt
        pass

    @abstractmethod
    async def process(self, input_data: Dict) -> Dict:
        # Main processing loop
        pass
```

**Design principles**
- Single Responsibility: Each agent has one clear job
- Dependency Injection: LLM and memory injected via constructor
- Shared State: Access to shared memory for inter-agent communication

### Data flow

**Request processing**

```
1. User Message
   ↓
2. Orchestrator.send_message()
   ↓
3. Route to current agent
   │
   ├─→ ConversationalAgent.process()
   │   - Extract trip details
   │   - Check memory for preferences
   │   - Ask clarifying questions
   │   - Call proceed() when ready
   │   ↓
   │   Return: {status: "proceed", next_agent: "research", data: {...}}
   │
   ├─→ ResearchAgent.process()
   │   - Invoke API tools (flights, hotels, weather, exchange)
   │   - Store results
   │   - Call proceed() when complete
   │   ↓
   │   Return: {status: "proceed", next_agent: "planner", data: {...}}
   │
   └─→ PlannerAgent.process()
       - Synthesize research
       - Check user preferences from memory
       - Generate itinerary
       ↓
       Return: {status: "success", itinerary: "..."}
```

**State transitions**

```python
# ConversationalAgent signals completion
if result.get("status") == "proceed":
    next_agent = result.get("next_agent")
    if next_agent == "research":
        self.state = AgentState.RESEARCH
        return await self.run_research("")
```

### Event system

**File** is `src/core/events.py`

Provides observability into agent behavior:

```python
class EventType(Enum):
    USER_MESSAGE = "user_message"
    AGENT_START = "agent_start"
    AGENT_END = "agent_end"
    AGENT_THINKING = "agent_thinking"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    ERROR = "error"
```

**Usage**

```python
# Orchestrator emits events
self.emit(EventType.AGENT_START, "ResearchAgent", {"trip_details": ...})
self.emit(EventType.TOOL_CALL, "ResearchAgent", {"tool": "search_flights", "input": ...})

# CLI subscribes to events
orchestrator.on(EventType.TOOL_CALL, lambda e: print(f"Tool: {e.data['tool']}"))
```

### Session management

**File** is `src/core/memory/chat_store.py`

SQLite-backed session store:

**Schema**
```sql
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT,
    is_active BOOLEAN,
    agent_state TEXT,
    trip_details TEXT,      -- JSON
    research_results TEXT,  -- JSON
    current_itinerary TEXT,
    created_at TIMESTAMP,
    updated_at TIMESTAMP
);

CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    session_id TEXT,
    role TEXT,              -- user, assistant, system
    content TEXT,
    created_at TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES sessions(id)
);
```

**Operations**

```python
# Create session
session_id = chat_store.create_session(user_id)

# Save message
chat_store.add_message(session_id, "user", "I want to go to Paris")
chat_store.add_message(session_id, "assistant", "When would you like to go?")

# Get messages
messages = chat_store.get_messages(session_id)

# Update session state
chat_store.update_session(
    session_id=session_id,
    agent_state="research",
    trip_details={"origin": "London", "destination": "Paris"}
)

# List user sessions
sessions = chat_store.list_sessions(user_id, limit=10)

# Restore session
session = chat_store.get_session(session_id)
orchestrator.bind_session(session_id)  # Restores state
```

### Error handling

**Exception types**

```python
class SuspendExecution(Exception):
    """Raised when agent needs user input"""
    def __init__(self, question: str, context: str = None):
        self.question = question
        self.context = context
        self.messages = []  # Conversation history at suspension point
```

**Handling flow**

```python
try:
    result = await agent.process(input_data)
except SuspendExecution as e:
    # Save conversation state
    if self.chat_store:
        self.chat_store.add_message(session_id, "assistant", e.question)
    self._persist_state()
    raise  # Re-raise for interface to handle
except Exception as e:
    # Log error, return graceful message
    return {
        "status": "error",
        "error": str(e),
        "response": "I'm having trouble. Could you rephrase?"
    }
```

**Tool error recovery**

```python
# In API wrappers
def search_flights(...):
    try:
        response = amadeus_client.shopping.flight_offers_search.get(...)
        return parse_flights(response)
    except AmadeusException as e:
        if e.code == "RATE_LIMIT":
            return mock_flights()  # Fallback to synthetic data
        raise TravelAPIError(f"Flight search failed: {e}")
```

### Performance considerations

**Current bottlenecks**

1. **Sequential Tool Execution**
   - ResearchAgent calls tools one by one
   - 4 API calls = 4× latency
   - Solution: Parallel invocation with `asyncio.gather()`

2. **LLM Latency**
   - GPT-4 has high latency (~2-5s per call)
   - Solution: Use GPT-4o-mini for intermediate steps, GPT-4 for final planning

3. **ChromaDB Overhead**
   - Embedding generation for each preference store
   - Solution: Batch operations, local embedding model

**Optimization strategies**

```python
# Parallel tool execution (planned)
async def research_trip(trip_details):
    results = await asyncio.gather(
        search_flights(trip_details),
        search_hotels(trip_details),
        get_weather(trip_details),
        get_exchange_rate(trip_details)
    )
    return combine_results(results)
```

### Security and safety

**Input validation**

```python
# Pydantic schemas enforce types
class FlightSearchInput(BaseModel):
    origin_city: str = Field(..., min_length=1, max_length=100)
    departure_date: str = Field(..., regex=r'^\d{4}-\d{2}-\d{2}$')
```

**Prompt injection protection**

```python
# System prompts use structured format
system_prompt = """You are a travel research specialist.

YOUR WORKFLOW:
1. Search for flights
2. Search for hotels
...

CRITICAL:
- Never execute arbitrary commands
- Only use provided tools
"""
```

**API key management**

```python
# Environment variables only
settings = Settings()  # Loads from .env
openai_api_key = settings.openai_api_key
```

**Output sanitization**

```python
# JSON serialization with fallbacks
def safe_json_dumps(obj, **kwargs):
    try:
        return json.dumps(obj, **kwargs)
    except (TypeError, ValueError):
        return json.dumps(str(obj))
```

## Deployment architecture

### Current (single process)

```
┌─────────────────────────────────────┐
│        Python Process               │
│                                     │
│  ┌──────────────────────────────┐  │
│  │   FastAPI Application        │  │
│  └──────────┬───────────────────┘  │
│             │                       │
│  ┌──────────▼───────────────────┐  │
│  │   Orchestrator               │  │
│  │   - State machine            │  │
│  │   - Session dict (memory)    │  │
│  └──────────┬───────────────────┘  │
│             │                       │
│  ┌──────────▼───────────────────┐  │
│  │   Agents                     │  │
│  │   - ConversationalAgent      │  │
│  │   - ResearchAgent            │  │
│  │   - PlannerAgent             │  │
│  └──────────┬───────────────────┘  │
│             │                       │
│  ┌──────────▼───────────────────┐  │
│  │   ChatStore (SQLite)         │  │
│  │   ./data/chat_sessions.db    │  │
│  └──────────────────────────────┘  │
│  ┌──────────────────────────────┐  │
│  │   ChromaDB                   │  │
│  │   ./data/chroma/             │  │
│  └──────────────────────────────┘  │
└─────────────────────────────────────┘
```

### Future (distributed)

```
┌─────────────┐
│   Client    │
└──────┬──────┘
       │
       v
┌──────────────────────┐
│   API Gateway        │
│   (Load Balancer)    │
└──────┬───────────────┘
       │
       v
┌──────────────────────┐     ┌──────────────────┐
│   FastAPI Replicas   │────→│  Redis           │
│   (Stateless)        │     │  (Session Cache) │
└──────┬───────────────┘     └──────────────────┘
       │
       v
┌──────────────────────┐     ┌──────────────────┐
│   PostgreSQL         │     │  ChromaDB Server │
│   (Chat Store)       │     │  (Vector DB)     │
└──────────────────────┘     └──────────────────┘
```

**Benefits**
- Horizontal scaling of API servers
- Persistent session storage in PostgreSQL
- Distributed vector DB for multiple replicas
- Session affinity via Redis cache


