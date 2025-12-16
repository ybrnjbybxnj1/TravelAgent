# Memory systems deep dive

## Overview

The system implements three memory layers following multi-agent system design patterns:

1. **Short-Term Memory**: Session-specific conversation history
2. **Long-Term Memory**: Persistent user preferences and history (ChromaDB)
3. **Shared Memory**: Inter-agent communication blackboard

## Short-term memory

### Implementation

Agent conversation history stored in orchestrator's per-agent lists.

```python
# In Orchestrator
self.conversational_history = []
self.research_history = []
self.planner_history = []
```

Created at agent initialization, cleared on session reset.

### Structure

Each agent maintains a message list compatible with LangGraph:

```python
messages = [
    ("user", "I want to visit Paris"),
    ("ai", "Great! When would you like to go?"),
    ("user", "March 15-22"),
    ("ai", "Perfect! I'll call the tool to save this information."),
    # Tool call messages
    ("ai", {
        "type": "ai",
        "content": "",
        "tool_calls": [{"name": "proceed", "args": {...}}]
    }),
    ("tool", {
        "type": "tool",
        "content": '{"action": "proceed", ...}',
        "name": "proceed"
    })
]
```

**Message types**
- `("user", content)`: User input
- `("ai", content)`: Agent response or reasoning
- `("tool", content)`: Tool execution result

### Usage in ReAct loop

```python
async def process(self, input_data: Dict) -> Dict:
    conversation_history = input_data.get("conversation_history", [])

    messages = list(conversation_history)
    messages.append(("user", new_context))

    while True:
        result = await self.agent.ainvoke({"messages": messages})
        messages = result.get("messages", [])

        # Process latest message
        last = messages[-1]
        if is_complete(last):
            break

    return {"messages": messages, ...}
```

**Purpose**
- Enables agent to reference previous turns
- Required for ReAct reasoning loop
- Provides context for tool selection
- Maintains conversation coherence

### Persistence

Short-term memory is also persisted to SQLite via `ChatStore`:

```python
# When user sends message
if self.chat_store and self._session_id:
    self.chat_store.add_message(self._session_id, "user", message)

# When agent responds
if self.chat_store and self._session_id:
    self.chat_store.add_message(self._session_id, "assistant", response)
```

This allows:
- Session restoration across app restarts
- Conversation history in REST API
- Audit trail for debugging

## Long-term memory

### Implementation

**File** is `src/core/memory/long_term.py`

ChromaDB vector database with persistent storage.

```python
import chromadb
from chromadb.config import Settings

class LongTermMemory:
    def __init__(self, persist_directory: str = "./data/chroma"):
        self.client = chromadb.Client(Settings(
            persist_directory=persist_directory,
            anonymized_telemetry=False
        ))

        self.preferences_collection = self.client.get_or_create_collection(
            name="user_preferences",
            metadata={"description": "User travel preferences and history"}
        )

        self.feedback_collection = self.client.get_or_create_collection(
            name="user_feedback",
            metadata={"description": "User feedback on trips"}
        )

        self.trips_collection = self.client.get_or_create_collection(
            name="past_trips",
            metadata={"description": "Historical trip data"}
        )
```

### Collections

#### 1. User preferences collection

Stores user travel preferences for personalization.

**Schema**
```python
{
    "id": "user123_flight_class_1710502400.0",
    "document": '{"value": "business", "description": "User explicitly stated"}',
    "metadata": {
        "user_id": "user123",
        "type": "flight_class",
        "timestamp": "2025-03-15T10:00:00"
    }
}
```

**Operations**

```python
# Store preference
def store_user_preference(
    self,
    user_id: str,
    preference_type: str,
    preference_data: Dict
) -> None:
    doc_id = f"{user_id}_{preference_type}_{datetime.now().timestamp()}"
    document = safe_json_dumps(preference_data)

    self.preferences_collection.add(
        documents=[document],
        metadatas=[{
            "user_id": user_id,
            "type": preference_type,
            "timestamp": datetime.now().isoformat()
        }],
        ids=[doc_id]
    )
```

```python
# Retrieve preferences
def get_user_preferences(
    self,
    user_id: str,
    preference_type: Optional[str] = None,
    limit: int = 10
) -> List[Dict]:
    where_filter = {"user_id": user_id}
    if preference_type:
        where_filter["type"] = preference_type

    results = self.preferences_collection.get(
        where=where_filter,
        limit=limit
    )

    preferences = []
    if results["documents"] and results["metadatas"]:
        for i, doc in enumerate(results["documents"]):
            metadata = results["metadatas"][i]
            preferences.append({
                "preference_type": metadata.get("type"),
                "preference_data": json.loads(doc),
                "timestamp": metadata.get("timestamp")
            })

    return preferences
```

