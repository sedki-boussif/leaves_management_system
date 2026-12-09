"""
The stored values of Role, LeaveStatus and AuditAction are in the
production database. Renaming a member or editing a value would silently
orphan existing rows, so they are pinned here against the literal
strings migration 0004 recorded.

The French labels are pinned too: get_status_display() renders them in
the templates, so changing one is a visible UI change.
"""

from django.test import SimpleTestCase

from leave_management.models import (
    ACTIVE_STATUSES,
    PENDING_STATUSES,
    PRIVILEGED_ROLES,
    AuditAction,
    LeaveStatus,
    Role,
)


class RoleValuesTests(SimpleTestCase):
    def test_stored_values(self):
        self.assertEqual(Role.EMPLOYEE, 'EMPLOYEE')
        self.assertEqual(Role.HR, 'HR')
        self.assertEqual(Role.CEO, 'CEO')

    def test_french_labels(self):
        self.assertEqual(Role.EMPLOYEE.label, 'Employé')
        self.assertEqual(Role.HR.label, 'RH')
        self.assertEqual(Role.CEO.label, 'Directeur Général')

    def test_exactly_three_roles(self):
        self.assertEqual(
            [value for value, _ in Role.choices],
            ['EMPLOYEE', 'HR', 'CEO'],
        )

    def test_privileged_roles_are_hr_and_ceo(self):
        self.assertEqual(tuple(PRIVILEGED_ROLES), ('HR', 'CEO'))


class LeaveStatusValuesTests(SimpleTestCase):
    def test_stored_values(self):
        self.assertEqual(LeaveStatus.PENDING, 'PENDING')
        self.assertEqual(LeaveStatus.HR_APPROVED, 'HR_APPROVED')
        self.assertEqual(LeaveStatus.REJECTED_BY_HR, 'REJECTED_BY_HR')
        self.assertEqual(LeaveStatus.APPROVED, 'APPROVED')
        self.assertEqual(LeaveStatus.REJECTED_BY_CEO, 'REJECTED_BY_CEO')
        self.assertEqual(LeaveStatus.CANCELLED, 'CANCELLED')

    def test_french_labels_are_what_the_templates_render(self):
        self.assertEqual(LeaveStatus.PENDING.label, 'En attente RH')
        self.assertEqual(
            LeaveStatus.HR_APPROVED.label, 'Approuvé RH - En attente CEO'
        )
        self.assertEqual(LeaveStatus.REJECTED_BY_HR.label, 'Rejeté par RH')
        self.assertEqual(LeaveStatus.APPROVED.label, 'Approuvé par CEO')
        self.assertEqual(LeaveStatus.REJECTED_BY_CEO.label, 'Rejeté par CEO')
        self.assertEqual(LeaveStatus.CANCELLED.label, 'Annulé')

    def test_exactly_six_statuses(self):
        self.assertEqual(
            [value for value, _ in LeaveStatus.choices],
            [
                'PENDING',
                'HR_APPROVED',
                'REJECTED_BY_HR',
                'APPROVED',
                'REJECTED_BY_CEO',
                'CANCELLED',
            ],
        )

    def test_pending_statuses_are_the_two_undecided_ones(self):
        self.assertEqual(tuple(PENDING_STATUSES), ('PENDING', 'HR_APPROVED'))

    def test_active_statuses_also_include_approved(self):
        self.assertEqual(
            tuple(ACTIVE_STATUSES), ('PENDING', 'HR_APPROVED', 'APPROVED')
        )

    def test_a_renamed_status_would_not_silently_pass(self):
        """Every member of the enum is covered by the value test above."""
        self.assertEqual(len(LeaveStatus.choices), 6)


class AuditActionValuesTests(SimpleTestCase):
    def test_stored_values(self):
        self.assertEqual(AuditAction.SUBMITTED, 'SUBMITTED')
        self.assertEqual(AuditAction.HR_APPROVED, 'HR_APPROVED')
        self.assertEqual(AuditAction.HR_REJECTED, 'HR_REJECTED')
        self.assertEqual(AuditAction.CEO_APPROVED, 'CEO_APPROVED')
        self.assertEqual(AuditAction.CEO_REJECTED, 'CEO_REJECTED')
        self.assertEqual(AuditAction.CANCELLED, 'CANCELLED')

    def test_exactly_six_actions(self):
        self.assertEqual(len(AuditAction.choices), 6)


class ModelFieldChoicesTests(SimpleTestCase):
    """The fields themselves must offer the enums, not a stale copy."""

    def test_the_fields_use_the_enums(self):
        from leave_management.models import AuditLog, LeaveRequest, User

        self.assertEqual(User._meta.get_field('role').choices, Role.choices)
        self.assertEqual(
            LeaveRequest._meta.get_field('status').choices,
            LeaveStatus.choices,
        )
        self.assertEqual(
            AuditLog._meta.get_field('action').choices, AuditAction.choices
        )

    def test_the_defaults_are_unchanged(self):
        from leave_management.models import LeaveRequest, User

        self.assertEqual(User._meta.get_field('role').default, 'EMPLOYEE')
        self.assertEqual(
            LeaveRequest._meta.get_field('status').default, 'PENDING'
        )

    def test_the_legacy_aliases_still_resolve(self):
        """forms.py and older code import these names."""
        from leave_management.models import AuditLog, LeaveRequest, User

        self.assertEqual(User.ROLE_CHOICES, Role.choices)
        self.assertEqual(LeaveRequest.STATUS_CHOICES, LeaveStatus.choices)
        self.assertEqual(AuditLog.ACTION_CHOICES, AuditAction.choices)


class StatusLabelFilterTests(SimpleTestCase):
    """
    The filter the e-mails and any non-badge context use.

    Decision 1 of the 4a review: one wording for the interface and the
    notifications, taken from STATUS_PRESENTATION. The enum labels above
    stay as they are, which is why both are pinned in this file.
    """

    def test_it_renders_the_short_label(self):
        from leave_management.templatetags.components import status_label

        self.assertEqual(status_label(LeaveStatus.HR_APPROVED), 'Chez le DG')
        self.assertEqual(
            status_label(LeaveStatus.REJECTED_BY_HR), 'Refusé (RH)'
        )
        self.assertEqual(status_label(LeaveStatus.APPROVED), 'Approuvé')

    def test_an_unknown_status_does_not_raise(self):
        from leave_management.templatetags.components import status_label

        self.assertEqual(status_label('INVENTED'), 'INVENTED')
