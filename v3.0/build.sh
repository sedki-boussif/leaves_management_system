#!/usr/bin/env bash
# exit on error
set -o errexit

pip install -r requirements.txt

python manage.py collectstatic --no-input
python manage.py migrate

# Populate Tunisia holidays if not already done
python manage.py populate_tunisia_holidays

# No account is created here. Creating administrators from a deploy script
# means their passwords live in version control, and re-running the script
# silently resets the existing superuser. Accounts are created once, by hand:
#
#   python manage.py createsuperuser        # the administrator
#
# then the RH and Directeur Général accounts from the application itself,
# under « Gérer les utilisateurs » (only a superuser may hand out those
# two roles).
