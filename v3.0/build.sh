#!/usr/bin/env bash
# exit on error
set -o errexit

pip install -r requirements.txt

python manage.py collectstatic --no-input
python manage.py migrate

# Create HR user with appropriate permissions
python manage.py shell -c "
from django.contrib.auth import get_user_model;
from django.contrib.auth.models import Group;
User = get_user_model();

# Create HR user if doesn't exist
if not User.objects.filter(username='rh_admin').exists():
    hr_user = User.objects.create_user('rh_admin', 'rh@etoile-formation.com', 'rh123456')
    hr_user.is_staff = True
    hr_user.role = 'HR'
    hr_user.save()
    print('HR user created: username=rh_admin, password=rh123456, role=HR')
else:
    print('HR user already exists')

# Create CEO user if doesn't exist
if not User.objects.filter(username='ceo_admin').exists():
    ceo_user = User.objects.create_user('ceo_admin', 'ceo@etoile-formation.com', 'ceo123456')
    ceo_user.is_staff = True
    ceo_user.role = 'CEO'
    ceo_user.save()
    print('CEO user created: username=ceo_admin, password=ceo123456, role=CEO')
else:
    print('CEO user already exists')

# Create superuser for admin access if doesn't exist
if not User.objects.filter(username='admin').exists():
    admin_user = User.objects.create_superuser('admin', 'admin@etoile-formation.com', 'admin123')
    admin_user.role = 'HR'
    admin_user.is_superuser = True
    admin_user.is_staff = True
    admin_user.save()
    print('Superuser created: username=admin, password=admin123')
else:
    # Update existing admin user to ensure it has all permissions
    admin_user = User.objects.get(username='admin')
    admin_user.role = 'HR'
    admin_user.is_superuser = True
    admin_user.is_staff = True
    admin_user.is_active = True
    admin_user.save()
    print('Superuser already exists and updated')
"

# Populate Tunisia holidays if not already done
python manage.py populate_tunisia_holidays
