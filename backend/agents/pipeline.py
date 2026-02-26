"""
Multi-agent pipeline: Generator → Reviewer → Validator (compile).

Each agent is an async call to the Ollama LLM (or pure code for the Validator).
The pipeline is an async generator that yields structured SSE-compatible events.
"""
import asyncio
import json
import logging
import re
import time
from itertools import count
from typing import AsyncGenerator
from uuid import uuid4

import httpx

from config import settings
from services.compiler import compile_solidity_async


# Serialize LLM calls so all logical agents share one active Ollama runner.
OLLAMA_REQUEST_LOCK = asyncio.Lock()
_OLLAMA_REQUEST_COUNTER = count(1)
logger = logging.getLogger("ai-chain-contract.pipeline")

# ── System prompts ────────────────────────────────────────────────────────────

GENERATOR_SYSTEM = """You are a world-class Solidity smart contract engineer.

Your job: write complete, secure, gas-efficient Solidity contracts.

HARD RULES:
- No external imports. Implement everything inline (no OpenZeppelin, no imports at all).
- Use SPDX-License-Identifier: MIT
- Use pragma solidity ^0.8.20
- Solidity 0.8.x has built-in overflow protection — do NOT use SafeMath.
- Implement reentrancy guard inline as a modifier if needed.
- Emit events for every state-changing operation.
- Use custom errors (revert MyError()) instead of require strings.
- Write NatSpec comments on all public functions.

OUTPUT FORMAT — respond with ONLY valid JSON, no markdown, no explanation outside JSON:
{
  "source_code": "<complete Solidity source as a single escaped string>",
  "contract_name": "<PascalCase main contract name>",
  "explanation": "<2-3 sentences describing the contract design>",
  "test_code": "<Foundry test contract as escaped string, or empty string>"
}"""

REVIEWER_SYSTEM = """You are a senior Solidity security auditor with 10 years of experience.

Review the given contract for:
1. Reentrancy vulnerabilities
2. Access control issues (missing onlyOwner, missing modifiers)
3. Integer overflow / underflow
4. Gas inefficiency (unbounded loops, wasteful storage)
5. Missing events on state changes
6. Improper use of block.timestamp or block.number
7. Business logic flaws
8. Contract size (should not be excessively large)

OUTPUT FORMAT — respond with ONLY valid JSON, no markdown:
{
  "approved": <true|false>,
  "feedback": "<specific actionable changes required, or LGTM if approved>",
  "issues": [{"severity": "<low|medium|high|critical>", "description": "<issue>"}]
}

Be concise. If the contract is good, set approved=true and feedback="LGTM"."""


# ── Ollama helpers ────────────────────────────────────────────────────────────

async def _ollama_chat(
    messages: list,
    temperature: float = 0.3,
    agent: str = "unknown",
    pipeline_id: str = "n/a",
    iteration: int = 0,
) -> str:
    """Call Ollama chat API, return raw content string."""
    request_id = next(_OLLAMA_REQUEST_COUNTER)
    payload = {
        "model": settings.OLLAMA_MODEL,
        "messages": messages,
        "format": "json",
        "stream": False,
        "keep_alive": settings.OLLAMA_KEEP_ALIVE,
        "options": {
            "temperature": temperature,
            "num_ctx": settings.OLLAMA_CONTEXT_LENGTH,
        },
    }
    wait_started = time.perf_counter()
    logger.info(
        "pipeline=%s iter=%s agent=%s ollama_req=%s waiting_lock model=%s",
        pipeline_id,
        iteration,
        agent,
        request_id,
        settings.OLLAMA_MODEL,
    )
    async with OLLAMA_REQUEST_LOCK:
        wait_ms = (time.perf_counter() - wait_started) * 1000
        logger.info(
            "pipeline=%s iter=%s agent=%s ollama_req=%s lock_acquired wait_ms=%.1f",
            pipeline_id,
            iteration,
            agent,
            request_id,
            wait_ms,
        )
        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
            try:
                resp = await client.post(f"{settings.OLLAMA_URL}/api/chat", json=payload)
                resp.raise_for_status()
                duration_ms = (time.perf_counter() - started) * 1000
                logger.info(
                    "pipeline=%s iter=%s agent=%s ollama_req=%s completed status=%s duration_ms=%.1f",
                    pipeline_id,
                    iteration,
                    agent,
                    request_id,
                    resp.status_code,
                    duration_ms,
                )
                return resp.json()["message"]["content"]
            except Exception:
                duration_ms = (time.perf_counter() - started) * 1000
                logger.exception(
                    "pipeline=%s iter=%s agent=%s ollama_req=%s failed duration_ms=%.1f",
                    pipeline_id,
                    iteration,
                    agent,
                    request_id,
                    duration_ms,
                )
                raise


def _parse_json(content: str) -> dict:
    """Parse JSON from LLM output, with fallback for wrapped content."""
    content = content.strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass
    # Try to find a JSON object anywhere in the response
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    raise ValueError(f"Cannot parse JSON from LLM response: {content[:300]}")


# ── Pipeline ──────────────────────────────────────────────────────────────────

