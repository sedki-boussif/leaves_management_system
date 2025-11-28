# Leave Management System

A Django-based leave management system for organizations with a two-stage approval workflow (HR → CEO).

## 📁 Repository Structure

This repository contains three versions of the leave management system, each in its own folder:

```
📦 leaves_management_system
├── 📂 v1.0/          # Initial version - Basic leave management
├── 📂 v2.0/          # Two-stage approval system (HR → CEO)
└── 📂 v3.0/          # Production-ready (Render.com deployment)
```

## 🚀 Version Overview

### Version 1.0 - Initial Release
**Location**: `v1.0/`

Basic leave management system with single-stage approval.

**Features**:
- Employee leave request submission
- Single-stage approval workflow
- Leave entitlement tracking
- Holiday management
- SQLite database
- Local development only

**Best for**: Understanding the basic architecture and starting point

---

### Version 2.0 - Two-Stage Approval
**Location**: `v2.0/`

Enhanced with two-stage approval workflow (HR → CEO).

**New Features**:
- ✨ **Two-stage approval workflow**: HR reviews first, CEO makes final decision
- 👥 **Role-based access**: EMPLOYEE, HR, CEO dashboards
- 📝 **Review notes**: Both HR and CEO can add feedback
- ⏱️ **Timestamps**: Track when each decision was made
- 📊 **Audit logging**: Complete decision history
- 🔄 **Status tracking**: PENDING → HR_APPROVED → APPROVED (or rejection at any stage)

**Approval Workflow**:
1. Employee submits request (PENDING)
2. HR reviews → Approve or Reject
3. If approved by HR → CEO makes final decision
4. Employee sees complete feedback chain

**Best for**: Organizations needing multi-level approval process

---

### Version 3.0 - Production Deployment (CURRENT)
**Location**: `v3.0/`

Production-ready version optimized for Render.com deployment.

**New Features** (vs v2.0):
- 🚀 **Render.com deployment** with automated build
- 🗄️ **PostgreSQL database** (Render managed)
- 🔧 **Automatic user creation** (admin, HR, CEO accounts)
- 📅 **Auto-populate Tunisia holidays**
- ⚡ **Production optimizations**: WhiteNoise, Gunicorn, compression
- 🎨 **Bootstrap Icons** included locally (no CDN dependency)
- 🔐 **Environment-based config** for security
- 📦 **Static file optimization** with compression and caching

**Pre-configured Accounts**:
- `admin` / `admin123` - Superuser
- `rh_admin` / `rh123456` - HR role
- `ceo_admin` / `ceo123456` - CEO role

⚠️ **Change these passwords immediately after deployment!**

**Deployment**: One-click deploy to Render.com with PostgreSQL

**Best for**: Production use with real users

---

## 🎯 Which Version Should I Use?

| Use Case | Version | Why |
|----------|---------|-----|
| Learning the codebase | v1.0 | Simple, clean starting point |
| Local development | v2.0 | Full features without deployment complexity |
| Production deployment | v3.0 | Optimized for Render.com with PostgreSQL |
| Understanding approval workflow | v2.0 or v3.0 | Two-stage approval implemented |

## 📊 Feature Comparison

| Feature | v1.0 | v2.0 | v3.0 |
|---------|------|------|------|
| Leave request submission | ✅ | ✅ | ✅ |
| Leave entitlement tracking | ✅ | ✅ | ✅ |
| Holiday management | ✅ | ✅ | ✅ |
| Single approval | ✅ | ❌ | ❌ |
| Two-stage approval (HR → CEO) | ❌ | ✅ | ✅ |
| Role-based dashboards | ❌ | ✅ | ✅ |
| Audit logging | ❌ | ✅ | ✅ |
| Review notes & timestamps | ❌ | ✅ | ✅ |
| PostgreSQL support | ❌ | ⚠️ | ✅ |
| Production deployment | ❌ | ❌ | ✅ |
| Render.com config | ❌ | ❌ | ✅ |
| Automated user creation | ❌ | ❌ | ✅ |
| Static file optimization | ❌ | ❌ | ✅ |
| Auto-populate holidays | ❌ | ✅ | ✅ |

## 🛠️ Technology Stack

**Common to all versions**:
- Django 5.2.7
- Python 3.11+
- Bootstrap 5.3.0
- Bootstrap Icons

**Version-specific**:
- **v1.0 & v2.0**: SQLite (development)
- **v3.0**: PostgreSQL (production), Gunicorn, WhiteNoise, dj-database-url

## 📖 Getting Started

Each version has its own README with detailed setup instructions:
- [v1.0 README](v1.0/README.md)
- [v2.0 README](v2.0/README.md)
- [v3.0 README](v3.0/README.md)

### Quick Start (v3.0 - Production)

1. **Deploy to Render**:
   - Fork this repository
   - Create PostgreSQL database on Render
   - Create Web Service pointing to `v3.0/`
   - Add `DATABASE_URL` environment variable
   - Push to deploy

2. **First Login**:
   - Access: `https://your-app.onrender.com/etoile-formation-conge/`
   - Login with: `admin` / `admin123`
   - **Change password immediately!**

3. **Create Employees**:
   - Go to Django admin (`/admin/`)
   - Add employee users with EMPLOYEE role
   - Set leave entitlements

## 🔒 Security Notes

- **v3.0 creates default users** - change passwords immediately!
- Default passwords: `admin123`, `rh123456`, `ceo123456`
- Use strong passwords in production
- Enable HTTPS (automatic on Render)
- Keep dependencies updated

## 📅 Database Maintenance (v3.0)

**Render Free Tier**:
- PostgreSQL databases expire after 90 days
- Export data before expiration: `pg_dump > backup.sql`
- Create new database and import data
- Update `DATABASE_URL` environment variable

## 🤝 Contributing

This repository shows the evolution of the project:
1. **v1.0**: Initial implementation
2. **v2.0**: Two-stage approval system
3. **v3.0**: Production deployment

Each version is independent and can be used separately.

## 📝 License

This project is for educational and organizational use.

## 🆘 Support

For version-specific issues:
- **v1.0**: Check basic Django setup
- **v2.0**: Review approval workflow logic
- **v3.0**: Check Render deployment logs

## 🎓 Learning Path

1. Start with **v1.0** to understand basic structure
2. Study **v2.0** to learn the approval workflow
3. Deploy **v3.0** for production use

---

**Current Production Version**: v3.0  
**Deployed on**: Render.com  
**Database**: PostgreSQL (Frankfurt region)  
**URL Structure**: `/etoile-formation-conge/`
