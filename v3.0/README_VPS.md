# VPS Deployment Guide - Leave Management System

Complete deployment guide for **conge.etoileformation.com**

This guide explains how to deploy the Leave Management System on your VPS with Ubuntu Server.

**Perfect for:** DigitalOcean, Linode, AWS EC2, OVH, Vultr, or any VPS provider

## 🚀 Quick Overview

You will:
1. Set up Ubuntu Server (20.04/22.04 LTS)
2. Install required software (Python 3.11, PostgreSQL, Nginx)
3. Configure PostgreSQL database
4. Deploy the Django application
5. Set up Gunicorn as application server
6. Configure Nginx as reverse proxy
7. Secure with Let's Encrypt SSL certificate
8. Set up automatic backups

**Estimated time:** 45-60 minutes
**Domain:** conge.etoileformation.com

---

## 📋 Prerequisites

### What You Need
- Ubuntu Server 20.04 or 22.04 LTS VPS
- Root or sudo access to your VPS
- Domain name: **conge.etoileformation.com** (DNS already pointed to your VPS IP)
- At least 1GB RAM (2GB recommended)
- 20GB disk space minimum
- SSH access to your VPS

### DNS Configuration Check
Before starting, ensure your domain DNS is configured:
```bash
# Check if domain points to your VPS IP
nslookup conge.etoileformation.com
# OR
dig conge.etoileformation.com
```

The A record should point to your VPS IP address.


---

## 🔧 PART 1: Initial VPS Setup

### Step 1.1: Connect to Your VPS

```bash
# Connect via SSH (from your local machine)
ssh root@YOUR_VPS_IP_ADDRESS

# Or if you have a non-root user:
ssh your_username@YOUR_VPS_IP_ADDRESS
```

### Step 1.2: Update System and Install Essential Packages

```bash
# Update package lists
sudo apt update

# Upgrade all packages
sudo apt upgrade -y

# Install essential tools
sudo apt install -y build-essential curl wget git vim software-properties-common ufw
```

### Step 1.3: Create Application User (Recommended for Security)

```bash
# Create a dedicated user for the application
sudo adduser deploy

# Add to sudo group
sudo usermod -aG sudo deploy

# Switch to new user
su - deploy
```

**For the rest of this guide, you'll use the `deploy` user.**

### Step 1.4: Configure Firewall

```bash
# Allow SSH (CRITICAL: Do this first!)
sudo ufw allow OpenSSH
sudo ufw allow 22/tcp

# Allow HTTP and HTTPS
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp

# Enable firewall
sudo ufw enable

# Check status
sudo ufw status

# Expected output:
# Status: active
# To                         Action      From
# --                         ------      ----
# 22/tcp                     ALLOW       Anywhere
# 80/tcp                     ALLOW       Anywhere
# 443/tcp                    ALLOW       Anywhere
```

**⚠️ IMPORTANT:** Make sure SSH is allowed before enabling UFW, or you'll lock yourself out!


---

## 🐍 PART 2: Install Python 3.11

### 1. Web Server Configuration

**Render uses:** Built-in web service
**VPS needs:** Nginx + Gunicorn (or Apache + mod_wsgi)

### 2. Process Management

**Render uses:** Automatic process management
**VPS needs:** Systemd or Supervisor to keep Gunicorn running

### 3. Static Files

**Render uses:** WhiteNoise (already configured)
**VPS can use:** 
- **Option A:** Keep WhiteNoise (easier, no changes needed)
- **Option B:** Nginx to serve static files directly (better performance)

### 4. Database

**Render uses:** Managed PostgreSQL
**VPS needs:** 
- Install PostgreSQL on VPS, OR
- Use external managed database (AWS RDS, DigitalOcean Managed DB, etc.)

### 5. Environment Variables

**Render uses:** Dashboard environment variables
**VPS needs:** 
- `.env` file (use python-decouple)
- System environment variables
- Or export in systemd service file

---

## VPS Deployment Steps

### Prerequisites

- Ubuntu 20.04/22.04 LTS (or similar Linux distribution)
- Root or sudo access
- Domain name (optional but recommended)

---

## Step 1: Initial Server Setup

```bash
# Update system packages
sudo apt update && sudo apt upgrade -y

# Install required packages
sudo apt install -y python3.11 python3.11-venv python3-pip postgresql postgresql-contrib nginx git
```

---

## Step 2: PostgreSQL Setup

