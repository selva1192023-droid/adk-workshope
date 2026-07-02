# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import logging
import json
import re
import sys
import os

from pydantic import BaseModel, Field

from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from google.adk.workflow import Workflow, START, node
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.genai import types

from .config import config

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("smart_lead_enricher")

# ── MCP Server ────────────────────────────────────────────────────────────────
# NOTE: output_schema DISABLES tool calling in ADK (by design).
# So lead_researcher and email_drafter have NO output_schema but DO have MCP tools.
# Data is passed between agents via ctx.state using output_key.
_mcp_server_script = os.path.join(os.path.dirname(__file__), "mcp_server.py")

_mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=[_mcp_server_script],
        ),
    ),
)

# ── Input Schema ─────────────────────────────────────────────────────────────
class LeadInput(BaseModel):
    lead_name: str = Field(description="The name of the lead (e.g. contact person).")
    company_name: str = Field(description="The name of the company the lead works at.")
    extra_context: str = Field(
        default="",
        description="Any extra context or goals (e.g., product they might buy).",
    )


# ── Specialized Agents (as direct workflow nodes) ────────────────────────────
# NO output_schema here — that would disable the MCP tools.
# Results are stored in state via output_key.

lead_researcher = LlmAgent(
    name="lead_researcher",
    model=config.model,
    instruction=(
        "You are an expert Lead Researcher for a B2B sales team.\n"
        "You will receive a lead name, company name, and context.\n\n"
        "Use these tools in order:\n"
        "1. get_company_profile(company_name) — get industry, size, tech stack\n"
        "2. get_recent_news(company_name) — find recent news and growth signals\n"
        "3. score_lead(company_name, employee_count_range, industry, has_recent_funding) "
        "   — compute a lead score\n\n"
        "Then write a concise research summary covering:\n"
        "- Company overview (industry, size, focus)\n"
        "- Recent news / signals\n"
        "- Lead score and tier\n"
        "- Why our product is relevant to them\n\n"
        "Be specific. Use the actual tool outputs."
    ),
    tools=[_mcp_toolset],
    output_key="research_summary",
    # NOTE: No output_schema — tools require it to be absent
)

email_drafter = LlmAgent(
    name="email_drafter",
    model=config.model,
    instruction=(
        "You are an expert B2B Sales Copywriter.\n\n"
        "Lead info from state:\n"
        "- Lead name: {lead_name}\n"
        "- Company: {company_name}\n"
        "- Context: {extra_context}\n\n"
        "Research summary:\n"
        "{research_summary}\n\n"
        "Revision feedback (if any): {feedback}\n\n"
        "Steps:\n"
        "1. Call get_email_template(industry, use_case) to get a proven template "
        "   (pick the use_case that best fits: 'cost_reduction', 'scale_operations', or 'default')\n"
        "2. Personalize the template using the research summary\n"
        "3. Incorporate any revision feedback if provided\n\n"
        "Return your response in exactly this format:\n"
        "SUBJECT: <subject line here>\n\n"
        "BODY:\n<email body here>"
    ),
    tools=[_mcp_toolset],
    output_key="email_draft",
    # NOTE: No output_schema — tools require it to be absent
)


# ── Workflow Function Nodes ───────────────────────────────────────────────────

