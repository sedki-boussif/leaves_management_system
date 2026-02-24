# VPS Deployment Guide - conge.etoileformation.com

**Complete step-by-step deployment guide for your Leave Management System**

---

## 📋 Prerequisites

Before starting, ensure you have:
- ✅ Ubuntu Server 20.04 or 22.04 LTS VPS
- ✅ Root or sudo access to your VPS
- ✅ Domain **conge.etoileformation.com** with DNS A record pointing to your VPS IP
- ✅ At least 1GB RAM (2GB recommended)
- ✅ 20GB disk space minimum
- ✅ SSH access to your VPS

### Verify DNS Configuration

```bash
# From your local machine, check if domain points to your VPS
nslookup conge.etoileformation.com
# OR
dig conge.etoileformation.com

# Should show your VPS IP address
```

---

## 🚀 PART 1: Initial VPS Setup

### 1.1 Connect to Your VPS

```bash
# From your local machine
ssh root@YOUR_VPS_IP_ADDRESS
```

### 1.2 Update System

```bash
# Update package lists and upgrade
sudo apt update
sudo apt upgrade -y

# Install essential tools
sudo apt install -y build-essential curl wget git vim ufw
```

### 1.3 Create Application User (Recommended)

```bash
# Create dedicated user
sudo adduser deploy
# Enter password when prompted

# Add to sudo group
sudo usermod -aG sudo deploy

# Switch to deploy user
su - deploy
```

**Use the `deploy` user for the remaining steps.**

### 1.4 Configure Firewall

```bash
# Allow SSH (DO THIS FIRST!)
sudo ufw allow OpenSSH
sudo ufw allow 22/tcp

# Allow HTTP and HTTPS
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp

# Enable firewall
sudo ufw --force enable

# Verify status
sudo ufw status
```

---

## 🐍 PART 2: Install Python 3.11

### 2.1 Add Python Repository and Install

```bash
# Add deadsnakes PPA
sudo add-apt-repository ppa:deadsnakes/ppa -y
sudo apt update

# Install Python 3.11
sudo apt install -y python3.11 python3.11-venv python3.11-dev

# Verify installation
python3.11 --version
```

### 2.2 Install pip for Python 3.11

```bash
# Install pip
curl -sS https://bootstrap.pypa.io/get-pip.py -o get-pip.py
sudo python3.11 get-pip.py
python3.11 -m pip --version
rm get-pip.py
```

---

## 🗄️ PART 3: Install and Configure PostgreSQL

### 3.1 Install PostgreSQL

```bash
# Install PostgreSQL
sudo apt install -y postgresql postgresql-contrib

# Start and enable PostgreSQL
sudo systemctl start postgresql
sudo systemctl enable postgresql

# Verify it's running
sudo systemctl status postgresql
```

### 3.2 Create Database and User

```bash
# Switch to postgres user
sudo -u postgres psql

# In PostgreSQL prompt, run these commands:
```

```sql
CREATE DATABASE leave_management_db;
CREATE USER leave_user WITH PASSWORD 'YourSecurePassword123!';
ALTER ROLE leave_user SET client_encoding TO 'utf8';
ALTER ROLE leave_user SET default_transaction_isolation TO 'read committed';
ALTER ROLE leave_user SET timezone TO 'UTC';
GRANT ALL PRIVILEGES ON DATABASE leave_management_db TO leave_user;

-- For PostgreSQL 15+, also grant schema privileges
\c leave_management_db
GRANT ALL ON SCHEMA public TO leave_user;

-- Exit PostgreSQL
\q
```

**💡 Remember your database password - you'll need it later!**

---

## 📦 PART 4: Deploy Application

### 4.1 Create Application Directory

```bash
# Create directory
sudo mkdir -p /var/www/leave_management
sudo chown -R deploy:deploy /var/www/leave_management

# Navigate to directory
cd /var/www/leave_management
```

### 4.2 Clone Repository

