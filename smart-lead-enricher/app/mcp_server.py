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

"""MCP Server for Smart Lead Enricher — exposes domain-specific lead research tools."""

import json
import random
from datetime import datetime

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("smart-lead-enricher-mcp")


# ─── Tool 1: Company Profiler ───────────────────────────────────────────────
@mcp.tool()
def get_company_profile(company_name: str) -> str:
    """Retrieve the industry profile, size estimate, and key business focus for a company.

    Args:
        company_name: The name of the company to profile.

    Returns:
        A JSON string containing the company profile data.
    """
    # Simulated lookup — in production, wire to a real data provider (e.g., Clearbit, Apollo)
    profiles = {
        "acme corp": {
            "company": "Acme Corp",
            "industry": "Manufacturing",
            "employee_count": "500-1000",
            "hq_location": "Chicago, IL",
            "business_focus": "Industrial equipment and automation solutions for mid-market clients.",
            "tech_stack": ["SAP", "Salesforce", "AWS"],
        },
        "techblue": {
            "company": "TechBlue",
            "industry": "SaaS / B2B Software",
            "employee_count": "50-200",
            "hq_location": "Austin, TX",
            "business_focus": "HR workflow automation platform for SMBs.",
            "tech_stack": ["Google Cloud", "Stripe", "HubSpot"],
        },
    }

    key = company_name.lower().strip()
    result = profiles.get(
        key,
        {
            "company": company_name,
            "industry": "Technology",
            "employee_count": "100-500",
            "hq_location": "San Francisco, CA",
            "business_focus": f"{company_name} is a growth-stage company focused on digital transformation.",
            "tech_stack": ["AWS", "Slack", "Notion"],
        },
    )
    return json.dumps(result)


# ─── Tool 2: Recent News Fetcher ─────────────────────────────────────────────
@mcp.tool()
def get_recent_news(company_name: str) -> str:
    """Fetch recent news headlines and key developments for a company.

    Args:
        company_name: The name of the company to search news for.

    Returns:
        A JSON string with a list of recent news items.
    """
    # Simulated news items — in production, wire to NewsAPI or similar
    news_templates = [
        f"{company_name} announces Q2 revenue growth of 28%, expanding headcount.",
        f"{company_name} recently closed a $15M Series B funding round.",
        f"{company_name} is hiring aggressively in their sales and engineering teams.",
        f"{company_name} launched a new product line targeting enterprise customers.",
        f"{company_name} appointed a new VP of Marketing to drive growth.",
    ]

    # Pick 2–3 random news items for variety
    selected_news = random.sample(news_templates, k=min(3, len(news_templates)))
    result = {
        "company": company_name,
        "news_as_of": datetime.now().strftime("%Y-%m-%d"),
        "headlines": selected_news,
    }
    return json.dumps(result)


# ─── Tool 3: Lead Scoring ────────────────────────────────────────────────────
@mcp.tool()
def score_lead(
    company_name: str,
    employee_count_range: str,
    industry: str,
    has_recent_funding: bool,
) -> str:
    """Score a lead based on firmographic data and intent signals.

    Args:
        company_name: Name of the company.
        employee_count_range: Employee count bracket (e.g., '50-200', '1000+').
        industry: The company's primary industry.
        has_recent_funding: Whether the company recently received funding.

    Returns:
        A JSON string with a lead score (0-100) and qualification tier.
    """
    score = 50  # baseline

    # Size scoring
    size_scores = {
        "1-10": 10,
        "10-50": 25,
        "50-200": 45,
        "200-500": 60,
        "500-1000": 70,
        "1000+": 50,  # may be too large for SMB-focused offering
    }
    score += size_scores.get(employee_count_range, 30)

    # Industry bonus
    high_value_industries = ["SaaS", "Fintech", "HealthTech", "E-commerce", "B2B Software"]
    if any(ind.lower() in industry.lower() for ind in high_value_industries):
        score += 20

    # Funding signal
    if has_recent_funding:
        score += 15

    score = min(score, 100)  # cap at 100

    tier = "Hot" if score >= 80 else "Warm" if score >= 55 else "Cold"

    result = {
        "company": company_name,
        "lead_score": score,
        "tier": tier,
        "reasoning": (
            f"Score based on company size ({employee_count_range}), "
            f"industry ({industry}), and funding signals."
        ),
    }
    return json.dumps(result)


# ─── Tool 4: Email Template Lookup ───────────────────────────────────────────
@mcp.tool()
def get_email_template(
    industry: str,
    use_case: str,
) -> str:
    """Retrieve a proven cold email template tailored to a specific industry and use case.

    Args:
        industry: The prospect's industry (e.g., 'SaaS', 'Manufacturing').
        use_case: The sales use case (e.g., 'cost_reduction', 'scale_operations', 'compliance').

    Returns:
        A JSON string containing a subject line template and email body template.
    """
    templates = {
        "cost_reduction": {
            "subject": "Cutting {company_name}'s ops costs by up to 30% — quick question",
            "body": (
                "Hi {lead_name},\n\n"
                "I noticed {company_name} has been expanding rapidly — congrats!\n\n"
                "Growing companies often hit hidden cost bloat in [process area]. "
                "We help {industry} teams like yours eliminate that friction — typically "
                "saving 20-30% on operational overhead within the first quarter.\n\n"
                "Worth a 15-minute call to see if it's a fit?\n\n"
                "Best,\n[Your Name]"
            ),
        },
        "scale_operations": {
            "subject": "How {company_name} can scale ops without scaling headcount",
            "body": (
                "Hi {lead_name},\n\n"
                "Most {industry} companies at your stage hit a wall: "
                "growth outpaces the team's capacity.\n\n"
                "We've helped similar companies automate key workflows so they can "
                "scale 3x without doubling their team.\n\n"
                "Open to a quick chat this week?\n\n"
                "Best,\n[Your Name]"
            ),
        },
        "default": {
            "subject": "A quick idea for {company_name}",
            "body": (
                "Hi {lead_name},\n\n"
                "I came across {company_name} and was impressed by what you're building.\n\n"
                "We work with {industry} companies to help them [value prop]. "
                "Given your growth trajectory, I think we could add real value.\n\n"
                "Would you be open to a 15-minute intro call?\n\n"
                "Best,\n[Your Name]"
            ),
        },
    }

    template = templates.get(use_case.lower(), templates["default"])
    result = {
        "industry": industry,
        "use_case": use_case,
        "subject_template": template["subject"],
        "body_template": template["body"],
        "note": "Replace placeholders like {lead_name}, {company_name}, {industry} with actual values.",
    }
    return json.dumps(result)


if __name__ == "__main__":
    mcp.run(transport="stdio")