**Example usage**

```python
# Agent detects preference
memory.store_user_preference(
    user_id="user123",
    preference_type="flight_class",
    preference_data={
        "value": "business",
        "description": "Always flies business for work trips"
    }
)

# Later, agent checks preference
prefs = memory.get_user_preferences(
    user_id="user123",
    preference_type="flight_class"
)
# Returns: [{"preference_type": "flight_class", "preference_data": {"value": "business", ...}, ...}]
```

**Preference types**
- `flight_class`: economy, business, first
- `hotel_rating`: 3, 4, 5 stars
- `budget`: budget ranges or categories
- `interests`: museums, nature, adventure, food, etc.
- `airline`: preferred carrier
- `hotel_chain`: preferred hotel brand
- `meal_preference`: vegetarian, vegan, etc.
- `accessibility`: wheelchair, visual impairment, etc.

#### 2. User feedback collection

Stores trip ratings and feedback for future learning.

**Schema**
```python
{
    "id": "user123_trip456_1710502400.0",
    "document": '{"user_id": "user123", "trip_id": "trip456", "rating": 5, "comments": "Great recommendations!", "timestamp": "2025-03-15T10:00:00"}',
    "metadata": {
        "user_id": "user123",
        "trip_id": "trip456",
        "rating": "5"
    }
}
```

**Operations**

```python
def store_feedback(
    self,
    user_id: str,
    trip_id: str,
    rating: int,
    comments: str
) -> None:
    doc_id = f"{user_id}_{trip_id}_{datetime.now().timestamp()}"
    feedback_data = {
        "user_id": user_id,
        "trip_id": trip_id,
        "rating": rating,
        "comments": comments,
        "timestamp": datetime.now().isoformat()
    }

    self.feedback_collection.add(
        documents=[safe_json_dumps(feedback_data)],
        metadatas=[{
            "user_id": user_id,
            "trip_id": trip_id,
            "rating": str(rating)
        }],
        ids=[doc_id]
    )
```

```python
def get_user_feedback_history(
    self,
    user_id: str,
    limit: int = 10
) -> List[Dict]:
    results = self.feedback_collection.query(
        query_texts=[user_id],
        where={"user_id": user_id},
        n_results=limit
    )

    feedback_list = []
    if results["documents"]:
        for doc in results["documents"][0]:
            feedback_list.append(json.loads(doc))

    return feedback_list
```

**Future use cases**
- Train recommendation models on positive feedback
- Avoid destinations/hotels with negative feedback
- Personalize based on rating patterns
- A/B test itinerary styles

#### 3. Past trips collection

Stores historical trip data for similarity search.

**Schema**
```python
{
    "id": "user123_trip456",
    "document": '{"user_id": "user123", "trip_id": "trip456", "destination": "Paris", "origin": "London", "start_date": "2025-03-15", "end_date": "2025-03-22", "travelers": 2, "budget": 3000, "stored_at": "2025-03-15T10:00:00"}',
    "metadata": {
        "user_id": "user123",
        "trip_id": "trip456",
        "destination": "Paris"
    }
}
```

**Operations**

```python
def store_trip(
    self,
    user_id: str,
    trip_id: str,
    trip_data: Dict
) -> None:
    doc_id = f"{user_id}_{trip_id}"
    trip_data["user_id"] = user_id
    trip_data["trip_id"] = trip_id
    trip_data["stored_at"] = datetime.now().isoformat()

    self.trips_collection.add(
        documents=[safe_json_dumps(trip_data)],
        metadatas=[{
            "user_id": user_id,
            "trip_id": trip_id,
            "destination": trip_data.get("destination", "unknown")
        }],
        ids=[doc_id]
    )
```

```python
def get_similar_trips(
    self,
    query: str,
    user_id: Optional[str] = None,
    limit: int = 5
) -> List[Dict]:
    where_filter = {"user_id": user_id} if user_id else None

    results = self.trips_collection.query(
        query_texts=[query],
        where=where_filter,
        n_results=limit
    )

    trips = []
    if results["documents"]:
        for doc in results["documents"][0]:
            trips.append(json.loads(doc))

    return trips
```

**Future use cases**
- "Find trips similar to my Paris vacation"
- "Show me budget-friendly trips to Europe"
- Pre-fill trip details based on past trips
- Suggest destinations based on history

### ChromaDB details

**Storage format**

```
./data/chroma/
├── chroma.sqlite3          # Metadata DB
└── [collection_id]/        # Vector embeddings per collection
    ├── data_level0.bin
    └── index.bin
```

**Embedding model** is ChromaDB default (sentence-transformers/all-MiniLM-L6-v2)

**Vector dimensions** is 384

**Distance metric** is cosine similarity