```bash
# Switch to postgres user
sudo -u postgres psql

# Create database and user (in psql prompt)
CREATE DATABASE leave_management_db;
CREATE USER leave_user WITH PASSWORD 'your_secure_password';
ALTER ROLE leave_user SET client_encoding TO 'utf8';
ALTER ROLE leave_user SET default_transaction_isolation TO 'read committed';
ALTER ROLE leave_user SET timezone TO 'UTC';
GRANT ALL PRIVILEGES ON DATABASE leave_management_db TO leave_user;
\q
```

---

## Step 3: Application Setup

```bash
# Create application directory
sudo mkdir -p /var/www/leave_management
cd /var/www/leave_management

# Clone your repository
sudo git clone https://github.com/sedki-boussif/leaves_management_system.git .
cd v3.0

# Create virtual environment
sudo python3.11 -m venv venv
source venv/bin/activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
pip install python-decouple  # If not in requirements.txt
```

---

## Step 4: Environment Configuration

Create `/var/www/leave_management/v3.0/.env`:

```bash
sudo nano /var/www/leave_management/v3.0/.env
```

Add the following:

```env
# Django Settings
SECRET_KEY=your-secret-key-here-generate-a-long-random-string
DEBUG=False
ALLOWED_HOSTS=your-domain.com,www.your-domain.com,your-vps-ip

# Database
DATABASE_URL=postgresql://leave_user:your_secure_password@localhost:5432/leave_management_db

# Optional: Email settings for notifications
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password
```

**Generate SECRET_KEY:**
```bash
python3 -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
```

---

## Step 5: Update settings.py for VPS

The current `settings.py` works with Render. For VPS, ensure these settings:

```python
# Add python-decouple import if not present
from decouple import config

# Update ALLOWED_HOSTS to read from .env
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='localhost').split(',')

# Database - keep as is (already uses DATABASE_URL)
DATABASES = {
    'default': dj_database_url.config(
        default='postgresql://leave_user:@localhost:5432/leave_db',
        conn_max_age=600,
        conn_health_checks=True,
    )
}

# Static files - for WhiteNoise (no changes needed)
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATIC_URL = '/static/'

# Media files (if you add file uploads later)
MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_URL = '/media/'

# Security settings for production
SECURE_SSL_REDIRECT = True  # Only if using HTTPS
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
```

---

## Step 6: Database Migration and Setup

```bash
cd /var/www/leave_management/v3.0
source venv/bin/activate

# Run migrations
python manage.py migrate

# Collect static files
python manage.py collectstatic --noinput

# Populate holidays
python manage.py populate_tunisia_holidays

# Create superuser (interactive)
python manage.py createsuperuser

# Or use the build.sh script logic to create default users
python manage.py shell << EOF
from leave_management.models import User

# Create admin user
if not User.objects.filter(username='admin').exists():
    User.objects.create_superuser(
        username='admin',
        email='admin@example.com',
        password='admin123',
        role='HR',
        leave_entitlement=30
    )

# Create HR user
if not User.objects.filter(username='rh_admin').exists():
    User.objects.create_user(
        username='rh_admin',
        email='rh@example.com',
        password='rh123456',
        role='HR',
        is_staff=True,
        leave_entitlement=30
    )

# Create CEO user
if not User.objects.filter(username='ceo_admin').exists():
    User.objects.create_user(
        username='ceo_admin',
        email='ceo@example.com',
        password='ceo123456',
        role='CEO',
        is_staff=True,
        leave_entitlement=30
    )
EOF

# Set proper permissions
sudo chown -R www-data:www-data /var/www/leave_management
sudo chmod -R 755 /var/www/leave_management
```

---

## Step 7: Gunicorn Configuration

Create systemd service file:

```bash
sudo nano /etc/systemd/system/leave_management.service
```

Add:

```ini
[Unit]
Description=Leave Management Gunicorn daemon
After=network.target

[Service]
User=www-data
Group=www-data
WorkingDirectory=/var/www/leave_management/v3.0
Environment="PATH=/var/www/leave_management/v3.0/venv/bin"
EnvironmentFile=/var/www/leave_management/v3.0/.env
ExecStart=/var/www/leave_management/v3.0/venv/bin/gunicorn \
    --workers 3 \
    --bind unix:/var/www/leave_management/v3.0/gunicorn.sock \
    leave_management_project.wsgi:application

[Install]
WantedBy=multi-user.target
```

**Enable and start service:**

```bash
sudo systemctl daemon-reload
sudo systemctl start leave_management
sudo systemctl enable leave_management
sudo systemctl status leave_management
```

---

## Step 8: Nginx Configuration

### Option A: With WhiteNoise (Simpler)

