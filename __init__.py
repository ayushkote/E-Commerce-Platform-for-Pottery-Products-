from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
import os
from pathlib import Path
import re
import secrets
import sqlite3
import uuid

from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .data import BUSINESS, FAQS, GALLERY, GODS, PRODUCTS, REVIEWS, WORKSHOP_VIDEOS

LANGUAGES = {
    "en": {"name": "English", "home": "Home", "collection": "Collection", "story": "Our Story", "process": "Process", "gallery": "Gallery", "custom": "Custom", "contact": "Contact", "login": "Login", "register": "Register", "logout": "Logout", "language": "Language"},
    "hi": {"name": "हिन्दी", "home": "होम", "collection": "संग्रह", "story": "हमारी कहानी", "process": "प्रक्रिया", "gallery": "गैलरी", "custom": "कस्टम", "contact": "संपर्क", "login": "लॉगिन", "register": "रजिस्टर", "logout": "लॉगआउट", "language": "भाषा"},
    "mr": {"name": "मराठी", "home": "मुख्यपृष्ठ", "collection": "संग्रह", "story": "आमची कथा", "process": "प्रक्रिया", "gallery": "गॅलरी", "custom": "कस्टम", "contact": "संपर्क", "login": "लॉगिन", "register": "नोंदणी", "logout": "लॉगआउट", "language": "भाषा"},
    "ur": {"name": "اردو", "home": "ہوم", "collection": "مجموعہ", "story": "ہماری کہانی", "process": "طریقہ", "gallery": "گیلری", "custom": "حسب ضرورت", "contact": "رابطہ", "login": "لاگ ان", "register": "رجسٹر", "logout": "لاگ آؤٹ", "language": "زبان"},
}

LANGUAGE_OPTIONS = {
    "en": "English", "hi": "हिन्दी", "mr": "मराठी", "ur": "اردو",
    "ta": "தமிழ்", "te": "తెలుగు", "kn": "ಕನ್ನಡ", "ml": "മലയാളം",
    "gu": "ગુજરાતી", "pa": "ਪੰਜਾਬੀ", "bn": "বাংলা", "or": "ଓଡ଼ିଆ",
    "as": "অসমীয়া", "ne": "नेपाली", "sa": "संस्कृतम्", "sd": "سنڌي",
    "ks": "कॉशुर", "kok": "कोंकणी", "mai": "मैथिली", "mni": "মৈতৈলোন্",
}

PAYMENT_METHODS = {
    "cash_on_delivery": "Cash on delivery",
    "upi": "UPI (manual verification)",
    "bank_transfer": "Bank transfer (manual verification)",
    "credit_debit_card": "Credit/debit card (gateway required)",
    "net_banking": "Net banking (gateway required)",
}


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(
            current_app_config()["DATABASE"],
            timeout=10,
        )
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def current_app_config():
    from flask import current_app

    return current_app.config


