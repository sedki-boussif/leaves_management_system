"""
The Department model, the department FK and the notification preference.

The conflict logic that uses a service arrives in 4c; what matters here is
that the field exists, that it is optional, and that deleting a service
never takes its people with it.
"""

from django.db import IntegrityError, transaction
from django.urls import reverse

from leave_management.models import Department, NotificationPreference, User

from .base import LeaveTestCase


class DepartmentModelTests(LeaveTestCase):

    def test_a_service_has_a_name(self):
        service = Department.objects.create(name='Formation')
        self.assertEqual(str(service), 'Formation')

    def test_the_name_is_unique(self):
        Department.objects.create(name='Formation')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Department.objects.create(name='Formation')

    def test_services_are_listed_alphabetically(self):
        for name in ('Formation', 'Administration', 'Comptabilité'):
            Department.objects.create(name=name)

        self.assertEqual(
            [d.name for d in Department.objects.all()],
            ['Administration', 'Comptabilité', 'Formation'],
        )


class UserDepartmentTests(LeaveTestCase):

    def test_an_account_starts_without_a_service(self):
        self.assertIsNone(self.employee.department)

    def test_a_service_can_be_assigned(self):
        service = Department.objects.create(name='Formation')
        self.employee.department = service
        self.employee.save()

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.department, service)

    def test_deleting_a_service_keeps_its_people(self):
        """SET_NULL: a service is an attribute, not an owner."""
        service = Department.objects.create(name='Formation')
        self.employee.department = service
        self.employee.save()

        service.delete()

        self.employee.refresh_from_db()
        self.assertTrue(User.objects.filter(pk=self.employee.pk).exists())
        self.assertIsNone(self.employee.department)

    def test_the_members_reverse_name(self):
        service = Department.objects.create(name='Formation')
        self.employee.department = service
        self.employee.save()

        self.assertEqual(list(service.members.all()), [self.employee])


class NotificationPreferenceTests(LeaveTestCase):

    def test_the_default_is_per_request(self):
        self.assertEqual(
            self.employee.notification_preference, NotificationPreference.EACH
        )

    def test_the_stored_values(self):
        self.assertEqual(NotificationPreference.EACH, 'EACH')
        self.assertEqual(NotificationPreference.DAILY, 'DAILY')

    def test_the_french_labels(self):
        self.assertEqual(
            NotificationPreference.EACH.label, 'À chaque demande'
        )
        self.assertEqual(
            NotificationPreference.DAILY.label, 'Résumé quotidien (08:00)'
        )

    def test_it_can_be_changed(self):
        self.employee.notification_preference = NotificationPreference.DAILY
        self.employee.save()

        self.employee.refresh_from_db()
        self.assertEqual(
            self.employee.notification_preference, NotificationPreference.DAILY
        )


class UserFormsCarryTheServiceTests(LeaveTestCase):

    def test_the_add_form_offers_a_service(self):
        self.login(self.hr)

        response = self.client.get(reverse('add_user'))

        self.assertIn('department', response.context['form'].fields)

    def test_the_edit_form_offers_a_service(self):
        self.login(self.hr)

        response = self.client.get(
            reverse('edit_user', args=[self.other_employee.id])
        )

        self.assertIn('department', response.context['form'].fields)

    def test_hr_can_set_a_service_when_editing(self):
        service = Department.objects.create(name='Formation')
        self.login(self.hr)

        response = self.client.post(
            reverse('edit_user', args=[self.other_employee.id]),
            {
                'username': self.other_employee.username,
                'email': self.other_employee.email,
                'first_name': 'Prénom',
                'last_name': 'Nom',
                'role': 'EMPLOYEE',
                'department': service.pk,
                'leave_entitlement': 30,
            },
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.other_employee.refresh_from_db()
        self.assertEqual(self.other_employee.department, service)

    def test_a_service_is_optional_when_editing(self):
        self.login(self.hr)

        response = self.client.post(
            reverse('edit_user', args=[self.other_employee.id]),
            {
                'username': self.other_employee.username,
                'email': self.other_employee.email,
                'first_name': 'Prénom',
                'last_name': 'Nom',
                'role': 'EMPLOYEE',
                'department': '',
                'leave_entitlement': 30,
            },
        )

        self.assertRedirects(response, reverse('manage_users'))
        self.other_employee.refresh_from_db()
        self.assertIsNone(self.other_employee.department)


class DepartmentAdminTests(LeaveTestCase):

    def test_a_superuser_can_open_the_service_list(self):
        Department.objects.create(name='Formation')
        self.superuser.is_staff = True
        self.superuser.save()
        self.login(self.superuser)

        response = self.client.get(
            '/etoile-formation-conge/admin/leave_management/department/'
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Formation')

    def test_the_list_counts_members_without_a_query_per_row(self):
        service = Department.objects.create(name='Formation')
        for index in range(5):
            self.make_user(f'membre{index}', 'EMPLOYEE').department = service
        User.objects.filter(username__startswith='membre').update(
            department=service
        )
        self.superuser.is_staff = True
        self.superuser.save()
        self.login(self.superuser)

        url = '/etoile-formation-conge/admin/leave_management/department/'
        self.client.get(url)  # warm-up

        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as first:
            self.client.get(url)

        Department.objects.create(name='Comptabilité')
        with CaptureQueriesContext(connection) as second:
            self.client.get(url)

        self.assertEqual(
            len(first.captured_queries), len(second.captured_queries)
        )
