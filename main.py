"""Run the Streamlit dashboard or process a JSON command file."""

import argparse
import json

from src.commands import CommandProcessor
from src.database import Database


def main() -> None:
    parser = argparse.ArgumentParser(description="Water and sewerage billing engine")
    parser.add_argument("--commands", help="Process a JSON command file and print JSON results")
    parser.add_argument("--output", help="Write command results to this JSON file")
    args, _ = parser.parse_known_args()
    if args.commands:
        result = CommandProcessor(Database()).process_file(args.commands)
        rendered = json.dumps(result, indent=2, default=str)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as file:
                file.write(rendered + "\n")
        print(rendered)
        return
    from src.ui import run_dashboard
    run_dashboard()


if __name__ == "__main__":
    main()