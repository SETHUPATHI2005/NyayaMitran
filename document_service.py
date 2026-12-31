"""Document generation service with per-template legal document drafting."""

from datetime import datetime
from typing import Any, Dict, List

TEMPLATE_REGISTRY: Dict[str, Dict[str, Any]] = {
    "wrongful_termination": {
        "title": "Wrongful Termination Complaint",
        "act": "Industrial Disputes Act, 1947 — Sections 25F & 25G",
        "fields": [
            {"id": "name", "label": "Your Full Name", "required": True},
            {"id": "company", "label": "Company / Employer Name", "required": True},
            {"id": "designation", "label": "Designation", "required": True},
            {"id": "joined", "label": "Date of Joining", "type": "date", "required": True},
            {"id": "terminated", "label": "Date of Termination", "type": "date", "required": True},
            {
                "id": "notice",
                "label": "Notice Given",
                "type": "select",
                "required": False,
                "opts": ["No notice given", "1–7 days", "8–15 days", "16–29 days"],
            },
            {
                "id": "dues",
                "label": "Pending Dues (₹)",
                "required": False,
                "placeholder": "e.g. ₹15,000 unpaid salary",
            },
            {
                "id": "authority",
                "label": "Authority to Address",
                "type": "select",
                "required": False,
                "opts": ["Labour Commissioner", "Industrial Tribunal", "Labour Court"],
            },
        ],
    },
    "wage_complaint": {
        "title": "Unpaid Wages Complaint",
        "act": "Payment of Wages Act, 1936",
        "fields": [
            {"id": "name", "label": "Your Name", "required": True},
            {"id": "employer", "label": "Employer Name", "required": True},
            {
                "id": "months",
                "label": "Months Unpaid",
                "required": True,
                "placeholder": "e.g. Oct–Nov 2024",
            },
            {"id": "amount", "label": "Total Amount Due (₹)", "required": True},
            {"id": "last_paid", "label": "Last Paid Date", "type": "date", "required": False},
        ],
    },
    "pf_complaint": {
        "title": "PF / ESI Grievance",
        "act": "Employees Provident Funds Act, 1952",
        "fields": [
            {"id": "name", "label": "Employee Name", "required": True},
            {
                "id": "uan",
                "label": "UAN Number",
                "required": False,
                "placeholder": "Universal Account Number",
            },
            {"id": "employer", "label": "Employer Name", "required": True},
            {
                "id": "type",
                "label": "Grievance Type",
                "type": "select",
                "required": True,
                "opts": [
                    "PF not deposited",
                    "ESI not registered",
                    "PF withdrawal denied",
                    "Incorrect PF amount",
                ],
            },
            {
                "id": "period",
                "label": "Period",
                "required": True,
                "placeholder": "e.g. April–October 2024",
            },
            {
                "id": "amount",
                "label": "Amount (₹)",
                "required": False,
                "placeholder": "Leave blank if unknown",
            },
        ],
    },
    "maternity_leave": {
        "title": "Maternity Leave Demand",
        "act": "Maternity Benefit Act, 1961",
        "fields": [
            {"id": "name", "label": "Employee Name", "required": True},
            {"id": "company", "label": "Company / Employer", "required": True},
            {"id": "delivery", "label": "Expected Delivery Date", "type": "date", "required": True},
            {"id": "start", "label": "Leave Start Date", "type": "date", "required": True},
            {"id": "end", "label": "Leave End Date", "type": "date", "required": True},
        ],
    },
    "consumer_complaint": {
        "title": "Consumer Court Complaint",
        "act": "Consumer Protection Act, 2019",
        "fields": [
            {"id": "name", "label": "Complainant Name", "required": True},
            {"id": "party", "label": "Company / Seller", "required": True},
            {
                "id": "product",
                "label": "Product / Service",
                "required": True,
                "placeholder": "e.g. Samsung TV Model XYZ",
            },
            {"id": "date", "label": "Purchase Date", "type": "date", "required": True},
            {"id": "amount", "label": "Amount Paid (₹)", "required": True},
            {"id": "defect", "label": "Defect / Grievance", "type": "textarea", "required": True},
            {
                "id": "relief",
                "label": "Relief Sought",
                "type": "select",
                "required": False,
                "opts": ["Full refund", "Replacement", "Compensation", "All of the above"],
            },
        ],
    },
    "refund_notice": {
        "title": "Refund Legal Notice",
        "act": "Consumer Protection Act, 2019 & Indian Contract Act, 1872",
        "fields": [
            {"id": "name", "label": "Your Name", "required": True},
            {"id": "company", "label": "Company / Recipient", "required": True},
            {"id": "txn_date", "label": "Transaction Date", "type": "date", "required": True},
            {"id": "amount", "label": "Amount (₹)", "required": True},
            {"id": "reason", "label": "Reason for Refund", "type": "textarea", "required": True},
            {
                "id": "deadline",
                "label": "Response Deadline",
                "type": "select",
                "required": False,
                "opts": ["7 days", "14 days", "30 days"],
            },
        ],
    },
    "online_fraud": {
        "title": "Online Fraud Complaint",
        "act": "Information Technology Act, 2000 & Bharatiya Nyaya Sanhita, 2023",
        "fields": [
            {"id": "name", "label": "Your Name", "required": True},
            {"id": "phone", "label": "Your Phone", "required": True},
            {
                "id": "type",
                "label": "Fraud Type",
                "type": "select",
                "required": True,
                "opts": [
                    "Online Shopping Fraud",
                    "UPI / Banking Fraud",
                    "Investment Scam",
                    "Job Fraud",
                    "Other",
                ],
            },
            {"id": "date", "label": "Date of Fraud", "type": "date", "required": True},
            {"id": "amount", "label": "Amount Lost (₹)", "required": True},
            {"id": "details", "label": "Details", "type": "textarea", "required": True},
        ],
    },
    "domestic_violence": {
        "title": "Domestic Violence Protection Application",
        "act": "Protection of Women from Domestic Violence Act, 2005",
        "fields": [
            {"id": "name", "label": "Aggrieved Person Name", "required": True},
            {"id": "address", "label": "Current Address", "type": "textarea", "required": True},
            {"id": "respondent", "label": "Respondent Name", "required": True},
            {
                "id": "relation",
                "label": "Relation",
                "type": "select",
                "required": True,
                "opts": ["Husband", "Father-in-law", "Brother-in-law", "Other"],
            },
            {
                "id": "type",
                "label": "Type of Violence",
                "type": "select",
                "required": True,
                "opts": ["Physical", "Verbal / Emotional", "Economic", "Multiple"],
            },
            {"id": "incident", "label": "Incident Details", "type": "textarea", "required": True},
            {
                "id": "relief",
                "label": "Relief Sought",
                "type": "select",
                "required": False,
                "opts": [
                    "Protection Order",
                    "Residence Order",
                    "Monetary Relief",
                    "All of the above",
                ],
            },
        ],
    },
    "posh_complaint": {
        "title": "POSH Workplace Complaint",
        "act": "Sexual Harassment of Women at Workplace Act, 2013",
        "fields": [
            {"id": "name", "label": "Your Name", "required": True},
            {"id": "company", "label": "Company", "required": True},
            {"id": "designation", "label": "Your Designation", "required": True},
            {"id": "respondent", "label": "Accused Name", "required": True},
            {"id": "dates", "label": "Incident Date(s)", "required": True},
            {"id": "incident", "label": "Description", "type": "textarea", "required": True},
        ],
    },
    "rti_application": {
        "title": "RTI Application",
        "act": "Right to Information Act, 2005 — Section 6(1)",
        "fields": [
            {"id": "name", "label": "Applicant Name", "required": True},
            {"id": "address", "label": "Applicant Address", "type": "textarea", "required": True},
            {"id": "phone", "label": "Phone Number", "required": True},
            {
                "id": "dept",
                "label": "Public Authority / Department",
                "required": True,
                "placeholder": "e.g. District Collector Office",
            },
            {
                "id": "info",
                "label": "Information Sought",
                "type": "textarea",
                "required": True,
                "placeholder": "1. ...\n2. ...",
            },
            {
                "id": "period",
                "label": "Period",
                "required": False,
                "placeholder": "e.g. FY 2023–24",
            },
            {
                "id": "fee",
                "label": "Fee Mode",
                "type": "select",
                "required": False,
                "opts": ["Court Fee Stamp ₹10", "Indian Postal Order ₹10", "BPL (exempt from fee)"],
            },
        ],
    },
    "police_complaint": {
        "title": "Police Complaint (FIR Request)",
        "act": "Bharatiya Nagarik Suraksha Sanhita, 2023 — Section 173",
        "fields": [
            {"id": "name", "label": "Complainant Name", "required": True},
            {"id": "address", "label": "Address", "type": "textarea", "required": True},
            {"id": "phone", "label": "Phone", "required": True},
            {"id": "station", "label": "Police Station", "required": True},
            {"id": "date", "label": "Incident Date", "type": "date", "required": True},
            {"id": "place", "label": "Place of Incident", "required": True},
            {
                "id": "accused",
                "label": "Accused Name(s)",
                "required": False,
                "placeholder": "Leave blank if unknown",
            },
            {"id": "details", "label": "Details of Offence", "type": "textarea", "required": True},
        ],
    },
    "eviction_notice": {
        "title": "Tenant Eviction Notice",
        "act": "Transfer of Property Act, 1882 & State Rent Control Acts",
        "fields": [
            {"id": "landlord", "label": "Landlord Name", "required": True},
            {"id": "tenant", "label": "Tenant Name", "required": True},
            {"id": "property", "label": "Property Address", "type": "textarea", "required": True},
            {
                "id": "reason",
                "label": "Reason for Eviction",
                "type": "select",
                "required": True,
                "opts": [
                    "Non-payment of rent",
                    "Expiry of agreement",
                    "Personal use",
                    "Misuse of property",
                ],
            },
            {"id": "vacate_by", "label": "Vacate By Date", "type": "date", "required": True},
        ],
    },
    "rent_dispute": {
        "title": "Rent Dispute Complaint",
        "act": "State Rent Control Acts",
        "fields": [
            {"id": "tenant", "label": "Tenant Name", "required": True},
            {"id": "landlord", "label": "Landlord Name", "required": True},
            {"id": "property", "label": "Property Address", "type": "textarea", "required": True},
            {"id": "rent", "label": "Agreed Rent (₹/month)", "required": True},
            {
                "id": "dispute",
                "label": "Dispute Type",
                "type": "select",
                "required": True,
                "opts": [
                    "Excessive rent demanded",
                    "Security deposit not returned",
                    "Essential services cut",
                    "Illegal eviction attempt",
                ],
            },
            {"id": "details", "label": "Details", "type": "textarea", "required": True},
        ],
    },
}


