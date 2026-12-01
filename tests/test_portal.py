"""Focused tests for authentication and the main role boundaries."""

import os
import runpy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import check_password_hash, generate_password_hash

import app as portal_module
from app import create_app


class PortalTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "test.sqlite3")
        with patch.dict(os.environ, {"INITIAL_ADMIN_PASSWORD": "temporary-test-password"}):
            self.app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "test-secret-key",
                    "DATABASE": self.database_path,
                }
            )
        self.client = self.app.test_client()
        self.connection = sqlite3.connect(self.database_path)
        self.connection.row_factory = sqlite3.Row
        self.farmer_id = self.add_user("farmer-one", "farmer")
        self.other_farmer_id = self.add_user("farmer-two", "farmer")
        self.lab_id = self.add_user("lab-one", "lab")
        self.admin_id = self.connection.execute(
            "SELECT id FROM users WHERE role = 'admin'"
        ).fetchone()[0]
        self.connection.commit()

    def tearDown(self):
        self.connection.close()
        self.temp_dir.cleanup()

    def add_user(self, username, role):
        cursor = self.connection.execute(
            "INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, ?)",
            (username, f"{username}@example.test", generate_password_hash("test-password-123"), role),
        )
        return cursor.lastrowid

    def login_as(self, user_id, client=None):
        target = client or self.client
        with target.session_transaction() as state:
            state["user_id"] = user_id
            state["csrf_token"] = "test-csrf-token"

    def add_request(self, farmer_id):
        cursor = self.connection.execute(
            """INSERT INTO soil_requests
               (farmer_id, farm_name, location, land_area, crop_to_grow)
               VALUES (?, 'North Field', 'Example district', 2.5, 'Maize')""",
            (farmer_id,),
        )
        self.connection.commit()
        return cursor.lastrowid

    def post_data(self, **values):
        return {"csrf_token": "test-csrf-token", **values}

    def test_database_initialization_and_farmer_registration(self):
        response = self.client.get("/register")
        with self.client.session_transaction() as state:
            csrf_token = state["csrf_token"]
        response = self.client.post(
            "/register",
            data={
                "csrf_token": csrf_token,
                "username": "new-farmer",
                "email": "new@example.test",
                "password": "long-enough-password",
            },
        )
        self.assertEqual(response.status_code, 302)
        users = self.connection.execute("SELECT role FROM users WHERE username = 'new-farmer'").fetchone()
        self.assertEqual(users["role"], "farmer")
        password_hash = self.connection.execute(
            "SELECT password_hash FROM users WHERE username = 'new-farmer'"
        ).fetchone()[0]
        self.assertNotEqual(password_hash, "long-enough-password")
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0], 1
        )
        with self.client.session_transaction() as state:
            csrf_token = state["csrf_token"]
        login_response = self.client.post(
            "/login",
            data={
                "csrf_token": csrf_token,
                "username": "new-farmer",
                "password": "long-enough-password",
            },
        )
        self.assertEqual(login_response.status_code, 302)
        with self.client.session_transaction() as state:
            self.assertIn("user_id", state)

    def test_database_environment_override_uses_host_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = os.path.join(temp_dir, "host.sqlite3")
            with patch.dict(
                os.environ,
                {
                    "DATABASE": database_path,
                    "INITIAL_ADMIN_PASSWORD": "temporary-host-test-password",
                },
            ):
                host_app = create_app({"TESTING": True, "SECRET_KEY": "temporary-test-key"})
            self.assertEqual(host_app.config["DATABASE"], database_path)
            self.assertTrue(os.path.isfile(database_path))

    def test_pythonanywhere_wsgi_uses_private_configured_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            secret_path = Path(temp_dir) / "secret_key"
            secret_path.write_text("temporary-wsgi-test-secret", encoding="utf-8")
            database_path = str(Path(temp_dir) / "host.sqlite3")
            project_path = Path(__file__).resolve().parents[1]
            environment = {
                "FIELDNOTE_PROJECT_DIR": str(project_path),
                "FIELDNOTE_SECRET_KEY_FILE": str(secret_path),
                "FIELDNOTE_DATABASE": database_path,
                "INITIAL_ADMIN_PASSWORD": "temporary-host-test-password",
            }
            with patch.dict(os.environ, environment):
                wsgi = runpy.run_path(str(project_path / "pythonanywhere_wsgi.py"))

            deployed_app = wsgi["application"]
            self.assertEqual(deployed_app.config["DATABASE"], database_path)
            self.assertEqual(deployed_app.secret_key, "temporary-wsgi-test-secret")
            self.assertTrue(deployed_app.config["SESSION_COOKIE_SECURE"])
            self.assertTrue(os.path.isfile(database_path))

    def test_farmer_cannot_open_another_farmers_report(self):
        request_id = self.add_request(self.other_farmer_id)
        self.connection.execute(
            """INSERT INTO reports
               (request_id, tested_by, ph, nitrogen, phosphorus, potassium,
                organic_carbon, electrical_conductivity, crop_recommendation,
                fertilizer_recommendation, published)
               VALUES (?, ?, 6.5, 10, 4, 8, 1.2, 0.4, 'Lab-approved crop note',
                       'Lab-approved fertilizer note', 1)""",
            (request_id, self.lab_id),
        )
        self.connection.commit()
        self.login_as(self.farmer_id)

        response = self.client.get(f"/farmer/requests/{request_id}/report")

        self.assertEqual(response.status_code, 404)

    def test_lab_can_publish_a_report_and_farmer_can_view_it(self):
        request_id = self.add_request(self.farmer_id)
        self.login_as(self.lab_id)
        response = self.client.post(
            f"/lab/requests/{request_id}",
            data=self.post_data(
                action="publish_report", ph="6.4", nitrogen="12", phosphorus="5",
                potassium="7", organic_carbon="1.1", electrical_conductivity="0.3",
                crop_recommendation="Laboratory-approved crop guidance.",
                fertilizer_recommendation="Laboratory-approved fertilizer guidance.",
            ),
        )
        self.assertEqual(response.status_code, 302)
        saved = self.connection.execute(
            "SELECT published FROM reports WHERE request_id = ?", (request_id,)
        ).fetchone()
        self.assertEqual(saved["published"], 1)

        farmer_client = self.app.test_client()
        self.login_as(self.farmer_id, farmer_client)
        report_response = farmer_client.get(f"/farmer/requests/{request_id}/report")
        self.assertEqual(report_response.status_code, 200)
        self.assertIn(b"Laboratory-approved fertilizer guidance.", report_response.data)

    def test_farmer_cannot_open_laboratory_workspace(self):
        self.login_as(self.farmer_id)
        response = self.client.get("/lab")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/admin").status_code, 403)

    def test_role_login_pages_redirect_to_their_own_dashboards(self):
        cases = (
            ("/login/farmer", "farmer-one", "test-password-123", "/farmer"),
            ("/login/lab", "lab-one", "test-password-123", "/lab"),
            ("/login/admin", "admin", "temporary-test-password", "/admin"),
        )
        for login_path, username, password, dashboard_path in cases:
            with self.subTest(role=login_path):
                client = self.app.test_client()
                page = client.get(login_path)
                self.assertEqual(page.status_code, 200)
                self.assertIn(b'name="username"', page.data)
                self.assertIn(b'name="password"', page.data)
                with client.session_transaction() as state:
                    csrf_token = state["csrf_token"]
                response = client.post(
                    login_path,
                    data={
                        "csrf_token": csrf_token,
                        "username": username,
                        "password": password,
                    },
                )
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Location"], dashboard_path)

    def test_homepage_exposes_all_role_logins_and_farmer_registration(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        for expected_link in (
            b"Farmer Login", b"Laboratory Staff Login", b"Admin Login",
            b"/login/farmer", b"/login/lab", b"/login/admin", b"/register",
        ):
            with self.subTest(link=expected_link):
                self.assertIn(expected_link, response.data)

    def test_role_login_rejects_accounts_from_other_roles(self):
        client = self.app.test_client()
        client.get("/login/lab")
        with client.session_transaction() as state:
            csrf_token = state["csrf_token"]
        response = client.post(
            "/login/lab",
            data={
                "csrf_token": csrf_token,
                "username": "farmer-one",
                "password": "test-password-123",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"cannot sign in through this role", response.data)
        with client.session_transaction() as state:
            self.assertNotIn("user_id", state)

    def test_admin_password_reset_preserves_farmer_and_request_records(self):
        self.add_request(self.farmer_id)
        before_counts = (
            self.connection.execute("SELECT COUNT(*) FROM users WHERE role = 'farmer'").fetchone()[0],
            self.connection.execute("SELECT COUNT(*) FROM soil_requests").fetchone()[0],
        )
        new_password = "replacement-admin-password"
        with patch.object(portal_module, "getpass", side_effect=[new_password, new_password]):
            result = self.app.test_cli_runner().invoke(
                args=["reset-admin-password", "--username", "admin"]
            )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertNotIn(new_password, result.output)
        admin_hash = self.connection.execute(
            "SELECT password_hash FROM users WHERE id = ?", (self.admin_id,)
        ).fetchone()[0]
        self.assertTrue(check_password_hash(admin_hash, new_password))
        after_counts = (
            self.connection.execute("SELECT COUNT(*) FROM users WHERE role = 'farmer'").fetchone()[0],
            self.connection.execute("SELECT COUNT(*) FROM soil_requests").fetchone()[0],
        )
        self.assertEqual(after_counts, before_counts)

    def test_role_dashboards_and_forms_render(self):
        request_id = self.add_request(self.farmer_id)

        self.login_as(self.farmer_id)
        self.assertEqual(self.client.get("/farmer").status_code, 200)
        self.assertEqual(self.client.get("/farmer/requests/new").status_code, 200)

        self.login_as(self.lab_id)
        self.assertEqual(self.client.get("/lab").status_code, 200)
        self.assertEqual(self.client.get(f"/lab/requests/{request_id}").status_code, 200)

        self.login_as(self.admin_id)
        self.assertEqual(self.client.get("/admin").status_code, 200)

    def test_post_without_csrf_token_is_rejected(self):
        self.login_as(self.farmer_id)
        response = self.client.post("/farmer/requests/new", data={"farm_name": "No token"})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
