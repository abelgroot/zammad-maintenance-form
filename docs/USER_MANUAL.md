# Staff user manual

For **support agents**, **reviewers** and **administrators** of the Maintenance Service Form system.
No technical knowledge needed. Schools have their own illustrated guide (*User guide for schools*);
section 9 summarises what they see.

Last updated: December 2026.

## 1. Sign in

There is no separate password for this tool. Sign in to Zammad first with your staff account, then
open the **Forms** page at `https://<your-zammad-address>/forms/` in the same browser.

| Message | Meaning |
|---------|---------|
| *Please log in to Zammad* | Sign in to Zammad, then reload the Forms page. |
| *Temporarily unavailable* | The page could not reach Zammad to check your login. Wait a minute and retry. |
| *Not authorized* | Your Zammad account is inactive or has no Agent role. Ask a Zammad administrator. |

Top right shows your name and your role (*Read only*, *Edit* or *Full access*).

## 2. The process

```
School opens a ticket ─► Agent fixes the problem, writes an internal note, closes the ticket
   ─► Form generated automatically (MSF-YYYY-NNNNN)
   ─► School (or agent) downloads, prints, SIGNS and STAMPS it, uploads a scan ─► Pending Review
   ─► Reviewer Accepts ─► Collected            (or Rejects with a reason ─► school uploads again)
   ─► Designated user hands the paper to the Ministry ─► Mark submitted ─► Submitted
```

## 3. Finding forms

### Simple and Advanced filters

The filter bar has two modes. Your browser remembers the last one you used.

- **Simple** (default): Document No., School Name, Completed Period.
- **Advanced** (click **Advanced ▾**): also Completed From / To, Created From / To, Collected, Support Giver and Ministry.
  Clicking **Simple ▴** clears these extra filters, so nothing hidden keeps narrowing the list.
  Choosing *Custom range* in Completed Period opens Advanced automatically.

| Filter | Mode | Use |
|--------|------|-----|
| Document No. | Simple | Full or partial number, e.g. `MSF-2026-00011` or `00011` |
| School Name | Simple | Part of the name |
| Completed Period | Simple | Today, This week (from Monday), This month, Last month, This year, or Custom range |
| Completed From / To | Advanced | Date range of support completion; leave one empty for an open-ended range. Dates entered backwards are swapped |
| Created From / To | Advanced | Date range of **ticket creation** (when the school opened the ticket), same rules as above |
| Collected | Advanced | Collected / Not collected |
| Support Giver | Advanced | One agent's forms (names on existing forms) |
| Ministry | Advanced | Submitted / Not submitted to the Ministry |

Press **Search** to apply, **Clear** to reset everything. The table shows at most the **100 newest**
matches; the count line says so when the limit is reached. Use filters or Excel export for more.

### The table

Columns: Document No., Ticket #, School, Region, Support Giver, **Created** (date and time the ticket was opened, local time), Completed, Actions, Collected, Ministry.

| Icon | Action | Who |
|------|--------|-----|
| 👁 | View the PDF in a pop-up | everyone |
| ⬇ | Download the PDF | the ticket's support giver and full-access staff |
| ✎ | Edit *Detail Issue* / *Method taken to resolve*, then **Save & Regenerate PDF** | the ticket's support giver and full-access staff |
| ↻ | Sync with Zammad (form out of date after a reopen / re-close) | editors of that form and reviewers |
| 🗑 | Delete a document (e.g. duplicate ticket) | named administrators only |

### Export to Excel

**Export to Excel** (above the table) downloads **every** form matching the current filters, not only
the 100 on screen. The *Documents* sheet has number, ticket, school, School ID, region, support giver,
ticket created (date and time), completion date, status, Ministry submission (date and who), reopened flag, issue and resolution text. The
*Filters* sheet records the export time and the filters used. Exports are logged in the audit log.

**Export scans** (reviewers) is different: tick rows, then download their signed scans as one ZIP.

## 4. Support agents

- You can see all forms. You can edit and download only the forms of tickets **you own** in Zammad.
- The form text comes from the ticket:
  - *Detail Issue* = the school's **first message**.
  - *Method taken to resolve* = your **last internal note**. Write it before closing: short, factual; Amharic works.
- Wrong wording? Click ✎, correct it and **Save & Regenerate PDF**. Changes are logged.
- You may **upload the signed scan** for a school on your own tickets (e.g. the school gave you the paper).
- **Reopened** tickets: the form goes back to *Not collected*, the old scan is archived (never deleted) and
  your text edits are dropped. Fix the problem, close the ticket again, and the form is rebuilt. A new signature is needed.