```bash
sudo nano /etc/nginx/sites-available/leave_management
```

Add:

```nginx
server {
    listen 80;
    server_name your-domain.com www.your-domain.com;

    client_max_body_size 4G;

    location = /favicon.ico { access_log off; log_not_found off; }

    # Proxy to Gunicorn (WhiteNoise handles static files)
    location / {
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_pass http://unix:/var/www/leave_management/v3.0/gunicorn.sock;
    }
}
```

### Option B: Nginx Serves Static Files (Better Performance)

```nginx
server {
    listen 80;
    server_name your-domain.com www.your-domain.com;

    client_max_body_size 4G;

    # Static files
    location /static/ {
        alias /var/www/leave_management/v3.0/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    # Media files (if you add file uploads)
    location /media/ {
        alias /var/www/leave_management/v3.0/media/;
        expires 30d;
    }

    location = /favicon.ico { access_log off; log_not_found off; }

    # Proxy to Gunicorn
    location / {
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_pass http://unix:/var/www/leave_management/v3.0/gunicorn.sock;
    }
}
```

**For Option B, update settings.py:**
- Remove WhiteNoise from MIDDLEWARE
- Comment out `STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'`

**Enable Nginx site:**

```bash
sudo ln -s /etc/nginx/sites-available/leave_management /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

---

## Step 9: SSL Certificate (HTTPS)

**Using Let's Encrypt (Free):**

```bash
# Install Certbot
sudo apt install certbot python3-certbot-nginx -y

# Get SSL certificate
sudo certbot --nginx -d your-domain.com -d www.your-domain.com

# Auto-renewal is set up automatically
sudo certbot renew --dry-run
```

---

## Step 10: Firewall Configuration

```bash
# Allow OpenSSH, HTTP, and HTTPS
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
sudo ufw status
```

---

## Code Changes Summary

## 🐍 PART 2: Install Python 3.11

Ubuntu Server 22.04 comes with Python 3.10. Let's install Python 3.11:

```bash
# Add deadsnakes PPA for Python 3.11
sudo add-apt-repository ppa:deadsnakes/ppa -y
sudo apt update

# Install Python 3.11 and required packages
sudo apt install -y python3.11 python3.11-venv python3.11-dev python3-pip

# Verify installation
python3.11 --version
```

**Expected output:** `Python 3.11.x`

---

## 🗄️ PART 3: Install and Configure PostgreSQL

### Step 3.1: Install PostgreSQL

```bash
# Install PostgreSQL
sudo apt install -y postgresql postgresql-contrib libpq-dev

# Start PostgreSQL service
sudo systemctl start postgresql
sudo systemctl enable postgresql

# Check status
sudo systemctl status postgresql
```

**Expected:** `active (running)` in green

### Step 3.2: Create Database and User

```bash
# Switch to postgres user
sudo -i -u postgres

# Open PostgreSQL prompt
psql
```

**In the PostgreSQL prompt (postgres=#), run:**

```sql
-- Create database
CREATE DATABASE leave_management_db;

-- Create user with password
CREATE USER leave_user WITH PASSWORD 'SecurePassword123!';

-- Set encoding and timezone
ALTER ROLE leave_user SET client_encoding TO 'utf8';
ALTER ROLE leave_user SET default_transaction_isolation TO 'read committed';
ALTER ROLE leave_user SET timezone TO 'UTC';

-- Grant privileges
GRANT ALL PRIVILEGES ON DATABASE leave_management_db TO leave_user;

-- Exit psql
\q
```

```bash
# Exit from postgres user
exit
```

### Step 3.3: Test Database Connection

```bash
# Test connection (should prompt for password)
psql -U leave_user -d leave_management_db -h localhost -W
```

**Enter password:** `SecurePassword123!`

**If connected successfully, you'll see:** `leave_management_db=>`

**Exit:** `\q`

---

## 📦 PART 4: Install and Configure Nginx

```bash
# Install Nginx
sudo apt install -y nginx

# Start and enable Nginx
sudo systemctl start nginx
sudo systemctl enable nginx

# Check status
sudo systemctl status nginx
```

**Test:** Open browser and go to your server IP. You should see "Welcome to nginx!"

**For VirtualBox:** Find your VM IP with:
```bash
ip addr show
# Look for inet address (e.g., 192.168.1.100)
```

---

## 🚀 PART 5: Deploy the Application

### Step 5.1: Create Application Directory

```bash
# Create directory
sudo mkdir -p /var/www/leave_management

# Change ownership to your user
sudo chown -R $USER:$USER /var/www/leave_management

