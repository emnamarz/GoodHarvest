# GoodHarvest — local functional MVP

## Windows / VS Code
1. Extract the ZIP. Open the GoodHarvest folder in VS Code.
2. Install Python 3.11+ if necessary. Open Terminal (PowerShell).
3. Run:
```
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.server:app --host 127.0.0.1 --port 8000
```
4. Visit http://127.0.0.1:8000. Keep the terminal open. No Node or Figma account required. Stop with Ctrl+C.

## Demo accounts (local fictional data only)
All use `DemoPass123!`:
- admin@demo.tn
- donor@demo.tn
- beneficiary@demo.tn
Register additional donors/beneficiaries through the UI. Donors must be approved by admin. Demo lots use relative times at initial database creation; after expiration, publish new lots. To reset demo data, stop server and delete goodharvest.db (permanently deletes data).

## Files
- frontend/index.html, style.css, app.js, harvest.svg: responsive frontend.
- backend/server.py: FastAPI endpoints, SQLite database, account/donation/notification operations, 30-second scheduler.
- backup.py: consistent SQLite database snapshot. Run `py backup.py` (or venv Python). To restore: stop server, preserve current database, copy a selected backup to goodharvest.db, restart. Schedule daily with Windows Task Scheduler if desired.

## Scope and limitations
This is a local MVP, NOT the final distributed architecture in the design presentation. Python/FastAPI and SQLite were chosen for easy local execution; production requires separate API Gateway, Account Service, Donation Service and Notification Manager artifacts, PostgreSQL/PostGIS schemas, two Tunisia-hosted application servers, primary/standby DB, TLS, external email, backup automation and a standalone scheduler. The single-process scheduler only runs while server is running. No production security or legal compliance claim. Demo credentials must never be deployed. Set DEMO=0 to disable initial demo seeding (requires separate secure administrator provisioning, not included).

Implemented core paths: register/login/logout, donor validation/rejection/resubmission, lot draft/publication/edit/removal, filters, transactional reservations, cancellation, pickup code, no-show warning, suspension/reactivation, history, reports, ratings, in-app notifications, basic statistics, audit and backup. Server serializes reservation transactions with SQLite BEGIN IMMEDIATE and a partial unique index. Session inactivity and failed-login lock are included. UI is English only; French/Arabic RTL, actual email/password reset, admin cancellation UI, full KPI statistics, formal privacy/deletion workflows, production infrastructure and load/accessibility testing remain incomplete. Search time filtering is client-side. Pickup code is eight hexadecimal characters rather than the illustrative four digits. Reminder uses explicit two-hour rule, before the one-hour cancellation cutoff. No production readiness guarantee.

## Quick demo
Sign in as admin to approve a newly registered donor. Sign in as donor and publish a lot with future slot and cutoff. Sign in as beneficiary in a separate private browser window, find and reserve the lot, view the code. As donor enter the code during the slot. Verify history and ratings. For a fast collection demo choose a slot starting a minute or two in the future. To test cancellation choose a slot more than one hour away. Do not change system time for real records.

## Expanded showcase (v2)
All accounts below use `DemoPass123!`. These are fictional local demonstration accounts only.
- Administrator: admin@demo.tn
- Donors: donor@demo.tn, salma@demo.tn, nour@demo.tn, karim@demo.tn, zaytouna@demo.tn (validated); yasmin@demo.tn, hana@demo.tn (pending); jasmin@demo.tn (rejected).
- Beneficiaries: beneficiary@demo.tn, amal@demo.tn, sara@demo.tn, youssef@demo.tn, solidarity@demo.tn (active); rim@demo.tn (suspended).
The showcase is seeded once per database, including existing databases on upgrade. Fresh database: 15 accounts, 28 lots, 10 reservations, 2 reports. Available lots have real time-relative cutoffs and will expire normally. For a fresh demonstration later, stop the server, rename goodharvest.db to preserve it, and restart (new demo database). Never reset a real production database. The Admin console is available after signing in as Administrator. DEMO=0 disables seeding on a fresh database; do not deploy a seeded database publicly.

## V4 final demonstration update
New reservations use four-digit globally unique codes; legacy reservations retain their existing codes. Five incorrect collection attempts lock the code. Administrator overview now calculates the five specification indicators. Rating, report and collection use dialogs. Cancellation is disabled after the deadline. Homepage photograph reused from the supplied project. Language selector translates common interface labels and switches Arabic to RTL; full translation of all messages, categories and pages is not complete.
Password recovery is implemented using a hashed single-use token valid for one hour. Configure SMTP_HOST, SMTP_PORT (default 587), SMTP_FROM, SMTP_USER, SMTP_PASSWORD and PUBLIC_URL before starting the server to enable real reset email. Without configuration it explicitly reports email unavailable. Other notifications remain in-app. Account deletion requests are still handled manually; production privacy and infrastructure requirements remain unverified. The earlier limitations section describes V2; this section supersedes it where applicable.
