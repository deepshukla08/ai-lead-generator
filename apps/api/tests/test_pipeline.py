"""Knowledge -> prospects -> research result -> approval, through HTTP.

The worker and AI service are not running here: the test plays the worker by
calling the internal endpoints with the shapes they send.
"""

import uuid

import pytest

BROCHURE = (
    "brochure.txt",
    b"Relaydesk answers every patient call with an AI receptionist for dental clinics.",
    "text/plain",
)

KNOWLEDGE_RESULT = {
    "knowledge": {
        "what_we_sell": [
            {
                "text": "AI receptionist",
                "quote": "AI receptionist",
                "source_id": "x",
                "source_title": "brochure.txt",
                "source_url": None,
            }
        ],
        "ideal_customer": [],
        "proof_points": [],
        "differentiators": [],
    },
    "stats": {"proposed": 2, "kept": 1, "dropped_unverified": 1},
    "model": "fake",
}


def _result(*, decision: str, passed: bool | None) -> dict:
    draft = None
    if passed is not None:
        draft = {
            "subject": "Calls at Harbor",
            "body": "Hi team.",
            "claims": [],
            "revisions": 0,
            "critic_verdict": {"passed": passed, "notes": ["ok" if passed else "bad claim"]},
        }
    return {
        "research": {
            "company_name": "Harbor Smile Dental",
            "industry": "Dental",
            "summary": "Three clinics.",
            "facts": [
                {
                    "id": "F1",
                    "text": "Three clinics",
                    "quote": "three clinics",
                    "url": "http://harbor.example/",
                }
            ],
            "facts_proposed": 2,
            "facts_verified": 1,
            "injection_lines_removed": 1,
            "pages_read": ["http://harbor.example/"],
        },
        "qualification": {
            "fit_score": 80 if decision == "qualified" else 20,
            "confidence": 0.75,
            "decision": decision,
            "threshold": 60,
            "reason": "Because.",
            "criteria": [],
            "opportunity_summary": "Fits.",
            "opportunity_evidence": [],
        },
        "draft": draft,
        "model": "fake",
    }


@pytest.fixture
def company(client) -> dict:
    response = client.post("/api/v1/companies", json={"name": f"Relaydesk {uuid.uuid4().hex[:6]}"})
    return response.json()


def _ready_company(client, company) -> None:
    client.post(
        f"/api/v1/companies/{company['id']}/knowledge-sources",
        data={"kind": "brochure"},
        files={"file": BROCHURE},
    )
    client.post(f"/api/v1/internal/companies/{company['id']}/knowledge/prepare")
    client.put(f"/api/v1/internal/companies/{company['id']}/knowledge", json=KNOWLEDGE_RESULT)


def test_upload_queues_processing_and_prepare_parses_it(client, company, queue) -> None:
    source = client.post(
        f"/api/v1/companies/{company['id']}/knowledge-sources",
        data={"kind": "brochure"},
        files={"file": BROCHURE},
    ).json()
    assert queue.jobs[-1][0] == "process_knowledge"

    bad = client.post(
        f"/api/v1/companies/{company['id']}/knowledge-sources",
        data={"kind": "case_study"},
        files={"file": ("broken.pdf", b"%PDF-1.4 not really", "application/pdf")},
    ).json()

    prepared = client.post(f"/api/v1/internal/companies/{company['id']}/knowledge/prepare").json()
    assert [s["id"] for s in prepared["sources"]] == [source["id"]]
    assert "AI receptionist" in prepared["sources"][0]["text"]

    sources = {
        s["id"]: s
        for s in client.get(f"/api/v1/companies/{company['id']}/knowledge-sources").json()
    }
    assert sources[source["id"]]["status"] == "ready"
    assert sources[bad["id"]]["status"] == "failed"
    assert sources[bad["id"]]["error"]


def test_crawler_uploads_do_not_queue_one_pass_per_page(client, company, queue) -> None:
    client.post(
        f"/api/v1/companies/{company['id']}/knowledge-sources",
        data={"kind": "website", "source_url": "https://x.example/", "process": "false"},
        files={"file": BROCHURE},
    )
    assert queue.jobs == []


def test_saved_knowledge_marks_the_company_ready(client, company) -> None:
    _ready_company(client, company)
    profile = client.get(f"/api/v1/companies/{company['id']}").json()
    assert profile["status"] == "ready"
    assert profile["product_knowledge"]["what_we_sell"][0]["text"] == "AI receptionist"
    assert client.get(f"/api/v1/companies/{company['id']}/overview").json()["knowledge_items"] == 1


def test_prospects_from_urls_and_csv_are_deduplicated_and_queued(client, company, queue) -> None:
    domain = f"harbor-{uuid.uuid4().hex[:6]}.example"
    added = client.post(
        f"/api/v1/companies/{company['id']}/prospects",
        json={"urls": [f"https://www.{domain}/about", domain, "ftp://nope"]},
    ).json()
    assert added["created"] == 1
    assert any("not a website" in e for e in added["errors"])
    assert [j[0] for j in queue.jobs] == ["process_lead"]

    csv = f"Company,Website\nHarbor,{domain}\nNorthside,northside-{uuid.uuid4().hex[:6]}.example\n"
    added = client.post(
        f"/api/v1/companies/{company['id']}/prospects/csv",
        files={"file": ("leads.csv", csv.encode(), "text/csv")},
    ).json()
    assert added["created"] == 1
    assert any("already a lead" in e for e in added["errors"])

    leads = client.get(f"/api/v1/companies/{company['id']}/leads").json()
    assert len(leads) == 2
    assert {lead["status"] for lead in leads} == {"discovered"}