**Advantages**
- Fast similarity search
- Persistent storage
- No external dependencies
- Supports metadata filtering

**Limitations**
- Single-machine only (not distributed)
- Limited to ~1M documents per collection
- Embedding quality depends on model

### Performance optimization

**Current**
- Synchronous operations
- Embeddings generated on every write
- No caching

**Planned improvements**

```python
# Batch operations
def store_preferences_batch(self, user_id: str, preferences: List[Dict]):
    documents = [safe_json_dumps(p) for p in preferences]
    metadatas = [{"user_id": user_id, "type": p["type"]} for p in preferences]
    ids = [f"{user_id}_{p['type']}_{time()}" for p in preferences]

    self.preferences_collection.add(
        documents=documents,
        metadatas=metadatas,
        ids=ids
    )
```

```python
# Async operations
async def get_user_preferences_async(self, user_id: str):
    return await asyncio.to_thread(
        self.preferences_collection.get,
        where={"user_id": user_id}
    )
```

```python
# Local embedding cache
from functools import lru_cache

@lru_cache(maxsize=1000)
def get_embedding(text: str):
    return embedding_model.encode(text)
```

## Shared memory (blackboard)

### Implementation

**File** is `src/core/memory/shared.py`

Uses blackboard architecture for agent coordination.

```python
class SharedMemory:
    def __init__(self):
        self.blackboard: Dict[str, Any] = {}
        self.agent_outputs: Dict[str, List[Dict]] = defaultdict(list)
        self.conversation_history: List[Dict] = []
        self.current_context: Dict[str, Any] = {}
```

### Components

#### 1. Blackboard (key-value store)

Provides shared state accessible to all agents.

```python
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
```

**Usage**:

```python
# ResearchAgent writes completion status
shared_memory.write("research_complete", True, agent_name="ResearchAgent")

# PlannerAgent checks status
is_complete = shared_memory.read("research_complete")
```

**Use cases**
- Agent state coordination
- Feature flags (enable/disable features)
- Global configuration
- Cross-agent signals

#### 2. Agent outputs

Provides history of agent outputs for debugging and coordination.

```python
def add_agent_output(self, agent_name: str, output: Dict) -> None:
    output["timestamp"] = datetime.now().isoformat()
    self.agent_outputs[agent_name].append(output)

def get_agent_outputs(self, agent_name: str) -> List[Dict]:
    return self.agent_outputs.get(agent_name, [])

def get_all_agent_outputs(self) -> Dict[str, List[Dict]]:
    return dict(self.agent_outputs)
```

**Usage**:

```python
# Agent logs its output
self.log_output({
    "status": "success",
    "itinerary": "...",
    "trip_request": {...}
})

# Which calls
self.shared_memory.add_agent_output(self.name, output)

# Later, retrieve for analysis
outputs = shared_memory.get_agent_outputs("PlannerAgent")
```

#### 3. Conversation history

Provides global conversation log across all agents.

```python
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
```

Currently not actively used (agents use their own histories). Could be used for:
- Cross-agent context
- System-wide conversation log
- Debugging full workflow

#### 4. Current context

Provides mutable shared state for the current operation.

```python
def update_context(self, updates: Dict[str, Any]) -> None:
    self.current_context.update(updates)

def get_context(self) -> Dict[str, Any]:
    return self.current_context.copy()

def clear_context(self) -> None:
    self.current_context = {}
```

**Usage**:

```python
# Store partial trip details
shared_memory.update_context({
    "destination": "Paris",
    "travelers": 2
})

# Later, retrieve
context = shared_memory.get_context()
print(context["destination"])  # "Paris"

# Clear when starting new trip
shared_memory.clear_context()
```

### State snapshot

Exports entire shared memory state for debugging.

```python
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
```

**Usage**:

```python
# Save snapshot for debugging
snapshot = shared_memory.get_state_snapshot()
with open("debug_snapshot.json", "w") as f:
    json.dump(snapshot, f, indent=2)

# Or export directly
json_str = shared_memory.export_to_json()
```

### Reset

```python
def clear_all(self) -> None:
    self.blackboard = {}
    self.agent_outputs = defaultdict(list)
    self.conversation_history = []
    self.current_context = {}
```

Called when starting new session or resetting system.

## Memory integration in agents

### ConversationalAgent

```python
# Check long-term memory for preferences
get_user_preference("flight_class")

# Save discovered preferences
save_user_preference(
    preference_type="hotel_rating",
    preference_value="4"
)

# Log output to shared memory
self.log_output(output)  # Calls shared_memory.add_agent_output()
```

### ResearchAgent

