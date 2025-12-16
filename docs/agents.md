# Agents deep dive

## Agent architecture

All agents inherit from `BaseAgent` and use LangGraph's `create_react_agent` for ReAct reasoning loops.

**Common pattern**

```python
class MyAgent(BaseAgent):
    def __init__(self, long_term_memory, user_id, ask_callback, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.long_term_memory = long_term_memory
        self.user_id = user_id
        self.agent = self._create_agent()

    def _create_agent(self):
        tools = [...]  # Agent-specific tools
        return create_react_agent(
            self.llm,
            tools,
            prompt=self.get_system_prompt()
        )

    def get_system_prompt(self) -> str:
        return """System instructions..."""

    async def process(self, input_data: Dict) -> Dict:
        # Main processing loop
        messages = input_data.get("conversation_history", [])
        messages.append(("user", context))

        while True:
            result = await self.agent.ainvoke({"messages": messages})
            messages = result.get("messages", [])
            # Process results...
```

## ConversationalAgent

**File** is `src/core/agents/conversational.py`

### Purpose

Collects trip details through natural conversation. Acts as the system's "front desk" - gathering requirements before handing off to specialists.

### System prompt

```python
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
6. Ready? → proceed with: next_agent='research', data={{all fields}}

CRITICAL:
- Before EVERY tool call, first write your reasoning
- Check get_user_preference BEFORE asking optionals
- proceed requires BOTH next_agent AND data (all collected fields)
- NEVER guess travelers
- ONE tool per turn"""
```

**Key design decisions**

1. **Date Injection**: System prompt includes current date for relative date parsing ("next month")
2. **Mandatory Reasoning**: Forces agent to explain before tool calls (improves transparency)
3. **Preference Check**: Must check long-term memory before asking for optionals
4. **Single Question**: Asks one thing at a time to avoid overwhelming user
5. **Complete Data**: Must pass all fields to next agent via `proceed(data={...})`

### Tools used

1. **ask_user**: Request information from user
2. **proceed**: Signal completion and transition to ResearchAgent
3. **save_user_preference**: Store preferences for future trips
4. **get_user_preference**: Retrieve stored preferences

### Processing loop

```python
async def process(self, input_data: Dict) -> Dict:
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

            # Check if proceed tool was called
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

            # Ensure agent uses tools (no bare text responses)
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
```

**Key logic**

1. **Context Building**: Combines user message with current trip details
2. **Loop Until Tool Call**: Continues until agent calls a tool
3. **Proceed Detection**: Looks for `proceed` tool result to trigger transition
4. **Force Tool Usage**: Reminds agent if it tries to respond without tool call
5. **Suspension Handling**: Preserves messages when ask_user suspends execution

### Example conversation

```
User: "I want to go to Paris next month"

Agent Thought: User mentioned destination (Paris) and timeframe (next month). Need to:
1. Confirm destination country
2. Ask for origin
3. Get exact dates
4. Ask for travelers

Agent Action: ask_user("Great! Where will you be traveling from?")

---

User: "London"

Agent Thought: Origin is London, UK. Destination is Paris, France. Still need dates and travelers.

Agent Action: ask_user("When in [next month: March] would you like to travel?")

---

User: "March 15-22"

Agent Thought: Dates collected. Still need number of travelers.

Agent Action: ask_user("How many people will be traveling?")

---

User: "Just me"

Agent Thought: All required fields collected. Should check for saved preferences before proceeding.

Agent Action: get_user_preference("flight_class")
Result: "No saved preference"

Agent Action: get_user_preference("hotel_rating")
Result: "User preference for hotel_rating: 4"

Agent Action: ask_user("I have all required details. Would you like to specify additional preferences (budget, flight class, interests), or shall I proceed?")

---

User: "Proceed"

Agent Action: proceed(
    next_agent="research",
    data={
        "origin_city": "London",
        "origin_country": "United Kingdom",
        "destination_city": "Paris",
        "destination_country": "France",
        "start_date": "2025-03-15",
        "end_date": "2025-03-22",
        "travelers": 1,
        "hotel_rating": 4
    }
)
```

## ResearchAgent

**File** is `src/core/agents/research.py`

### Purpose

Executes research tasks by calling external APIs. Gathers real-world data (flights, hotels, weather) needed for itinerary planning.

### System prompt

```python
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
4. Research complete? → proceed with next_agent='planner', data={all research results}

CRITICAL:
- Before EVERY tool call, write your reasoning first
- proceed requires BOTH next_agent='planner' AND data with research results
- Be thorough"""
```

**Design notes**

1. **Reasoning First**: Same pattern as ConversationalAgent - explain before acting
2. **Comprehensive Research**: Expected to call multiple tools
3. **Structured Output**: Must organize results in `data` dict for PlannerAgent
4. **Dynamic Selection**: Chooses which tools to call based on trip requirements

### Tools used

1. **search_flights**: Find flight options (Amadeus API)
2. **search_hotels**: Find hotel options (Amadeus API)
3. **get_weather_forecast**: Weather for destination (Open-Meteo)
4. **get_exchange_rate**: Currency conversion rates (ExchangeRate API)
5. **save_user_preference**: Store observed preferences
6. **get_user_preference**: Retrieve stored preferences
7. **ask_user**: Request clarification
8. **proceed**: Signal completion and transition to PlannerAgent

