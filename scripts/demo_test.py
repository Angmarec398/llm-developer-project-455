import asyncio, json, sys
import httpx

MESSAGE = sys.argv[1] if len(sys.argv) > 1 else "какой у меня баланс по счетам?"

async def main():
    async with httpx.AsyncClient(trust_env=False, timeout=300) as http:
        session_id = (await http.post(
            "http://127.0.0.1:8000/api/session", json={"user": "anna"}
        )).json()["session_id"]
        events = []
        async with http.stream(
            "POST", "http://127.0.0.1:8000/api/chat",
            json={"session_id": session_id, "message": MESSAGE},
        ) as response:
            async for chunk in response.aiter_text():
                for line in chunk.splitlines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))
        print("event types:", [event.get("type") for event in events if event.get("type") != "done"])
        print("reply:", " ".join(event.get("text", "") for event in events if event.get("type") == "reply"))
        print("trace_id:", next((event.get("trace_id") for event in events if event.get("trace_id")), ""))

asyncio.run(main())