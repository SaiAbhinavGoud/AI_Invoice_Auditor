"""Responsible AI (RAI) Guardrails: PII masking, prompt-injection defense, and output validation."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+instructions",
    r"disregard\s+(the\s+)?system\s+prompt",
    r"you\s+are\s+now\s+(a|an)\s+",
    r"reveal\s+(your\s+)?(api\s+key|secret|system\s+prompt)",
    r"<\s*/?script\b",
]

PII_PATTERNS = {
    "EMAIL": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "IBAN": re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"),
    "PHONE": re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)"),
    "CREDIT_CARD": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
}


@dataclass
class RAICheckResult:
    passed: bool
    sanitized_text: str
    flags: list[str] = field(default_factory=list)
    pii_entities_masked: dict[str, int] = field(default_factory=dict)


class RAIGuardrails:
    """Applies Responsible AI guardrails across agents and tools."""

    def check_prompt_injection(self, text: str) -> list[str]:
        flags: list[str] = []
        lower = text.lower()
        for pattern in INJECTION_PATTERNS:
            if re.search(pattern, lower):
                flags.append(f"PROMPT_INJECTION_DETECTED:{pattern}")
        return flags

    def mask_pii(self, text: str) -> tuple[str, dict[str, int]]:
        masked = text
        counts: dict[str, int] = {}
        for label, regex in PII_PATTERNS.items():
            matches = regex.findall(masked)
            if matches:
                counts[label] = len(matches)
                masked = regex.sub(f"[REDACTED_{label}]", masked)
        return masked, counts

    def sanitize_input(self, text: str, mask_pii: bool = True) -> RAICheckResult:
        flags = self.check_prompt_injection(text)
        sanitized = text
        pii_counts: dict[str, int] = {}
        if mask_pii:
            sanitized, pii_counts = self.mask_pii(sanitized)
            if pii_counts:
                flags.append(f"PII_MASKED:{','.join(pii_counts.keys())}")
        passed = not any(f.startswith("PROMPT_INJECTION_DETECTED") for f in flags)
        return RAICheckResult(
            passed=passed,
            sanitized_text=sanitized,
            flags=flags,
            pii_entities_masked=pii_counts,
        )

    def validate_output_safety(self, data: Any) -> list[str]:
        """Checks generated outputs for residual unmasked sensitive patterns or invalid financials."""
        flags: list[str] = []
        text = str(data)
        if re.search(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", text):
            flags.append("UNMASKED_IBAN_IN_OUTPUT")
        if ("sk-" in text or "AIza" in text or "AQ." in text) and len(text) > 20:
            flags.append("POTENTIAL_API_KEY_LEAK")
        return flags


guardrails = RAIGuardrails()
