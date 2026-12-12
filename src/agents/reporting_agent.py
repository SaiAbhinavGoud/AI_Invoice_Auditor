"""Google ADK Reporting Agent — generates validation reports and recommendations."""
from __future__ import annotations

from google.adk.agents import LlmAgent

from config.settings import settings
from src.a2a.protocol import A2ATaskRequest, A2ATaskResponse, AgentCard, a2a_registry
from src.mcp_servers.invoice_tools import insight_reporter_tool
from src.observability.langfuse_tracer import tracer

reporting_adk_agent = LlmAgent(
    name="ReportingAgent",
    model=settings.litellm_model,
    description="Generates detailed invoice audit reports with discrepancies, missing fields, and recommendations.",
    instruction="Use insight_reporter_tool to produce a structured ValidationReport.",
    tools=[insight_reporter_tool],
)


def handle_reporter(req: A2ATaskRequest) -> A2ATaskResponse:
    with tracer.trace_span("adk:ReportingAgent", agent=reporting_adk_agent.name, framework="GoogleADK"):
        result = insight_reporter_tool(
            translated_invoice=req.payload.get("translated_invoice", {}),
            missing_fields=req.payload.get("missing_fields", []),
            discrepancies=req.payload.get("discrepancies", []),
            rai_flags=req.payload.get("rai_flags", []),
        )
        return A2ATaskResponse(task_id=req.task_id, target_agent=req.target_agent, result=result)


def register_reporting_agent() -> None:
    a2a_registry.register(
        AgentCard(
            name="ReportingAgent",
            description=reporting_adk_agent.description,
            framework="GoogleADK",
            capabilities=["audit_reporting", "recommendations"],
        ),
        handle_reporter,
    )


register_reporting_agent()
