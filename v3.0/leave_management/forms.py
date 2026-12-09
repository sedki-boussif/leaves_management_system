# leave_management/forms.py

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    Department,
    Holiday,
    LeaveRequest,
    NotificationPreference,
    Role,
    User,
)

#: The only role a non-superuser account may hand out.
EMPLOYEE_ONLY_CHOICES = [(Role.EMPLOYEE.value, Role.EMPLOYEE.label)]

#: Roles that carry approval powers, and may therefore only be granted by
#: a superuser. Re-exported from models so views can import either.
PRIVILEGED_ROLES = (Role.HR, Role.CEO)


def allowed_role_choices(actor):
    """
    Roles `actor` is allowed to assign.

    Only a superuser may create or promote an RH or a Directeur Général.
    Without this, any RH account could promote itself — or a colleague —
    to Directeur Général and approve its own leave.
    """
    if actor is not None and actor.is_superuser:
        return list(Role.choices)
    return list(EMPLOYEE_ONLY_CHOICES)


class ActorRoleMixin:
    """
    Restricts the `role` field to what the signed-in user may grant.

    Narrowing the dropdown is only the visible half: `clean_role` rejects
    a value that was not offered, so a hand-crafted POST gains nothing.
    """

    def __init__(self, *args, **kwargs):
        self.actor = kwargs.pop('actor', None)
        super().__init__(*args, **kwargs)

        self.allowed_roles = [
            value for value, _ in allowed_role_choices(self.actor)
        ]

        # The account's own current role always stays in the list, even
        # when the signed-in user may not grant it: a disabled or
        # unchanged field is validated against its stored value, which
        # would otherwise be rejected as "not a valid choice".
        choices = allowed_role_choices(self.actor)
        current = self.current_role()
        if current and current not in [value for value, _ in choices]:
            choices.append((current, dict(Role.choices).get(current, current)))
        self.fields['role'].choices = choices

        # Nobody changes their own role, not even a superuser: a disabled
        # field makes Django ignore whatever the POST contains and keep
        # the stored value.
        if self.editing_self():
            self.fields['role'].disabled = True
            self.fields[
                'role'
            ].help_text = "Vous ne pouvez pas modifier votre propre rôle."

    def current_role(self):
        """The role stored on the account being edited, if any."""
        instance = getattr(self, 'instance', None)
        if instance is not None and instance.pk is not None:
            return instance.role
        return None

    def editing_self(self):
        instance = getattr(self, 'instance', None)
        return bool(
            self.actor is not None
            and instance is not None
            and instance.pk is not None
            and instance.pk == self.actor.pk
        )

    def clean_role(self):
        role = self.cleaned_data.get('role')
        current = self.current_role()

        if self.editing_self():
            return current

        # Leaving a role as it is grants nothing.
        if role == current:
            return role

        if role not in self.allowed_roles:
            raise ValidationError(
                "Vous n'êtes pas autorisé à attribuer ce rôle. "
                "Seul un administrateur peut créer un compte RH ou "
                "Directeur Général."
            )
        return role


