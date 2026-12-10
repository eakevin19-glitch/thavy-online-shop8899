# Thavy Online Shop

A Khmer/English starter e-commerce application for clothing and skincare, with product inventory, admin orders, ABA PayWay checkout integration, and Telegram order notifications.

## Included
- Customer storefront, product detail, cart and checkout
- SQLite database (products, orders, admin accounts)
- Admin product create/edit/delete, price and stock updates
- Order status management and revenue overview
- ABA PayWay Purchase API integration (sandbox/production configuration)
- PayWay callback followed by server-side Check Transaction API verification
- Telegram notifications for COD orders and verified PayWay payments
- Windows launcher and Render deployment blueprint

## Run on Windows
1. Install Python 3.12 or newer.
2. Extract ZIP.
3. Double-click `run_windows.bat`.
4. Open `http://127.0.0.1:5000`.
5. Edit `.env` and change `ADMIN_PASSWORD` and `SECRET_KEY`.
6. Admin: `http://127.0.0.1:5000/admin/login`.

Default local admin is `admin` / `ChangeMe123!` unless changed in `.env` before first run. Change it immediately. The admin record is created only on first database initialization.

## ABA PayWay
The integration follows ABA PayWay's current eCommerce Purchase API:
- Purchase endpoint: `/api/payment-gateway/v1/payments/purchase`
- HMAC-SHA512 + Base64 request hash
- Callback endpoint: `/payway/callback`
- Callback processing verifies status using Check Transaction API before marking an order paid.

Set these in `.env`:
- `PAYWAY_ENV=sandbox` for testing, or `production` only after ABA activates your live credentials
- `PAYWAY_MERCHANT_ID`
- `PAYWAY_API_KEY`

Important:
- This project does not contain or invent your Merchant ID/API Key.
- Your ABA account must be enabled for eCommerce Checkout and the selected payment methods.
- Start with sandbox test transactions. Ask ABA to whitelist your public callback domain if required.
- Only change to `PAYWAY_ENV=production` after successful tests and ABA confirms production credentials.
- Never share API keys in chat or commit `.env` to a public repository.

## Telegram Bot
1. In Telegram, open `@BotFather`, run `/newbot`, and copy the token.
2. Add the bot to your private group or channel. Give it permission to post.
3. Send a message in the group, then obtain the chat ID using `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates`.
4. Put `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`.

## Online hosting (24/7)
1. Push this folder to a private GitHub repository.
2. Create a web service on Render and connect the repository; `render.yaml` is included. The project pins Python 3.12 and uses `/health` as its health-check endpoint.
3. Set `ADMIN_PASSWORD`, PayWay credentials and Telegram variables in the host's environment settings.
4. Set `PAYWAY_ENV=sandbox` first and test checkout.
5. Configure your public HTTPS domain in ABA PayWay's merchant profile/callback settings.
6. After ABA approves production credentials, switch to `production`.

**Persistence note:** SQLite is suitable for local use and small initial deployments. The Render start command uses one Gunicorn worker to reduce SQLite write contention. Render local filesystems are not persistent by default: attach a persistent disk and set `DATABASE_PATH` to a path on that disk, or migrate to managed PostgreSQL before relying on production orders. Do not run multiple web instances against a local SQLite file.

## Security / production checklist
- Replace the default admin password and secret key.
- Use HTTPS only.
- Keep `.env` private.
- Back up the database.
- Configure persistent storage or migrate SQLite to PostgreSQL before scaling.
- Test order cancellation, stock handling, and ABA payment callbacks in sandbox.
- Review local tax, privacy, consumer and payment requirements before launch.

## Currency
Default currency is USD. Set `STORE_CURRENCY=KHR` only if your ABA merchant profile supports KHR and the store's product prices are entered in KHR.


## Vercel deployment note
This repository includes `vercel.json` and `api/index.py` as the Flask serverless entry point. On Vercel, SQLite and uploaded images use `/tmp`, which is temporary and may be reset between function instances/deployments. Use a managed PostgreSQL database and object storage for reliable production orders and uploads; do not rely on SQLite `/tmp` for permanent shop data. Set a strong `SECRET_KEY`, `ADMIN_USERNAME`, and `ADMIN_PASSWORD` in Vercel Environment Variables.
