import os

from rest_framework import serializers
from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .models import (
    FAQItem,
    Company,
    CompanyInvitation,
    CompanyNotification,
    CompanyNotificationState,
    Form,
    Feedback,
    BasicData,
    Address,
    StandDetails,
    Stand,
    EquipmentItem,
    EquipmentSelection,
    Jobwall,
    Workshop,
    WorkshopFacilitator,
    Description,
    FinalData,
    Lunch,
    PDI,
    PDIAttendee,
    Exhibitor,
    CARPET_CHOICE_NONE,
    CARPET_CHOICE_RIPS,
    CARPET_CHOICE_WELUR,
    CARPET_COLOR_CODES_BY_CHOICE,
    STATUS_BASIC,
    STATUS_MAIN,
    STATUS_PARTENER,
    apply_default_carpet,
    company_chooses_carpet,
    company_can_access_stage3,
)
from users.models import User
from django.contrib.auth.password_validation import validate_password
import re


def validate_phone_number(value):
    """
    Validate phone number format.
    Accepts international format with +, Polish format, and general formats with digits, spaces, dashes, parentheses.
    """
    if not value:
        return value
    
    # Check if it's a valid phone number format
    # Allows: + prefix, digits, and common separators
    phone_pattern = r'^[\+]?[(]?[0-9]{1,4}[)]?[-\s\.]?[(]?[0-9]{1,4}[)]?[-\s\.]?[0-9]{1,9}$'
    
    if not re.match(phone_pattern, value):
        raise serializers.ValidationError("Please enter a valid phone number.")
    
    # Ensure it has at least 7 digits (minimum for a valid phone number)
    digit_count = len(re.findall(r'\d', value))
    if digit_count < 7:
        raise serializers.ValidationError("Phone number must contain at least 7 digits.")
    
    if digit_count > 15:
        raise serializers.ValidationError("Phone number is too long.")
    
    return value


class CompanySerializer(serializers.ModelSerializer):
    representative_name = serializers.SerializerMethodField()
    representative_surname = serializers.SerializerMethodField()
    representative_phone_number = serializers.SerializerMethodField()
    representative_username = serializers.SerializerMethodField()
    representative_last_login = serializers.SerializerMethodField()
    fr_resp = serializers.IntegerField(source='fr_resp.id', read_only=True, allow_null=True)
    fr_resp_name = serializers.SerializerMethodField()
    fr_resp_surname = serializers.SerializerMethodField()
    fr_resp_email = serializers.SerializerMethodField()
    fr_resp_phone_number = serializers.SerializerMethodField()
    fr_resp_username = serializers.SerializerMethodField()
    opiekun = serializers.IntegerField(source='opiekun.id', read_only=True, allow_null=True)
    opiekun_name = serializers.SerializerMethodField()
    opiekun_surname = serializers.SerializerMethodField()
    opiekun_username = serializers.SerializerMethodField()
    language = serializers.SerializerMethodField()
    day1_stand = serializers.SerializerMethodField()
    day2_stand = serializers.SerializerMethodField()
    completed_stages_count = serializers.SerializerMethodField()
    stage_1_completed = serializers.SerializerMethodField()
    stage_2_completed = serializers.SerializerMethodField()
    stage_3_completed = serializers.SerializerMethodField()
    stage_4_completed = serializers.SerializerMethodField()
    stage_5_completed = serializers.SerializerMethodField()
    stage_statuses = serializers.SerializerMethodField()
    
    class Meta:
        model = Company
        fields = ("id", "name", "status", "email", "language", "planned_stand_size", "planned_days_count", "planned_days", "early_bird_discount", "extra_cost", "extra_cost_description", "representative", "representative_name", "representative_surname", "representative_phone_number", "representative_username", "representative_last_login", "fr_resp", "fr_resp_name", "fr_resp_surname", "fr_resp_email", "fr_resp_phone_number", "fr_resp_username", "opiekun", "opiekun_name", "opiekun_surname", "opiekun_username", "day1_stand", "day2_stand", "completed_stages_count", "stage_1_completed", "stage_2_completed", "stage_3_completed", "stage_4_completed", "stage_5_completed", "stage_statuses", "created_at", "updated_at")
    
    def get_representative_name(self, obj):
        if obj.representative:
            return obj.representative.first_name
        return None
    
    def get_representative_surname(self, obj):
        if obj.representative:
            return obj.representative.last_name
        return None
    
    def get_representative_phone_number(self, obj):
        if obj.representative:
            return obj.representative.phone_number or ""
        return None
    
    def get_representative_username(self, obj):
        if obj.representative:
            return obj.representative.username
        return None

    def get_representative_last_login(self, obj):
        if obj.representative and obj.representative.last_login:
            return serializers.DateTimeField().to_representation(obj.representative.last_login)
        return None
    
    def get_fr_resp_name(self, obj):
        if obj.fr_resp:
            return obj.fr_resp.first_name
        return None
    
    def get_fr_resp_surname(self, obj):
        if obj.fr_resp:
            return obj.fr_resp.last_name
        return None
    
    def get_fr_resp_email(self, obj):
        if obj.fr_resp:
            return obj.fr_resp.email
        return None
    
    def get_fr_resp_phone_number(self, obj):
        if obj.fr_resp:
            return obj.fr_resp.phone_number or ""
        return None
    
    def get_fr_resp_username(self, obj):
        if obj.fr_resp:
            return obj.fr_resp.username
        return None

    def get_opiekun_name(self, obj):
        if obj.opiekun:
            return obj.opiekun.first_name
        return None

    def get_opiekun_surname(self, obj):
        if obj.opiekun:
            return obj.opiekun.last_name
        return None

    def get_opiekun_username(self, obj):
        if obj.opiekun:
            return obj.opiekun.username
        return None

    def get_language(self, obj):
        if obj.representative and obj.representative.language in ('en', 'pl'):
            return obj.representative.language
        inv_lang = (
            CompanyInvitation.objects.filter(company_name=obj.name)
            .order_by('-created_at')
            .values_list('language', flat=True)
            .first()
        )
        if inv_lang in ('en', 'pl'):
            return inv_lang
        return 'pl'
    
    def get_day1_stand(self, obj):
        try:
            stand = Stand.objects.filter(company=obj, day='day1').first()
            if stand:
                return {
                    "stand_number": stand.stand_number,
                    "stand_size": stand.stand_size
                }
        except Exception:
            pass
        return None
    
    def get_day2_stand(self, obj):
        try:
            stand = Stand.objects.filter(company=obj, day='day2').first()
            if stand:
                return {
                    "stand_number": stand.stand_number,
                    "stand_size": stand.stand_size
                }
        except Exception:
            pass
        return None
    
    def get_completed_stages_count(self, obj):
        try:
            form = obj.form
            count = sum([
                form.stage_1_completed,
                form.stage_2_completed,
                form.stage_3_completed,
                form.stage_4_completed,
                form.stage_5_completed,
            ])
            return count
        except AttributeError:
            # Form doesn't exist for this company
            return 0

    def _get_stage_completed(self, obj, stage_attr):
        try:
            return bool(getattr(obj.form, stage_attr))
        except AttributeError:
            return False

    def get_stage_1_completed(self, obj):
        return self._get_stage_completed(obj, 'stage_1_completed')

    def get_stage_2_completed(self, obj):
        return self._get_stage_completed(obj, 'stage_2_completed')

    def get_stage_3_completed(self, obj):
        return self._get_stage_completed(obj, 'stage_3_completed')

    def get_stage_4_completed(self, obj):
        return self._get_stage_completed(obj, 'stage_4_completed')

    def get_stage_5_completed(self, obj):
        return self._get_stage_completed(obj, 'stage_5_completed')

    def get_stage_statuses(self, obj):
        """
        Per-stage status as shown in the staff company view
        (not_started / in_progress / pending_approval / accepted / rejected / unavailable).
        """
        latest_feedback = {}
        for feedback in obj.feedback.all():
            current = latest_feedback.get(feedback.form)
            if current is None or feedback.id > current.id:
                latest_feedback[feedback.form] = feedback

        data_exists = {
            1: hasattr(obj, 'basic_data'),
            2: hasattr(obj, 'stand_details'),
            3: hasattr(obj, 'workshops'),
            4: bool(obj.jobwalls.all()) or hasattr(obj, 'description'),
            5: hasattr(obj, 'finaldata'),
        }
        feedback_to_status = {
            'accepted': 'accepted',
            'rejected': 'rejected',
            'pending': 'pending_approval',
        }
        stage3_available = company_can_access_stage3(obj)

        statuses = {}
        for i in range(1, 6):
            key = f'stage_{i}'
            if i == 3 and not stage3_available:
                statuses[key] = 'unavailable'
                continue
            completed = self._get_stage_completed(obj, f'stage_{i}_completed')
            feedback = latest_feedback.get(key)
            if completed or data_exists[i]:
                if feedback:
                    statuses[key] = feedback_to_status.get(feedback.status, 'pending_approval')
                elif completed:
                    statuses[key] = 'pending_approval'
                else:
                    statuses[key] = 'in_progress'
            else:
                statuses[key] = 'not_started'
        return statuses

