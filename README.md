# AgriConnect — complete local project

This package preserves the uploaded AgriConnect page. The original HTML, CSS, product-card artwork/emojis, navigation, page structure and existing visual layout are retained. An additive JavaScript integration layer is appended to connect the existing UI to a Flask backend.

## Features

- Existing AgriConnect marketplace UI and page flow.
- Flask REST API and SQLite database.
- Server-side password hashing and login/signup.
- Farmer product listings persisted in SQLite.
- Server-priced consumer orders and order history API.
- Razorpay Standard Checkout integration. UPI is offered through the payment gateway's supported UPI options (UPI Intent on supported mobile browsers and QR on desktop).
- Server-side HMAC signature validation and payment-status confirmation before marking an order PAID.
- Interactive crop-price insight panel with three-month price trend chart.
- Interactive demand forecasting panel with three-month demand chart.
- Smart product recommendations using paid purchase-category history, with popular/recent product fallback for new users.
- Bundled sample CSV for the AI demonstration.

## Important: real UPI payments

The website code is integrated with Razorpay, but it cannot receive real payments until the merchant account is approved/configured and valid API credentials are entered. For an academic demonstration, begin with TEST credentials. Live payments require an eligible merchant account, completed KYC/business setup, HTTPS deployment, and gateway activation. Since this is a student project, involve the responsible adult/project institution or authorized merchant account holder for any live-payment setup. Never put the Razorpay secret in HTML or JavaScript.

The gateway integration hides the deprecated UPI Collect flow. It does not ask customers to type a UPI ID or UPI-linked mobile number. On desktop, Razorpay may show a QR; on supported mobile web, UPI apps can open through Intent. Exact options depend on the merchant account and gateway configuration.

Official reference:
- Razorpay Standard Checkout integration: https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/
- UPI methods and migration guidance: https://razorpay.com/docs/payments/payment-methods/upi/

## Run on Windows

1. Extract the ZIP into a normal folder.
2. Install Python 3.10+.
3. Double-click `run.bat`.
4. The first run creates a virtual environment, installs packages, copies `.env.example` to `.env`, initializes SQLite, and starts Flask.
5. Open http://127.0.0.1:5000

If Windows does not recognize `py`, install Python and enable the Python Launcher. You can also run the commands below in the project folder:

```powershell
py -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
python app.py
```

## Configure Razorpay TEST checkout

1. Create/activate an authorized Razorpay merchant account and obtain TEST API credentials from its dashboard.
2. Open `.env` and replace the placeholder values:
   - `RAZORPAY_KEY_ID=rzp_test_...`
   - `RAZORPAY_KEY_SECRET=...`
3. Stop and restart Flask.
4. Log in as the demo consumer or create a new consumer account, add items, and proceed to checkout.
5. Use only the payment gateway's official test-mode payment instruments while in test mode. Do not enter real banking credentials into a test application.

Demo accounts already displayed in the original login dialog:
- Farmer: `farmer@demo.com` / `farmer123`
- Consumer: `consumer@demo.com` / `consumer123`

For real payments, do not use demo credentials. The merchant account holder must complete the gateway's approval and live-mode process.

## AI price prediction and demand forecasting

`data/market_history.csv` is a **synthetic demonstration dataset**, not official mandi/AGMARKNET records and not real-time market data. It is included so the ML endpoint runs immediately. The API trains RandomForestRegressor models for indicative monthly price and demand estimates for Tomato, Potato, Onion, Rice and Mango.

To make this academically defensible, replace the CSV with a cleaned, licensed dataset from an official market-data source. Keep the column names:
`crop, year, month, price_per_kg, demand_kg`
Then restart the server. Predictions should be evaluated against a held-out time period before being described as accurate.

## API endpoints

- `GET /api/health` — service health
- `POST /api/auth/signup` — create account
- `POST /api/auth/login` — sign in
- `GET /api/products` — product catalogue
- `POST /api/products` — farmer adds a product (Bearer token)
- `POST /api/orders` — create pending order (Bearer token)
- `GET /api/orders` — signed-in user's orders
- `POST /api/payments/create-order` — create Razorpay order (Bearer token)
- `POST /api/payments/verify` — verify signature and captured status (Bearer token)
- `GET /api/ai/forecast?crop=Tomato` — price/demand forecasts
- `GET /api/ai/recommendations?category=All` — purchase-history-aware product recommendations

## Current project limitations to address before deployment

- This is a local development package, not a production-hosted service.
- Add HTTPS, CSRF/rate limiting, stronger session lifecycle controls, database backups, audit logging, server-side inventory reservation, webhook reconciliation, privacy policy, refund/cancellation handling and deployment secrets management before production.
- The original visual frontend uses a local cart and existing UI state. Product/order persistence and payment confirmation are connected through the added API layer. A production multi-user marketplace should move all cart, inventory and order state fully to server-side APIs.
- Payment gateway success is never inferred from the browser alone: the backend checks the signature and confirms the payment is captured with Razorpay before marking the order PAID.