def test_csv_without_a_url_column_is_rejected(client, company) -> None:
    response = client.post(
        f"/api/v1/companies/{company['id']}/prospects/csv",
        files={"file": ("leads.csv", b"name\nHarbor\n", "text/csv")},
    )
    assert response.status_code == 422


def _lead(client, company) -> str:
    domain = f"lead-{uuid.uuid4().hex[:8]}.example"
    client.post(f"/api/v1/companies/{company['id']}/prospects", json={"urls": [domain]})
    return client.get(f"/api/v1/companies/{company['id']}/leads").json()[0]["id"]


def test_worker_start_requires_and_reports_knowledge(client, company) -> None:
    lead_id = _lead(client, company)
    context = client.post(f"/api/v1/internal/leads/{lead_id}/start").json()
    assert context["company"]["knowledge_ready"] is False
    assert client.get(f"/api/v1/leads/{lead_id}").json()["status"] == "researching"

    client.post(f"/api/v1/internal/leads/{lead_id}/failed", json={"error": "no knowledge"})
    lead = client.get(f"/api/v1/leads/{lead_id}").json()
    assert lead["status"] == "discovered"
    assert "no knowledge" in lead["rejected_reason"]


def test_qualified_lead_with_a_passed_draft_can_be_approved(client, company) -> None:
    _ready_company(client, company)
    lead_id = _lead(client, company)
    client.post(f"/api/v1/internal/leads/{lead_id}/start")
    response = client.post(
        f"/api/v1/internal/leads/{lead_id}/result", json=_result(decision="qualified", passed=True)
    )
    assert response.status_code == 204, response.text

    lead = client.get(f"/api/v1/leads/{lead_id}").json()
    assert lead["status"] == "outreach_ready"
    assert lead["fit_score"] == 80
    assert lead["prospect_company"]["name"] == "Harbor Smile Dental"
    assert lead["research"]["signals"]["facts"][0]["quote"] == "three clinics"
    assert [e["kind"] for e in lead["timeline"]][:3] == [
        "draft_generated",
        "qualified",
        "researched",
    ]

    queue_items = client.get(f"/api/v1/companies/{company['id']}/drafts").json()
    assert [d["company_name"] for d in queue_items] == ["Harbor Smile Dental"]

    approved = client.post(f"/api/v1/drafts/{queue_items[0]['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert client.get(f"/api/v1/leads/{lead_id}").json()["status"] == "approved"
    assert client.get(f"/api/v1/companies/{company['id']}/drafts").json() == []


def test_a_blocked_draft_cannot_be_approved_until_an_edit_passes(
    client, company, monkeypatch
) -> None:
    from app.services import leads as service

    _ready_company(client, company)
    lead_id = _lead(client, company)
    client.post(f"/api/v1/internal/leads/{lead_id}/start")
    client.post(
        f"/api/v1/internal/leads/{lead_id}/result", json=_result(decision="qualified", passed=False)
    )
    draft = client.get(f"/api/v1/leads/{lead_id}").json()["drafts"][0]

    refused = client.post(f"/api/v1/drafts/{draft['id']}/approve")
    assert refused.status_code == 409
    assert "Critic" in refused.json()["detail"]

    async def fake_recheck(subject, body, knowledge, facts):
        assert facts[0]["id"] == "F1"
        return {"passed": True, "notes": ["fine"]}

    monkeypatch.setattr(service, "recheck", fake_recheck)
    edited = client.patch(
        f"/api/v1/drafts/{draft['id']}", json={"subject": "Hello", "body": "Hi team, edited."}
    ).json()
    assert edited["status"] == "edited"
    assert edited["edited_by_human"] is True
    assert client.post(f"/api/v1/drafts/{draft['id']}/approve").status_code == 200


def test_rejected_lead_gets_no_draft(client, company) -> None:
    _ready_company(client, company)
    lead_id = _lead(client, company)
    client.post(f"/api/v1/internal/leads/{lead_id}/start")
    client.post(
        f"/api/v1/internal/leads/{lead_id}/result", json=_result(decision="rejected", passed=None)
    )
    lead = client.get(f"/api/v1/leads/{lead_id}").json()
    assert lead["status"] == "rejected"
    assert lead["drafts"] == []
    assert lead["rejected_reason"] == "Because."


def test_draft_rejection(client, company) -> None:
    _ready_company(client, company)
    lead_id = _lead(client, company)
    client.post(f"/api/v1/internal/leads/{lead_id}/start")
    client.post(
        f"/api/v1/internal/leads/{lead_id}/result", json=_result(decision="qualified", passed=True)
    )
    draft = client.get(f"/api/v1/leads/{lead_id}").json()["drafts"][0]
    rejected = client.post(f"/api/v1/drafts/{draft['id']}/reject", json={"reason": "tone"})
    assert rejected.json()["status"] == "rejected"
    assert client.post(f"/api/v1/drafts/{draft['id']}/approve").status_code == 409