```bash
# Clone your repository (replace with your actual repo URL)
git clone https://github.com/YOUR_USERNAME/leave_management_system.git .

# Or if you have the code elsewhere, upload it to the server
# You can use scp from your local machine:
# scp -r v3.0 deploy@YOUR_VPS_IP:/var/www/leave_management/
```

### 4.3 Navigate to v3.0

```bash
cd /var/www/leave_management/v3.0
```

### 4.4 Create Virtual Environment

```bash
# Create virtual environment
python3.11 -m venv venv

# Activate virtual environment
source venv/bin/activate

# Upgrade pip
pip install --upgrade pip
```

### 4.5 Install Dependencies

```bash
# Install all required packages
pip install -r requirements.txt

# Install additional packages if not in requirements.txt
pip install gunicorn python-decouple psycopg2-binary
```

---

## ⚙️ PART 5: Configure Application

### 5.1 Create Environment File

```bash
# Create .env file
nano /var/www/leave_management/v3.0/.env
```

Add the following configuration (update the values):

```env
# Django Settings
SECRET_KEY=your-generated-secret-key-here
DEBUG=False
ALLOWED_HOSTS=conge.etoileformation.com,www.conge.etoileformation.com

# Database
DATABASE_URL=postgresql://leave_user:YourSecurePassword123!@localhost:5432/leave_management_db

# Email Configuration (optional - for notifications)
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-gmail-app-password
```

**Generate a secure SECRET_KEY:**

```bash
python3.11 -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
```

Copy the output and paste it as your SECRET_KEY value.

### 5.2 Run Database Migrations

```bash
# Make sure you're in the v3.0 directory with venv activated
cd /var/www/leave_management/v3.0
source venv/bin/activate

# Run migrations
python manage.py migrate

# Create superuser (admin account)
python manage.py createsuperuser
# Follow prompts to create admin account

# Collect static files
python manage.py collectstatic --noinput
```

### 5.3 Test Application

```bash
# Test if the app runs
python manage.py runserver 0.0.0.0:8000

# From your local machine, try accessing:
# http://YOUR_VPS_IP:8000

# If it works, stop the test server (Ctrl+C)
```

---

## 🔧 PART 6: Configure Gunicorn

### 6.1 Test Gunicorn

```bash
cd /var/www/leave_management/v3.0
source venv/bin/activate

# Test Gunicorn
gunicorn --bind 0.0.0.0:8000 leave_management_project.wsgi:application
```

If it works, stop it (Ctrl+C) and continue.

### 6.2 Create Gunicorn Systemd Service

```bash
# Create service file
sudo nano /etc/systemd/system/gunicorn.service
```

Add this configuration:

```ini
[Unit]
Description=Gunicorn daemon for Leave Management System
After=network.target

[Service]
Type=notify
User=deploy
Group=www-data
WorkingDirectory=/var/www/leave_management/v3.0
Environment="PATH=/var/www/leave_management/v3.0/venv/bin"
EnvironmentFile=/var/www/leave_management/v3.0/.env
ExecStart=/var/www/leave_management/v3.0/venv/bin/gunicorn \
          --workers 3 \
          --bind unix:/var/www/leave_management/v3.0/gunicorn.sock \
          --timeout 120 \
          --access-logfile /var/www/leave_management/v3.0/logs/gunicorn-access.log \
          --error-logfile /var/www/leave_management/v3.0/logs/gunicorn-error.log \
          leave_management_project.wsgi:application

[Install]
WantedBy=multi-user.target
```

### 6.3 Create Log Directory

```bash
mkdir -p /var/www/leave_management/v3.0/logs
```

### 6.4 Start Gunicorn Service

```bash
# Reload systemd
sudo systemctl daemon-reload

# Start Gunicorn
sudo systemctl start gunicorn

# Enable Gunicorn to start on boot
sudo systemctl enable gunicorn

# Check status
sudo systemctl status gunicorn
```

