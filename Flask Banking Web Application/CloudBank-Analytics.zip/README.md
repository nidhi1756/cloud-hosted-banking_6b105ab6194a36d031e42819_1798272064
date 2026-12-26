# CloudBank Analytics

**Cloud-hosted Banking Data Analytics and Reporting System on AWS using EC2, DynamoDB, and IAM Integration.**

> Note: This is an academic banking simulation using simulated money and test accounts only.

## Implemented Modules

- **Landing & Auth (`routes/auth.py`):** Public landing page, registration with Werkzeug password hashing, login with rate limiting and security alerts, CSRF protection, and logout.
- **Customer Dashboard (`routes/dashboard.py`):** Live KPI overview cards (`Total Balance`, `Total Deposits`, `Total Withdrawals`, `Total Transactions`), 6-month Chart.js activity chart, recent transactions list, and `My Account` view (`/account`).
- **Banking Operations (`routes/banking.py`, `services/banking_service.py`):**
  - **Deposit Money (`/deposit`):** Positive decimal validation (stored as integer paise), atomic balance credit, unique transaction/reference IDs, notifications, and idempotency protection.
  - **Withdraw Money (`/withdraw`):** Balance sufficiency enforcement, atomic conditional debit, transaction logging, and duplicate submission protection.
  - **Transfer Money (`/transfer` & `/api/recipient-lookup`):** Recipient verification, self-transfer guard, atomic sender-debit + recipient-credit SQLite transactions with rollback on failure, and dual ledger/notification records.
- **Transaction History (`routes/transactions.py`, `services/transaction_service.py`):** Search by Transaction ID or description, filter by type (`All`, `Deposit`, `Withdrawal`, `Transfer`) and date range, sort newest/oldest, paginate, inspect transaction details modal, and export filtered CSV (`/transactions/export`).
- **Financial Analytics (`routes/analytics.py`, `services/analytics_service.py`):** Transaction trends line chart, spending breakdown doughnut chart, monthly summary bar chart, period/custom date filters, rule-based suspicious activity indicators, and CSV report export (`/analytics/export`).
- **Profile & Notifications (`routes/profile.py`, `services/profile_service.py`, `services/notification_service.py`):** View profile & immutable account info, edit permitted profile details, change password with Werkzeug hashing, and full notification center (`DEPOSIT`, `WITHDRAWAL`, `TRANSFER`, `SECURITY`, `ACCOUNT`) with mark-read, mark-all-read, delete, and live navbar badge counts.

## Project Structure

```text
awsproject/
├── app.py
├── config.py
├── requirements.txt
├── .env.example
├── routes/
│   ├── auth.py
│   ├── dashboard.py
│   ├── banking.py
│   ├── transactions.py
│   ├── analytics.py
│   └── profile.py
├── services/
│   ├── analytics_service.py
│   ├── auth_service.py
│   ├── banking_service.py
│   ├── dashboard_service.py
│   ├── notification_service.py
│   ├── profile_service.py
│   ├── repository.py
│   └── transaction_service.py
├── templates/
│   ├── layouts/app_shell.html
│   ├── partials/_brand_logo.html
│   ├── index.html
│   ├── login.html
│   ├── register.html
│   ├── forgot_password.html
│   ├── dashboard.html
│   ├── account.html
│   ├── deposit.html
│   ├── withdraw.html
│   ├── transfer.html
│   ├── transactions.html
│   ├── analytics.html
│   ├── profile.html
│   └── notifications.html
├── static/
│   ├── css/
│   ├── js/
│   └── images/
└── tests/
```

## Setup & Run (Local)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

## Run Automated Tests

```powershell
.venv\Scripts\python.exe -m pytest -v
```
