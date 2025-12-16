# Trip planner

Multi-agent LLM system for intelligent trip planning using LangChain, LangGraph, and OpenAI.

## Problem statement

Trip planning involves coordinating multiple tasks: gathering preferences, researching flights/hotels, checking weather, and creating detailed itineraries. A single-agent system would struggle with this complexity. Our multi-agent architecture delegates specialized tasks to purpose-built agents, enabling:

- Natural conversation for collecting trip details
- Parallel research across multiple travel APIs
- Intelligent itinerary generation with user preferences
- Persistent memory of user preferences across sessions

**Target scenario** is when user describes their trip naturally ("I want to visit Paris in March"), and the system handles everything from gathering details to producing a complete day-by-day itinerary.

## System overview

```
┌─────────────┐
│ User Input  │
└──────┬──────┘
       │
       v
┌─────────────────────────────────────────────────────┐
│              Orchestrator                           │
│  - State machine (conversation → research → plan)   │
│  - Agent coordination                               │
│  - Session management                               │
└──────┬──────────────────┬───────────────┬──────────┘
       │                  │               │
       v                  v               v
┌──────────────┐  ┌─────────────┐  ┌────────────┐
│Conversational│  │  Research   │  │  Planner   │
│    Agent     │  │    Agent    │  │   Agent    │
└──────┬───────┘  └──────┬──────┘  └──────┬─────┘
       │                 │                 │
       v                 v                 v
┌──────────────────────────────────────────────────┐
│                   Tools Layer                    │
│  - Flight Search    - Weather Forecast           │
│  - Hotel Search     - Exchange Rates             │
│  - Memory Tools     - Orchestration Tools        │
└──────────────────────────────────────────────────┘
       │                 │                 │
       v                 v                 v
┌──────────────┐  ┌─────────────┐  ┌────────────┐
│   Amadeus    │  │ Open-Meteo  │  │   ChromaDB │
│     API      │  │     API     │  │  (Memory)  │
└──────────────┘  └─────────────┘  └────────────┘
```

### Architecture components

1. **Orchestrator**: Central coordinator implementing state machine pattern
   - States: `conversational → research → planner → complete`
   - Manages agent transitions based on task completion
   - Persists session state and conversation history

2. **Three Specialized Agents**:
   - `ConversationalAgent`: Collects trip details through natural dialogue
   - `ResearchAgent`: Searches flights, hotels, weather, exchange rates
   - `PlannerAgent`: Synthesizes research into detailed itinerary

3. **Memory System**:
   - Short-term: Session-specific conversation history
   - Long-term: ChromaDB vector store for user preferences
   - Shared: Blackboard pattern for inter-agent communication

4. **Tools**: 8 tools across 4 categories (detailed below)

5. **Backend**: FastAPI REST API + CLI interface

### Entry points

- **CLI**: `uv run trip-planner` - Interactive command-line interface
- **REST API**: `uv run python -m src.rest.main` - HTTP API on port 8000
- **Telegram Bot**: `uv run python -m src.telegram.bot` - Telegram interface

## Agents and roles

### ConversationalAgent

Serves as natural language interface for gathering trip requirements.

**Input**
- User message
- Current trip details (partial state)
- Conversation history

**Output**
- Extracted trip parameters (origin, destination, dates, travelers, budget, preferences)
- Transition signal to ResearchAgent when all required fields collected

**Behavior**
- Uses ReAct reasoning loop
- Validates and normalizes location data (city → country mapping)
- Checks long-term memory for saved user preferences
- Asks clarifying questions one at a time
- Never guesses critical fields (travelers, dates)

### ResearchAgent

Gathers real-world travel data using external APIs.

**Input**
- Complete trip details from ConversationalAgent
- User message (for clarifications)

**Output**
- Flight options with pricing and schedules
- Hotel recommendations with ratings and amenities
- Weather forecast for destination
- Exchange rate information
- Transition signal to PlannerAgent when research complete

**Behavior**
- Dynamically selects from 4 API tools based on trip requirements
- Handles API errors gracefully with fallback strategies
- Validates API responses against Pydantic schemas
- Can ask user for clarification if needed

### PlannerAgent

Synthesizes research into actionable itinerary.

**Input**
- Trip details
- Research results (flights, hotels, weather, etc.)
- User feedback (for revisions)

**Output**
- Comprehensive Markdown-formatted itinerary:
  - Flight selections with justifications
  - Hotel recommendations
  - Day-by-day activity schedule
  - Budget breakdown
  - Weather considerations
  - Travel tips

**Behavior**
- Checks user preferences (flight class, hotel rating, interests)
- Creates detailed multi-day schedule
- Formats output in readable Markdown
- Supports iterative refinement based on user feedback
- Detects restart requests ("plan different trip")

## Agent communication and coordination

### Orchestrator pattern

The orchestrator implements a **state machine** controlling agent transitions:

