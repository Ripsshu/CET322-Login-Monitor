# Stage 1 Installation Guide: Login Monitor on an Ubuntu VM

*CET322 Cloud Computing, Track D (Login Monitor)*

## About this guide

This guide explains, step by step, how to install the **Login Monitor** web application on a single Ubuntu virtual machine (VM). Anyone following it should end up with the same working system. Every step shows the exact command to type and a screenshot of the output we got when we did it.

**What the app does:** every login attempt (right or wrong) is saved in a PostgreSQL database. Any username or IP address with **5 or more failed attempts in 10 minutes** is shown as **FLAGGED** on a dashboard.

### How the pieces fit together

```
 Browser (Windows host)
        |
        |  http://192.168.67.131  (port 80)
        v
 +------------------- Ubuntu VM -------------------+
 |  Nginx  (web server, port 80)                   |
 |     |  passes requests to                       |
 |     v                                           |
 |  Gunicorn + Flask app  (127.0.0.1:8000)         |
 |     |  reads/writes                             |
 |     v                                           |
 |  PostgreSQL database "loginmonitor" (port 5432) |
 +-------------------------------------------------+
```

| Part | Software | Job |
|---|---|---|
| Web server / reverse proxy | Nginx | Receives browser requests on port 80 and forwards them to the app |
| Application server | Gunicorn | Runs the Python app and keeps it running |
| Application | Flask (Python) | Login page, records attempts, dashboard |
| Database | PostgreSQL | Stores every login attempt |
| Service manager | systemd | Starts the app automatically at boot and restarts it if it crashes |

### The setup we used

| Item | Value |
|---|---|
| Host computer | Windows 11 |
| Virtualisation software | VMware Workstation |
| Guest operating system | Ubuntu 24.04 LTS (64-bit) |
| VM hostname | `shu-cloud-server-1` |
| Ubuntu user | `shu` |
| VM network | NAT (VMware default), adapter `ens33` |
| VM IP address | `192.168.67.131` (yours will probably be different) |
| Database name / user | `loginmonitor` / `loginmon` |
| App folder on the VM | `/opt/login-monitor` |
| App settings file | `/etc/login-monitor.env` |

> **Important:** wherever this guide shows `192.168.67.131`, use **your own VM's IP address** (Step 5 shows how to find it). Wherever it shows `shu`, use **your own Ubuntu username**.

### Before you start

You need:

1. A working Ubuntu 24.04 VM in VMware Workstation (any VM software works, but the screenshots are from VMware). Give it at least 2 GB RAM, 2 CPUs and 20 GB disk. Leave the network adapter on **NAT**.
2. The project zip file `login-monitor.zip`, saved on the Windows host (we saved it in `D:\downloads`).
3. Internet access inside the VM (to install packages).

**How to type commands:** open the **Terminal** app inside Ubuntu. Type (or paste) each grey box, press **Enter**, and wait for the prompt (`shu@shu-cloud-server-1:~$`) to come back before typing the next one. When Ubuntu asks for your password after `sudo`, type it and press **Enter**. Nothing appears on screen while you type the password. That is normal.

**If a command shows a long screen ending in `(END)` or `lines 1-15`**, press **q** to get back to the prompt.

---

## Step 1. Install Nginx and check it is running

Nginx is the web server that will receive requests from the browser. Install it (if it is already installed, this does no harm):

```bash
sudo apt update
sudo apt install -y nginx
```

Check that it is running:

```bash
sudo systemctl status nginx
```

**What you should see:** a green dot and `Active: active (running)`. Press **q** to exit.

![Nginx is active (running)](images/01-nginx-status.png)

Now ask Nginx for its home page from inside the VM:

```bash
curl localhost
```

**What you should see:** HTML code printed on the screen. On a fresh install this is the "Welcome to nginx!" page. Our VM already had an old web page from a previous lab, which is fine: any HTML means Nginx is answering.

![curl localhost returns HTML, so Nginx is serving pages](images/02-curl-localhost.png)

---

## Step 2. Install PostgreSQL and the Python tools

```bash
sudo apt install -y postgresql python3-venv python3-pip unzip
```

- `postgresql` is the database.
- `python3-venv` and `python3-pip` let us create a private Python environment and install the app's libraries.
- `unzip` opens the project zip file.

Check the database service:

