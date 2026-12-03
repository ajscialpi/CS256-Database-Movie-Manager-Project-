# Movie request workflow — implementation and presentation guide

Implemented on the existing `ViewSwitch` branch using the existing King's sample
database, `antonioscialpi`, schema `cs256_m05_movievault`. No branch switch,
database migration to another database, commit, or push was performed.

## What changed

- Movies now renders a searchable database-backed table with Movie Title, Genre,
  Release Year, Director, and Content Rating in that order. It lists the entire
  matching catalog; the existing admin search retains its 25-record limit.
- Forum now submits the five required movie fields for review. Green success
  feedback appears only after a successful database save; errors keep valid inputs.
- Admin navigation includes Requests, with a pending count on the queue page.
  Pending requests appear oldest first and support Edit, Approve, and a two-step
  Decline confirmation. Saved edits remain Pending.
- Approval inserts the movie and records Approved/reviewed_at in one transaction.
  Declined requests remain in the database and never enter the catalog.
- Existing CRUD, bulk genre updates, reports, and stale-movie checks remain.

## Database changes and compatibility

The actual database was inspected before implementation: movies and reviews were
the only tables in the sample schema. Movies uses a manually assigned integer
primary key, unrestricted text columns, required synopsis, and a year constraint
of 1888–2100. Existing genres were Action, Comedy, Drama, and Mystery, all included
in the application's existing supported genre list.

`sql/movie_requests.sql` was **executed successfully on the existing sample
database on December 2, 2026**. It adds:

- `movie_requests`: identity request ID; five movie fields; Pending/Approved/Declined
  status; submission/review timestamps; integer revision for stale-form checks.
- Required fields, text lengths, allowed genre/rating/status checks, year bounds,
  and a consistency check between status and review timestamp.
- A partial unique index preventing multiple Pending requests for the same
  case-insensitive, trimmed title and release year; an index for queue ordering.

No existing tables or records were changed by the migration. **You do not need
to run another database command for this King's database.** If applying the same
change to a separately configured copy, first inspect the connection and schema:

```bash
psql "$DATABASE_DSN" -X -c 'SELECT current_database(), current_user;'
psql "$DATABASE_DSN" -X -c '\d cs256_m05_movievault.movies'
psql "$DATABASE_DSN" -X -c '\d cs256_m05_movievault.movie_requests'
# Only after confirming the intended sample database:
psql "$DATABASE_DSN" -X -v ON_ERROR_STOP=1 -f sql/movie_requests.sql
```

Approval locks the movies table while allocating `MAX(movie_id) + 1`, preserving
the existing manual-ID model and protecting against concurrent inserts. Queue
writers also serialize on a short database lock. This is appropriate for the
small presentation dataset; a large deployment would need a different allocation
and locking strategy. A default synopsis explains that it came from a community
request; administrators can later edit it using the existing movie editor.

## Upload and run the completed app

The normal running King's application was **not replaced**. The new code was
uploaded only to a temporary test directory with your approval. Upload the final
checkout using the existing workflow before presenting.

Stop the normal Flask process with Ctrl+C. From local PowerShell at the repository
root, upload these files to the existing deployment:

```powershell
scp .\backendconnection\app.py .\backendconnection\validation.py .\backendconnection\repository_postgres.py antonioscialpi@cs256.kings.edu:~/cs256-project/
scp .\templates\*.html .\templates\brand.css antonioscialpi@cs256.kings.edu:~/cs256-project/templates/
scp -r .\html .\css .\js .\sql antonioscialpi@cs256.kings.edu:~/cs256-project/
```

On King's, configure the administrator key without putting it in shell history:

```bash
cd ~/cs256-project
export DATABASE_DSN="dbname=$(whoami)"
read -rsp 'Choose your administrator access key: ' MOVIEVAULT_ADMIN_KEY; echo
export MOVIEVAULT_ADMIN_KEY
export PROJECT_SECRET_KEY="$(.venv-kings/bin/python -c 'import secrets; print(secrets.token_hex(32))')"
PYTHONDONTWRITEBYTECODE=1 .venv-kings/bin/python -m flask --app app:app --no-debug run --host 127.0.0.1 --port 5108 --no-debugger --no-reload
```

