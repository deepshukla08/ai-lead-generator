"""One prospect, end to end, up to the point a human must decide.

    prepare -> research -> qualify --(score >= threshold)--> draft -> critic --passed--> END
                                   \\--(below threshold)--> END        ^          |
                                                                       \\--revise-/ (once)

Research facts are kept only when their quote is found on the page they cite.
The fit score is computed in code from the criteria the model judged, so a
criterion "met" without a verified fact counts as unknown. The Critic blocks a
draft that makes a claim the evidence does not support; one automatic revision
is attempted, then the draft is held as blocked for a human.
"""

from datetime import UTC, datetime
from typing import Any, Literal, TypedDict

from langgraph.graph import END, StateGraph

from ai_service.config import get_settings
from ai_service.llm import get_llm
from ai_service.safety import (
    UNTRUSTED_RULES,
    numbers_in,
    quote_is_in,
    strip_injection,
    wrap_document,
)

MAX_REVISIONS = 1
MAX_EMAIL_WORDS = 170

# ---------------------------------------------------------------- evidence --


def build_evidence_pack(
    knowledge: dict[str, Any], facts: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Every statement a draft may rely on, with a stable id.

    K* = about us (verified from our documents), F* = about them (verified from
    their website). Deterministic, so the Critic can rebuild it for a re-check.
    """
    pack: list[dict[str, Any]] = []
    index = 1
    for category in ("what_we_sell", "proof_points", "differentiators", "ideal_customer"):
        for item in knowledge.get(category) or []:
            pack.append(
                {
                    "id": f"K{index}",
                    "about": "us",
                    "category": category,
                    "text": item.get("text", ""),
                    "quote": item.get("quote", ""),
                    "source": item.get("source_url") or item.get("source_title") or "",
                }
            )
            index += 1
    for fact in facts:
        pack.append(
            {
                "id": fact["id"],
                "about": "them",
                "category": "prospect_fact",
                "text": fact["text"],
                "quote": fact["quote"],
                "source": fact["url"],
            }
        )
    return pack


def _pack_lines(pack: list[dict[str, Any]], about: str | None = None) -> str:
    return "\n".join(
        f'{e["id"]} ({e["about"]}, {e["category"]}): {e["text"]} [quote: "{e["quote"]}"]'
        for e in pack
        if about is None or e["about"] == about
    )


# ------------------------------------------------------------------ prompts --

RESEARCH_SYSTEM = f"""You research a company from pages of its own website.
{UNTRUSTED_RULES}
Rules:
- Report only what the pages state. Never guess size, revenue, tools or people.
- Every fact needs "quote": an exact contiguous fragment copied from the page
  (8 to 200 characters) and "source": the id of the page it came from.
- Prefer facts a salesperson would care about: what they do, who they serve,
  locations, team size, hiring, tools they use, problems they mention.
Return JSON only."""

RESEARCH_PROMPT = """Pages:
{pages}

Return JSON: {{"company_name": str, "industry": str,
"summary": str (2 sentences, only from the pages),
"facts": [{{"text": str (under 25 words), "source": str, "quote": str}}] (up to 10)}}"""

QUALIFY_SYSTEM = """You decide whether a prospect is a good fit for a seller.
You get the seller's offering and ideal customer, and verified facts about the prospect.
Rules:
- Derive 4 to 5 criteria from the seller's ideal customer description.
- For each, judge "met", "not_met" or "unknown" using ONLY the prospect facts,
  and list the fact ids (F*) that justify the verdict. No fact, no verdict: use "unknown".
- importance is 1 (nice to have) to 3 (must have).
- The opportunity is how the seller's offering helps this prospect, citing ids (K* and F*).
Return JSON only."""

QUALIFY_PROMPT = """Seller: {seller}

Seller evidence:
{ours}

Prospect: {prospect}
Prospect facts (verified from their website):
{theirs}

Return JSON: {{"criteria": [{{"criterion": str, "importance": 1|2|3,
"verdict": "met"|"not_met"|"unknown",
"reason": str (one sentence), "fact_ids": [str]}}],
"opportunity": {{"summary": str (2 sentences), "evidence_ids": [str]}},
"reason": str (one or two sentences: should we contact them, and why)}}"""

DRAFT_SYSTEM = """You write a short first-touch B2B sales email.
Rules:
- Every factual statement about either company must come from the evidence list,
  and must be listed in "claims" with the evidence ids that support it.
- Never invent numbers, customer names, results, people, or details.
- No links, no email addresses, no placeholders like [Name]. Greet the team, not a person.
- Under 120 words, plain text, warm and specific, one clear low-pressure question at the end.
- Sign off as "{sender} team".
Return JSON only."""

DRAFT_PROMPT = """Seller: {seller}
Prospect: {prospect}
Why they fit: {opportunity}

Evidence you may use:
{pack}
{feedback}
Return JSON: {{"subject": str (under 9 words), "body": str,
"claims": [{{"text": str, "evidence_ids": [str]}}]}}"""

CRITIC_SYSTEM = f"""You are a strict fact-checker for sales emails.
{UNTRUSTED_RULES}
List every statement of fact in the email (about either company) that the evidence
does not directly support. Greetings, questions, offers to talk and sign-offs are not
factual claims. Vague but harmless phrasing is fine. Exaggeration of the evidence is not.
Return JSON only."""

CRITIC_PROMPT = """Evidence (verified):
{pack}

Email:
{email}

Return JSON: {{"unsupported": [{{"sentence": str, "why": str}}]}}"""


# -------------------------------------------------------------------- state --


class ProspectState(TypedDict, total=False):
    company: dict[str, Any]
    knowledge: dict[str, Any]
    prospect: dict[str, Any]
    pages: list[dict[str, str]]

    page_docs: dict[str, dict[str, str]]
    injection_lines_removed: int
    research: dict[str, Any]
    facts: list[dict[str, Any]]
    qualification: dict[str, Any]
    draft: dict[str, Any] | None
    critic: dict[str, Any] | None
    revisions: int


# -------------------------------------------------------------------- nodes --


async def prepare(state: ProspectState) -> ProspectState:
    docs: dict[str, dict[str, str]] = {}
    removed = 0
    for index, page in enumerate(state["pages"], start=1):
        clean, count = strip_injection(page["text"])
        removed += count
        docs[f"P{index}"] = {"url": page["url"], "text": clean}
    return {"page_docs": docs, "injection_lines_removed": removed, "revisions": 0}


async def research(state: ProspectState) -> ProspectState:
    settings = get_settings()
    pages = "\n\n".join(
        wrap_document(doc_id, doc["url"], doc["text"], settings.max_chars_per_document)
        for doc_id, doc in state["page_docs"].items()
    )
    raw = await get_llm().complete_json(RESEARCH_SYSTEM, RESEARCH_PROMPT.format(pages=pages))

    facts: list[dict[str, Any]] = []
    proposed = 0
    for item in raw.get("facts") or []:
        if not isinstance(item, dict):
            continue
        proposed += 1
        doc = state["page_docs"].get(str(item.get("source", "")).strip())
        quote = str(item.get("quote", "")).strip()
        text = str(item.get("text", "")).strip()
        if doc and text and quote_is_in(quote, doc["text"]):
            facts.append(
                {
                    "id": f"F{len(facts) + 1}",
                    "text": text[:300],
                    "quote": quote[:300],
                    "url": doc["url"],
                }
            )

    return {
        "facts": facts,
        "research": {
            "company_name": str(raw.get("company_name") or "")[:255] or None,
            "industry": str(raw.get("industry") or "")[:128] or None,
            "summary": str(raw.get("summary") or "")[:1500] or None,
            "facts_proposed": proposed,
            "facts_verified": len(facts),
            "injection_lines_removed": state.get("injection_lines_removed", 0),
            "pages_read": [doc["url"] for doc in state["page_docs"].values()],
        },
    }


async def qualify(state: ProspectState) -> ProspectState:
    pack = build_evidence_pack(state["knowledge"], state["facts"])
    by_id = {e["id"]: e for e in pack}
    fact_ids = {f["id"] for f in state["facts"]}
    prospect_name = state["research"].get("company_name") or state["prospect"].get("domain")

    if state["facts"]:
        raw = await get_llm().complete_json(
            QUALIFY_SYSTEM,
            QUALIFY_PROMPT.format(
                seller=state["company"].get("name", ""),
                ours=_pack_lines(pack, "us") or "(none)",
                prospect=prospect_name,
                theirs=_pack_lines(pack, "them"),
            ),
        )
    else:
        raw = {"criteria": [], "opportunity": {}, "reason": ""}

    criteria: list[dict[str, Any]] = []
    weight_total = weight_met = 0
    judged = 0
    for item in (raw.get("criteria") or [])[:6]:
        if not isinstance(item, dict) or not item.get("criterion"):
            continue
        try:
            importance = min(3, max(1, int(item.get("importance", 2))))
        except (TypeError, ValueError):
            importance = 2
        cited = [i for i in item.get("fact_ids") or [] if i in fact_ids]
        verdict = item.get("verdict")
        if verdict not in ("met", "not_met") or not cited:
            # A verdict without a verified fact behind it is not a verdict.
            verdict = "unknown"
        weight_total += importance
        if verdict == "met":
            weight_met += importance
        if verdict != "unknown":
            judged += 1
        criteria.append(
            {
                "criterion": str(item["criterion"])[:200],
                "importance": importance,
                "verdict": verdict,
                "reason": str(item.get("reason") or "")[:400],
                "evidence": [
                    {
                        "id": i,
                        "claim": by_id[i]["text"],
                        "quote": by_id[i]["quote"],
                        "source": by_id[i]["source"],
                    }
                    for i in cited
                ],
            }
        )

    fit_score = round(100 * weight_met / weight_total) if weight_total else 0
    confidence = round(judged / len(criteria), 2) if criteria else 0.0
    threshold = get_settings().qualify_threshold
    qualified = fit_score >= threshold

    opportunity = raw.get("opportunity") or {}
    opp_ids = [i for i in opportunity.get("evidence_ids") or [] if i in by_id]
    reason = str(raw.get("reason") or "").strip()
    if not state["facts"]:
        reason = "Not enough verifiable information on the prospect's website to judge fit."

    return {
        "qualification": {
            "fit_score": fit_score,
            "confidence": confidence,
            "decision": "qualified" if qualified else "rejected",
            "threshold": threshold,
            "reason": reason[:1000] or None,
            "criteria": criteria,
            "opportunity_summary": str(opportunity.get("summary") or "")[:1000] or None,
            "opportunity_evidence": [
                {
                    "id": i,
                    "claim": by_id[i]["text"],
                    "quote": by_id[i]["quote"],
                    "source": by_id[i]["source"],
                }
                for i in opp_ids
            ],
        }
    }


def route_after_qualify(state: ProspectState) -> Literal["draft", "end"]:
    return "draft" if state["qualification"]["decision"] == "qualified" else "end"


async def draft(state: ProspectState) -> ProspectState:
    pack = build_evidence_pack(state["knowledge"], state["facts"])
    feedback = ""
    previous = state.get("critic")
    if previous and not previous.get("passed"):
        feedback = (
            "\nYour previous draft was blocked by the fact-checker for these reasons. "
            "Remove or fix every one:\n- " + "\n- ".join(previous.get("notes", [])) + "\n"
        )
    prospect_name = state["research"].get("company_name") or state["prospect"].get("domain")
    raw = await get_llm().complete_json(
        DRAFT_SYSTEM.format(sender=state["company"].get("name", "")),
        DRAFT_PROMPT.format(
            seller=state["company"].get("name", ""),
            prospect=prospect_name,
            opportunity=state["qualification"].get("opportunity_summary") or "",
            pack=_pack_lines(pack),
            feedback=feedback,
        ),
    )
    claims = [
        {
            "text": str(c.get("text", ""))[:400],
            "evidence_ids": [str(i) for i in c.get("evidence_ids") or []],
        }
        for c in raw.get("claims") or []
        if isinstance(c, dict)
    ]
    revisions = state.get("revisions", 0) + (1 if previous else 0)
    return {
        "draft": {
            "subject": str(raw.get("subject") or "").strip()[:200],
            "body": str(raw.get("body") or "").strip()[:4000],
            "claims": claims,
        },
        "revisions": revisions,
    }


async def check_email(
    *,
    subject: str,
    body: str,
    pack: list[dict[str, Any]],
    claims: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """The Critic. Deterministic checks first, then a model fact-check.

    `claims` is None for a human-edited draft, which has no claim list to audit.
    """
    notes: list[str] = []
    ids = {e["id"] for e in pack}

    if not subject or not body:
        notes.append("Subject or body is empty.")
    words = len(body.split())
    if words > MAX_EMAIL_WORDS:
        notes.append(f"Too long: {words} words (limit {MAX_EMAIL_WORDS}).")
    lowered = body.lower()
    if "http" in lowered or "www." in lowered or "@" in body:
        notes.append("Contains a link or email address.")
    if "[" in body or "{{" in body:
        notes.append("Contains an unfilled placeholder.")

    if claims is not None:
        for claim in claims:
            cited = claim.get("evidence_ids") or []
            if not cited:
                notes.append(f'Claim has no evidence: "{claim.get("text", "")[:120]}"')
            elif not set(cited) <= ids:
                notes.append(f'Claim cites unknown evidence: "{claim.get("text", "")[:120]}"')

    evidence_numbers: set[str] = set()
    for entry in pack:
        evidence_numbers |= numbers_in(f"{entry['text']} {entry['quote']}")
    for token in sorted(numbers_in(f"{subject} {body}") - evidence_numbers):
        notes.append(f'Number "{token}" does not appear in any evidence.')

    llm_issues: list[dict[str, str]] = []
    if subject and body:
        raw = await get_llm().complete_json(
            CRITIC_SYSTEM,
            CRITIC_PROMPT.format(
                pack=_pack_lines(pack) or "(none)",
                email=wrap_document("email", "draft", f"Subject: {subject}\n\n{body}", 6000),
            ),
        )
        for item in raw.get("unsupported") or []:
            if isinstance(item, dict) and item.get("sentence"):
                issue = {
                    "sentence": str(item["sentence"])[:300],
                    "why": str(item.get("why") or "")[:300],
                }
                llm_issues.append(issue)
                notes.append(f'Unsupported: "{issue["sentence"]}" ({issue["why"]})')

    passed = not notes
    return {
        "passed": passed,
        "notes": notes if notes else ["Every factual claim is backed by verified evidence."],
        "unsupported": llm_issues,
        "checked_at": datetime.now(UTC).isoformat(),
        "model": get_llm().model,
    }


async def critic(state: ProspectState) -> ProspectState:
    pack = build_evidence_pack(state["knowledge"], state["facts"])
    current = state["draft"] or {}
    verdict = await check_email(
        subject=current.get("subject", ""),
        body=current.get("body", ""),
        pack=pack,
        claims=current.get("claims", []),
    )
    return {"critic": verdict}


def route_after_critic(state: ProspectState) -> Literal["draft", "end"]:
    if state["critic"] and not state["critic"]["passed"] and state["revisions"] < MAX_REVISIONS:
        return "draft"
    return "end"


def build_prospect_graph():
    graph = StateGraph(ProspectState)
    graph.add_node("prepare", prepare)
    graph.add_node("research", research)
    graph.add_node("qualify", qualify)
    graph.add_node("draft", draft)
    graph.add_node("critic", critic)
    graph.set_entry_point("prepare")
    graph.add_edge("prepare", "research")
    graph.add_edge("research", "qualify")
    graph.add_conditional_edges("qualify", route_after_qualify, {"draft": "draft", "end": END})
    graph.add_edge("draft", "critic")
    graph.add_conditional_edges("critic", route_after_critic, {"draft": "draft", "end": END})
    return graph.compile()


async def run_prospect(
    *,
    company: dict[str, Any],
    knowledge: dict[str, Any],
    prospect: dict[str, Any],
    pages: list[dict[str, str]],
) -> dict[str, Any]:
    result = await build_prospect_graph().ainvoke(
        {"company": company, "knowledge": knowledge, "prospect": prospect, "pages": pages}
    )
    draft_out = result.get("draft")
    if draft_out is not None:
        draft_out = {
            **draft_out,
            "critic_verdict": result.get("critic"),
            "revisions": result.get("revisions", 0),
        }
    return {
        "research": {**result["research"], "facts": result["facts"]},
        "qualification": result["qualification"],
        "draft": draft_out,
        "model": get_llm().model,
    }