# Navigate to directory
cd /var/www/leave_management
```

### Step 5.2: Clone the Repository

```bash
# Clone from GitHub
git clone https://github.com/sedki-boussif/leaves_management_system.git .

# Navigate to v3.0
cd v3.0

# Verify files
ls -la
```

**You should see:** manage.py, requirements.txt, leave_management/, etc.

### Step 5.3: Create Virtual Environment

```bash
# Create virtual environment
python3.11 -m venv venv

# Activate virtual environment
source venv/bin/activate

# Your prompt should change to show (venv)
```

### Step 5.4: Install Python Dependencies

```bash
# Upgrade pip
pip install --upgrade pip

# Install all requirements
pip install -r requirements.txt

# Install additional packages for VPS
pip install python-decouple gunicorn psycopg2-binary
```

**This will take a few minutes.**

### Step 5.5: Create Environment File

```bash
# Create .env file
nano .env
```

**Add the following (press Ctrl+O to save, Ctrl+X to exit):**

```env
# Django Settings
SECRET_KEY=django-insecure-change-this-to-a-long-random-string-50-characters
DEBUG=False
ALLOWED_HOSTS=localhost,127.0.0.1,your-server-ip

# Database (change password to match what you set earlier)
DATABASE_URL=postgresql://leave_user:SecurePassword123!@localhost:5432/leave_management_db

# Optional: Email settings
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
```

**Generate a SECRET_KEY:**
```bash
python3 -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
```

**Copy the output and replace the SECRET_KEY value in .env**

**For VirtualBox, find your VM IP:**
```bash
hostname -I
# Add this IP to ALLOWED_HOSTS, e.g., ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.100
```

### Step 5.6: Update settings.py for Environment Variables

```bash
nano leave_management_project/settings.py
```

**Add at the top (after other imports):**

```python
from decouple import config, Csv
```

**Find and replace ALLOWED_HOSTS line:**

```python
# OLD:
# ALLOWED_HOSTS = ['*']  # or similar

# NEW:
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='localhost,127.0.0.1', cast=Csv())
```

**Find and replace SECRET_KEY line:**

```python
# OLD:
# SECRET_KEY = 'django-insecure-...'

# NEW:
SECRET_KEY = config('SECRET_KEY', default='django-insecure-default-key')
```

**Find and replace DEBUG:**

```python
# OLD:
# DEBUG = True

# NEW:
DEBUG = config('DEBUG', default=False, cast=bool)
```

**Save and exit (Ctrl+O, Enter, Ctrl+X)**

### Step 5.7: Run Database Migrations

```bash
# Make sure virtual environment is activated
source venv/bin/activate

# Run migrations
python manage.py migrate

# Create static files directory
python manage.py collectstatic --noinput

# Populate Tunisia holidays
python manage.py populate_tunisia_holidays
```

**Expected:** You'll see migration operations and "Applying..." messages.

### Step 5.8: Create Admin Users

```bash
# Create superuser (interactive)
python manage.py createsuperuser

# Follow prompts:
# Username: admin
# Email: admin@example.com
# Password: (choose a strong password)
# Password (again): (same password)
```

**Or use automated script:**

```bash
python manage.py shell << 'EOF'
from leave_management.models import User

# Create admin user
if not User.objects.filter(username='admin').exists():
    User.objects.create_superuser(
        username='admin',
        email='admin@example.com',
        password='Admin123!',
        role='HR',
        leave_entitlement=30
    )
    print("✓ Admin user created")

# Create HR user
if not User.objects.filter(username='rh_admin').exists():
    User.objects.create_user(
        username='rh_admin',
        email='rh@example.com',
        password='RH123!',
        role='HR',
        is_staff=True,
        leave_entitlement=30
    )
    print("✓ HR user created")

# Create CEO user
if not User.objects.filter(username='ceo_admin').exists():
    User.objects.create_user(
        username='ceo_admin',
        email='ceo@example.com',
        password='CEO123!',
        role='CEO',
        is_staff=True,
        leave_entitlement=30
    )
    print("✓ CEO user created")
EOF
```

### Step 5.9: Test the Application

```bash
# Test with Django development server
python manage.py runserver 0.0.0.0:8000
```

**Open browser and go to:**
- VirtualBox: `http://192.168.x.x:8000/etoile-formation-conge/`
- VPS: `http://your-server-ip:8000/etoile-formation-conge/`

**If it works, press Ctrl+C to stop the server.**

---

## ⚙️ PART 6: Configure Gunicorn

### Step 6.1: Test Gunicorn

