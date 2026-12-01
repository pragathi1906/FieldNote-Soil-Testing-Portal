# Soil Testing and Report Access Portal

A beginner-friendly web portal built with HTML5, CSS3, JavaScript, Python Flask, and SQLite. Farmers submit and track soil testing requests. Laboratory staff enter measurements and laboratory-approved recommendations. Administrators manage accounts and monitor activity.

## Features

- Farmer self-registration, sign-in, request submission, status tracking, and printable published reports.
- Laboratory queue, sample status updates, soil result entry, report drafts, and report publishing.
- Admin overview, user access management, laboratory account creation, and request status monitoring.
- SQLite database and schema are initialized automatically on first run.
- Passwords are stored as Werkzeug password hashes. Sessions are signed and use HttpOnly and SameSite=Lax cookies.
- All form submissions use a session-bound CSRF token; server-side validation is applied to user input.
- Farmers can only access reports attached to their own requests. Unpublished reports are not visible to farmers.
- Crop and fertilizer guidance is never calculated by the application. Laboratory staff enter and publish the approved guidance.

## Run in VS Code (Windows PowerShell)

1. Open this folder in VS Code.
2. Open **Terminal > New Terminal** and create a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use ` .\.venv\Scripts\python.exe ` in place of `python` for the commands below.

3. Install Flask:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Start the portal:

   ```powershell
   python app.py
   ```

5. Open <http://127.0.0.1:5000> in your browser.

On the first launch, the app creates the `instance` folder and SQLite database. It creates the first administrator account without printing or displaying its password. Set `INITIAL_ADMIN_PASSWORD` before the first launch, or use the password recovery command below to set one securely. After signing in, use the admin dashboard to create laboratory staff accounts. Farmers can register from the sign-in page.

To choose the first admin credentials before the database is initialized, set these PowerShell environment variables before starting the app:

```powershell
$env:INITIAL_ADMIN_USERNAME = "portal-admin"
$env:INITIAL_ADMIN_PASSWORD = "use-a-unique-password-of-at-least-12-characters"
$env:INITIAL_ADMIN_EMAIL = "admin@example.org"
python app.py
```

The initial admin is created only when the database has no administrator. Use a password of at least 12 characters. Changing these variables later does not change an existing password. For deployment, set a long random `SECRET_KEY`, serve behind HTTPS, and set `SESSION_COOKIE_SECURE=true` in the hosting environment. Do not use Flask debug mode on a public server.

## Admin password recovery

If the admin password is lost, stop the development server and run this command from the project folder with the virtual environment active:

```powershell
flask --app app reset-admin-password --username admin
```

The command asks for the new password twice using hidden terminal input, enforces a 12-character minimum, and updates only that admin's password hash. It does not print or store the plaintext password and does not delete or modify farmer accounts, requests, reports, or other records. Restart the server with `python app.py` after the command completes.

The role-specific login pages are `/login/farmer`, `/login/lab`, and `/login/admin`. Each route checks the account's stored role before creating a session; a farmer cannot use a staff or admin login page to enter another dashboard. The legacy `/login` route remains available for compatibility.

## Deploy to PythonAnywhere

The deployment archive is `soil_testing_deploy.zip`. It contains the Flask source, templates, static assets, requirements, tests, and `pythonanywhere_wsgi.py`. It deliberately excludes `instance/`, SQLite files, secret keys, virtual environments, and caches. Keep your local `instance/soil_portal.sqlite3` separate; the hosted site initializes a new database in your PythonAnywhere home directory.

1. In the PythonAnywhere **Files** tab, upload `soil_testing_deploy.zip` and extract it to `/home/fieldnoteportal/soil_testing_portal/`.
2. In a PythonAnywhere Bash console, create a Python 3.11 virtual environment and install the requirements:

   ```bash
   mkvirtualenv --python=/usr/bin/python3.11 soil-portal
   workon soil-portal
   cd /home/fieldnoteportal/soil_testing_portal
   pip install -r requirements.txt
   ```

   If you already created the virtual environment in the Web tab, activate that environment instead of creating another one.

3. Create a private signing-key file outside the project. This command stores a random key with owner-only permissions and does not print it:

   ```bash
   mkdir -p /home/fieldnoteportal/.config/fieldnoteportal
   mkdir -p /home/fieldnoteportal/.local/share/fieldnoteportal
   python -c 'import pathlib,secrets; p=pathlib.Path("/home/fieldnoteportal/.config/fieldnoteportal/secret_key"); p.write_text(secrets.token_hex(32)); p.chmod(0o600)'
   ```

4. On the PythonAnywhere **Web** tab, create a manual Flask app using the same Python version. Set the source code and working directory to `/home/fieldnoteportal/soil_testing_portal`, and select the `soil-portal` virtual environment. Open the WSGI configuration file shown there and replace its contents with `pythonanywhere_wsgi.py`. The provided configuration points SQLite to `/home/fieldnoteportal/.local/share/fieldnoteportal/soil_portal.sqlite3`, reads the signing key from the private file, and enables HTTPS-only session cookies. If you extract the project elsewhere, update `PROJECT_DIR` in the WSGI file.

5. Before reloading the site, initialize the hosted database and set the first admin password with hidden terminal input. Run this from the Bash console; it uses only the hosted database path and does not access the local Windows database:

   ```bash
   cd /home/fieldnoteportal/soil_testing_portal
   workon soil-portal
   export DATABASE=/home/fieldnoteportal/.local/share/fieldnoteportal/soil_portal.sqlite3
   export SECRET_KEY="$(cat /home/fieldnoteportal/.config/fieldnoteportal/secret_key)"
   flask --app app reset-admin-password --username admin
   ```

   The command initializes the schema if needed, creates a random-hash admin on a new database if one does not yet exist, then prompts twice without echoing the password and stores only its password hash. It does not print or save the password in the archive. Keep the entered password in your password manager.

6. Click **Reload** in the PythonAnywhere Web tab and visit your hosted site. Sign in at `/login/admin`; after sign-in, create laboratory staff accounts from the admin dashboard. Farmers can register through `/register`.

For deployment validation, run `python -m unittest discover -s tests -v` from the virtual environment. The tests use temporary databases and do not read or modify the hosted or local database.

## Test

With the virtual environment active and dependencies installed, run:

```powershell
python -m unittest discover -s tests -v
```

The tests use temporary SQLite databases and do not modify the portal's normal database.

## Project layout

```text
soil_testing/
├── app.py                 Flask routes, authentication, and access controls
├── database.py            SQLite schema, setup, and connection helpers
├── requirements.txt       Python dependencies
├── instance/              Auto-created database and local signing key (ignored by Git)
├── static/
│   ├── app.js             Small browser-side form helpers
│   └── styles.css         Responsive portal styling
├── templates/             Jinja HTML pages
└── tests/
    └── test_portal.py     Authentication and access-control tests
```

Land area and laboratory nutrient values are stored with the value entered by the user or laboratory. The portal does not infer a unit or convert measurements; the laboratory should interpret and label results according to its own testing method.
