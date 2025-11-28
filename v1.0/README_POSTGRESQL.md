# Leave Management System - PostgreSQL Setup Guide

## 🗄️ Database Migration from SQLite to PostgreSQL

This guide will help you migrate from SQLite to PostgreSQL and set up proper database backups.

## 📋 Prerequisites

- Ubuntu/Debian Linux system
- Python 3.11+
- Virtual environment activated
- Django project already set up

## 🚀 Quick Setup

### 1. Install PostgreSQL

```bash
sudo apt update
sudo apt install postgresql postgresql-contrib
```

### 2. Run the Setup Script

```bash
./setup_postgresql.sh
```

This script will:
- Create the database `leave_management_db`
- Create user `leave_management_user`
- Set up proper permissions
- Configure passwordless connections

### 3. Install Python Dependencies

```bash
source venv/bin/activate
pip install psycopg2-binary
```

### 4. Run Migrations

```bash
python manage.py migrate
```

### 5. Create Superuser

```bash
python manage.py createsuperuser
```

### 6. Start the Server

```bash
python manage.py runserver
```

## 🔧 Manual Setup (Alternative)

If you prefer to set up PostgreSQL manually:

### 1. Create Database and User

```bash
sudo -u postgres psql
```

```sql
CREATE USER leave_management_user WITH PASSWORD 'leave_management_password';
CREATE DATABASE leave_management_db OWNER leave_management_user;
GRANT ALL PRIVILEGES ON DATABASE leave_management_db TO leave_management_user;
\q
```

### 2. Update Django Settings

The settings have already been updated in `leave_management_project/settings.py`:

```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'leave_management_db',
        'USER': 'leave_management_user',
        'PASSWORD': 'leave_management_password',
        'HOST': 'localhost',
        'PORT': '5432',
    }
}
```

## 💾 Database Backups

### Automatic Backup Script

The system includes a comprehensive backup script (`backup_database.py`):

#### Create Backup
```bash
python backup_database.py
```

#### List Available Backups
```bash
python backup_database.py --list
```

#### Restore from Backup
```bash
python backup_database.py --restore /path/to/backup.sql
```

#### Custom Backup Directory
```bash
python backup_database.py --output-dir /custom/backup/path
```

### Manual Backup Commands

#### Create Backup
```bash
pg_dump -h localhost -U leave_management_user -d leave_management_db > backup_$(date +%Y%m%d_%H%M%S).sql
```

#### Restore Backup
```bash
psql -h localhost -U leave_management_user -d leave_management_db < backup_file.sql
```

### Automated Backups (Cron Job)

Add to crontab for daily backups at 2 AM:

```bash
crontab -e
```

Add this line:
```bash
0 2 * * * cd /path/to/leave_management_system && python backup_database.py
```

## 👥 User Management Features

The system now includes comprehensive user management:

### HR Features
- **View All Users**: `/users/` - List all users with roles and status
- **Add New User**: `/users/add/` - Create new employees or HR users
- **Edit User**: `/users/edit/<id>/` - Modify user details and leave entitlements
- **Delete User**: `/users/delete/<id>/` - Remove users (with confirmation)

### User Registration Form
- Full name (first name, last name)
- Username and email
- Role selection (Employee/HR)
- Leave entitlement (annual days)
- Password setup

### Security Features
- HR-only access to user management
- Cannot delete own account
- Form validation and error handling
- Confirmation dialogs for destructive actions

## 🔒 Security Considerations

### Database Security
- Change default passwords in production
- Use environment variables for sensitive data
- Set up SSL connections for production
- Regular security updates

### Application Security
- HR-only access controls
- Form validation
- CSRF protection
- Audit logging for all actions

## 📊 Database Schema

The system uses these main tables:
- `users` - User accounts and profiles
- `leave_requests` - Leave request records
- `holidays` - Public holidays
- `audit_logs` - Action audit trail

## 🚨 Troubleshooting

### Common Issues

1. **Connection Refused**
   ```bash
   sudo systemctl start postgresql
   ```

2. **Permission Denied**
   ```bash
   sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE leave_management_db TO leave_management_user;"
   ```

3. **Migration Errors**
   ```bash
   python manage.py migrate --fake-initial
   ```

4. **Backup/Restore Issues**
   - Check file permissions
   - Verify database credentials
   - Ensure PostgreSQL client tools are installed

### Logs and Debugging

- PostgreSQL logs: `/var/log/postgresql/`
- Django logs: Check console output
- Application logs: Check Django settings for logging configuration

## 📈 Performance Optimization

### Database Optimization
- Regular VACUUM and ANALYZE
- Proper indexing on frequently queried fields
- Connection pooling for production

### Application Optimization
- Use database connection pooling
- Implement caching for frequently accessed data
- Optimize queries with select_related/prefetch_related

## 🔄 Migration from SQLite

If you have existing data in SQLite:

1. **Export SQLite data**:
   ```bash
   python manage.py dumpdata > data.json
   ```

2. **Switch to PostgreSQL** (follow setup above)

3. **Import data**:
   ```bash
   python manage.py loaddata data.json
   ```

## 📞 Support

For issues or questions:
1. Check the troubleshooting section
2. Review Django and PostgreSQL documentation
3. Check application logs for error details

---

**Note**: This setup is configured for development. For production deployment, additional security measures and optimizations should be implemented.
