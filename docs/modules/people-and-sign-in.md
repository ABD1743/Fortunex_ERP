# People and sign-in

Every employee is in the database, and everyone who uses the ERP has a login of their own: a Microsoft account where the company's Entra ID is set up, or their employee ID with a password. Both lead to the same user, roles and data scope; nothing after the sign-in differs.

## Start the real ERP on this PC

The demo (`scripts\local-demo.ps1`) lets anyone choose an invented person. The real ERP is separate: its own database (the one named in `backend\.env`), its own ports and real logins. Both can run together.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\local-erp.ps1
```

Open http://localhost:5180. `-PrepareOnly` only brings the database up to date. Logs: `backend\var\localerp\logs`. **Only this PC reaches it.** Colleagues can sign in from their own computers once the ERP runs on a server with HTTPS: passwords must not cross the office network unencrypted.

Back up the database before it holds work you cannot repeat: `pg_dump -Fc -f fortunex.dump fortunex`. Documents are in `backend\var\localerp\documents`.

## Enter the people

Two Excel lists: HR's employee database, and the list of ERP users with their roles. In `backend`:

```powershell
.venv\Scripts\python manage.py import_people --settings config.settings.localerp --employees "<employee database>.xlsx" --users "<user list>.xlsx" --companies FX,HL,RG,IG,DTL --default FX
```

It shows what it would do. `--apply` saves, all or nothing. Repeating it is safe and is how changes of HR's list come in.

| In the lists | In the ERP |
|---|---|
| Every row with name and employee ID | An employee (`hr.employee`): ID, name, position, department, section, status, join date, work e-mail, manager |
| An e-mail only this person has | A login: employee ID or e-mail |
| An e-mail several people share, or none | An employee without a login. `--also 200123,200456` gives one anyway, by employee ID only |
| The user list: title | A role, for example `MERCHANDISER` → Merchant (`ROLE_OF_TITLE` in `modules/hr/domain/people.py`) |
| The section, for roles that work in a team | Membership of the team, if the section names one |
| In the user list but not in HR's | A login by e-mail, without an employee record. If HR only has another e-mail for this person, `--same name@company.com=200123` ties both together; repeat it at later imports |

- Date of birth, identity papers, private contacts, addresses and pay are not read.
- Without a role a person can sign in and sees no business data.
- The import never takes away a login, role, team or company, and does not disable who is missing in the file: it names them.
- A changed e-mail reaches the login. An address that passes to a colleague does not: that login and its rights stay with the first person, and the import reports it.
- Two roles that may not be held together are refused and reported, as everywhere.

## First passwords

```powershell
.venv\Scripts\python manage.py issue_passwords --settings config.settings.localerp --file var\first-passwords.csv
```

It makes one for everybody who has none, into a new file. `--login 200123` makes a new one for one person. Hand each person theirs, then delete the file: the passwords are stored nowhere else. A first password opens nothing; it only lets the person choose their own, once, within 14 days.

In the ERP the System Administrator does the same under **Administration → Employees → New password**: it is shown once, the old password stops working, the person is signed out everywhere and gets a notification that names the administrator. Nobody can do it for themselves. HR and Management see the register without that button.

## When somebody leaves

```powershell
.venv\Scripts\python manage.py set_login 200123 --disable --settings config.settings.localerp
```

They are signed out and cannot come back, with Microsoft either. Their work, roles and history stay; `--enable` lets them in again.

## How it is kept safe

| Risk | What is done |
|---|---|
| Stolen database | Passwords are stored as salted hashes (Django's PBKDF2), session tokens as SHA-256 |
| Guessing | 5 wrong tries lock the login for 15 minutes; a limit per address; the same answer for an unknown ID, a wrong password and a locked login |
| Weak passwords | At least 12 characters; not common, not only digits, not like the person's name, ID or e-mail; not the old one |
| A session left open | Ends after 2 hours without use, after 12 hours at the latest, when the tab closes, at sign-out, with a new password and when the login is disabled |
| An administrator takes over a login | The person is notified, the old password no longer works, and the audit trail names the administrator |
| Unclear who did what | `SIGNED_IN`, `SIGN_IN_REFUSED`, `SIGN_IN_LOCKED`, `PASSWORD_CHANGED`, `FIRST_PASSWORD_ISSUED` in the audit trail, never with a password |

Settings (`backend/.env`): `PASSWORD_SIGN_IN` (off unless set; the local ERP turns it on), `FIRST_PASSWORD_DAYS`, `SIGN_IN_IDLE_MINUTES`, `SIGN_IN_MAX_HOURS`, `API_SIGN_IN_RATE`. The web app needs `VITE_PASSWORD_SIGN_IN=true` to show the form.

Microsoft sign-in needs an app registration by the company's Azure administrator. A user is then recognised by their work e-mail at the first Microsoft sign-in. Microsoft's own second factor is the stronger protection: prefer it for everybody with a mailbox, and keep passwords for people without one.

## Database

| Table | Holds |
|---|---|
| `hr.employee` | The register; one per employee ID and group; row-level security by group; no deletes |
| `adm.user` | The login: `sign_in_name` (employee ID) and/or `email`; at least one is required |
| `adm.sign_in_credential` | First or own password, wrong tries, lock, expiry |
| `adm.sign_in_session` | Open sessions (hash of the token) |

## API

| | |
|---|---|
| `POST /api/v1/auth/sign-in` | `login`, `password` → `access_token`, `expires_at`; `403 password_change_required` with a first password |
| `POST /api/v1/auth/change-password` | `login`, `password`, `new_password` → a new session; ends the others |
| `POST /api/v1/auth/sign-out` | Ends this session |
| `GET /api/v1/hr/employees` | `search`, `department`, `login`; permission `hr.view_employees` |
| `GET /api/v1/hr/departments` | For the filter |
| `POST /api/v1/hr/employees/{id}/first-password` | Permission `hr.issue_passwords` |

Tests: `backend/tests/integration/test_people_and_sign_in.py`, `backend/tests/unit/test_people_lists.py`, `frontend/web/src/app/signin/SignIn.test.tsx`, `frontend/web/src/modules/hr/EmployeesPage.test.tsx`.