```bash
# Make sure you're in /var/www/leave_management/v3.0
cd /var/www/leave_management/v3.0
source venv/bin/activate

# Test Gunicorn
gunicorn --bind 0.0.0.0:8000 leave_management_project.wsgi:application
```

**Test in browser:** `http://your-ip:8000/etoile-formation-conge/`

**If it works, press Ctrl+C**

### Step 6.2: Create Gunicorn Systemd Service

```bash
# Create service file
sudo nano /etc/systemd/system/leave_management.service
```

**Add the following:**

```ini
[Unit]
Description=Leave Management Gunicorn Daemon
After=network.target

[Service]
User=www-data
Group=www-data
WorkingDirectory=/var/www/leave_management/v3.0
Environment="PATH=/var/www/leave_management/v3.0/venv/bin"
EnvironmentFile=/var/www/leave_management/v3.0/.env
ExecStart=/var/www/leave_management/v3.0/venv/bin/gunicorn \
    --workers 3 \
    --bind unix:/var/www/leave_management/v3.0/gunicorn.sock \
    --access-logfile /var/log/gunicorn/access.log \
    --error-logfile /var/log/gunicorn/error.log \
    leave_management_project.wsgi:application

Restart=always

[Install]
WantedBy=multi-user.target
```

**Save and exit (Ctrl+O, Enter, Ctrl+X)**

### Step 6.3: Create Log Directory and Set Permissions

```bash
# Create log directory
sudo mkdir -p /var/log/gunicorn

# Change ownership of application directory
sudo chown -R www-data:www-data /var/www/leave_management

# Make sure .env is readable
sudo chmod 644 /var/www/leave_management/v3.0/.env
```

### Step 6.4: Start Gunicorn Service

```bash
# Reload systemd
sudo systemctl daemon-reload

# Start the service
sudo systemctl start leave_management

# Enable on boot
sudo systemctl enable leave_management

# Check status
sudo systemctl status leave_management
```

**Expected:** `active (running)` in green

**If there's an error:**
```bash
# View detailed logs
sudo journalctl -u leave_management -n 50
```

**Check that socket file was created:**
```bash
ls -la /var/www/leave_management/v3.0/gunicorn.sock
```

---

## 🌐 PART 7: Configure Nginx as Reverse Proxy

### Step 7.1: Create Nginx Configuration

```bash
# Create config file
sudo nano /etc/nginx/sites-available/leave_management
```

**Add the following:**

```nginx
server {
    listen 80;
    server_name your-server-ip localhost;

    # For VirtualBox, you can use: server_name 192.168.x.x localhost;
    # For production with domain: server_name yourdomain.com www.yourdomain.com;

    client_max_body_size 4M;

    # Logs
    access_log /var/log/nginx/leave_management_access.log;
    error_log /var/log/nginx/leave_management_error.log;

    # Static files served by WhiteNoise through Gunicorn
    location /static/ {
        alias /var/www/leave_management/v3.0/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    # Media files (if you add file uploads later)
    location /media/ {
        alias /var/www/leave_management/v3.0/media/;
        expires 30d;
    }

    # Favicon
    location = /favicon.ico {
        access_log off;
        log_not_found off;
    }

    # Main application
    location / {
        include proxy_params;
        proxy_pass http://unix:/var/www/leave_management/v3.0/gunicorn.sock;
        
        # Proxy headers
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Timeouts
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
    }
}
```

**Save and exit (Ctrl+O, Enter, Ctrl+X)**

### Step 7.2: Enable the Site

```bash
# Create symbolic link
sudo ln -s /etc/nginx/sites-available/leave_management /etc/nginx/sites-enabled/

# Remove default site (optional)
sudo rm /etc/nginx/sites-enabled/default

# Test Nginx configuration
sudo nginx -t
```

**Expected:** `syntax is ok` and `test is successful`

### Step 7.3: Restart Nginx

```bash
# Restart Nginx
sudo systemctl restart nginx

# Check status
sudo systemctl status nginx
```

---

## 🎉 PART 8: Test Your Application

### Step 8.1: Access the Application

**Open browser and navigate to:**

**For VirtualBox:**
```
http://192.168.x.x/etoile-formation-conge/
```

**For VPS with domain:**
```
http://yourdomain.com/etoile-formation-conge/
```

**For VPS with IP only:**
```
http://your-server-ip/etoile-formation-conge/
```

### Step 8.2: Login

**Test with created users:**
- Username: `admin` / Password: `Admin123!` (or what you set)
- Username: `rh_admin` / Password: `RH123!`
- Username: `ceo_admin` / Password: `CEO123!`

