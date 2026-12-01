"""Flask application for the Soil Testing and Report Access Portal."""

import hmac
import os
import secrets
import sqlite3
from getpass import getpass
from functools import wraps

import click
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from database import configure_database, get_db, init_db


SAMPLE_STATUSES = ("Submitted", "Received", "In Testing", "Completed")


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DATABASE=os.environ.get(
            "DATABASE", os.path.join(app.instance_path, "soil_portal.sqlite3")
        ),
    )
    if test_config:
        app.config.update(test_config)

    configure_database(app)
    with app.app_context():
        init_db(app)

    @app.before_request
    def load_user_and_check_csrf():
        """Refresh the logged-in user from the database for every request."""
        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            g.user = get_db().execute(
                "SELECT id, username, email, role, is_active FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if g.user is None or not g.user["is_active"]:
                session.clear()
                g.user = None

        if request.method == "POST":
            sent_token = request.form.get("csrf_token", "")
            saved_token = session.get("csrf_token", "")
            if not saved_token or not hmac.compare_digest(sent_token, saved_token):
                abort(400, description="The form expired. Reload the page and try again.")

    @app.context_processor
    def template_values():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return {"current_user": g.get("user"), "csrf_token": session["csrf_token"]}

    def role_required(*allowed_roles):
        def decorator(view):
            @wraps(view)
            def wrapped(*args, **kwargs):
                if g.user is None:
                    flash("Please sign in to continue.", "warning")
                    return redirect(url_for("login", next=request.path))
                if g.user["role"] not in allowed_roles:
                    abort(403)
                return view(*args, **kwargs)

            return wrapped

        return decorator

    def valid_text(value, label, maximum=160):
        cleaned = (value or "").strip()
        if not cleaned or len(cleaned) > maximum:
            raise ValueError(f"{label} is required and must be under {maximum} characters.")
        return cleaned

    def positive_number(value, label, *, allow_zero=False, maximum=None):
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{label} must be a number.") from None
        if number < 0 or (number == 0 and not allow_zero):
            raise ValueError(f"{label} must be greater than zero.")
        if maximum is not None and number > maximum:
            raise ValueError(f"{label} cannot be greater than {maximum}.")
        return number

    def dashboard_for(user):
        return {
            "farmer": "farmer_dashboard",
            "lab": "lab_dashboard",
            "admin": "admin_dashboard",
        }[user["role"]]

    @app.get("/")
    def home():
        return render_template("home.html")

    @app.route("/register", methods=("GET", "POST"))
    def register():
        if g.user:
            return redirect(url_for(dashboard_for(g.user)))
        if request.method == "POST":
            try:
                username = valid_text(request.form.get("username"), "Username", 40)
                email = valid_text(request.form.get("email"), "Email", 254).lower()
                password = request.form.get("password", "")
                if "@" not in email or len(password) < 10:
                    raise ValueError("Enter a valid email and a password of at least 10 characters.")
                get_db().execute(
                    "INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, 'farmer')",
                    (username, email, generate_password_hash(password)),
                )
                get_db().commit()
            except ValueError as error:
                flash(str(error), "error")
            except sqlite3.IntegrityError:
                flash("That username or email is already registered.", "error")
            else:
                flash("Registration complete. Please sign in.", "success")
                return redirect(url_for("login"))
        return render_template("register.html")

    def login_for_role(expected_role=None):
        role_labels = {
            "farmer": "Farmer Login",
            "lab": "Laboratory Staff Login",
            "admin": "Admin Login",
        }
        if g.user:
            if expected_role and g.user["role"] != expected_role:
                flash("You are already signed in with a different account.", "warning")
            return redirect(url_for(dashboard_for(g.user)))
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password", "")
            user = get_db().execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            password_matches = (
                user is not None
                and user["is_active"]
                and check_password_hash(user["password_hash"], password)
            )
            if password_matches and expected_role and user["role"] != expected_role:
                flash("This account cannot sign in through this role's login page.", "error")
            elif password_matches:
                session.clear()
                session["user_id"] = user["id"]
                session["csrf_token"] = secrets.token_urlsafe(32)
                return redirect(url_for(dashboard_for(user)))
            else:
                flash("Username or password is incorrect, or the account is inactive.", "error")

        login_endpoint = {
            "farmer": "farmer_login",
            "lab": "lab_login",
            "admin": "admin_login",
        }.get(expected_role, "login")
        return render_template(
            "login.html",
            expected_role=expected_role,
            login_label=role_labels.get(expected_role, "Account Login"),
            login_endpoint=login_endpoint,
            registration_enabled=expected_role in (None, "farmer"),
        )

    @app.route("/login", methods=("GET", "POST"))
    def login():
        return login_for_role()

    @app.route("/login/farmer", methods=("GET", "POST"))
    def farmer_login():
        return login_for_role("farmer")

    @app.route("/login/lab", methods=("GET", "POST"))
    def lab_login():
        return login_for_role("lab")

    @app.route("/login/admin", methods=("GET", "POST"))
    def admin_login():
        return login_for_role("admin")

    @app.post("/logout")
    @role_required("farmer", "lab", "admin")
    def logout():
        session.clear()
        flash("You have signed out.", "success")
        return redirect(url_for("home"))

    @app.get("/dashboard")
    @role_required("farmer", "lab", "admin")
    def dashboard():
        return redirect(url_for(dashboard_for(g.user)))

    @app.get("/farmer")
    @role_required("farmer")
    def farmer_dashboard():
        requests_list = get_db().execute(
            """SELECT sr.*, r.id AS report_id, r.published
               FROM soil_requests sr LEFT JOIN reports r ON r.request_id = sr.id
               WHERE sr.farmer_id = ? ORDER BY sr.created_at DESC""",
            (g.user["id"],),
        ).fetchall()
        return render_template("farmer_dashboard.html", requests=requests_list)

    @app.route("/farmer/requests/new", methods=("GET", "POST"))
    @role_required("farmer")
    def new_request():
        if request.method == "POST":
            try:
                farm_name = valid_text(request.form.get("farm_name"), "Farm name")
                location = valid_text(request.form.get("location"), "Location", 240)
                land_area = positive_number(request.form.get("land_area"), "Land area")
                crop_to_grow = valid_text(request.form.get("crop_to_grow"), "Planned crop")
                notes = (request.form.get("notes") or "").strip()[:1000]
                get_db().execute(
                    """INSERT INTO soil_requests
                       (farmer_id, farm_name, location, land_area, crop_to_grow, notes)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (g.user["id"], farm_name, location, land_area, crop_to_grow, notes),
                )
                get_db().commit()
            except ValueError as error:
                flash(str(error), "error")
            else:
                flash("Soil testing request submitted.", "success")
                return redirect(url_for("farmer_dashboard"))
        return render_template("request_form.html")

    @app.get("/farmer/requests/<int:request_id>/report")
    @role_required("farmer")
    def farmer_report(request_id):
        report = get_db().execute(
            """SELECT r.*, sr.farm_name, sr.location, sr.crop_to_grow,
                      sr.land_area, sr.created_at AS request_date
               FROM reports r JOIN soil_requests sr ON sr.id = r.request_id
               WHERE r.request_id = ? AND sr.farmer_id = ? AND r.published = 1""",
            (request_id, g.user["id"]),
        ).fetchone()
        if report is None:
            abort(404)
        return render_template("report.html", report=report)

    @app.get("/lab")
    @role_required("lab")
    def lab_dashboard():
        request_rows = get_db().execute(
            """SELECT sr.*, u.username AS farmer_name, r.published
               FROM soil_requests sr JOIN users u ON u.id = sr.farmer_id
               LEFT JOIN reports r ON r.request_id = sr.id
               ORDER BY CASE sr.status WHEN 'Submitted' THEN 0 WHEN 'Received' THEN 1
                         WHEN 'In Testing' THEN 2 ELSE 3 END, sr.created_at"""
        ).fetchall()
        return render_template("lab_dashboard.html", requests=request_rows)

    @app.route("/lab/requests/<int:request_id>", methods=("GET", "POST"))
    @role_required("lab")
    def lab_request(request_id):
        db = get_db()
        sample = db.execute(
            """SELECT sr.*, u.username AS farmer_name, u.email AS farmer_email
               FROM soil_requests sr JOIN users u ON u.id = sr.farmer_id
               WHERE sr.id = ?""",
            (request_id,),
        ).fetchone()
        if sample is None:
            abort(404)
        report = db.execute("SELECT * FROM reports WHERE request_id = ?", (request_id,)).fetchone()

        if request.method == "POST":
            action = request.form.get("action")
            try:
                if action == "status":
                    status = request.form.get("status")
                    if status not in SAMPLE_STATUSES:
                        raise ValueError("Choose a valid sample status.")
                    db.execute(
                        "UPDATE soil_requests SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (status, request_id),
                    )
                    db.commit()
                    flash("Sample status updated.", "success")
                elif action in ("save_report", "publish_report"):
                    values = {
                        "ph": positive_number(request.form.get("ph"), "pH", allow_zero=True, maximum=14),
                        "nitrogen": positive_number(request.form.get("nitrogen"), "Nitrogen", allow_zero=True),
                        "phosphorus": positive_number(request.form.get("phosphorus"), "Phosphorus", allow_zero=True),
                        "potassium": positive_number(request.form.get("potassium"), "Potassium", allow_zero=True),
                        "organic_carbon": positive_number(request.form.get("organic_carbon"), "Organic carbon", allow_zero=True),
                        "electrical_conductivity": positive_number(request.form.get("electrical_conductivity"), "Electrical conductivity", allow_zero=True),
                    }
                    crop_recommendation = valid_text(
                        request.form.get("crop_recommendation"), "Lab-approved crop recommendation", 3000
                    )
                    fertilizer_recommendation = valid_text(
                        request.form.get("fertilizer_recommendation"), "Lab-approved fertilizer recommendation", 3000
                    )
                    publish = int(action == "publish_report")
                    db.execute(
                        """INSERT INTO reports
                           (request_id, tested_by, ph, nitrogen, phosphorus, potassium,
                            organic_carbon, electrical_conductivity, crop_recommendation,
                            fertilizer_recommendation, published, published_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                               CASE WHEN ? = 1 THEN CURRENT_TIMESTAMP ELSE NULL END)
                           ON CONFLICT(request_id) DO UPDATE SET
                               tested_by = excluded.tested_by, ph = excluded.ph,
                               nitrogen = excluded.nitrogen, phosphorus = excluded.phosphorus,
                               potassium = excluded.potassium, organic_carbon = excluded.organic_carbon,
                               electrical_conductivity = excluded.electrical_conductivity,
                               crop_recommendation = excluded.crop_recommendation,
                               fertilizer_recommendation = excluded.fertilizer_recommendation,
                               published = excluded.published,
                               published_at = CASE WHEN excluded.published = 1
                                   THEN COALESCE(reports.published_at, CURRENT_TIMESTAMP) ELSE NULL END,
                               updated_at = CURRENT_TIMESTAMP""",
                        (
                            request_id, g.user["id"], values["ph"], values["nitrogen"],
                            values["phosphorus"], values["potassium"], values["organic_carbon"],
                            values["electrical_conductivity"], crop_recommendation,
                            fertilizer_recommendation, publish, publish,
                        ),
                    )
                    if publish:
                        db.execute(
                            "UPDATE soil_requests SET status = 'Completed', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                            (request_id,),
                        )
                    db.commit()
                    flash("Report published to the farmer." if publish else "Report draft saved.", "success")
                else:
                    raise ValueError("Unknown action.")
            except ValueError as error:
                flash(str(error), "error")
            return redirect(url_for("lab_request", request_id=request_id))

        return render_template(
            "lab_request.html", sample=sample, report=report, statuses=SAMPLE_STATUSES
        )

    @app.get("/admin")
    @role_required("admin")
    def admin_dashboard():
        db = get_db()
        stats = {
            "farmers": db.execute("SELECT COUNT(*) FROM users WHERE role = 'farmer'").fetchone()[0],
            "lab_staff": db.execute("SELECT COUNT(*) FROM users WHERE role = 'lab'").fetchone()[0],
            "requests": db.execute("SELECT COUNT(*) FROM soil_requests").fetchone()[0],
            "published_reports": db.execute("SELECT COUNT(*) FROM reports WHERE published = 1").fetchone()[0],
        }
        users = db.execute(
            "SELECT id, username, email, role, is_active, created_at FROM users WHERE role != 'admin' ORDER BY role, username"
        ).fetchall()
        requests_list = db.execute(
            """SELECT sr.*, u.username AS farmer_name, r.published
               FROM soil_requests sr JOIN users u ON u.id = sr.farmer_id
               LEFT JOIN reports r ON r.request_id = sr.id ORDER BY sr.created_at DESC"""
        ).fetchall()
        return render_template(
            "admin_dashboard.html", stats=stats, users=users,
            requests=requests_list, statuses=SAMPLE_STATUSES,
        )

    @app.post("/admin/lab-staff")
    @role_required("admin")
    def create_lab_staff():
        try:
            username = valid_text(request.form.get("username"), "Username", 40)
            email = valid_text(request.form.get("email"), "Email", 254).lower()
            password = request.form.get("password", "")
            if "@" not in email or len(password) < 12:
                raise ValueError("Enter a valid email and a password of at least 12 characters.")
            get_db().execute(
                "INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, 'lab')",
                (username, email, generate_password_hash(password)),
            )
            get_db().commit()
        except ValueError as error:
            flash(str(error), "error")
        except sqlite3.IntegrityError:
            flash("That username or email is already in use.", "error")
        else:
            flash("Laboratory staff account created.", "success")
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/users/<int:user_id>/toggle")
    @role_required("admin")
    def toggle_user(user_id):
        db = get_db()
        user = db.execute("SELECT id, role, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None or user["role"] not in ("farmer", "lab"):
            abort(404)
        db.execute("UPDATE users SET is_active = ? WHERE id = ?", (0 if user["is_active"] else 1, user_id))
        db.commit()
        flash("Account access updated.", "success")
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/requests/<int:request_id>/status")
    @role_required("admin")
    def admin_update_status(request_id):
        status = request.form.get("status")
        if status not in SAMPLE_STATUSES:
            abort(400)
        cursor = get_db().execute(
            "UPDATE soil_requests SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, request_id),
        )
        get_db().commit()
        if cursor.rowcount == 0:
            abort(404)
        flash("Request status updated.", "success")
        return redirect(url_for("admin_dashboard"))

    @app.cli.command("reset-admin-password")
    @click.option("--username", prompt=True, default="admin")
    def reset_admin_password(username):
        """Set a new admin password using hidden terminal input."""
        new_password = getpass("New admin password (minimum 12 characters): ")
        confirmation = getpass("Confirm new admin password: ")
        if len(new_password) < 12:
            raise click.ClickException("Password must contain at least 12 characters.")
        if not hmac.compare_digest(new_password, confirmation):
            raise click.ClickException("Passwords did not match; no changes were made.")

        connection = sqlite3.connect(app.config["DATABASE"])
        try:
            cursor = connection.execute(
                "UPDATE users SET password_hash = ? WHERE username = ? AND role = 'admin'",
                (generate_password_hash(new_password), username),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                raise click.ClickException("No admin account has that username; no changes were made.")
            connection.commit()
        finally:
            connection.close()
        click.echo("Admin password updated. The password was not displayed or stored in plaintext.")

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
