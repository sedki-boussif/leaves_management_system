"""
« Nouvelle demande »: the calendar, the live summary, the confirmation.

Three things are being pinned here.

**The summary tells the truth.** Every figure and every warning comes
from services.balance and workflow.submission_problems, the same
functions the form validates with and submit() re-checks under the row
lock, so the disabled "Envoyer" button and the server can never
disagree. The cases are the ones that actually bite: a Sunday, a public
holiday, a leave across 31 December, an overlap with the employee's own
request, a balance eaten by days already awaiting a decision.

**It works without JavaScript.** Picking a day posts the form; HTMX
turns that into a fragment swap, and without it the whole page is
re-rendered with the same selection. The tests below drive the plain
POST path, which is the one that has no JavaScript in it at all.

**The motif never travels in a URL.** A motif can be private — an
illness, a bereavement — and a query string is written to the browser's
history and to the web server's access log. Nothing on this screen
navigates by GET; `test_the_motif_never_reaches_a_url` is the guard.
"""

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from leave_management.models import LeaveRequest, LeaveStatus

from .base import LeaveTestCase, next_monday, same_year_monday

#: Weekday names as the interface writes them, repeated here on purpose:
#: a test that imported them from the code under test would pass whatever
#: the code said.
WEEKDAYS = [
    'lundi',
    'mardi',
    'mercredi',
    'jeudi',
    'vendredi',
    'samedi',
    'dimanche',
]


def weekdays_between(start, end):
    """
    Working days in a range, counted independently of the application.

    The company works Monday to Saturday, so this is every day that is
    not a Sunday. Written out here so that a test of the day count is
    not checking the code against itself.
    """
    total, day = 0, start
    while day <= end:
        if day.weekday() != 6:
            total += 1
        day += timedelta(days=1)
    return total


class PickerBaseTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.employee)
        self.today = timezone.localdate()
        # A month that is always in the future, whenever the suite runs.
        # Hardcoding "December 2026" made these tests pass in November
        # and fail in December, which is the worst kind of test.
        self.month = date(self.today.year + 1, 12, 1)
        self.month_param = str(self.month.year) + '-12'

    def day(self, number):
        return self.month.replace(day=number)

    def label(self, day, extra=''):
        """The aria-label the calendar is expected to render."""
        name = WEEKDAYS[day.weekday()]
        return name + ' ' + str(day.day) + ' décembre ' + str(day.year) + extra

    def page(self, **data):
        """The whole screen, as a browser without JavaScript posts it."""
        if data:
            response = self.client.post(reverse('submit_leave_request'), data)
        else:
            response = self.client.get(reverse('submit_leave_request'))
        self.assertEqual(response.status_code, 200)
        return response

    def fragment(self, **data):
        """The picker alone, as HTMX asks for it."""
        response = self.client.post(reverse('request_picker'), data)
        self.assertEqual(response.status_code, 200)
        return response

    def summary(self, start, end):
        response = self.fragment(
            start_date=start.isoformat(), end_date=end.isoformat()
        )
        return response.context['summary'], response.context['problems']