```python
# Check preferences to filter results
prefs = get_user_preference("hotel_rating")
if prefs:
    min_rating = parse_rating(prefs)
    search_hotels(..., min_rating=min_rating)

# Store results in shared memory (optional)
shared_memory.write("research_results", research_data)

# Log output
self.log_output(output)
```

### PlannerAgent

```python
# Retrieve all preferences for personalization
flight_class = get_user_preference("flight_class")
hotel_rating = get_user_preference("hotel_rating")
interests = get_user_preference("interests")

# Use in itinerary generation
create_itinerary(
    flights=research_data["flights"],
    preferred_class=flight_class,
    preferred_rating=hotel_rating,
    interests=interests
)

# Log output
self.log_output(output)
```

## Memory persistence

### Session management (SQLite)

**File** is `src/core/memory/chat_store.py`

**Schema**

```sql
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT,
    is_active BOOLEAN DEFAULT 1,
    agent_state TEXT DEFAULT 'conversational',
    trip_details TEXT,
    research_results TEXT,
    current_itinerary TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE INDEX idx_session_user ON sessions(user_id);
CREATE INDEX idx_message_session ON messages(session_id);
CREATE INDEX idx_session_active ON sessions(is_active);
```

**Operations**

```python
# Create session
session_id = chat_store.create_session(user_id, session_id=None)

# Update session state
chat_store.update_session(
    session_id=session_id,
    agent_state="research",
    trip_details={"origin": "London", ...},
    research_results={...}
)

# Add messages
chat_store.add_message(session_id, "user", "I want to go to Paris")
chat_store.add_message(session_id, "assistant", "When would you like to go?")

# Get messages
messages = chat_store.get_messages(session_id, limit=50)

# List sessions
sessions = chat_store.list_sessions(user_id, limit=10)

# Restore session
session = chat_store.get_session(session_id)
orchestrator.bind_session(session_id)

# Delete session
chat_store.delete_session(session_id)
```

Location is `./data/chat_sessions.db`

### Cross-session continuity

```python
# User starts new conversation
session_id = chat_store.get_active_session(user_id)
if session_id:
    # Resume existing session
    orchestrator.bind_session(session_id)
else:
    # Create new session
    session_id = chat_store.create_session(user_id)
```

## Memory comparison

| Feature | Short-Term | Long-Term (ChromaDB) | Shared (Blackboard) | Session (SQLite) |
|---------|------------|----------------------|---------------------|------------------|
| **Lifecycle** | Single conversation | Persistent | Orchestrator lifetime | Persistent |
| **Scope** | Per agent | Cross-session | Cross-agent | Per session |
| **Storage** | In-memory list | Vector DB | In-memory dict | Relational DB |
| **Purpose** | ReAct loop context | User preferences | Agent coordination | Session state |
| **Retrieval** | Sequential | Similarity search | Key lookup | SQL query |
| **Speed** | Fastest | Medium | Fast | Medium |
| **Scalability** | Limited by memory | ~1M docs | Limited by memory | Unlimited |

## Future enhancements

### 1. Redis cache

```python
import redis

class CachedLongTermMemory(LongTermMemory):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.redis = redis.Redis(host='localhost', port=6379)

    def get_user_preferences(self, user_id: str, preference_type: str):
        # Check cache first
        cache_key = f"prefs:{user_id}:{preference_type}"
        cached = self.redis.get(cache_key)
        if cached:
            return json.loads(cached)

        # Cache miss, query ChromaDB
        prefs = super().get_user_preferences(user_id, preference_type)

        # Store in cache (TTL 1 hour)
        self.redis.setex(cache_key, 3600, json.dumps(prefs))

        return prefs
```

### 2. PostgreSQL for sessions

Replace SQLite with PostgreSQL for production:

```python
# Use SQLAlchemy ORM
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

engine = create_engine("postgresql://user:pass@localhost/tripplanner")
Session = sessionmaker(bind=engine)
```

**Benefits**
- Concurrent access
- Replication
- Better performance at scale

### 3. Distributed ChromaDB

Use ChromaDB client-server mode:

```python
import chromadb

# Client connects to remote server
client = chromadb.HttpClient(host="chroma-server", port=8000)
```

**Benefits**
- Multiple API servers share memory
- Horizontal scaling
- Better isolation

### 4. Memory compression

```python
# Compress old conversation histories
def compress_history(messages: List, max_tokens=2000):
    # Summarize old messages
    summary = llm.summarize(messages[:-10])
    recent = messages[-10:]

    return [("system", f"Previous conversation summary: {summary}")] + recent
```

### 5. Semantic search

```python
# Find relevant past trips
def find_similar_itineraries(query: str, limit: int = 5):
    # "Beach vacation under $2000"
    results = trips_collection.query(
        query_texts=[query],
        n_results=limit
    )
    return parse_results(results)
```
