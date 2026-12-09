Plain-text e-mail templates.

Convention: the FIRST non-empty line of each template is the subject,
everything after it is the body. services.notifications.render_email()
splits them. Keep the blank line between the two.

The wording is French and is what employees, RH and the Directeur
Général actually receive; it was moved here verbatim from the f-strings
that used to live in views.py.
