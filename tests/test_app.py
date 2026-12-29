import io
import os
import tempfile
import unittest

os.environ["DATA_DIR"] = tempfile.mkdtemp()

import app as tracker  # noqa: E402


def token(client):
    with client.session_transaction() as sess:
        return sess.get("csrf", "")


def signed_up(email):
    client = tracker.app.test_client()
    client.get("/signup")
    client.post("/signup", data={"email": email, "password": "secret1", "csrf": token(client)})
    return client


def add(client, item, amount="50", **extra):
    data = {"item": item, "amount": amount, "date": "2026-01-05", "category": "Food",
            "csrf": token(client)}
    data.update(extra)
    return client.post("/add", data=data)


class AppTests(unittest.TestCase):
    def test_login_is_required(self):
        response = tracker.app.test_client().get("/")
        self.assertIn("/login", response.headers["Location"])

    def test_accounts_are_separate(self):
        first, second = signed_up("a@x.com"), signed_up("b@x.com")
        add(first, "Samosa")
        self.assertIn(b"Samosa", first.get("/").data)
        self.assertNotIn(b"Samosa", second.get("/").data)

    def test_bad_amounts_are_rejected(self):
        client = signed_up("c@x.com")
        for amount in ("nan", "inf", "-5", "abc"):
            self.assertEqual(add(client, "Bad", amount).status_code, 400)

    def test_password_cannot_be_overwritten(self):
        signed_up("d@x.com")
        stranger = tracker.app.test_client()
        stranger.get("/signup")
        stranger.post("/signup", data={"email": "d@x.com", "password": "changed1",
                                       "csrf": token(stranger)})
        client = tracker.app.test_client()
        client.get("/login")
        client.post("/login", data={"email": "d@x.com", "password": "secret1",
                                    "csrf": token(client)})
        self.assertEqual(client.get("/").status_code, 200)

    def test_pages_and_buttons(self):
        client = signed_up("e@x.com")
        add(client, "Dosa")
        for url in ("/about", "/import?type=pdf", "/import?type=photo"):
            self.assertEqual(client.get(url).status_code, 200)
        home = client.get("/").data
        for text in (b"Import PDF", b"Import Photo", b"Log out", b"About"):
            self.assertIn(text, home)
        client.get("/logout")
        self.assertEqual(client.get("/").status_code, 302)

    def test_budget_and_nav_pages(self):
        client = signed_up("f@x.com")
        client.post("/budget", data={"budget": "1000", "csrf": token(client)})
        add(client, "Today")
        client.post("/add", data={"item": "Rent", "amount": "900", "category": "Home",
                                  "date": tracker.date.today().isoformat(),
                                  "csrf": token(client)})
        self.assertIn(b"Monthly budget", client.get("/").data)
        self.assertIn(b"Careful", client.get("/alerts").data)
        self.assertIn(b"Rent", client.get("/search?q=ren").data)
        for url in ("/bills", "/account", "/recurring"):
            self.assertEqual(client.get(url).status_code, 200)
        self.assertEqual(client.post("/budget", data={"budget": "nan",
                                                      "csrf": token(client)}).status_code, 400)

    def test_form_without_token_is_rejected(self):
        client = signed_up("g@x.com")
        response = client.post("/add", data={"item": "No token", "amount": "10",
                                             "date": "2026-01-05", "category": "Food"})
        self.assertEqual(response.status_code, 400)

    def test_income_is_separate_from_spent(self):
        client = signed_up("h@x.com")
        add(client, "Salary", "5000", kind="income", date=tracker.date.today().isoformat())
        add(client, "Tea", "20", kind="expense", date=tracker.date.today().isoformat())
        page = client.get("/").data
        self.assertIn(b"Salary", page)
        self.assertIn(b"Received", page)
        self.assertIn(b"5,000.00", page)

    def test_custom_category_and_settings(self):
        client = signed_up("i@x.com")
        client.post("/categories", data={"name": "Pets", "csrf": token(client)})
        add(client, "Dog food", "300", category="Pets")
        page = client.get("/").data
        self.assertIn(b"Pets", page)
        client.post("/account/settings", data={"currency": "$", "week_start": "6",
                                               "csrf": token(client)})
        self.assertIn(b"$300.00", client.get("/").data)

    def test_recurring_adds_due_entries(self):
        client = signed_up("j@x.com")
        client.post("/recurring", data={"item": "Rent", "amount": "700", "category": "Home",
                                        "freq": "monthly", "kind": "expense",
                                        "next": tracker.date.today().isoformat(),
                                        "csrf": token(client)})
        self.assertIn(b"Rent", client.get("/").data)
        self.assertNotIn(b"Rent", client.get("/alerts").data)

    def test_export_and_import_data(self):
        client = signed_up("k@x.com")
        add(client, "Coffee", "60")
        csv_text = client.get("/export/csv").data.decode()
        self.assertIn("Coffee", csv_text)
        backup = client.get("/export/json").data
        other = signed_up("l@x.com")
        other.post("/import-data", data={"file": (io.BytesIO(backup), "backup.json"),
                                         "csrf": token(other)},
                   content_type="multipart/form-data")
        self.assertIn(b"Coffee", other.get("/").data)

    def test_password_change_and_delete_account(self):
        client = signed_up("m@x.com")
        client.post("/account/password", data={"current": "secret1", "new": "secret2",
                                               "csrf": token(client)})
        check = tracker.app.test_client()
        check.get("/login")
        check.post("/login", data={"email": "m@x.com", "password": "secret2",
                                   "csrf": token(check)})
        self.assertEqual(check.get("/").status_code, 200)
        check.post("/account/delete", data={"password": "secret2", "csrf": token(check)})
        self.assertNotIn("m@x.com", tracker.load_users())


if __name__ == "__main__":
    unittest.main()