class CompanyInvitationSerializer(serializers.ModelSerializer):
    invitation_status = serializers.SerializerMethodField()
    invitation_link = serializers.SerializerMethodField()
    fr_resp = serializers.IntegerField(source='created_by.id', read_only=True, allow_null=True)
    fr_resp_name = serializers.SerializerMethodField()
    fr_resp_surname = serializers.SerializerMethodField()
    fr_resp_email = serializers.SerializerMethodField()
    
    class Meta:
        model = CompanyInvitation
        fields = ("id", "email", "company_name", "created_at", "updated_at", "expires_at", "is_accepted", "company_status", "planned_stand_size", "planned_days_count", "planned_days", "early_bird_discount", "language", "invitation_status", "invitation_link", "fr_resp", "fr_resp_name", "fr_resp_surname", "fr_resp_email")
    
    def get_invitation_status(self, obj):
        return obj.get_invitation_status()
    
    def get_invitation_link(self, obj):
        language = obj.language or 'en'
        if language not in ['en', 'pl']:
            language = 'en'
        return f"{settings.FRONTEND_BASE_URL}/auth/register?token={obj.token}&lang={language}"
    
    def get_fr_resp_name(self, obj):
        if obj.created_by:
            return obj.created_by.first_name
        return None
    
    def get_fr_resp_surname(self, obj):
        if obj.created_by:
            return obj.created_by.last_name
        return None
    
    def get_fr_resp_email(self, obj):
        if obj.created_by:
            return obj.created_by.email
        return None
    
    def validate_email(self, value):
        """Reject email if a user exists or an active invitation is pending."""
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")

        has_active_invitation = CompanyInvitation.objects.filter(
            email__iexact=value,
            is_accepted=False,
            is_cancelled=False,
            expires_at__gt=timezone.now(),
        ).exists()
        if has_active_invitation:
            raise serializers.ValidationError(
                "An active invitation for this email already exists."
            )

        from users.models import StaffInvitation

        if StaffInvitation.objects.filter(
            email__iexact=value,
            is_accepted=False,
            is_cancelled=False,
            expires_at__gt=timezone.now(),
        ).exists():
            raise serializers.ValidationError(
                "An active staff invitation for this email already exists."
            )

        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        company_status = attrs.get(
            'company_status',
            getattr(self.instance, 'company_status', STATUS_BASIC),
        )
        if company_status != STATUS_BASIC:
            attrs['planned_stand_size'] = ''
            attrs['planned_days_count'] = None
            attrs['planned_days'] = ''
        else:
            size = (attrs.get('planned_stand_size') or '').strip()
            if not size:
                attrs['planned_stand_size'] = ''
                attrs['planned_days_count'] = None
                attrs['planned_days'] = ''
            else:
                attrs['planned_stand_size'] = size
                mode = (attrs.get('planned_days') or '').strip()
                if mode in ('day1', 'day2'):
                    attrs['planned_days'] = mode
                    attrs['planned_days_count'] = 1
                elif mode == 'both':
                    attrs['planned_days'] = 'both'
                    attrs['planned_days_count'] = 2
                else:
                    if attrs.get('planned_days_count') == 1:
                        attrs['planned_days'] = 'day1'
                        attrs['planned_days_count'] = 1
                    else:
                        attrs['planned_days'] = 'both'
                        attrs['planned_days_count'] = 2
        return attrs


class CompanyRegistrationSerializer(serializers.Serializer):
    token = serializers.UUIDField(write_only=True)
    password = serializers.CharField(write_only=True, validators=[validate_password])
    first_name = serializers.CharField(write_only=True, required=True, max_length=150)
    last_name = serializers.CharField(write_only=True, required=True, max_length=150)
    phone_number = serializers.CharField(write_only=True, required=True, max_length=20, validators=[validate_phone_number])

    def validate_token(self, value):
        try:
            invitation = CompanyInvitation.objects.get(
                token=value,
                is_accepted=False,
                is_cancelled=False,
            )
        except CompanyInvitation.DoesNotExist:
            raise serializers.ValidationError("Invalid or expired token")
        return invitation
    
    def create(self, validated_data):
        invitation = validated_data['token']
        password = validated_data['password']
        first_name = validated_data['first_name']
        last_name = validated_data['last_name']
        phone_number = validated_data['phone_number']

        user = User.objects.create_user(
            username = invitation.company_name,
            email = invitation.email,
            type = 'company',
            password = password,
            language = invitation.language or 'en',
            first_name = first_name,
            last_name = last_name,
            phone_number = phone_number
        )

        planned_days = (invitation.planned_days or '').strip()
        if not planned_days and invitation.planned_days_count is not None:
            planned_days = 'day1' if invitation.planned_days_count == 1 else 'both'

        # Set fr_resp to the staff member who created the invitation
        company = Company.objects.create(
            name = invitation.company_name,
            email = invitation.email,
            representative = user,
            status = invitation.company_status,
            planned_stand_size = invitation.planned_stand_size,
            planned_days_count = invitation.planned_days_count,
            planned_days = planned_days,
            early_bird_discount = invitation.early_bird_discount,
            fr_resp = invitation.created_by  # Set fr_resp to the staff member who created the invitation
        )

        invitation.is_accepted = True
        invitation.save()
        return user


# SERIALIZERS DLA FORMULARZA - FLAT APPROACH  -  GET
# Etapy 3 i 4

class FormSerializer(serializers.ModelSerializer):
    class Meta:
        model = Form
        fields = '__all__'
        read_only_fields = ('created_at', 'updated_at')


# ETAP 1: Dane podstawowe

class BasicDataSerializer(serializers.ModelSerializer):
    class Meta:
        model = BasicData
        fields = '__all__'


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        exclude = ('form',)


# ETAP 2: Wyposażenie

class StandDetailsSerializer(serializers.ModelSerializer):
    class Meta:
        model = StandDetails
        fields = '__all__'
        extra_kwargs = {
            'logo_sign_file': {'required': False, 'allow_null': True},
            'fire_cert': {'required': False, 'allow_null': True},
            'stand_visualization': {'required': False, 'allow_null': True},
            'brought_equipment': {'required': False, 'allow_blank': True},
            'carpet_choice': {'required': False, 'allow_null': True},
            'carpet_color': {'required': False, 'allow_blank': True},
        }


class EquipmentItemSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    
    class Meta:
        model = EquipmentItem
        fields = ('id', 'name', 'name_en', 'name_pl', 'code',
                 'price', 'is_basic', 'included_quantity', 'category', 'is_active', 'created_at', 'updated_at')
        read_only_fields = ('name',)
    
    def get_name(self, obj):
        request = self.context.get('request')
        if request and hasattr(request, 'user') and request.user.is_authenticated:
            language = getattr(request.user, 'language', 'en') or 'en'
        else:
            # Default to English if no user or language preference
            language = 'en'
        
        if language == 'pl':
            return obj.name_pl
        return obj.name_en


class EquipmentSelectionSerializer(serializers.ModelSerializer):
    equipment_item = EquipmentItemSerializer(read_only=True, context={'request': None})
    equipment_item_id = serializers.IntegerField(write_only=True)
    quantity = serializers.IntegerField(min_value=0, max_value=50)
    
    class Meta:
        model = EquipmentSelection
        fields = ('id', 'equipment_item', 'equipment_item_id', 'quantity', 'mount_type')
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Pass request context to nested serializer if available
        request = self.context.get('request')
        if request and 'equipment_item' in self.fields:
            self.fields['equipment_item'].context['request'] = request
    
    def create(self, validated_data):
        equipment_item_id = validated_data.pop('equipment_item_id')
        equipment_item = EquipmentItem.objects.get(id=equipment_item_id)
        validated_data['equipment_item'] = equipment_item
        return super().create(validated_data)


# ETAP 3: Warsztaty

class WorkshopFacilitatorSerializer(serializers.ModelSerializer):
    phone_number = serializers.CharField(max_length=20, validators=[validate_phone_number])
    description = serializers.CharField(required=False, allow_blank=True, default='')

    class Meta:
        model = WorkshopFacilitator
        exclude = ('workshop',)


