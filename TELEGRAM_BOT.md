# Telegram bot setup

## Prerequisites

1. Get a Telegram Bot Token:
   - Talk to [@BotFather](https://t.me/botfather) on Telegram
   - Send `/newbot` and follow the instructions
   - Copy the bot token

2. Set up environment variable:
   ```bash
   export TELEGRAM_BOT_TOKEN="your-bot-token-here"
   export OPENAI_API_KEY="your-openai-key"
   ```

   Or add to `.env` file:
   ```
   TELEGRAM_BOT_TOKEN=your-bot-token-here
   OPENAI_API_KEY=your-openai-key
   ```

## Running the bot

### Using Poetry

```bash
poetry run trip-planner-telegram
```

### Using python

```bash
python -m src.telegram_main
```

## Features

- **aiogram 3.x** - Modern async Telegram bot framework
- **ask_user tool works seamlessly** - Bot asks questions and waits for user responses
- **All logging stays in console** - Users only see questions and final responses, no agent thinking
- **Persistent conversations** - Each user has their own isolated context
- **Memory tools work** - User preferences saved across conversations in ChromaDB

## Usage

1. Start a chat with your bot on Telegram
2. Send `/start` to begin
3. Tell the bot about your trip naturally:
   - "I want to plan a 5 day trip from Moscow to London"
   - "Help me plan a vacation to Paris next month"
4. Answer the bot's questions
5. Receive your personalized itinerary

## Architecture

Built with **aiogram 3.x** - fully async Telegram bot framework.

The bot uses the same `Orchestrator` as the CLI, with a custom `ask_callback` that:
- Sends questions to Telegram chat
- Waits for user response with async polling
- Returns the response to the agent
- Keeps all agent thinking/tool logs in console only

### How ask_user works

1. Agent calls `ask_user` tool
2. Tool invokes `ask_callback` (blocking from agent's perspective)
3. Callback sends message to Telegram
4. Callback polls for user response
5. User sends message
6. Message handler stores answer and sets flag
7. Callback returns answer to agent
8. Agent continues with user's answer