### Step 8.3: Access Django Admin

```
http://your-ip/admin/
```

Login with admin credentials.

---

## 🔒 PART 9: Security Hardening (Production Only)

### For Production VPS (skip for VirtualBox testing)

#### Step 9.1: Install SSL Certificate (Let's Encrypt)

**Only if you have a domain name:**

```bash
# Install Certbot
sudo apt install certbot python3-certbot-nginx -y

# Get certificate
sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com

# Follow prompts and choose to redirect HTTP to HTTPS
```

**Certbot will automatically:**
- Get SSL certificate
- Update Nginx config
- Set up auto-renewal

**Test auto-renewal:**
```bash
sudo certbot renew --dry-run
```

#### Step 9.2: Update Django Settings for HTTPS

**Edit .env file:**
```bash
nano /var/www/leave_management/v3.0/.env
```

**Update ALLOWED_HOSTS to include your domain:**
```env
ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com,your-server-ip
```

**Add security settings to settings.py:**
```bash
nano /var/www/leave_management/v3.0/leave_management_project/settings.py
```

**Add at the bottom:**
```python
# Security settings for HTTPS
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
```

**Restart services:**
```bash
sudo systemctl restart leave_management
sudo systemctl restart nginx
```

---

## 🔧 PART 10: Maintenance and Monitoring

### View Application Logs

```bash
# Gunicorn logs
sudo tail -f /var/log/gunicorn/error.log
sudo tail -f /var/log/gunicorn/access.log

# Systemd service logs
sudo journalctl -u leave_management -f

# Nginx logs
sudo tail -f /var/log/nginx/leave_management_error.log
sudo tail -f /var/log/nginx/leave_management_access.log
```

### Restart Services

```bash
# After code changes
sudo systemctl restart leave_management

# After Nginx config changes
sudo systemctl restart nginx

# Check status
sudo systemctl status leave_management
sudo systemctl status nginx
```

### Update Application

```bash
# Navigate to app directory
cd /var/www/leave_management/v3.0

# Pull latest code
git pull origin main

# Activate virtual environment
source venv/bin/activate

# Install new dependencies (if any)
pip install -r requirements.txt

# Run migrations
python manage.py migrate

# Collect static files
python manage.py collectstatic --noinput

# Restart Gunicorn
sudo systemctl restart leave_management
```

### Database Backup

```bash
# Create backup directory
sudo mkdir -p /var/backups/leave_management

# Manual backup
sudo -u postgres pg_dump leave_management_db > /var/backups/leave_management/backup_$(date +%Y%m%d).sql

# Automated daily backup (add to cron)
sudo crontab -e

# Add this line for daily 2 AM backup:
0 2 * * * sudo -u postgres pg_dump leave_management_db > /var/backups/leave_management/backup_$(date +\%Y\%m\%d).sql
```

---

## 🐛 Troubleshooting

1. **Add python-decouple** (if using .env file):
```python
from decouple import config

ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='localhost').split(',')
```

2. **If using Nginx for static files** (Option B):
```python
# Remove from MIDDLEWARE:
# 'whitenoise.middleware.WhiteNoiseMiddleware',

# Comment out:
# STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'
```

### Optional: Add to `requirements.txt`:

```txt
python-decouple==3.8
```

### No changes needed for:
- ✅ Database configuration (already uses DATABASE_URL)
- ✅ Static files with WhiteNoise (Option A)
- ✅ URL routing
- ✅ Application logic

---

## Maintenance Commands

```bash
# Restart application after code changes
sudo systemctl restart leave_management

# View logs
sudo journalctl -u leave_management -f

# Nginx logs
sudo tail -f /var/log/nginx/error.log
sudo tail -f /var/log/nginx/access.log

# Update application
cd /var/www/leave_management/v3.0
sudo git pull origin main
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
sudo systemctl restart leave_management
```

---

## Performance Tips

1. **Database Connection Pooling:** Already configured with `conn_max_age=600`

2. **Gunicorn Workers:** Formula: `(2 × CPU cores) + 1`
   ```bash
   # Check CPU cores
   nproc
   ```

3. **Enable Gzip in Nginx:**
   ```nginx
   gzip on;
   gzip_vary on;
   gzip_types text/plain text/css text/xml text/javascript application/javascript application/json;
   ```

4. **Redis Cache** (optional):
   ```bash
   sudo apt install redis-server
   pip install redis django-redis
   ```
   
   Add to settings.py:
   ```python
   CACHES = {
       'default': {
           'BACKEND': 'django_redis.cache.RedisCache',
           'LOCATION': 'redis://127.0.0.1:6379/1',
       }
   }
   ```