class WorkshopSerializer(serializers.ModelSerializer):
    facilitators = WorkshopFacilitatorSerializer(many=True, required=False)
    contact_phone = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        default='',
    )

    class Meta:
        model = Workshop
        fields = '__all__'

    def to_internal_value(self, data):
        data_copy = data.copy() if hasattr(data, 'copy') else dict(data) if isinstance(data, dict) else data
        if isinstance(data_copy, dict):
            if hasattr(data_copy, '_mutable'):
                data_copy._mutable = True
            if 'preferred_time' in data_copy and data_copy['preferred_time'] == '':
                data_copy['preferred_time'] = None
            workshop_val = data_copy.get('workshop')
            if workshop_val in (False, 'false', 'False', 0, '0'):
                data_copy['preferred_time'] = None
                if 'preferred_day' in data_copy and data_copy['preferred_day'] not in ('day1', 'day2'):
                    data_copy['preferred_day'] = ''
        return super().to_internal_value(data_copy)

    def validate_workshop(self, value):
        if self.context.get('draft'):
            return value
        if value is None:
            raise serializers.ValidationError(
                'Choose whether you will conduct a workshop (yes or no).'
            )
        return value

    def validate(self, attrs):
        if self.context.get('draft'):
            return attrs
        workshop = attrs.get('workshop')
        if workshop is None and self.instance is not None:
            workshop = self.instance.workshop

        # Resolve facilitators from request or existing instance
        if 'facilitators' in attrs:
            facilitators = attrs.get('facilitators') or []
        elif self.instance is not None:
            facilitators = [
                {
                    'name': f.name,
                    'surname': f.surname,
                    'phone_number': f.phone_number,
                    'description': f.description,
                }
                for f in self.instance.facilitators.all()
            ]
        else:
            facilitators = []

        if workshop is False:
            attrs['notes'] = ''
            attrs['title'] = ''
            attrs['description'] = ''
            attrs['preferred_day'] = ''
            attrs['preferred_time'] = None
            attrs['skills'] = ''
            attrs['study_majors'] = ''
            attrs['room_projector'] = False
            attrs['room_hdmi'] = False
            attrs['room_other'] = ''
            attrs['contact_phone'] = ''
            attrs['contact_phone_same_as_facilitator'] = False
            attrs['facilitators'] = []
            return attrs

        if workshop is not True:
            return attrs

        errors = {}
        for field in ('title', 'description', 'skills', 'study_majors'):
            value = attrs.get(field)
            if value is None and self.instance is not None:
                value = getattr(self.instance, field, '')
            if not (value or '').strip():
                errors[field] = 'This field is required.'

        preferred_day = attrs.get('preferred_day')
        if preferred_day is None and self.instance is not None:
            preferred_day = self.instance.preferred_day
        preferred_day = (preferred_day or '').strip()
        if preferred_day not in ('day1', 'day2'):
            errors['preferred_day'] = 'Select a preferred fair day.'
        else:
            attrs['preferred_day'] = preferred_day

        if 'preferred_time' in attrs:
            preferred_time = attrs.get('preferred_time')
        elif self.instance is not None:
            preferred_time = self.instance.preferred_time
        else:
            preferred_time = None
        if preferred_time in (None, ''):
            errors['preferred_time'] = 'This field is required.'
        else:
            attrs['preferred_time'] = preferred_time

        same_as = attrs.get('contact_phone_same_as_facilitator')
        if same_as is None and self.instance is not None:
            same_as = self.instance.contact_phone_same_as_facilitator
        same_as = bool(same_as)

        if not facilitators:
            errors['facilitators'] = ['Add at least one workshop facilitator.']
        else:
            facilitator_errors = []
            has_row_errors = False
            for fac in facilitators:
                row_errors = {}
                for field in ('name', 'surname', 'phone_number'):
                    value = (fac.get(field) or '').strip()
                    if not value:
                        row_errors[field] = 'This field is required.'
                if fac.get('phone_number'):
                    try:
                        validate_phone_number(fac['phone_number'])
                    except serializers.ValidationError as exc:
                        row_errors['phone_number'] = exc.detail
                if row_errors:
                    has_row_errors = True
                facilitator_errors.append(row_errors)
            if has_row_errors:
                errors['facilitators'] = facilitator_errors

        if same_as:
            contact = attrs.get('contact_phone')
            if contact is None and self.instance is not None:
                contact = self.instance.contact_phone
            parts = [p.strip() for p in (contact or '').split(',') if p.strip()]
            if not parts:
                errors['contact_phone_same_as_facilitator'] = (
                    'Select at least one facilitator phone number.'
                )
            else:
                part_errors = []
                for part in parts:
                    try:
                        validate_phone_number(part)
                    except serializers.ValidationError as exc:
                        part_errors.append(exc.detail)
                if part_errors:
                    errors['contact_phone'] = part_errors[0]
                else:
                    attrs['contact_phone'] = ', '.join(parts)
                    attrs['contact_phone_same_as_facilitator'] = True
        else:
            contact = attrs.get('contact_phone')
            if contact is None and self.instance is not None:
                contact = self.instance.contact_phone
            contact = (contact or '').strip()
            if not contact:
                errors['contact_phone'] = 'This field is required.'
            else:
                try:
                    validate_phone_number(contact)
                    attrs['contact_phone'] = contact
                except serializers.ValidationError as exc:
                    errors['contact_phone'] = exc.detail
            attrs['contact_phone_same_as_facilitator'] = False

        attrs['facilitators'] = facilitators

        if errors:
            raise ValidationError(errors)
        return attrs

    def _replace_facilitators(self, workshop, facilitators_data):
        workshop.facilitators.all().delete()
        for fac in facilitators_data or []:
            WorkshopFacilitator.objects.create(
                workshop=workshop,
                name=(fac.get('name') or '').strip(),
                surname=(fac.get('surname') or '').strip(),
                phone_number=(fac.get('phone_number') or '').strip(),
                description=(fac.get('description') or '').strip(),
            )

    def create(self, validated_data):
        facilitators_data = validated_data.pop('facilitators', [])
        workshop = Workshop.objects.create(**validated_data)
        self._replace_facilitators(workshop, facilitators_data)
        return workshop

    def update(self, instance, validated_data):
        facilitators_data = validated_data.pop('facilitators', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if facilitators_data is not None:
            self._replace_facilitators(instance, facilitators_data)
        return instance


# ETAP 4: Jobwall

class JobwallSerializer(serializers.ModelSerializer):
    # Keep in sync with frontend JOBWALL_BODY_MAX_CHARS (print A4 fit).
    JOBWALL_BODY_MAX_CHARS = 2000

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.context.get('draft'):
            for name, field in self.fields.items():
                if name == 'company':
                    continue
                field.required = False
                if hasattr(field, 'allow_blank'):
                    field.allow_blank = True
                if hasattr(field, 'allow_null'):
                    field.allow_null = True

    def validate(self, attrs):
        attrs = super().validate(attrs)

        def field_text(name):
            if name in attrs and attrs[name] is not None:
                return str(attrs[name])
            if self.instance is not None:
                return str(getattr(self.instance, name, "") or "")
            return ""

        total = (
            len(field_text("description"))
            + len(field_text("benefits"))
            + len(field_text("requirements"))
        )
        if total > self.JOBWALL_BODY_MAX_CHARS:
            raise serializers.ValidationError({
                "requirements": (
                    f"Combined description, benefits and requirements must be "
                    f"at most {self.JOBWALL_BODY_MAX_CHARS} characters."
                )
            })
        return attrs

    def validate_url(self, value):
        """Validate that url is either a valid URL or a valid email address"""
        if not value:
            return value

        # Check if it's a valid URL
        from django.core.validators import URLValidator
        from django.core.exceptions import ValidationError
        import re

        url_validator = URLValidator()
        try:
            url_validator(value)
            return value
        except ValidationError:
            # If not a URL, check if it's a valid email
            email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
            if re.match(email_pattern, value):
                return value
            if self.context.get('draft'):
                return value
            raise serializers.ValidationError("Must be a valid URL or email address")

    class Meta:
        model = Jobwall
        fields = '__all__'


# ETAP 5: Inne dane

def _resolve_request_language(request, company=None) -> str:
    """Resolve active UI language from Accept-Language header, user profile, or company."""
    if request is not None:
        header = ''
        if hasattr(request, 'headers') and request.headers:
            header = request.headers.get('Accept-Language', '') or ''
        if not header and hasattr(request, 'META') and isinstance(request.META, dict):
            header = request.META.get('HTTP_ACCEPT_LANGUAGE', '') or ''
        if header:
            primary = header.split(',')[0].strip().split(';')[0].strip().lower()[:2]
            if primary in ('pl', 'en'):
                return primary
        user = getattr(request, 'user', None)
        user_lang = getattr(user, 'language', None) if user else None
        if user_lang in ('pl', 'en'):
            return user_lang
    company_lang = getattr(company, 'language', None) if company else None
    if company_lang == 'en':
        return 'en'
    return 'pl'


class DescriptionSerializer(serializers.ModelSerializer):
    # Keep in sync with frontend CATALOGUE_DESCR_MAX_CHARS (print catalogue fit).
    CATALOGUE_DESCR_MAX_CHARS = 1700
    # Keep in sync with frontend CATALOGUE_LOGO_MAX_BYTES / CATALOGUE_LOGO_ALLOWED_EXTENSIONS.
    CATALOGUE_LOGO_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
    CATALOGUE_LOGO_ALLOWED_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp', '.svg')

    class Meta:
        model = Description
        exclude = ('company',)  # Company is set by Stage4Serializer.create(), not validated here
        extra_kwargs = {
            'logo_file': {'required': False, 'allow_null': True},
        }

    def validate_descr(self, value):
        if value is None:
            return value
        text = str(value)
        if len(text) > self.CATALOGUE_DESCR_MAX_CHARS:
            raise serializers.ValidationError(
                f"Catalogue description must be at most "
                f"{self.CATALOGUE_DESCR_MAX_CHARS} characters."
            )
        return value

    def validate_logo_file(self, value):
        if not value:
            return value
        lang = _resolve_request_language(
            self.context.get('request'), self.context.get('company')
        )

        ext = os.path.splitext(str(getattr(value, 'name', '') or ''))[1].lower()
        if ext not in self.CATALOGUE_LOGO_ALLOWED_EXTENSIONS:
            if lang == 'en':
                raise serializers.ValidationError(
                    "Unsupported logo format. Allowed formats: PNG, JPG, JPEG, WEBP, SVG."
                )
            raise serializers.ValidationError(
                "Nieobsługiwany format pliku logo. Dozwolone formaty: PNG, JPG, JPEG, WEBP, SVG."
            )

        size = getattr(value, 'size', None)
        if size is not None and size > self.CATALOGUE_LOGO_MAX_BYTES:
            max_mb = self.CATALOGUE_LOGO_MAX_BYTES // (1024 * 1024)
            if lang == 'en':
                raise serializers.ValidationError(
                    f"Logo file is too large (max {max_mb} MB)."
                )
            raise serializers.ValidationError(
                f"Plik logo jest za duży (maksymalnie {max_mb} MB)."
            )
        return value


class FinalDataSerializer(serializers.ModelSerializer):
    arrival_time_day1 = serializers.TimeField(required=False, allow_null=True)
    arrival_time_day2 = serializers.TimeField(required=False, allow_null=True)

    class Meta:
        model = FinalData
        fields = '__all__'

    def validate_arrival_time_day1(self, value):
        return value or None

    def validate_arrival_time_day2(self, value):
        return value or None

    def to_internal_value(self, data):
        if hasattr(data, 'copy'):
            data = data.copy()
        else:
            data = dict(data)
        for field in ('arrival_time_day1', 'arrival_time_day2'):
            if field in data and data[field] in ('', None):
                data[field] = None
        return super().to_internal_value(data)


class LunchSerializer(serializers.ModelSerializer):
    lunch_quantity = serializers.IntegerField(min_value=0, max_value=100)
    # Diet is chosen on-site at the lunch provider; keep blank for new submissions.
    diet_info = serializers.CharField(
        required=False,
        allow_blank=True,
        default='',
        max_length=255,
    )

    class Meta:
        model = Lunch
        exclude = ('form',)

    def validate_diet_info(self, value):
        return (value or '').strip()


class PDISerializer(serializers.ModelSerializer):
    class Meta:
        model = PDI
        exclude = ('form',)


class PDIAttendeeSerializer(serializers.ModelSerializer):
    class Meta:
        model = PDIAttendee
        exclude = ('form',)


class ExhibitorSerializer(serializers.ModelSerializer):
    phone_number = serializers.CharField(max_length=20, validators=[validate_phone_number])
    attendance = serializers.ChoiceField(
        choices=['both', 'day1', 'day2', 'none'],
        required=False,
        allow_blank=True,
    )

    class Meta:
        model = Exhibitor
        exclude = ('form',)


VALID_ATTENDANCE = {'both', 'day1', 'day2', 'none'}


def covers_fair_day(attendance, day_key):
    if attendance == 'both':
        return True
    return attendance == day_key


def count_day_coverage(main_rep_attendance, exhibitors, day_key):
    count = 1 if covers_fair_day(main_rep_attendance, day_key) else 0
    for exhibitor in exhibitors:
        if covers_fair_day(exhibitor.get('attendance'), day_key):
            count += 1
    return count


class FeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feedback
        fields = '__all__'

    def to_representation(self, instance):
        from companies.fire_cert_deadline import public_feedback_comment

        data = super().to_representation(instance)
        data['comment'] = public_feedback_comment(data.get('comment'))
        return data


# NESTED SERIALIZERS - DLA CAŁYCH ETAPÓW -  POST, PATCH
# 1 request zamiast kilku
# Etap 1, 2, 5
class Stage1Serializer(serializers.Serializer):
    basic_data = BasicDataSerializer()
    address = AddressSerializer()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.context.get('draft'):
            self.fields['basic_data'] = BasicDataSerializer(required=False)
            self.fields['address'] = AddressSerializer(required=False)
            for field in self.fields['basic_data'].fields.values():
                field.required = False
                if hasattr(field, 'allow_blank'):
                    field.allow_blank = True
            for field in self.fields['address'].fields.values():
                field.required = False
                if hasattr(field, 'allow_blank'):
                    field.allow_blank = True

    def create(self, validated_data):
        basic_data_data = dict(validated_data.pop('basic_data', None) or {})
        address_data = dict(validated_data.pop('address', None) or {})

        company = self.context.get('company')
        if company is not None and 'company' not in basic_data_data:
            basic_data_data['company'] = company

        basic_data_data.setdefault('full_name', '')
        basic_data_data.setdefault('nip', '')
        basic_data_obj = BasicData.objects.create(**basic_data_data)

        for key, default in (
            ('street', ''),
            ('home_number', ''),
            ('apt_number', ''),
            ('city', ''),
            ('country', ''),
            ('postal_code', ''),
        ):
            address_data.setdefault(key, default)
        address_data['form'] = basic_data_obj
        address_obj = Address.objects.create(**address_data)

        return {
            'basic_data': basic_data_obj,
            'address': address_obj,
        }

    def update(self, instance, validated_data):
        basic_data_data = validated_data.get('basic_data')
        address_data = validated_data.get('address')

        if basic_data_data and instance.get('basic_data'):
            for key, value in basic_data_data.items():
                setattr(instance['basic_data'], key, value)
            instance['basic_data'].save()

        if address_data:
            address_obj = instance.get('address')
            if address_obj is None and instance.get('basic_data'):
                for key, default in (
                    ('street', ''),
                    ('home_number', ''),
                    ('apt_number', ''),
                    ('city', ''),
                    ('country', ''),
                    ('postal_code', ''),
                ):
                    address_data.setdefault(key, default)
                address_data['form'] = instance['basic_data']
                address_obj = Address.objects.create(**address_data)
                instance['address'] = address_obj
            elif address_obj is not None:
                for key, value in address_data.items():
                    setattr(address_obj, key, value)
                address_obj.save()

        return instance


class Stage2Serializer(serializers.Serializer):
    stand_details = StandDetailsSerializer()
    equipment_selections = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        allow_empty=True
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.context.get('draft'):
            self.fields['stand_details'] = StandDetailsSerializer(required=False)
            for field in self.fields['stand_details'].fields.values():
                field.required = False
                if hasattr(field, 'allow_blank'):
                    field.allow_blank = True
                if hasattr(field, 'allow_null'):
                    field.allow_null = True

    def validate(self, data):
        stand = data.get('stand_details') or {}
        if not isinstance(stand, dict):
            stand = {}
            data['stand_details'] = stand

        choice = stand.get('carpet_choice')
        if choice == '':
            stand['carpet_choice'] = None
            choice = None

        selections = data.get('equipment_selections')
        if isinstance(selections, list):
            sel_errors = []
            has_sel_error = False
            for sel in selections:
                row_err = {}
                if isinstance(sel, dict) and 'quantity' in sel and sel['quantity'] is not None:
                    try:
                        qty = int(sel['quantity'])
                        if qty < 0 or qty > 50:
                            row_err['quantity'] = ['Ensure this value is between 0 and 50.']
                    except (TypeError, ValueError):
                        row_err['quantity'] = ['A valid integer is required.']
                if row_err:
                    has_sel_error = True
                sel_errors.append(row_err)
            if has_sel_error:
                raise serializers.ValidationError({'equipment_selections': sel_errors})

        if self.context.get('draft'):
            return data

        acknowledged = stand.get('el_power_acknowledged', False)
        if not acknowledged:
            raise serializers.ValidationError({
                'stand_details': {
                    'el_power_acknowledged': (
                        'Acknowledgement of electrical power in stage 2 is required.'
                    )
                }
            })

        company = self.context.get('company')
        if company_chooses_carpet(company):
            color = (stand.get('carpet_color') or '').strip()
            carpet_errors = {}
            if choice == CARPET_CHOICE_NONE:
                carpet_errors['carpet_choice'] = (
                    'Carpet is mandatory; declining carpet is not allowed.'
                )
            elif choice not in (CARPET_CHOICE_RIPS, CARPET_CHOICE_WELUR):
                carpet_errors['carpet_choice'] = (
                    'Carpet selection is required for partners.'
                )
            else:
                allowed = CARPET_COLOR_CODES_BY_CHOICE.get(choice, set())
                if not color:
                    carpet_errors['carpet_color'] = (
                        'Carpet color is required when a carpet type is selected.'
                    )
                elif color not in allowed:
                    carpet_errors['carpet_color'] = (
                        'Invalid carpet color for the selected type.'
                    )
                else:
                    stand['carpet_color'] = color
            if carpet_errors:
                raise serializers.ValidationError({'stand_details': carpet_errors})
        else:
            # Non-partners always get default RIPS 892 (mandatory carpet).
            apply_default_carpet(stand)
        return data

    def create(self, validated_data):
        stand_details_data = dict(validated_data.pop('stand_details', None) or {})
        equipment_selections_data = validated_data.pop('equipment_selections', [])
        
        # Extract file fields separately to ensure they're file objects
        logo_file = stand_details_data.pop('logo_sign_file', None)
        fire_cert_file = stand_details_data.pop('fire_cert', None)
        visualization_file = stand_details_data.pop('stand_visualization', None)

        company = self.context.get('company')
        if company is not None and 'company' not in stand_details_data:
            stand_details_data['company'] = company

        if stand_details_data.get('carpet_choice') == '':
            stand_details_data['carpet_choice'] = None
        if not company_chooses_carpet(company):
            apply_default_carpet(stand_details_data)
        elif stand_details_data.get('carpet_choice') == CARPET_CHOICE_NONE:
            apply_default_carpet(stand_details_data)

        stand_details_obj = StandDetails.objects.create(**stand_details_data)

        # Set file fields after creation if they exist
        if logo_file:
            stand_details_obj.logo_sign_file = logo_file
        if fire_cert_file:
            stand_details_obj.fire_cert = fire_cert_file
        if visualization_file:
            stand_details_obj.stand_visualization = visualization_file
        if logo_file or fire_cert_file or visualization_file:
            stand_details_obj.save()

        equipment_selection_objs = []
        for selection_data in equipment_selections_data:
            equipment_item_id = selection_data.get('equipment_item')
            quantity = selection_data.get('quantity', 1)
            mount_type = selection_data.get('mount_type') or None
            
            # Ensure equipment_item_id and quantity are integers
            try:
                if equipment_item_id:
                    equipment_item_id = int(equipment_item_id)
                if quantity is not None:
                    quantity = int(quantity)
            except (ValueError, TypeError) as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"Invalid equipment_item_id or quantity: equipment_item_id={equipment_item_id}, quantity={quantity}, error={e}")
                continue
            
            if equipment_item_id:
                try:
                    equipment_item = EquipmentItem.objects.get(id=equipment_item_id)
                    # Self-construction cannot order hanger
                    if (
                        stand_details_obj.stand_type == 'self_construction'
                        and equipment_item.code == 'hanger'
                        and quantity > 0
                    ):
                        continue
                    if equipment_item.code != 'tv':
                        mount_type = None
                    elif mount_type not in ('stand', 'wall'):
                        mount_type = 'stand' if quantity > 0 else None
                    if (
                        stand_details_obj.stand_type == 'self_construction'
                        and mount_type == 'wall'
                    ):
                        mount_type = 'stand'
                    selection_obj, created = EquipmentSelection.objects.get_or_create(
                        stand_details=stand_details_obj,
                        equipment_item=equipment_item,
                        defaults={'quantity': quantity, 'mount_type': mount_type}
                    )
                    if not created:
                        selection_obj.quantity = quantity
                        selection_obj.mount_type = mount_type
                        selection_obj.save()
                    equipment_selection_objs.append(selection_obj)
                except EquipmentItem.DoesNotExist:
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.error(f"EquipmentItem with id={equipment_item_id} does not exist")
                except Exception as e:
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.error(f"Error creating EquipmentSelection: {e}", exc_info=True)

        return {
            'stand_details': stand_details_obj,
            'equipment_selections': equipment_selection_objs
        }

    def update(self, instance, validated_data):
        stand_details_data = validated_data.get('stand_details')
        equipment_selections_data = validated_data.get('equipment_selections')

        if stand_details_data:
            stand_details_obj = instance.get('stand_details')
            if stand_details_obj:
                # Handle file fields separately - only update if new file provided
                file_fields = ['fire_cert', 'logo_sign_file', 'stand_visualization']
                for field in file_fields:
                    if field in stand_details_data:
                        file_value = stand_details_data.pop(field)
                        # Only update if a new file is provided (not None/empty)
                        if file_value is not None and file_value != '':
                            setattr(stand_details_obj, field, file_value)

                if stand_details_data.get('carpet_choice') == '':
                    stand_details_data['carpet_choice'] = None
                company = self.context.get('company') or getattr(
                    stand_details_obj, 'company', None
                )
                if not company_chooses_carpet(company):
                    apply_default_carpet(stand_details_data)
                elif stand_details_data.get('carpet_choice') == CARPET_CHOICE_NONE:
                    apply_default_carpet(stand_details_data)

                # Handle other fields - update all provided fields
                for key, value in stand_details_data.items():
                    if key not in file_fields and key != 'company':  # Don't update company
                        setattr(stand_details_obj, key, value)
                stand_details_obj.save()

        if equipment_selections_data is not None:
            stand_details_obj = instance.get('stand_details')
            if stand_details_obj:
                # Delete existing selections
                EquipmentSelection.objects.filter(stand_details=stand_details_obj).delete()
                
                # Create new selections
                equipment_selection_objs = []
                for selection_data in equipment_selections_data:
                    equipment_item_id = selection_data.get('equipment_item')
                    quantity = selection_data.get('quantity', 1)
                    mount_type = selection_data.get('mount_type') or None

                    if equipment_item_id:
                        try:
                            equipment_item = EquipmentItem.objects.get(id=equipment_item_id)
                            if (
                                stand_details_obj.stand_type == 'self_construction'
                                and equipment_item.code == 'hanger'
                                and int(quantity) > 0
                            ):
                                continue
                            if equipment_item.code != 'tv':
                                mount_type = None
                            elif mount_type not in ('stand', 'wall'):
                                mount_type = 'stand' if int(quantity) > 0 else None
                            if (
                                stand_details_obj.stand_type == 'self_construction'
                                and mount_type == 'wall'
                            ):
                                mount_type = 'stand'
                            selection_obj = EquipmentSelection.objects.create(
                                stand_details=stand_details_obj,
                                equipment_item=equipment_item,
                                quantity=quantity,
                                mount_type=mount_type,
                            )
                            equipment_selection_objs.append(selection_obj)
                        except EquipmentItem.DoesNotExist:
                            pass
                
                instance['equipment_selections'] = equipment_selection_objs
            else:
                instance['equipment_selections'] = []

        return instance