### Processing loop

```python
async def process(self, input_data: Dict) -> Dict:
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

            # Check if proceed tool was called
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

            # Remind agent to call tools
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
```

### Example research flow

```
[ResearchAgent activated with trip_details]

Agent Thought: Need to research:
1. Flights: London → Paris, March 15-22, 1 traveler
2. Hotels: Paris, check-in March 15, check-out March 22, 1 guest, 4-star
3. Weather: Paris, March 15-22
4. Exchange rate: GBP → EUR

Agent Action: search_flights(
    origin_city="London",
    origin_country="United Kingdom",
    destination_city="Paris",
    destination_country="France",
    departure_date="2025-03-15",
    return_date="2025-03-22",
    passengers=1,
    class_type="economy"
)

Result: "Found 8 flights: BA 303 $240, AF 1280 $265, ..."

---

Agent Action: search_hotels(
    city="Paris",
    country="France",
    check_in="2025-03-15",
    check_out="2025-03-22",
    guests=1,
    min_rating=4.0
)

Result: "Found 12 hotels: Hotel Elysées Regencia $180/night (4.2 rating), ..."

---

Agent Action: get_weather_forecast(
    city="Paris",
    country="France",
    start_date="2025-03-15",
    days=7
)

Result: "2025-03-15: Partly cloudy, 12°C, 30% precipitation..."

---

Agent Action: get_exchange_rate(
    from_currency="GBP",
    to_currency="EUR"
)

Result: "1 GBP = 1.18 EUR"

---

Agent Thought: All research complete. Organizing results for planner.

Agent Action: proceed(
    next_agent="planner",
    data={
        "flights": [{"airline": "BA", "price": 240, ...}, ...],
        "hotels": [{"name": "Hotel Elysées Regencia", "price": 180, ...}, ...],
        "weather": [{"date": "2025-03-15", "temp": 12, ...}, ...],
        "exchange_rate": {"from": "GBP", "to": "EUR", "rate": 1.18}
    }
)
```

## PlannerAgent

**File** is `src/core/agents/planner.py`

### Purpose

Synthesizes research results into a comprehensive, human-readable itinerary. Acts as the "creative writer" combining data with travel expertise.

### System prompt

```python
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
```

**Design notes**

1. **Restart Detection**: Can reset the entire workflow if user wants new trip
2. **Preference Integration**: Must check memory for personalization
3. **Markdown Output**: Produces formatted text for readability
4. **Comprehensive Scope**: Includes flights, hotels, daily schedule, budget, tips
5. **Iterative Refinement**: Accepts feedback and revises itinerary

### Tools used

1. **get_user_preference**: Retrieve preferences for personalization
2. **save_user_preference**: Store new preferences discovered during planning
3. **ask_user**: Request clarification
4. **proceed**: Signal restart or completion

### Processing loop

```python
async def process(self, input_data: Dict) -> Dict:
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

            # Check if proceed tool was called (restart request)
            if hasattr(last, "type") and last.type == "tool":
                import json
                try:
                    tool_result = json.loads(last.content) if isinstance(last.content, str) else last.content
                    if isinstance(tool_result, dict) and tool_result.get("action") == "proceed":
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

            # Extract final itinerary from AI response
            if hasattr(last, "type") and last.type == "ai":
                if hasattr(last, "tool_calls") and last.tool_calls:
                    messages.append(("user", "Provide the final itinerary as text response without calling any tools."))
                else:
                    content = last.content if hasattr(last, "content") else ""
                    if len(content) > 200:
                        break  # Sufficient content
                    else:
                        messages.append(("user", "Provide the complete detailed itinerary."))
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

    self.log_output(output)
    return output
```

### Example itinerary generation