---

## Backup Strategy

```bash
# Database backup script
sudo nano /usr/local/bin/backup_leave_db.sh
```

```bash
#!/bin/bash
BACKUP_DIR="/var/backups/leave_management"
DATE=$(date +%Y%m%d_%H%M%S)
mkdir -p $BACKUP_DIR
pg_dump -U leave_user leave_management_db > $BACKUP_DIR/backup_$DATE.sql
# Keep only last 30 days
find $BACKUP_DIR -name "backup_*.sql" -mtime +30 -delete
```

```bash
sudo chmod +x /usr/local/bin/backup_leave_db.sh

# Add to crontab (daily at 2 AM)
sudo crontab -e
0 2 * * * /usr/local/bin/backup_leave_db.sh
```

---

## Differences: Render vs VPS

| Aspect | Render | VPS |
|--------|--------|-----|
| Web Server | Automatic | Manual (Nginx + Gunicorn) |
| Process Management | Built-in | Systemd/Supervisor |
| Database | Managed PostgreSQL | Self-hosted or external |
| SSL | Automatic | Manual (Certbot) |
| Static Files | WhiteNoise | WhiteNoise or Nginx |
| Environment Variables | Dashboard | .env file or systemd |
| Scaling | Easy (dashboard) | Manual (more control) |
| Cost | Free tier limited | Full control, varies |
| Maintenance | Minimal | Full responsibility |

---

## Cost Comparison

**VPS Options:**
- DigitalOcean: $6-12/month
- Linode: $5-10/month
- Vultr: $6-12/month
- AWS Lightsail: $5-10/month

**Benefits of VPS:**
- No 90-day database expiration
- No service sleeping
- Full control
- Better performance
- No limits on deployment

---

## Troubleshooting

**Gunicorn won't start:**
```bash
sudo journalctl -u leave_management -n 50
```

**502 Bad Gateway:**
- Check Gunicorn is running: `sudo systemctl status leave_management`
- Check socket file exists: `ls -la /var/www/leave_management/v3.0/gunicorn.sock`
- Check Nginx config: `sudo nginx -t`

**Static files not loading:**
- Run: `python manage.py collectstatic --noinput`
- Check permissions: `ls -la /var/www/leave_management/v3.0/staticfiles/`

**Database connection error:**
- Check PostgreSQL is running: `sudo systemctl status postgresql`
- Verify DATABASE_URL in .env file
- Test connection: `psql -U leave_user -d leave_management_db -h localhost`

---

## Next Steps

1. Deploy to VPS following steps above
2. Change all default passwords
3. Set up SSL certificate
4. Configure automatic backups
5. Set up monitoring (optional: Netdata, Grafana)
6. Configure email notifications

## 🐛 Troubleshooting

### Problem: 502 Bad Gateway

**Check Gunicorn status:**
```bash
sudo systemctl status leave_management
```

**If not running:**
```bash
sudo journalctl -u leave_management -n 50
```

**Check socket file:**
```bash
ls -la /var/www/leave_management/v3.0/gunicorn.sock
```

**Solution:**
```bash
sudo systemctl restart leave_management
```

### Problem: Static Files Not Loading (404 errors)

**Run collectstatic:**
```bash
cd /var/www/leave_management/v3.0
source venv/bin/activate
python manage.py collectstatic --noinput
```

**Check permissions:**
```bash
sudo chown -R www-data:www-data /var/www/leave_management/v3.0/staticfiles
```

### Problem: Database Connection Error

**Test database connection:**
```bash
psql -U leave_user -d leave_management_db -h localhost -W
```

**Check PostgreSQL is running:**
```bash
sudo systemctl status postgresql
```

**Verify DATABASE_URL in .env matches your database credentials**

### Problem: Permission Denied Errors

**Fix ownership:**
```bash
sudo chown -R www-data:www-data /var/www/leave_management
sudo chmod -R 755 /var/www/leave_management
```

### Problem: Can't Access from Host Machine (VirtualBox)

**Check VM network settings:**
1. Open VirtualBox → Select VM → Settings → Network
2. **Option 1 - NAT with Port Forwarding:**
   - Adapter 1: NAT
   - Port Forwarding: Host Port 8080 → Guest Port 80
   - Access via: `http://localhost:8080/etoile-formation-conge/`

3. **Option 2 - Bridged Adapter (Recommended):**
   - Adapter 1: Bridged Adapter
   - Select your host's network interface
   - VM gets IP on same network as host
   - Access via: `http://192.168.x.x/etoile-formation-conge/`

