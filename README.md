# MovieVault

MovieVault is a Flask and PostgreSQL movie manager. It supports title search,
movie creation, editing, confirmed deletion, bulk genre updates, and a movie
review summary report. Updates check for stale records, and bulk changes use
a transaction so they succeed or roll back together.

## Project layout

| Location | Purpose |
| --- | --- |
| `backendconnection/` | Flask routes, validation, and PostgreSQL queries |
| `templates/` | Working application pages and `brand.css` |
| `sql/` | SQL used by the movie review report |
| `tests/` | Unit tests and optional server/browser verification scripts |
| `html/`, `css/` | Separate MovieVault design prototype |
| [SETUP.MD](SETUP.MD) | Local setup and existing King's server workflow |
| [Resources/](Resources/README.md) | Coursework, lesson notes, proposal, and milestone evidence |

The Flask application uses `templates/`. The pages in `html/` are static
prototypes with placeholder content; review submission, forum filters, and blog
actions are not connected to the database. Open [html/index.html](html/index.html)
to browse the prototype.

## Run the application

Use Python 3.10 or newer. From the repository root in Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Follow [SETUP.MD](SETUP.MD) to configure PostgreSQL and `DATABASE_DSN`, then run:

```powershell
.\.venv\Scripts\python.exe -B backendconnection/app.py
```

Open <http://127.0.0.1:5001/>. On macOS/Linux, use `python3` to create the
environment and `.venv/bin/python` for subsequent commands. For the existing
King's installation and SSH tunnel, use section 10 of [SETUP.MD](SETUP.MD).

The application expects the `cs256_m05_movievault.movies` table. The report
also requires `cs256_m05_movievault.reviews`; the local setup guide only
reconstructs the movies table. Movie IDs are entered manually. The repository
does not include a complete database export or migration history.

`PROJECT_SECRET_KEY` can override the local development session key. Keep
credentials outside version control. The current app is intended for local or
SSH-tunneled use: application sign-in, permissions, and CSRF protection have
not been implemented.

## Verify changes

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

The unit tests mock database access and need no PostgreSQL connection. The
`verify_*.py` scripts are separate integration checks requiring the King's
environment; the browser script also requires Playwright and Chrome. See the
[resource index](Resources/README.md) for their setup instructions and saved
evidence. Run integration checks only in the environment described by those guides.