class CalendarTests(PickerBaseTests):
    def test_it_opens_on_the_current_month_with_nothing_chosen(self):
        response = self.page()

        self.assertEqual(
            response.context['calendar']['month'], self.today.month
        )
        self.assertEqual(response.context['calendar']['year'], self.today.year)
        self.assertIsNone(response.context['start_date'])
        self.assertIsNone(response.context['end_date'])
        self.assertFalse(response.context['can_send'])

    def test_every_day_of_the_month_is_there(self):
        from calendar import monthrange

        response = self.page()
        days = [
            cell
            for row in response.context['calendar']['rows']
            for cell in row
            if cell
        ]

        self.assertEqual(
            len(days), monthrange(self.today.year, self.today.month)[1]
        )

    def test_a_day_is_a_real_button_with_a_full_label(self):
        fifteenth = self.day(15)

        response = self.page(month=self.month_param)

        self.assertContains(
            response, 'aria-label="' + self.label(fifteenth) + '"'
        )
        self.assertContains(
            response, 'name="pick" value="' + fifteenth.isoformat() + '"'
        )

    def test_a_holiday_is_named_in_its_label(self):
        holiday = self.day(17)
        self.make_holiday(holiday, 'Fête de la Révolution')

        response = self.page(month=self.month_param)

        self.assertContains(
            response,
            'aria-label="'
            + self.label(holiday, ', jour férié : Fête de la Révolution')
            + '"',
        )

    def test_a_sunday_says_so_in_its_label(self):
        sunday = next(
            self.day(number)
            for number in range(1, 29)
            if self.day(number).weekday() == 6
        )

        response = self.page(month=self.month_param)

        self.assertContains(
            response, 'aria-label="' + self.label(sunday, ', dimanche') + '"'
        )

    def test_the_non_working_days_come_from_the_balance_service(self):
        """
        Not from the template testing weekday == 6: this is what keeps
        the shading and the day count the same answer.
        """
        from leave_management.services import balance, calendars

        self.make_holiday(self.day(17), 'Fête de la Révolution')
        grid = calendars.month_grid(self.employee, self.month.year, 12)

        for row in grid['rows']:
            for cell in row:
                if not cell:
                    continue
                with self.subTest(day=cell['date']):
                    self.assertEqual(
                        bool(cell['off_kind']),
                        not balance.is_working_day(
                            cell['date'], grid['holidays']
                        ),
                    )

    def test_a_past_day_is_not_a_button(self):
        response = self.page()
        yesterday = self.today - timedelta(days=1)

        if yesterday.month == self.today.month:
            self.assertNotContains(
                response, f'value="{yesterday.isoformat()}"'
            )
            self.assertContains(response, 'day--past')

    def test_the_employee_s_own_leave_is_marked(self):
        start = self.day(7)
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=2),
            status=LeaveStatus.APPROVED,
            days=3,
        )

        response = self.page(month=self.month_param)
        marked = [
            cell['date']
            for row in response.context['calendar']['rows']
            for cell in row
            if cell and cell['mine'] == 'approved'
        ]

        self.assertEqual(len(marked), 3)
        self.assertContains(response, 'congé approuvé')

    def test_a_pending_request_is_marked_differently(self):
        start = next_monday(weeks=3)
        self.make_request(self.employee, start, start, days=1)

        response = self.page(month=f'{start.year:04d}-{start.month:02d}')

        self.assertContains(response, 'demande en attente')

    def test_a_colleague_s_leave_is_not_marked(self):
        start = self.day(7)
        self.make_request(
            self.other_employee,
            start,
            start + timedelta(days=2),
            status=LeaveStatus.APPROVED,
            days=3,
        )

        response = self.page(month=self.month_param)
        marked = [
            cell
            for row in response.context['calendar']['rows']
            for cell in row
            if cell and cell['mine']
        ]

        self.assertEqual(marked, [])

    def test_the_months_move_backwards_and_forwards(self):
        response = self.page(month=self.month_param)

        year = self.month.year
        self.assertEqual(
            response.context['calendar']['previous_month'],
            str(year) + '-11',
        )
        self.assertEqual(
            response.context['calendar']['next_month'],
            str(year + 1) + '-01',
        )

    def test_december_rolls_over_to_january(self):
        from leave_management.services.calendars import shift_month

        self.assertEqual(shift_month(2026, 12, 1), (2027, 1))
        self.assertEqual(shift_month(2026, 1, -1), (2025, 12))

    def test_there_is_nothing_before_this_month_to_go_back_to(self):
        response = self.page()

        self.assertFalse(response.context['calendar']['has_previous'])
        self.assertContains(response, 'aria-label="Mois précédent"')
        self.assertContains(response, 'disabled')

    def test_an_absurd_month_shows_a_month_rather_than_raising(self):
        for raw in ('2027-13', 'abc', '', '9999-99', '2027'):
            with self.subTest(month=raw):
                response = self.page(month=raw)

                self.assertEqual(response.status_code, 200)
                self.assertTrue(
                    1 <= response.context['calendar']['month'] <= 12
                )

    def test_the_month_follows_the_chosen_day(self):
        """Picking in March and being shown this month would be a bug."""
        march = date(self.today.year + 1, 3, 8)

        response = self.fragment(
            start_date=march.isoformat(),
            end_date=(march + timedelta(days=4)).isoformat(),
        )

        self.assertEqual(response.context['calendar']['month'], 3)
        self.assertEqual(
            response.context['calendar']['year'], self.today.year + 1
        )


