import os
import tempfile
import unittest

os.environ["DATA_DIR"] = tempfile.mkdtemp()

import app as tracker  # noqa: E402


def signed_up(email):
    client = tracker.app.test_client()
    client.post("/signup", data={"email": email, "password": "secret1"})
    return client


def add(client, item, amount="50"):
    return client.post("/add", data={"item": item, "amount": amount,
                                     "date": "2026-01-05", "category": "Food"})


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
        tracker.app.test_client().post("/signup", data={"email": "d@x.com", "password": "changed1"})
        client = tracker.app.test_client()
        client.post("/login", data={"email": "d@x.com", "password": "secret1"})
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
        client.post("/budget", data={"budget": "1000"})
        add(client, "Today")
        client.post("/add", data={"item": "Rent", "amount": "900", "category": "Home",
                                  "date": tracker.date.today().isoformat()})
        self.assertIn(b"Monthly budget", client.get("/").data)
        self.assertIn(b"Careful", client.get("/alerts").data)
        self.assertIn(b"Rent", client.get("/search?q=ren").data)
        for url in ("/bills", "/account"):
            self.assertEqual(client.get(url).status_code, 200)
        self.assertEqual(client.post("/budget", data={"budget": "nan"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()

