import io
import logging
import os
import secrets
import zipfile
from urllib.parse import urlparse

import asyncio
from datetime import datetime
from contextlib import asynccontextmanager

from fastapi.concurrency import run_in_threadpool
from fastapi import BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from app import access_control, audit_log, number_register, reconciler, sync_log
from app.config import settings
from app.doc_registry import (
    delete_document,
    _archive_signed,
    get_document_row,
    list_support_givers,
    reset_for_rework,
    search_documents,
    set_overrides,
    set_ministry_submitted,
    set_signed_collected,
    set_signed_file,
    reject_signed_file,
)
from app.excel_export import build_xlsx
from app.pdf_generator import render_pdf
from app.site_auth import SiteUser, require_zammad_user
from app.sync import sync_document_with_ticket
from app.ticket_to_form import build_form_context

_SIGNED_UPLOAD_TYPES = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}
_SIGNED_UPLOAD_MAX_BYTES = 15 * 1024 * 1024
_MAGIC = {".pdf": (b"%PDF-",), ".jpg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG\r\n\x1a\n",)}

_TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "templates")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("zammad-pdf-app")

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    task = asyncio.create_task(reconciler.reconcile_loop()) if settings.reconcile_enabled else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Zammad Maintenance Form Generator", lifespan=_lifespan)
_webhook_basic_auth = HTTPBasic(auto_error=False)

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@app.middleware("http")
async def _security_middleware(request: Request, call_next):
    """CSRF guard + hardening headers. Login is a Zammad session cookie, so a
    cross-site form post would carry it; state-changing requests from a
    browser must therefore come from our own origin. The webhook is exempt
    (server-to-server, has its own credentials)."""
    if request.method not in _SAFE_METHODS and not request.url.path.startswith("/webhook/"):
        origin = request.headers.get("origin") or request.headers.get("referer")
        if origin:
            host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
            if urlparse(origin).netloc != host:
                return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return response


_PLACEHOLDER_SECRETS = {"change-me-to-a-long-random-string", "replace-with-real-token", "changeme"}


def _secret_is_usable(value: str) -> bool:
    """A shared secret left at a published placeholder (e.g. the one in
    .env.example) is public knowledge, so it never authenticates anyone."""
    return bool(value) and value.strip().lower() not in _PLACEHOLDER_SECRETS


def _check_webhook_auth(
    x_webhook_secret: str | None,
    credentials: HTTPBasicCredentials | None,
):
    """Accepts either the shared-secret header (handy for manual curl
    testing) or HTTP Basic Auth (what Zammad's own Webhook admin screen
    sends, since that's the only auth option it offers)."""
    if _secret_is_usable(settings.webhook_secret) and x_webhook_secret and secrets.compare_digest(
        x_webhook_secret.encode(), settings.webhook_secret.encode()
    ):
        return
    if (
        settings.webhook_password
        and credentials is not None
        and secrets.compare_digest(credentials.username, settings.webhook_username)
        and secrets.compare_digest(credentials.password, settings.webhook_password)
    ):
        return
    raise HTTPException(status_code=401, detail="invalid webhook credentials")


def _extract_ticket_id(payload: dict) -> int | None:
    """Zammad's Webhook admin can send either the bare ticket object or a
    wrapped {"ticket": {...}} / {"ticket_id": ...} shape depending on the
    trigger's payload settings. Handle all of them."""
    if "id" in payload and "number" in payload:
        return payload["id"]
    ticket = payload.get("ticket")
    if isinstance(ticket, dict) and "id" in ticket:
        return ticket["id"]
    if payload.get("ticket_id"):
        return payload["ticket_id"]
    return None