```bash
sudo systemctl status postgresql
```

**What you should see:** `Active: active (exited)`. This is **normal** for PostgreSQL on Ubuntu: this service is only a "launcher" and the real database runs as a separate background service. Press **q** to exit.

![PostgreSQL service is active (exited), which is normal](images/03-postgres-status.png)

---

## Step 3. Create the database and the database user

Create a database user called `loginmon` with a password, then a database called `loginmonitor` owned by that user:

```bash
sudo -u postgres psql -c "CREATE USER loginmon WITH PASSWORD 'ChangeThisPassword';"
sudo -u postgres psql -c "CREATE DATABASE loginmonitor OWNER loginmon;"
```

**What you should see:** `CREATE ROLE`, then `CREATE DATABASE`.

> You can choose a different password instead of `ChangeThisPassword`. If you do, remember it: you will need it again in Step 8.

Test that the new user can log in to the new database:

```bash
psql -h localhost -U loginmon -d loginmonitor -c "SELECT 1;"
```

When it asks `Password for user loginmon:`, type the password from above (nothing shows while typing) and press **Enter**.

**What you should see:** a small table containing `1` and `(1 row)`. This proves the database and user work.

![Database user and database created, and the login test returns 1](images/04-create-db.png)

---

## Step 4. Find the VM's IP address

```bash
ip a
```

Look for the network adapter called **`ens33`** (in VirtualBox it may be called `enp0s3` or `enp0s8`). The number after `inet` and before `/24` is the VM's IP address. In our case it is **`192.168.67.131`** (marked in red below).

Ignore `lo` (127.0.0.1), `docker0` and `br-...` adapters.

![ip a output: the VM address on ens33 is 192.168.67.131](images/05-ip-a.png)

Write your IP address down. You will use it in Steps 5 and 11.

---

## Step 5. Copy the app files from Windows to the VM

The VM window does not support copy and paste of files, so we copy the zip over the network with `scp` (secure copy). This needs the SSH server running on the VM.

**5a. On the VM**, install and start the SSH server:

```bash
sudo apt install -y openssh-server
sudo systemctl enable --now ssh
```

**5b. On Windows**, open **PowerShell** (press the Windows key, type `PowerShell`, press **Enter**). Go to the folder that contains the zip and check it is there:

```powershell
cd D:\downloads
dir login-monitor*
```

You should see `login-monitor.zip` listed. Now copy it to the VM's home folder (replace the user and IP with yours):

```powershell
scp -o StrictHostKeyChecking=accept-new login-monitor.zip shu@192.168.67.131:~
```

Type your **Ubuntu** password when asked (nothing shows while typing) and press **Enter**.

**What you should see:** `login-monitor.zip  100%`.

> **Why the `-o StrictHostKeyChecking=accept-new` part?** The first time you connect, SSH asks "Are you sure you want to continue connecting (yes/no)?". Our first attempt failed because VMware was holding the keyboard and the answer was not accepted (you can see this in the screenshot). The `-o ...accept-new` option answers "yes" automatically for a new machine, so the copy goes straight to the password prompt.

![scp copies login-monitor.zip to the VM (100%)](images/06-scp.png)

---

## Step 6. Unzip the files on the VM

Back in the **Ubuntu terminal**:

```bash
unzip ~/login-monitor.zip -d ~
ls ~
```

**What you should see:** a list of extracted files (`app.py`, `requirements.txt`, `README.md`, and the folders `deploy/`, `templates/`, `docs/`).

![The zip is unzipped into the home folder](images/07-unzip.png)

What is in the project:

| File / folder | What it is |
|---|---|
| `app.py` | The Flask web application |
| `requirements.txt` | The Python libraries the app needs (Flask, Gunicorn, psycopg2) |
| `templates/` | The HTML pages (login page and dashboard) |
| `deploy/login-monitor.env.example` | Example settings file |
| `deploy/login-monitor.service` | systemd service file (auto-start) |
| `deploy/nginx-login-monitor.conf` | Nginx site file |
| `docs/` | Documentation |

---

## Step 7. Move the app to /opt and install its Python libraries

`/opt` is the usual place for extra applications on Linux. Create the folder and copy the files into it:

```bash
sudo mkdir -p /opt/login-monitor
cd ~
sudo cp -r app.py requirements.txt README.md deploy templates docs /opt/login-monitor/
cd /opt/login-monitor
```