class PickingTests(PickerBaseTests):
    """Two taps: the first day, then the last."""

    def test_the_first_tap_chooses_one_day(self):
        monday = same_year_monday()

        response = self.fragment(pick=monday.isoformat())

        self.assertEqual(response.context['start_date'], monday)
        self.assertEqual(response.context['end_date'], monday)

    def test_the_second_tap_closes_the_range(self):
        monday = same_year_monday()
        friday = monday + timedelta(days=4)

        response = self.fragment(
            start_date=monday.isoformat(),
            end_date=monday.isoformat(),
            pick=friday.isoformat(),
        )

        self.assertEqual(response.context['start_date'], monday)
        self.assertEqual(response.context['end_date'], friday)

    def test_a_tap_before_the_first_day_starts_again_there(self):
        monday = same_year_monday(weeks=2)
        earlier = monday - timedelta(days=3)

        response = self.fragment(
            start_date=monday.isoformat(),
            end_date=monday.isoformat(),
            pick=earlier.isoformat(),
        )

        self.assertEqual(response.context['start_date'], earlier)
        self.assertEqual(response.context['end_date'], earlier)

    def test_a_tap_on_a_finished_range_starts_a_new_one(self):
        monday = same_year_monday()
        friday = monday + timedelta(days=4)
        later = monday + timedelta(days=10)

        response = self.fragment(
            start_date=monday.isoformat(),
            end_date=friday.isoformat(),
            pick=later.isoformat(),
        )

        self.assertEqual(response.context['start_date'], later)
        self.assertEqual(response.context['end_date'], later)

    def test_the_same_day_twice_is_a_one_day_request(self):
        monday = same_year_monday()

        response = self.fragment(
            start_date=monday.isoformat(),
            end_date=monday.isoformat(),
            pick=monday.isoformat(),
        )

        self.assertEqual(response.context['start_date'], monday)
        self.assertEqual(response.context['end_date'], monday)
        self.assertEqual(response.context['summary']['days'], 1)
        self.assertTrue(response.context['can_send'])

    def test_a_past_day_cannot_be_picked_even_by_hand(self):
        yesterday = self.today - timedelta(days=1)

        response = self.fragment(pick=yesterday.isoformat())

        self.assertIsNone(response.context['start_date'])

    def test_the_chosen_days_carry_aria_pressed(self):
        monday = same_year_monday()

        response = self.fragment(pick=monday.isoformat())

        self.assertContains(response, 'aria-pressed="true"')

    def test_nonsense_dates_do_not_raise(self):
        for raw in ('hier', '2026-13-45', '', '32/12/2026'):
            with self.subTest(value=raw):
                response = self.fragment(start_date=raw, end_date=raw)

                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.context['summary'])