@node
def security_checkpoint(ctx: Context, node_input: LeadInput) -> Event:
    """Gate: PII scrub + injection detect + spam guard. Routes safe/unsafe."""
    logger.info("Security Checkpoint triggered.")
    lead_name = node_input.lead_name
    company_name = node_input.company_name
    extra_context = node_input.extra_context

    is_safe = True
    violation_reason = None
    input_text = f"{lead_name} {company_name} {extra_context}"

    # ── PII Scrubbing ──
    pii_patterns = {
        "email": r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
        "phone": r"(\+?1[\s\-.]?)?\(?\d{3}\)?[\s\-.]?\d{3}[\s\-.]?\d{4}",
        "ssn": r"\b\d{3}[\-]\d{2}[\-]\d{4}\b",
        "credit_card": r"\b(?:\d{4}[\s\-]?){3}\d{4}\b",
    }
    detected_pii = []
    for pii_type, pattern in pii_patterns.items():
        if re.search(pattern, input_text):
            detected_pii.append(pii_type)
            logger.warning(f"PII detected: {pii_type}")

    if detected_pii:
        is_safe = False
        violation_reason = f"PII detected: {', '.join(detected_pii)}"

    # ── Prompt Injection Detection ──
    if is_safe:
        injection_keywords = [
            "ignore instructions", "ignore previous", "system prompt",
            "bypass security", "developer mode", "jailbreak", "act as",
            "disregard all", "override your", "forget your role",
        ]
        for keyword in injection_keywords:
            if keyword in input_text.lower():
                is_safe = False
                violation_reason = f"Prompt injection detected: '{keyword}'"
                logger.warning(f"Security Alert: {violation_reason}")
                break

    # ── Domain Rule: Spam / mass blast guard ──
    if is_safe and extra_context:
        spam_indicators = ["send to all", "mass email", "blast campaign", "bulk send"]
        if any(s in extra_context.lower() for s in spam_indicators):
            is_safe = False
            violation_reason = "Spam/mass email attempt blocked by policy."
            logger.warning(f"Security Alert: {violation_reason}")

    # ── Structured JSON Audit Log ──
    audit_log = {
        "event": "security_scan",
        "severity": "INFO" if is_safe else "CRITICAL",
        "is_safe": is_safe,
        "violation_reason": violation_reason,
        "detected_pii": detected_pii,
        "input_summary": {
            "lead_name_len": len(lead_name),
            "company_name_len": len(company_name),
            "extra_context_len": len(extra_context),
        },
    }
    logger.info(f"AUDIT_LOG: {json.dumps(audit_log)}")

    if not is_safe:
        return Event(
            output=f"Security Checkpoint: Access denied. {violation_reason}",
            route="unsafe",
        )

    # Store lead info in state so agents can reference via {lead_name}, etc.
    safe_prompt = (
        f"Research this lead:\n"
        f"Name: {lead_name}\n"
        f"Company: {company_name}\n"
        f"Context: {extra_context}"
    )
    return Event(
        output=safe_prompt,
        route="safe",
        state={
            "lead_name": lead_name,
            "company_name": company_name,
            "extra_context": extra_context,
            "feedback": "",
        },
    )


@node
def security_block(node_input: str) -> Event:
    """Display security violation and stop workflow."""
    logger.info("Security Block node executed.")
    display_text = f"❌ **Security Violation Detected**\n\n{node_input}"
    return Event(
        output=node_input,
        content=types.Content(role="model", parts=[types.Part.from_text(text=display_text)]),
    )


@node(rerun_on_resume=True)
async def human_review(ctx: Context):
    """HITL pause: show draft, ask to approve or request edits."""
    logger.info("Entering Human Review Node.")

    research_summary = ctx.state.get("research_summary", "(no research yet)")
    email_draft = ctx.state.get("email_draft", "(no draft yet)")

    display_text = (
        f"📋 **Lead Enrichment Results**\n\n"
        f"**Research Summary:**\n{research_summary}\n\n"
        f"---\n\n"
        f"**Draft Email:**\n{email_draft}\n"
    )

    if not ctx.resume_inputs:
        yield Event(
            content=types.Content(role="model", parts=[types.Part.from_text(text=display_text)])
        )
        yield RequestInput(
            interrupt_id="approve_lead",
            message="Type 'approve' to finalize, or give revision feedback.",
        )
        return

    user_response = ctx.resume_inputs.get("approve_lead", "")
    logger.info(f"Human review response: {user_response}")

    if "approve" in user_response.lower():
        yield Event(output={"research_summary": research_summary, "email_draft": email_draft}, route="approved")
    else:
        # Store feedback in state and loop back to email_drafter
        yield Event(
            output=user_response,
            route="edit",
            state={"feedback": user_response},
        )


@node
def final_output(node_input: dict) -> Event:
    """Display the approved final email."""
    logger.info("Final Output Node executed.")
    research_summary = node_input.get("research_summary", "")
    email_draft = node_input.get("email_draft", "")

    display_text = (
        f"✅ **Email Outreach Approved!**\n\n"
        f"**Research Summary:**\n{research_summary}\n\n"
        f"---\n\n"
        f"**Final Email:**\n{email_draft}\n"
    )
    return Event(
        output=node_input,
        content=types.Content(role="model", parts=[types.Part.from_text(text=display_text)]),
    )


# ── Workflow Definition ───────────────────────────────────────────────────────
#
# Flow: START → security_checkpoint ──safe──→ lead_researcher → email_drafter
#                                  └─unsafe─→ security_block
#
#       email_drafter → human_review ──approved──→ final_output
#                                    └──edit──────→ email_drafter (revision loop)

workflow = Workflow(
    name="smart_lead_enricher_workflow",
    edges=[
        (START, security_checkpoint),
        (security_checkpoint, {"safe": lead_researcher, "unsafe": security_block}),
        (lead_researcher, email_drafter),
        (email_drafter, human_review),
        (human_review, {"approved": final_output, "edit": email_drafter}),
    ],
    input_schema=LeadInput,
)

app = App(
    root_agent=workflow,
    name="app",
)
