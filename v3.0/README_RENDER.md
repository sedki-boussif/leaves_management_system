# Leave Management System - Render Deployment Guide

## 📋 Overview
Two-stage leave approval system (HR → CEO) with PDF reports, holiday management, and email notifications.

## 🚀 Quick Deploy to Render

### 1. Prerequisites
- GitHub account
- Render account (free tier works!)

### 2. Push to GitHub
```bash
git add .
git commit -m "v3.0: Render deployment ready"
git push origin main
```

### 3. Deploy on Render

#### Option A: Using Blueprint (render.yaml)
1. Go to [Render Dashboard](https://dashboard.render.com/)
2. Click "New" → "Blueprint"
3. Connect your GitHub repository
4. Render will auto-detect `render.yaml` and create:
   - Web Service
   - PostgreSQL Database
   - Auto-configuration

#### Option B: Manual Setup
1. **Create PostgreSQL Database**:
   - Go to Render Dashboard
   - Click "New" → "PostgreSQL"
   - Name: `leave-db`
   - Plan: Free (1GB storage, 90 days)
   - Click "Create Database"
   - **Copy the Internal Database URL**

2. **Create Web Service**:
   - Click "New" → "Web Service"
   - Connect your GitHub repository
   - Settings:
     - **Name**: `leave-management-system`
     - **Runtime**: Python 3
     - **Build Command**: `./build.sh`
     - **Start Command**: `gunicorn leave_management_project.wsgi:application`

3. **Environment Variables**:
   Add in Render dashboard (Environment section):
   ```
   SECRET_KEY=<generate-random-50-char-string>
   DEBUG=False
   ALLOWED_HOSTS=.render.com
   DATABASE_URL=<paste-internal-database-url-from-step-1>
   ```

4. **Deploy**:
   - Click "Create Web Service"
   - Render will build and deploy automatically
   - Wait for "Live" status (~5-10 minutes)

### 4. Post-Deployment Setup

#### Create Superuser
```bash
# In Render Shell (Web Service → Shell tab)
python manage.py createsuperuser
```

#### Populate Tunisia Holidays
```bash
python manage.py populate_tunisia_holidays
```

#### Configure Annual Leave Reset (Optional)
Set up cron job in Render:
- Path: `/manage.py`
- Command: `reset_annual_leave`
- Schedule: `0 0 1 1 *` (January 1st, midnight)

## 📊 Tech Stack
- **Backend**: Django 5.2.7, Python 3.11.2
- **Database**: PostgreSQL
- **Frontend**: Bootstrap 5.3.0 (local assets)
- **PDF**: ReportLab, Matplotlib
- **Server**: Gunicorn, WhiteNoise
- **Platform**: Render.com (Free Tier)

## 🔧 Local Development

### Setup
```bash
# Clone repository
git clone https://github.com/YOUR-USERNAME/leave_management_system.git
cd leave_management_system

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your local settings

# Run migrations
python manage.py migrate

# Create superuser
python manage.py createsuperuser

# Populate holidays
python manage.py populate_tunisia_holidays

# Run server
python manage.py runserver
```

### Access
- **Local**: http://localhost:8000
- **Admin**: http://localhost:8000/admin

## 🌐 Render Free Tier Limits
- **Web Service**: 750 hours/month, 512MB RAM
- **PostgreSQL**: 1GB storage, 90 days free
- **Auto-sleep**: After 15 min inactivity
- **Build time**: <15 minutes (acceptable)

## 📁 Project Structure
```
leave_management_system/
├── build.sh                    # Render build script
├── render.yaml                 # Render blueprint
├── requirements.txt            # Python dependencies
├── manage.py                   # Django CLI
├── .env.example                # Environment template
├── static/                     # Local Bootstrap assets
│   ├── css/
│   │   ├── bootstrap.min.css
│   │   └── bootstrap-icons.min.css
│   └── js/
│       └── bootstrap.bundle.min.js
├── leave_management/           # Main app
│   ├── models.py               # User, LeaveRequest, Holiday
│   ├── views.py                # Business logic
│   ├── forms.py                # Form validation
│   ├── urls.py                 # URL routing
│   ├── pdf_reports.py          # PDF generation
│   └── management/commands/    # Custom commands
└── templates/                  # HTML templates
```

## 🔐 Security Notes
- Never commit `.env` file
- Use strong SECRET_KEY (50+ random chars)
- Set DEBUG=False in production
- PostgreSQL credentials via DATABASE_URL

## 🐛 Troubleshooting

### Build Fails
- Check `build.sh` is executable: `chmod +x build.sh`
- Verify requirements.txt has all dependencies
- Check Render build logs

### Static Files Not Loading
- Verify `python manage.py collectstatic` runs in build.sh
- Check STATIC_ROOT and STATICFILES_DIRS in settings.py
- WhiteNoise middleware must be after SecurityMiddleware

### Database Connection Error
- Ensure DATABASE_URL is set correctly
- Use Internal Database URL (not External)
- Check database is created and running

### Application Error
- Check Render logs: Web Service → Logs tab
- Verify all environment variables are set
- Ensure migrations ran successfully

## 📞 Support
For issues, check:
1. Render logs (Web Service → Logs)
2. Django error page (if DEBUG=True locally)
3. [Render Documentation](https://render.com/docs)

## 📝 Version History
- **v3.0**: Render deployment ready (local Bootstrap, WhiteNoise, build script)
- **v2.0**: Two-stage approval system (HR → CEO)
- **v1.0**: Initial release

## 🎉 Success!
Your application is now deployed on Render. Access it at:
`https://leave-management-system.onrender.com`