def _field_value(fields: Dict[str, Any], field_id: str) -> str:
    return str(fields.get(field_id, "") or "").strip()


def _required_value(fields: Dict[str, Any], field_id: str) -> str:
    value = _field_value(fields, field_id)
    return value if value else "[Not provided]"


def _today() -> str:
    return datetime.now().strftime("%d %B %Y")


def _header_block(title: str, act: str, today: str, language: str) -> List[str]:
    return [
        f"Date: {today}",
        "",
        f"Document: {title}",
        f"Governing Law: {act}",
        f"Output Language: {language}",
        "Draft only. Verify facts, applicable law, and local filing requirements before use.",
        "",
    ]


def _field_lines(fields_meta: List[Dict[str, Any]], values: Dict[str, Any]) -> List[str]:
    lines: List[str] = ["Particulars:"]
    for field in fields_meta:
        fid = field["id"]
        value = _required_value(values, fid)
        lines.append(f"- {field['label']}: {value}")
    lines.append("")
    return lines


def _sign_block(values: Dict[str, Any], name_keys: List[str]) -> List[str]:
    name = ""
    for key in name_keys:
        candidate = _field_value(values, key)
        if candidate:
            name = candidate
            break
    return [
        "Declaration:",
        "I state that the above information is true to the best of my knowledge and belief.",
        "",
        "Signature:",
        name or "[Applicant Name]",
        f"Date: {_today()}",
        "",
    ]


