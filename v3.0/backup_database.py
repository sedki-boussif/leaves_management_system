#!/usr/bin/env python3
"""
Database backup script for Leave Management System
Usage: python backup_database.py [--output-dir /path/to/backups]
"""

import argparse
import datetime
import os
import subprocess
import sys
from pathlib import Path

# Add the project directory to Python path
project_dir = Path(__file__).parent
sys.path.insert(0, str(project_dir))

# Set Django settings
os.environ.setdefault(
    'DJANGO_SETTINGS_MODULE', 'leave_management_project.settings'
)

import django

django.setup()

from django.conf import settings


def create_backup(output_dir=None):
    """Create a PostgreSQL database backup"""
    if output_dir is None:
        output_dir = project_dir / 'backups'

    # Create backup directory if it doesn't exist
    output_dir = Path(output_dir)
    output_dir.mkdir(exist_ok=True)

    # Generate backup filename with timestamp
    timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_filename = f"leave_management_backup_{timestamp}.sql"
    backup_path = output_dir / backup_filename

    # Database connection parameters
    db_config = settings.DATABASES['default']
    db_name = db_config['NAME']
    db_user = db_config['USER']
    db_host = db_config['HOST']
    db_port = db_config['PORT']

    # Create pg_dump command
    cmd = [
        'pg_dump',
        '-h',
        db_host,
        '-p',
        str(db_port),
        '-U',
        db_user,
        '-d',
        db_name,
        '-f',
        str(backup_path),
        '--verbose',
        '--no-password',  # Assumes .pgpass file or trust authentication
    ]

    try:
        print(f"Creating backup: {backup_path}")
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        print(f"Backup created successfully: {backup_path}")

        # Get file size
        file_size = backup_path.stat().st_size
        print(f"Backup size: {file_size / 1024 / 1024:.2f} MB")

        return backup_path

    except subprocess.CalledProcessError as e:
        print(f"Error creating backup: {e}")
        print(f"Command output: {e.stdout}")
        print(f"Command error: {e.stderr}")
        return None
    except FileNotFoundError:
        print(
            "Error: pg_dump command not found. Make sure PostgreSQL client tools are installed."
        )
        return None


def restore_backup(backup_path):
    """Restore database from backup"""
    backup_path = Path(backup_path)

    if not backup_path.exists():
        print(f"Error: Backup file not found: {backup_path}")
        return False

    # Database connection parameters
    db_config = settings.DATABASES['default']
    db_name = db_config['NAME']
    db_user = db_config['USER']
    db_host = db_config['HOST']
    db_port = db_config['PORT']

    # Create psql command
    cmd = [
        'psql',
        '-h',
        db_host,
        '-p',
        str(db_port),
        '-U',
        db_user,
        '-d',
        db_name,
        '-f',
        str(backup_path),
        '--verbose',
    ]

    try:
        print(f"Restoring backup: {backup_path}")
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        print("Backup restored successfully")
        return True

    except subprocess.CalledProcessError as e:
        print(f"Error restoring backup: {e}")
        print(f"Command output: {e.stdout}")
        print(f"Command error: {e.stderr}")
        return False
    except FileNotFoundError:
        print(
            "Error: psql command not found. Make sure PostgreSQL client tools are installed."
        )
        return False


def list_backups(backup_dir=None):
    """List available backup files"""
    if backup_dir is None:
        backup_dir = project_dir / 'backups'

    backup_dir = Path(backup_dir)

    if not backup_dir.exists():
        print("No backup directory found")
        return []

    backup_files = list(backup_dir.glob("leave_management_backup_*.sql"))
    backup_files.sort(key=lambda x: x.stat().st_mtime, reverse=True)

    print(f"Available backups in {backup_dir}:")
    for i, backup_file in enumerate(backup_files, 1):
        file_size = backup_file.stat().st_size
        mod_time = datetime.datetime.fromtimestamp(backup_file.stat().st_mtime)
        print(
            f"{i:2d}. {backup_file.name} ({file_size / 1024 / 1024:.2f} MB) - {mod_time.strftime('%Y-%m-%d %H:%M:%S')}"
        )

    return backup_files


def main():
    parser = argparse.ArgumentParser(
        description='Leave Management System Database Backup Tool'
    )
    parser.add_argument(
        '--output-dir', help='Backup output directory', default='backups'
    )
    parser.add_argument('--restore', help='Restore from backup file')
    parser.add_argument(
        '--list', action='store_true', help='List available backups'
    )

    args = parser.parse_args()

    if args.list:
        list_backups(args.output_dir)
    elif args.restore:
        restore_backup(args.restore)
    else:
        create_backup(args.output_dir)


if __name__ == '__main__':
    main()
