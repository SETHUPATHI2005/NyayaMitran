"""Tests for the document generation service."""

from document_service import generate_document, list_templates


def test_list_templates_returns_all_thirteen():
    templates = list_templates()
    ids = {t["id"] for t in templates}
    expected = {
        "wrongful_termination",
        "wage_complaint",
        "pf_complaint",
        "maternity_leave",
        "consumer_complaint",
        "refund_notice",
        "online_fraud",
        "domestic_violence",
        "posh_complaint",
        "rti_application",
        "police_complaint",
        "eviction_notice",
        "rent_dispute",
    }
    assert ids == expected
    for t in templates:
        assert t["title"]
        assert t["act"]
        assert t["fields"]
        assert all(field["id"] and field["label"] for field in t["fields"])


def test_wrongful_termination_document_contains_key_fields():
    doc = generate_document(
        "wrongful_termination",
        {
            "name": "Ravi Kumar",
            "company": "TechPulse Pvt Ltd",
            "designation": "Software Engineer",
            "joined": "2023-01-15",
            "terminated": "2025-11-30",
            "notice": "No notice given",
            "dues": "₹45,000",
            "authority": "Labour Commissioner",
        },
        "en",
    )
    assert "Wrongful Termination Complaint" in doc
    assert "Industrial Disputes Act, 1947" in doc
    assert "Ravi Kumar" in doc
    assert "TechPulse Pvt Ltd" in doc
    assert "Declaration" in doc
    assert "Signature" in doc


def test_rti_application_document_special_draft():
    doc = generate_document(
        "rti_application",
        {
            "name": "Sita Devi",
            "address": "Village Rampur, Lucknow",
            "phone": "9876543210",
            "dept": "District Collector Office",
            "info": "Status of ration card application.",
            "period": "FY 2023-24",
            "fee": "Court Fee Stamp ₹10",
        },
        "en",
    )
    assert "RTI Application" in doc
    assert "Right to Information Act, 2005" in doc
    assert "Public Information Officer" in doc
    assert "Sita Devi" in doc


def test_online_fraud_document_cites_it_act():
    doc = generate_document(
        "online_fraud",
        {
            "name": "Amit Sharma",
            "phone": "9999999999",
            "type": "UPI / Banking Fraud",
            "date": "2025-11-01",
            "amount": "₹25,000",
            "details": "Unauthorized UPI transaction.",
        },
        "en",
    )
    assert "Online Fraud Complaint" in doc
    assert "Information Technology Act, 2000" in doc


def test_unknown_template_fallback():
    doc = generate_document("nonexistent_template", {"name": "Test User"}, "en")
    assert "Template: nonexistent_template" in doc
    assert "Test User" in doc


def test_all_templates_generate_without_error():
    base_fields = {
        "name": "John Doe",
        "company": "Acme Corp",
        "amount": "₹10,000",
    }
    for template_id in [
        "wrongful_termination",
        "wage_complaint",
        "pf_complaint",
        "maternity_leave",
        "consumer_complaint",
        "refund_notice",
        "online_fraud",
        "domestic_violence",
        "posh_complaint",
        "rti_application",
        "police_complaint",
        "eviction_notice",
        "rent_dispute",
    ]:
        doc = generate_document(template_id, dict(base_fields), "en")
        assert isinstance(doc, str) and len(doc) > 0
