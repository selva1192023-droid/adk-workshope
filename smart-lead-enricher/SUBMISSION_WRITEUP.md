# Submission Write-Up: Smart Lead Enricher

---

## Problem Statement

Sales teams waste 30–40% of their time manually researching leads, piecing together company data from multiple sources, and writing repetitive outreach emails that feel generic. This leads to low reply rates, missed pipeline opportunities, and high SDR (Sales Development Rep) burnout.

**Smart Lead Enricher** solves this by automating the full enrichment and personalization pipeline — from company research to personalized email drafting — while keeping a human in the loop to review and approve every outreach before it's sent.

---

## Solution Architecture

```
User Input (LeadInput: lead_name, company_name, extra_context)
        │
        ▼
┌─────────────────────┐   unsafe   ┌──────────────────────┐
│  security_checkpoint │──────────▶│    security_block    │
│  (PII + injection    │           │  (deny & audit log)  │
│   + spam guard)      │           └──────────────────────┘
└─────────┬───────────┘
          │ safe
          ▼
┌──────────────────────────────────────────────────────────┐
│             orchestrator_agent  (LlmAgent)               │
│   ┌────────────────────────┐  ┌───────────────────────┐  │
│   │   lead_researcher      │  │   email_drafter        │  │
│   │ (company profile,      │  │ (personalized email   │  │
│   │  news, lead score)     │  │  from MCP template)   │  │
│   │  ↕ MCP Tools           │  │  ↕ MCP Tools           │  │
│   └────────────────────────┘  └───────────────────────┘  │
└──────────────────────────┬───────────────────────────────┘
                           │
                           ▼
                ┌──────────────────────┐
                │    human_review ✋    │ ◀─── edit (loop back)
                │  (HITL: approve or   │
                │   request revision)  │
                └──────────┬───────────┘
                           │ approved
                           ▼
                ┌──────────────────────┐
                │    final_output      │
                └──────────────────────┘

MCP Server (stdio)
├── get_company_profile   → used by lead_researcher
├── get_recent_news       → used by lead_researcher
├── score_lead            → used by lead_researcher
└── get_email_template    → used by email_drafter
```

---

## Concepts Used

### ✅ ADK Multi-Agent (Workflow Graph)
- **File:** `app/agent.py`
- Implemented using ADK 2.0's `Workflow` graph API with `@node`-decorated function nodes and `LlmAgent` sub-agents.
- **Orchestrator:** `orchestrator_agent` (LlmAgent) — coordinates research and email drafting via `AgentTool`.
- **Specialist 1:** `lead_researcher` (LlmAgent) — profiles the company using MCP tools.
- **Specialist 2:** `email_drafter` (LlmAgent) — writes personalized emails using MCP templates.
- `ctx.state` carries revision feedback between nodes in the edit loop.
- `AgentTool` is used for orchestrator→sub-agent delegation.

### ✅ MCP Server
- **File:** `app/mcp_server.py`
- Built with `FastMCP` (stdio transport).
- Exposes 4 domain-specific tools:
  - `get_company_profile` — firmographic data lookup
  - `get_recent_news` — company news and signals
  - `score_lead` — lead qualification scoring (0–100)
  - `get_email_template` — proven industry-specific email templates
- Wired into `lead_researcher` and `email_drafter` via `McpToolset` with `StdioConnectionParams`.

### ✅ Security Checkpoint
- **File:** `app/agent.py` → `security_checkpoint()` node
- Sits between `START` and the orchestrator in the workflow graph.
- **PII Scrubbing:** Regex-based detection of email addresses, phone numbers, SSNs, and credit card numbers in all input fields.
- **Prompt Injection Detection:** Keyword detection for 10 known injection patterns (e.g., "ignore instructions", "jailbreak", "system prompt").
- **Domain-specific Rule:** Spam/mass email blast guard — blocks requests containing bulk send signals.
- **Structured Audit Log:** Every scan emits a JSON audit entry with `event`, `severity` (INFO/CRITICAL), `detected_pii`, `violation_reason`, and `input_summary`.

### ✅ Agents CLI
- Scaffolded with: `agents-cli scaffold create smart-lead-enricher --deployment-target agent_runtime --agent adk --yes`
- `GEMINI.md` is present with development guidance.
- Playground runs via: `uv run adk web app --host 127.0.0.1 --port 18081 --reload_agents`

---

## Security Design

| Control | Implementation | Why It Matters |
|---------|---------------|----------------|
| PII Detection | Regex on email, phone, SSN, credit card fields | Prevents accidentally processing or forwarding sensitive personal data through LLM prompts |
| Prompt Injection | Keyword blocklist (10 patterns) | Prevents adversarial inputs from hijacking agent instructions |
| Spam Guard | Bulk email keyword detection | Prevents the agent from being weaponized for mass unsolicited outreach (legal + ethical) |
| Structured Audit Log | JSON log on every request | Full traceability for compliance and incident investigation |
| Route-based Isolation | `safe`/`unsafe` routes in workflow graph | Blocked inputs never reach the LLM or MCP server |

---

## MCP Server Design

| Tool | Purpose | Used By |
|------|---------|---------|
| `get_company_profile` | Returns industry, size, HQ, tech stack, and business focus for a company | `lead_researcher` |
| `get_recent_news` | Returns 2–3 recent headlines and business signals | `lead_researcher` |
| `score_lead` | Computes a 0–100 lead score + qualification tier (Hot/Warm/Cold) based on firmographics and funding | `lead_researcher` |
| `get_email_template` | Returns a proven industry+use-case email template (subject + body) | `email_drafter` |

The MCP server runs as a local subprocess via stdio transport, started automatically when the ADK agent initializes the `McpToolset`.

---

## HITL Flow

The `human_review` node uses ADK's `RequestInput` mechanism to pause the workflow and ask for human approval:

1. **Display:** The research summary and draft email are shown to the reviewer.
2. **Pause:** `RequestInput(interrupt_id="approve_lead")` suspends the workflow until the user responds.
3. **Approve path:** If the response contains `"approve"`, the workflow routes to `final_output`.
4. **Edit path:** Any other response is treated as revision feedback — stored in `ctx.state["feedback"]` — and the workflow loops back to `run_orchestrator` for a new draft.

**Why HITL matters here:** Outbound sales emails represent the company's brand. Automating the draft saves hours but a human must own the final approval before anything goes to a real prospect.

---

## Demo Walkthrough

Refer to the three sample test cases in [README.md](./README.md):

1. **Standard enrichment** (TechBlue / Sarah Chen) — demonstrates the full happy path.
2. **Security block** (injection attempt) — demonstrates the security checkpoint in action.
3. **Revision loop** (Acme Corp / cost reduction) — demonstrates the HITL edit-and-resubmit flow.

---

## Impact / Value Statement

**Who benefits:**
- **SDRs and AEs** — save 2–4 hours per day on manual research and email writing.
- **Sales Managers** — gain auditability and control over outreach quality via HITL review.
- **Companies** — higher reply rates from personalized, research-backed outreach.

**Why it matters:**
AI-assisted lead enrichment is already a $2B+ market. This project demonstrates that it can be built securely, transparently, and with human oversight using open frameworks — not proprietary black boxes. The combination of ADK Workflows, MCP for modular tooling, and a mandatory review gate makes this a production-ready pattern for responsible sales automation.
