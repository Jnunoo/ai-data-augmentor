"""
AI Data Augmentor
=================
An agentic company data enricher. It reads a CSV of company names and, for each
one, uses a web-search-capable LLM to find the headquarters location, main phone
number, and official website. The model decides how to search, judges whether
what it found is trustworthy, re-searches when its confidence is low, reasons
about ambiguous names, and marks a field "unverified" instead of guessing.

Design intent (per the assignment): this is an AGENT, not a scraper. We tell the
model WHAT we want, not HOW to get it. The search strategy, the trustworthiness
judgment, and the stop condition all live inside the model's reasoning loop.

Usage:
    export ANTHROPIC_API_KEY=sk-ant-...
    python enrich_companies.py --input companies.csv --output companies_enriched.csv

Requires: anthropic>=0.40, python-dotenv (optional, for a local .env)
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from dataclasses import dataclass, asdict

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

from anthropic import Anthropic

MODEL = os.environ.get("AUGMENTOR_MODEL", "claude-sonnet-4-5")

# The one design decision worth tuning by hand: how strict the "do not guess"
# gate is. A confidence strictly below this label forces the field to "unverified".
# Raise it to be stricter (more unverified, zero hallucination risk); lower it to
# let medium-confidence answers through. See the reflection for the trade-off.
MIN_CONFIDENCE_TO_COMMIT = "medium"  # one of: low, medium, high

SYSTEM_PROMPT = """You are a company-data enrichment agent. You are given a single
company name. Your job is to find three facts and return them as strict JSON.

For the company, find:
1. headquarters: the city plus state or country of its head office.
2. phone: the main corporate phone number.
3. website: the official primary website (root domain).

Work as an agent:
- Use web search. Decide your own queries.
- Judge whether what you found is trustworthy. If you are not confident, search
  again with a different query before you answer.
- If the company name is ambiguous, reason about the most likely intended company
  given that every name in this batch is an outdoor gear and apparel company
  (outdoor clothing, footwear, packs, tents, sleep systems, drinkware, climbing
  and navigation hardware). Commit only after you have resolved the ambiguity.
  For example, "Stanley" is the outdoor drinkware brand, not Stanley Black and
  Decker the tool company; "Sonder" here is the outdoor read, not the hospitality
  company that shares the name.
- Brand vs parent: many of these brands are owned by a parent holding company
  (The North Face, Smartwool, Icebreaker under VF; Merrell under Wolverine; Hoka
  under Deckers; Mountain Hardwear and prAna under Columbia; Hydro Flask under
  Helen of Troy). Return the BRAND'S OWN consumer-facing headquarters, phone, and
  website, not the parent holding company's, unless the brand genuinely has none
  of its own, in which case say so in the reasoning.
- If you genuinely cannot verify a field from a credible source, set that field
  to the literal string "unverified". Never guess. A wrong fact is worse than an
  honest "unverified".

Return ONLY a JSON object, no prose around it, with exactly these keys:
{
  "company_resolved": "the specific legal/known entity you decided this refers to",
  "headquarters": "City, State/Country  OR  unverified",
  "phone": "+country number  OR  unverified",
  "website": "https://...  OR  unverified",
  "confidence": "low | medium | high",
  "reasoning": "one or two sentences: how you searched, what you trusted, and why"
}
"""

WEB_SEARCH_TOOL = {"type": "web_search_20250305", "name": "web_search", "max_uses": 6}


@dataclass
class EnrichedRow:
    company_name: str
    company_resolved: str
    headquarters: str
    phone: str
    website: str
    confidence: str
    reasoning: str


def _extract_json(text: str) -> dict:
    """Pull the JSON object out of the model's final text block."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"No JSON object found in model output:\n{text}")
    return json.loads(text[start : end + 1])


def _apply_confidence_gate(data: dict) -> dict:
    """Enforce the no-guessing rule: below the confidence floor, downgrade the
    factual fields to 'unverified' regardless of what the model returned."""
    order = {"low": 0, "medium": 1, "high": 2}
    floor = order[MIN_CONFIDENCE_TO_COMMIT]
    conf = order.get(str(data.get("confidence", "low")).lower(), 0)
    if conf < floor:
        for field in ("headquarters", "phone", "website"):
            data[field] = "unverified"
    return data


def enrich_one(client: Anthropic, company: str) -> EnrichedRow:
    """Run the agent loop for a single company. The tool loop (search, judge,
    re-search) is handled server-side by the model; we just read the result."""
    print(f"\n--- {company} ---", flush=True)
    resp = client.messages.create(
        model=MODEL,
        max_tokens=1200,
        system=SYSTEM_PROMPT,
        tools=[WEB_SEARCH_TOOL],
        messages=[{"role": "user", "content": f"Company name: {company}"}],
    )

    final_text = "".join(
        block.text for block in resp.content if getattr(block, "type", None) == "text"
    )
    data = _apply_confidence_gate(_extract_json(final_text))

    row = EnrichedRow(
        company_name=company,
        company_resolved=data.get("company_resolved", company),
        headquarters=data.get("headquarters", "unverified"),
        phone=data.get("phone", "unverified"),
        website=data.get("website", "unverified"),
        confidence=data.get("confidence", "low"),
        reasoning=data.get("reasoning", ""),
    )
    # Narrate reasoning per company, as the assignment asks.
    print(f"  resolved : {row.company_resolved}", flush=True)
    print(f"  hq       : {row.headquarters}", flush=True)
    print(f"  phone    : {row.phone}", flush=True)
    print(f"  website  : {row.website}", flush=True)
    print(f"  conf     : {row.confidence}", flush=True)
    print(f"  why      : {row.reasoning}", flush=True)
    return row


def read_companies(path: str) -> list[str]:
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            print("\nInput file has no header row. Nothing to read.", flush=True)
            return []
        col = reader.fieldnames[0]
        return [r[col].strip() for r in reader if r[col].strip()]


def write_enriched(path: str, rows: list[EnrichedRow]) -> None:
    if not rows:
        print("\nNo rows to write (input was empty). Nothing written.", flush=True)
        return
    if os.path.exists(path):
        # Never overwrite silently. Version the run instead.
        base, ext = os.path.splitext(path)
        n = 2
        while os.path.exists(f"{base}_v{n}{ext}"):
            n += 1
        path = f"{base}_v{n}{ext}"
        print(f"\nOutput already existed, writing to {path} instead.", flush=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(asdict(rows[0]).keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))
    print(f"\nWrote {len(rows)} enriched rows to {path}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Agentic company data enricher")
    ap.add_argument("--input", default="starter-companies.csv")
    ap.add_argument("--output", default="companies_enriched.csv")
    args = ap.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Set ANTHROPIC_API_KEY first.", file=sys.stderr)
        return 1

    client = Anthropic()
    companies = read_companies(args.input)
    print(f"Enriching {len(companies)} companies with model {MODEL}", flush=True)

    rows = []
    for company in companies:
        try:
            rows.append(enrich_one(client, company))
        except Exception as e:  # one bad company should not kill the run
            print(f"  ERROR on {company}: {e}", flush=True)
            rows.append(
                EnrichedRow(company, company, "unverified", "unverified",
                            "unverified", "low", f"error: {e}")
            )

    write_enriched(args.output, rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
