# Leave Management System - Version 3.0

## Production-Ready Deployment (Render.com)

This version is fully configured for deployment on Render.com with PostgreSQL.

### New Features (vs v2.0)
- **Production deployment ready** for Render.com
- PostgreSQL database configuration
- Automatic user creation in build script (admin, HR, CEO)
- Tunisia holidays auto-population
- Static files optimized with WhiteNoise
- Bootstrap Icons fonts included locally
- Environment-based configuration
- Gunicorn production server

### Deployment Features
- Render.yaml configuration for automated deployment
- Build script with database setup and user creation
- DATABASE_URL environment variable support
- Static file compression and caching
- HTTPS ready with proper security settings

### Pre-configured User Accounts
The build script automatically creates:
- **admin** (username: admin, password: admin123) - Superuser with full access
- **rh_admin** (username: rh_admin, password: rh123456) - HR role
- **ceo_admin** (username: ceo_admin, password: ceo123456) - CEO role

**⚠️ IMPORTANT**: Change these default passwords immediately after first login!

### Approval Workflow
Same two-stage approval as v2.0:
1. Employee submits leave request (Status: PENDING)
2. HR reviews request → Approve or Reject
3. If HR approved → CEO makes final decision
4. Full audit trail with timestamps and notes

### Technology Stack
- Django 5.2.7
- Python 3.11.2
- PostgreSQL (Render managed)
- Gunicorn WSGI server
- WhiteNoise for static files
- dj-database-url for connection management
- Bootstrap 5.3.0
- Bootstrap Icons v1.10.5

### Environment Variables
Required for production:
- `DATABASE_URL`: PostgreSQL connection string
- `SECRET_KEY`: Django secret key
- `DEBUG`: Set to False in production
- `ALLOWED_HOSTS`: Your domain(s)

### Local Development Setup
1. Install dependencies: `pip install -r requirements.txt`
2. Set up PostgreSQL or use SQLite (default fallback)
3. Run migrations: `python manage.py migrate`
4. Populate holidays: `python manage.py populate_tunisia_holidays`
5. Create users or use build script defaults
6. Run server: `python manage.py runserver`

### Render.com Deployment
1. Fork/clone this repository
2. Create PostgreSQL database on Render
3. Create Web Service pointing to this repository
4. Add DATABASE_URL environment variable
5. Deploy automatically via git push

### Files & Configuration
- `render.yaml`: Render service configuration
- `build.sh`: Build script with migrations and user setup
- `requirements.txt`: Python dependencies
- `README_POSTGRESQL.md`: PostgreSQL setup guide
- `README_RENDER.md`: Render deployment guide

### Database
- PostgreSQL recommended for production
- SQLite fallback for local development
- Automatic migrations in build script
- Holiday data pre-populated for Tunisia

### URL Structure
Application runs at: `/etoile-formation-conge/`
- Login: `/etoile-formation-conge/accounts/login/`
- Admin: `/admin/`
- Dashboards: Role-based access

### Security Features
- HTTPS enforced in production
- Secure cookie settings
- CSRF protection enabled
- SQL injection protection
- XSS protection headers

### Known Limitations (Render Free Tier)
- Services sleep after 15 minutes of inactivity
- PostgreSQL databases expire after 90 days
- No Shell access (automated in build script)

### Maintenance
- Database backup recommended before 90-day expiration
- Change default passwords immediately
- Monitor Render logs for errors
- Update dependencies regularly
