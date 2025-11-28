# Leave Management System - Version 2.0

## Two-Stage Approval System

This version introduces a two-stage approval workflow (HR → CEO).

### New Features
- **Two-stage approval**: HR reviews first, then CEO makes final decision
- Enhanced leave request tracking with approval stages
- Separate dashboards for HR and CEO roles
- Audit logging for all decisions
- Review notes and timestamps for both stages

### Approval Workflow
1. Employee submits leave request (Status: PENDING)
2. HR reviews request → Approve or Reject (Status: HR_APPROVED or REJECTED_BY_HR)
3. If HR approved → CEO makes final decision (Status: APPROVED or REJECTED_BY_CEO)
4. Employee can view status and feedback at each stage

### User Roles
- **EMPLOYEE**: Can submit leave requests and view their status
- **HR**: Can review pending requests (first stage)
- **CEO**: Can review HR-approved requests (final stage)

### Technology Stack
- Django 5.2.7
- Python 3.11+
- SQLite database
- Bootstrap 5.3.0
- Bootstrap Icons

### Database Changes
- LeaveRequest model updated with HR and CEO decision fields
- AuditLog model for tracking all decision changes
- Enhanced status choices for workflow stages

### Setup
1. Install dependencies: `pip install -r requirements.txt`
2. Run migrations: `python manage.py migrate`
3. Create superuser: `python manage.py createsuperuser`
4. Populate holidays: `python manage.py populate_tunisia_holidays`
5. Run server: `python manage.py runserver`

### Default Settings
- Local development and PostgreSQL compatible
- Includes PostgreSQL setup scripts
- No deployment configuration yet