**Find VM IP:**
```bash
ip addr show
hostname -I
```

### Problem: Nginx Configuration Error

**Test configuration:**
```bash
sudo nginx -t
```

**View error details:**
```bash
sudo tail -f /var/log/nginx/error.log
```

### Problem: Module Not Found Errors

**Ensure virtual environment is activated and packages installed:**
```bash
cd /var/www/leave_management/v3.0
source venv/bin/activate
pip install -r requirements.txt
sudo systemctl restart leave_management
```

---

## 📊 Monitoring and Performance

### Install htop for system monitoring

```bash
sudo apt install htop -y
htop
```

### Check disk space

```bash
df -h
```

### Check memory usage

```bash
free -h
```

### Monitor active connections

```bash
sudo netstat -tulpn | grep :80
```

---

## ✅ Quick Reference Commands

### Service Management
```bash
# Start
sudo systemctl start leave_management
sudo systemctl start nginx
sudo systemctl start postgresql

# Stop
sudo systemctl stop leave_management
sudo systemctl stop nginx

# Restart
sudo systemctl restart leave_management
sudo systemctl restart nginx

# Status
sudo systemctl status leave_management
sudo systemctl status nginx
sudo systemctl status postgresql

# View logs
sudo journalctl -u leave_management -f
sudo tail -f /var/log/nginx/leave_management_error.log
```

### Application Management
```bash
# Navigate to app
cd /var/www/leave_management/v3.0

# Activate virtualenv
source venv/bin/activate

# Run migrations
python manage.py migrate

# Create superuser
python manage.py createsuperuser

# Collect static files
python manage.py collectstatic --noinput

# Django shell
python manage.py shell

# Test
python manage.py test
```

### Database Management
```bash
# Connect to database
sudo -u postgres psql
\c leave_management_db

# Backup
sudo -u postgres pg_dump leave_management_db > backup.sql

# Restore
sudo -u postgres psql leave_management_db < backup.sql

# List databases
sudo -u postgres psql -l
```

---

## 🎯 Post-Installation Checklist

- [ ] Application accessible via browser
- [ ] Can login with admin user
- [ ] Static files loading correctly (CSS, JS, icons)
- [ ] Database connections working
- [ ] Can create/view leave requests
- [ ] HR dashboard accessible
- [ ] CEO dashboard accessible
- [ ] **Changed all default passwords**
- [ ] Firewall configured (UFW enabled)
- [ ] Services set to start on boot
- [ ] Backup strategy configured
- [ ] (Production) SSL certificate installed
- [ ] (Production) Domain configured

---

## 🔐 Important Security Notes

### MUST DO Immediately:

1. **Change all default passwords**
   - admin user
   - rh_admin user
   - ceo_admin user
   - Database password

2. **Generate new SECRET_KEY**
   ```bash
   python3 -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
   ```

3. **Set DEBUG=False in production**

4. **Update ALLOWED_HOSTS with your actual domain/IP**

5. **Use SSL in production** (Let's Encrypt)

---

## 📚 Additional Resources

- **Django Documentation:** https://docs.djangoproject.com/
- **Gunicorn Documentation:** https://docs.gunicorn.org/
- **Nginx Documentation:** https://nginx.org/en/docs/
- **PostgreSQL Documentation:** https://www.postgresql.org/docs/
- **Let's Encrypt:** https://letsencrypt.org/getting-started/

---

## 🎓 What You've Learned

✅ Ubuntu Server administration  
✅ PostgreSQL database setup  
✅ Python virtual environments  
✅ Django deployment  
✅ Gunicorn application server  
✅ Nginx reverse proxy  
✅ Systemd service management  
✅ SSL certificate installation  
✅ Server security basics  

---

## 💡 Next Steps

1. **Test thoroughly** - Create leave requests, test approval workflow
2. **Create employee accounts** - Add your actual users
3. **Customize** - Update company name, logo, email templates
4. **Monitor** - Set up log monitoring and alerts
5. **Backup** - Implement automated backup strategy
6. **Scale** - Add more Gunicorn workers if needed

---

## 🆘 Need Help?

**Common issues:**
- Check logs first: `sudo journalctl -u leave_management -f`
- Verify all services running: `systemctl status`
- Check permissions: `ls -la /var/www/leave_management`
- Test database: `psql -U leave_user -d leave_management_db -h localhost`

**Still stuck?** Review this guide step-by-step or check Django/Nginx documentation.

---

**Congratulations! Your Leave Management System is now deployed! 🎉**
