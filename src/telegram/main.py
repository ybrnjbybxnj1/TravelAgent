#!/usr/bin/env python3
from dotenv import load_dotenv
from src.telegram.bot import TelegramBot


def main():
    bot = TelegramBot()
    bot.run()


if __name__ == "__main__":
    load_dotenv()
    main()
