import base64
import os
from dataclasses import asdict

from functools import lru_cache

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML

from app.config import settings
from app.doc_registry import record_document
from app.ticket_to_form import FormContext

_TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "templates")
_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

# Autoescape on: ticket text and manual edits are untrusted and WeasyPrint
# would otherwise interpret injected markup (and fetch URLs it names).
_env = Environment(loader=FileSystemLoader(_TEMPLATE_DIR), autoescape=select_autoescape(['html']))


@lru_cache(maxsize=8)
def _data_uri(path: str) -> str:
    with open(path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode()
    return f"data:image/png;base64,{encoded}"


def render_pdf(ctx: FormContext) -> str:
    """Renders the form to a PDF file on disk and returns its path."""
    template = _env.get_template("form.html")
    html_str = template.render(
        **asdict(ctx),
        ministry_logo=_data_uri(os.path.join(_STATIC_DIR, "img", "ministry_of_education_logo.png")),
        company_logo=_data_uri(os.path.join(_STATIC_DIR, "img", "chinaictc_logo.png")),
    )

    os.makedirs(settings.output_dir, exist_ok=True)
    out_path = os.path.join(settings.output_dir, f"{ctx.doc_number}_ticket-{ctx.ticket_number}.pdf")
    HTML(string=html_str).write_pdf(out_path)

    record_document(
        ticket_id=ctx.ticket_id,
        school_name=ctx.school_name,
        region=ctx.region,
        school_id=ctx.school_id,
        date_of_request=ctx.date_of_request,
        date_of_support_completion=ctx.date_of_support_completion,
        pdf_path=out_path,
        owner_login=ctx.owner_login,
        support_giver_name=ctx.support_giver_name,
        detail_issue=ctx.detail_issue,
        resolution_method=ctx.resolution_method,
        organization_id=ctx.organization_id,
        zammad_close_at=ctx.close_at_raw,
        ticket_created_at=ctx.ticket_created_at or None,
    )

    return out_path
