# The audit record of security events

Quill keeps a record of who signed in, who failed to, and who changed how
an account is signed in to. It answers "who signed in, who changed this
account, and when?" after the request logs have gone, which is what NHS
buyers, the Digital Technology Assessment Criteria (DTAC) and the Data
Security and Protection Toolkit (DSPT) ask.

It is not [the audit ledger](../conventions/audit-ledger.md), which
records which source files a person has read.

It was written from `backend/app/security_events.py`, `SecurityEvent` in
`backend/app/models.py`, the routes in `backend/app/main.py`,
`backend/app/users/totp.py`, `backend/app/retention.py`,
`backend/app/security_events_router.py` and
`frontend/src/pages/admin/security-events/AdminSecurityEventsPage.tsx`.

## What a row holds

One row in the `security_event` table for each event:

- **`action`** - what was done or tried, such as `sign_in`.
- **`outcome`** - `success` or `refused`.
- **`reason`** - why it was refused, such as `wrong_password`. Empty when
  it was not refused.
- **`actor_user_id`** - who did it, once they had proved who they are.
  Empty for a failed sign-in, where nobody had, and for a lockout, which
  the application does by itself.
- **`subject_user_id`** - the account it was done to.
- **`request_id`** - the id of the request, as the server logs carry it.
- **`created_at`** - when.

**It holds no secret and no network address.** There is no column for a
password, a code, a token or the username somebody typed, because people
type passwords into the username box. The address a request came from is
in the server logs, which are kept for 30 days; `request_id` finds it
there.

## What is recorded

- **Signing in** - `sign_in`, on success, and when refused for
  `unknown_username`, `wrong_password`, `account_closed`,
  `email_not_verified`, `wrong_code` or `two_factor_locked`. A sign-in
  that stops to ask for the two-factor code is not a failure and writes
  nothing.
- **A lockout** - `two_factor_lock`, when the third wrong code in a row
  locks an account's two-factor step.
- **Two-factor** - `two_factor_enable` and `two_factor_disable`, on
  success and when refused for a wrong code or a wrong password.
- **Passwords** - `password_change`, on success and when the current
  password was wrong, and `password_reset` when a reset link is used.
- **Email addresses** - `email_change`, when the link sent to the new
  address is followed, and when the current password was wrong on asking.

The lists of actions and reasons are `SecurityAction` and
`SecurityReason` in `models.py`. They are checked in code, so a new one
needs no migration.

## Writing a row

`security_events.py` is the only way a row is written.

- **`record_event`** adds a row and flushes. The request's own commit
  saves it, so a change and its row land together or not at all.
- **`record_refusal`** adds a row and commits at once. A route answers a
  refusal by raising, which rolls the request back, and the row would go
  with it. Call it only where the route has changed nothing yet.

A wrong two-factor code is the one refusal that uses `record_event`:
`record_totp_failure` commits straight after, so the row, the count of
wrong codes and any lockout are saved together.

## A row is only ever added

Nothing in the application changes or removes a row. Two listeners on
the model raise `AppendOnlyError` if the session tries to.

The one exception is the retention run, `apply-retention`, which deletes
rows two years after they were written. The privacy policy gives that
period in section 7.

A row outlives the account it names. When an account is emptied, its
rows stay, naming it by id alone.

## Who reads it

**Only an operator of Quill**: somebody whose platform role is
`superadmin`. The record spans every organisation and names accounts
that may belong to none, so administering a place is not enough.

- **The screen** is "Security events" in the admin section, at
  `/admin/security-events`, behind `<RequireOperator>`. Anybody else
  gets a 404.
- **The API** is `GET /api/security-events`, behind
  `DEP_REQUIRE_OPERATOR` on the whole router. It has no route that
  writes.
- **Filters**: action, outcome, part of a name, username or email
  address of either account an event names, and a first and last day.
  The days are whole days in UTC.
- **Pages**: newest first, 50 to a page, at most 100. The server pages
  the result, so the table is not sortable.
- **Names are read when the page loads**, from the account as it is
  now. An emptied account shows as "Deleted account" with its id.

Reading the record is not itself recorded yet. The server log says
which operator read it, and keeps that for 30 days.

## Not recorded yet

These are planned and not built:

- an account created, closed or opened again by an administrator
- a competency granted or removed, and a change to membership, practice
  or a position
- an operator's actions, reading this record among them
- a request refused for lack of a competency

The network address is left out on purpose, and so is anything about a
patient.
