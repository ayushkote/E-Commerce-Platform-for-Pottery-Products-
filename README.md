# Prathmesh Aarts

An existing Flask and SQLite website for the pottery studio, extended with an integrated product catalog, client accounts, orders, payment tracking, requirements, and an admin workspace.

## Run locally

Requirements: Python 3.10+.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:PRATHMESH_SECRET_KEY = "replace-with-a-long-random-development-secret"
python run.py
```

Open http://127.0.0.1:5000. The SQLite database is initialized at
`instance/prathmesh.sqlite3` on first start. Existing database rows are retained;
schema updates use additive `CREATE TABLE IF NOT EXISTS` / `ALTER TABLE`
migrations. Set `PRATHMESH_DATABASE` to use a different database file.

### Development admin login

On a non-production startup, if the database has no admin account and neither
admin environment variable is configured, the app creates this development
account:

- Email: `admin@prathmeshaarts.com`
- Password: `Admin@123`

Sign in at `/admin/login`. The first login is required to change the password
before accessing the dashboard. The password is stored as a Werkzeug password
hash and is never displayed on the website. Do not reuse this development
password outside a local development database.

Alternatively, set both `PRATHMESH_ADMIN_EMAIL` and
`PRATHMESH_ADMIN_PASSWORD` before the first startup to create a custom
administrator. Existing administrator accounts are never overwritten. For an
existing database with no administrator, restart once with those variables set.
Production startup does not create the development account.

### Production configuration

Set these environment variables through the hosting provider (do not commit a
real `.env` file):

- `PRATHMESH_ENV=production`
- `PRATHMESH_SECRET_KEY` to a long, cryptographically random secret
- `PRATHMESH_ADMIN_EMAIL` and `PRATHMESH_ADMIN_PASSWORD` when creating the first
  administrator
- `PRATHMESH_DATABASE` if the default SQLite location is not suitable

Production startup fails if `PRATHMESH_SECRET_KEY` is missing and enables
secure session cookies. See `.env.example` for the variable names.

## Store, orders, and payments

- Product search and category filters use the database; admins can manage
  products, local image paths, stock, categories, orders, and clients.
- Stock is reserved when an order is placed and restored if the order is
  cancelled. Order items, the chosen payment method, payment status, and an
  internal studio order reference are persisted in SQLite.
- Cash on delivery is recorded as due on delivery. UPI and bank transfer remain
  pending until manually verified by the studio.
- Credit/debit card and net-banking choices are explicitly marked as requiring
  a real payment gateway. They create no charge and remain
  `gateway_not_configured`; the admin cannot mark them paid. This project does
  not collect card/bank credentials, simulate payment success, or include a
  production gateway integration. Configure and implement a real provider
  before accepting online payments.
- Clients register with an email and unique username, log in with either,
  view their profile/orders/requests from the dashboard, and can only edit
  their own requests. Admin responses and their timestamps are saved.

## Admin dashboard

Open `/admin/login` to manage clients, product categories and stock, products,
orders, payment status, client requirements/responses, and the home page
tagline/description. The dashboard shows client, product, order, requirement,
and response totals.

## Database and tests

The app uses SQLite and creates/migrates its tables at startup without deleting
existing records. The database directory is local and ignored by Git.

Run the automated workflow tests with:

```powershell
python -m unittest discover -s tests -v
```

## Images and project structure

All website image references are local under `static/images/`. Image credits,
sources, and license notes are in [IMAGE_SOURCES.md](IMAGE_SOURCES.md). Some
photographs were already supplied with the uploaded project and did not include
author/license metadata; verify redistribution rights before publishing them.

```text
app/
  __init__.py       Flask app, routes, schema setup and safe migrations
  data.py           Studio information and local catalog/gallery image paths
static/
  css/style.css
  js/main.js
  images/           Local website images
templates/          Existing pages and account/admin/store templates
instance/           SQLite database (created locally, not committed)
tests/              Automated store/account workflow tests
run.py
requirements.txt
.env.example
```