Your prompt now ends in `/opt/login-monitor$`.

Create a Python virtual environment (a private Python installation just for this app) and install the libraries into it:

```bash
sudo python3 -m venv venv
sudo venv/bin/pip install -r requirements.txt
```

**What you should see:** the last line starts with `Successfully installed ...` and lists `flask`, `gunicorn` and `psycopg2-binary`.

---

## Step 8. Create the settings file

The app reads its settings (database name, password, etc.) from `/etc/login-monitor.env`. Copy the example file there and open it in the `nano` text editor:

```bash
sudo cp deploy/login-monitor.env.example /etc/login-monitor.env
sudo nano /etc/login-monitor.env
```

![The settings file /etc/login-monitor.env open in nano](images/08-env-file.png)

What each setting means:

| Setting | Meaning |
|---|---|
| `DB_HOST`, `DB_PORT` | Where the database is. `localhost` / `5432` because it is on the same VM |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Must match what you created in Step 3 |
| `SECRET_KEY` | Used to protect login sessions. Replace it with any long random text |
| `FAIL_LIMIT`, `WINDOW_MINUTES` | Flag after 5 failures within 10 minutes |
| `SEED_USERNAME`, `SEED_PASSWORD` | The test account the app creates the first time it starts (`admin` / `Admin@123`) |

- If you chose a different database password in Step 3, change `DB_PASSWORD=` to that password.
- Change `SECRET_KEY=` to any long random text.
- Use the arrow keys to move around.

**Save and exit:** press **Ctrl + O**, then **Enter** (save), then **Ctrl + X** (exit).

---

## Step 9. Run the app as a service (auto-start)

The file `deploy/login-monitor.service` tells systemd to run the app with Gunicorn on `127.0.0.1:8000`, start it when the VM boots, and restart it if it crashes. Install it and start the app:

```bash
sudo cp deploy/login-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now login-monitor
sudo systemctl status login-monitor
```

- `daemon-reload` makes systemd read the new file.
- `enable --now` starts the app now **and** at every boot.

**What you should see:** `Active: active (running)` and `Main PID: ... (gunicorn)`. Press **q** to exit.

![login-monitor service is active (running) under Gunicorn](images/09-service-status.png)

Check the app answers directly (before Nginx is connected):

```bash
curl -s 127.0.0.1:8000 | head -5
```

**What you should see:** a few lines of HTML with `Redirecting...` to `/login`. This is correct: the home page sends you to the login page, which proves the app is running and connected to the database.

![The app on port 8000 answers with a redirect to /login](images/10-curl-app.png)

---

## Step 10. Connect Nginx to the app

Now we tell Nginx to forward browser requests on port 80 to the app on port 8000 (this is called a **reverse proxy**):

```bash
sudo cp deploy/nginx-login-monitor.conf /etc/nginx/sites-available/login-monitor
sudo ln -s /etc/nginx/sites-available/login-monitor /etc/nginx/sites-enabled/
sudo rm /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
```

- Line 1 copies our site file into Nginx's list of available sites.
- Line 2 turns the site on (a shortcut in `sites-enabled`).
- Line 3 turns off the default "Welcome to nginx!" site. It does not delete any files; old pages stay in `/var/www/html`.
- Line 4 checks the configuration for mistakes.
- Line 5 applies the change without stopping Nginx.

**What you should see:** `syntax is ok` and `test is successful`.

![nginx -t: syntax is ok, test is successful](images/11-nginx-config.png)

---

## Step 11. Test it from the Windows browser

