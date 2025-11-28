#!/bin/bash

# PostgreSQL Setup Script for Leave Management System
# This script sets up PostgreSQL database and user for the application

set -e

echo "🚀 Setting up PostgreSQL for Leave Management System..."

# Database configuration
DB_NAME="leave_management_db"
DB_USER="leave_management_user"
DB_PASSWORD="leave_management_password"

# Check if PostgreSQL is installed
if ! command -v psql &> /dev/null; then
    echo "❌ PostgreSQL is not installed. Please install PostgreSQL first:"
    echo "   sudo apt update && sudo apt install postgresql postgresql-contrib"
    exit 1
fi

# Check if PostgreSQL service is running
if ! systemctl is-active --quiet postgresql; then
    echo "🔄 Starting PostgreSQL service..."
    sudo systemctl start postgresql
    sudo systemctl enable postgresql
fi

echo "✅ PostgreSQL is running"

# Create database and user
echo "📝 Creating database and user..."

# Switch to postgres user and create database/user
sudo -u postgres psql << EOF
-- Create user
CREATE USER $DB_USER WITH PASSWORD '$DB_PASSWORD';

-- Create database
CREATE DATABASE $DB_NAME OWNER $DB_USER;

-- Grant privileges
GRANT ALL PRIVILEGES ON DATABASE $DB_NAME TO $DB_USER;

-- Connect to the database and grant schema privileges
\c $DB_NAME;
GRANT ALL ON SCHEMA public TO $DB_USER;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO $DB_USER;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO $DB_USER;

-- Set default privileges for future tables
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO $DB_USER;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO $DB_USER;

\q
EOF

echo "✅ Database and user created successfully"

# Test connection
echo "🔍 Testing database connection..."
PGPASSWORD=$DB_PASSWORD psql -h localhost -U $DB_USER -d $DB_NAME -c "SELECT version();" > /dev/null

if [ $? -eq 0 ]; then
    echo "✅ Database connection successful"
else
    echo "❌ Database connection failed"
    exit 1
fi

# Create .pgpass file for passwordless connections
echo "🔐 Setting up passwordless connections..."
PGPASS_FILE="$HOME/.pgpass"
echo "localhost:5432:$DB_NAME:$DB_USER:$DB_PASSWORD" >> $PGPASS_FILE
chmod 600 $PGPASS_FILE

echo "✅ PostgreSQL setup completed successfully!"
echo ""
echo "📋 Database Information:"
echo "   Database: $DB_NAME"
echo "   User: $DB_USER"
echo "   Host: localhost"
echo "   Port: 5432"
echo ""
echo "🔧 Next steps:"
echo "   1. Run migrations: python manage.py migrate"
echo "   2. Create superuser: python manage.py createsuperuser"
echo "   3. Start the server: python manage.py runserver"
echo ""
echo "💾 Backup commands:"
echo "   Create backup: python backup_database.py"
echo "   List backups: python backup_database.py --list"
echo "   Restore backup: python backup_database.py --restore /path/to/backup.sql"
