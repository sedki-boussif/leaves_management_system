"""Account creation and editing from the application UI."""

from django.urls import reverse

from leave_management.models import User

from .base import LeaveTestCase


class PasswordPolicyTests(LeaveTestCase):
    """
    Creating an account requires a password that passes
    AUTH_PASSWORD_VALIDATORS. There is no default password.
    """

    def payload(self, **overrides):
        data = {
            'username': 'nouveau',
            'email': 'nouveau@example.com',
            'first_name': 'Nouveau',
            'last_name': 'Employé',
            'role': 'EMPLOYEE',
            'leave_entitlement': 30,
            'password1': 'Vraiment-Solide-2026',
            'password2': 'Vraiment-Solide-2026',
        }
        data.update(overrides)
        return data

    def test_an_account_is_created_with_a_valid_password(self):
        self.login(self.hr)

        response = self.client.post(reverse('add_user'), self.payload())

        self.assertRedirects(response, reverse('manage_users'))
        user = User.objects.get(username='nouveau')
        self.assertTrue(user.check_password('Vraiment-Solide-2026'))
        self.assertEqual(user.role, 'EMPLOYEE')

    def test_a_missing_password_is_refused(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'), self.payload(password1='', password2='')
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='nouveau').exists())

    def test_mismatched_passwords_are_refused(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'),
            self.payload(password2='Autre-Chose-2026'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='nouveau').exists())

    def test_a_too_short_password_is_refused(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'), self.payload(password1='Ab3d', password2='Ab3d')
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='nouveau').exists())

    def test_a_common_password_is_refused(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'),
            self.payload(password1='password123', password2='password123'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='nouveau').exists())

    def test_an_all_numeric_password_is_refused(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'),
            self.payload(password1='98143276502', password2='98143276502'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='nouveau').exists())

    def test_a_password_too_similar_to_the_username_is_refused(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'),
            self.payload(username='martindupont',
                         password1='martindupont1',
                         password2='martindupont1'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='martindupont').exists())

    def test_the_old_default_password_is_gone(self):
        """No account may be left with the historical 'changeme123'."""
        self.login(self.hr)

        self.client.post(
            reverse('add_user'), self.payload(password1='', password2='')
        )

        self.assertFalse(
            any(u.check_password('changeme123') for u in User.objects.all())
        )

    def test_a_duplicate_username_is_refused(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'), self.payload(username='employe')
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(username='employe').count(), 1)

    def test_a_duplicate_email_is_refused(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'), self.payload(email='employe@example.com')
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='nouveau').exists())


class EditUserTests(LeaveTestCase):

    def test_hr_edits_an_employee(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('edit_user', args=[self.other_employee.id]),
            {'username': 'employe2', 'email': 'nouveau2@example.com',
             'first_name': 'Prénom', 'last_name': 'Nom',
             'role': 'EMPLOYEE', 'leave_entitlement': 25},
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.other_employee.refresh_from_db()
        self.assertEqual(self.other_employee.email, 'nouveau2@example.com')
        self.assertEqual(self.other_employee.leave_entitlement, 25)

    def test_the_edit_form_carries_no_password_field(self):
        self.login(self.hr)

        response = self.client.get(
            reverse('edit_user', args=[self.other_employee.id])
        )

        fields = response.context['form'].fields
        self.assertNotIn('password', fields)
        self.assertNotIn('password1', fields)
        self.assertNotIn('password2', fields)