def money_to_cents(value, *, allow_blank=False):
    if allow_blank and not str(value or "").strip():
        return None
    try:
        amount = Decimal(str(value).strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError("Enter a valid price.")
    if amount < 0 or amount > Decimal("99999999.99"):
        raise ValueError("Price must be a non-negative amount.")
    return int(amount * 100)


def client_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id:
            return redirect(url_for("login", next=request.path))
        user = get_db().execute(
            "SELECT id, name, email, username, role, is_active FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not user or user["role"] != "client" or not user["is_active"]:
            session.pop("user_id", None)
            return redirect(url_for("login"))
        g.client_user = user
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        admin_id = session.get("admin_id")
        if not admin_id:
            return redirect(url_for("admin_login"))
        admin = get_db().execute(
            "SELECT id, name, email, role, is_active, must_change_password FROM users WHERE id = ?",
            (admin_id,),
        ).fetchone()
        if not admin or admin["role"] != "admin" or not admin["is_active"]:
            session.pop("admin_id", None)
            return redirect(url_for("admin_login"))
        g.admin_user = admin
        if (
            admin["must_change_password"]
            and request.endpoint not in {"admin_change_password", "admin_logout"}
        ):
            return redirect(url_for("admin_change_password"))
        return view(*args, **kwargs)

    return wrapped


def init_database(app):
    os.makedirs(app.instance_path, exist_ok=True)
    Path(app.config["DATABASE"]).expanduser().resolve().parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    with sqlite3.connect(app.config["DATABASE"]) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                username TEXT COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('client', 'admin')),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                must_change_password INTEGER NOT NULL DEFAULT 0 CHECK (must_change_password IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
                price_cents INTEGER CHECK (price_cents IS NULL OR price_cents >= 0),
                description TEXT NOT NULL,
                image TEXT NOT NULL DEFAULT '',
                tag TEXT NOT NULL DEFAULT '',
                stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS cart_items (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                PRIMARY KEY (user_id, product_id)
            );
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
                status TEXT NOT NULL DEFAULT 'pending',
                payment_method TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                shipping_address TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
                product_name TEXT NOT NULL,
                unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
                quantity INTEGER NOT NULL CHECK (quantity > 0)
            );
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                method TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                transaction_ref TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS client_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                subject TEXT NOT NULL,
                details TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS admin_responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL REFERENCES client_requests(id) ON DELETE CASCADE,
                admin_id INTEGER NOT NULL REFERENCES users(id),
                response TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS customer_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                text TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        image_migrations = {
            "photo-1578749556568-bc2c40e68b61": "/static/images/kulhad-chai.jpg",
            "photo-1485955900006-10f4d324d411": "/static/images/succulent-planter.jpg",
            "photo-1610701596007-11502861dcfa": "/static/images/ceramic-vase-display.jpg",
            "photo-1603006905003-be475563bc59": "/static/images/clay-diya-lamp.jpg",
            "photo-1565193566173-7a0ee3dbe261": "/static/images/traditional-clay-pots.jpg",
            "photo-1565193566173-ae6f6b6b1b7d": "/static/images/artisan-hands-shaping-clay.webp",
            "photo-1599839575945-a9e5af0c7fa8": "/static/images/ganesh-murti-project-photo.webp",
        }
        for photo_id, local_image in image_migrations.items():
            db.execute(
                "UPDATE products SET image = ? WHERE image LIKE ?",
                (local_image, f"https://images.unsplash.com/{photo_id}%"),
            )
        user_columns = {row[1] for row in db.execute("PRAGMA table_info(users)")}
        if "username" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN username TEXT COLLATE NOCASE")
        if "must_change_password" not in user_columns:
            db.execute(
                "ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0"
            )
        product_columns = {row[1] for row in db.execute("PRAGMA table_info(products)")}
        if "category_id" not in product_columns:
            db.execute(
                "ALTER TABLE products ADD COLUMN category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL"
            )
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS users_username_unique ON users(username COLLATE NOCASE) WHERE username IS NOT NULL"
        )
        for user in db.execute(
            "SELECT id, role FROM users WHERE username IS NULL OR username = ''"
        ).fetchall():
            db.execute(
                "UPDATE users SET username = ? WHERE id = ?",
                (f"{user[1]}{user[0]}", user[0]),
            )
        for product in db.execute(
            "SELECT DISTINCT category FROM products WHERE category <> ''"
        ).fetchall():
            db.execute(
                "INSERT OR IGNORE INTO categories (name) VALUES (?)",
                (product[0],),
            )
        db.execute(
            """
            UPDATE products
            SET category_id = (SELECT id FROM categories WHERE categories.name = products.category COLLATE NOCASE)
            WHERE category_id IS NULL
            """
        )
        db.execute(
            "UPDATE client_requests SET status = 'pending' WHERE status = 'open'"
        )
        db.execute(
            "UPDATE client_requests SET status = 'completed' WHERE status = 'closed'"
        )
        seeded = db.execute(
            "SELECT value FROM app_meta WHERE key = 'catalog_seeded'"
        ).fetchone()
        if not seeded:
            for product in PRODUCTS:
                db.execute(
                    "INSERT OR IGNORE INTO categories (name) VALUES (?)",
                    (product["category"],),
                )
                category_id = db.execute(
                    "SELECT id FROM categories WHERE name = ? COLLATE NOCASE",
                    (product["category"],),
                ).fetchone()[0]
                db.execute(
                    """
                    INSERT INTO products
                        (id, name, category, category_id, description, image, tag, price_cents, stock)
                    VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 0)
                    """,
                    (
                        product["id"],
                        product["name"],
                        product["category"],
                        category_id,
                        product["description"],
                        product["image"],
                        product["tag"],
                    ),
                )
            db.execute(
                "INSERT INTO app_meta (key, value) VALUES ('catalog_seeded', '1')"
            )

        admin_count = db.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin'"
        ).fetchone()[0]
        production = os.getenv("PRATHMESH_ENV", "").strip().lower() == "production"
        configured_email = os.getenv("PRATHMESH_ADMIN_EMAIL", "").strip().lower()
        configured_password = os.getenv("PRATHMESH_ADMIN_PASSWORD", "")
        admin_email = configured_email or "admin@prathmeshaarts.com"
        admin_password = configured_password or "Admin@123"
        create_default_admin = not production and not configured_email and not configured_password
        if not admin_count and (create_default_admin or (configured_email and configured_password)):
            collision = db.execute(
                "SELECT id FROM users WHERE email = ? COLLATE NOCASE",
                (admin_email,),
            ).fetchone()
            if not collision:
                username = "studio-admin"
                suffix = 1
                while db.execute(
                    "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE",
                    (username,),
                ).fetchone():
                    username = f"studio-admin-{suffix}"
                    suffix += 1
                db.execute(
                    """
                    INSERT INTO users
                        (name, email, username, password_hash, role, must_change_password)
                    VALUES (?, ?, ?, ?, 'admin', ?)
                    """,
                    (
                        "Studio Admin",
                        admin_email,
                        username,
                        generate_password_hash(admin_password),
                        int(create_default_admin),
                    ),
                )
            else:
                app.logger.warning(
                    "Development admin account was not created because its email already exists."
                )
    db.close()


def get_product(product_id):
    return get_db().execute(
        "SELECT * FROM products WHERE id = ? AND is_active = 1",
        (product_id,),
    ).fetchone()


def get_cart(user_id):
    return get_db().execute(
        """
        SELECT ci.product_id, ci.quantity, p.name, p.price_cents, p.stock, p.image,
               p.is_active, p.category, p.tag,
               (ci.quantity * COALESCE(p.price_cents, 0)) AS line_total
        FROM cart_items ci JOIN products p ON p.id = ci.product_id
        WHERE ci.user_id = ? ORDER BY p.id
        """,
        (user_id,),
    ).fetchall()


def get_owned_request(request_id, user_id):
    item = get_db().execute(
        "SELECT * FROM client_requests WHERE id = ? AND user_id = ?",
        (request_id, user_id),
    ).fetchone()
    if not item:
        abort(404)
    responses = get_db().execute(
        """
        SELECT ar.response, ar.created_at, u.name AS admin_name
        FROM admin_responses ar JOIN users u ON u.id = ar.admin_id
        WHERE ar.request_id = ? ORDER BY ar.id
        """,
        (request_id,),
    ).fetchall()
    return item, responses