class LeaveRequestForm(forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ['start_date', 'end_date', 'reason']
        # Without these the generic field partial falls back to the model
        # field names, which renders "Start date" in a French interface.
        labels = {
            'start_date': 'Premier jour de congé',
            'end_date': 'Dernier jour de congé',
            'reason': 'Motif (optionnel)',
        }
        widgets = {
            'start_date': forms.DateInput(
                attrs={
                    'type': 'date',
                    'class': 'form-control tunisia-calendar',
                    'min': timezone.localdate().isoformat(),
                }
            ),
            'end_date': forms.DateInput(
                attrs={
                    'type': 'date',
                    'class': 'form-control tunisia-calendar',
                    'min': timezone.localdate().isoformat(),
                }
            ),
            'reason': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 3,
                    'placeholder': 'Optionnel : Expliquez brièvement la raison de votre congé',
                }
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        """
        `user` is the employee the request is for.

        It is optional only so that the form can still be built without
        one — the dates and the motif are validated either way — but the
        rules that depend on who is asking (an overlap with their own
        leave, their available balance) can only run when it is given.
        The view always passes it.
        """
        super().__init__(*args, **kwargs)
        self.user = user

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')

        # Every rule about a leave request lives in
        # services.workflow.submission_problems: the same function the
        # request screen shows warnings from and submit() re-checks under
        # the row lock. A rule written here instead could disagree with
        # the button the employee is looking at.
        from .services import workflow

        problems = workflow.submission_problems(
            self.user, start_date, end_date
        )
        if problems:
            raise ValidationError([problem.message for problem in problems])

        return cleaned_data


class HRReviewForm(forms.Form):
    """Form for HR to review leave requests"""

    DECISION_CHOICES = [
        ('approve', 'Approuver et envoyer au CEO'),
        ('reject', 'Rejeter (définitif)'),
    ]

    decision = forms.ChoiceField(
        choices=DECISION_CHOICES,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
        label="Décision RH",
    )

    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control',
                'rows': 5,
                'placeholder': 'Notes optionnelles:\n- Disponibilité de l\'équipe\n- Couverture du service\n- Solde de congés\n- Autres considérations...',
            }
        ),
        label="Notes de faisabilité (optionnelles)",
        help_text="Ces notes seront visibles par le CEO et l'employé.",
    )


class CEODecisionForm(forms.Form):
    """Form for CEO to make final decision on HR-approved requests"""

    DECISION_CHOICES = [
        ('approve', 'Approuver'),
        ('reject', 'Rejeter'),
    ]

    decision = forms.ChoiceField(
        choices=DECISION_CHOICES,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
        label="Décision finale",
    )

    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': "Commentaire à l'attention de l'employé et des RH…",
            }
        ),
        label="Commentaire du Directeur Général",
        help_text="Optionnel. Transmis à l'employé et aux RH, et conservé "
        "dans l'historique de la demande.",
    )

    def clean(self):
        cleaned_data = super().clean()
        # Optional on approval and on refusal alike. Where a comment is
        # given it is saved, e-mailed and shown on the employee's
        # dashboard; where it is not, the decision goes through as it is.
        cleaned_data['notes'] = (cleaned_data.get('notes') or '').strip()
        return cleaned_data


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ['date', 'description', 'is_recurring']
        widgets = {
            'date': forms.DateInput(
                attrs={'type': 'date', 'class': 'form-control'}
            ),
            'description': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'ex: Jour de l\'Aïd al-Fitr',
                }
            ),
            'is_recurring': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}
            ),
        }
        labels = {
            'is_recurring': 'Jour férié récurrent (se répète automatiquement chaque année)',
        }
        widgets = {
            'date': forms.DateInput(
                attrs={'type': 'date', 'class': 'form-control'}
            ),
            'description': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'ex: Jour de l\'An, Fête de l\'Indépendance',
                }
            ),
        }

    def clean_date(self):
        holiday_date = self.cleaned_data.get('date')
        if Holiday.objects.filter(date=holiday_date).exists():
            raise ValidationError(
                f"Un jour férié existe déjà pour le {holiday_date}"
            )
        return holiday_date


class EmployeeEntitlementForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['leave_entitlement']
        widgets = {
            'leave_entitlement': forms.NumberInput(
                attrs={'class': 'form-control', 'min': '0', 'max': '365'}
            ),
        }
        labels = {'leave_entitlement': 'Droit aux congés annuels (jours)'}

    def clean_leave_entitlement(self):
        entitlement = self.cleaned_data.get('leave_entitlement')
        if entitlement < 0:
            raise ValidationError(
                "Le droit aux congés ne peut pas être négatif"
            )
        if entitlement > 365:
            raise ValidationError(
                "Le droit aux congés ne peut pas dépasser 365 jours"
            )
        return entitlement