If you see errors, check the logs:
```bash
sudo journalctl -u gunicorn -n 50
```

---

## 🌐 PART 7: Configure Nginx

### 7.1 Install Nginx

```bash
sudo apt install -y nginx
```

### 7.2 Create Nginx Configuration

```bash
# Create site configuration
sudo nano /etc/nginx/sites-available/leave_management
```

Add this configuration:

```nginx
server {
    listen 80;
    server_name conge.etoileformation.com www.conge.etoileformation.com;

    client_max_body_size 10M;

    location = /favicon.ico {
        access_log off;
        log_not_found off;
    }

    location /static/ {
        alias /var/www/leave_management/v3.0/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location /media/ {
        alias /var/www/leave_management/v3.0/media/;
        expires 7d;
    }

    location / {
        include proxy_params;
        proxy_pass http://unix:/var/www/leave_management/v3.0/gunicorn.sock;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Host $host;
        proxy_redirect off;
    }
}
```

### 7.3 Enable Site Configuration

```bash
# Create symbolic link to enable site
sudo ln -s /etc/nginx/sites-available/leave_management /etc/nginx/sites-enabled/

# Remove default site
sudo rm /etc/nginx/sites-enabled/default

# Test Nginx configuration
sudo nginx -t

# If test passes, restart Nginx
sudo systemctl restart nginx

# Enable Nginx to start on boot
sudo systemctl enable nginx
```

### 7.4 Test Your Site

Visit http://conge.etoileformation.com in your browser. Your application should now be accessible!

---

## 🔒 PART 8: Enable HTTPS with Let's Encrypt

### 8.1 Install Certbot

```bash
# Install Certbot
sudo apt install -y certbot python3-certbot-nginx
```

### 8.2 Obtain SSL Certificate

```bash
# Get certificate for your domain
sudo certbot --nginx -d conge.etoileformation.com -d www.conge.etoileformation.com
```

Follow the prompts:
- Enter your email address
- Agree to terms of service
- Choose whether to redirect HTTP to HTTPS (recommended: Yes)

### 8.3 Verify Auto-Renewal

```bash
# Test certificate renewal
sudo certbot renew --dry-run

# Certificate will auto-renew via systemd timer
sudo systemctl status certbot.timer
```

### 8.4 Update Django Settings for HTTPS

```bash
nano /var/www/leave_management/v3.0/leave_management_project/settings.py
```

Ensure these security settings are enabled:

```python
# Security settings for HTTPS
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
```

Restart Gunicorn:
```bash
sudo systemctl restart gunicorn
```

Now visit https://conge.etoileformation.com - Your site should be secure! 🎉

---

## 🔄 PART 9: Application Management

### Daily Commands

```bash
# View Gunicorn logs
sudo journalctl -u gunicorn -f

# View Nginx access logs
sudo tail -f /var/log/nginx/access.log

# View Nginx error logs
sudo tail -f /var/log/nginx/error.log

# Restart services
sudo systemctl restart gunicorn
sudo systemctl restart nginx

# Check service status
sudo systemctl status gunicorn
sudo systemctl status nginx
```

### Deploy Updates

When you update your code:

```bash
cd /var/www/leave_management/v3.0

# Pull latest changes
git pull

# Activate virtual environment
source venv/bin/activate

# Install new dependencies (if any)
pip install -r requirements.txt

# Run migrations
python manage.py migrate

# Collect static files
python manage.py collectstatic --noinput

# Restart Gunicorn
sudo systemctl restart gunicorn
```

---

## 💾 PART 10: Database Backups

### 10.1 Create Backup Script

```bash
# Create backup directory
mkdir -p /var/www/leave_management/v3.0/backups

# Create backup script
nano /var/www/leave_management/v3.0/backup_db.sh
```

Add this content:

