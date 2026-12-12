"""Google ADK Agents: Extractor Agent, Translation Agent, and Reporting Agent.
Each agent is defined using Google ADK (`LlmAgent`) and registered in the A2A Protocol Registry.
"""
from __future__ import annotations

from google.adk.agents import LlmAgent

from config.settings import settings
from src.a2a.protocol import A2ATaskRequest, A2ATaskResponse, AgentCard, a2a_registry
from src.mcp_servers.invoice_tools import (
    data_harvester_tool,
    insight_reporter_tool,
    lang_bridge_tool,
)
from src.observability.langfuse_tracer import tracer

# Define Google ADK Agents
extractor_adk_agent = LlmAgent(
    name="ExtractorAgent",
    model=settings.litellm_model,
    description="Extracts structured invoice header fields and line items from PDF, DOCX, and image attachments.",
    instruction="Use data_harvester_tool to extract invoice data in any format or language.",
    tools=[data_harvester_tool],
)

translation_adk_agent = LlmAgent(
    name="TranslationAgent",
    model=settings.litellm_model,
    description="Translates extracted multilingual invoice fields and line items into standardized English.",
    instruction="Use lang_bridge_tool to translate extracted invoice data and report translation confidence.",
    tools=[lang_bridge_tool],
)

reporting_adk_agent = LlmAgent(
    name="ReportingAgent",
    model=settings.litellm_model,
    description="Generates detailed invoice audit reports with discrepancies, missing fields, and recommendations.",
    instruction="Use insight_reporter_tool to produce a structured ValidationReport.",
    tools=[insight_reporter_tool],
)


def _handle_extractor(req: A2ATaskRequest) -> A2ATaskResponse:
    with tracer.trace_span("adk:ExtractorAgent", agent=extractor_adk_agent.name, framework="GoogleADK"):
        file_path = req.payload.get("file_path", "")
        result = data_harvester_tool(file_path=file_path)
        return A2ATaskResponse(task_id=req.task_id, target_agent=req.target_agent, result=result)


def _handle_translator(req: A2ATaskRequest) -> A2ATaskResponse:
    with tracer.trace_span("adk:TranslationAgent", agent=translation_adk_agent.name, framework="GoogleADK"):
        extracted = req.payload.get("extracted_invoice", {})
        result = lang_bridge_tool(extracted_invoice=extracted)
        return A2ATaskResponse(task_id=req.task_id, target_agent=req.target_agent, result=result)


def _handle_reporter(req: A2ATaskRequest) -> A2ATaskResponse:
    with tracer.trace_span("adk:ReportingAgent", agent=reporting_adk_agent.name, framework="GoogleADK"):
        result = insight_reporter_tool(
            translated_invoice=req.payload.get("translated_invoice", {}),
            missing_fields=req.payload.get("missing_fields", []),
            discrepancies=req.payload.get("discrepancies", []),
            rai_flags=req.payload.get("rai_flags", []),
        )
        return A2ATaskResponse(task_id=req.task_id, target_agent=req.target_agent, result=result)


def register_adk_agents() -> None:
    a2a_registry.register(
        AgentCard(
            name="ExtractorAgent",
            description=extractor_adk_agent.description,
            framework="GoogleADK",
            capabilities=["invoice_extraction", "ocr", "multimodal"],
        ),
        _handle_extractor,
    )
    a2a_registry.register(
        AgentCard(
            name="TranslationAgent",
            description=translation_adk_agent.description,
            framework="GoogleADK",
            capabilities=["invoice_translation", "multilingual"],
        ),
        _handle_translator,
    )
    a2a_registry.register(
        AgentCard(
            name="ReportingAgent",
            description=reporting_adk_agent.description,
            framework="GoogleADK",
            capabilities=["audit_reporting", "recommendations"],
        ),
        _handle_reporter,
    )


register_adk_agents()
