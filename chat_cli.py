"""Chat with the LangChain agent in the terminal (no browser, no mic), as a demo patient.
Needs Postgres running and GROQ_API_KEY in .env.   Run: python chat_cli.py"""
import asyncio

from app import db, users
from app.agent import service
from app.gateway import guardrails


async def main() -> None:
    db.init_pool()
    db.init_schema()
    user = users.by_email("cli@example.com") or users.create("cli@example.com", "x", "Casey Demo", "5550100000")
    print("Agent: Hello Casey, how can I help you today? (type 'quit' to exit)")
    while True:
        text = (await asyncio.to_thread(input, "You: ")).strip()
        if text.lower() in {"quit", "exit"}:
            break
        v = guardrails.check(text)
        if v.action != "allow":
            print(f"Agent: {v.text}")
            continue
        print("Agent: ", end="", flush=True)
        async for ev in service.stream_reply({"id": user["id"], "full_name": user["full_name"]}, "cli", v.text):
            if ev["type"] == "token":
                print(ev["text"], end="", flush=True)
            elif ev["type"] == "tool":
                if ev["status"] == "start":
                    print(f"[{ev['name']}] ", end="", flush=True)
            elif ev["type"] == "error":
                print(ev["message"], end="")
        print()
    db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
