"""FastAPI A2A Server exposing /.well-known/agent.json and /a2a/tasks/send."""
from fastapi import FastAPI
from src.a2a.protocol import A2ATaskRequest, A2ATaskResponse, a2a_registry
import src.agents.adk_agents  # noqa: F401  # Ensures ADK agents register on startup

app = FastAPI(title="AI Invoice Auditor A2A Gateway", version="1.0.0")


@app.get("/.well-known/agent.json")
def agent_cards() -> dict:
    return {"agents": [c.model_dump() for c in a2a_registry.discover()]}


@app.post("/a2a/tasks/send", response_model=A2ATaskResponse)
def send_task(request: A2ATaskRequest) -> A2ATaskResponse:
    return a2a_registry.invoke(request)
