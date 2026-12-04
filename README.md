# EstateAxis Property Management

A Flask and SQLAlchemy property listing application with customer, seller, and administrator workflows.

## Run locally on Windows

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Open `http://127.0.0.1:5000` in a browser. The default SQLite database is stored at `instance/estateaxis.db`. Create a customer or seller account from `/register`; set `DATABASE_URL` to a PostgreSQL connection string when deploying or restoring an existing PostgreSQL database.

## Create the first administrator

Set `SETUP_ADMIN_TOKEN`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD` in the environment, start the app, then run:

```powershell
Invoke-WebRequest -Method Post -Uri http://127.0.0.1:5000/setup-admin -Headers @{"X-Setup-Token" = "your-setup-token"}
```

The setup endpoint is disabled unless `SETUP_ADMIN_TOKEN` is configured. Remove or rotate the token after creating the administrator.

## Main workflows

- Customers can register, browse verified available properties, search, and place one booking per property.
- Sellers can register and submit listings for administrator review.
- Administrators can verify or delete listings and inspect users, bookings, messages, and statistics.
- Uploaded images are limited to common image formats and 5 MB.