class Stage4Serializer(serializers.Serializer):
    jobwalls = JobwallSerializer(many=True, required=False, allow_empty=True)
    description = DescriptionSerializer(required=False, allow_null=True)

    def validate(self, attrs):
        if self.context.get('draft'):
            return attrs
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user and getattr(user, 'is_authenticated', False) and getattr(user, 'type', None) in ('admin', 'staff'):
            return attrs
        company = self.context.get('company')
        if company and 'jobwalls' in attrs:
            from companies.models import Settings
            from companies.pricing import get_free_jobwall_count

            s = Settings.get_settings()
            free_count = get_free_jobwall_count(company, s)
            max_extra = int(s.jobwall_max_extra_offers)
            max_total = free_count + max_extra
            if len(attrs['jobwalls']) > max_total:
                lang = _resolve_request_language(request, company)
                if lang == 'en':
                    msg = (
                        f"Maximum number of JobWall offers for this package is {max_total} "
                        f"({free_count} included in the package plus up to {max_extra} extra paid offers)."
                    )
                else:
                    msg = (
                        f"Maksymalna liczba ofert JobWall dla wybranego pakietu to {max_total} "
                        f"({free_count} w cenie pakietu oraz maksymalnie {max_extra} dodatkowo płatnych)."
                    )
                raise serializers.ValidationError({'jobwalls': msg})
        return attrs

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.context.get('draft'):
            self.fields['jobwalls'] = JobwallSerializer(
                many=True,
                required=False,
                allow_empty=True,
                context={**self.context, 'draft': True},
            )
            if 'description' in self.fields:
                for field in self.fields['description'].fields.values():
                    field.required = False
                    if hasattr(field, 'allow_blank'):
                        field.allow_blank = True
                    if hasattr(field, 'allow_null'):
                        field.allow_null = True

    def to_internal_value(self, data):
        """
        Remove company field from description data before nested serializer validation.
        This prevents unique constraint validation error during nested serializer validation.
        """
        # Make a copy of data to avoid modifying the original
        data_copy = data.copy() if hasattr(data, 'copy') else dict(data) if isinstance(data, dict) else data
        
        # Remove company field from description data before validation
        if isinstance(data_copy, dict) and 'description' in data_copy:
            if isinstance(data_copy['description'], dict):
                description_data = data_copy['description'].copy()
                description_data.pop('company', None)
                data_copy['description'] = description_data
        
        # Call parent with modified data
        return super().to_internal_value(data_copy)

    def create(self, validated_data):
        jobwalls_data = validated_data.pop('jobwalls', [])
        description_data = validated_data.pop('description', None)

        company = self.context.get('company')
        if not company:
            raise serializers.ValidationError("Company is required")

        # Create jobwalls - delete existing ones first to handle resubmissions
        Jobwall.objects.filter(company=company).delete()
        jobwall_objs = []
        for jobwall_data in jobwalls_data:
            jobwall_data = dict(jobwall_data)
            jobwall_data['company'] = company
            for key in (
                'name',
                'form',
                'workload',
                'contract',
                'description',
                'benefits',
                'requirements',
                'url',
            ):
                jobwall_data.setdefault(key, '')
            # Choice fields need a valid value; use first option as draft placeholder if empty
            if self.context.get('draft'):
                if not jobwall_data.get('form'):
                    jobwall_data['form'] = 's'
                if not jobwall_data.get('workload'):
                    jobwall_data['workload'] = 'pelen'
                if not jobwall_data.get('contract'):
                    jobwall_data['contract'] = 'uop'
            jobwall_objs.append(Jobwall.objects.create(**jobwall_data))

        # Create or update description if provided
        description_obj = None
        if description_data:
            # Extract file field separately to ensure it's a file object
            logo_file = description_data.pop('logo_file', None)
            description_data['company'] = company
            
            # Check if description already exists for this company
            try:
                description_obj = Description.objects.get(company=company)
                # Update existing description
                for attr, value in description_data.items():
                    if attr != 'company':  # Don't update company
                        setattr(description_obj, attr, value)
                # Handle file field separately - only update if new file provided
                if logo_file is not None and logo_file != '':
                    description_obj.logo_file = logo_file
                description_obj.save()
            except Description.DoesNotExist:
                # Create new description if it doesn't exist
                description_obj = Description.objects.create(**description_data)
                # Set file field after creation if it exists
                if logo_file:
                    description_obj.logo_file = logo_file
                    description_obj.save()

        return {
            'jobwalls': jobwall_objs,
            'description': description_obj
        }

    def update(self, instance, validated_data):
        company = self.context.get('company')
        if not company:
            raise serializers.ValidationError("Company is required")

        jobwalls_data = validated_data.get('jobwalls')
        description_data = validated_data.get('description')

        # Update jobwalls - delete old, create new
        if jobwalls_data is not None:
            # Delete existing jobwalls for this company
            Jobwall.objects.filter(company=company).delete()
            
            # Create new jobwalls
            jobwall_objs = []
            for jobwall_data in jobwalls_data:
                jobwall_data = dict(jobwall_data)
                jobwall_data['company'] = company
                for key in (
                    'name',
                    'form',
                    'workload',
                    'contract',
                    'description',
                    'benefits',
                    'requirements',
                    'url',
                ):
                    jobwall_data.setdefault(key, '')
                if self.context.get('draft'):
                    if not jobwall_data.get('form'):
                        jobwall_data['form'] = 's'
                    if not jobwall_data.get('workload'):
                        jobwall_data['workload'] = 'pelen'
                    if not jobwall_data.get('contract'):
                        jobwall_data['contract'] = 'uop'
                jobwall_objs.append(Jobwall.objects.create(**jobwall_data))
            instance['jobwalls'] = jobwall_objs

        # Update description
        desc_instance = instance.get('description')
        if description_data is not None:
            if desc_instance:
                # Handle file field separately - only update if new file provided
                logo_file = description_data.pop('logo_file', None)
                # Only update if a new file is provided (not None/empty)
                if logo_file is not None and logo_file != '':
                    desc_instance.logo_file = logo_file
                
                # Handle other fields - update all provided fields
                for attr, value in description_data.items():
                    if attr != 'company':  # Don't update company
                        setattr(desc_instance, attr, value)
                desc_instance.save()
            else:
                # Create new description
                logo_file = description_data.pop('logo_file', None)
                description_data['company'] = company
                desc_instance = Description.objects.create(**description_data)
                
                # Set file field after creation if it exists
                if logo_file:
                    desc_instance.logo_file = logo_file
                    desc_instance.save()
                instance['description'] = desc_instance
        elif description_data is None and desc_instance:
            # If description is explicitly set to None, delete it
            desc_instance.delete()
            instance['description'] = None

        return instance


