"""Rule-first evidence sufficiency checks with an optional structured LLM fallback."""

from __future__ import annotations

import re
from collections.abc import Callable
import json
import logging
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from .schemas import RankedChunk

logger = logging.getLogger(__name__)

_CALL_TARGET = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_QUOTED_TARGET = re.compile(r"[`'\"]([A-Za-z_]\w*)[`'\"]")
_CAUSE_TERMS = {
    "why", "cause", "causes", "because", "error", "exception", "fail", "fails",
    "failure", "401", "403", "500", "return", "returns", "dependency", "depends",
    "caller", "callee", "import", "uses", "used",
}


class SufficiencyAssessment(BaseModel):
    evidence_sufficient: bool | None
    confidence: Literal["high", "medium", "low"]
    evidence_state: Literal["sufficient", "insufficient", "uncertain"]
    missing_information: list[str] = Field(default_factory=list)
    requested_symbols: list[str] = Field(default_factory=list)
    requested_files: list[str] = Field(default_factory=list)
    contradictory_evidence: list[str] = Field(default_factory=list)
    rationale: str
    assessed_by: Literal["rules", "llm"] = "rules"


class SufficiencyLLMDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_sufficient: bool
    confidence: Literal["high", "medium", "low"]
    evidence_state: Literal["sufficient", "insufficient"]
    missing_information: list[str]
    requested_symbols: list[str]
    requested_files: list[str]
    contradictory_evidence: list[str]
    rationale: str


LLMSufficiencyChecker = Callable[[str, list[RankedChunk], SufficiencyAssessment], SufficiencyAssessment | dict]


def _target_symbols(query: str) -> list[str]:
    found = _QUOTED_TARGET.findall(query) + _CALL_TARGET.findall(query)
    return list(dict.fromkeys(found))


