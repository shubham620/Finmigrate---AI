import streamlit as st

def render_sidebar() -> str:
    st.sidebar.title("FinMigrate AI")
    st.sidebar.caption("Financial data migration workspace")
    return st.sidebar.radio(
        "Navigation",
        ["Dashboard", "Data Upload", "Data Cleaning", "Account Mapping",
         "Validation", "Trial Balance", "Reconciliation", "Migration",
         "Reports", "Audit Logs"],
    )