class Stage5Serializer(serializers.Serializer):
    final_data = FinalDataSerializer()
    lunches = LunchSerializer(many=True, required=False)
    pdi = PDISerializer(required=False, allow_null=True)
    pdi_attendees = PDIAttendeeSerializer(many=True, required=False)
    exhibitors = ExhibitorSerializer(many=True, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.context.get('draft'):
            self.fields['final_data'] = FinalDataSerializer(required=False)
            for field in self.fields['final_data'].fields.values():
                field.required = False
                if hasattr(field, 'allow_blank'):
                    field.allow_blank = True
                if hasattr(field, 'allow_null'):
                    field.allow_null = True

    def validate(self, data):
        if self.context.get('draft'):
            return data
        instance = getattr(self, 'instance', None) or {}
        fd_instance = instance.get('final_data')

        final_data = {}
        if fd_instance:
            final_data = {
                'el_devices': fd_instance.el_devices,
                'el_power': fd_instance.el_power,
                'el_low_power': fd_instance.el_low_power,
                'lunches_declined': fd_instance.lunches_declined,
                'no_other_delegates': fd_instance.no_other_delegates,
                'main_rep_name': fd_instance.main_rep_name,
                'main_rep_surname': fd_instance.main_rep_surname,
                'main_rep_phone': fd_instance.main_rep_phone,
                'main_rep_attendance': fd_instance.main_rep_attendance,
                'arrival_time_day1': fd_instance.arrival_time_day1,
                'arrival_time_day2': fd_instance.arrival_time_day2,
            }
        if 'final_data' in data:
            final_data.update(data['final_data'])
            data['final_data'] = final_data

        lunches_declined = final_data.get('lunches_declined', False)
        no_other_delegates = final_data.get('no_other_delegates', False)
        el_low_power = final_data.get('el_low_power', False)

        errors = {}

        if el_low_power:
            final_data['el_power'] = '≤100'
            if not (final_data.get('el_devices') or '').strip():
                final_data['el_devices'] = '≤100 W (np. komputer + ładowarka)'
            data['final_data'] = final_data
        else:
            if not (final_data.get('el_devices') or '').strip():
                errors.setdefault('final_data', {})['el_devices'] = (
                    'List devices separated by commas, or select low power (≤100 W).'
                )
            if not (final_data.get('el_power') or '').strip():
                errors.setdefault('final_data', {})['el_power'] = (
                    'Enter total power in watts, or select low power (≤100 W).'
                )

        if 'lunches' in data:
            lunches = data.get('lunches') or []
        elif fd_instance:
            lunches = [
                {
                    'day': lunch.day,
                    'lunch_quantity': lunch.lunch_quantity,
                    'diet_info': lunch.diet_info,
                }
                for lunch in instance.get('lunches', [])
            ]
        else:
            lunches = []

        if 'exhibitors' in data:
            exhibitors = data.get('exhibitors') or []
        elif instance.get('exhibitors') is not None:
            exhibitors = [
                {
                    'name': exhibitor.name,
                    'surname': exhibitor.surname,
                    'phone_number': exhibitor.phone_number,
                    'attendance': exhibitor.attendance,
                }
                for exhibitor in instance.get('exhibitors', [])
            ]
        else:
            exhibitors = []

        if lunches_declined:
            data['lunches'] = []
        else:
            total_lunches = sum(
                max(0, lunch.get('lunch_quantity') or 0) for lunch in lunches
            )
            if total_lunches < 1:
                errors.setdefault('final_data', {})['lunches_declined'] = (
                    'Choose lunch orders or select "Decline lunches".'
                )
            else:
                data['lunches'] = lunches

        main_rep_errors = {}
        for field in ('main_rep_name', 'main_rep_surname', 'main_rep_phone', 'main_rep_attendance'):
            value = final_data.get(field) or ''
            if field != 'main_rep_attendance':
                value = value.strip()
            if field == 'main_rep_attendance':
                if value not in VALID_ATTENDANCE:
                    main_rep_errors[field] = 'Attendance selection is required.'
            elif not value:
                main_rep_errors[field] = 'This field is required.'

        if final_data.get('main_rep_phone'):
            try:
                validate_phone_number(final_data['main_rep_phone'])
            except serializers.ValidationError as exc:
                main_rep_errors['main_rep_phone'] = exc.detail

        if main_rep_errors:
            errors['final_data'] = {**errors.get('final_data', {}), **main_rep_errors}

        if no_other_delegates:
            data['exhibitors'] = []
            exhibitors = []
        elif not exhibitors:
            errors.setdefault('final_data', {})['no_other_delegates'] = (
                'Add delegates or select "No other delegates".'
            )
        else:
            exhibitor_errors = []
            has_row_errors = False
            for exhibitor in exhibitors:
                row_errors = {}
                for field in ('name', 'surname', 'phone_number', 'attendance'):
                    value = (exhibitor.get(field) or '').strip()
                    if field == 'attendance':
                        if value not in VALID_ATTENDANCE:
                            row_errors[field] = 'Attendance selection is required.'
                    elif not value:
                        row_errors[field] = 'This field is required.'
                if exhibitor.get('phone_number'):
                    try:
                        validate_phone_number(exhibitor['phone_number'])
                    except serializers.ValidationError as exc:
                        row_errors['phone_number'] = exc.detail
                if row_errors:
                    has_row_errors = True
                # Always append (empty {} when OK) so list indices match exhibitors[];
                # Stage5Form maps server errors by index and ignores empty objects.
                exhibitor_errors.append(row_errors)
            if has_row_errors:
                errors['exhibitors'] = exhibitor_errors
            else:
                data['exhibitors'] = exhibitors

        main_rep_attendance = final_data.get('main_rep_attendance', '')
        if main_rep_attendance == 'none' and no_other_delegates:
            errors.setdefault('final_data', {})['main_rep_attendance'] = (
                'At least one person from the company must attend each fair day.'
            )
        elif main_rep_attendance in VALID_ATTENDANCE:
            for day_key in ('day1', 'day2'):
                if count_day_coverage(main_rep_attendance, data.get('exhibitors', []), day_key) < 1:
                    errors.setdefault('final_data', {})['main_rep_attendance'] = (
                        'At least one person from the company must attend each fair day.'
                    )
                    break

        if errors:
            raise ValidationError(errors)

        return data

    def _get_form(self):
        company = self.context.get('company')
        if not company:
            return None
        return Form.objects.filter(company=company).first()

    def create(self, validated_data):
        final_data_data = dict(validated_data.pop('final_data', None) or {})
        lunches_data = validated_data.pop('lunches', [])
        pdi_data = validated_data.pop('pdi', None)
        pdi_attendees_data = validated_data.pop('pdi_attendees', [])
        exhibitors_data = validated_data.pop('exhibitors', [])

        company = self.context.get('company')
        if company is not None and 'company' not in final_data_data:
            final_data_data['company'] = company

        final_data_obj = FinalData.objects.create(**final_data_data)
        
        form = Form.objects.get(company=final_data_obj.company)

        lunch_objs = []
        for lunch_data in lunches_data:
            lunch_data['form'] = final_data_obj
            lunch_objs.append(Lunch.objects.create(**lunch_data))

        pdi_obj = None
        if pdi_data:
            pdi_data['form'] = final_data_obj
            pdi_obj = PDI.objects.create(**pdi_data)

        pdi_attendee_objs = []
        for attendee_data in pdi_attendees_data:
            if pdi_obj:
                attendee_data['form'] = pdi_obj
            pdi_attendee_objs.append(PDIAttendee.objects.create(**attendee_data))

        # Exhibitors require a PDI, so create one if it doesn't exist but exhibitors are provided
        if exhibitors_data and not pdi_obj:
            # Create a default PDI with tickets_quantity=0 if not provided
            pdi_obj = PDI.objects.create(form=final_data_obj, tickets_quantity=0)

        exhibitor_objs = []
        for exhibitor_data in exhibitors_data:
            exhibitor_data['form'] = pdi_obj
            exhibitor_objs.append(Exhibitor.objects.create(**exhibitor_data))

        return {
            'final_data': final_data_obj,
            'lunches': lunch_objs,
            'pdi': pdi_obj,
            'pdi_attendees': pdi_attendee_objs,
            'exhibitors': exhibitor_objs
        }

    def update(self, instance, validated_data):
        form = self._get_form()
        
        fd_instance = instance.get('final_data')
        fd_data = validated_data.get('final_data')
        if fd_instance and fd_data:
            for attr, value in fd_data.items():
                setattr(fd_instance, attr, value)
            fd_instance.save()

        pdi_instance = instance.get('pdi')
        pdi_data = validated_data.get('pdi')
        if pdi_instance and pdi_data:
            for attr, value in pdi_data.items():
                setattr(pdi_instance, attr, value)
            pdi_instance.save()
        elif not pdi_instance and pdi_data and fd_instance:
            pdi_instance = PDI.objects.create(form=fd_instance, **pdi_data)
            instance['pdi'] = pdi_instance


        if 'lunches' in validated_data and fd_instance:
            Lunch.objects.filter(form=fd_instance).delete()
            new_lunches = [
                Lunch(form=fd_instance, **data)
                for data in validated_data['lunches']
            ]
            Lunch.objects.bulk_create(new_lunches)
            instance['lunches'] = new_lunches


        if 'pdi_attendees' in validated_data and pdi_instance:
            PDIAttendee.objects.filter(form=pdi_instance).delete()
            new_attendees = [
                PDIAttendee(form=pdi_instance, **data)
                for data in validated_data['pdi_attendees']
            ]
            PDIAttendee.objects.bulk_create(new_attendees)
            instance['pdi_attendees'] = new_attendees

        if 'exhibitors' in validated_data:
            # Exhibitors require a PDI, so ensure one exists
            if not pdi_instance and fd_instance:
                # Create a default PDI if it doesn't exist
                pdi_instance = PDI.objects.create(form=fd_instance, tickets_quantity=0)
                instance['pdi'] = pdi_instance
            
            if pdi_instance:
                Exhibitor.objects.filter(form=pdi_instance).delete()
                new_exhibitors = [
                    Exhibitor(form=pdi_instance, **data)
                    for data in validated_data['exhibitors']
                ]
                Exhibitor.objects.bulk_create(new_exhibitors)
                instance['exhibitors'] = new_exhibitors

        return instance


class FAQItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = FAQItem
        fields = [
            'id',
            'category',
            'question_pl',
            'answer_pl',
            'question_en',
            'answer_en',
            'order',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


ALLOWED_COMPANY_NOTIFICATION_STATUSES = (STATUS_MAIN, STATUS_PARTENER, STATUS_BASIC)


def _is_safe_notification_action_url(url: str, allow_placeholder: bool = True) -> bool:
    if not url:
        return False
    if url == "#":
        return allow_placeholder
    if url.startswith("/") and not url.startswith("//"):
        return True
    lowered = url.lower()
    return lowered.startswith("https://") or lowered.startswith("http://")


def _validate_notification_actions(raw_actions, allow_placeholder: bool = True):
    if raw_actions is None:
        return []
    if not isinstance(raw_actions, list):
        raise serializers.ValidationError("Actions must be a list of objects.")
    if len(raw_actions) > 5:
        raise serializers.ValidationError("Maximum 5 buttons are allowed.")

    cleaned = []
    for index, entry in enumerate(raw_actions):
        if not isinstance(entry, dict):
            raise serializers.ValidationError(f"Action #{index + 1} must be an object.")
        label = str(entry.get("label") or "").strip()
        url = str(entry.get("url") or "").strip()
        if not label:
            raise serializers.ValidationError(f"Action #{index + 1} label is required.")
        if len(label) > 80:
            raise serializers.ValidationError(f"Action #{index + 1} label exceeds 80 characters.")
        if not url:
            raise serializers.ValidationError(f"Action #{index + 1} URL is required.")
        if len(url) > 1000:
            raise serializers.ValidationError(f"Action #{index + 1} URL exceeds 1000 characters.")
        if not _is_safe_notification_action_url(url, allow_placeholder=allow_placeholder):
            raise serializers.ValidationError(
                f"Action #{index + 1} URL must start with https://, http://, / or be #."
            )
        cleaned.append({"label": label, "url": url})
    return cleaned


class CompanyNotificationCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    heading = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    body = serializers.CharField()
    actions = serializers.JSONField(required=False, default=list)

    title_en = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    heading_en = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    body_en = serializers.CharField(required=False, allow_blank=True, default="")
    actions_en = serializers.JSONField(required=False, default=list)

    target_mode = serializers.ChoiceField(
        choices=[c[0] for c in CompanyNotification.TARGET_CHOICES],
        default=CompanyNotification.TARGET_ALL,
    )
    target_statuses = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        default=list,
    )
    target_company_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
    include_future_companies = serializers.BooleanField(required=False, default=True)
    lock_seconds = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=0,
        max_value=60,
        default=None,
    )
    send_email = serializers.BooleanField(required=False, default=False)
    is_active = serializers.BooleanField(required=False, default=True)

    def validate_actions(self, value):
        return _validate_notification_actions(value, allow_placeholder=True)

    def validate_actions_en(self, value):
        return _validate_notification_actions(value, allow_placeholder=True)

    def validate(self, attrs):
        title = (attrs.get("title") or "").strip()
        body = (attrs.get("body") or "").strip()
        if not title:
            raise serializers.ValidationError({"title": "Title cannot be blank."})
        if not body:
            raise serializers.ValidationError({"body": "Body cannot be blank."})
        attrs["title"] = title
        attrs["heading"] = (attrs.get("heading") or "").strip()
        attrs["body"] = body
        attrs["title_en"] = (attrs.get("title_en") or "").strip()
        attrs["heading_en"] = (attrs.get("heading_en") or "").strip()
        attrs["body_en"] = (attrs.get("body_en") or "").strip()

        target_mode = attrs.get("target_mode", CompanyNotification.TARGET_ALL)
        if target_mode == CompanyNotification.TARGET_STATUSES:
            raw_statuses = attrs.get("target_statuses") or []
            deduped = []
            for code in raw_statuses:
                if code not in ALLOWED_COMPANY_NOTIFICATION_STATUSES:
                    raise serializers.ValidationError(
                        {"target_statuses": f"Invalid company status: {code}"}
                    )
                if code not in deduped:
                    deduped.append(code)
            if not deduped:
                raise serializers.ValidationError(
                    {"target_statuses": "Select at least one company package."}
                )
            attrs["target_statuses"] = deduped
            attrs["target_companies"] = []
        elif target_mode == CompanyNotification.TARGET_COMPANIES:
            raw_ids = attrs.get("target_company_ids") or []
            deduped_ids = list(dict.fromkeys(raw_ids))
            if not deduped_ids:
                raise serializers.ValidationError(
                    {"target_company_ids": "Select at least one company."}
                )
            companies = list(Company.objects.filter(id__in=deduped_ids).order_by("name"))
            if len(companies) != len(deduped_ids):
                found_ids = {c.id for c in companies}
                missing = [cid for cid in deduped_ids if cid not in found_ids]
                raise serializers.ValidationError(
                    {"target_company_ids": f"Unknown company IDs: {missing}"}
                )
            attrs["target_statuses"] = []
            attrs["target_companies"] = companies
            attrs["include_future_companies"] = False
        else:
            attrs["target_statuses"] = []
            attrs["target_companies"] = []

        return attrs

    def create(self, validated_data):
        from django.db.models import Max

        target_companies = validated_data.pop("target_companies", [])
        validated_data.pop("target_company_ids", None)
        created_by = self.context.get("created_by")

        target_mode = validated_data.get("target_mode", CompanyNotification.TARGET_ALL)
        include_future = validated_data.get("include_future_companies", True)
        auto_send_order = 0
        if include_future and target_mode in (
            CompanyNotification.TARGET_ALL,
            CompanyNotification.TARGET_STATUSES,
        ):
            max_order = (
                CompanyNotification.objects.aggregate(max_val=Max("auto_send_order"))[
                    "max_val"
                ]
                or 0
            )
            auto_send_order = max_order + 1

        notif = CompanyNotification.objects.create(
            created_by=created_by,
            auto_send_order=auto_send_order,
            **validated_data,
        )
        if notif.target_mode == CompanyNotification.TARGET_COMPANIES and target_companies:
            notif.target_companies.set(target_companies)
        elif not include_future and target_mode in (
            CompanyNotification.TARGET_ALL,
            CompanyNotification.TARGET_STATUSES,
        ):
            if target_mode == CompanyNotification.TARGET_ALL:
                snapshot = list(Company.objects.all())
            else:
                snapshot = list(Company.objects.filter(status__in=(notif.target_statuses or [])))
            if snapshot:
                notif.target_companies.set(snapshot)
        return notif


