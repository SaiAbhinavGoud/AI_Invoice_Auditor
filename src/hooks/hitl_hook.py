"""Human-in-the-Loop (HITL) checkpoint hook."""
from __future__ import annotations

from src.agents.state import AuditorState
from src.hooks.lifecycle_hooks import with_lifecycle_hooks


@with_lifecycle_hooks("hook:HITLReview", agent_name="hitl_review_hook", framework="Hook")
def hitl_review_hook(state: AuditorState) -> AuditorState:
    """Applies human reviewer approval/rejection and feedback to the audit report."""
    report = dict(state.get("report", {}))
    decision = state.get("hitl_decision")
    feedback = state.get("hitl_feedback")
    if decision:
        report["hitl_status"] = decision
        if decision == "APPROVED":
            report["recommendation"] = "APPROVE"
        elif decision == "REJECTED":
            report["recommendation"] = "REJECT"
    if feedback:
        report["hitl_feedback"] = feedback
    return {"report": report}