def _draft_rti(values: Dict[str, Any], today: str, act: str, title: str, language: str) -> str:
    lines = _header_block(title, act, today, language)
    lines.extend(
        [
            "TO,",
            "The Public Information Officer,",
            _required_value(values, "dept"),
            "",
            f"DATE: {today}",
            "",
            "SUBJECT: Application for Information under the Right to Information Act, 2005 — Section 6(1)",
            "",
            f"I, {_required_value(values, 'name')}, residing at {_required_value(values, 'address')}, "
            f"Phone: {_required_value(values, 'phone')}, hereby seek the following information:",
            "",
            _required_value(values, "info"),
            "",
            f"Period: {_field_value(values, 'period') or 'As applicable'}",
            f"Fee Mode: {_field_value(values, 'fee') or 'As applicable'}",
            "",
            "Yours faithfully,",
            _required_value(values, "name"),
            f"Date: {today}",
            "",
            f"Language requested: {language}",
        ]
    )
    return "\n".join(lines)


def _draft_generic(
    values: Dict[str, Any],
    fields_meta: List[Dict[str, Any]],
    title: str,
    act: str,
    today: str,
    language: str,
    name_keys: List[str],
) -> str:
    lines = _header_block(title, act, today, language)
    lines.extend(_field_lines(fields_meta, values))
    lines.extend(_sign_block(values, name_keys))
    lines.append(f"Language requested: {language}")
    return "\n".join(lines)