1. **CONVERSATIONAL** state
   - ConversationalAgent collects trip details
   - On completion: calls `proceed(next_agent='research', data={...})`
   - Orchestrator transitions to RESEARCH state

2. **RESEARCH** state
   - ResearchAgent executes API calls
   - On completion: calls `proceed(next_agent='planner', data={...})`
   - Orchestrator transitions to PLANNER state

3. **PLANNER** state
   - PlannerAgent creates itinerary
   - Returns formatted itinerary to user
   - Awaits feedback for revisions

4. **COMPLETE** state
   - User satisfied with itinerary
   - Can restart with new trip

### ReAct reasoning loop

Each agent uses LangGraph's `create_react_agent` implementing:

```
Thought → Action → Observation → Thought → ...
```

Example from ResearchAgent:
```
Thought: "I need to search for flights from London to Paris"
Action: Call search_flights(origin_city="London", ...)
Observation: "Found 5 flights, prices range $120-$450"
Thought: "Now I need hotel options"
Action: Call search_hotels(city="Paris", ...)
```

This loop continues until the agent calls `proceed` tool to transition.

### Inter-agent data flow

Agents communicate via orchestrator's persistent state:

```python
# ConversationalAgent output
trip_details = {
    "origin_city": "London",
    "destination_city": "Paris",
    "start_date": "2025-03-15",
    "travelers": 2,
    "budget": 2000
}

# ResearchAgent output
research_results = {
    "flights": [...],
    "hotels": [...],
    "weather": [...],
    "exchange_rates": {...}
}

# PlannerAgent receives both
```

### Suspension and resumption

Agents can suspend execution to ask user questions:

```python
# Agent calls ask_user tool
raise SuspendExecution(question="What's your hotel preference?")

# User responds
# Execution resumes with user's answer in context
```

Session state is persisted in SQLite, enabling cross-session continuity.

## Tools

### API tools (4)

1. **search_flights** (Amadeus API)
   - Input: origin, destination, dates, passengers, class
   - Output: Flight options with pricing and schedules
   - Handles: Round trips, multi-city, class preferences

2. **search_hotels** (Amadeus API)
   - Input: location, check-in/out dates, guests, min_rating
   - Output: Hotels with prices, ratings, amenities
   - Filters by rating and availability

3. **get_weather_forecast** (Open-Meteo API)
   - Input: location, start_date, num_days
   - Output: Daily forecasts (temp, precipitation, conditions)
   - Free API, no authentication required

4. **get_exchange_rate** (ExchangeRate API)
   - Input: from_currency, to_currency, amount
   - Output: Current exchange rate and converted amount
   - Supports 100+ currencies

### Memory tools (2)

5. **save_user_preference**
   - Stores long-term user preferences (flight class, hotel rating, interests)
   - Example: "I always fly business" → saved for future trips
   - Persisted in ChromaDB

6. **get_user_preference**
   - Retrieves previously saved preferences
   - Used by all agents to personalize recommendations
   - Vector similarity search for fuzzy matching

### Orchestration tools (2)

7. **ask_user**
   - Suspends agent execution to request user input
   - Returns control to user interface
   - Resumes when user responds

8. **proceed**
   - Signals agent task completion
   - Specifies next agent to activate
   - Passes data payload to next agent

### Dynamic tool selection

ResearchAgent has access to all 8 tools and selects based on:
- Trip requirements (international trip → check exchange rates)
- User preferences (saved hotel rating → filter hotels)
- Research completeness (missing weather → fetch forecast)

This is implemented via LangGraph's tool binding:
```python
tools = get_all_tools() + memory_tools + orchestration_tools
agent = create_react_agent(llm, tools, prompt=system_prompt)
```

## Memory

### Short-term memory (session)

In-memory conversation history per agent.

Exists for single session, cleared on restart.

**Contents**
- User messages
- Agent responses
- Tool calls and results

Maintains context within current conversation, enables ReAct loop.

### Long-term memory (persistent)

ChromaDB vector database with 3 collections.

Persists across sessions indefinitely.

**Collections**
1. `user_preferences`: Travel preferences (flight class, hotel rating, interests)
2. `user_feedback`: Trip ratings and comments (future learning)
3. `past_trips`: Historical trip data (future similarity search)

**Access pattern**
```python
# Store preference
memory.store_user_preference(
    user_id="user123",
    preference_type="flight_class",
    preference_data={"value": "business"}
)

# Retrieve preference
prefs = memory.get_user_preferences(user_id="user123", preference_type="flight_class")
# Returns: [{"preference_data": {"value": "business"}, ...}]
```

Storage location is `./data/chroma/` directory (configurable).

### Shared memory (blackboard)

`SharedMemory` class with dictionary-based storage.

Exists for orchestrator lifetime, shared across agents.

