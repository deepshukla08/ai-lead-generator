"""Deterministic answers for LLM_PROVIDER=fake.

Lets the whole pipeline run with no key and no network (tests, CI, offline
demos). Answers are derived from the prompt itself, so verification still has
real quotes to check.
"""

import re
from typing import Any

_DOC = re.compile(r'<document id="([^"]+)"[^>]*>\n(.*?)\n</document>', re.DOTALL)


def _first_sentence(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if len(line) >= 20:
            return re.split(r"(?<=[.!?])\s", line)[0][:150]
    return text.strip()[:150]


def demo_responder(system: str, prompt: str) -> dict[str, Any]:
    docs = _DOC.findall(prompt)
    if system.startswith("You extract facts about a company"):
        doc_id, text = docs[0]
        quote = _first_sentence(text)
        item = {"text": quote, "source": doc_id, "quote": quote}
        return {
            "what_we_sell": [item],
            "ideal_customer": [item],
            "proof_points": [],
            "differentiators": [],
        }
    if system.startswith("You research a company"):
        doc_id, text = docs[0]
        quote = _first_sentence(text)
        return {
            "company_name": "Demo Prospect",
            "industry": "Unknown",
            "summary": quote,
            "facts": [{"text": quote, "source": doc_id, "quote": quote}],
        }
    if system.startswith("You decide whether a prospect"):
        return {
            "criteria": [
                {
                    "criterion": "Matches the ideal customer",
                    "importance": 3,
                    "verdict": "met",
                    "reason": "Stated on their site.",
                    "fact_ids": ["F1"],
                }
            ],
            "opportunity": {
                "summary": "Our offering matches their stated need.",
                "evidence_ids": ["K1", "F1"],
            },
            "reason": "Matches the ideal customer on verified evidence.",
        }
    if system.startswith("You write a short first-touch"):
        return {
            "subject": "A quick idea for your team",
            "body": "Hi team,\n\nI read your website and think we could help.\n\n"
            "Would a short call next week be useful?\n\nThe demo team",
            "claims": [{"text": "We could help", "evidence_ids": ["K1", "F1"]}],
        }
    if system.startswith("You are a strict fact-checker"):
        return {"unsupported": []}
    return {}
