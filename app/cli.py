"""Command-line chat: register first, then the knowledge files. Usage: python -m app.cli"""
from app.config import settings
from app.pipeline import ask
from app.facts.db import get_engine, load_rows


def main() -> None:
    rows = load_rows(get_engine(settings.database_url))
    print(f"Compliance chatbot: {len(rows)} register rows loaded. Ask a question, or press Enter to quit.")
    while True:
        try:
            question = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question:
            break
        print("(searching...)")
        reply = ask(question, rows)
        print(f"\n[{reply.source}]\n{reply.text}")


if __name__ == "__main__":
    main()
