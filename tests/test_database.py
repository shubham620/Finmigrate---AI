from database.initialization import initialize_database, list_table_names

def test_database_initializes():
    initialize_database()
    expected = {
        "migration_projects", "uploaded_files", "customers", "vendors",
        "chart_of_accounts", "journal_entries", "validation_results",
        "mapping_history", "reconciliation_results", "audit_logs", "imported_records",
        "cleaning_jobs", "cleaning_issues", "cleaning_corrections", "cleaned_records",
    }
    assert expected.issubset(set(list_table_names()))
