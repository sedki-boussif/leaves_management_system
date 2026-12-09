"""
Business logic, kept out of the views.

    balance.py        how many days an employee has used, committed and
                      has left, year by year
    workflow.py       every status transition of a leave request, with
                      its audit entry and its notifications
    notifications.py  queueing and rendering e-mail

Views in this application validate input, call one of these, and render.
Nothing here imports from views, and nothing here touches HttpRequest
except to read request.user.
"""