def generate_document(template: str, fields: Dict[str, Any], language: str = "en") -> str:
    """Generate a drafted legal document for the given template and field values."""
    values = dict(fields or {})
    meta = TEMPLATE_REGISTRY.get(template)
    if not meta:
        # Fallback for unknown templates: generic field listing.
        today = _today()
        lines = [
            f"Date: {today}",
            "",
            f"Template: {template}",
            "",
            "Details:",
        ]
        for key, value in values.items():
            cleaned = str(value).strip()
            if cleaned:
                lines.append(f"- {key}: {cleaned}")
        lines.extend(
            [
                "",
                "Declaration:",
                "I state that the above information is true to the best of my knowledge.",
                "",
                "Signature:",
                values.get("name", "[Applicant Name]"),
                "",
                f"Language requested: {language}",
            ]
        )
        return "\n".join(lines)

    title = meta["title"]
    act = meta["act"]
    today = _today()
    fields_meta = meta.get("fields", [])

    if template == "rti_application":
        return _draft_rti(values, title=title, act=act, today=today, language=language)

    name_keys = ["name", "complainant", "tenant", "applicant", "landlord"]
    return _draft_generic(
        values,
        fields_meta=fields_meta,
        title=title,
        act=act,
        today=today,
        language=language,
        name_keys=name_keys,
    )


def validate_document_fields(template: str, fields: Dict[str, Any]) -> None:
    """Validate a document request before rendering user-provided information."""
    meta = TEMPLATE_REGISTRY.get(template)
    if meta is None:
        raise ValueError("Choose a valid document template.")
    field_ids = {field["id"] for field in meta["fields"]}
    unknown_fields = set(fields) - field_ids
    if unknown_fields:
        raise ValueError("The request contains fields that do not belong to this template.")

    invalid_values = [
        field_id
        for field_id, value in fields.items()
        if not isinstance(value, str) or len(value) > 5_000
    ]
    if invalid_values:
        raise ValueError("Document field values must be text no longer than 5,000 characters.")

    missing_fields = [
        field["label"]
        for field in meta["fields"]
        if field["required"] and not _field_value(fields, field["id"])
    ]
    if missing_fields:
        raise ValueError(f"Complete the required fields: {', '.join(missing_fields)}")


def list_templates() -> List[Dict[str, Any]]:
    """Return a list of available document templates with metadata."""
    return [
        {
            "id": tid,
            "title": meta["title"],
            "act": meta["act"],
            "fields": [dict(field) for field in meta["fields"]],
        }
        for tid, meta in TEMPLATE_REGISTRY.items()
    ]