**Features**
- Key-value store with metadata (timestamp, updating agent)
- Agent output history per agent
- Current context updates
- State snapshots for debugging

**Usage**
```python
# Agent writes to blackboard
shared_memory.write("trip_stage", "research_complete", agent_name="ResearchAgent")

# Another agent reads
stage = shared_memory.read("trip_stage")  # "research_complete"
```

Enables agents to share state without tight coupling. Alternative to direct orchestrator access.

## Setup instructions

### Prerequisites

- Python 3.11 or 3.12
- [Astral UV](https://github.com/astral-sh/uv) for dependency management
- OpenAI API key
- Amadeus API credentials (free tier available)

### Installation

1. Clone repository:
```bash
git clone <repository-url>
cd trip-planner
```

2. Install dependencies:
```bash
uv sync
```

3. Configure environment variables:

Create `.env` file:
```bash
# Required
OPENAI_API_KEY=sk-...

# Optional (uses mock data if not provided)
AMADEUS_API_KEY=your_amadeus_key
AMADEUS_API_SECRET=your_amadeus_secret
```

### Running

**CLI Interface** (recommended for testing):
```bash
uv run trip-planner
```

**REST API**:
```bash
uv run python -m src.rest.main
```
Access Swagger UI at `http://localhost:8000/docs`

**Telegram Bot** (requires TELEGRAM_BOT_TOKEN):
```bash
uv run python -m src.telegram.bot
```

### Docker (not yet implemented)

Docker support is planned but not yet available. Current workaround:
```bash
# Install system dependencies
python3.11 -m pip install -r requirements.txt

# Run directly
python -m src.rest.main
```

## API documentation

### REST endpoints

**POST /chat** - Send message
```json
{
  "user_id": "user123",
  "session_id": "session_abc",  // optional, creates new if omitted
  "message": "I want to visit Paris next month"
}
```

**GET /chat/{session_id}** - Get conversation state
```json
{
  "session_id": "session_abc",
  "status": "collecting",  // or researching, awaiting_feedback, complete
  "messages": [
    {"role": "user", "content": "I want to visit Paris"},
    {"role": "assistant", "content": "When would you like to go?"}
  ]
}
```

**GET /users/{user_id}/sessions** - List user sessions
**DELETE /session/{session_id}** - Delete session
**POST /users/{user_id}/sessions/{session_id}/activate** - Set active session

## Example usage

```
You: I want to visit Paris next month with my wife

ConversationalAgent: Great! When in March would you like to go?

You: March 15-22

ConversationalAgent: Perfect! Where will you be traveling from?

You: London

ConversationalAgent: Got it. What's your approximate budget for this trip?

You: Around $3000

ConversationalAgent: Excellent. I have all the details. Let me research options for you.

[System transitions to ResearchAgent]

ResearchAgent: Searching for flights from London to Paris...
ResearchAgent: Found 8 flights ranging $120-$450
ResearchAgent: Searching for hotels in Paris...
ResearchAgent: Found 12 hotels matching your criteria
ResearchAgent: Checking weather forecast for March 15-22...
ResearchAgent: Getting exchange rates...

[System transitions to PlannerAgent]

PlannerAgent: Here's your itinerary:

**Paris Trip Itinerary: March 15-22, 2025**

**Overview**
- Duration: 7 days
- Travelers: 2 adults
- Budget: $3,000

**Flights**
- Outbound: BA 303, March 15, 08:30-11:00 ($240 economy)
- Return: AF 1280, March 22, 18:00-18:30 ($240 economy)
- Total: $480

**Hotel**
- Hotel Elysées Regencia (4-star)
- Location: Near Champs-Élysées
- Price: $180/night × 7 nights = $1,260
- Amenities: Breakfast, WiFi, central location

**Daily Plan**

Day 1 (March 15): Arrival
- Check in, explore neighborhood
- Evening: Dinner at local bistro

Day 2 (March 16): Classic Paris
- Morning: Eiffel Tower
- Afternoon: Seine river cruise
- Evening: Montmartre

Day 3 (March 17): Museums
- Louvre Museum (full day)
- Evening: Tuileries Garden

[... continues with detailed daily schedule ...]

**Budget Breakdown**
- Flights: $480
- Hotel: $1,260
- Activities: $400
- Food: $600
- Transportation: $160
- Total: $2,900 (under budget!)

**Weather**: Expect 8-15°C, some rain. Pack layers and umbrella.

You: Can you add a day trip to Versailles?

PlannerAgent: [Revises itinerary with Versailles on Day 4]
```

## Documentation

Detailed documentation available in `docs/`:

- [Architecture](docs/architecture.md) - System design, state machine, data flow
- [Agents](docs/agents.md) - Agent implementations, prompts, tool usage
- [Tools](docs/tools.md) - Tool implementations, API schemas, error handling
- [Memory](docs/memory.md) - Memory layers, ChromaDB setup, persistence