async def run_pipeline(
    prompt: str,
    max_iterations: int = 5,
) -> AsyncGenerator[dict, None]:
    """
    Main multi-agent pipeline as an async generator.

    Yields dicts with `type` field — designed for direct SSE serialisation:
      agent_start    — agent begins
      agent_done     — agent finished, `data` contains result
      agent_error    — agent encountered an error
      iteration_retry — pipeline looping back
      pipeline_complete — success, `data` has source_code/abi/bytecode
      pipeline_failed   — all iterations exhausted
    """
    pipeline_id = uuid4().hex[:8]
    logger.info(
        "pipeline=%s started prompt_len=%s max_iterations=%s model=%s",
        pipeline_id,
        len(prompt),
        max_iterations,
        settings.OLLAMA_MODEL,
    )

    source_code = ""
    contract_name = "Contract"
    test_code = ""
    explanation = ""
    review_feedback = ""
    compile_errors: list[str] = []

    for iteration in range(1, max_iterations + 1):

        # ── GENERATOR ──────────────────────────────────────────────────────
        yield {
            "type": "agent_start",
            "agent": "generator",
            "iteration": iteration,
            "message": f"Generating Solidity contract… (iteration {iteration}/{max_iterations})",
        }

        user_msg = f"Create a Solidity smart contract for: {prompt}"
        if review_feedback:
            user_msg += f"\n\nREVIEWER FEEDBACK — fix all of these:\n{review_feedback}"
        if compile_errors:
            user_msg += (
                "\n\nCOMPILATION ERRORS — fix all of these:\n"
                + "\n".join(compile_errors)
            )
        if iteration > 1:
            user_msg += f"\n\n[Attempt {iteration} of {max_iterations}]"

        try:
            raw = await _ollama_chat(
                [
                    {"role": "system", "content": GENERATOR_SYSTEM},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0.4,
                agent="generator",
                pipeline_id=pipeline_id,
                iteration=iteration,
            )
            gen = _parse_json(raw)
            source_code = gen.get("source_code", "").strip()
            contract_name = gen.get("contract_name", "Contract").strip()
            test_code = gen.get("test_code", "").strip()
            explanation = gen.get("explanation", "").strip()
        except Exception as exc:
            yield {
                "type": "agent_error",
                "agent": "generator",
                "iteration": iteration,
                "message": f"Generator error: {exc}",
            }
            continue

        if not source_code:
            yield {
                "type": "agent_error",
                "agent": "generator",
                "iteration": iteration,
                "message": "Generator returned empty source code",
            }
            continue

        yield {
            "type": "agent_done",
            "agent": "generator",
            "iteration": iteration,
            "data": {
                "source_code": source_code,
                "contract_name": contract_name,
                "explanation": explanation,
                "test_code": test_code,
            },
        }

        # ── REVIEWER ───────────────────────────────────────────────────────
        yield {
            "type": "agent_start",
            "agent": "reviewer",
            "iteration": iteration,
            "message": "Reviewing code quality and security…",
        }

        approved = True
        review_feedback_text = "Reviewer unavailable — proceeding to compile"
        issues: list = []

        try:
            raw = await _ollama_chat(
                [
                    {"role": "system", "content": REVIEWER_SYSTEM},
                    {
                        "role": "user",
                        "content": (
                            f"Review this Solidity contract and respond with JSON only:\n\n"
                            f"```solidity\n{source_code}\n```"
                        ),
                    },
                ],
                temperature=0.1,
                agent="reviewer",
                pipeline_id=pipeline_id,
                iteration=iteration,
            )
            rev = _parse_json(raw)
            approved = bool(rev.get("approved", True))
            review_feedback_text = rev.get("feedback", "No feedback")
            issues = rev.get("issues", [])
        except Exception as exc:
            yield {
                "type": "agent_error",
                "agent": "reviewer",
                "iteration": iteration,
                "message": f"Reviewer error (non-fatal): {exc}",
            }

        yield {
            "type": "agent_done",
            "agent": "reviewer",
            "iteration": iteration,
            "data": {
                "approved": approved,
                "feedback": review_feedback_text,
                "issues": issues,
            },
        }

        if not approved:
            review_feedback = review_feedback_text
            compile_errors = []
            yield {
                "type": "iteration_retry",
                "iteration": iteration,
                "message": f"Reviewer rejected — regenerating… ({iteration}/{max_iterations})",
            }
            continue

        # ── VALIDATOR (compiler) ───────────────────────────────────────────
        yield {
            "type": "agent_start",
            "agent": "validator",
            "iteration": iteration,
            "message": f"Compiling {contract_name}.sol with solc…",
        }

        compile_result = await compile_solidity_async(source_code, contract_name)

        yield {
            "type": "agent_done",
            "agent": "validator",
            "iteration": iteration,
            "data": compile_result,
        }

        if compile_result["valid"]:
            logger.info(
                "pipeline=%s succeeded iteration=%s contract=%s",
                pipeline_id,
                iteration,
                compile_result["contract_name"],
            )
            yield {
                "type": "pipeline_complete",
                "data": {
                    "source_code": source_code,
                    "test_code": test_code,
                    "contract_name": compile_result["contract_name"],
                    "explanation": explanation,
                    "abi": compile_result["abi"],
                    "bytecode": compile_result["bytecode"],
                    "warnings": compile_result["warnings"],
                },
            }
            return

        # Compile failed — feed errors back to generator
        compile_errors = compile_result["errors"]
        review_feedback = ""
        yield {
            "type": "iteration_retry",
            "iteration": iteration,
            "message": f"Compilation failed — fixing… ({iteration}/{max_iterations})",
        }

    # All iterations exhausted
    logger.warning("pipeline=%s failed after %s iterations", pipeline_id, max_iterations)
    yield {
        "type": "pipeline_failed",
        "data": {
            "message": f"Pipeline failed after {max_iterations} iterations.",
            "last_source_code": source_code,
            "last_errors": compile_errors,
        },
    }
