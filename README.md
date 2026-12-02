# MovieVault

MovieVault is a Flask and PostgreSQL movie manager. It supports title search,
movie creation, editing, confirmed deletion, bulk genre updates, and a movie
review summary report. Updates check for stale records, and bulk changes use
a transaction so they succeed or roll back together.

## Start MovieVault on King's server

Use these steps for your existing setup. Flask and the database run on King's
server. You need **two terminals** open on your computer.

### 1. Terminal 1: connect to King's

In VS Code, choose **Terminal > New Terminal**. Copy and paste this command,
then press **Enter**:

```powershell
ssh antonioscialpi@cs256.kings.edu
```

Enter your SSH password if asked. Nothing appears while you type the password;
that is normal. Wait until you are logged in before continuing.

### 2. Terminal 1: start Flask

In that **same terminal, now connected to King's**, paste this entire block
and press **Enter**:

```bash
cd ~/cs256-project
export DATABASE_DSN="dbname=$(whoami)"
PYTHONDONTWRITEBYTECODE=1 .venv-kings/bin/python -m flask --app app:app --no-debug run --host 127.0.0.1 --port 5108 --no-debugger --no-reload
```

Wait for `Running on http://127.0.0.1:5108`. **Leave this terminal running.**

### 3. Terminal 2: open the connection for your browser

Choose **Terminal > New Terminal** again. This must be a **new PowerShell
terminal on your computer**. Copy and paste:

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:55100:127.0.0.1:5108 antonioscialpi@cs256.kings.edu
```

Enter your SSH password if asked. This terminal may show no output after
connecting; that is normal. **Leave it running too.**

### 4. Open MovieVault

Click this link or paste it into your browser:

**<http://127.0.0.1:55100/>**

This opens the admin side. Click the red **User** button at the top left to
open the client site. Click **Admin** on any client page to return.
You can also open the client site directly at
**<http://127.0.0.1:55100/html/index.html>**.

Keep both terminals open while using the website. When finished, press
**Ctrl+C in each terminal**. In Terminal 1, type `exit` to disconnect from King's.

If Flask or the tunnel says its port is already in use, reuse the matching
terminal you already have running, or stop that earlier session with **Ctrl+C**
before trying again.

These steps start the copy already on King's. To upload changes you made in
VS Code, follow section 10 of [SETUP.MD](SETUP.MD).

## Project layout

| Location | Purpose |
| --- | --- |
| `backendconnection/` | Flask routes, validation, and PostgreSQL queries |
| `templates/` | Working application pages and `brand.css` |
| `sql/` | SQL used by the movie review report |
| `tests/` | Unit tests and optional server/browser verification scripts |
| `html/`, `css/`, `js/` | MovieVault client prototype and navigation |
| [SETUP.MD](SETUP.MD) | Local setup and existing King's server workflow |
| [Resources/](Resources/README.md) | Coursework, lesson notes, proposal, and milestone evidence |

The Flask application uses `templates/`. The pages in `html/` are static
prototypes with placeholder content; review submission, forum filters, and blog
actions are not connected to the database. Flask also serves these pages at
`/html/index.html`, so both sides share the same server and port.

When you preview the client with VS Code Live Server or open an HTML file
directly, **Admin** opens **http://127.0.0.1:55100/**. Start Flask and the SSH
tunnel using the steps above first. When the client is served by Flask,
the button automatically uses that Flask connection instead. **User** returns
to the client copy uploaded to King's, so upload your latest files to see them.

## Optional: run entirely on your own computer

For the existing King's setup, use the steps at the top of this README.
The commands below require a separate local PostgreSQL setup.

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
environment and `.venv/bin/python` for subsequent commands.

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
