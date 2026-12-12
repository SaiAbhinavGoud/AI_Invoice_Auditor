"""Registry aggregator for Google ADK agents (each defined in its own module)."""
from src.agents.extractor_agent import extractor_adk_agent, register_extractor_agent
from src.agents.reporting_agent import register_reporting_agent, reporting_adk_agent
from src.agents.translation_agent import register_translation_agent, translation_adk_agent


def register_adk_agents() -> None:
    register_extractor_agent()
    register_translation_agent()
    register_reporting_agent()


__all__ = [
    "extractor_adk_agent",
    "translation_adk_agent",
    "reporting_adk_agent",
    "register_adk_agents",
]