class CompanyNotificationUpdateSerializer(serializers.Serializer):
    is_active = serializers.BooleanField(required=False)
    include_future_companies = serializers.BooleanField(required=False)
    send_email = serializers.BooleanField(required=False)
    lock_seconds = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=0,
        max_value=60,
    )
    target_mode = serializers.ChoiceField(
        choices=CompanyNotification.TARGET_CHOICES,
        required=False,
    )
    target_statuses = serializers.ListField(
        child=serializers.ChoiceField(choices=ALLOWED_COMPANY_NOTIFICATION_STATUSES),
        required=False,
        allow_empty=True,
    )
    target_company_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=True,
    )
    send_pending_emails = serializers.BooleanField(required=False, default=False)


def serialize_company_notification_for_company(
    notification: CompanyNotification,
    state: CompanyNotificationState | None,
    settings_obj=None,
) -> dict:
    return {
        "id": notification.id,
        "title": notification.title,
        "heading": notification.heading,
        "body": notification.body,
        "actions": notification.actions or [],
        "title_en": notification.title_en,
        "heading_en": notification.heading_en,
        "body_en": notification.body_en,
        "actions_en": notification.actions_en or [],
        "lock_seconds": notification.effective_lock_seconds(settings_obj),
        "include_future_companies": notification.include_future_companies,
        "auto_send_order": notification.auto_send_order,
        "created_at": notification.created_at.isoformat(),
        "lock_completed_at": (
            state.lock_completed_at.isoformat() if state and state.lock_completed_at else None
        ),
        "remind_later_at": (
            state.remind_later_at.isoformat() if state and state.remind_later_at else None
        ),
        "clicked_actions": list(state.clicked_actions or []) if state else [],
        "dismissed_at": (
            state.dismissed_at.isoformat() if state and state.dismissed_at else None
        ),
        "email_sent_at": (
            state.email_sent_at.isoformat() if state and state.email_sent_at else None
        ),
        "show_popup": notification.show_popup,
        "is_system": notification.is_system,
        "is_new": not (state and state.dismissed_at is not None),
    }


