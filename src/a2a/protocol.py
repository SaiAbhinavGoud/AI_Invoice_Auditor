"""Agent-to-Agent (A2A) Protocol models, discovery registry, and invocation client."""
from __future__ import annotations

import uuid
from typing import Any, Callable, Literal, Optional

import httpx
from pydantic import BaseModel, Field

from src.observability.langfuse_tracer import tracer
from src.rai.guardrails import guardrails


class AgentCard(BaseModel):
    name: str
    description: str
    framework: Literal["GoogleADK", "LangGraph"]
    version: str = "1.0.0"
    capabilities: list[str] = Field(default_factory=list)
    endpoint: str = "/a2a/tasks/send"


class A2ATaskRequest(BaseModel):
    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    sender_agent: str
    target_agent: str
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)


class A2ATaskResponse(BaseModel):
    task_id: str
    target_agent: str
    status: Literal["COMPLETED", "FAILED"] = "COMPLETED"
    result: dict[str, Any] = Field(default_factory=dict)
    rai_flags: list[str] = Field(default_factory=list)
    error: Optional[str] = None


class A2ARegistry:
    """In-process & HTTP A2A discovery registry for cross-framework agent communication."""

    def __init__(self) -> None:
        self._cards: dict[str, AgentCard] = {}
        self._handlers: dict[str, Callable[[A2ATaskRequest], A2ATaskResponse]] = {}

    def register(
        self,
        card: AgentCard,
        handler: Callable[[A2ATaskRequest], A2ATaskResponse],
    ) -> None:
        self._cards[card.name] = card
        self._handlers[card.name] = handler

    def discover(self, capability: Optional[str] = None) -> list[AgentCard]:
        cards = list(self._cards.values())
        if capability:
            cards = [c for c in cards if capability in c.capabilities]
        return cards

    def get_card(self, agent_name: str) -> Optional[AgentCard]:
        return self._cards.get(agent_name)

    def invoke(self, request: A2ATaskRequest, remote_base_url: Optional[str] = None) -> A2ATaskResponse:
        with tracer.trace_span(
            name=f"a2a:{request.sender_agent}->{request.target_agent}",
            agent=request.target_agent,
            framework="A2A",
            metadata={"action": request.action, "task_id": request.task_id},
        ):
            safety_flags = guardrails.validate_output_safety(request.payload)
            if remote_base_url:
                with httpx.Client(timeout=30.0) as client:
                    resp = client.post(f"{remote_base_url}/a2a/tasks/send", json=request.model_dump())
                    resp.raise_for_status()
                    return A2ATaskResponse(**resp.json())

            handler = self._handlers.get(request.target_agent)
            if not handler:
                return A2ATaskResponse(
                    task_id=request.task_id,
                    target_agent=request.target_agent,
                    status="FAILED",
                    error=f"Agent '{request.target_agent}' not found in A2A registry.",
                )
            response = handler(request)
            response.rai_flags.extend(safety_flags)
            return response


a2a_registry = A2ARegistry()
