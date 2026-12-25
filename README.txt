FoodConnect two-party handover confirmation update

Files:
- app.py
- templates/manage_requests.html
- templates/my_requests.html

Before replacing:
1. Stop the Flask server with Ctrl+C.
2. Make a backup copy of your current app.py and these two templates.

Install:
1. Replace project app.py with this app.py.
2. Replace templates/manage_requests.html and templates/my_requests.html.
3. Do NOT delete or replace database/foodconnect.db or database/db.py.
4. Start the app using: python app.py

Workflow:
Donor Delivery:
Approved -> Donor clicks Mark as Delivered -> Delivered
-> Receiver clicks Confirm Received -> Completed

Self Pickup:
Approved -> Receiver clicks Mark as Collected -> Collected
-> Donor clicks Confirm Handover -> Completed

No database schema change is required. Existing request_status stores the workflow state.