```bash
#!/bin/bash

# Configuration
DB_NAME="leave_management_db"
DB_USER="leave_user"
BACKUP_DIR="/var/www/leave_management/v3.0/backups"
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/backup_$DATE.sql"

# Create backup
PGPASSWORD="YourSecurePassword123!" pg_dump -U $DB_USER -h localhost $DB_NAME > $BACKUP_FILE

# Compress backup
gzip $BACKUP_FILE

# Delete backups older than 30 days
find $BACKUP_DIR -name "backup_*.sql.gz" -mtime +30 -delete

echo "Backup completed: $BACKUP_FILE.gz"
```

Make it executable:

```bash
chmod +x /var/www/leave_management/v3.0/backup_db.sh
```

### 10.2 Schedule Automatic Backups

```bash
# Edit crontab
crontab -e

# Add this line to run backup daily at 2 AM
0 2 * * * /var/www/leave_management/v3.0/backup_db.sh
```

### 10.3 Manual Backup

```bash
# Run backup manually
/var/www/leave_management/v3.0/backup_db.sh
```

---

## 🔍 Troubleshooting

### Issue: Site Not Accessible

```bash
# Check if Gunicorn is running
sudo systemctl status gunicorn

# Check if Nginx is running
sudo systemctl status nginx

# Check Nginx configuration
sudo nginx -t

# Check if socket file exists
ls -l /var/www/leave_management/v3.0/gunicorn.sock
```

### Issue: 502 Bad Gateway

```bash
# Check Gunicorn logs
sudo journalctl -u gunicorn -n 50

# Check socket permissions
sudo chmod 777 /var/www/leave_management/v3.0/gunicorn.sock

# Restart Gunicorn
sudo systemctl restart gunicorn
```

### Issue: Static Files Not Loading

```bash
# Collect static files again
cd /var/www/leave_management/v3.0
source venv/bin/activate
python manage.py collectstatic --noinput

# Check permissions
sudo chown -R deploy:www-data /var/www/leave_management/v3.0/staticfiles
sudo chmod -R 755 /var/www/leave_management/v3.0/staticfiles
```

### Issue: Database Connection Error

```bash
# Check if PostgreSQL is running
sudo systemctl status postgresql

# Test database connection
sudo -u postgres psql -d leave_management_db -U leave_user

# Check .env file has correct DATABASE_URL
cat /var/www/leave_management/v3.0/.env | grep DATABASE_URL
```

---

## 📊 Monitoring

### Check System Resources

```bash
# Check memory usage
free -h

# Check disk space
df -h

# Check CPU usage
top

# Check running processes
ps aux | grep gunicorn
```

### Monitor Application

```bash
# Real-time Gunicorn logs
sudo journalctl -u gunicorn -f

# Real-time Nginx logs
sudo tail -f /var/log/nginx/access.log
```

---

## ✅ Post-Deployment Checklist

- [ ] Application accessible at https://conge.etoileformation.com
- [ ] SSL certificate installed and working
- [ ] Admin panel accessible at https://conge.etoileformation.com/admin/
- [ ] Can login with superuser account
- [ ] Static files loading correctly
- [ ] Gunicorn service running and enabled
- [ ] Nginx service running and enabled
- [ ] Firewall configured correctly
- [ ] Database backups scheduled
- [ ] All services set to start on boot

---

## 🎯 Next Steps

1. **Create Employee Accounts**: Login to admin panel and create user accounts
2. **Configure Email**: Set up email notifications in .env
3. **Set Up Monitoring**: Consider tools like Uptime Robot or Pingdom
4. **Regular Maintenance**: Schedule weekly server updates
5. **Review Logs**: Check logs regularly for errors

---

## 📞 Support

If you encounter issues:
1. Check the Troubleshooting section above
2. Review logs: `sudo journalctl -u gunicorn -n 100`
3. Check Nginx logs: `sudo tail -100 /var/log/nginx/error.log`

---

**Congratulations!** 🎉 Your Leave Management System is now deployed at **https://conge.etoileformation.com**