class SummaryTests(PickerBaseTests):
    """What the dates would cost, and every reason they would be refused."""

    def test_a_plain_week_counts_its_working_days(self):
        monday = same_year_monday()

        summary, problems = self.summary(monday, monday + timedelta(days=5))

        self.assertEqual(summary['days'], 6)  # Monday to Saturday
        self.assertEqual(problems, [])

    def test_a_sunday_is_not_counted_and_is_named(self):
        monday = same_year_monday()
        sunday = monday + timedelta(days=6)

        summary, _ = self.summary(monday, sunday)

        self.assertEqual(summary['days'], 6)
        self.assertEqual(
            [(day, kind) for day, kind, _ in summary['excluded']],
            [(sunday, 'sunday')],
        )

    def test_a_holiday_is_not_counted_and_is_named(self):
        monday = same_year_monday()
        wednesday = monday + timedelta(days=2)
        self.make_holiday(wednesday, 'Fête de la Révolution')

        summary, _ = self.summary(monday, monday + timedelta(days=4))

        self.assertEqual(summary['days'], 4)
        self.assertEqual(
            summary['excluded'],
            [(wednesday, 'holiday', 'Fête de la Révolution')],
        )

    def test_the_excluded_days_are_shown_with_their_reason(self):
        monday = same_year_monday()
        wednesday = monday + timedelta(days=2)
        self.make_holiday(wednesday, 'Fête de la Révolution')

        response = self.fragment(
            start_date=monday.isoformat(),
            end_date=(monday + timedelta(days=6)).isoformat(),
        )

        self.assertContains(response, 'Non comptés')
        self.assertContains(response, 'Fête de la Révolution')

    def test_a_single_day(self):
        monday = same_year_monday()

        summary, problems = self.summary(monday, monday)

        self.assertEqual(summary['days'], 1)
        self.assertEqual(problems, [])

    def test_a_single_sunday_counts_nothing_and_is_refused(self):
        sunday = same_year_monday() + timedelta(days=6)

        summary, problems = self.summary(sunday, sunday)

        self.assertEqual(summary['days'], 0)
        self.assertEqual([p.code for p in problems], ['NO_WORKING_DAY'])

    def test_an_end_before_the_start_has_no_summary_and_one_warning(self):
        monday = same_year_monday()

        summary, problems = self.summary(monday, monday - timedelta(days=2))

        self.assertIsNone(summary)
        self.assertEqual([p.code for p in problems], ['END_BEFORE_START'])

    def test_past_dates_are_refused(self):
        start = self.today - timedelta(days=5)

        _, problems = self.summary(start, start + timedelta(days=2))

        self.assertIn('PAST', [p.code for p in problems])

    def test_the_balance_after_the_request(self):
        monday = same_year_monday()

        summary, _ = self.summary(monday, monday + timedelta(days=4))

        self.assertEqual(summary['available'], 30)
        self.assertEqual(summary['after'], 25)

    def test_days_awaiting_a_decision_are_already_spent(self):
        """Phase 1's rule: pending days cannot be requested twice."""
        first = same_year_monday()
        self.make_request(
            self.employee, first, first + timedelta(days=4), days=5
        )

        second = same_year_monday(weeks=4)
        summary, _ = self.summary(second, second + timedelta(days=4))

        self.assertEqual(summary['available'], 25)
        self.assertEqual(summary['after'], 20)

    def test_an_insufficient_balance_is_a_warning_and_blocks_sending(self):
        small = self.make_user('petit', 'EMPLOYEE', entitlement=6)
        self.client.logout()
        self.login(small)
        first = same_year_monday()
        self.make_request(small, first, first + timedelta(days=4), days=5)

        second = same_year_monday(weeks=4)
        response = self.fragment(
            start_date=second.isoformat(),
            end_date=(second + timedelta(days=4)).isoformat(),
        )

        self.assertFalse(response.context['can_send'])
        self.assertContains(response, 'Solde insuffisant')
        self.assertContains(response, 'déjà en attente de validation')
        self.assertContains(response, 'disabled')

    def test_an_overlap_with_an_own_pending_request(self):
        start = same_year_monday()
        self.make_request(
            self.employee, start, start + timedelta(days=4), days=5
        )

        response = self.fragment(
            start_date=(start + timedelta(days=2)).isoformat(),
            end_date=(start + timedelta(days=6)).isoformat(),
        )

        self.assertFalse(response.context['can_send'])
        self.assertContains(response, 'déjà une demande sur cette période')

    def test_an_overlap_with_an_own_approved_request(self):
        start = same_year_monday()
        self.make_request(
            self.employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.APPROVED,
            days=5,
        )

        _, problems = self.summary(start, start)

        self.assertIn('OVERLAP', [p.code for p in problems])

    def test_a_colleague_s_leave_does_not_block_the_dates(self):
        start = same_year_monday()
        self.make_request(
            self.other_employee,
            start,
            start + timedelta(days=4),
            status=LeaveStatus.APPROVED,
            days=5,
        )

        _, problems = self.summary(start, start + timedelta(days=4))

        self.assertEqual(problems, [])

    def test_a_leave_across_31_december_is_split_per_year(self):
        year = self.today.year + 2
        start, end = date(year, 12, 28), date(year + 1, 1, 5)

        response = self.fragment(
            start_date=start.isoformat(), end_date=end.isoformat()
        )
        summary = response.context['summary']

        self.assertTrue(summary['spans_two_years'])
        self.assertEqual(
            [entry['year'] for entry in summary['years']], [year, year + 1]
        )
        # Counted here independently — every day of the range that is
        # not a Sunday, there being no holiday on file — rather than
        # written as a number, which would only be right for one year.
        self.assertEqual(
            [entry['days'] for entry in summary['years']],
            [
                weekdays_between(start, date(year, 12, 31)),
                weekdays_between(date(year + 1, 1, 1), end),
            ],
        )
        self.assertContains(response, str(year))
        self.assertContains(response, 'Restera')

    def test_each_year_of_a_split_has_its_own_balance(self):
        year = self.today.year + 2
        small = self.make_user('petit', 'EMPLOYEE', entitlement=3)
        self.client.logout()
        self.login(small)

        start, end = date(year, 12, 28), date(year + 1, 1, 5)

        response = self.fragment(
            start_date=start.isoformat(), end_date=end.isoformat()
        )
        summary = response.context['summary']

        # Three days of entitlement in each year, against what each half
        # of the range actually asks for.
        self.assertEqual(
            summary['years'][0]['after'],
            3 - weekdays_between(start, date(year, 12, 31)),
        )
        self.assertEqual(
            summary['years'][1]['after'],
            3 - weekdays_between(date(year + 1, 1, 1), end),
        )
        self.assertFalse(response.context['can_send'])
        # Whichever year is short is named in the warning: "solde
        # insuffisant" without a year is unanswerable when a leave
        # straddles 31 December. Which year that is depends on where the
        # Sundays fall, so it is read from the figures, not assumed.
        short = [
            entry['year'] for entry in summary['years'] if entry['after'] < 0
        ]
        self.assertTrue(short)
        for shortfall_year in short:
            self.assertContains(response, f'pour {shortfall_year}')

    def test_the_summary_is_announced(self):
        response = self.page()

        self.assertContains(response, 'aria-live="polite"')

    def test_the_phase_1_sentence_is_still_on_the_page(self):
        year = self.today.year
        self.make_request(
            self.employee, date(year, 3, 2), date(year, 3, 6), days=5
        )

        response = self.page()

        self.assertContains(response, 'Solde disponible : 25 jours')
        self.assertContains(response, 'dont 5 en attente de validation')


