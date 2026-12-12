"""Google ADK Extractor Agent — extracts structured fields and line items from invoices."""
from __future__ import annotations

from google.adk.agents import LlmAgent

from config.settings import settings
from src.a2a.protocol import A2ATaskRequest, A2ATaskResponse, AgentCard, a2a_registry
from src.mcp_servers.invoice_tools import data_harvester_tool
from src.observability.langfuse_tracer import tracer

extractor_adk_agent = LlmAgent(
    name="ExtractorAgent",
    model=settings.litellm_model,
    description="Extracts structured invoice header fields and line items from PDF, DOCX, and image attachments.",
    instruction="Use data_harvester_tool to extract invoice data in any format or language.",
    tools=[data_harvester_tool],
)


def handle_extractor(req: A2ATaskRequest) -> A2ATaskResponse:
    with tracer.trace_span("adk:ExtractorAgent", agent=extractor_adk_agent.name, framework="GoogleADK"):
        file_path = req.payload.get("file_path", "")
        result = data_harvester_tool(file_path=file_path)
        return A2ATaskResponse(task_id=req.task_id, target_agent=req.target_agent, result=result)


def register_extractor_agent() -> None:
    a2a_registry.register(
        AgentCard(
            name="ExtractorAgent",
            description=extractor_adk_agent.description,
            framework="GoogleADK",
            capabilities=["invoice_extraction", "ocr", "multimodal"],
        ),
        handle_extractor,
    )


register_extractor_agent()