def _canonical(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


class EvidenceSufficiencyChecker:
    """Check target, implementation, and dependencies before an optional LLM call."""

    def __init__(
        self,
        llm_checker: LLMSufficiencyChecker | None = None,
        *,
        enable_llm_fallback: bool = True,
    ):
        self.llm_checker = llm_checker
        self.enable_llm_fallback = enable_llm_fallback
        self.input_tokens = 0
        self.output_tokens = 0
        self.cached_input_tokens = 0
        self.api_calls = 0
        self.usage_estimated = False
        self.usage_callback = None

    def reset_usage(self) -> None:
        self.input_tokens = self.output_tokens = self.cached_input_tokens = self.api_calls = 0
        self.usage_estimated = False

    def _openai_fallback(
        self, query: str, evidence: list[RankedChunk], rule_assessment: SufficiencyAssessment
    ) -> SufficiencyAssessment | None:
        secret = settings.openai_api_key
        api_key = secret.get_secret_value() if secret else None
        if not api_key:
            return None
        from openai import OpenAI

        evidence_payload = [
            {
                "file": item.chunk.file_path,
                "lines": f"{item.chunk.start_line}-{item.chunk.end_line}",
                "symbol": item.chunk.symbol_name,
                "dependency_reason": item.expansion_reason,
                "source": item.chunk.source_code[:5000],
            }
            for item in evidence[:10]
        ]
        client = OpenAI(
            api_key=api_key,
            timeout=settings.embedding_timeout_seconds,
            max_retries=0,
        )
        call_number = self.api_calls + 1
        started = perf_counter()
        callback = self.usage_callback
        if callback:
            callback({"stage": "sufficiency_check", "attempt_number": call_number,
                      "status": "started", "model_name": settings.sufficiency_model})
        try:
            response = client.chat.completions.create(
                model=settings.sufficiency_model,
                messages=[
                {
                    "role": "system",
                    "content": (
                        "Decide whether the supplied repository code is sufficient to answer the developer query. "
                        "Use only the supplied code. Identify missing symbols/files and contradictions. "
                        "If unsure, mark insufficient and explain the gap."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "query": query,
                            "rule_assessment": rule_assessment.model_dump(),
                            "evidence": evidence_payload,
                        }
                    ),
                },
                ],
                response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "evidence_sufficiency",
                    "strict": True,
                    "schema": SufficiencyLLMDecision.model_json_schema(),
                },
                },
            )
        except Exception as exc:
            if callback:
                callback({"stage": "sufficiency_check", "attempt_number": call_number,
                          "status": "failed", "model_name": settings.sufficiency_model,
                          "latency_ms": (perf_counter() - started) * 1000,
                          "error_message": type(exc).__name__})
            raise
        self.api_calls += 1
        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None) if usage else None
        completion_tokens = getattr(usage, "completion_tokens", None) if usage else None
        cached_tokens = 0
        if isinstance(prompt_tokens, int) and isinstance(completion_tokens, int):
            self.input_tokens += prompt_tokens
            self.output_tokens += completion_tokens
            details = getattr(usage, "prompt_tokens_details", None)
            cached_tokens = getattr(details, "cached_tokens", 0) if details else 0
            if isinstance(cached_tokens, int):
                self.cached_input_tokens += cached_tokens
        else:
            from app.services.retrieval.context_selector import estimate_tokens
            prompt_estimate = estimate_tokens(json.dumps({"query": query, "evidence": evidence_payload}))
            self.input_tokens += prompt_estimate
            content_for_estimate = response.choices[0].message.content or ""
            output_estimate = estimate_tokens(content_for_estimate)
            self.output_tokens += output_estimate
            self.usage_estimated = True
        if isinstance(prompt_tokens, int):
            prompt_estimate = prompt_tokens
        if isinstance(completion_tokens, int):
            output_estimate = completion_tokens
        content = response.choices[0].message.content
        if callback:
            callback({
                "stage": "sufficiency_check", "attempt_number": call_number,
                "status": "completed", "model_name": settings.sufficiency_model,
                "input_tokens": prompt_estimate,
                "cached_input_tokens": cached_tokens,
                "output_tokens": output_estimate,
                "usage_estimated": not (isinstance(prompt_tokens, int) and isinstance(completion_tokens, int)),
                "latency_ms": (perf_counter() - started) * 1000,
                "provider_request_id": getattr(response, "_request_id", None),
            })
        if not content:
            return None
        decision = SufficiencyLLMDecision.model_validate_json(content)
        return SufficiencyAssessment(**decision.model_dump(), assessed_by="llm")

    def rule_based_check(self, query: str, evidence: list[RankedChunk]) -> SufficiencyAssessment:
        targets = _target_symbols(query)
        files = list(dict.fromkeys(item.chunk.file_path for item in evidence))
        if not evidence:
            return SufficiencyAssessment(
                evidence_sufficient=False,
                confidence="high",
                evidence_state="insufficient",
                missing_information=["No repository code was retrieved."],
                requested_symbols=targets,
                rationale="There is no code evidence to support an answer.",
            )

        implementations = [
            item for item in evidence
            if item.chunk.chunk_type in {"function", "function_subchunk", "class"}
            and bool(item.chunk.source_code.strip())
        ]
        if not implementations:
            return SufficiencyAssessment(
                evidence_sufficient=False,
                confidence="high",
                evidence_state="insufficient",
                missing_information=["Implementation code for a function, method, or class."],
                requested_symbols=targets,
                requested_files=files,
                rationale="Retrieved evidence does not contain a non-empty implementation chunk.",
            )

        matched_targets = [
            target for target in targets
            if any(
                _canonical(target) in {
                    _canonical(item.chunk.symbol_name or ""),
                    _canonical(item.chunk.class_name or ""),
                }
                for item in evidence
            )
        ]
        missing_targets = [target for target in targets if target not in matched_targets]
        if missing_targets:
            return SufficiencyAssessment(
                evidence_sufficient=False,
                confidence="high",
                evidence_state="insufficient",
                missing_information=[f"Code for target symbol `{target}`." for target in missing_targets],
                requested_symbols=missing_targets,
                requested_files=files,
                rationale="The query names a target symbol that is absent from retrieved metadata.",
            )

        query_terms = {term.lower() for term in re.findall(r"[A-Za-z0-9_]+", query) if len(term) > 1}
        needs_behavior_context = bool(query_terms & _CAUSE_TERMS)
        has_dependencies = any(item.expansion_reason is not None for item in evidence)
        if needs_behavior_context and len(evidence) == 1 and not has_dependencies:
            return SufficiencyAssessment(
                evidence_sufficient=None,
                confidence="low",
                evidence_state="uncertain",
                missing_information=["Relevant callers, callees, or imported implementation context."],
                requested_symbols=targets,
                requested_files=files,
                rationale="One implementation chunk was found, but the query asks about behavior or failure and no related dependency evidence is present.",
            )

        return SufficiencyAssessment(
            evidence_sufficient=True,
            confidence="medium" if needs_behavior_context else "high",
            evidence_state="sufficient",
            requested_symbols=targets,
            requested_files=files,
            rationale="A named target, when present, and non-empty implementation evidence are available.",
        )

    def assess(
        self,
        query: str,
        evidence: list[RankedChunk],
        *,
        allow_llm: bool = True,
    ) -> SufficiencyAssessment:
        assessment = self.rule_based_check(query, evidence)
        if assessment.evidence_state != "uncertain" or not allow_llm or not self.enable_llm_fallback:
            return assessment
        checker = self.llm_checker or self._openai_fallback
        try:
            response = checker(query, evidence, assessment)
        except Exception as exc:
            logger.warning("Sufficiency check failed with %s; keeping rule-based uncertainty.", type(exc).__name__)
            return assessment
        if response is None:
            return assessment
        if isinstance(response, SufficiencyAssessment):
            response = response.model_copy(update={"assessed_by": "llm"})
        else:
            response = SufficiencyAssessment.model_validate({**response, "assessed_by": "llm"})
        return response