_LOGIN_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in required</title>
<style>
  body {{ font-family: Arial, sans-serif; background: #f4f6f8; display: flex;
         align-items: center; justify-content: center; height: 100vh; margin: 0; }}
  .card {{ background: #fff; padding: 32px 36px; border-radius: 10px;
          box-shadow: 0 1px 6px rgba(0,0,0,.12); max-width: 380px; text-align: center; }}
  h1 {{ font-size: 18px; margin: 0 0 10px; color: #12305c; }}
  p {{ color: #555; font-size: 14px; line-height: 1.5; }}
  a.btn {{ display: inline-block; margin-top: 16px; background: #12305c; color: #fff;
          text-decoration: none; padding: 10px 22px; border-radius: 6px; font-size: 14px; }}
  a.btn:hover {{ background: #0d2447; }}
</style>
</head>
<body>
  <div class="card">
    <h1>{title}</h1>
    <p>{message}</p>
    <a class="btn" href="{login_url}">Go to Zammad login</a>
  </div>
</body>
</html>
"""


@app.get("/health")
async def health():
    return {"status": "ok", "write_back_to_zammad": settings.write_back_to_zammad}


@app.get("/", response_class=HTMLResponse)
async def search_page(request: Request):
    try:
        await require_zammad_user(request)
    except HTTPException as e:
        if e.status_code == 401:
            return HTMLResponse(
                _LOGIN_PAGE.format(
                    title="Please log in to Zammad",
                    message="Sign in to Zammad first, then come back to this page.",
                    login_url=settings.zammad_url,
                ),
                status_code=401,
            )
        if e.status_code == 503:
            return HTMLResponse(
                _LOGIN_PAGE.format(
                    title="Temporarily unavailable",
                    message="Could not reach Zammad to verify your login. Please retry in a moment.",
                    login_url=settings.zammad_url,
                ),
                status_code=503,
            )
        return HTMLResponse(
            _LOGIN_PAGE.format(
                title="Not authorized",
                message="This tool is only available to the support team and registered schools.",
                login_url=settings.zammad_url,
            ),
            status_code=403,
        )

    with open(os.path.join(_TEMPLATE_DIR, "search.html")) as f:
        return f.read()


@app.get("/whoami")
async def whoami(user: SiteUser = Depends(require_zammad_user)):
    return {
        "login": user.login,
        "display_name": user.display_name,
        "role": user.role,
        "is_full_access": user.is_full_access,
        "is_school": user.is_school,
        "can_edit": user.can_edit,
        "can_toggle_signed": user.can_toggle_signed,
        "can_delete_documents": user.can_delete_documents,
        "can_view_register": user.can_view_register,
        "can_mark_ministry": user.can_mark_ministry,
    }


_SCHOOL_HIDDEN = {"ministry_submitted_at", "ministry_submitted_by"}


def _public(doc: dict, user: SiteUser | None = None) -> dict:
    """Strips internal-only fields before a document dict goes out over
    HTTP — callers keep the raw dict (with signed_file_path) for their own
    permission checks and file-serving, but clients only ever see
    has_signed_file, never the filesystem path. Ministry hand-in tracking is
    internal to staff, so schools don't get it."""
    hidden = {"signed_file_path"} | (_SCHOOL_HIDDEN if user is None or user.is_school else set())
    return {k: v for k, v in doc.items() if k not in hidden}


def _require_admin(user: SiteUser) -> None:
    if not user.is_full_access:
        raise HTTPException(status_code=403, detail="admin access only")


class AccessGrant(BaseModel):
    login: str
    role: str
    note: str = ""


@app.get("/admin/access")
async def list_access(user: SiteUser = Depends(require_zammad_user)):
    _require_admin(user)
    rows = access_control.list_access()
    for row in rows:
        row["protected"] = access_control.is_protected(row["login"])
    return rows


@app.post("/admin/access/set-role")
async def set_access_role(body: AccessGrant, user: SiteUser = Depends(require_zammad_user)):
    _require_admin(user)
    before = access_control.get_role(body.login)
    try:
        access_control.set_role(body.login, body.role, body.note)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit_log.log(user.login, "set_access_role", target=body.login, details=f"{before} -> {body.role}")
    return access_control.list_access()


@app.post("/admin/access/remove")
async def remove_access(body: AccessGrant, user: SiteUser = Depends(require_zammad_user)):
    _require_admin(user)
    try:
        access_control.remove_grant(body.login)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit_log.log(user.login, "remove_access_grant", target=body.login)
    return access_control.list_access()


class SignedToggleGrant(BaseModel):
    login: str
    allowed: bool


@app.post("/admin/access/signed-toggle")
async def set_signed_toggle_permission(
    body: SignedToggleGrant, user: SiteUser = Depends(require_zammad_user)
):
    _require_admin(user)
    access_control.set_can_toggle_signed(body.login, body.allowed)
    audit_log.log(
        user.login,
        "set_can_toggle_signed",
        target=body.login,
        details=f"allowed={body.allowed}",
    )
    return access_control.list_access()


@app.get("/admin/audit")
async def get_audit_log(
    actor: str | None = None,
    target: str | None = None,
    action: str | None = None,
    user: SiteUser = Depends(require_zammad_user),
):
    _require_admin(user)
    return audit_log.search(actor=actor, target=target, action=action)


@app.get("/documents/search")
async def documents_search(
    doc_number: str | None = None,
    school_name: str | None = None,
    date: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    signed_collected: bool | None = None,
    ministry_submitted: bool | None = None,
    support_giver: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    user: SiteUser = Depends(require_zammad_user),
):
    # Every logged-in staff member can see (view) every document company-
    # wide — editing/downloading is what's restricted to the ticket's own
    # support giver (see _can_modify), not visibility. A school only ever
    # sees documents for its own organization.
    rows = search_documents(
        doc_number=doc_number,
        school_name=school_name,
        date=date,
        date_from=date_from,
        date_to=date_to,
        signed_collected=signed_collected,
        ministry_submitted=ministry_submitted,
        support_giver=support_giver,
        created_from=created_from,
        created_to=created_to,
        organization_id=user.organization_id if user.is_school else None,
    )
    return [_public(r, user) for r in rows]


_EXPORT_MAX_ROWS = 20000


@app.get("/documents/export.xlsx")
async def documents_export(
    doc_number: str | None = None,
    school_name: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    signed_collected: bool | None = None,
    ministry_submitted: bool | None = None,
    support_giver: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    user: SiteUser = Depends(require_zammad_user),
):
    """The filtered list as Excel, same filters and visibility as the search
    (schools: own organization only, no Ministry columns), without the
    100-row display cap."""
    filters = {
        "Document No.": doc_number, "School name": school_name, "Completed from": date_from,
        "Completed to": date_to, "Support giver": support_giver,
        "Ticket created from": created_from, "Ticket created to": created_to,
        "Collected": None if signed_collected is None else ("Yes" if signed_collected else "No"),
        "Submitted to Ministry": None if ministry_submitted is None or user.is_school
        else ("Yes" if ministry_submitted else "No"),
    }
    rows = search_documents(
        doc_number=doc_number,
        school_name=school_name,
        date_from=date_from,
        date_to=date_to,
        signed_collected=signed_collected,
        ministry_submitted=None if user.is_school else ministry_submitted,
        support_giver=support_giver,
        created_from=created_from,
        created_to=created_to,
        organization_id=user.organization_id if user.is_school else None,
        limit=_EXPORT_MAX_ROWS,
    )
    data = await run_in_threadpool(
        build_xlsx, [_public(r, user) for r in rows], not user.is_school, filters
    )
    audit_log.log(user.login, "export_excel", details=f"{len(rows)} documents; " + ", ".join(
        f"{k}={v}" for k, v in filters.items() if v not in (None, "")))
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename=maintenance-forms-{datetime.now():%Y-%m-%d}.xlsx",
            "Cache-Control": "no-store",
        },
    )


@app.get("/documents/support-givers")
async def documents_support_givers(user: SiteUser = Depends(require_zammad_user)):
    """Names for the Support Giver filter (a school only sees its own)."""
    return list_support_givers(organization_id=user.organization_id if user.is_school else None)


def _get_document(doc_number: str) -> dict:
    exact = search_documents(doc_number=doc_number, exact=True, limit=1)
    if not exact:
        raise HTTPException(status_code=404, detail="document not found")
    return exact[0]


def _can_modify(user: SiteUser, doc: dict) -> bool:
    """Editing text is restricted to the ticket's own support giver (or a
    full-access user). Schools can never edit — see SiteUser.can_edit."""
    if user.is_full_access:
        return True
    return user.can_edit and doc.get("owner_login") == user.login


def _can_access_signed_file(user: SiteUser, doc: dict) -> bool:
    """Who may upload a signed scan, or view/download one already uploaded:
    the school the document belongs to, the ticket's own support giver, a
    full-access user, or a designated reviewer (can_toggle_signed) — the
    reviewer must be able to see the file they're about to Accept even if
    they're neither full-access nor the ticket's owner."""
    if user.is_full_access or user.can_toggle_signed:
        return True
    if user.is_school:
        return doc.get("organization_id") == user.organization_id
    return user.can_edit and doc.get("owner_login") == user.login


def _can_upload_signed(user: SiteUser, doc: dict) -> bool:
    """Only the document's own school and the ticket's own support giver may
    upload (or re-upload) the signed scan."""
    if user.is_school:
        return doc.get("organization_id") == user.organization_id
    return user.can_edit and doc.get("owner_login") == user.login


@app.get("/documents/{doc_number}/pdf")
async def document_pdf(
    doc_number: str,
    download: bool = False,
    user: SiteUser = Depends(require_zammad_user),
):
    doc = _get_document(doc_number)
    if user.is_school:
        if doc.get("organization_id") != user.organization_id:
            raise HTTPException(status_code=403, detail="not your school's document")
    elif download and not _can_modify(user, doc):
        raise HTTPException(
            status_code=403,
            detail="only the ticket's support giver (or full access) can download this document",
        )
    if not doc["pdf_path"] or not os.path.exists(doc["pdf_path"]):
        raise HTTPException(status_code=404, detail="pdf file missing")
    return FileResponse(
        doc["pdf_path"],
        media_type="application/pdf",
        filename=os.path.basename(doc["pdf_path"]) if download else None,
        headers={"Cache-Control": "no-store"},
    )


class DocumentEdit(BaseModel):
    detail_issue: str
    resolution_method: str


@app.post("/documents/{doc_number}/edit")
async def edit_document(
    doc_number: str,
    edit: DocumentEdit,
    user: SiteUser = Depends(require_zammad_user),
):
    doc = _get_document(doc_number)
    if not _can_modify(user, doc):
        raise HTTPException(
            status_code=403,
            detail="only the ticket's support giver (or full access) can edit this document",
        )
    set_overrides(doc["ticket_id"], edit.detail_issue, edit.resolution_method)

    # While the ticket is reopened the text is only stored; the PDF is
    # rebuilt from it when the ticket is closed again.
    if not doc.get("ticket_open"):
        ctx = await build_form_context(doc["ticket_id"])
        await run_in_threadpool(render_pdf, ctx)

    audit_log.log(
        user.login,
        "edit_document",
        target=doc_number,
        details=(
            f"detail_issue: {doc['detail_issue']!r} -> {edit.detail_issue!r}; "
            f"resolution_method: {doc['resolution_method']!r} -> {edit.resolution_method!r}"
        ),
    )
    return _public(_get_document(doc_number), user)


class SignedCollected(BaseModel):
    collected: bool


@app.post("/documents/{doc_number}/signed")
async def set_document_signed(
    doc_number: str,
    body: SignedCollected,
    user: SiteUser = Depends(require_zammad_user),
):
    # This is the "Accept" action (collected=True) a designated reviewer
    # takes after inspecting an uploaded scan, or its undo — and also the
    # manual fallback for a document with no upload at all (e.g. the school
    # mailed in the physical paper). Deliberately bypasses per-agent/school
    # ownership scoping: the designated signed-toggle users handle physical
    # paperwork collection across every ticket, not just their own.
    if not user.can_toggle_signed:
        raise HTTPException(
            status_code=403,
            detail="only designated users may mark a document as collected",
        )
    doc = _get_document(doc_number)
    set_signed_collected(doc["ticket_id"], body.collected)
    audit_log.log(
        user.login,
        "set_signed_collected",
        target=doc_number,
        details=f"{bool(doc['signed_collected'])} -> {body.collected}",
    )
    return _public(_get_document(doc_number), user)


class MinistrySubmitted(BaseModel):
    submitted: bool


@app.post("/documents/{doc_number}/ministry")
async def set_document_ministry(
    doc_number: str,
    body: MinistrySubmitted,
    user: SiteUser = Depends(require_zammad_user),
):
    """Records that the signed hard copy was handed in to the Ministry office
    (or undoes it). Only MINISTRY_SUBMIT_LOGINS; the document must already be
    Collected, since only a collected hard copy can be handed in."""
    if not user.can_mark_ministry:
        raise HTTPException(status_code=403, detail="only designated users may record Ministry submission")
    doc = _get_document(doc_number)
    if body.submitted and not doc["signed_collected"]:
        raise HTTPException(status_code=409, detail="accept the signed copy (Collected) before marking it submitted")
    set_ministry_submitted(doc["ticket_id"], body.submitted, user.login)
    audit_log.log(
        user.login,
        "set_ministry_submitted",
        target=doc_number,
        details=f"{bool(doc.get('ministry_submitted_at'))} -> {body.submitted}",
    )
    return _public(_get_document(doc_number), user)


class RejectBody(BaseModel):
    reason: str = ""


@app.post("/documents/{doc_number}/reject-signed")
async def reject_document_signed(
    doc_number: str,
    body: RejectBody,
    user: SiteUser = Depends(require_zammad_user),
):
    """Reviewer (same privilege as Accept) rejects an uploaded scan: the file
    is archived and the school/agent must upload a corrected one."""
    if not user.can_toggle_signed:
        raise HTTPException(status_code=403, detail="only designated reviewers may reject")
    doc = _get_document(doc_number)
    if doc["signed_collected"]:
        raise HTTPException(status_code=409, detail="already accepted; Undo first")
    if not doc.get("signed_file_path"):
        raise HTTPException(status_code=409, detail="no uploaded copy to reject")
    reason = body.reason.strip()[:500]
    reject_signed_file(doc["ticket_id"], reason)
    audit_log.log(user.login, "reject_signed_document", target=doc_number, details=reason or "no reason given")
    return _public(_get_document(doc_number), user)


@app.delete("/documents/{doc_number}")
async def delete_document_endpoint(doc_number: str, user: SiteUser = Depends(require_zammad_user)):
    """Restricted to DOCUMENT_DELETE_LOGINS (a separate privilege, not implied
    by full access): removes a document (e.g. one generated for a duplicate
    ticket). It disappears from the list and its files are moved aside; the
    number is not reused, and the ticket is not regenerated if Zammad fires
    its webhook again."""
    if not user.can_delete_documents:
        raise HTTPException(status_code=403, detail="you do not have permission to delete documents")
    doc = _get_document(doc_number)
    delete_document(doc["ticket_id"])
    audit_log.log(
        user.login,
        "delete_document",
        target=doc_number,
        details=f"ticket #{doc['ticket_number']} ({doc.get('school_name') or ''}); was collected={bool(doc['signed_collected'])}",
    )
    return {"status": "deleted", "doc_number": doc_number}


@app.post("/documents/{doc_number}/sync")
async def sync_document(doc_number: str, user: SiteUser = Depends(require_zammad_user)):
    """Manual fallback for a missed Zammad webhook: re-reads the ticket's
    current state and applies a reopen (reset to Not collected) or a
    re-close (regenerate the PDF). Same audience as editing/accepting."""
    doc = _get_document(doc_number)
    if not (_can_modify(user, doc) or user.can_toggle_signed):
        raise HTTPException(status_code=403, detail="not authorized to sync this document")
    outcome = await sync_document_with_ticket(doc["ticket_id"], actor=user.login)
    sync_log.log_event("manual", doc["ticket_id"], outcome, doc["ticket_number"])
    return _public(_get_document(doc_number), user)


@app.post("/documents/{doc_number}/upload-signed")
async def upload_signed_document(
    doc_number: str,
    file: UploadFile = File(...),
    user: SiteUser = Depends(require_zammad_user),
):
    """The school (or, on their behalf, the ticket's support giver / a
    full-access user) uploads a scan of the stamped, signed paper copy.
    This alone does not mark the document collected — a designated
    reviewer must inspect it and click Accept (see
    set_document_signed above) before it counts."""
    doc = _get_document(doc_number)
    if not _can_upload_signed(user, doc):
        raise HTTPException(status_code=403, detail="only the school or the ticket's support agent may upload")
    if doc["signed_collected"]:
        raise HTTPException(status_code=409, detail="this document is already accepted; ask the reviewer to Undo before re-uploading")

    ext = _SIGNED_UPLOAD_TYPES.get(file.content_type)
    if not ext:
        raise HTTPException(status_code=400, detail="only PDF, JPG, or PNG files are accepted")

    # Read at most limit+1 bytes so an oversized upload is never fully buffered.
    contents = await file.read(_SIGNED_UPLOAD_MAX_BYTES + 1)
    if len(contents) > _SIGNED_UPLOAD_MAX_BYTES:
        raise HTTPException(status_code=400, detail="file too large (max 15MB)")
    # The Content-Type header is client-supplied; trust the file's own bytes.
    if not any(contents.startswith(sig) for sig in _MAGIC.get(ext, ())):
        raise HTTPException(status_code=400, detail="file content does not match its type")

    signed_dir = os.path.join(settings.output_dir, "signed")
    os.makedirs(signed_dir, exist_ok=True)
    signed_path = os.path.join(signed_dir, f"{doc_number}{ext}")
    # Never overwrite a previous scan in place: archive it first so a re-upload
    # (even with the same extension) keeps the old file.
    if doc.get("signed_file_path"):
        _archive_signed(doc["signed_file_path"], "superseded")
    with open(signed_path, "wb") as f:
        f.write(contents)

    set_signed_file(doc["ticket_id"], signed_path)
    audit_log.log(
        user.login,
        "upload_signed_document",
        target=doc_number,
        details=f"{'re-uploaded' if doc.get('signed_file_path') else 'uploaded'} by {'school' if user.is_school else 'support agent'} ({file.filename})",
    )
    return _public(_get_document(doc_number), user)


@app.get("/documents/{doc_number}/signed-file")
async def download_signed_file(
    doc_number: str,
    download: bool = False,
    user: SiteUser = Depends(require_zammad_user),
):
    doc = _get_document(doc_number)
    if not _can_access_signed_file(user, doc):
        raise HTTPException(status_code=403, detail="not authorized to view this file")
    path = doc.get("signed_file_path")
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="no signed copy uploaded yet")
    return FileResponse(
        path,
        filename=os.path.basename(path) if download else None,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/documents/signed-files/zip")
async def download_signed_files_zip(
    doc_numbers: str,
    user: SiteUser = Depends(require_zammad_user),
):
    """Bulk-downloads the uploaded signed scans for several finalized
    (Collected) documents as a single ZIP. Restricted to full-access users
    and the designated reviewers — the same audience that
    accepts documents as collected — since this is a bulk-export/reporting
    action, not ordinary per-document access."""
    if not (user.is_full_access or user.can_toggle_signed):
        raise HTTPException(
            status_code=403,
            detail="only full-access or designated reviewers can bulk-download",
        )
    numbers = [n.strip() for n in doc_numbers.split(",") if n.strip()]
    if not numbers:
        raise HTTPException(status_code=400, detail="no documents specified")

    buf = io.BytesIO()
    added = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for doc_number in numbers:
            try:
                doc = _get_document(doc_number)
            except HTTPException:
                continue
            path = doc.get("signed_file_path")
            if path and os.path.exists(path):
                zf.write(path, arcname=f"{doc_number}{os.path.splitext(path)[1]}")
                added += 1
    if not added:
        raise HTTPException(status_code=404, detail="none of the selected documents have a signed copy")

    buf.seek(0)
    audit_log.log(
        user.login,
        "bulk_download_signed_files",
        target=", ".join(numbers),
        details=f"{added} file(s) zipped",
    )
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=signed-documents.zip"},
    )


async def _process_webhook(ticket_id: int) -> None:
    """Runs after the webhook has already been answered. Zammad gives up on a
    slow or failed delivery, so the work happens here with its own retries,
    and every outcome is recorded for the Sync Status panel."""
    error = None
    for attempt in range(3):
        try:
            outcome = await sync_document_with_ticket(ticket_id, actor="system:zammad-webhook")
            sync_log.log_event("webhook", ticket_id, outcome)
            return
        except Exception as e:
            error = e
            log.warning("webhook sync of ticket %s failed (attempt %s): %r", ticket_id, attempt + 1, e)
            await asyncio.sleep(5 * (attempt + 1))
    sync_log.log_event("webhook", ticket_id, "error", error=repr(error))


@app.post("/webhook/ticket-closed")
async def ticket_closed(
    payload: dict,
    background: BackgroundTasks,
    x_webhook_secret: str | None = Header(default=None),
    credentials: HTTPBasicCredentials | None = Depends(_webhook_basic_auth),
):
    _check_webhook_auth(x_webhook_secret, credentials)

    ticket_id = _extract_ticket_id(payload)
    if not ticket_id:
        raise HTTPException(status_code=400, detail="payload missing ticket id")

    sync_log.set_state(
        "last_webhook", {"at": datetime.now().isoformat(timespec="seconds"), "ticket_id": int(ticket_id)}
    )
    background.add_task(_process_webhook, int(ticket_id))
    return {"status": "accepted", "ticket_id": int(ticket_id)}


@app.get("/admin/number-register.xlsx")
async def download_number_register(user: SiteUser = Depends(require_zammad_user)):
    """Private to NUMBER_REGISTER_LOGINS: every document number in sequence,
    including deleted ones and any gaps."""
    if not user.can_view_register:
        raise HTTPException(status_code=403, detail="this file is private")
    audit_log.log(user.login, "download_number_register")
    return StreamingResponse(
        io.BytesIO(number_register.make_xlsx()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename=document-number-register.xlsx",
            "Cache-Control": "no-store",
        },
    )


@app.get("/admin/sync-status")
async def sync_status(user: SiteUser = Depends(require_zammad_user)):
    _require_admin(user)
    return {
        "enabled": settings.reconcile_enabled,
        "interval_seconds": settings.reconcile_interval_seconds,
        "since": settings.reconcile_since,
        "last_webhook": sync_log.get_state("last_webhook"),
        "last_reconcile": sync_log.get_state("last_reconcile"),
        "events": sync_log.recent_events(50),
    }


@app.post("/admin/sync-now")
async def sync_now(user: SiteUser = Depends(require_zammad_user)):
    _require_admin(user)
    summary = await reconciler.reconcile_once("manual")
    audit_log.log(user.login, "sync_now", details=f"checked={summary['checked']} synced={summary['synced']} errors={summary['errors']}")
    return summary


@app.get("/tickets/{ticket_id}/form")
async def generate_form(
    ticket_id: int,
    x_webhook_secret: str | None = Header(default=None),
    credentials: HTTPBasicCredentials | None = Depends(_webhook_basic_auth),
):
    """Manual/on-demand generation, mainly for testing against real tickets."""
    _check_webhook_auth(x_webhook_secret, credentials)
    existing = get_document_row(ticket_id)
    if existing and existing["deleted_at"]:
        raise HTTPException(status_code=410, detail="this document was deleted")
    try:
        ctx = await build_form_context(ticket_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    pdf_path = await run_in_threadpool(render_pdf, ctx)
    return FileResponse(pdf_path, media_type="application/pdf", filename=f"ticket-{ctx.ticket_number}.pdf")
