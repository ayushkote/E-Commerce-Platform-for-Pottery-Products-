import os
from contextlib import closing
import gc
from html.parser import HTMLParser
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from app import create_app
from app.data import GODS, GALLERY, PRODUCTS


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ImageSourceParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self.sources.extend(value for name, value in attrs if name == "src")


class StoreWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "workflow.sqlite3"
        self.saved_environment = {
            key: os.environ.get(key)
            for key in (
                "PRATHMESH_ENV",
                "PRATHMESH_SECRET_KEY",
                "PRATHMESH_DATABASE",
                "PRATHMESH_ADMIN_EMAIL",
                "PRATHMESH_ADMIN_PASSWORD",
            )
        }
        os.environ["PRATHMESH_ENV"] = "development"
        os.environ["PRATHMESH_SECRET_KEY"] = "test-only-secret-key"
        os.environ["PRATHMESH_DATABASE"] = str(self.database)
        os.environ.pop("PRATHMESH_ADMIN_EMAIL", None)
        os.environ.pop("PRATHMESH_ADMIN_PASSWORD", None)
        self.app = create_app()
        self.app.config.update(TESTING=True)
        self.client = self.app.test_client()

    def tearDown(self):
        for key, value in self.saved_environment.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        gc.collect()
        self.temp_dir.cleanup()

    def csrf(self, client=None):
        with (client or self.client).session_transaction() as session:
            return session["csrf_token"]

    def post(self, url, data, client=None):
        client = client or self.client
        return client.post(url, data={"csrf_token": self.csrf(client), **data})

    def register_and_login(self, username, email, client=None):
        client = client or self.client
        response = client.post(
            "/register",
            data={
                "name": "Test Client",
                "email": email,
                "username": username,
                "password": "ClientPassword123!",
            },
        )
        self.assertEqual(response.status_code, 302)
        response = client.post(
            "/login",
            data={"login": username, "password": "ClientPassword123!"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/dashboard", response.location)

    def admin_login_and_rotate(self, client=None):
        client = client or self.client
        response = client.post(
            "/admin/login",
            data={"email": "admin@prathmeshaarts.com", "password": "Admin@123"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/change-password", response.location)
        self.assertEqual(client.get("/admin").status_code, 302)
        response = self.post(
            "/admin/change-password",
            {
                "current_password": "Admin@123",
                "password": "BetterDevelopmentPassword123!",
                "confirm_password": "BetterDevelopmentPassword123!",
            },
            client,
        )
        self.assertEqual(response.status_code, 302)
        return client

    def test_existing_database_migrates_without_losing_records(self):
        existing = PROJECT_ROOT / "instance" / "prathmesh.sqlite3"
        if not existing.exists():
            self.skipTest("The supplied project database is not present.")
        copied_db = Path(self.temp_dir.name) / "existing-copy.sqlite3"
        shutil.copy2(existing, copied_db)
        os.environ["PRATHMESH_DATABASE"] = str(copied_db)

        create_app()
        with closing(sqlite3.connect(copied_db)) as db, db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users WHERE role = 'client'").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM client_requests").fetchone()[0], 1)
            self.assertIn("username", {row[1] for row in db.execute("PRAGMA table_info(users)")})
            self.assertIn("category_id", {row[1] for row in db.execute("PRAGMA table_info(products)")})
            self.assertEqual(
                db.execute("SELECT status FROM client_requests LIMIT 1").fetchone()[0],
                "pending",
            )
            self.assertTrue(
                db.execute("SELECT image FROM products WHERE id = 1").fetchone()[0].startswith("/static/images/")
            )

    def test_accounts_store_orders_requirements_and_images(self):
        self.register_and_login("shopper_1", "shopper@example.test")
        self.assertIn(b"shopper_1", self.client.get("/dashboard").data)

        response = self.post("/logout", {})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

        admin_client = self.app.test_client()
        self.admin_login_and_rotate(admin_client)
        self.assertEqual(admin_client.get("/admin").status_code, 200)
        response = self.post(
            "/admin/categories",
            {"name": "Test Pottery"},
            admin_client,
        )
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(self.database)) as db, db:
            category_id = db.execute(
                "SELECT id FROM categories WHERE name = 'Test Pottery'"
            ).fetchone()[0]
        response = self.post(
            f"/admin/categories/{category_id}/update",
            {"name": "Test Ceramics"},
            admin_client,
        )
        self.assertEqual(response.status_code, 302)
        response = self.post(
            "/admin/content",
            {"tagline": "Test tagline", "description": "A test studio description."},
            admin_client,
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"Test tagline", admin_client.get("/").data)

        response = self.post(
            "/admin/products",
            {
                "name": "Workflow Test Planter",
                "category": "Test Ceramics",
                "price": "10.50",
                "stock": "20",
                "tag": "test",
                "image": "/static/images/succulent-planter.jpg",
                "description": "A test product for a complete purchase workflow.",
            },
            admin_client,
        )
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(self.database)) as db, db:
            product_id = db.execute(
                "SELECT id FROM products WHERE name = 'Workflow Test Planter'"
            ).fetchone()[0]

        response = self.post(
            f"/admin/products/{product_id}/update",
            {
                "name": "Workflow Test Planter",
                "category": "Test Ceramics",
                "price": "12.75",
                "stock": "20",
                "tag": "updated",
                "image": "/static/images/succulent-planter.jpg",
                "description": "Updated description used by the purchase test.",
            },
            admin_client,
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get("/collection?q=Workflow&category=Test%20Ceramics")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Workflow Test Planter", response.data)

        self.register_and_login("buyer_1", "buyer@example.test")
        response = self.post(f"/cart/add/{product_id}", {"quantity": "2"})
        self.assertEqual(response.status_code, 302)
        response = self.post(f"/cart/update/{product_id}", {"quantity": "3"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"3", self.client.get("/cart").data)
        response = self.post(f"/cart/update/{product_id}", {"quantity": "0"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"cart is empty", self.client.get("/cart").data.lower())

        self.post(f"/cart/add/{product_id}", {"quantity": "2"})
        response = self.post(
            "/checkout",
            {
                "name": "Test Recipient",
                "phone": "1234567890",
                "address": "123 Test Street",
                "payment_method": "cash_on_delivery",
            },
        )
        self.assertEqual(response.status_code, 302)
        order_id = int(response.location.rsplit("/", 1)[1])
        order_page = self.client.get(response.location)
        self.assertIn(b"Due On Delivery", order_page.data)
        with closing(sqlite3.connect(self.database)) as db, db:
            stock = db.execute("SELECT stock FROM products WHERE id = ?", (product_id,)).fetchone()[0]
            self.assertEqual(stock, 18)
            payment = db.execute(
                "SELECT amount_cents, method, status, transaction_ref FROM payments WHERE order_id = ?",
                (order_id,),
            ).fetchone()
            self.assertEqual(payment[:3], (2550, "cash_on_delivery", "due_on_delivery"))
            self.assertTrue(payment[3].startswith("PA-"))
            self.assertEqual(
                db.execute("SELECT quantity FROM order_items WHERE order_id = ?", (order_id,)).fetchone()[0],
                2,
            )
            cod_payment_id = db.execute(
                "SELECT id FROM payments WHERE order_id = ?",
                (order_id,),
            ).fetchone()[0]
        response = self.post(
            f"/admin/payments/{cod_payment_id}/status",
            {"status": "paid"},
            admin_client,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.post(
                f"/admin/orders/{order_id}/status",
                {"status": "delivered"},
                admin_client,
            ).status_code,
            302,
        )

        self.post(f"/cart/add/{product_id}", {"quantity": "1"})
        card_order = self.post(
            "/checkout",
            {
                "name": "Test Recipient",
                "phone": "1234567890",
                "address": "123 Test Street",
                "payment_method": "credit_debit_card",
            },
        )
        self.assertEqual(card_order.status_code, 302)
        card_order_id = int(card_order.location.rsplit("/", 1)[1])
        self.assertIn(b"not configured", self.client.get(card_order.location).data.lower())
        gateway_order_ids = [card_order_id]
        for method, expected_status in (
            ("upi", "pending_verification"),
            ("bank_transfer", "pending_verification"),
            ("net_banking", "gateway_not_configured"),
        ):
            self.post(f"/cart/add/{product_id}", {"quantity": "1"})
            result = self.post(
                "/checkout",
                {
                    "name": "Test Recipient",
                    "phone": "1234567890",
                    "address": "123 Test Street",
                    "payment_method": method,
                },
            )
            self.assertEqual(result.status_code, 302)
            gateway_order_id = int(result.location.rsplit("/", 1)[1])
            gateway_order_ids.append(gateway_order_id)
            with closing(sqlite3.connect(self.database)) as db, db:
                self.assertEqual(
                    db.execute(
                        "SELECT status FROM payments WHERE order_id = ?",
                        (gateway_order_id,),
                    ).fetchone()[0],
                    expected_status,
                )

        self.register_and_login("another_client", "another@example.test")
        request_response = self.post(
            "/requirements/new",
            {"subject": "Custom order", "details": "Please make a small planter."},
        )
        self.assertEqual(request_response.status_code, 302)
        request_id = int(request_response.location.rsplit("/", 1)[1])
        response = self.post(
            f"/requirements/{request_id}/edit",
            {"subject": "Edited custom order", "details": "Please make a small red planter."},
        )
        self.assertEqual(response.status_code, 302)
        owner_client = self.client

        other_client = self.app.test_client()
        self.register_and_login("other_client", "other@example.test", other_client)
        self.assertEqual(other_client.get(f"/requirements/{request_id}/edit").status_code, 404)

        self.assertEqual(admin_client.get("/admin").status_code, 200)
        response = self.post(
            f"/admin/requirements/{request_id}/respond",
            {"response": "We can make that planter; please confirm the size."},
            admin_client,
        )
        self.assertEqual(response.status_code, 302)
        response = self.post(
            f"/admin/requirements/{request_id}/status",
            {"status": "completed"},
            admin_client,
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(
            b"please confirm the size",
            owner_client.get(f"/requirements/{request_id}").data,
        )

        with closing(sqlite3.connect(self.database)) as db, db:
            self.assertEqual(
                db.execute("SELECT status FROM client_requests WHERE id = ?", (request_id,)).fetchone()[0],
                "completed",
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM admin_responses WHERE request_id = ?", (request_id,)).fetchone()[0],
                1,
            )
            card_payment_id = db.execute(
                "SELECT id FROM payments WHERE order_id = ?",
                (card_order_id,),
            ).fetchone()[0]
            net_payment_id = db.execute(
                "SELECT id FROM payments WHERE order_id = ?",
                (gateway_order_ids[-1],),
            ).fetchone()[0]
        self.assertEqual(
            self.post(
                f"/admin/payments/{card_payment_id}/status",
                {"status": "paid"},
                admin_client,
            ).status_code,
            400,
        )
        self.assertEqual(
            self.post(
                f"/admin/payments/{net_payment_id}/status",
                {"status": "paid"},
                admin_client,
            ).status_code,
            400,
        )
        blocked_fulfilment = self.post(
            f"/admin/orders/{card_order_id}/status",
            {"status": "processing"},
            admin_client,
        )
        self.assertIn("Verify+payment", blocked_fulfilment.location)

        for image in [*PRODUCTS, *GALLERY, *GODS]:
            path = image["image"] if isinstance(image, dict) else image["image"]
            self.assertTrue(path.startswith("/static/images/"), path)
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            response.close()
        self.assertEqual(self.client.get("/about").status_code, 200)
        self.assertEqual(self.client.get("/gallery").status_code, 200)
        self.assertEqual(self.client.get("/admin").status_code, 302)
        page_paths = (
            "/",
            "/collection",
            "/product/1",
            "/about",
            "/process",
            "/gallery",
            "/custom-orders",
            "/contact",
            "/faq",
            "/shipping-returns",
            "/privacy",
            "/terms",
            "/cart",
            "/orders",
            "/requirements",
            "/dashboard",
        )
        for page_path in page_paths:
            page = self.client.get(page_path)
            self.assertEqual(page.status_code, 200, page_path)
            parser = ImageSourceParser()
            parser.feed(page.get_data(as_text=True))
            for image_source in parser.sources:
                self.assertTrue(image_source.startswith("/static/"), (page_path, image_source))
                image_response = self.client.get(image_source)
                self.assertEqual(image_response.status_code, 200, (page_path, image_source))
                image_response.close()

        self.assertEqual(
            self.post(
                f"/admin/products/{product_id}/delete",
                {},
                admin_client,
            ).status_code,
            302,
        )
        self.assertEqual(
            self.post(
                f"/admin/categories/{category_id}/delete",
                {},
                admin_client,
            ).status_code,
            302,
        )
        self.assertEqual(self.post("/admin/logout", {}, admin_client).status_code, 302)


if __name__ == "__main__":
    unittest.main()
