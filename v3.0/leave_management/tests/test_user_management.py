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
            reverse('add_user'),
            self.payload(password1='Ab3d', password2='Ab3d'),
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
            self.payload(
                username='martindupont',
                password1='martindupont1',
                password2='martindupont1',
            ),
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
            {
                'username': 'employe2',
                'email': 'nouveau2@example.com',
                'first_name': 'Prénom',
                'last_name': 'Nom',
                'role': 'EMPLOYEE',
                'leave_entitlement': 25,
            },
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


class RoleEscalationTests(LeaveTestCase):
    """
    Only a superuser may create, edit, delete or grant an RH or a
    Directeur Général account. Hiding the option in the dropdown is not
    enough: the server refuses the value as well.
    """

    def payload(self, **overrides):
        data = {
            'username': 'nouveau',
            'email': 'nouveau@example.com',
            'first_name': 'Nouveau',
            'last_name': 'Compte',
            'role': 'EMPLOYEE',
            'leave_entitlement': 30,
            'password1': 'Vraiment-Solide-2026',
            'password2': 'Vraiment-Solide-2026',
        }
        data.update(overrides)
        return data

    # -- the dropdown ----------------------------------------------------

    def test_hr_is_offered_only_the_employee_role(self):
        self.login(self.hr)

        response = self.client.get(reverse('add_user'))

        choices = response.context['form'].fields['role'].choices
        self.assertEqual([value for value, _ in choices], ['EMPLOYEE'])
        self.assertEqual([label for _, label in choices], ['Employé'])

    def test_ceo_is_offered_only_the_employee_role(self):
        self.login(self.ceo)

        response = self.client.get(reverse('add_user'))

        choices = response.context['form'].fields['role'].choices
        self.assertEqual([value for value, _ in choices], ['EMPLOYEE'])

    def test_the_superuser_is_offered_every_role(self):
        self.login(self.superuser)

        response = self.client.get(reverse('add_user'))

        choices = response.context['form'].fields['role'].choices
        self.assertEqual(
            sorted(value for value, _ in choices),
            ['CEO', 'EMPLOYEE', 'HR'],
        )

    # -- creation --------------------------------------------------------

    def test_hr_cannot_create_an_hr_account(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('add_user'), self.payload(role='HR')
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='nouveau').exists())
        self.assertIn('role', response.context['form'].errors)

    def test_hr_cannot_create_a_ceo_account(self):
        self.login(self.hr)

        self.client.post(reverse('add_user'), self.payload(role='CEO'))

        self.assertFalse(User.objects.filter(username='nouveau').exists())

    def test_ceo_cannot_create_an_hr_account(self):
        self.login(self.ceo)

        self.client.post(reverse('add_user'), self.payload(role='HR'))

        self.assertFalse(User.objects.filter(username='nouveau').exists())

    def test_hr_can_create_an_employee(self):
        self.login(self.hr)

        response = self.client.post(reverse('add_user'), self.payload())

        self.assertRedirects(response, reverse('manage_users'))
        self.assertEqual(User.objects.get(username='nouveau').role, 'EMPLOYEE')

    def test_the_superuser_can_create_an_hr_account(self):
        self.login(self.superuser)

        response = self.client.post(
            reverse('add_user'), self.payload(role='HR')
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.assertEqual(User.objects.get(username='nouveau').role, 'HR')

    def test_the_superuser_can_create_a_ceo_account(self):
        self.login(self.superuser)

        self.client.post(reverse('add_user'), self.payload(role='CEO'))

        self.assertEqual(User.objects.get(username='nouveau').role, 'CEO')

    # -- promotion -------------------------------------------------------

    def edit_payload(self, user, **overrides):
        data = {
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'role': user.role,
            'leave_entitlement': user.leave_entitlement,
        }
        data.update(overrides)
        return data

    def test_hr_cannot_promote_an_employee_to_hr(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('edit_user', args=[self.other_employee.id]),
            self.edit_payload(self.other_employee, role='HR'),
        )

        self.assertEqual(response.status_code, 200)
        self.other_employee.refresh_from_db()
        self.assertEqual(self.other_employee.role, 'EMPLOYEE')

    def test_hr_cannot_promote_an_employee_to_ceo(self):
        self.login(self.hr)

        self.client.post(
            reverse('edit_user', args=[self.other_employee.id]),
            self.edit_payload(self.other_employee, role='CEO'),
        )

        self.other_employee.refresh_from_db()
        self.assertEqual(self.other_employee.role, 'EMPLOYEE')

    def test_the_superuser_can_promote_an_employee(self):
        self.login(self.superuser)

        response = self.client.post(
            reverse('edit_user', args=[self.other_employee.id]),
            self.edit_payload(self.other_employee, role='HR'),
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.other_employee.refresh_from_db()
        self.assertEqual(self.other_employee.role, 'HR')

    # -- editing a privileged account ------------------------------------

    def test_hr_cannot_edit_another_hr_account(self):
        another_hr = self.make_user('rh2', 'HR')
        self.login(self.hr)

        response = self.client.get(reverse('edit_user', args=[another_hr.id]))

        self.assertRedirects(response, reverse('manage_users'))

    def test_hr_cannot_edit_the_ceo_account(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('edit_user', args=[self.ceo.id]),
            self.edit_payload(self.ceo, email='pirate@example.com'),
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.ceo.refresh_from_db()
        self.assertEqual(self.ceo.email, 'dg@example.com')

    def test_ceo_cannot_edit_the_hr_account(self):
        self.login(self.ceo)

        response = self.client.get(reverse('edit_user', args=[self.hr.id]))

        self.assertRedirects(response, reverse('manage_users'))

    def test_the_superuser_can_edit_an_hr_account(self):
        self.login(self.superuser)

        response = self.client.post(
            reverse('edit_user', args=[self.hr.id]),
            self.edit_payload(self.hr, first_name='Nouveau'),
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.hr.refresh_from_db()
        self.assertEqual(self.hr.first_name, 'Nouveau')

    # -- deleting a privileged account -----------------------------------

    def test_hr_cannot_delete_another_hr_account(self):
        another_hr = self.make_user('rh2', 'HR')
        self.login(self.hr)

        response = self.client.post(
            reverse('delete_user', args=[another_hr.id])
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.assertTrue(User.objects.filter(pk=another_hr.pk).exists())

    def test_hr_cannot_delete_the_ceo(self):
        self.login(self.hr)

        self.client.post(reverse('delete_user', args=[self.ceo.id]))

        self.assertTrue(User.objects.filter(pk=self.ceo.pk).exists())

    def test_ceo_cannot_delete_the_hr(self):
        self.login(self.ceo)

        self.client.post(reverse('delete_user', args=[self.hr.id]))

        self.assertTrue(User.objects.filter(pk=self.hr.pk).exists())

    def test_hr_can_delete_an_employee(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('delete_user', args=[self.other_employee.id])
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.assertFalse(
            User.objects.filter(pk=self.other_employee.pk).exists()
        )

    def test_the_superuser_can_delete_an_hr_account(self):
        self.login(self.superuser)

        self.client.post(reverse('delete_user', args=[self.hr.id]))

        self.assertFalse(User.objects.filter(pk=self.hr.pk).exists())

    # -- oneself ---------------------------------------------------------

    def test_nobody_can_delete_themselves(self):
        for user in (self.hr, self.ceo, self.superuser):
            with self.subTest(role=user.role, superuser=user.is_superuser):
                self.client.logout()
                self.login(user)
                response = self.client.post(
                    reverse('delete_user', args=[user.id])
                )
                self.assertRedirects(response, reverse('manage_users'))
                self.assertTrue(User.objects.filter(pk=user.pk).exists())

    def test_the_superuser_cannot_change_its_own_role(self):
        """
        The superuser is blocked from the edit screen altogether, which
        is the strongest form of "cannot change its own role".
        """
        self.login(self.superuser)

        response = self.client.post(
            reverse('edit_user', args=[self.superuser.id]),
            self.edit_payload(self.superuser, role='CEO'),
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.superuser.refresh_from_db()
        self.assertEqual(self.superuser.role, 'EMPLOYEE')

    def test_hr_cannot_change_its_own_role(self):
        self.login(self.hr)

        self.client.post(
            reverse('edit_user', args=[self.hr.id]),
            self.edit_payload(self.hr, role='CEO'),
        )

        self.hr.refresh_from_db()
        self.assertEqual(self.hr.role, 'HR')

    def test_the_role_field_is_disabled_when_editing_oneself(self):
        """
        Belt and braces: even if a privileged account ever reaches its own
        edit form, the role field ignores whatever the POST carries.
        """
        from leave_management.forms import UserEditForm

        form = UserEditForm(
            data=self.edit_payload(self.hr, role='CEO'),
            instance=self.hr,
            actor=self.hr,
        )

        self.assertTrue(form.fields['role'].disabled)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['role'], 'HR')