class LeaveBalanceForm(forms.Form):
    """
    Form for HR to correct an employee's remaining leave balance.

    Either an absolute target balance ("set the balance to 18 days") or a
    relative change ("remove 2 days") is entered; the view turns it into a
    LeaveAdjustment delta.
    """

    MODE_CHOICES = [
        ('absolute', 'Définir le solde restant à'),
        ('relative', 'Ajouter / retirer des jours'),
    ]

    mode = forms.ChoiceField(
        choices=MODE_CHOICES,
        initial='absolute',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
        label="Type de modification",
    )

    new_balance = forms.IntegerField(
        required=False,
        min_value=0,
        max_value=365,
        widget=forms.NumberInput(
            attrs={
                'class': 'form-control',
                'min': '0',
                'max': '365',
                'placeholder': 'ex: 18',
            }
        ),
        label="Nouveau solde restant (jours)",
    )

    delta = forms.IntegerField(
        required=False,
        min_value=-365,
        max_value=365,
        widget=forms.NumberInput(
            attrs={
                'class': 'form-control',
                'min': '-365',
                'max': '365',
                'placeholder': 'ex: -2 ou 5',
            }
        ),
        label="Jours à ajouter (+) ou à retirer (−)",
    )

    reason = forms.CharField(
        widget=forms.Textarea(
            attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': "ex: Report de 2 jours sur l'année précédente, "
                "jours exceptionnels accordés, correction de saisie...",
            }
        ),
        label="Motif",
        help_text="Obligatoire : ce motif est conservé dans l'historique.",
    )

    def __init__(self, *args, **kwargs):
        self.employee = kwargs.pop('employee', None)
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        mode = cleaned_data.get('mode')
        new_balance = cleaned_data.get('new_balance')
        delta = cleaned_data.get('delta')

        if mode == 'absolute':
            if new_balance is None:
                self.add_error(
                    'new_balance', "Veuillez indiquer le nouveau solde."
                )
            elif self.employee is not None:
                computed = new_balance - self.employee.remaining_days
                if computed == 0:
                    raise ValidationError(
                        f"Le solde est déjà de {new_balance} jours. Aucune modification."
                    )
                cleaned_data['computed_delta'] = computed
        else:
            if delta is None:
                self.add_error(
                    'delta', "Veuillez indiquer le nombre de jours."
                )
            elif delta == 0:
                self.add_error('delta', "La valeur ne peut pas être 0.")
            elif self.employee is not None:
                if self.employee.remaining_days + delta < 0:
                    self.add_error(
                        'delta',
                        f"Le solde deviendrait négatif "
                        f"({self.employee.remaining_days + delta} jours).",
                    )
                else:
                    cleaned_data['computed_delta'] = delta

        return cleaned_data