def create_app():
    project_root = Path(__file__).resolve().parent.parent
    app = Flask(
        __name__,
        template_folder=str(project_root / "templates"),
        static_folder=str(project_root / "static"),
        instance_relative_config=True,
    )
    production = os.getenv("PRATHMESH_ENV", "").strip().lower() == "production"
    secret_key = os.getenv("PRATHMESH_SECRET_KEY")
    if production and not secret_key:
        raise RuntimeError("PRATHMESH_SECRET_KEY must be configured in production.")
    app.config.update(
        SECRET_KEY=secret_key or secrets.token_hex(32),
        DATABASE=os.getenv(
            "PRATHMESH_DATABASE",
            str(Path(app.instance_path) / "prathmesh.sqlite3"),
        ),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=production,
    )
    init_database(app)

    @app.teardown_appcontext
    def close_db(_error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.before_request
    def protect_state_changes():
        if request.method == "POST" and request.endpoint not in {
            "login",
            "register",
            "admin_login",
        }:
            expected = session.get("csrf_token")
            supplied = request.form.get("csrf_token", "")
            if not expected or not secrets.compare_digest(expected, supplied):
                abort(400, description="Your form expired. Refresh the page and try again.")
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)

    @app.context_processor
    def inject_globals():
        db = get_db()
        business = dict(BUSINESS)
        content = dict(
            db.execute(
                "SELECT key, value FROM app_meta WHERE key IN ('site_tagline', 'site_description')"
            ).fetchall()
        )
        business["tagline"] = content.get("site_tagline", business["tagline"])
        business["description"] = content.get("site_description", business["description"])
        products = [
            dict(row)
            for row in db.execute(
                "SELECT * FROM products WHERE is_active = 1 ORDER BY id"
            ).fetchall()
        ]
        user = None
        if session.get("user_id"):
            user = db.execute(
                "SELECT id, name, email, role FROM users WHERE id = ? AND is_active = 1",
                (session["user_id"],),
            ).fetchone()
        cart_count = 0
        if session.get("user_id"):
            row = db.execute(
                "SELECT COALESCE(SUM(quantity), 0) AS count FROM cart_items WHERE user_id = ?",
                (session["user_id"],),
            ).fetchone()
            cart_count = row["count"]
        customer_reviews = [
            dict(row)
            for row in db.execute(
                """
                SELECT u.name, cr.rating, cr.text
                FROM customer_reviews cr JOIN users u ON u.id = cr.user_id
                ORDER BY cr.id DESC
                """
            ).fetchall()
        ]
        return {
            "business": business,
            "products": products,
            "gallery": GALLERY,
            "faqs": FAQS,
            "reviews": REVIEWS + customer_reviews,
            "gods": GODS,
            "workshop_videos": WORKSHOP_VIDEOS,
            "current_user": user,
            "is_admin": bool(session.get("admin_id")),
            "cart_count": cart_count,
            "csrf_token": session["csrf_token"],
            "language": session.get("language", "en"),
            "languages": LANGUAGES,
            "language_options": LANGUAGE_OPTIONS,
            "labels": LANGUAGES.get(session.get("language", "en"), LANGUAGES["en"]),
        }

    @app.get("/")
    def home():
        featured = get_db().execute(
            "SELECT * FROM products WHERE is_active = 1 ORDER BY id"
        ).fetchall()
        hero_product = next((item for item in featured if item["id"] == 3), featured[0] if featured else None)
        festival_product = next((item for item in featured if item["id"] == 7), None)
        return render_template(
            "index.html",
            hero_product=hero_product,
            festival_product=festival_product,
        )

    @app.get("/images/<path:filename>")
    def serve_project_image(filename):
        return send_from_directory(project_root / "image", filename)

    @app.get("/collection")
    def collection():
        db = get_db()
        search = request.args.get("q", "").strip()[:120]
        category = request.args.get("category", "").strip()[:100]
        categories = db.execute(
            "SELECT name FROM categories ORDER BY name COLLATE NOCASE"
        ).fetchall()
        allowed_categories = {row["name"] for row in categories}
        if category not in allowed_categories:
            category = ""
        conditions = ["is_active = 1"]
        parameters = []
        if search:
            conditions.append("(name LIKE ? OR description LIKE ? OR category LIKE ?)")
            pattern = f"%{search}%"
            parameters.extend((pattern, pattern, pattern))
        if category:
            conditions.append("category = ? COLLATE NOCASE")
            parameters.append(category)
        products = db.execute(
            f"SELECT * FROM products WHERE {' AND '.join(conditions)} ORDER BY id",
            parameters,
        ).fetchall()
        return render_template(
            "collection.html",
            products=products,
            categories=categories,
            collection_search=search,
            selected_category=category,
        )

    @app.get("/product/<int:product_id>")
    def product_detail(product_id):
        product = get_product(product_id)
        if not product:
            abort(404)
        return render_template("product.html", product=product)

    @app.get("/about")
    def about():
        return render_template("about.html")

    @app.get("/process")
    def process():
        return render_template("process.html")

    @app.get("/gallery")
    def gallery_page():
        return render_template("gallery.html")

    @app.get("/custom-orders")
    def custom_orders():
        return render_template("custom_orders.html")

    @app.post("/review")
    @client_required
    def review():
        rating = request.form.get("rating", "5")
        thought = request.form.get("thought", "").strip()
        if not thought or rating not in {"1", "2", "3", "4", "5"}:
            return redirect(url_for("custom_orders", review_error="Please select a rating and write your thoughts."))
        get_db().execute(
            "INSERT INTO customer_reviews (user_id, rating, text) VALUES (?, ?, ?)",
            (g.client_user["id"], int(rating), thought),
        )
        get_db().commit()
        return redirect(url_for("custom_orders", review_success="Thank you! Your feedback was received."))

    @app.get("/contact")
    def contact():
        return render_template("contact.html")

    @app.get("/faq")
    def faq():
        return render_template("faq.html")

    @app.get("/shipping-returns")
    def shipping_returns():
        return render_template("shipping_returns.html")

    @app.get("/privacy")
    def privacy():
        return render_template("privacy.html")

    @app.get("/terms")
    def terms():
        return render_template("terms.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            login_name = request.form.get("login", "").strip()
            password = request.form.get("password", "")
            user = get_db().execute(
                """
                SELECT id, password_hash, role, is_active
                FROM users WHERE (email = ? COLLATE NOCASE OR username = ? COLLATE NOCASE)
                """,
                (login_name, login_name),
            ).fetchone()
            if (
                not user
                or user["role"] != "client"
                or not user["is_active"]
                or not check_password_hash(user["password_hash"], password)
            ):
                return render_template("login.html", error="Email/username or password is incorrect.", login=login_name), 401
            session.clear()
            session["user_id"] = user["id"]
            session["csrf_token"] = secrets.token_urlsafe(32)
            destination = request.args.get("next", "")
            if not destination.startswith("/") or destination.startswith("//"):
                destination = url_for("dashboard")
            return redirect(destination)
        return render_template("login.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            if (
                not name
                or len(name) > 120
                or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username)
                or len(password) < 8
                or len(password) > 256
            ):
                return render_template(
                    "register.html",
                    error="Enter a valid name, email, username (3–32 letters, numbers, dots, underscores or hyphens), and password of at least 8 characters.",
                    name=name,
                    email=email,
                    username=username,
                ), 400
            try:
                get_db().execute(
                    "INSERT INTO users (name, email, username, password_hash, role) VALUES (?, ?, ?, ?, 'client')",
                    (name, email, username, generate_password_hash(password)),
                )
                get_db().commit()
            except sqlite3.IntegrityError:
                return render_template(
                    "register.html",
                    error="That email or username is already registered.",
                    name=name,
                    email=email,
                    username=username,
                ), 409
            return redirect(url_for("login", registered="1"))
        return render_template("register.html")

    @app.get("/dashboard")
    @client_required
    def dashboard():
        db = get_db()
        recent_orders = db.execute(
            """
            SELECT o.id, o.status, o.total_cents, o.created_at, p.status AS payment_status
            FROM orders o JOIN payments p ON p.order_id = o.id
            WHERE o.user_id = ? ORDER BY o.id DESC LIMIT 5
            """,
            (g.client_user["id"],),
        ).fetchall()
        recent_requests = db.execute(
            """
            SELECT r.id, r.subject, r.status, r.updated_at,
                   (SELECT ar.created_at FROM admin_responses ar
                    WHERE ar.request_id = r.id ORDER BY ar.id DESC LIMIT 1) AS response_at
            FROM client_requests r WHERE r.user_id = ? ORDER BY r.id DESC LIMIT 5
            """,
            (g.client_user["id"],),
        ).fetchall()
        return render_template(
            "dashboard.html",
            client=g.client_user,
            orders=recent_orders,
            requirements=recent_requests,
        )

    @app.post("/logout")
    def logout():
        session.pop("user_id", None)
        session.pop("csrf_token", None)
        return redirect(url_for("login"))

    @app.post("/set-language")
    def set_language():
        selected = request.form.get("language", "en")
        if selected in LANGUAGES:
            session["language"] = selected
        return redirect(request.form.get("next") or url_for("home"))

    @app.post("/enquiry")
    @client_required
    def enquiry():
        subject = "Custom order enquiry"
        message = request.form.get("message", "").strip()
        phone = request.form.get("phone", "").strip()
        if not message or not phone or len(message) > 5000 or len(phone) > 40:
            return jsonify(ok=False, message="Enter a phone number and enquiry under 5,000 characters."), 400
        payment = request.form.get("payment", "")
        if payment:
            message += f"\nPreferred payment method: {payment}"
        get_db().execute(
            "INSERT INTO client_requests (user_id, subject, details, status) VALUES (?, ?, ?, 'pending')",
            (g.client_user["id"], subject, message),
        )
        get_db().commit()
        return jsonify(ok=True, message="Your enquiry is saved. View or edit it under My requests.")

    @app.get("/cart")
    @client_required
    def cart():
        items = get_cart(g.client_user["id"])
        return render_template("cart.html", items=items, total_cents=sum(item["line_total"] for item in items))

    @app.post("/cart/add/<int:product_id>")
    @client_required
    def cart_add(product_id):
        product = get_product(product_id)
        if not product:
            abort(404)
        if product["price_cents"] is None or product["price_cents"] <= 0:
            return redirect(url_for("product_detail", product_id=product_id, error="price"))
        try:
            quantity = int(request.form.get("quantity", "1"))
        except ValueError:
            abort(400, description="Quantity must be a whole number.")
        if quantity < 1 or quantity > product["stock"]:
            return redirect(url_for("product_detail", product_id=product_id, error="stock"))
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT quantity FROM cart_items WHERE user_id = ? AND product_id = ?",
            (g.client_user["id"], product_id),
        ).fetchone()
        if existing and existing["quantity"] + quantity > product["stock"]:
            db.rollback()
            return redirect(url_for("product_detail", product_id=product_id, error="stock"))
        db.execute(
            """
            INSERT INTO cart_items (user_id, product_id, quantity) VALUES (?, ?, ?)
            ON CONFLICT(user_id, product_id) DO UPDATE SET quantity = quantity + excluded.quantity
            """,
            (g.client_user["id"], product_id, quantity),
        )
        db.commit()
        return redirect(url_for("cart"))

    @app.post("/cart/update/<int:product_id>")
    @client_required
    def cart_update(product_id):
        try:
            quantity = int(request.form.get("quantity", "0"))
        except ValueError:
            abort(400, description="Quantity must be a whole number.")
        product = get_product(product_id)
        if not product or quantity < 0 or quantity > product["stock"]:
            abort(400, description="Requested quantity is not available.")
        db = get_db()
        if quantity == 0:
            db.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND product_id = ?",
                (g.client_user["id"], product_id),
            )
        else:
            db.execute(
                "UPDATE cart_items SET quantity = ? WHERE user_id = ? AND product_id = ?",
                (quantity, g.client_user["id"], product_id),
            )
        db.commit()
        return redirect(url_for("cart"))

    @app.get("/checkout")
    @client_required
    def checkout():
        items = get_cart(g.client_user["id"])
        if not items:
            return redirect(url_for("cart"))
        return render_template(
            "checkout.html",
            items=items,
            total_cents=sum(item["line_total"] for item in items),
            payment_methods=PAYMENT_METHODS,
            error=None,
        )

    @app.post("/checkout")
    @client_required
    def place_order():
        db = get_db()
        user_id = g.client_user["id"]
        items = get_cart(user_id)
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        method = request.form.get("payment_method", "")
        errors = []
        if not items:
            return redirect(url_for("cart"))
        if not name or len(name) > 120:
            errors.append("Enter your name.")
        if not phone or len(phone) > 40:
            errors.append("Enter a valid phone number.")
        if not address or len(address) > 1000:
            errors.append("Enter a delivery address.")
        if method not in PAYMENT_METHODS:
            errors.append("Select an available payment method.")
        if any(not item["is_active"] or item["price_cents"] is None or item["quantity"] > item["stock"] for item in items):
            errors.append("A cart item is no longer priced or in stock. Update your cart.")
        if errors:
            return render_template(
                "checkout.html",
                items=items,
                total_cents=sum(item["line_total"] for item in items),
                payment_methods=PAYMENT_METHODS,
                error=" ".join(errors),
            ), 400
        total_cents = sum(item["line_total"] for item in items)
        try:
            db.execute("BEGIN IMMEDIATE")
            items = get_cart(user_id)
            if not items or any(
                not item["is_active"]
                or item["price_cents"] is None
                or item["quantity"] > item["stock"]
                for item in items
            ):
                raise ValueError("A cart item is no longer priced or in stock. Please review your cart.")
            total_cents = sum(item["line_total"] for item in items)
            if not name or not phone or not address or method not in PAYMENT_METHODS:
                raise ValueError("Please check your delivery details and payment method.")
            cursor = db.execute(
                """
                INSERT INTO orders
                    (user_id, total_cents, payment_method, customer_name, phone, shipping_address)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, total_cents, method, name, phone, address),
            )
            order_id = cursor.lastrowid
            for item in items:
                db.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, product_name, unit_price_cents, quantity)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (order_id, item["product_id"], item["name"], item["price_cents"], item["quantity"]),
                )
                changed = db.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                    (item["quantity"], item["product_id"], item["quantity"]),
                ).rowcount
                if changed != 1:
                    raise ValueError("A product has just gone out of stock. Please review your cart.")
            if method == "cash_on_delivery":
                status = "due_on_delivery"
            elif method in {"upi", "bank_transfer"}:
                status = "pending_verification"
            else:
                status = "gateway_not_configured"
            db.execute(
                """
                INSERT INTO payments (order_id, amount_cents, method, status, transaction_ref)
                VALUES (?, ?, ?, ?, ?)
                """,
                (order_id, total_cents, method, status, f"PA-{uuid.uuid4().hex[:12].upper()}"),
            )
            db.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
            db.commit()
        except (sqlite3.Error, ValueError) as error:
            db.rollback()
            if isinstance(error, ValueError):
                return render_template(
                    "checkout.html",
                    items=get_cart(user_id),
                    total_cents=sum(item["line_total"] for item in get_cart(user_id)),
                    payment_methods=PAYMENT_METHODS,
                    error=str(error),
                ), 409
            raise
        return redirect(url_for("order_detail", order_id=order_id))

    @app.get("/orders")
    @client_required
    def orders():
        records = get_db().execute(
            """
            SELECT o.*, p.status AS payment_status, p.transaction_ref
            FROM orders o JOIN payments p ON p.order_id = o.id
            WHERE o.user_id = ? ORDER BY o.id DESC
            """,
            (g.client_user["id"],),
        ).fetchall()
        return render_template("orders.html", orders=records)

    @app.get("/orders/<int:order_id>")
    @client_required
    def order_detail(order_id):
        order = get_db().execute(
            """
            SELECT o.*, p.status AS payment_status, p.transaction_ref, p.method AS payment_label
            FROM orders o JOIN payments p ON p.order_id = o.id
            WHERE o.id = ? AND o.user_id = ?
            """,
            (order_id, g.client_user["id"]),
        ).fetchone()
        if not order:
            abort(404)
        items = get_db().execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id",
            (order_id,),
        ).fetchall()
        return render_template("order_detail.html", order=order, items=items, payment_methods=PAYMENT_METHODS)

    @app.get("/requirements")
    @client_required
    def requirements():
        rows = get_db().execute(
            "SELECT * FROM client_requests WHERE user_id = ? ORDER BY id DESC",
            (g.client_user["id"],),
        ).fetchall()
        return render_template("requirements.html", requirements=rows)

    @app.route("/requirements/new", methods=["GET", "POST"])
    @client_required
    def requirement_new():
        if request.method == "POST":
            subject = request.form.get("subject", "").strip()
            details = request.form.get("details", "").strip()
            if not subject or len(subject) > 160 or not details or len(details) > 5000:
                return render_template(
                    "requirement_form.html",
                    item=None,
                    error="Add a subject and details (up to 5,000 characters).",
                ), 400
            cursor = get_db().execute(
                "INSERT INTO client_requests (user_id, subject, details, status) VALUES (?, ?, ?, 'pending')",
                (g.client_user["id"], subject, details),
            )
            get_db().commit()
            return redirect(url_for("requirement_detail", request_id=cursor.lastrowid))
        return render_template("requirement_form.html", item=None, error=None)

    @app.route("/requirements/<int:request_id>", methods=["GET"])
    @client_required
    def requirement_detail(request_id):
        item, responses = get_owned_request(request_id, g.client_user["id"])
        return render_template("requirement_detail.html", item=item, responses=responses)

    @app.route("/requirements/<int:request_id>/edit", methods=["GET", "POST"])
    @client_required
    def requirement_edit(request_id):
        item, _responses = get_owned_request(request_id, g.client_user["id"])
        if request.method == "POST":
            subject = request.form.get("subject", "").strip()
            details = request.form.get("details", "").strip()
            if not subject or len(subject) > 160 or not details or len(details) > 5000:
                return render_template(
                    "requirement_form.html",
                    item=item,
                    error="Add a subject and details (up to 5,000 characters).",
                ), 400
            get_db().execute(
                """
                UPDATE client_requests
                SET subject = ?, details = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """,
                (subject, details, request_id, g.client_user["id"]),
            )
            get_db().commit()
            return redirect(url_for("requirement_detail", request_id=request_id))
        return render_template("requirement_form.html", item=item, error=None)

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            admin = get_db().execute(
                "SELECT id, password_hash, role, is_active, must_change_password FROM users WHERE email = ? COLLATE NOCASE",
                (email,),
            ).fetchone()
            if (
                not admin
                or admin["role"] != "admin"
                or not admin["is_active"]
                or not check_password_hash(admin["password_hash"], password)
            ):
                return render_template(
                    "admin_login.html",
                    admin_error="Invalid admin credentials. Configure the initial admin account if none exists.",
                ), 401
            session.clear()
            session["admin_id"] = admin["id"]
            session["csrf_token"] = secrets.token_urlsafe(32)
            if admin["must_change_password"]:
                return redirect(url_for("admin_change_password"))
            return redirect(url_for("admin"))
        if session.get("admin_id"):
            return redirect(url_for("admin"))
        return render_template("admin_login.html")

    @app.route("/admin/change-password", methods=["GET", "POST"])
    @admin_required
    def admin_change_password():
        if request.method == "POST":
            current_password = request.form.get("current_password", "")
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            stored = get_db().execute(
                "SELECT password_hash FROM users WHERE id = ? AND role = 'admin'",
                (g.admin_user["id"],),
            ).fetchone()
            if not stored or not check_password_hash(stored["password_hash"], current_password):
                return render_template("admin_change_password.html", error="Current password is incorrect."), 400
            if len(password) < 12 or len(password) > 256:
                return render_template("admin_change_password.html", error="Use a new password between 12 and 256 characters."), 400
            if password != confirm:
                return render_template("admin_change_password.html", error="The new passwords do not match."), 400
            if check_password_hash(stored["password_hash"], password):
                return render_template("admin_change_password.html", error="Choose a password different from the current password."), 400
            get_db().execute(
                "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
                (generate_password_hash(password), g.admin_user["id"]),
            )
            get_db().commit()
            return redirect(url_for("admin"))
        return render_template("admin_change_password.html", error=None)

    @app.get("/admin")
    @admin_required
    def admin():
        db = get_db()
        clients = db.execute(
            "SELECT id, name, email, is_active, created_at FROM users WHERE role = 'client' ORDER BY id DESC"
        ).fetchall()
        products = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
        categories = db.execute(
            """
            SELECT c.id, c.name, COUNT(p.id) AS product_count
            FROM categories c LEFT JOIN products p ON p.category_id = c.id
            GROUP BY c.id ORDER BY c.name COLLATE NOCASE
            """
        ).fetchall()
        order_rows = db.execute(
            """
            SELECT o.*, u.name AS client_name, u.email AS client_email,
                   p.status AS payment_status, p.method AS payment_method, p.transaction_ref
            FROM orders o JOIN users u ON u.id = o.user_id
            JOIN payments p ON p.order_id = o.id ORDER BY o.id DESC
            """
        ).fetchall()
        payment_rows = db.execute(
            """
            SELECT p.*, o.user_id, u.name AS client_name
            FROM payments p JOIN orders o ON o.id = p.order_id
            JOIN users u ON u.id = o.user_id ORDER BY p.id DESC
            """
        ).fetchall()
        request_rows = db.execute(
            """
            SELECT r.*, u.name AS client_name, u.email AS client_email,
                   (SELECT ar.response FROM admin_responses ar
                    WHERE ar.request_id = r.id ORDER BY ar.id DESC LIMIT 1) AS latest_response
                   ,(SELECT ar.created_at FROM admin_responses ar
                    WHERE ar.request_id = r.id ORDER BY ar.id DESC LIMIT 1) AS latest_response_at
            FROM client_requests r JOIN users u ON u.id = r.user_id ORDER BY r.id DESC
            """
        ).fetchall()
        stats = {
            "clients": db.execute("SELECT COUNT(*) FROM users WHERE role = 'client'").fetchone()[0],
            "products": db.execute("SELECT COUNT(*) FROM products WHERE is_active = 1").fetchone()[0],
            "orders": db.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
            "pending_orders": db.execute(
                "SELECT COUNT(*) FROM orders WHERE status IN ('pending', 'processing')"
            ).fetchone()[0],
            "completed_orders": db.execute(
                "SELECT COUNT(*) FROM orders WHERE status = 'delivered'"
            ).fetchone()[0],
            "requirements": db.execute("SELECT COUNT(*) FROM client_requests").fetchone()[0],
            "messages": db.execute("SELECT COUNT(*) FROM admin_responses").fetchone()[0],
        }
        settings = dict(
            db.execute(
                "SELECT key, value FROM app_meta WHERE key IN ('site_tagline', 'site_description')"
            ).fetchall()
        )
        return render_template(
            "admin.html",
            admin_logged_in=True,
            clients=clients,
            managed_products=products,
            categories=categories,
            orders=order_rows,
            payments=payment_rows,
            requirements=request_rows,
            payment_methods=PAYMENT_METHODS,
            stats=stats,
            settings=settings,
        )

    @app.post("/admin/products")
    @admin_required
    def admin_product_create():
        fields = product_form_values()
        if isinstance(fields, str):
            return redirect(url_for("admin", _anchor="products", error=fields))
        name, category, description, image, tag, price_cents, stock = fields
        category_id = ensure_category(category)
        get_db().execute(
            """
            INSERT INTO products (name, category, category_id, description, image, tag, price_cents, stock)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name, category, category_id, description, image, tag, price_cents, stock),
        )
        get_db().commit()
        return redirect(url_for("admin", _anchor="products", success="Product added."))

    @app.post("/admin/products/<int:product_id>/update")
    @admin_required
    def admin_product_update(product_id):
        if not get_db().execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone():
            abort(404)
        fields = product_form_values()
        if isinstance(fields, str):
            return redirect(url_for("admin", _anchor="products", error=fields))
        name, category, description, image, tag, price_cents, stock = fields
        category_id = ensure_category(category)
        get_db().execute(
            """
            UPDATE products SET name = ?, category = ?, category_id = ?, description = ?, image = ?,
                tag = ?, price_cents = ?, stock = ? WHERE id = ?
            """,
            (name, category, category_id, description, image, tag, price_cents, stock, product_id),
        )
        get_db().commit()
        return redirect(url_for("admin", _anchor="products", success="Product updated."))

    @app.post("/admin/products/<int:product_id>/delete")
    @admin_required
    def admin_product_delete(product_id):
        changed = get_db().execute("DELETE FROM products WHERE id = ?", (product_id,)).rowcount
        if not changed:
            abort(404)
        get_db().commit()
        return redirect(url_for("admin", _anchor="products", success="Product removed."))

    def product_form_values():
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        image = request.form.get("image", "").strip() or "/static/images/artisan-hands-shaping-clay.webp"
        tag = request.form.get("tag", "").strip()
        try:
            price_cents = money_to_cents(request.form.get("price"), allow_blank=True)
            stock = int(request.form.get("stock", "0"))
        except (ValueError, TypeError):
            return "Enter a valid price and whole-number stock."
        if price_cents == 0:
            return "A sale price must be greater than zero, or left blank for enquiries."
        if not name or len(name) > 160 or not category or len(category) > 100:
            return "Product name and category are required."
        if not description or len(description) > 5000 or len(image) > 200 or len(tag) > 100:
            return "Check the description, local image path and tag lengths."
        if image and (
            not image.startswith(("/static/images/", "/static/uploads/"))
            or ".." in image
            or "\\" in image
        ):
            return "Product images must use a local /static/images/ or /static/uploads/ path."
        if image:
            image_file = Path(__file__).resolve().parent.parent / image.lstrip("/").replace("/", os.sep)
            if image_file.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".svg"} or not image_file.is_file():
                return "Choose an existing local image file (JPG, PNG, WEBP or SVG)."
        if stock < 0 or stock > 1000000:
            return "Stock must be a whole number from 0 to 1,000,000."
        return name, category, description, image, tag, price_cents, stock

    def ensure_category(category):
        db = get_db()
        db.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (category,))
        return db.execute(
            "SELECT id FROM categories WHERE name = ? COLLATE NOCASE",
            (category,),
        ).fetchone()["id"]

    @app.post("/admin/categories")
    @admin_required
    def admin_category_create():
        name = request.form.get("name", "").strip()
        if not name or len(name) > 100:
            abort(400, description="Category names must contain 1 to 100 characters.")
        try:
            get_db().execute("INSERT INTO categories (name) VALUES (?)", (name,))
            get_db().commit()
        except sqlite3.IntegrityError:
            return redirect(url_for("admin", _anchor="categories", error="That category already exists."))
        return redirect(url_for("admin", _anchor="categories", success="Category added."))

    @app.post("/admin/categories/<int:category_id>/update")
    @admin_required
    def admin_category_update(category_id):
        name = request.form.get("name", "").strip()
        if not name or len(name) > 100:
            abort(400, description="Category names must contain 1 to 100 characters.")
        db = get_db()
        try:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT name FROM categories WHERE id = ?",
                (category_id,),
            ).fetchone()
            if not old:
                db.rollback()
                abort(404)
            db.execute("UPDATE categories SET name = ? WHERE id = ?", (name, category_id))
            db.execute("UPDATE products SET category = ? WHERE category_id = ?", (name, category_id))
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            return redirect(url_for("admin", _anchor="categories", error="That category already exists."))
        return redirect(url_for("admin", _anchor="categories", success="Category updated."))

    @app.post("/admin/categories/<int:category_id>/delete")
    @admin_required
    def admin_category_delete(category_id):
        db = get_db()
        linked = db.execute(
            "SELECT COUNT(*) FROM products WHERE category_id = ?",
            (category_id,),
        ).fetchone()[0]
        if linked:
            return redirect(url_for("admin", _anchor="categories", error="Move products to another category before deleting this one."))
        changed = db.execute("DELETE FROM categories WHERE id = ?", (category_id,)).rowcount
        if not changed:
            abort(404)
        db.commit()
        return redirect(url_for("admin", _anchor="categories", success="Category deleted."))

    @app.post("/admin/content")
    @admin_required
    def admin_content_update():
        tagline = request.form.get("tagline", "").strip()
        description = request.form.get("description", "").strip()
        if not tagline or len(tagline) > 160 or not description or len(description) > 1000:
            abort(400, description="Enter a tagline (up to 160 characters) and description (up to 1,000 characters).")
        db = get_db()
        db.executemany(
            "INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (("site_tagline", tagline), ("site_description", description)),
        )
        db.commit()
        return redirect(url_for("admin", _anchor="content", success="Website content updated."))

    @app.post("/admin/clients/<int:client_id>/status")
    @admin_required
    def admin_client_status(client_id):
        active = request.form.get("active")
        if active not in {"0", "1"}:
            abort(400, description="Invalid client status.")
        changed = get_db().execute(
            "UPDATE users SET is_active = ? WHERE id = ? AND role = 'client'",
            (int(active), client_id),
        ).rowcount
        if not changed:
            abort(404)
        get_db().commit()
        return redirect(url_for("admin", _anchor="clients"))

    @app.post("/admin/orders/<int:order_id>/status")
    @admin_required
    def admin_order_status(order_id):
        status = request.form.get("status", "")
        if status not in {"pending", "processing", "shipped", "delivered", "cancelled"}:
            abort(400, description="Invalid order status.")
        db = get_db()
        try:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                """
                SELECT o.status, p.status AS payment_status, p.method AS payment_method
                FROM orders o JOIN payments p ON p.order_id = o.id
                WHERE o.id = ?
                """,
                (order_id,),
            ).fetchone()
            if not existing:
                db.rollback()
                abort(404)
            if status in {"processing", "shipped", "delivered"} and (
                existing["payment_status"] not in {"paid", "due_on_delivery"}
                or existing["payment_method"] in {"credit_debit_card", "net_banking"}
            ):
                db.rollback()
                return redirect(
                    url_for(
                        "admin",
                        _anchor="orders",
                        error="Verify payment before processing this order.",
                    )
                )
            if existing["status"] != status:
                order_items = db.execute(
                    "SELECT product_id, quantity FROM order_items WHERE order_id = ?",
                    (order_id,),
                ).fetchall()
                if status == "cancelled":
                    for item in order_items:
                        if item["product_id"] is not None:
                            db.execute(
                                "UPDATE products SET stock = stock + ? WHERE id = ?",
                                (item["quantity"], item["product_id"]),
                            )
                elif existing["status"] == "cancelled":
                    for item in order_items:
                        if item["product_id"] is None:
                            continue
                        updated = db.execute(
                            "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                            (item["quantity"], item["product_id"], item["quantity"]),
                        ).rowcount
                        if not updated:
                            db.rollback()
                            return redirect(url_for("admin", _anchor="orders", error="Cannot reopen this order: a product is out of stock."))
                db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
            db.commit()
        except sqlite3.Error:
            db.rollback()
            raise
        return redirect(url_for("admin", _anchor="orders"))

    @app.post("/admin/payments/<int:payment_id>/status")
    @admin_required
    def admin_payment_status(payment_id):
        status = request.form.get("status", "")
        if status not in {
            "pending_verification",
            "gateway_not_configured",
            "due_on_delivery",
            "paid",
            "failed",
            "refunded",
        }:
            abort(400, description="Invalid payment status.")
        payment = get_db().execute(
            "SELECT method FROM payments WHERE id = ?",
            (payment_id,),
        ).fetchone()
        if not payment:
            abort(404)
        if status == "paid" and payment["method"] in {"credit_debit_card", "net_banking"}:
            abort(400, description="Card/net-banking payments cannot be marked paid until a real gateway is configured and confirms payment.")
        changed = get_db().execute(
            "UPDATE payments SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, payment_id),
        ).rowcount
        if not changed:
            abort(404)
        get_db().commit()
        return redirect(url_for("admin", _anchor="payments"))

    @app.post("/admin/requirements/<int:request_id>/respond")
    @admin_required
    def admin_requirement_respond(request_id):
        response_text = request.form.get("response", "").strip()
        if not response_text or len(response_text) > 5000:
            abort(400, description="A response of up to 5,000 characters is required.")
        if not get_db().execute(
            "SELECT id FROM client_requests WHERE id = ?",
            (request_id,),
        ).fetchone():
            abort(404)
        db = get_db()
        db.execute(
            "INSERT INTO admin_responses (request_id, admin_id, response) VALUES (?, ?, ?)",
            (request_id, g.admin_user["id"], response_text),
        )
        db.execute(
            "UPDATE client_requests SET status = 'responded', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (request_id,),
        )
        db.commit()
        return redirect(url_for("admin", _anchor="requirements"))

    @app.post("/admin/requirements/<int:request_id>/status")
    @admin_required
    def admin_requirement_status(request_id):
        status = request.form.get("status", "")
        if status not in {"pending", "in_progress", "responded", "completed"}:
            abort(400, description="Invalid request status.")
        changed = get_db().execute(
            "UPDATE client_requests SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, request_id),
        ).rowcount
        if not changed:
            abort(404)
        get_db().commit()
        return redirect(url_for("admin", _anchor="requirements"))

    @app.post("/admin/logout")
    def admin_logout():
        session.pop("admin_id", None)
        session.pop("csrf_token", None)
        return redirect(url_for("admin_login"))

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("404.html"), 404

    return app