Keep the existing browser tunnel open, or start it in a second local terminal:

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:55100:127.0.0.1:5108 antonioscialpi@cs256.kings.edu
```

Start at **http://127.0.0.1:55100/html/index.html**. Use Flask through the tunnel,
not VS Code Live Server. The static movie/forum files now provide launch links
instead of showing misleading placeholder records.

For an already configured local database, set `DATABASE_DSN` as before and set
`MOVIEVAULT_ADMIN_KEY` in the launching process, then run
`.\.venv\Scripts\python.exe -B backendconnection/app.py` and use port 5001.
No new Python dependencies are required.

## Presentation walkthrough

1. Open the user site in one browser profile or private window. Open the admin
   site in a separate profile/window to demonstrate the access boundary.
2. On Movies, search an existing title and point out the five database fields.
3. On Forum, attempt an empty title or decimal year to show validation. The
   browser number input rejects letters; the backend also rejects `Hello`.
4. Submit a unique title/year with a supported genre, director, and rating.
   Show the green confirmation and cleared form. Refresh to show no resubmission.
5. Search Movies for that title: it is absent while Pending.
6. In the admin window, click Admin, enter your chosen key, and select Requests.
7. Edit the request, save, and point out that it remains Pending.
8. Approve it. Show the confirmation and its removal from the queue.
9. Refresh the user's Movies page and search the title: the movie is now present.
10. Submit another unique request, choose Decline, then Confirm Decline. Show
    that it leaves the queue without entering the catalog.
11. Sign Out and attempt to access Requests again: administrator access is required.

Use fresh titles for later demonstrations; an existing movie or a Pending request
with the same title/year is deliberately rejected. Declined requests may be
resubmitted. Approved and declined history is retained in PostgreSQL; this phase
does not add a history page.

## Validation and access

Server and browser validation enforce required/trimmed values, title <=150,
director <=100, supported genres/ratings, and whole years from 1888 through the
current calendar year plus one. The sample database's existing 2100 upper bound
remains unchanged. Punctuation, apostrophes, accents, and numbers are supported.
SQL values are parameterized; Jinja escapes displayed values. Missing/invalid
CSRF tokens are rejected, and every state-changing operation uses POST. Successful
mutations redirect with HTTP 303. Request revisions prevent stale edits and
double approvals, including competing tabs. Database failures produce generic
messages without connection details.

There was no previous account or role system. A small shared administrator-key
gate now establishes a signed server-verified session for **all** admin routes;
it does not create user accounts or passwords in the database. With no
`MOVIEVAULT_ADMIN_KEY`, administrator access stays disabled. Use a strong private
key. Sign Out ends access; switching to User alone does not sign out. Cookies
are HttpOnly and SameSite=Lax. A random process secret is generated if
`PROJECT_SECRET_KEY` is omitted; restarting then invalidates sessions/forms.

This remains a local/SSH-tunneled class project, without individual admin identity,
login rate limiting, public user accounts, or named submitter/reviewer audit fields.
Blog and Submit Review remain their earlier prototypes and are outside this change.

## Executed verification

- **68 local tests passed**: prior CRUD, reports, bulk operations, navigation and
  stale-movie tests plus request validation, session authorization, CSRF,
  redirects, duplicate errors, escaping, edits, decisions, and transaction errors.
- **Real PostgreSQL tests passed** against isolated copies of the sample tables:
  submit → edit → approve → public catalog; decline and retention; invalid input;
  duplicate submissions/catalog entries; stale decisions; forced rollback after
  movie insertion; two simultaneous approvals; two simultaneous submissions.
- **Headless Chrome checks passed** through an SSH tunnel to the isolated test
  app: user/admin flow, field feedback, exact column order, green feedback, cleared
  form, refresh, edit, approve, confirmed decline, and 390px public/admin layouts.
  No JavaScript errors were observed. Screenshots are in `state/requests-*.png`.
- Snapshots confirmed original sample table contents were unchanged. The test
  schemas were removed after verification.

Run local tests:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

`tests/verify_requests_postgres.py` requires the configured sample database and
permission to create a disposable schema. `--serve` keeps its isolated test app
on port 5114 for `tests/verify_requests_browser.py`, accessed through a loopback
SSH tunnel on port 55114. That browser script uses a **test-only** key and must
never target the normal deployment. Ctrl+C ends the test app and cleans its schema.
Older milestone verification scripts remain historical evidence and assume the
previous unauthenticated routes; use the new checks for this workflow.

Still manual: upload/restart the normal deployment, set your private admin key,
and rehearse with your actual presentation browser. The tested temporary copy
does not automatically update the normal server.

## Files and routes

Created:

- `sql/movie_requests.sql`
- `css/workflow.css`, `js/requests.js`
- `templates/catalog.html`, `request_form.html`, `requests.html`, `admin_login.html`,
  `workflow_error.html`, `_public_header.html`, `_messages.html`
- `tests/client_helpers.py`, `test_movie_requests.py`, `verify_requests_postgres.py`,
  `verify_requests_browser.py`
- This guide and browser evidence under `state/`.

Modified:

- `backendconnection/app.py`, `repository_postgres.py`, `validation.py`
- `html/index.html`, `movie.html`, `forum.html`
- `templates/_admin_header.html`, `brand.css`, `index.html`, `add_movie.html`,
  `edit_movie.html`, `delete_movie.html`
- Existing `tests/test_*.py` files for authenticated clients and dynamic navigation.
- `README.md`, `SETUP.MD` to explain access and the current workflow.

New/updated endpoints:

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/html/movie.html` | Dynamic public catalog and title search |
| GET, POST | `/html/forum.html` | Request form and submission |
| GET, POST | `/admin/login` | Administrator-key gate |
| POST | `/admin/logout` | End administrator session |
| GET | `/admin/requests` | Pending queue |
| GET, POST | `/admin/requests/<id>/edit` | Correct a pending request |
| POST | `/admin/requests/<id>/approve` | Atomic approval and catalog insertion |
| POST | `/admin/requests/<id>/decline` | Confirmed decline with retained history |

Repository functions: `catalog_movies`, `pending_requests`, `get_request`,
`submit_movie_request`, `review_movie_request`. Shared request validation is
`validate_movie_request`; app hooks enforce admin sessions and CSRF.
