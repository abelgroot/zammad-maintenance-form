import asyncio
from dataclasses import dataclass, field
from datetime import datetime

from app.config import settings
from app.doc_registry import get_or_create_doc_number, get_overrides
from app.school_lookup import lookup_school_id
from app.zammad_client import zammad_client


def _fmt(dt: str | None) -> str:
    if not dt:
        return ""
    try:
        return datetime.fromisoformat(dt.replace("Z", "+00:00")).strftime("%d-%m-%Y")
    except ValueError:
        return dt


def local_iso(dt: str | None) -> str:
    """Zammad timestamps are UTC ('...Z'); returns local time as
    YYYY-MM-DDTHH:MM:SS (the container clock is set to local time)."""
    if not dt:
        return ""
    try:
        return (
            datetime.fromisoformat(dt.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
            .isoformat(timespec="seconds")
        )
    except ValueError:
        return ""


def _last_close(ticket: dict) -> str | None:
    """Zammad sets close_at only on the FIRST close; last_close_at moves every
    time the ticket is closed again, which is the completion time we want."""
    return ticket.get("last_close_at") or ticket.get("close_at")


def _agent_display_name(user: dict) -> str:
    name = f"{user.get('firstname', '')} {user.get('lastname', '')}".strip()
    return name or user.get("login", "")


@dataclass
class FormContext:
    ticket_id: int
    ticket_number: str
    doc_number: str
    contract_title: str
    school_name: str
    school_id: str | None
    region: str
    date_of_request: str
    date_of_support_started: str
    date_of_support_completion: str
    detail_issue: str
    faulty_type: str
    resolution_status: str
    resolution_method: str
    support_giver_name: str
    owner_login: str | None
    organization_id: int | None
    close_at_raw: str | None
    generated_at: str
    materials: list = field(default_factory=list)
    ticket_created_at: str = ""  # local time, for the Forms page; not printed on the PDF


async def build_form_context(ticket_id: int, ticket: dict | None = None) -> FormContext:
    ticket = ticket or await zammad_client.get_ticket(ticket_id)

    if ticket.get("state") != "closed":
        raise ValueError(f"ticket {ticket_id} is not closed (state={ticket.get('state')})")

    org = None
    if ticket.get("organization_id"):
        org = await zammad_client.get_organization(ticket["organization_id"])

    school_name = org["name"] if org else ticket.get("organization") or ""
    region = (org or {}).get("region", "")

    school_id = lookup_school_id(school_name, region)

    article_ids = ticket.get("article_ids", [])
    articles = await asyncio.gather(*(zammad_client.get_article(aid) for aid in article_ids))

    customer_articles = [a for a in articles if a.get("sender") == "Customer"]
    agent_notes = [
        a for a in articles if a.get("sender") == "Agent" and a.get("internal")
    ]

    detail_issue = _strip_html(customer_articles[0]["body"]) if customer_articles else ""
    resolution_method = _strip_html(agent_notes[-1]["body"]) if agent_notes else ""
    # A document is only ever generated for a closed ticket, so it is always
    # complete — a missing internal note must not print "Pending".
    resolution_status = "Complete"

    support_giver_name = ""
    owner_login = None
    if ticket.get("owner_id") and ticket.get("owner") != "-":
        owner_user = await zammad_client.get_user(ticket["owner_id"])
        support_giver_name = _agent_display_name(owner_user)
        owner_login = ticket.get("owner")

    doc_number = get_or_create_doc_number(ticket["id"], ticket["number"])

    overrides = get_overrides(ticket["id"])
    if overrides.get("detail_issue"):
        detail_issue = overrides["detail_issue"]
    if overrides.get("resolution_method"):
        resolution_method = overrides["resolution_method"]

    return FormContext(
        ticket_id=ticket["id"],
        ticket_number=ticket["number"],
        doc_number=doc_number,
        contract_title=settings.contract_title,
        school_name=school_name,
        school_id=school_id,
        region=region,
        date_of_request=_fmt(ticket.get("created_at")),
        date_of_support_started=_fmt(ticket.get("created_at")),
        date_of_support_completion=_fmt(_last_close(ticket)),
        detail_issue=detail_issue,
        faulty_type=ticket.get("issuetype") or ticket.get("issuecatagory") or "",
        resolution_status=resolution_status,
        resolution_method=resolution_method,
        support_giver_name=support_giver_name,
        owner_login=owner_login,
        organization_id=ticket.get("organization_id"),
        close_at_raw=_last_close(ticket),
        generated_at=datetime.now().strftime("%d-%m-%Y %H:%M"),
        materials=[{}, {}, {}],
        ticket_created_at=local_iso(ticket.get("created_at")),
    )


def _strip_html(html: str) -> str:
    import re

    text = re.sub(r"<[^>]+>", " ", html or "")
    return re.sub(r"\s+", " ", text).strip()