- The form doesn't appear within 5 minutes after closing? Press ↻ on the row if it exists, or ask an administrator for **Sync now**.

## 5. Reviewers

Reviewers are full-access staff and anyone granted *Can mark collected* in the Access panel.

1. Filter **Collected = Not collected**; rows showing **Pending Review** have a scan waiting.
2. Click 👁 next to *Pending Review* to inspect the scan: right form, signature, stamp, readable.
3. **Accept** → the form becomes **Collected**. **Undo** reverses it.
4. **Reject** → type a short reason (max 500 characters). The scan is archived; the school sees the reason
   in red and uploads a corrected copy.

Accept needs an uploaded scan. If the paper arrived another way (by hand or post), the ticket's support
giver uploads a scan or photo of it first. If something fails, an error message explains why
(for example *already accepted*).

## 6. Ministry hand-in (designated users only)

After a form is **Collected**, the signed paper copy goes to the Ministry office. The **Ministry** column
records this. All staff can see it; schools cannot. Only the users named by the administrator
(currently two) can change it.

1. List what still has to go: **Advanced** → **Collected = Collected**, **Ministry = Not submitted** → Search.
   Use **Export to Excel** for a handover list to print.
2. After handing the papers in, click **Mark submitted** on each form. The column shows
   **Submitted DD-MM-YYYY**; hover over it to see who recorded it.
3. **Undo** removes a mark set by mistake.

*Mark submitted* only appears on Collected forms. A ticket reopen does **not** clear the mark, because the
paper was physically handed in. Every change is in the audit log.

## 7. Administrators

Full-access staff see buttons in the header:

- **Manage Access**: give agents *Read only*, *Edit* (default) or *Full access*, and the
  *Can mark collected* (reviewer) permission. Bootstrap administrators are locked.
- **Audit Log**: who did what and when, filterable by person, document and action
  (edits, uploads, accept/reject, Ministry marks, exports, deletes, syncs).
- **Sync Status**: last webhook from Zammad, last 5-minute safety check, recent events, **Check Zammad now**.
- **Number Register** (named users only): Excel of every document number ever issued, including deleted ones.

Delete, Number Register and Ministry permissions are set on the server by the system administrator, not in the page.

## 8. Roles at a glance

| | Read only | Edit (default) | Full access | Reviewer flag | Ministry users |
|---|---|---|---|---|---|
| See all forms | ✓ | ✓ | ✓ | | |
| Edit text / download PDF | | own tickets | all | | |
| Upload signed scan | | own tickets | own tickets | | |
| Accept / Reject / Export scans | | | ✓ | ✓ | |
| Export to Excel | ✓ | ✓ | ✓ | | |
| Mark submitted to Ministry | | | | | ✓ |
| Admin panels | | | ✓ | | |

## 9. What schools see

Schools sign in with their own Zammad account and see **only their own school's forms**. They can view,
download, upload and re-upload signed scans (while *Pending Review*), see rejection reasons, use the
Simple/Advanced filters and Export to Excel. They cannot edit text, accept, or see the Ministry column.
Their statuses: *Not collected* → *Pending Review* → *Collected* (or *Rejected*, then upload again).

## 10. Everyday recipes

| I want to… | Do this |
|------------|---------|
| See this month's work | Completed Period = **This month** |
| One agent's forms for last month, as Excel | Advanced → Completed Period **Last month**, Support Giver → **Export to Excel** |
| Scans waiting for review | Advanced → Collected = **Not collected**, look for *Pending Review* |
| Papers to take to the Ministry | Advanced → Collected = **Collected**, Ministry = **Not submitted** |
| Find a form from its ticket | Look up the Document No. in the ticket, or filter by school and period |
| A form for a duplicate ticket | Ask an administrator to delete it (the number is never reused) |

## 11. Troubleshooting

| Problem | What to do |
|---------|------------|
| No form after closing a ticket | Wait 5 minutes (automatic check). Then ↻ or ask an administrator for **Sync now** / **Check Zammad now**. |
| Form shows old text after a reopen | Press ↻ on that row, after the ticket is closed again. |
| No ✎ or ⬇ on a row | You are not the ticket's owner in Zammad. Ask the owner or a full-access user. |
| Older forms missing | Only 100 rows are shown; use the date filters or Export to Excel. |
| "File content does not match its type" | Upload a real PDF, JPG or PNG under 15 MB. |
| No **Accept** button | No scan uploaded yet, or you are not a reviewer. |
| No **Mark submitted** | The form is not Collected yet, or you are not a designated Ministry user. |
| "Cross-site request refused" | Open the Forms page directly from the Zammad address bar, not via another site. |