On Windows, open a browser and go to (with your VM's IP):

```
http://192.168.67.131
```

**What you should see:** the Login Monitor **Sign in** page. The browser says "Not secure" because we use plain HTTP, which is expected for this stage.

![The login page opened from the Windows browser at http://192.168.67.131/login](images/12-login-page.png)

Sign in with the test account **`admin`** / **`Admin@123`**. The dashboard opens and shows your successful login, with your Windows computer's IP address (on VMware NAT this is `192.168.67.1`).

![Dashboard after the first successful login](images/13-dashboard.png)

### Test the flagging feature

1. Click **Log out**.
2. Try to sign in **5 times with a wrong password** (any username).
3. Sign in again with `admin` / `Admin@123`.

**What you should see:** `5 failed attempts`, `1 flags right now`, and your IP address listed under **Flagged IP addresses** with a red **FLAGGED** badge.

![After 5 failed logins, IP 192.168.67.1 is FLAGGED](images/14-flagged.png)

**Stage 1 is working.** Nginx, Gunicorn, Flask and PostgreSQL are all running on one VM.

---

## Step 12 (optional). Apply the "Bastion" design update

We later updated the look of the app (new dark "Bastion · Login Threat Monitor" design). Only the 3 HTML files in `templates/` changed; the app code, database, Nginx and service stay the same.

**12a. On Windows**, copy the new zip to the VM:

```powershell
scp -o StrictHostKeyChecking=accept-new D:\downloads\login-monitor.zip shu@192.168.67.131:~
```

**12b. On the VM**, unzip it into its own folder and check the templates are there:

```bash
rm -rf ~/lm-new
mkdir ~/lm-new
unzip -o ~/login-monitor.zip -d ~/lm-new
ls ~/lm-new/templates
```

**What you should see:** `base.html  dashboard.html  login.html`.

![The new templates are unzipped into ~/lm-new](images/15-redesign-unzip.png)

**12c.** Back up the old templates, copy in the new ones and restart the app:

```bash
sudo cp -r /opt/login-monitor/templates /opt/login-monitor/templates.bak
sudo cp ~/lm-new/templates/*.html /opt/login-monitor/templates/
sudo systemctl restart login-monitor
sudo systemctl status login-monitor --no-pager
```

Look for `active (running)`, then open `http://192.168.67.131` and press **Ctrl + F5** to reload the page.

**To undo** (go back to the old design):

```bash
sudo rm -rf /opt/login-monitor/templates
sudo mv /opt/login-monitor/templates.bak /opt/login-monitor/templates
sudo systemctl restart login-monitor
```

---

## Common problems and fixes

| Problem | Fix |
|---|---|
| Browser says "can't be reached" / times out | Check the IP with `ip a`. Check Nginx: `sudo systemctl status nginx`. Make sure the VM is running and its network is NAT. |
| Browser shows **502 Bad Gateway** | Nginx works but the app does not. Run `sudo systemctl status login-monitor` and `sudo journalctl -u login-monitor -n 50` to see the error. Usually a wrong password in `/etc/login-monitor.env`; fix it, then `sudo systemctl restart login-monitor`. |
| Still see "Welcome to nginx!" or an old page | You skipped `sudo rm /etc/nginx/sites-enabled/default` or the reload. Run both lines again. |
| `sudo nginx -t` shows an error | Read the line number in the message. Copy the site file again (Step 10, line 1). |
| `scp` asks yes/no and does not accept the answer | Use the `-o StrictHostKeyChecking=accept-new` version from Step 5. If PowerShell will not take any keys, press **Ctrl + Alt** to release the keyboard from VMware, click in PowerShell and try again. |
| `ssh: connect to host ... Connection refused` | The SSH server is not running on the VM. Do Step 5a. |
| `psql: password authentication failed` | The password does not match Step 3. Reset it: `sudo -u postgres psql -c "ALTER USER loginmon WITH PASSWORD 'NewPassword';"` and update `DB_PASSWORD` in `/etc/login-monitor.env`. |
| `unzip: command not found` | `sudo apt install -y unzip` |
| `Could not get lock /var/lib/dpkg/lock-frontend` | Ubuntu is installing updates in the background. Wait a few minutes and try again. |

---

## Quick reference

| Task | Command |
|---|---|
| Restart the app | `sudo systemctl restart login-monitor` |
| See app status | `sudo systemctl status login-monitor` |
| See app logs | `sudo journalctl -u login-monitor -n 50` |
| Restart Nginx | `sudo systemctl reload nginx` |
| Nginx logs | `/var/log/nginx/login-monitor.access.log` and `login-monitor.error.log` |
| Look inside the database | `psql -h localhost -U loginmon -d loginmonitor -c "SELECT * FROM login_attempts ORDER BY id DESC LIMIT 10;"` |
| Edit settings | `sudo nano /etc/login-monitor.env`, then restart the app |
| App address | `http://<VM-IP>` (ours: `http://192.168.67.131`) |
| Test account | `admin` / `Admin@123` |
