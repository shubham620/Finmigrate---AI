# FinMigrate AI

A locally runnable prototype for ERP financial data migration, validation, reconciliation, and ERP-ready exports.

## Current milestone (0.1.0)
- Streamlit application shell and navigation
- SQLite + SQLAlchemy database initialization
- Relational models for migration projects, uploaded files, customers, vendors, Chart of Accounts, journal entries, validation results, mapping history, reconciliation results, and audit logs
- Dashboard counts calculated from database records
- CSV/Excel import with source row preservation and field mapping
- Data quality profiling, reviewed cleaning corrections, separate cleaned copies, export, and audit history
- Database and data-cleaning integration tests

Other modules shown in navigation are not yet implemented.

## Requirements
- Python 3.11+
- Windows, macOS, or Linux

## Setup

```bash
python -m venv .venv
```

Activate the environment:

**Windows PowerShell**
```powershell
.venv\Scripts\Activate.ps1
```

**macOS/Linux**
```bash
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Run the application from the project root:

```bash
streamlit run app.py
```

Run tests:

```bash
pytest -q
```

The SQLite database is created automatically at `data/finmigrate.db` on first launch.

## Database schema\nThe schema includes migration projects, imported source rows, cleaning jobs and their issues/corrections, and audit history. Each dataset is scoped to its migration project. Cleaning writes a separate copy and never overwrites imported source rows.\n\n## Planned workflow
Upload legacy data → profile and clean data → map Chart of Accounts → validate → generate Trial Balance → reconcile → approve migration → export ERP-ready files.

## Important prototype boundary
This application does not connect to SAP, Oracle, or another live ERP. The planned migration output is an ERP-ready CSV/Excel export. Financial records must not be silently altered or automatically approved.
