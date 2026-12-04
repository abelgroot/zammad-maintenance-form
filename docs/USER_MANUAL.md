# User manual

For **schools**, **support agents** and **reviewers**. No technical knowledge needed.

## 1. Sign in

There is no separate password for this tool. Sign in to Zammad first (your school or staff
account), then open the **Forms** page at `https://<your-zammad-address>/forms/`.
If you see *"Please log in to Zammad"*, sign in to Zammad and reload. If you see
*"Temporarily unavailable"*, wait a minute and retry.

Change the first password you were given the first time you sign in to Zammad
(profile picture → Profile → Password).

## 2. The process in one picture

```
School opens a ticket ─► Agent fixes the problem and closes the ticket
        ─► Form is generated automatically (MSF-YYYY-NNNNN)
        ─► School/agent downloads, prints, SIGNS and STAMPS it
        ─► Scan is uploaded on the Forms page  ─► status: Pending Review
        ─► Reviewer Accepts ─► status: Collected      (or Rejects with a reason ─► upload again)
```

## 3. The Forms page

Top right shows who you are and your role. The filter bar has two modes:

- **Simple** (default): Document No., School Name and Completed Period.
- **Advanced** (click **Advanced ▾**): adds Completed From / To, Collected, Support Giver and Ministry. Click **Simple ▴** to go back; this clears the advanced filters. Your browser remembers the mode you last used. Choosing *Custom range* opens Advanced automatically.

The filters:

| Filter | Meaning |
|--------|---------|
| Document No. | e.g. `MSF-2026-00011` (partial text works) |
| School Name | partial name works |
| Completed Period | quick choice: Today, This week, This month, Last month, This year (fills the two dates below) |
| Completed From / To | completion date range; leave one empty for "from this date on" or "up to this date" |
| Collected | All / Collected / Not collected |
| Support Giver | the agent who handled the ticket (list of names on existing forms) |
| Ministry | All / Submitted / Not submitted (staff only) |

**Export to Excel** (above the table) downloads every document matching the current filters, not only the 100 shown, with status, dates, issue and resolution text. A second sheet lists the filters used. Staff also get the Ministry columns. **Export scans** (reviewers) is different: it downloads the signed scans of selected rows as a ZIP.

The table shows document number, ticket number, school, region, support giver, completion date,
actions and the collection status. At most the newest **100** documents are shown; narrow the
search if you need older ones.

### Actions (icons in the Actions column)

| Icon | Action | Who |
|------|--------|-----|
| 👁 | View the PDF in a pop-up | everyone who can see the row |
| ⬇ | Download the PDF | the ticket's support giver, full-access staff (and the school for its own forms) |
| ✎ | Edit *Detail Issue* / *Method taken to resolve*, then **Save & Regenerate PDF** | the ticket's support giver, full-access staff (never schools) |
| ↻ | Sync with Zammad (use if a ticket was reopened/closed again and the form looks out of date) | editors and reviewers |
| 🗑 | Delete a document (e.g. duplicate ticket) | only a few named administrators |

## 4. For schools

1. Open a ticket in Zammad describing the problem. Write it clearly: this text becomes the *Detail Issue* on the form.
2. When the agent closes the ticket, find your form on the Forms page (you only see your own school's forms).
3. Download → print → **sign and stamp** → scan (PDF, JPG or PNG, max **15 MB**).
4. Click **Upload** in the *Collected* column and choose the scan.
5. The status becomes **Pending Review**. Wait for the reviewer.
6. If the status is **Rejected**, read the reason shown, fix the scan and click **Upload** again.
7. **Collected** means your form is complete. Nothing more to do.

You can replace a scan with **Re-upload** while it is still *Pending Review*. After it is
*Collected* you must ask the reviewer to **Undo** first.

## 5. For support agents

- You see all forms, but can edit/download only those of tickets you own.
- Write an **internal note** on the ticket describing how you solved it: the **last internal agent note** becomes *Method taken to resolve the issue*. Keep it short and factual; Amharic text is supported.
- Fix wording with ✎ if needed. Saving regenerates the PDF and is recorded in the audit log.
- You may upload the signed scan on a school's behalf.
- If a ticket is **reopened**, the form's collected status and signed scan are reset (old scans are archived, not deleted). Close it again to rebuild the form.

## 6. For reviewers

- **Accept** marks a form *Collected*; **Undo** reverses it.
- **Reject** asks for a corrected scan; give a short reason (max 500 characters). A rejected scan is archived.
- **Export** (button above the table) lets you tick documents and download their signed scans as one ZIP.
- Accepting is also possible without an upload (for example the paper arrived by post).

## 6a. Ministry hand-in (designated users only)

After a form is **Collected**, the signed paper copy is taken to the Ministry office. The
**Ministry** column records this. Staff can see it, and schools don't.

- **Mark submitted** appears only for the designated users and only on *Collected* forms. Click it
  when the hard copy has been handed in. The column then shows **Submitted DD-MM-YYYY**; hover to see who recorded it.
- **Undo** removes the mark if it was set by mistake.
- Use the **Ministry** filter (*Not submitted*) with **Collected = Collected** to list what still has to go to the Ministry.
- Reopening a ticket does not clear the mark, because the paper was physically handed in.

## 7. Administrators (extra panels)

Full-access administrators see panels above the table:

- **Sync status** – last webhook, last 5-minute check, recent events, **Sync now** button.
- **Access** – give people the *read only*, *edit* or *full* role, and the permission to accept documents.
- **Audit log** – who did what, filterable by person, document or action.
- A named few can also download the **document number register** (Excel) listing every number issued, including deleted ones.

## 8. Roles at a glance

| Role | Sees | Edits text | Downloads PDF | Uploads scan | Accepts |
|------|------|-----------|---------------|--------------|---------|
| School | own school only | no | own school | yes (own) | no |
| Agent – read only | all | no | no | no | no |
| Agent – edit (default) | all | own tickets | own tickets | own tickets | only if granted |
| Full access | all | all | all | own tickets | yes |

## 9. Troubleshooting

| Problem | What to do |
|---------|------------|
| No form after closing a ticket | Wait up to 5 minutes; it is created automatically. Then ask an administrator to press **Sync now**. |
| Form shows old text after a reopen | Press ↻ on that row. |
| "Upload failed / file does not match its type" | Upload a real PDF, JPG or PNG under 15 MB. |
| "cross-site request refused" | Open the Forms page directly from the Zammad address, not from another site. |
| Cannot Accept | Only designated reviewers can; ask an administrator. |
