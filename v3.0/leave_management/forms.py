# leave_management/forms.py

from django import forms
from django.core.exceptions import ValidationError
from django.contrib.auth.forms import UserCreationForm
from datetime import date
from .models import LeaveRequest, Holiday, User


class LeaveRequestForm(forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ['start_date', 'end_date', 'reason']
        widgets = {
            'start_date': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control tunisia-calendar',
                'min': date.today().isoformat()
            }),
            'end_date': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control tunisia-calendar',
                'min': date.today().isoformat()
            }),
            'reason': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Optionnel : Expliquez brièvement la raison de votre congé'
            }),
        }
    
    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        
        if start_date and end_date:
            if start_date < date.today():
                raise ValidationError("La date de début ne peut pas être dans le passé")
            
            if end_date < start_date:
                raise ValidationError("La date de fin doit être égale ou postérieure à la date de début")
            
            from .models import calculate_leave_days
            working_days = calculate_leave_days(start_date, end_date)
            
            if working_days == 0:
                raise ValidationError(
                    "Vos dates sélectionnées ne contiennent aucun jour ouvrable (seulement week-ends/jours fériés). "
                    "Veuillez sélectionner des dates qui incluent au moins un jour ouvrable."
                )
        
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
        label="Décision RH"
    )
    
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 5,
            'placeholder': 'Notes optionnelles:\n- Disponibilité de l\'équipe\n- Couverture du service\n- Solde de congés\n- Autres considérations...',
        }),
        label="Notes de faisabilité (optionnelles)",
        help_text="Ces notes seront visibles par le CEO et l'employé."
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
        label="Décision finale"
    )


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ['date', 'description', 'is_recurring']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'description': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'ex: Jour de l\'Aïd al-Fitr'
            }),
            'is_recurring': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'is_recurring': 'Jour férié récurrent (se répète automatiquement chaque année)',
        }
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'description': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'ex: Jour de l\'An, Fête de l\'Indépendance'
            }),
        }
    
    def clean_date(self):
        holiday_date = self.cleaned_data.get('date')
        if Holiday.objects.filter(date=holiday_date).exists():
            raise ValidationError(f"Un jour férié existe déjà pour le {holiday_date}")
        return holiday_date


class EmployeeEntitlementForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['leave_entitlement']
        widgets = {
            'leave_entitlement': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'max': '365'
            }),
        }
        labels = {'leave_entitlement': 'Droit aux congés annuels (jours)'}
    
    def clean_leave_entitlement(self):
        entitlement = self.cleaned_data.get('leave_entitlement')
        if entitlement < 0:
            raise ValidationError("Le droit aux congés ne peut pas être négatif")
        if entitlement > 365:
            raise ValidationError("Le droit aux congés ne peut pas dépasser 365 jours")
        return entitlement


class UserRegistrationForm(UserCreationForm):
    """Form for creating new users"""
    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=30, required=True)
    last_name = forms.CharField(max_length=30, required=True)
    role = forms.ChoiceField(choices=User.ROLE_CHOICES, required=True)
    leave_entitlement = forms.IntegerField(
        initial=30,
        min_value=0,
        max_value=365,
        help_text="Droit aux congés annuels en jours"
    )
    
    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'role', 'leave_entitlement', 'password1', 'password2')
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'role': forms.Select(attrs={'class': 'form-control'}),
            'leave_entitlement': forms.NumberInput(attrs={'class': 'form-control'}),
        }
        labels = {
            'username': 'Nom d\'utilisateur',
            'email': 'Adresse e-mail',
            'first_name': 'Prénom',
            'last_name': 'Nom de famille',
            'role': 'Rôle',
            'leave_entitlement': 'Droit aux congés annuels (jours)',
        }
    
    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email=email).exists():
            raise ValidationError("Un utilisateur avec cette adresse e-mail existe déjà.")
        return email
    
    def clean_username(self):
        username = self.cleaned_data.get('username')
        if User.objects.filter(username=username).exists():
            raise ValidationError("Un utilisateur avec ce nom d'utilisateur existe déjà.")
        return username