class WithoutJavaScriptTests(PickerBaseTests):
    """
    The same screen, with every HTMX attribute ignored.

    A day button then submits the form to this page, which re-renders it
    — so the test is that a POST carrying `pick` changes the selection
    and saves nothing.
    """

    def test_picking_a_day_re_renders_and_saves_nothing(self):
        monday = same_year_monday()

        response = self.page(pick=monday.isoformat())

        self.assertEqual(response.context['start_date'], monday)
        self.assertFalse(LeaveRequest.objects.exists())

    def test_changing_month_saves_nothing(self):
        response = self.page(month='2027-03')

        self.assertEqual(response.context['calendar']['month'], 3)
        self.assertFalse(LeaveRequest.objects.exists())

    def test_the_two_date_fields_are_a_way_in_of_their_own(self):
        monday = same_year_monday()

        response = self.page(
            apercu='1',
            start_date=monday.isoformat(),
            end_date=(monday + timedelta(days=4)).isoformat(),
        )

        self.assertEqual(response.context['summary']['days'], 5)
        self.assertFalse(LeaveRequest.objects.exists())

    def test_the_date_fields_are_in_the_page(self):
        response = self.page()

        self.assertContains(response, 'name="start_date"')
        self.assertContains(response, 'name="end_date"')
        self.assertContains(response, 'type="date"')

    def test_the_motif_survives_picking_a_day(self):
        """
        It comes back in the POST, so the re-rendered page still has it —
        which is the whole reason the form is posted rather than
        navigated by GET.
        """
        monday = same_year_monday()

        response = self.page(
            pick=monday.isoformat(), reason='Vacances en famille'
        )

        self.assertContains(response, 'Vacances en famille')

    def test_a_preview_never_writes_whatever_else_it_carries(self):
        monday = same_year_monday()

        self.page(
            pick=monday.isoformat(),
            start_date=monday.isoformat(),
            end_date=(monday + timedelta(days=4)).isoformat(),
            reason='Vacances',
        )

        self.assertFalse(LeaveRequest.objects.exists())


class MotifPrivacyTests(PickerBaseTests):
    """
    The motif is never put in a URL.

    It can be a medical reason or a bereavement; a query string ends up
    in the browser's history, in the Referer header of the next request,
    and in the web server's access log, none of which anybody chose.
    """

    def test_the_motif_never_reaches_a_url(self):
        import re

        response = self.page()
        html = response.content.decode()

        # 1. nothing on this screen navigates by GET
        self.assertNotIn('formmethod="get"', html)
        for form in re.findall(r'<form[^>]*>', html):
            if 'method="post"' not in form.lower():
                self.assertNotIn('submit-request', form)

        # 2. the motif is in the POST form, and no hx-get carries it
        self.assertIn('name="reason"', html)
        self.assertNotIn('hx-get', html)

        # 3. no link or action already contains it
        self.assertNotIn('reason=', html)

    def test_the_picker_endpoint_is_posted_to(self):
        response = self.page()

        self.assertContains(response, f'hx-post="{reverse("request_picker")}"')

    def test_a_motif_sent_by_get_is_not_echoed_into_the_page(self):
        """
        Somebody could still type one into a URL by hand. It must not be
        put back into the form, where the next picked day would carry it
        onwards.
        """
        response = self.client.get(
            reverse('submit_leave_request'),
            {'reason': 'Rendez-vous médical'},
        )

        self.assertNotContains(response, 'Rendez-vous médical')

    def test_the_reason_still_reaches_the_saved_request(self):
        monday = same_year_monday()

        self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': monday.isoformat(),
                'end_date': (monday + timedelta(days=4)).isoformat(),
                'reason': 'Vacances en famille',
                'envoyer': '1',
            },
        )

        self.assertEqual(
            LeaveRequest.objects.get().reason, 'Vacances en famille'
        )


