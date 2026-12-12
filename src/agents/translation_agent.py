"""Google ADK Translation Agent — translates multilingual invoice data into English."""
from __future__ import annotations

from google.adk.agents import LlmAgent

from config.settings import settings
from src.a2a.protocol import A2ATaskRequest, A2ATaskResponse, AgentCard, a2a_registry
from src.mcp_servers.invoice_tools import lang_bridge_tool
from src.observability.langfuse_tracer import tracer

translation_adk_agent = LlmAgent(
    name="TranslationAgent",
    model=settings.litellm_model,
    description="Translates extracted multilingual invoice fields and line items into standardized English.",
    instruction="Use lang_bridge_tool to translate extracted invoice data and report translation confidence.",
    tools=[lang_bridge_tool],
)


def handle_translator(req: A2ATaskRequest) -> A2ATaskResponse:
    with tracer.trace_span("adk:TranslationAgent", agent=translation_adk_agent.name, framework="GoogleADK"):
        extracted = req.payload.get("extracted_invoice", {})
        result = lang_bridge_tool(extracted_invoice=extracted)
        return A2ATaskResponse(task_id=req.task_id, target_agent=req.target_agent, result=result)


def register_translation_agent() -> None:
    a2a_registry.register(
        AgentCard(
            name="TranslationAgent",
            description=translation_adk_agent.description,
            framework="GoogleADK",
            capabilities=["invoice_translation", "multilingual"],
        ),
        handle_translator,
    )


register_translation_agent()
