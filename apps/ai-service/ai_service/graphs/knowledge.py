"""Business Understanding: turn a company's own documents into cited knowledge.

    prepare -> extract (LLM) -> verify (code) -> END

The model proposes items, each with a verbatim quote. `verify` keeps only the
items whose quote is actually in the cited document.
"""

from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from ai_service.config import get_settings
from ai_service.llm import get_llm
from ai_service.safety import UNTRUSTED_RULES, quote_is_in, strip_injection, wrap_document

CATEGORIES = ("what_we_sell", "ideal_customer", "proof_points", "differentiators")
MAX_TOTAL_CHARS = 40_000

SYSTEM = f"""You extract facts about a company from its own documents for a sales team.
{UNTRUSTED_RULES}
Rules:
- Use only what the documents say. Never infer, embellish or invent.
- Every item must include "quote": an exact, contiguous sentence fragment copied
  character-for-character from the cited document (8 to 200 characters).
- "source" is the id attribute of the document the quote comes from.
- Keep each "text" short (under 25 words), plain, and specific.
- proof_points are concrete, attributable results or customer outcomes only.
- If a category has no support in the documents, return an empty list for it.
Return JSON only."""

PROMPT = """Company: {name}

Documents:
{documents}

Return JSON with exactly these keys, each a list of up to 6 items shaped
{{"text": str, "source": str, "quote": str}}:
- "what_we_sell": products, services and what they do
- "ideal_customer": who the company sells to (industry, size, role, situation)
- "proof_points": customer results, case studies, measurable outcomes
- "differentiators": what makes the offering different"""


class Source(TypedDict):
    id: str
    title: str
    url: str | None
    text: str


class KnowledgeState(TypedDict, total=False):
    company: dict[str, Any]
    sources: list[Source]
    docs: dict[str, Source]  # prompt id (S1..) -> source
    injection_lines_removed: int
    raw: dict[str, Any]
    knowledge: dict[str, Any]
    stats: dict[str, int]


async def prepare(state: KnowledgeState) -> KnowledgeState:
    company = state["company"]
    sources = list(state["sources"])
    profile_text = "\n".join(
        part for part in (company.get("description"), company.get("icp_description")) if part
    )
    if profile_text:
        sources.append(
            {"id": "profile", "title": "Onboarding form", "url": None, "text": profile_text}
        )

    docs: dict[str, Source] = {}
    removed_total = 0
    budget = MAX_TOTAL_CHARS
    per_doc = get_settings().max_chars_per_document
    for index, source in enumerate(sources, start=1):
        if budget <= 0:
            break
        clean, removed = strip_injection(source["text"])
        removed_total += removed
        clean = clean[: min(per_doc, budget)]
        budget -= len(clean)
        docs[f"S{index}"] = {**source, "text": clean}
    return {"docs": docs, "injection_lines_removed": removed_total}


async def extract(state: KnowledgeState) -> KnowledgeState:
    settings = get_settings()
    documents = "\n\n".join(
        wrap_document(doc_id, doc["title"], doc["text"], settings.max_chars_per_document)
        for doc_id, doc in state["docs"].items()
    )
    prompt = PROMPT.format(name=state["company"].get("name", ""), documents=documents)
    raw = await get_llm().complete_json(SYSTEM, prompt)
    return {"raw": raw}


async def verify(state: KnowledgeState) -> KnowledgeState:
    docs = state["docs"]
    knowledge: dict[str, Any] = {}
    proposed = kept = 0
    for category in CATEGORIES:
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in state["raw"].get(category) or []:
            if not isinstance(item, dict):
                continue
            proposed += 1
            doc = docs.get(str(item.get("source", "")).strip())
            text = str(item.get("text", "")).strip()
            quote = str(item.get("quote", "")).strip()
            if not doc or not text or not quote_is_in(quote, doc["text"]):
                continue
            if text.lower() in seen:
                continue
            seen.add(text.lower())
            items.append(
                {
                    "text": text[:300],
                    "quote": quote[:300],
                    "source_id": doc["id"],
                    "source_title": doc["title"],
                    "source_url": doc["url"],
                }
            )
        kept += len(items)
        knowledge[category] = items
    return {
        "knowledge": knowledge,
        "stats": {
            "proposed": proposed,
            "kept": kept,
            "dropped_unverified": proposed - kept,
            "injection_lines_removed": state.get("injection_lines_removed", 0),
            "documents_read": len(docs),
        },
    }


def build_knowledge_graph():
    graph = StateGraph(KnowledgeState)
    graph.add_node("prepare", prepare)
    graph.add_node("extract", extract)
    graph.add_node("verify", verify)
    graph.set_entry_point("prepare")
    graph.add_edge("prepare", "extract")
    graph.add_edge("extract", "verify")
    graph.add_edge("verify", END)
    return graph.compile()


async def run_knowledge(company: dict[str, Any], sources: list[Source]) -> dict[str, Any]:
    result = await build_knowledge_graph().ainvoke({"company": company, "sources": sources})
    return {"knowledge": result["knowledge"], "stats": result["stats"], "model": get_llm().model}
