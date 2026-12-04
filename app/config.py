from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    zammad_url: str
    zammad_token: str

    # Shared secret the Zammad trigger must send (as a header) so random
    # internet traffic can't trigger PDF generation / ticket writes.
    # Kept for manual curl testing; Zammad's own Webhook admin UI only
    # offers HTTP Basic Auth, so webhook_username/password below is what
    # the real Zammad trigger will actually use.
    webhook_secret: str = ""
    webhook_username: str = "zammad"
    webhook_password: str = ""

    # Path to the School Name/Region -> School ID lookup workbook.
    school_lookup_path: str = "app/lookup/school_ids.xlsx"

    output_dir: str = "output"

    # Logins (must match Zammad's own login/email) that get to see every
    # document. Everyone else who is an active Zammad Agent gets scoped to
    # only the documents for tickets they were the owner/support giver on.
    # A plain Customer (no Agent/Admin role in Zammad) gets no access at all.
    full_access_logins: str = ""

    # Only these logins may toggle the "Signed Document Collected" checkbox,
    # regardless of role — a deliberate second gate so a full/edit-access
    # user can't flip it by accident. Manageable afterwards via the admin
    # panel; this is just the bootstrap seed.
    signed_toggle_logins: str = ""

    # Only these logins may delete a generated document (e.g. one made for a
    # duplicate ticket). A separate privilege from full access: being full
    # access does NOT grant it, and it is not editable in the admin panel.
    document_delete_logins: str = ""

    # Safety net for missed Zammad webhooks: every N seconds the app compares
    # Zammad's tickets with its documents and generates / updates anything the
    # webhook missed. Tickets closed before RECONCILE_SINCE (YYYY-MM-DD) that
    # have no document are left alone (backfill them on purpose with
    # `python -m app.reconciler --since YYYY-MM-DD`).
    reconcile_enabled: bool = True
    reconcile_interval_seconds: int = 300
    reconcile_since: str = "2026-10-30"

    # Only these logins may download the document-number register (a private
    # tracking file of every number issued, including deleted ones).
    number_register_logins: str = ""

    # Only these logins may mark that the signed hard copy was handed in to the
    # Ministry office. Env-only, like delete: not role-based, not editable in the UI.
    ministry_submit_logins: str = ""

    # Safety switch: while False, the app only generates PDFs to disk and
    # never calls back into Zammad to attach files or post notes.
    write_back_to_zammad: bool = False

    contract_title: str = (
        "The Supply, Implementation, and Commissioning of Educational Private "
        "Cloud Infrastructure and Services for 300 Secondary Schools and 10 "
        "Universities on a Turnkey Basis (Maintenance and Warranty Period)"
    )


settings = Settings()
