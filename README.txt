PURCHASE APPROVAL MANAGEMENT SYSTEM — NO LOGIN VERSION

This version is based on the uploaded Loan Repayment Tracking System project
structure and visual style. The login page and password prompt have been removed.

START
1. Extract this ZIP.
2. On Windows, double-click run_windows.bat.
3. Wait for Flask to start.
4. Open http://127.0.0.1:5000
The Purchase Approval Dashboard opens directly without asking for a username
or password.

ROLE SWITCHING
Use the role selector in the top navigation to switch between:
- Employee: create and view purchase requests.
- Approver: approve or reject submitted requests.
- Finance Officer: verify department budgets and record payment entries.
- Purchase Officer: manage vendors and purchase progress.
- Administrator: access all roles and manage budgets.

FEATURES
- Purchase request submission and tracking
- Approval / rejection with remarks
- Department budget verification
- Vendor directory
- Purchase progress updates
- Payment record history
- Dashboard and request details

TECHNOLOGY
Python Flask, SQLite, HTML, CSS and Jinja templates.
Database file purchase_approval.db is created automatically.

IMPORTANT
This is a local academic demonstration. No login means all visitors to the
running local app can use the role selector. Payment entries are records only;
no money is transferred. Do not deploy this version publicly as-is.
