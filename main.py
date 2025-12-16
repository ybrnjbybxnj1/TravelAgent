#!/usr/bin/env python3
import sys
from dotenv import load_dotenv

load_dotenv()


def main():
    if len(sys.argv) < 2:
        print("Usage: python main.py <cli|telegram>")
        sys.exit(1)

    mode = sys.argv[1].lower()

    if mode == "cli":
        from src.cli.main import main as cli_main
        cli_main()
    elif mode == "telegram":
        from src.telegram.main import main as telegram_main
        telegram_main()
    elif mode == "rest":
        from src.rest.main import main as rest_main
        rest_main()
    else:
        print(f"Unknown mode: {mode}")
        print("Usage: python main.py <cli|telegram|rest>")
        sys.exit(1)


if __name__ == "__main__":
    main()