class SubmitTests(PickerBaseTests):
    def test_a_valid_request_is_saved_and_confirmed(self):
        monday = same_year_monday()

        response = self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': monday.isoformat(),
                'end_date': (monday + timedelta(days=4)).isoformat(),
                'reason': 'Vacances',
                'envoyer': '1',
            },
        )

        leave = LeaveRequest.objects.get()
        self.assertEqual(leave.status, LeaveStatus.PENDING)
        self.assertEqual(leave.number_of_days, 5)
        self.assertRedirects(
            response, reverse('request_submitted', args=[leave.pk])
        )

    def test_the_server_refuses_what_the_button_was_disabled_for(self):
        """
        The screen disables "Envoyer"; the server still checks. This is
        the path a tampered form or a stale page takes.
        """
        start = same_year_monday()
        self.make_request(
            self.employee, start, start + timedelta(days=4), days=5
        )

        response = self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': (start + timedelta(days=4)).isoformat(),
                'envoyer': '1',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'déjà une demande sur cette période')
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_a_past_date_posted_by_hand_is_refused(self):
        start = self.today - timedelta(days=4)

        response = self.client.post(
            reverse('submit_leave_request'),
            {
                'start_date': start.isoformat(),
                'end_date': (start + timedelta(days=2)).isoformat(),
                'envoyer': '1',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'ne peut pas être dans le passé')
        self.assertFalse(LeaveRequest.objects.exists())


class ConfirmationTests(PickerBaseTests):
    def setUp(self):
        super().setUp()
        self.leave = self.make_request(
            self.employee,
            next_monday(weeks=2),
            next_monday(weeks=2) + timedelta(days=4),
            days=5,
        )

    def test_it_shows_the_period_the_days_and_the_timeline(self):
        response = self.client.get(
            reverse('request_submitted', args=[self.leave.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Demande envoyée')
        self.assertContains(response, '5 j ouvrables')
        self.assertContains(response, 'Soumis')
        self.assertContains(response, 'timeline__step')

    def test_it_says_the_rh_were_told(self):
        response = self.client.get(
            reverse('request_submitted', args=[self.leave.pk])
        )

        self.assertContains(response, 'Les RH ont été prévenues')

    def test_it_offers_the_way_back(self):
        response = self.client.get(
            reverse('request_submitted', args=[self.leave.pk])
        )

        self.assertContains(response, reverse('employee_dashboard'))
        self.assertContains(response, reverse('my_requests'))

    def test_somebody_else_s_request_is_a_404(self):
        theirs = self.make_request(
            self.other_employee, next_monday(weeks=3), next_monday(weeks=3)
        )

        response = self.client.get(
            reverse('request_submitted', args=[theirs.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_it_requires_a_login(self):
        self.client.logout()

        response = self.client.get(
            reverse('request_submitted', args=[self.leave.pk])
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_reloading_it_submits_nothing(self):
        before = LeaveRequest.objects.count()

        self.client.get(reverse('request_submitted', args=[self.leave.pk]))
        self.client.get(reverse('request_submitted', args=[self.leave.pk]))

        self.assertEqual(LeaveRequest.objects.count(), before)


class PickerAccessTests(LeaveTestCase):
    def test_the_picker_needs_a_login(self):
        response = self.client.post(reverse('request_picker'))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_the_picker_only_ever_shows_the_caller_s_own_leave(self):
        start = next_monday(weeks=2)
        self.make_request(
            self.other_employee,
            start,
            start + timedelta(days=2),
            status=LeaveStatus.APPROVED,
            days=3,
            reason='Motif du collègue',
        )
        self.login(self.employee)

        response = self.client.post(
            reverse('request_picker'),
            {'month': str(start.year) + '-' + format(start.month, '02d')},
        )

        self.assertNotContains(response, 'Motif du collègue')
        self.assertNotContains(response, 'congé approuvé')

    def test_hr_and_the_dg_use_the_same_screen_for_their_own_leave(self):
        for actor in (self.hr, self.ceo):
            with self.subTest(role=actor.role):
                self.client.logout()
                self.login(actor)

                response = self.client.get(reverse('submit_leave_request'))

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'name="pick"')
