# Login Monitor (CET322 Track D)

Login attempts to this small web app are recorded in PostgreSQL, and usernames or IP addresses with
5 or more failed attempts in 10 minutes are flagged on a dashboard.

- `app.py` - Flask app (login page, attempt logging, dashboard, `/health`)
- `templates/` - HTML pages
- `requirements.txt` - Python libraries
- `deploy/` - systemd unit, Nginx site and example settings for the VM
- `docs/stage1-vm.md` - step-by-step Stage 1 install guide (Ubuntu 24.04 VM on VMware Workstation)

Test account created on first start: `admin` / `Admin@123` (change with `SEED_USERNAME` / `SEED_PASSWORD`).

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST` | `localhost` | PostgreSQL address (Stage 4: the VM's IP) |
| `DB_PORT` | `5432` | PostgreSQL port |
| `DB_NAME` | `loginmonitor` | Database name |
| `DB_USER` | `loginmon` | Database user |
| `DB_PASSWORD` | `loginmon` | Database password |
| `SECRET_KEY` | dev value | Flask session key, set a random value |
| `FAIL_LIMIT` | `5` | Failures needed to flag |
| `WINDOW_MINUTES` | `10` | Time window for counting failures |