class UserEditForm(ActorRoleMixin, forms.ModelForm):
    """
    Form for HR/CEO to edit an existing user's details.

    Deliberately excludes the password fields: resetting someone else's
    password from this screen allowed an HR account to take over the
    superuser account. Password changes go through Django's own flows.

    Takes `actor=` — the signed-in user — which decides which roles the
    dropdown offers and accepts (see ActorRoleMixin).
    """

    class Meta:
        model = User
        fields = [
            'username',
            'email',
            'first_name',
            'last_name',
            'role',
            'department',
            'leave_entitlement',
        ]
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'role': forms.Select(attrs={'class': 'form-select'}),
            'department': forms.Select(attrs={'class': 'form-select'}),
            'leave_entitlement': forms.NumberInput(
                attrs={'class': 'form-control', 'min': '0', 'max': '365'}
            ),
        }
        labels = {
            'username': 'Nom d\'utilisateur',
            'email': 'Adresse e-mail',
            'first_name': 'Prénom',
            'last_name': 'Nom de famille',
            'role': 'Rôle',
            'department': 'Service',
            'leave_entitlement': 'Droit aux congés annuels (jours)',
        }

    def clean_username(self):
        username = self.cleaned_data.get('username')
        # Exclude the instance being edited, otherwise saving a user without
        # changing their username always fails as a duplicate.
        if (
            User.objects.filter(username=username)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise ValidationError(
                "Un utilisateur avec ce nom d'utilisateur existe déjà."
            )
        return username

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if (
            email
            and User.objects.filter(email=email)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise ValidationError(
                "Un utilisateur avec cette adresse e-mail existe déjà."
            )
        return email

    def clean_leave_entitlement(self):
        entitlement = self.cleaned_data.get('leave_entitlement')
        if entitlement is not None:
            if entitlement < 0:
                raise ValidationError(
                    "Le droit aux congés ne peut pas être négatif"
                )
            if entitlement > 365:
                raise ValidationError(
                    "Le droit aux congés ne peut pas dépasser 365 jours"
                )
        return entitlement


class UserRegistrationForm(ActorRoleMixin, UserCreationForm):
    """
    Form for creating new users.

    Takes `actor=` — the signed-in user — so that an RH or a Directeur
    Général can only create employees (see ActorRoleMixin).
    """

    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=30, required=True)
    last_name = forms.CharField(max_length=30, required=True)
    role = forms.ChoiceField(choices=Role.choices, required=True)
    leave_entitlement = forms.IntegerField(
        initial=30,
        min_value=0,
        max_value=365,
        help_text="Droit aux congés annuels en jours",
    )

    class Meta:
        model = User
        fields = (
            'username',
            'email',
            'first_name',
            'last_name',
            'role',
            'department',
            'leave_entitlement',
            'password1',
            'password2',
        )
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'role': forms.Select(attrs={'class': 'form-select'}),
            'department': forms.Select(attrs={'class': 'form-select'}),
            'leave_entitlement': forms.NumberInput(
                attrs={'class': 'form-control'}
            ),
        }
        labels = {
            'username': 'Nom d\'utilisateur',
            'email': 'Adresse e-mail',
            'first_name': 'Prénom',
            'last_name': 'Nom de famille',
            'role': 'Rôle',
            'department': 'Service',
            'leave_entitlement': 'Droit aux congés annuels (jours)',
        }

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email=email).exists():
            raise ValidationError(
                "Un utilisateur avec cette adresse e-mail existe déjà."
            )
        return email

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if User.objects.filter(username=username).exists():
            raise ValidationError(
                "Un utilisateur avec ce nom d'utilisateur existe déjà."
            )
        return username


class ProfileForm(forms.ModelForm):
    """
    What a person may change about their own account.

    Not the role, and not the entitlement: those belong to HR and to a
    superuser. The service is here because the person knows it better
    than anyone, and the notification preference is theirs by definition
    (brief: "Each person chooses in their profile").
    """

    class Meta:
        model = User
        fields = [
            'first_name',
            'last_name',
            'email',
            'department',
            'notification_preference',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'department': forms.Select(attrs={'class': 'form-select'}),
            'notification_preference': forms.RadioSelect(),
        }
        labels = {
            'first_name': 'Prénom',
            'last_name': 'Nom de famille',
            'email': 'Adresse e-mail',
            'department': 'Service',
            'notification_preference': 'Notifications',
        }
        help_texts = {
            'notification_preference': (
                "À chaque demande, ou un seul résumé par jour à 8 h."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # An empty service is a real answer, not a missing one.
        self.fields['department'].empty_label = 'Aucun service'
        self.fields[
            'notification_preference'
        ].choices = NotificationPreference.choices

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if (
            email
            and User.objects.filter(email=email)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise ValidationError(
                "Un utilisateur avec cette adresse e-mail existe déjà."
            )
        return email


class DepartmentForm(forms.ModelForm):
    """A service, added by HR from « Employés et soldes »."""

    class Meta:
        model = Department
        fields = ['name']
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'ex : Formation',
                }
            ),
        }
        labels = {'name': 'Nom du service'}

    def clean_name(self):
        name = (self.cleaned_data.get('name') or '').strip()
        if (
            Department.objects.filter(name__iexact=name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise ValidationError("Ce service existe déjà.")
        return name