def serialize_company_notification_for_admin(
    notification: CompanyNotification,
    include_recipients: bool = False,
    settings_obj=None,
    scoped_companies=None,
    staff_read_at=None,
    can_manage: bool = True,
) -> dict:
    recipients_qs = (
        scoped_companies
        if scoped_companies is not None
        else notification.get_recipient_companies()
    )
    recipient_ids = list(recipients_qs.values_list("id", flat=True))
    states_by_company = (
        {
            st.company_id: st
            for st in CompanyNotificationState.objects.filter(
                notification=notification,
                company_id__in=recipient_ids,
            )
        }
        if recipient_ids
        else {}
    )
    dismissed_count = sum(
        1 for st in states_by_company.values() if st.dismissed_at is not None
    )
    remind_later_count = sum(
        1
        for st in states_by_company.values()
        if st.remind_later_at is not None and st.dismissed_at is None
    )
    read_count = sum(
        1
        for st in states_by_company.values()
        if st.lock_completed_at is not None
        or st.remind_later_at is not None
        or st.dismissed_at is not None
    )
    unopened_count = max(0, len(recipient_ids) - read_count)
    clicked_actions_count = sum(
        1 for st in states_by_company.values() if bool(st.clicked_actions)
    )
    email_sent_count = sum(
        1 for st in states_by_company.values() if st.email_sent_at is not None
    )
    created_by = notification.created_by
    if created_by:
        full_name = f"{created_by.first_name} {created_by.last_name}".strip()
        created_by_label = full_name or created_by.username or created_by.email
    else:
        created_by_label = ""

    payload = {
        "id": notification.id,
        "title": notification.title,
        "heading": notification.heading,
        "body": notification.body,
        "actions": notification.actions or [],
        "title_en": notification.title_en,
        "heading_en": notification.heading_en,
        "body_en": notification.body_en,
        "actions_en": notification.actions_en or [],
        "target_mode": notification.target_mode,
        "target_statuses": notification.target_statuses or [],
        "target_company_ids": list(
            notification.target_companies.values_list("id", flat=True)
        ),
        "include_future_companies": notification.include_future_companies,
        "lock_seconds": notification.effective_lock_seconds(settings_obj),
        "custom_lock_seconds": notification.lock_seconds,
        "send_email": notification.send_email,
        "auto_send_order": notification.auto_send_order,
        "is_active": notification.is_active,
        "recipients_count": len(recipient_ids),
        "dismissed_count": dismissed_count,
        "remind_later_count": remind_later_count,
        "read_count": read_count,
        "unopened_count": unopened_count,
        "clicked_actions_count": clicked_actions_count,
        "email_sent_count": email_sent_count,
        "can_manage": can_manage,
        "staff_read_at": staff_read_at.isoformat() if staff_read_at else None,
        "created_by_label": created_by_label,
        "created_at": notification.created_at.isoformat(),
    }
    if include_recipients:
        payload["recipients"] = [
            {
                "id": c.id,
                "name": c.name,
                "email": c.email,
                "status": c.status,
                "dismissed_at": (
                    states_by_company[c.id].dismissed_at.isoformat()
                    if c.id in states_by_company and states_by_company[c.id].dismissed_at
                    else None
                ),
                "remind_later_at": (
                    states_by_company[c.id].remind_later_at.isoformat()
                    if c.id in states_by_company and states_by_company[c.id].remind_later_at
                    else None
                ),
                "lock_completed_at": (
                    states_by_company[c.id].lock_completed_at.isoformat()
                    if c.id in states_by_company and states_by_company[c.id].lock_completed_at
                    else None
                ),
                "clicked_actions": (
                    list(states_by_company[c.id].clicked_actions or [])
                    if c.id in states_by_company
                    else []
                ),
                "email_sent_at": (
                    states_by_company[c.id].email_sent_at.isoformat()
                    if c.id in states_by_company and states_by_company[c.id].email_sent_at
                    else None
                ),
            }
            for c in recipients_qs
        ]
    return payload