```
[PlannerAgent activated with trip_request and research_data]

Agent Action: get_user_preference("flight_class")
Result: "No saved preference"

Agent Action: get_user_preference("hotel_rating")
Result: "User preference for hotel_rating: 4"

Agent Action: get_user_preference("interests")
Result: "User preference for interests: museums,art,history"

---

Agent Response (final itinerary):

**Paris Trip Itinerary: March 15-22, 2025**

**Trip Overview**
- Destination: Paris, France
- Duration: 7 days (March 15-22)
- Travelers: 1 adult
- Budget: No specific budget mentioned

**Flight Recommendations**

I recommend **British Airways BA 303** for your journey:
- **Outbound**: March 15, 08:30-11:00 (London Heathrow → Paris CDG)
- **Return**: March 22, 18:00-18:30 (Paris CDG → London Heathrow)
- **Class**: Economy
- **Total Cost**: $240
- **Reasoning**: Best balance of price and schedule. Morning departure allows full first day in Paris.

**Hotel Recommendation**

**Hotel Elysées Regencia** (4-star)
- **Location**: 8th arrondissement, near Champs-Élysées
- **Price**: $180/night × 7 nights = $1,260
- **Rating**: 4.2/5 stars
- **Amenities**: Breakfast included, Free WiFi, 24-hour concierge
- **Why**: Matches your 4-star preference. Central location for museums and attractions.

**Day-by-Day Itinerary**

**Day 1 - March 15 (Arrival)**
- Morning: Arrive Paris CDG 11:00, transfer to hotel (train: 45 min)
- Afternoon: Check in, rest, explore local neighborhood
- Evening: Dinner at nearby bistro, early night to recover from travel
- Weather: 12°C, partly cloudy

**Day 2 - March 16 (Classic Paris)**
- Morning: Eiffel Tower (pre-book tickets!)
- Afternoon: Trocadéro Gardens, Seine river cruise
- Evening: Montmartre, Sacré-Cœur sunset
- Weather: 11°C, 30% rain chance (bring umbrella)

**Day 3 - March 17 (Museums - aligning with your art interest)**
- Morning: Louvre Museum (pre-book, arrive early)
- Afternoon: Continue Louvre, Tuileries Garden lunch
- Evening: Musée d'Orsay (impressionist art)
- Weather: 13°C, sunny

**Day 4 - March 18 (History & Architecture)**
- Morning: Notre-Dame area (exterior), Sainte-Chapelle
- Afternoon: Latin Quarter, Panthéon
- Evening: Luxembourg Gardens, dinner in Le Marais
- Weather: 14°C, clear

**Day 5 - March 19 (Day Trip)**
- Full day: Versailles Palace and Gardens
- Depart: 8:30 AM train (30 min)
- Return: Evening, casual dinner
- Weather: 12°C, partly cloudy

**Day 6 - March 20 (More Art & Culture)**
- Morning: Musée Rodin, Rodin Gardens
- Afternoon: Musée de l'Orangerie (Monet's Water Lilies)
- Evening: Opera district, Galeries Lafayette
- Weather: 10°C, cloudy

**Day 7 - March 21 (Leisure & Shopping)**
- Morning: Marché aux Puces (flea market)
- Afternoon: Champs-Élysées shopping, Arc de Triomphe
- Evening: Farewell dinner cruise on Seine
- Weather: 11°C, light rain

**Day 8 - March 22 (Departure)**
- Morning: Breakfast, last stroll
- Noon: Check out, transfer to airport
- Depart: 18:00 flight

**Budget Breakdown**

| Category | Cost |
|----------|------|
| Flights | $240 |
| Hotel (7 nights) | $1,260 |
| Museum passes | $150 |
| Versailles entry | $30 |
| Seine cruises | $50 |
| Public transport | $40 |
| Meals (est.) | $600 |
| **Total** | **$2,370** |

*Note: Exchange rate GBP→EUR is 1.18. Amounts shown in USD equivalent.*

**Weather Considerations**

March in Paris averages 10-13°C with occasional rain. Pack:
- Layers (light jacket, sweater)
- Comfortable walking shoes (waterproof)
- Umbrella
- Scarf (stylish + warm)

**Travel Tips**

1. **Museum Tickets**: Pre-book Louvre and Versailles to skip lines
2. **Transport**: Get a Navigo Découverte weekly pass (€30) for unlimited metro/RER
3. **Language**: Basic French appreciated ("Bonjour", "Merci")
4. **Dining**: Lunch menus (€15-25) cheaper than dinner
5. **Safety**: Watch for pickpockets near tourist sites
6. **Sunday**: Many shops closed, but museums open

**Your itinerary emphasizes art and museums based on your interests. Enjoy Paris!**
```

### Iterative refinement

If user provides feedback:

```
User: "Can you add a day trip to Mont Saint-Michel?"

[PlannerAgent receives user_feedback]

Agent Response (revised itinerary):
[Same structure but Day 5 now shows Mont Saint-Michel instead of Versailles, with updated budget and logistics]
```

## Agent coordination summary

**Handoff points**

1. ConversationalAgent → ResearchAgent
   - Trigger: All required trip fields collected
   - Data: Complete trip details dict
   - Method: `proceed(next_agent='research', data={...})`

2. ResearchAgent → PlannerAgent
   - Trigger: All API calls complete
   - Data: Research results (flights, hotels, weather, exchange rates)
   - Method: `proceed(next_agent='planner', data={...})`

3. PlannerAgent → (stays in loop)
   - No automatic transition
   - Awaits user feedback or restart request
   - Method: Returns itinerary to user, waits for next message

**State diagram**

```
┌─────────────────────┐
│ ConversationalAgent │
│  Collecting details │
└──────────┬──────────┘
           │ proceed('research', trip_details)
           v
┌─────────────────────┐
│   ResearchAgent     │
│  Calling APIs       │
└──────────┬──────────┘
           │ proceed('planner', research_results)
           v
┌─────────────────────┐
│   PlannerAgent      │
│  Creating itinerary │
└──────────┬──────────┘
           │
           ├─→ User feedback → revise itinerary (stay in PlannerAgent)
           ├─→ User approves → status: complete
           └─→ User: "new trip" → proceed('restart') → back to ConversationalAgent
```
