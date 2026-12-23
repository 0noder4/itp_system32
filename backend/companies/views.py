import logging
import os
import re
import unicodedata
from textwrap import dedent
from urllib.parse import quote

from django.core.mail import EmailMultiAlternatives
from django.conf import settings
from django.template.loader import render_to_string
from django.core.exceptions import ValidationError

from rest_framework import generics, status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from users.permissions import HasStaffRole, IsAdmin, IsCompany, user_has_staff_role

from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone

from .models import (
    Company, CompanyInvitation, CompanyNotification, CompanyNotificationStaffRead, CompanyNotificationState,
    Form, Feedback, BasicData, Address,
    StandDetails, Stand, EquipmentItem, EquipmentSelection, Workshop, Jobwall,
    Description, FinalData, Lunch, PDI, PDIAttendee, Exhibitor, Settings,
    InvitationExpiryReminderSent, MapLayout, FAQItem, compute_invitation_expires_at,
    company_can_access_stage3, ensure_basic_workshop_skipped,
)
from .map_seed import (
    find_track_for_labels,
    repartition_options,
    seed_span_for_selection,
    suggest_labels_for_manual,
    validate_manual_partition,
    validate_track_segments,
)
from .map_layout_service import (
    apply_repartition_to_layout,
    get_day_layout,
    reset_layout,
    serialize_layout,
)
from .notifications import (
    create_stage_accepted_system_notification,
    create_stage_rejected_system_notification,
    create_stage_reminder_system_notification,
    create_stand_assignment_system_notification,
    create_website_published_system_notification,
    invitation_calendar_date,
    send_auto_company_notification_emails_for_new_company,
    send_company_notification_emails_for_notification,
    send_invitation_expiry_reminder_exhibitor,
    send_stage_pending_fr_email,
    send_website_published_email,
    today_in_invitation_tz,
)
from .pricing import (
    get_free_jobwall_count,
    get_free_lunches_per_day,
    serialize_company_cost_summary,
)
from .serializers import (
    CompanySerializer, CompanyInvitationSerializer, CompanyRegistrationSerializer,
    FormSerializer, FeedbackSerializer, BasicDataSerializer, AddressSerializer,
    StandDetailsSerializer, EquipmentItemSerializer, EquipmentSelectionSerializer,
    WorkshopSerializer, JobwallSerializer,
    DescriptionSerializer, FinalDataSerializer, LunchSerializer,
    PDISerializer, PDIAttendeeSerializer, ExhibitorSerializer,
    Stage1Serializer, Stage2Serializer, Stage4Serializer, Stage5Serializer,
    FAQItemSerializer,
    CompanyNotificationCreateSerializer,
    CompanyNotificationUpdateSerializer,
    serialize_company_notification_for_admin,
    serialize_company_notification_for_company,
)

logger = logging.getLogger(__name__)


def validate_company_id(company_id):
    """Validate that company_id is a valid integer."""
    try:
        return int(company_id)
    except (ValueError, TypeError):
        raise ValidationError("company_id must be a valid integer")


def validate_stage_num(stage_num):
    """Validate that stage_num is between 1 and 5."""
    try:
        stage = int(stage_num)
        if stage not in [1, 2, 3, 4, 5]:
            raise ValidationError("stage_num must be between 1 and 5")
        return stage
    except (ValueError, TypeError):
        raise ValidationError("stage_num must be a valid integer")


def get_latest_feedback(company, stage_num):
    """Get the latest feedback for a stage, or None if it doesn't exist."""
    try:
        feedback = Feedback.objects.filter(
            company=company,
            form=f'stage_{stage_num}'
        ).order_by('-id').first()
        return feedback
    except Exception:
        return None


def create_or_update_feedback(company, stage_num, feedback_status='pending', comment='', notify_fr=False):
    """Create or update feedback for a stage."""
    previous = Feedback.objects.filter(company=company, form=f'stage_{stage_num}').first()
    previous_status = previous.status if previous else None
    feedback, created = Feedback.objects.update_or_create(
        company=company,
        form=f'stage_{stage_num}',
        defaults={
            'status': feedback_status,
            'comment': comment,
        }
    )
    if notify_fr and feedback_status == 'pending' and previous_status != 'pending':
        try:
            send_stage_pending_fr_email(company, stage_num, previous_status)
        except Exception as e:
            logger.error(f"Error sending stage pending FR email: {e}", exc_info=True)
    return feedback


def parse_is_draft(request):
    """True when exhibitor saves a draft (no Feedback / no FR email)."""
    raw = None
    if hasattr(request.data, 'get'):
        raw = request.data.get('draft')
    if isinstance(raw, list) and raw:
        raw = raw[0]
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return False
    return str(raw).strip().lower() in ('1', 'true', 'yes', 'on')


def stage_has_feedback(company, stage_num):
    return Feedback.objects.filter(company=company, form=f'stage_{stage_num}').exists()


def check_previous_stages_submitted(company, stage_num):
    """
    Gate stages 2–5: previous stages must be submitted (Feedback exists).
    Draft-only ORM rows are not enough. Stage 3 is skipped for basic exhibitors.
    Returns a Response on failure, else None.
    """
    for n in range(1, stage_num):
        if n == 3 and not company_can_access_stage3(company):
            ensure_basic_workshop_skipped(company)
            continue
        if not stage_has_feedback(company, n):
            return Response(
                {"detail": f"Stage {n} must be submitted before accessing stage {stage_num}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
    return None


def draft_blocked_response(latest_feedback):
    """Drafts are not allowed while pending review or after acceptance (use resubmit)."""
    if latest_feedback and latest_feedback.status in ('pending', 'accepted'):
        return Response(
            {"detail": "Cannot save a draft while this stage is pending approval or accepted"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


def apply_stage_write_side_effects(company, form, stage_num, *, is_draft, latest_feedback=None, is_create=False):
    """
    After a successful stage write: submit creates/updates Feedback pending;
    draft leaves Feedback untouched and does not flip completion for submit path.
    """
    if is_draft:
        return
    if latest_feedback and latest_feedback.status == 'accepted':
        setattr(form, f'stage_{stage_num}_completed', False)
        form.save(update_fields=[f'stage_{stage_num}_completed', 'updated_at'])
    elif is_create:
        setattr(form, f'stage_{stage_num}_completed', False)
        form.save(update_fields=[f'stage_{stage_num}_completed', 'updated_at'])
    create_or_update_feedback(company, stage_num, 'pending', '', notify_fr=True)

# --- COMPANY VIEWS ---
class CompanyListView(APIView):
    """
    List all companies or create a new company.
    GET is also used by the stand map, so LG can read the list; creating stays with FR.
    """

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated(), HasStaffRole("fr", "lg", "opiekun")()]
        return [IsAuthenticated(), HasStaffRole("fr")()]
    
    def get(self, request):
        companies = (
            Company.objects.select_related(
                'form',
                'basic_data',
                'stand_details',
                'workshops',
                'description',
                'finaldata',
                'representative',
                'fr_resp',
                'opiekun',
            )
            .prefetch_related('feedback', 'jobwalls')
            .all()
        )
        serializer = CompanySerializer(companies, many=True)
        return Response(serializer.data)
    
    def post(self, request):
        serializer = CompanySerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CompanyDetailView(APIView):
    """
    Retrieve, update or delete a company instance.
    GET: staff/admin or the company's own representative. PUT/PATCH: staff/admin only.
    """
    permission_classes = [IsAuthenticated]

    def check_permissions(self, request):
        super().check_permissions(request)
        if request.method != 'GET' and not user_has_staff_role(request.user, 'fr'):
            self.permission_denied(request)

    def get(self, request, id):
        try:
            validate_company_id(id)
            company = Company.objects.get(id=id)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyDetailView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving the company"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        if (
            company.representative_id != request.user.id
            and not user_has_staff_role(request.user, 'fr', 'lg')
        ):
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)

        serializer = CompanySerializer(company)
        return Response(serializer.data)
    
    def put(self, request, id):
        try:
            validate_company_id(id)
            company = Company.objects.get(id=id)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyDetailView.put: {e}", exc_info=True)
            return Response({"detail": "An error occurred while updating the company"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        serializer = CompanySerializer(company, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    def patch(self, request, id):
        """
        Update stands for a company. Accepts day1_stand and day2_stand data.
        """
        try:
            validate_company_id(id)
            company = Company.objects.get(id=id)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyDetailView.patch: {e}", exc_info=True)
            return Response({"detail": "An error occurred while updating stands"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        # Track if stands were changed to send email
        stands_changed = False
        
        # Get existing stands before update
        existing_day1 = Stand.objects.filter(company=company, day='day1').first()
        existing_day2 = Stand.objects.filter(company=company, day='day2').first()
        
        # Handle stand updates
        has_day1 = 'day1_stand' in request.data
        has_day2 = 'day2_stand' in request.data
        day1_stand_data = request.data.get('day1_stand')
        day2_stand_data = request.data.get('day2_stand')

        def _stand_taken_by_other(day: str, stand_number: str):
            """Return company name if another firm already has this booth that day."""
            if not stand_number or stand_number == "brak":
                return None
            other = (
                Stand.objects.filter(day=day, stand_number=stand_number)
                .exclude(company_id=company.id)
                .select_related("company")
                .first()
            )
            return other.company.name if other else None

        valid_sizes = ["podstawowy", "standardowy", "rozszerzony", "12m2"]

        # Validate both days before writing (avoid partial day1 save then day2 conflict)
        for day_key, stand_data in (
            ("day1", day1_stand_data),
            ("day2", day2_stand_data),
        ):
            if not isinstance(stand_data, dict):
                continue
            raw_num = stand_data.get("stand_number")
            raw_size = stand_data.get("stand_size")
            if not raw_num or not raw_size:
                continue
            stand_number = str(raw_num).strip()
            if len(stand_number) < 2 or len(stand_number) > 10:
                return Response(
                    {"detail": "Stand number must be 2-10 characters"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if raw_size not in valid_sizes:
                return Response(
                    {
                        "detail": f"Stand size must be one of: {', '.join(valid_sizes)}"
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            taken_by = _stand_taken_by_other(day_key, stand_number)
            if taken_by:
                day_label = "dzień 1" if day_key == "day1" else "dzień 2"
                return Response(
                    {
                        "detail": (
                            f"Stoisko {stand_number} ({day_label}) jest już "
                            f"przypisane firmie „{taken_by}”."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

        for day_key, present, stand_data, existing_stand in (
            ("day1", has_day1, day1_stand_data, existing_day1),
            ("day2", has_day2, day2_stand_data, existing_day2),
        ):
            if not present:
                continue
            raw_num = stand_data.get('stand_number') if isinstance(stand_data, dict) else None
            raw_size = stand_data.get('stand_size') if isinstance(stand_data, dict) else None
            stand_number = str(raw_num).strip() if raw_num else ''
            if stand_number and raw_size:
                if (
                    not existing_stand
                    or existing_stand.stand_number != stand_number
                    or existing_stand.stand_size != raw_size
                ):
                    Stand.objects.update_or_create(
                        company=company,
                        day=day_key,
                        defaults={
                            'stand_number': stand_number,
                            'stand_size': raw_size,
                        },
                    )
                    stands_changed = True
            elif existing_stand:
                Stand.objects.filter(company=company, day=day_key).delete()
                stands_changed = True
        
        # Send email + in-system notification only when explicitly requested
        raw_send_notification = request.data.get('send_notification', False)
        if isinstance(raw_send_notification, str):
            send_notification = raw_send_notification.strip().lower() not in ('false', '0', 'no', '')
        else:
            send_notification = bool(raw_send_notification)

        if stands_changed and send_notification:
            logger.info(f"Stand assignment changed for company {company.id}, sending notification")
            email_sent = False
            try:
                email_sent = bool(self._send_stand_assignment_email(company))
                if email_sent:
                    logger.info(f"Stand assignment email sent successfully for company {company.id}")
            except Exception as e:
                logger.error(f"Error sending stand assignment email for company {company.id}: {e}", exc_info=True)
                # Don't fail the request if email fails
            try:
                create_stand_assignment_system_notification(
                    company,
                    created_by=request.user,
                    email_sent=email_sent,
                )
            except Exception as e:
                logger.error(f"Error creating stand assignment system notification for company {company.id}: {e}", exc_info=True)
        elif stands_changed and not send_notification:
            logger.info(f"Stand assignment changed for company {company.id}, notification not requested")
        else:
            logger.info(f"No stand changes detected for company {company.id}")
        
        # Return updated company data
        serializer = CompanySerializer(company)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    def _send_stand_assignment_email(self, company):
        """Send email notification when stand assignment is updated. Returns True if sent, False if skipped."""
        # Get company representative
        representative = company.representative
        if not representative or not representative.email:
            logger.warning(f"No representative email found for company {company.id}")
            return False
        
        logger.info(f"Sending stand assignment email to {representative.email} for company {company.id}")
        
        # Get language preference (default to Polish)
        language = getattr(representative, 'language', 'pl') or 'pl'
        if language not in ['en', 'pl']:
            language = 'pl'
        
        # Get current stand assignments
        day1_stand = Stand.objects.filter(company=company, day='day1').first()
        day2_stand = Stand.objects.filter(company=company, day='day2').first()
        
        # Stand size display mapping
        size_display = {
            'podstawowy': {'en': '4m²', 'pl': '4m²'},
            'standardowy': {'en': '6m²', 'pl': '6m²'},
            'rozszerzony': {'en': '8m²', 'pl': '8m²'},
            '12m2': {'en': '12m²', 'pl': '12m²'},
        }
        
        # Prepare stand data for template
        day1_stand_data = None
        day2_stand_data = None
        
        if day1_stand:
            day1_stand_data = {
                'stand_number': day1_stand.stand_number,
                'stand_size_display': size_display.get(day1_stand.stand_size, {}).get(language, day1_stand.stand_size)
            }
        
        if day2_stand:
            day2_stand_data = {
                'stand_number': day2_stand.stand_number,
                'stand_size_display': size_display.get(day2_stand.stand_size, {}).get(language, day2_stand.stand_size)
            }
        
        # Dashboard link
        dashboard_link = f"{settings.FRONTEND_BASE_URL}/panel/exhibitor"
        
        # Use backend URL for static files (logo is hosted on backend)
        logo_url = f"{settings.BACKEND_BASE_URL}{settings.STATIC_URL}images/ITP_LOGO_horizontal_black.png"
        
        # Select template based on language
        template_name = f"emails/stand_assigned_{language}.html"
        if language == 'en':
            subject = "Stand Assignment Update - ITP System"
        else:
            subject = "Aktualizacja przypisania stoiska - ITP System"
        
        # Get staff contact email (fr_resp) or default
        staff_email = None
        if company.fr_resp and company.fr_resp.email:
            staff_email = company.fr_resp.email
        default_email = Settings.get_settings().get_general_contact_email()
        
        # Build contact text for plain messages
        if staff_email:
            contact_text_en = f" your account manager at {staff_email}"
            contact_text_pl = f" z Państwa opiekunem pod adresem {staff_email}"
        else:
            contact_text_en = f" us at {default_email}"
            contact_text_pl = f" z nami pod adresem {default_email}"
        
        # Get job fair dates from settings
        system_settings = Settings.get_settings()
        day1_display_en = system_settings.get_day1_display_en()
        day1_display_pl = system_settings.get_day1_display_pl()
        day2_display_en = system_settings.get_day2_display_en()
        day2_display_pl = system_settings.get_day2_display_pl()
        
        # Plain text message
        if language == 'en':
            plain_message = f"""Hello {representative.username or representative.email},

Your stand assignment for {company.name} has been updated.

"""
            if day1_stand_data:
                plain_message += f"Day 1 Stand ({day1_display_en}):\nStand Number: {day1_stand_data['stand_number']}\nSize: {day1_stand_data['stand_size_display']}\n\n"
            if day2_stand_data:
                plain_message += f"Day 2 Stand ({day2_display_en}):\nStand Number: {day2_stand_data['stand_number']}\nSize: {day2_stand_data['stand_size_display']}\n\n"
            if not day1_stand_data and not day2_stand_data:
                plain_message += "Your stand assignments have been removed.\n\n"
            
            plain_message += f"""You can view your stand information and other company details in your dashboard: {dashboard_link}

If you have any questions, please contact{contact_text_en}."""
        else:
            plain_message = f"""Szanowni Państwo,

Przypisanie stoiska dla firmy {company.name} zostało zaktualizowane.

"""
            if day1_stand_data:
                plain_message += f"Stoisko dzień 1 ({day1_display_pl}):\nNumer stoiska: {day1_stand_data['stand_number']}\nRozmiar: {day1_stand_data['stand_size_display']}\n\n"
            if day2_stand_data:
                plain_message += f"Stoisko dzień 2 ({day2_display_pl}):\nNumer stoiska: {day2_stand_data['stand_number']}\nRozmiar: {day2_stand_data['stand_size_display']}\n\n"
            if not day1_stand_data and not day2_stand_data:
                plain_message += "Przypisania stoisk dla Państwa firmy zostały usunięte.\n\n"
            
            plain_message += f"""Mogą Państwo zobaczyć informacje o stoisku oraz pozostałe szczegóły firmy w panelu: {dashboard_link}

W razie pytań prosimy o kontakt{contact_text_pl}."""
        
        # Render HTML template
        try:
            html_content = render_to_string(template_name, {
                'company_name': company.name,
                'day1_stand': day1_stand_data,
                'day2_stand': day2_stand_data,
                'day1_display': day1_display_en if language == 'en' else day1_display_pl,
                'day2_display': day2_display_en if language == 'en' else day2_display_pl,
                'dashboard_link': dashboard_link,
                'logo_url': logo_url,
                'staff_email': staff_email,
                'default_email': default_email,
            })
            logger.info(f"Email template '{template_name}' rendered successfully")
        except Exception as e:
            logger.error(f"Error rendering email template '{template_name}': {e}", exc_info=True)
            raise
        
        # Send email with HTML and plain text alternatives
        try:
            email_message = EmailMultiAlternatives(
                subject=subject,
                body=plain_message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[representative.email],
            )
            email_message.attach_alternative(html_content, "text/html")
            email_message.send(fail_silently=False)
            logger.info(f"Email sent successfully to {representative.email}")
            return True
        except Exception as e:
            logger.error(f"Error sending email to {representative.email}: {e}", exc_info=True)
            raise
    
    def delete(self, request, id):
        try:
            validate_company_id(id)
            company = Company.objects.get(id=id)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyDetailView.delete: {e}", exc_info=True)
            return Response({"detail": "An error occurred while deleting the company"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        company.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

class CompanyInvitationListView(APIView):
    """
    List all company invitations.
    """
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]
    
    def get(self, request):
        invitations = CompanyInvitation.objects.all().order_by('-created_at')
        serializer = CompanyInvitationSerializer(invitations, many=True)
        return Response(serializer.data)


class CompanyInvitationDetailView(APIView):
    """
    Retrieve, update, or cancel a single company invitation by ID.
    """
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]
    
    def get(self, request, id):
        try:
            validate_company_id(id)
            invitation = CompanyInvitation.objects.get(id=id)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except CompanyInvitation.DoesNotExist:
            return Response({"detail": "Invitation not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyInvitationDetailView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving the invitation"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        serializer = CompanyInvitationSerializer(invitation)
        return Response(serializer.data)
    
    def patch(self, request, id):
        """
        Cancel an invitation by setting is_cancelled to True.
        """
        try:
            validate_company_id(id)
            invitation = CompanyInvitation.objects.get(id=id)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except CompanyInvitation.DoesNotExist:
            return Response({"detail": "Invitation not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyInvitationDetailView.patch: {e}", exc_info=True)
            return Response({"detail": "An error occurred while updating the invitation"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        # Check if invitation is already accepted
        if invitation.is_accepted:
            return Response({"detail": "Cannot cancel an already accepted invitation"}, status=status.HTTP_400_BAD_REQUEST)
        
        # Check if invitation is already cancelled (also blocks clearing is_resigned)
        if invitation.is_cancelled:
            return Response({"detail": "Invitation is already cancelled"}, status=status.HTTP_400_BAD_REQUEST)
        
        # Cancel the invitation; set resign flag explicitly from this request
        # (False clears an orphaned admin-only is_resigned before cancel)
        invitation.is_cancelled = True
        invitation.is_resigned = request.data.get('is_resigned') is True
        invitation.save(update_fields=['is_cancelled', 'is_resigned', 'updated_at'])
        
        serializer = CompanyInvitationSerializer(invitation)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        """
        Permanently delete a cancelled invitation.
        Accepted and active (not accepted / expired) invitations cannot be deleted here.
        """
        try:
            validate_company_id(id)
            invitation = CompanyInvitation.objects.get(id=id)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except CompanyInvitation.DoesNotExist:
            return Response({"detail": "Invitation not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyInvitationDetailView.delete: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while deleting the invitation"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if invitation.is_accepted:
            return Response(
                {"detail": "Cannot delete an already accepted invitation"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not invitation.is_cancelled:
            return Response(
                {"detail": "Only cancelled invitations can be deleted"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        invitation.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyInvitationView(generics.CreateAPIView):
    serializer_class = CompanyInvitationSerializer
    queryset = CompanyInvitation.objects.all()
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def perform_create(self, serializer):
        # Set the creator to the current user (staff member who created the invitation)
        invitation = serializer.save(created_by=self.request.user)
        invitation.expires_at = compute_invitation_expires_at()
        invitation.save(update_fields=['expires_at'])
        validity_days = Settings.get_settings().invitation_validity_days
        
        # Get language from invitation model (default to English)
        language = invitation.language or 'en'
        if language not in ['en', 'pl']:
            language = 'en'
        
        # Get registration link with language parameter
        registration_link = f"{settings.FRONTEND_BASE_URL}/auth/register?token={invitation.token}&lang={language}"
        # Use backend URL for static files (logo is hosted on backend)
        logo_url = f"{settings.BACKEND_BASE_URL}{settings.STATIC_URL}images/ITP_LOGO_horizontal_black.png"

        # Select template based on language
        template_name = f"emails/invitation_{language}.html"

        # Subject and plain text based on language (aligned with expiry-reminder tone)
        if language == 'pl':
            subject = "Dokończenie rejestracji - Inżynierskie Targi Pracy - ITP System"
            plain_message = dedent(f"""
                Państwa konto na platformie wystawców Inżynierskich Targów Pracy jest gotowe do rejestracji.
                Państwa login: {invitation.company_name}

                Prosimy o dokończenie rejestracji:
                {registration_link}

                Link wygaśnie za {validity_days} dni.
            """).strip()
        else:
            subject = "Complete registration - Engineering Job Fair - ITP System"
            plain_message = dedent(f"""
                Your exhibitor account for the Engineering Job Fair platform is ready to register.
                Your login: {invitation.company_name}

                Complete your registration:
                {registration_link}

                This link will expire in {validity_days} days.
            """).strip()

        # Get staff contact email (fr_resp) or default
        # First, try to get from the user who created the invitation
        staff_email = None
        default_email = Settings.get_settings().get_general_contact_email()
        if invitation.created_by and invitation.created_by.email:
            staff_email = invitation.created_by.email
        else:
            # If not available from creator, try to get from existing company (if it exists)
            try:
                existing_company = Company.objects.get(name=invitation.company_name)
                if existing_company.fr_resp and existing_company.fr_resp.email:
                    staff_email = existing_company.fr_resp.email
            except Company.DoesNotExist:
                pass  # Company doesn't exist yet, which is expected for new invitations
        
        # Render HTML template
        html_content = render_to_string(template_name, {
            'company_name': invitation.company_name,
            'registration_link': registration_link,
            'logo_url': logo_url,
            'staff_email': staff_email,
            'default_email': default_email,
            'validity_days': validity_days,
        })

        # Send email with HTML and plain text alternatives
        email_message = EmailMultiAlternatives(
            subject=subject,
            body=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[invitation.email],
        )
        email_message.attach_alternative(html_content, "text/html")
        email_message.send()


class CompanyRegistrationView(APIView):
    authentication_classes = []
    permission_classes = []
    
    def get(self, request, *args, **kwargs):
        token = request.query_params.get("token")
        if not token:
            return Response({"detail": "Token parameter is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            invitation = CompanyInvitation.objects.get(token=token, is_accepted=False)
            if invitation.is_cancelled:
                return Response({"detail": "Invalid or already used invitation token"}, status=status.HTTP_404_NOT_FOUND)
            if invitation.is_expired():
                return Response({"detail": "Invitation has expired"}, status=status.HTTP_400_BAD_REQUEST)
            return Response({
                "kind": "company",
                "company_name": invitation.company_name,
                "username": invitation.company_name,
                "email": invitation.email,
                "company_status": invitation.company_status,
            })
        except CompanyInvitation.DoesNotExist:
            pass
        except Exception as e:
            logger.error(f"Error in CompanyRegistrationView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while processing the invitation"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        from users.models import StaffInvitation

        try:
            staff_invite = StaffInvitation.objects.get(token=token, is_accepted=False, is_cancelled=False)
            if staff_invite.is_expired():
                return Response({"detail": "Invitation has expired"}, status=status.HTTP_400_BAD_REQUEST)
            email = (staff_invite.email or "").strip()
            username = email.split("@", 1)[0] if "@" in email else email
            return Response({
                "kind": "staff",
                "role": staff_invite.role,
                "company_name": "",
                "username": username,
                "email": email,
                "company_status": None,
            })
        except StaffInvitation.DoesNotExist:
            return Response({"detail": "Invalid or already used invitation token"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyRegistrationView.get staff: {e}", exc_info=True)
            return Response({"detail": "An error occurred while processing the invitation"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def post(self, request, *args, **kwargs):
        token = request.data.get("token")
        if not token:
            return Response({"detail": "Token is required"}, status=status.HTTP_400_BAD_REQUEST)
        data = request.data.copy()

        from users.models import StaffInvitation
        from users.serializers import StaffRegistrationSerializer

        if StaffInvitation.objects.filter(token=token).exists():
            serializer = StaffRegistrationSerializer(data=data)
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            try:
                serializer.save()
                return Response({"message": "Staff registration successful"}, status=status.HTTP_201_CREATED)
            except Exception as e:
                logger.error(f"Error in staff registration: {e}", exc_info=True)
                return Response({"detail": "An error occurred during registration"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        serializer = CompanyRegistrationSerializer(data=data)
        
        # Validate serializer - this will raise ValidationError if invalid
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            user = serializer.save()
            company = (
                Company.objects.select_related("representative", "fr_resp")
                .filter(representative=user)
                .first()
            )
            if company:
                try:
                    send_auto_company_notification_emails_for_new_company(company)
                except Exception as mail_exc:
                    logger.error(
                        f"Error sending auto company notification emails for company {company.id}: {mail_exc}",
                        exc_info=True,
                    )
            return Response({"message": "Company registration successful"}, status=status.HTTP_201_CREATED)
        except Exception as e:
            logger.error(f"Error in CompanyRegistrationView.post: {e}", exc_info=True)
            return Response({"detail": "An error occurred during registration"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

# FORMS
class FormStage1View(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id)
            # Allow access for company representative or staff/admin
            if company.representative != request.user and not user_has_staff_role(request.user, 'fr', 'lg', 'opiekun'):
                return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_403_FORBIDDEN)
            basic_data = BasicData.objects.filter(company=company).first()
            if not basic_data:
                return Response({
                    'basic_data': None,
                    'address': None,
                })
            address = Address.objects.filter(form=basic_data).first()
            return Response({
                'basic_data': BasicDataSerializer(basic_data).data,
                'address': AddressSerializer(address).data if address else None,
            })
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage1View.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving stage 1 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    def post(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage1View.post: {e}", exc_info=True)
            return Response({"detail": "An error occurred while creating stage 1 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        form, _ = Form.objects.get_or_create(company=company)
        is_draft = parse_is_draft(request)
        data = request.data.copy()
        if hasattr(data, '_mutable'):
            data._mutable = True
        data.pop('draft', None)
        if 'basic_data' in data:
            data['basic_data']['company'] = company.id
        serializer = Stage1Serializer(
            data=data,
            partial=is_draft,
            context={'draft': is_draft, 'company': company},
        )
        if serializer.is_valid():
            serializer.save()
            apply_stage_write_side_effects(
                company, form, 1, is_draft=is_draft, is_create=True
            )
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    def patch(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            form = Form.objects.get(company=company)
            basic_data = BasicData.objects.get(company=company)
            address = Address.objects.filter(form=basic_data).first()
            
            # Check feedback status (completion flag is reset only after a successful save below)
            latest_feedback = get_latest_feedback(company, 1)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except BasicData.DoesNotExist:
            return Response({"detail": "Basic data not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage1View.patch: {e}", exc_info=True)
            return Response({"detail": "An error occurred while updating stage 1 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        is_draft = parse_is_draft(request)
        blocked = draft_blocked_response(latest_feedback) if is_draft else None
        if blocked:
            return blocked
        
        # Remove company field from request data for PATCH (it's a OneToOneField and shouldn't change)
        data = request.data.copy()
        if hasattr(data, '_mutable'):
            data._mutable = True
        data.pop('draft', None)
        if 'basic_data' in data and 'company' in data['basic_data']:
            del data['basic_data']['company']
        
        serializer = Stage1Serializer(
            {'basic_data': basic_data, 'address': address},
            data=data,
            partial=True,
            context={'draft': is_draft, 'company': company},
        )
        if serializer.is_valid():
            serializer.save()
            apply_stage_write_side_effects(
                company, form, 1, is_draft=is_draft, latest_feedback=latest_feedback
            )
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class EquipmentItemsView(APIView):
    """
    Get all active equipment items with prices.
    Public endpoint for fetching equipment catalog.
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        try:
            equipment_items = EquipmentItem.objects.filter(is_active=True).order_by('category', 'name_en')
            serializer = EquipmentItemSerializer(equipment_items, many=True, context={'request': request})
            return Response(serializer.data, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error in EquipmentItemsView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving equipment items"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class FormStage2View(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id)
            # Allow access for company representative or FR
            if company.representative != request.user and not user_has_staff_role(request.user, 'fr'):
                return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_403_FORBIDDEN)
            stand = StandDetails.objects.filter(company=company).first()
            if not stand:
                return Response({
                    'stand_details': None,
                    'equipment_selections': [],
                })
            equipment_selections = EquipmentSelection.objects.filter(stand_details=stand)
            # Debug logging
            logger.info(f"GET stage 2: Company {company_id}, Stand ID: {stand.id}, Equipment selections count: {equipment_selections.count()}")
            serialized_selections = EquipmentSelectionSerializer(equipment_selections, many=True, context={'request': request}).data
            logger.info(f"Serialized equipment selections: {serialized_selections}")
            return Response({
                'stand_details': StandDetailsSerializer(stand).data,
                'equipment_selections': serialized_selections,
            })
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage2View.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving stage 2 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def post(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            form = Form.objects.get(company=company)
            gate = check_previous_stages_submitted(company, 2)
            if gate:
                return gate
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage2View.post: {e}", exc_info=True)
            return Response({"detail": "An error occurred while creating stage 2 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        is_draft = parse_is_draft(request)
        
        # DRF's MultiPartParser may or may not parse bracket notation
        # Check all keys to see what we're dealing with
        logger.info(f"request.data type: {type(request.data)}")
        all_keys = list(request.data.keys()) if hasattr(request.data, 'keys') else []
        logger.info(f"All request.data keys: {all_keys}")
        
        # Debug: log all items to see the actual structure
        if hasattr(request.data, 'items'):
            logger.info("All request.data items:")
            for k, v in request.data.items():
                logger.info(f"  {k}: {v} (type: {type(v)})")
        
        # DRF's MultiPartParser doesn't automatically parse bracket notation
        # We need to parse all keys manually
        stand_details_dict = {}
        
        # Parse all keys that start with 'stand_details['
        bracket_keys = [k for k in all_keys if k.startswith('stand_details[')]
        logger.info(f"Found bracket notation keys: {bracket_keys}")
        
        for key in bracket_keys:
            field_name = key.replace('stand_details[', '').replace(']', '')
            # Skip file fields - they should come from request.FILES, not request.data
            if field_name in ['logo_sign_file', 'fire_cert', 'stand_visualization']:
                continue
            value = request.data.get(key)
            # Handle QueryDict - get first value if it's a list
            if isinstance(value, list) and len(value) > 0:
                value = value[0]
            stand_details_dict[field_name] = value
            logger.info(f"Parsed: stand_details[{field_name}] = {value}")
        
        # If no bracket keys found, try accessing 'stand_details' directly (DRF might have parsed it)
        if not bracket_keys and 'stand_details' in request.data:
            stand_details_raw = request.data['stand_details']
            logger.info(f"Found 'stand_details' key (no bracket keys), type: {type(stand_details_raw)}")
            logger.info(f"Content: {stand_details_raw}")
            logger.info(f"Has 'keys' method: {hasattr(stand_details_raw, 'keys')}")
            if hasattr(stand_details_raw, 'keys'):
                logger.info(f"Keys in stand_details_raw: {list(stand_details_raw.keys())}")
            
            if isinstance(stand_details_raw, dict):
                # Extract dict but skip file fields (they come from request.FILES)
                stand_details_dict = {k: v for k, v in stand_details_raw.items() if k not in ['logo_sign_file', 'fire_cert', 'stand_visualization']}
                logger.info(f"Extracted as dict: {stand_details_dict}")
            elif hasattr(stand_details_raw, 'dict'):
                # Extract dict but skip file fields
                raw_dict = stand_details_raw.dict()
                stand_details_dict = {k: v for k, v in raw_dict.items() if k not in ['logo_sign_file', 'fire_cert', 'stand_visualization']}
                logger.info(f"Extracted via .dict(): {stand_details_dict}")
            elif hasattr(stand_details_raw, 'keys'):
                for k in stand_details_raw.keys():
                    v = stand_details_raw.get(k)
                    if isinstance(v, list) and len(v) > 0:
                        v = v[0]
                    stand_details_dict[k] = v
                logger.info(f"Extracted via iteration: {stand_details_dict}")
        
        # Debug: log what we have so far
        logger.info(f"stand_details_dict after parsing: {stand_details_dict}")
        
        # Merge files from request.FILES into stand_details
        logger.info(f"request.FILES keys: {list(request.FILES.keys())}")
        for key, file in request.FILES.items():
            logger.info(f"Processing file key: {key}, file name: {file.name if hasattr(file, 'name') else 'N/A'}")
            if key.startswith('stand_details['):
                field_name = key.replace('stand_details[', '').replace(']', '')
                stand_details_dict[field_name] = file
                logger.info(f"Parsed file stand_details[{field_name}] = {file.name if hasattr(file, 'name') else file}")
            else:
                # Also check if it's a direct file field name
                if key in ['logo_sign_file', 'fire_cert', 'stand_visualization']:
                    stand_details_dict[key] = file
                    logger.info(f"Parsed direct file field {key} = {file.name if hasattr(file, 'name') else file}")
        
        # Ensure all files from request.FILES are properly in stand_details_dict
        # Double-check to make sure files weren't missed
        for key, file_obj in request.FILES.items():
            if key.startswith('stand_details['):
                field_name = key.replace('stand_details[', '').replace(']', '')
                if field_name in ['logo_sign_file', 'fire_cert', 'stand_visualization']:
                    stand_details_dict[field_name] = file_obj
                    logger.info(f"Ensured file {field_name} is in stand_details_dict: {file_obj.name if hasattr(file_obj, 'name') else 'file object'}")
            elif key in ['logo_sign_file', 'fire_cert', 'stand_visualization']:
                stand_details_dict[key] = file_obj
                logger.info(f"Ensured file {key} is in stand_details_dict: {file_obj.name if hasattr(file_obj, 'name') else 'file object'}")
        
        # Add company to stand_details
        stand_details_dict['company'] = company.id
        
        # Parse equipment_selections - parse bracket notation from FormData
        equipment_selections_list = []
        # Always parse bracket notation manually since FormData uses bracket notation
        import re
        bracket_keys_found = False
        for key in request.data.keys():
            if key.startswith('equipment_selections['):
                bracket_keys_found = True
                match = re.match(r'equipment_selections\[(\d+)\]\[(\w+)\]', key)
                if match:
                    index = int(match.group(1))
                    field = match.group(2)
                    value = request.data.get(key)
                    if isinstance(value, list) and len(value) > 0:
                        value = value[0]
                    # Convert to integer for equipment_item and quantity fields
                    if field in ['equipment_item', 'quantity']:
                        try:
                            value = int(value)
                        except (ValueError, TypeError):
                            logger.error(f"Failed to convert {field} to int: {value}")
                            continue
                    while len(equipment_selections_list) <= index:
                        equipment_selections_list.append({})
                    equipment_selections_list[index][field] = value
        
        # Fallback: if no bracket keys found, check if DRF parsed it as a list
        if not bracket_keys_found and 'equipment_selections' in request.data:
            equipment_selections_raw = request.data['equipment_selections']
            logger.info(f"Fallback: request.data['equipment_selections'] type: {type(equipment_selections_raw)}")
            if isinstance(equipment_selections_raw, list):
                # Ensure values are integers
                for item in equipment_selections_raw:
                    processed_item = {}
                    for key, value in item.items():
                        if key in ['equipment_item', 'quantity']:
                            try:
                                processed_item[key] = int(value)
                            except (ValueError, TypeError):
                                logger.error(f"Failed to convert {key} to int: {value}")
                        else:
                            processed_item[key] = value
                    equipment_selections_list.append(processed_item)
        
        logger.info(f"Parsed equipment_selections_list (count: {len(equipment_selections_list)}): {equipment_selections_list}")
        
        # Build data structure
        data = {
            'stand_details': stand_details_dict,
        }
        if equipment_selections_list:
            data['equipment_selections'] = equipment_selections_list
        
        logger.info(f"Final stand_details_dict: {stand_details_dict}")
        logger.info(f"Final equipment_selections_list: {equipment_selections_list}")
        logger.info(f"Parsed FormData for stage 2: {data}")
        
        # Validate that stand_type is present
        if not is_draft and ('stand_type' not in stand_details_dict or not stand_details_dict.get('stand_type')):
            logger.error(f"Missing stand_type in stand_details_dict: {stand_details_dict}")
            logger.error(f"All request.data keys: {list(request.data.keys())}")
            return Response({
                "detail": "Stand type is required. Please select 'Provided Stand' or 'Self Construction'."
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Validate conditional requirements
        stand_details_data = data.get('stand_details', {})
        stand_type = stand_details_data.get('stand_type')
        
        # Note: This is a POST request (creating new), so is_update is False
        is_update = False
        
        # Validate conditional requirements - files should already be in stand_details_dict
        # fire_cert is optional at submit (deadline enforced by scheduler)
        if stand_type == 'self_construction':
            # Still pick up fire_cert from FILES if provided (optional upload)
            if not stand_details_dict.get('fire_cert'):
                for key in request.FILES.keys():
                    if 'fire_cert' in key:
                        stand_details_dict['fire_cert'] = request.FILES[key]
                        break

            has_visualization = False
            viz_in_dict = stand_details_dict.get('stand_visualization')
            if viz_in_dict and (hasattr(viz_in_dict, 'read') or hasattr(viz_in_dict, 'name')):
                has_visualization = True
            if not has_visualization:
                for key in request.FILES.keys():
                    if 'stand_visualization' in key:
                        has_visualization = True
                        stand_details_dict['stand_visualization'] = request.FILES[key]
                        break
            if not is_draft and not is_update and not has_visualization:
                return Response({
                    "detail": "Stand visualization file is required for self construction"
                }, status=status.HTTP_400_BAD_REQUEST)
        elif stand_type == 'provided_stand':
            if not is_draft and not stand_details_data.get('name_sign_text'):
                return Response({
                    "detail": "Name sign text is required for our stand"
                }, status=status.HTTP_400_BAD_REQUEST)

            # Optional logo_sign_file — copy from request.FILES if uploaded outside stand_details_dict
            logo_in_dict = stand_details_dict.get('logo_sign_file')
            if not (logo_in_dict and (hasattr(logo_in_dict, 'read') or hasattr(logo_in_dict, 'name'))):
                for key in request.FILES.keys():
                    if 'logo_sign_file' in key:
                        stand_details_dict['logo_sign_file'] = request.FILES[key]
                        break
        
        # Update data structure with stand_details_dict (files should now be included)
        data['stand_details'] = stand_details_dict
        if equipment_selections_list:
            data['equipment_selections'] = equipment_selections_list
        
        logger.info(f"Data before serializer: stand_details keys={list(stand_details_dict.keys())}")
        logger.info(f"File objects: logo={type(stand_details_dict.get('logo_sign_file'))}, fire_cert={type(stand_details_dict.get('fire_cert'))}")
        logger.info(f"Has logo file: {bool(stand_details_dict.get('logo_sign_file'))}, Has fire_cert: {bool(stand_details_dict.get('fire_cert'))}")
        if 'company' not in stand_details_dict:
            stand_details_dict['company'] = company.id
            data['stand_details'] = stand_details_dict
        serializer = Stage2Serializer(
            data=data,
            partial=is_draft,
            context={'draft': is_draft, 'company': company, 'request': request},
        )
        if serializer.is_valid():
            result = serializer.save()
            apply_stage_write_side_effects(
                company, form, 2, is_draft=is_draft, is_create=True
            )
            
            # Return serialized response
            response_data = {
                'stand_details': StandDetailsSerializer(result['stand_details']).data,
                'equipment_selections': EquipmentSelectionSerializer(result['equipment_selections'], many=True, context={'request': request}).data,
            }
            return Response(response_data, status=status.HTTP_201_CREATED)
        logger.error(f"Serializer errors: {serializer.errors}")
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    def patch(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            form = Form.objects.get(company=company)
            stand = StandDetails.objects.get(company=company)
            equipment_selections = list(EquipmentSelection.objects.filter(stand_details=stand))
            
            # Check feedback status (completion flag is reset only after a successful save below)
            latest_feedback = get_latest_feedback(company, 2)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except StandDetails.DoesNotExist:
            return Response({"detail": "Stand details not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage2View.patch: {e}", exc_info=True)
            return Response({"detail": "An error occurred while updating stage 2 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        is_draft = parse_is_draft(request)
        blocked = draft_blocked_response(latest_feedback) if is_draft else None
        if blocked:
            return blocked
        
        # Parse FormData for PATCH (same as POST)
        # DRF's MultiPartParser may or may not parse bracket notation
        all_keys = list(request.data.keys()) if hasattr(request.data, 'keys') else []
        stand_details_dict = {}
        
        # Parse bracket notation keys
        bracket_keys = [k for k in all_keys if k.startswith('stand_details[')]
        for key in bracket_keys:
            field_name = key.replace('stand_details[', '').replace(']', '')
            value = request.data.get(key)
            if isinstance(value, list) and len(value) > 0:
                value = value[0]
            stand_details_dict[field_name] = value
        
        # If no bracket keys, try direct access
        if not bracket_keys and 'stand_details' in request.data:
            stand_details_raw = request.data['stand_details']
            if isinstance(stand_details_raw, dict):
                stand_details_dict = dict(stand_details_raw)
            elif hasattr(stand_details_raw, 'dict'):
                stand_details_dict = stand_details_raw.dict()
            elif hasattr(stand_details_raw, 'keys'):
                for k in stand_details_raw.keys():
                    v = stand_details_raw.get(k)
                    if isinstance(v, list) and len(v) > 0:
                        v = v[0]
                    stand_details_dict[k] = v
        
        # Merge files from request.FILES
        for key, file in request.FILES.items():
            if key.startswith('stand_details['):
                field_name = key.replace('stand_details[', '').replace(']', '')
                stand_details_dict[field_name] = file
            elif key in ['logo_sign_file', 'fire_cert', 'stand_visualization']:
                stand_details_dict[key] = file
        
        # Parse equipment_selections - parse bracket notation from FormData
        equipment_selections_list = []
        import re
        for key in request.data.keys():
            if key.startswith('equipment_selections['):
                match = re.match(r'equipment_selections\[(\d+)\]\[(\w+)\]', key)
                if match:
                    index = int(match.group(1))
                    field = match.group(2)
                    value = request.data.get(key)
                    if isinstance(value, list) and len(value) > 0:
                        value = value[0]
                    # Convert to integer for equipment_item and quantity fields
                    if field in ['equipment_item', 'quantity']:
                        try:
                            value = int(value)
                        except (ValueError, TypeError):
                            logger.error(f"Failed to convert {field} to int: {value}")
                            continue
                    while len(equipment_selections_list) <= index:
                        equipment_selections_list.append({})
                    equipment_selections_list[index][field] = value
        
        # Build data structure
        data = {
            'stand_details': stand_details_dict,
        }
        if equipment_selections_list:
            data['equipment_selections'] = equipment_selections_list
        
        # Remove company field (it's a OneToOneField and shouldn't change)
        if 'company' in stand_details_dict:
            del stand_details_dict['company']
        
        # Validate conditional requirements for updates (skipped for drafts)
        stand_details_data = data.get('stand_details', {})
        stand_type = stand_details_data.get('stand_type') or stand.stand_type
        
        if not is_draft and stand_type == 'self_construction':
            # fire_cert is optional at submit (deadline enforced by scheduler)
            has_visualization = (
                stand_details_data.get('stand_visualization') is not None
                or bool(stand.stand_visualization)
            )
            if not has_visualization:
                has_visualization = any(
                    'stand_visualization' in key for key in list(request.FILES.keys())
                )
            if not has_visualization:
                return Response({
                    "detail": "Stand visualization file is required for self construction"
                }, status=status.HTTP_400_BAD_REQUEST)
        elif not is_draft and stand_type == 'provided_stand':
            if not stand_details_data.get('name_sign_text') and not stand.name_sign_text:
                return Response({
                    "detail": "Name sign text is required for our stand"
                }, status=status.HTTP_400_BAD_REQUEST)
        
        instance_data = {
            'stand_details': stand,
            'equipment_selections': equipment_selections
        }
        
        serializer = Stage2Serializer(
            instance_data,
            data=data,
            partial=True,
            context={'draft': is_draft, 'company': company, 'request': request},
        )
        if serializer.is_valid():
            result = serializer.save()
            apply_stage_write_side_effects(
                company, form, 2, is_draft=is_draft, latest_feedback=latest_feedback
            )
            
            # Return serialized response
            response_data = {
                'stand_details': StandDetailsSerializer(result['stand_details']).data,
                'equipment_selections': EquipmentSelectionSerializer(result.get('equipment_selections', equipment_selections), many=True, context={'request': request}).data,
            }
            return Response(response_data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class FormStage3View(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id)
            # Allow access for company representative or FR
            if company.representative != request.user and not user_has_staff_role(request.user, 'fr'):
                return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_403_FORBIDDEN)
            if not company_can_access_stage3(company):
                ensure_basic_workshop_skipped(company)
                return Response({"skipped": True, "workshop": False})
            workshop = Workshop.objects.filter(company=company).prefetch_related('facilitators').first()
            if not workshop:
                return Response({})
            return Response(WorkshopSerializer(workshop).data)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage3View.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving stage 3 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def post(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            if not company_can_access_stage3(company):
                return Response(
                    {"detail": "Stage 3 (workshops) is not available for regular exhibitors."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            form = Form.objects.get(company=company)
            gate = check_previous_stages_submitted(company, 3)
            if gate:
                return gate
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage3View.post: {e}", exc_info=True)
            return Response({"detail": "An error occurred while creating stage 3 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        is_draft = parse_is_draft(request)
        data = request.data.copy()
        if hasattr(data, '_mutable'):
            data._mutable = True
        data.pop('draft', None)
        data['company'] = company.id
        serializer = WorkshopSerializer(
            data=data,
            partial=is_draft,
            context={'draft': is_draft},
        )
        if serializer.is_valid():
            serializer.save()
            apply_stage_write_side_effects(
                company, form, 3, is_draft=is_draft, is_create=True
            )
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    def patch(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            if not company_can_access_stage3(company):
                return Response(
                    {"detail": "Stage 3 (workshops) is not available for regular exhibitors."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            form = Form.objects.get(company=company)
            workshop = Workshop.objects.get(company=company)
            
            # Check feedback status (completion flag is reset only after a successful save below)
            latest_feedback = get_latest_feedback(company, 3)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Workshop.DoesNotExist:
            return Response({"detail": "Workshop data not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage3View.patch: {e}", exc_info=True)
            return Response({"detail": "An error occurred while updating stage 3 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        is_draft = parse_is_draft(request)
        blocked = draft_blocked_response(latest_feedback) if is_draft else None
        if blocked:
            return blocked

        data = request.data.copy()
        if hasattr(data, '_mutable'):
            data._mutable = True
        data.pop('draft', None)
        serializer = WorkshopSerializer(
            workshop, data=data, partial=True, context={'draft': is_draft}
        )
        if serializer.is_valid():
            serializer.save()
            apply_stage_write_side_effects(
                company, form, 3, is_draft=is_draft, latest_feedback=latest_feedback
            )
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class FormStage4View(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id)
            # Allow access for company representative or staff/admin
            if company.representative != request.user and not user_has_staff_role(request.user, 'fr', 'lg', 'opiekun'):
                return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_403_FORBIDDEN)
            jobwalls = Jobwall.objects.filter(company=company)
            description = Description.objects.filter(company=company).first()
            
            return Response({
                'jobwalls': JobwallSerializer(jobwalls, many=True).data,
                'description': DescriptionSerializer(description).data if description else None,
            })
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage4View.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving stage 4 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def post(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            form = Form.objects.get(company=company)
            gate = check_previous_stages_submitted(company, 4)
            if gate:
                return gate
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage4View.post: {e}", exc_info=True)
            return Response({"detail": "An error occurred while creating stage 4 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        try:
            is_draft = parse_is_draft(request)

            # Parse FormData if needed (similar to Stage2View)
            all_keys = list(request.data.keys()) if hasattr(request.data, 'keys') else []

            # Check if we have bracket notation (FormData) or nested dicts (JSON)
            has_bracket_notation = any('[' in str(k) for k in all_keys)

            if has_bracket_notation:
                # Parse FormData with bracket notation
                data = {}

                # Parse jobwalls
                jobwall_keys = [k for k in all_keys if k.startswith('jobwalls[')]
                if jobwall_keys:
                    jobwalls_dict = {}
                    for key in jobwall_keys:
                        # Extract index and field name from jobwalls[0][name]
                        parts = key.replace('jobwalls[', '').replace(']', '').split('[')
                        if len(parts) == 2:
                            index = int(parts[0])
                            field = parts[1]
                            if index not in jobwalls_dict:
                                jobwalls_dict[index] = {}
                            value = request.data[key]
                            # Handle QueryDict - get first value if it's a list
                            if isinstance(value, list) and len(value) > 0:
                                value = value[0]
                            jobwalls_dict[index][field] = value
                    # Convert dict to list sorted by index
                    data['jobwalls'] = [jobwalls_dict[i] for i in sorted(jobwalls_dict.keys())]

                # Parse description
                desc_keys = [k for k in all_keys if k.startswith('description[')]
                desc_dict = {}
                if desc_keys:
                    for key in desc_keys:
                        # Extract field name from description[descr]
                        field = key.replace('description[', '').replace(']', '')
                        value = request.data[key]
                        # Handle QueryDict - get first value if it's a list
                        if isinstance(value, list) and len(value) > 0:
                            value = value[0]
                        desc_dict[field] = value

                # Merge files from request.FILES into description
                for key, file_obj in request.FILES.items():
                    if key.startswith('description['):
                        field = key.replace('description[', '').replace(']', '')
                        desc_dict[field] = file_obj

                if desc_dict:
                    data['description'] = desc_dict
            else:
                # JSON format
                data = request.data.copy()
                # Also merge files from request.FILES if present
                if request.FILES and 'description' in data:
                    for key, file_obj in request.FILES.items():
                        if key == 'description[logo_file]' or key == 'logo_file':
                            if 'description' not in data:
                                data['description'] = {}
                            data['description']['logo_file'] = file_obj

            # Add company ID to each jobwall
            if 'jobwalls' in data and isinstance(data['jobwalls'], list):
                for jobwall_data in data['jobwalls']:
                    jobwall_data['company'] = company.id
            # Don't add company ID to description here - it causes unique constraint validation error
            # The serializer will handle it in create()/update() methods

            logger.info(f"Stage4 POST data keys: {list(data.keys())}")
            if 'description' in data:
                logger.info(f"Stage4 description data: {data['description']}")

            serializer = Stage4Serializer(
                data=data, context={'company': company, 'draft': is_draft, 'request': request}
            )
            if serializer.is_valid():
                result = serializer.save()
                apply_stage_write_side_effects(
                    company, form, 4, is_draft=is_draft, is_create=True
                )

                # Return serialized response
                response_data = {
                    'jobwalls': JobwallSerializer(result['jobwalls'], many=True).data,
                    'description': DescriptionSerializer(result['description']).data if result['description'] else None,
                }
                return Response(response_data, status=status.HTTP_201_CREATED)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except DRFValidationError as e:
            return Response(e.detail, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Error in FormStage4View.post: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while creating stage 4 data"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
    
    def patch(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            form = Form.objects.get(company=company)
            
            # Check feedback status (completion flag is reset only after a successful save below)
            latest_feedback = get_latest_feedback(company, 4)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage4View.patch: {e}", exc_info=True)
            return Response({"detail": "An error occurred while updating stage 4 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        try:
            is_draft = parse_is_draft(request)
            blocked = draft_blocked_response(latest_feedback) if is_draft else None
            if blocked:
                return blocked

            # Get existing data
            jobwalls = list(Jobwall.objects.filter(company=company))
            description = Description.objects.filter(company=company).first()

            instance_data = {
                'jobwalls': jobwalls,
                'description': description
            }

            # Parse FormData if needed (similar to POST)
            all_keys = list(request.data.keys()) if hasattr(request.data, 'keys') else []

            # Check if we have bracket notation (FormData) or nested dicts (JSON)
            has_bracket_notation = any('[' in str(k) for k in all_keys)

            if has_bracket_notation:
                # Parse FormData with bracket notation
                data = {}

                # Parse jobwalls
                jobwall_keys = [k for k in all_keys if k.startswith('jobwalls[')]
                if jobwall_keys:
                    jobwalls_dict = {}
                    for key in jobwall_keys:
                        # Extract index and field name from jobwalls[0][name]
                        parts = key.replace('jobwalls[', '').replace(']', '').split('[')
                        if len(parts) == 2:
                            index = int(parts[0])
                            field = parts[1]
                            if index not in jobwalls_dict:
                                jobwalls_dict[index] = {}
                            value = request.data[key]
                            # Handle QueryDict - get first value if it's a list
                            if isinstance(value, list) and len(value) > 0:
                                value = value[0]
                            jobwalls_dict[index][field] = value
                    # Convert dict to list sorted by index
                    data['jobwalls'] = [jobwalls_dict[i] for i in sorted(jobwalls_dict.keys())]

                # Parse description
                desc_keys = [k for k in all_keys if k.startswith('description[')]
                desc_dict = {}
                if desc_keys:
                    for key in desc_keys:
                        # Extract field name from description[descr]
                        field = key.replace('description[', '').replace(']', '')
                        value = request.data[key]
                        # Handle QueryDict - get first value if it's a list
                        if isinstance(value, list) and len(value) > 0:
                            value = value[0]
                        desc_dict[field] = value

                # Merge files from request.FILES into description
                for key, file_obj in request.FILES.items():
                    if key.startswith('description['):
                        field = key.replace('description[', '').replace(']', '')
                        desc_dict[field] = file_obj

                if desc_dict:
                    data['description'] = desc_dict
            else:
                # JSON format
                data = request.data.copy()
                # Also merge files from request.FILES if present
                if request.FILES and 'description' in data:
                    for key, file_obj in request.FILES.items():
                        if key == 'description[logo_file]' or key == 'logo_file':
                            if 'description' not in data:
                                data['description'] = {}
                            data['description']['logo_file'] = file_obj

            # Add company ID to each jobwall if provided
            if 'jobwalls' in data and isinstance(data['jobwalls'], list):
                for jobwall_data in data['jobwalls']:
                    if isinstance(jobwall_data, dict):
                        jobwall_data['company'] = company.id
            # Don't add company ID to description here - it causes unique constraint validation error
            # The serializer will handle it in create()/update() methods

            serializer = Stage4Serializer(
                instance_data,
                data=data,
                partial=True,
                context={'company': company, 'draft': is_draft, 'request': request},
            )
            if serializer.is_valid():
                result = serializer.save()
                apply_stage_write_side_effects(
                    company, form, 4, is_draft=is_draft, latest_feedback=latest_feedback
                )

                # Return serialized response
                response_data = {
                    'jobwalls': JobwallSerializer(result.get('jobwalls', jobwalls), many=True).data,
                    'description': DescriptionSerializer(result.get('description')).data if result.get('description') else None,
                }
                return Response(response_data, status=status.HTTP_200_OK)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except DRFValidationError as e:
            return Response(e.detail, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Error in FormStage4View.patch: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while updating stage 4 data"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class FormStage5View(APIView):
    permission_classes = [IsAuthenticated]

    def get_objects(self, company):
        """
        Pobiera obiekty dla Stage 5
        """
        final_data = FinalData.objects.filter(company=company).first()
        
        # Get PDI if it exists (Exhibitor is related to PDI, not Form)
        pdi = None
        if final_data:
            try:
                pdi = final_data.pdis
            except PDI.DoesNotExist:
                pdi = None

        return {
            'final_data': final_data,
            'lunches': Lunch.objects.filter(form=final_data) if final_data else [],
            'exhibitors': Exhibitor.objects.filter(form=pdi) if pdi else []
        }

    def get(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id)
            # Allow access for company representative or FR
            if company.representative != request.user and not user_has_staff_role(request.user, 'fr'):
                return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_403_FORBIDDEN)
            form = Form.objects.get(company=company)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage5View.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving stage 5 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        objects = self.get_objects(company)
        if not objects['final_data']:
            return Response({
                'final_data': None,
                'lunches': [],
                'pdi': None,
                'pdi_attendees': [],
                'exhibitors': [],
            })

        # Safely get PDI - OneToOne reverse relation raises DoesNotExist if not present
        try:
            pdi = objects['final_data'].pdis
        except PDI.DoesNotExist:
            pdi = None
        
        pdi_attendees = pdi.pdiattendees.all() if pdi else []

        data = {
            'final_data': FinalDataSerializer(objects['final_data']).data,
            'lunches': LunchSerializer(objects['lunches'], many=True).data,
            'pdi': PDISerializer(pdi).data if pdi else None,
            'pdi_attendees': PDIAttendeeSerializer(pdi_attendees, many=True).data,
            'exhibitors': ExhibitorSerializer(objects['exhibitors'], many=True).data,
        }
        return Response(data)

    def post(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            form = Form.objects.get(company=company)
            gate = check_previous_stages_submitted(company, 5)
            if gate:
                return gate
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage5View.post: {e}", exc_info=True)
            return Response({"detail": "An error occurred while creating stage 5 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        is_draft = parse_is_draft(request)
        data = request.data.copy()
        if hasattr(data, '_mutable'):
            data._mutable = True
        data.pop('draft', None)
        if 'final_data' in data:
            data['final_data']['company'] = company.id
        elif is_draft:
            data['final_data'] = {'company': company.id}

        serializer = Stage5Serializer(
            data=data,
            partial=is_draft,
            context={'company': company, 'draft': is_draft},
        )
        if serializer.is_valid():
            serializer.save()
            apply_stage_write_side_effects(
                company, form, 5, is_draft=is_draft, is_create=True
            )
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id, representative=request.user)
            form = Form.objects.get(company=company)
            
            # Check feedback status (completion flag is reset only after a successful save below)
            latest_feedback = get_latest_feedback(company, 5)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found or you don't have permission"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStage5View.patch: {e}", exc_info=True)
            return Response({"detail": "An error occurred while updating stage 5 data"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        is_draft = parse_is_draft(request)
        blocked = draft_blocked_response(latest_feedback) if is_draft else None
        if blocked:
            return blocked

        objects = self.get_objects(company)
        if not objects['final_data']:
            return Response({"detail": "Use POST to create data first"}, status=status.HTTP_404_NOT_FOUND)

        # Safely get PDI - OneToOne reverse relation raises DoesNotExist if not present
        try:
            pdi = objects['final_data'].pdis
        except PDI.DoesNotExist:
            pdi = None
        
        pdi_attendees = list(pdi.pdiattendees.all()) if pdi else []

        instance_data = {
            'final_data': objects['final_data'],
            'lunches': list(objects['lunches']),
            'pdi': pdi,
            'pdi_attendees': pdi_attendees,
            'exhibitors': list(objects['exhibitors'])
        }

        # Remove company field from request data for PATCH (it's a OneToOneField and shouldn't change)
        data = request.data.copy()
        if hasattr(data, '_mutable'):
            data._mutable = True
        data.pop('draft', None)
        if 'final_data' in data and 'company' in data['final_data']:
            del data['final_data']['company']

        serializer = Stage5Serializer(
            instance_data,
            data=data,
            partial=True,
            context={'company': company, 'draft': is_draft},
        )
        if serializer.is_valid():
            serializer.save()
            apply_stage_write_side_effects(
                company, form, 5, is_draft=is_draft, latest_feedback=latest_feedback
            )
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

# akcpetacja FR + feedback
class FormReviewView(APIView):
    permission_classes = [IsAuthenticated]
    
    def post(self, request, company_id, stage_num):
        try:
            validate_company_id(company_id)
            validate_stage_num(stage_num)
            company = Company.objects.get(id=company_id)
            if company.fr_resp != request.user and not user_has_staff_role(request.user, 'fr'):
                return Response({"detail": "You don't have permission to review this company's forms"}, status=status.HTTP_403_FORBIDDEN)
            form = Form.objects.get(company=company)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)
        except Form.DoesNotExist:
            return Response({"detail": "Form not found for this company"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormReviewView.post: {e}", exc_info=True)
            return Response({"detail": "An error occurred while processing the review"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        if stage_num == 3 and not company_can_access_stage3(company):
            return Response(
                {"detail": "Stage 3 (workshops) is not available for basic exhibitors"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        feedback_status = request.data.get('status', 'pending')
        feedback_comment = request.data.get('comment', '')
        
        # Validate feedback status
        if feedback_status not in ['pending', 'accepted', 'rejected']:
            return Response({"detail": "Invalid feedback status"}, status=status.HTTP_400_BAD_REQUEST)

        previous_feedback = Feedback.objects.filter(
            company=company, form=f'stage_{stage_num}'
        ).first()
        already_accepted = (
            previous_feedback is not None and previous_feedback.status == 'accepted'
        )
        # Re-accepting an already accepted stage must not re-notify the company
        should_notify = (
            feedback_status in ['accepted', 'rejected']
            and company.representative
            and not (feedback_status == 'accepted' and already_accepted)
        )
        
        # Create or update feedback
        feedback = create_or_update_feedback(company, stage_num, feedback_status, feedback_comment)
        
        # Update form completion status
        setattr(form, f'stage_{stage_num}_completed', (feedback_status == 'accepted'))
        form.save()
        
        # Send email + in-system notification if status is accepted or rejected
        if should_notify:
            email_sent = False
            try:
                email_sent = bool(
                    self._send_stage_feedback_email(company, stage_num, feedback_status, feedback_comment)
                )
            except Exception as e:
                # Log the error but don't fail the request
                logger.error(f"Error sending stage feedback email: {e}", exc_info=True)
            try:
                if feedback_status == 'accepted':
                    create_stage_accepted_system_notification(
                        company,
                        stage_num,
                        comment=feedback_comment,
                        created_by=request.user,
                        email_sent=email_sent,
                    )
                else:
                    create_stage_rejected_system_notification(
                        company,
                        stage_num,
                        comment=feedback_comment,
                        created_by=request.user,
                        email_sent=email_sent,
                    )
            except Exception as e:
                logger.error(f"Error creating stage feedback system notification: {e}", exc_info=True)
        
        serializer = FeedbackSerializer(feedback)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    def _send_stage_feedback_email(self, company, stage_num, status, comment):
        """Send email notification when stage is accepted or rejected. Returns True if sent, False if skipped."""
        # Get company representative
        representative = company.representative
        if not representative or not representative.email:
            logger.warning(f"No representative email found for company {company.id}")
            return False
        
        # Get language preference (default to Polish)
        language = getattr(representative, 'language', 'pl') or 'pl'
        if language not in ['en', 'pl']:
            language = 'pl'
        
        # Stage name mapping
        stage_names = {
            1: {'en': 'Stage 1: Basic Data', 'pl': 'Etap 1: Dane podstawowe'},
            2: {'en': 'Stage 2: Equipment', 'pl': 'Etap 2: Wyposażenie'},
            3: {'en': 'Stage 3: Workshops', 'pl': 'Etap 3: Warsztaty'},
            4: {'en': 'Stage 4: Jobwall', 'pl': 'Etap 4: Jobwall'},
            5: {'en': 'Stage 5: Final Data', 'pl': 'Etap 5: Dane końcowe'},
        }
        stage_name = stage_names.get(stage_num, {}).get(language, f'Stage {stage_num}')
        
        # Dashboard link
        dashboard_link = f"{settings.FRONTEND_BASE_URL}/panel/exhibitor"
        
        # Use backend URL for static files (logo is hosted on backend)
        logo_url = f"{settings.BACKEND_BASE_URL}{settings.STATIC_URL}images/ITP_LOGO_horizontal_black.png"
        
        # Select template based on status and language
        if status == 'accepted':
            template_name = f"emails/stage_accepted_{language}.html"
            if language == 'en':
                subject = f"Stage {stage_num} Accepted - ITP System"
            else:
                subject = f"Etap {stage_num} zaakceptowany - ITP System"
        else:  # rejected
            template_name = f"emails/stage_rejected_{language}.html"
            if language == 'en':
                subject = f"Stage {stage_num} Requires Corrections - ITP System"
            else:
                subject = f"Etap {stage_num} wymaga poprawek - ITP System"
        
        # Get staff contact email (fr_resp) or default
        staff_email = None
        if company.fr_resp and company.fr_resp.email:
            staff_email = company.fr_resp.email
        default_email = Settings.get_settings().get_general_contact_email()
        
        # Build contact text for plain messages
        if staff_email:
            contact_text_en = f" your account manager at {staff_email}"
            contact_text_pl = f" z Państwa opiekunem pod adresem {staff_email}"
        else:
            contact_text_en = f" us at {default_email}"
            contact_text_pl = f" z nami pod adresem {default_email}"
        
        # Plain text message
        if status == 'accepted':
            if language == 'en':
                plain_message = f"""{stage_name} for {company.name} has been accepted by our staff.

{f'Staff Comment: {comment}' if comment else ''}

You can continue with the next stage of your application or check your progress in the panel: {dashboard_link}

If you have any questions, please contact{contact_text_en}."""
            else:
                plain_message = f"""{stage_name} dla firmy {company.name} został zaakceptowany przez nasz zespół.

{f'Komentarz zespołu: {comment}' if comment else ''}

Mogą Państwo przejść do kolejnego etapu zgłoszenia lub sprawdzić postęp w panelu: {dashboard_link}

W razie pytań prosimy o kontakt{contact_text_pl}."""
        else:  # rejected
            if language == 'en':
                plain_message = f"""{stage_name} for {company.name} requires corrections before it can be accepted.

{f'Staff Feedback: {comment}' if comment else 'Please review your submission and make the necessary corrections.'}

Please review the feedback and make the necessary corrections. Once updated, you can resubmit it for review: {dashboard_link}

If you have any questions, please contact{contact_text_en}."""
            else:
                plain_message = f"""{stage_name} dla firmy {company.name} wymaga poprawek przed akceptacją.

{f'Uwagi zespołu: {comment}' if comment else 'Prosimy o przejrzenie zgłoszenia i wprowadzenie niezbędnych poprawek.'}

Prosimy o przejrzenie uwag i wprowadzenie niezbędnych poprawek. Po aktualizacji mogą Państwo ponownie przesłać zgłoszenie do weryfikacji: {dashboard_link}

W razie pytań prosimy o kontakt{contact_text_pl}."""
        
        # Render HTML template
        html_content = render_to_string(template_name, {
            'company_name': company.name,
            'stage_name': stage_name,
            'comment': comment,
            'dashboard_link': dashboard_link,
            'logo_url': logo_url,
            'staff_email': staff_email,
            'default_email': default_email,
        })
        
        # Send email with HTML and plain text alternatives
        email_message = EmailMultiAlternatives(
            subject=subject,
            body=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[representative.email],
        )
        email_message.attach_alternative(html_content, "text/html")
        email_message.send(fail_silently=False)
        return True

# wszystkie feedbacki
class CompanyFeedbackListView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id)
            if company.representative != request.user and company.fr_resp != request.user:
                return Response({"detail": "You don't have permission to view feedbacks for this company"}, status=status.HTTP_403_FORBIDDEN)
            feedbacks = Feedback.objects.filter(company=company).order_by('-id')
            return Response(FeedbackSerializer(feedbacks, many=True).data)
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in CompanyFeedbackListView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving feedbacks"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class FormStatusView(APIView):
    """
    Get form status for a company - returns completion flags and latest feedback per stage.
    Used by exhibitor panel to display stage overview.
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id)
            # Allow access for company representative, FR responsible, or staff/admin
            if (
                company.representative != request.user
                and company.fr_resp != request.user
                and not user_has_staff_role(request.user, 'fr')
            ):
                return Response({"detail": "You don't have permission to view this company's form status"}, status=status.HTTP_403_FORBIDDEN)
            
            # Get or create the Form object
            form, _ = Form.objects.get_or_create(company=company)

            stage3_available = company_can_access_stage3(company)
            if not stage3_available:
                ensure_basic_workshop_skipped(company)
            
            # Get all feedbacks for this company, grouped by stage
            from companies.fire_cert_deadline import public_feedback_comment

            feedbacks = Feedback.objects.filter(company=company).order_by('-id')
            
            # Get latest feedback per stage
            stage_feedbacks = {}
            for i in range(1, 6):
                stage_key = f'stage_{i}'
                stage_feedback = feedbacks.filter(form=stage_key).first()
                if stage_feedback:
                    stage_feedbacks[stage_key] = {
                        'status': stage_feedback.status,
                        'comment': public_feedback_comment(stage_feedback.comment),
                    }
            
            # Check if stage data exists
            stage_data_exists = {
                'stage_1': BasicData.objects.filter(company=company).exists(),
                'stage_2': StandDetails.objects.filter(company=company).exists(),
                # For basic exhibitors Stage 3 is skipped; treat as "resolved" so Stage 4 unlocks
                'stage_3': (
                    True
                    if not stage3_available
                    else Workshop.objects.filter(company=company).exists()
                ),
                'stage_4': Jobwall.objects.filter(company=company).exists() or Description.objects.filter(company=company).exists(),
                'stage_5': FinalData.objects.filter(company=company).exists(),
            }
            
            # Get completion timestamps for completed stages
            # Use Form's updated_at as proxy for completion time
            # A stage is considered completed if it has feedback with status pending, accepted, or rejected
            completion_timestamps = {}
            for i in range(1, 6):
                stage_key = f'stage_{i}'
                stage_feedback = feedbacks.filter(form=stage_key).first()
                # Stage is completed if it has feedback (status: pending, accepted, or rejected)
                if stage_feedback:
                    # Use Form's updated_at as completion timestamp
                    # Convert to ISO format string
                    completion_timestamps[stage_key] = form.updated_at.isoformat() if form.updated_at else None
            
            return Response({
                'form': {
                    'id': form.id,
                    'current_stage': form.current_stage,
                    'stage_1_completed': form.stage_1_completed,
                    'stage_2_completed': form.stage_2_completed,
                    'stage_3_completed': form.stage_3_completed,
                    'stage_4_completed': form.stage_4_completed,
                    'stage_5_completed': form.stage_5_completed,
                },
                'feedbacks': stage_feedbacks,
                'data_exists': stage_data_exists,
                'completion_timestamps': completion_timestamps,
                'stage_3_available': stage3_available,
                'company_status': company.status,
            })
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in FormStatusView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving form status"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def _resolve_company_for_pricing_request(request):
    """Resolve optional ?company_id= (verified for access) or logged-in company."""
    company_id = request.query_params.get('company_id')
    if company_id:
        try:
            cid = int(company_id)
        except (TypeError, ValueError):
            return None
        company = Company.objects.filter(id=cid).first()
        if not company:
            return None
        if (
            company.representative_id == request.user.id
            or request.user.is_staff
            or user_has_staff_role(request.user, 'fr', 'opiekun', 'lg', 'tr')
        ):
            return company
        return None
    if getattr(request.user, 'type', None) == 'company':
        return Company.objects.filter(representative=request.user).first()
    return None


class CompanyCostSummaryView(APIView):
    """
    Itemized netto cost breakdown (package/stand, equipment, jobwall, lunches) for a company.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, company_id):
        try:
            company = (
                Company.objects.select_related('stand_details', 'finaldata')
                .prefetch_related(
                    'stand_all',
                    'stand_details__equipment_selections__equipment_item',
                    'jobwalls',
                    'finaldata__lunches',
                )
                .get(id=company_id)
            )
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)

        if (
            company.representative_id != request.user.id
            and not request.user.is_staff
            and not user_has_staff_role(request.user, 'fr', 'opiekun', 'lg', 'tr')
        ):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        return Response(serialize_company_cost_summary(company), status=status.HTTP_200_OK)


class JobwallPriceView(APIView):
    """
    Get the current jobwall price, package free quotas, and pack prices from system settings.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            settings_obj = Settings.get_settings()
            company = _resolve_company_for_pricing_request(request)
            free_count = (
                get_free_jobwall_count(company, settings_obj)
                if company
                else int(settings_obj.jobwall_free_basic_early)
            )
            return Response({
                'jobwall_price': str(settings_obj.jobwall_price),
                'jobwall_free_count': free_count,
                'jobwall_pack_2_price': str(settings_obj.jobwall_pack_2_price),
                'jobwall_pack_3_price': str(settings_obj.jobwall_pack_3_price),
                'jobwall_max_extra_offers': int(settings_obj.jobwall_max_extra_offers),
                'jobwall_early_deadline': (
                    settings_obj.jobwall_early_deadline.isoformat()
                    if settings_obj.jobwall_early_deadline
                    else None
                ),
                'jobwall_free_basic_early': int(settings_obj.jobwall_free_basic_early),
                'jobwall_free_basic_late': int(settings_obj.jobwall_free_basic_late),
                'jobwall_free_partner': int(settings_obj.jobwall_free_partner),
                'jobwall_free_main': int(settings_obj.jobwall_free_main),
            }, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error in JobwallPriceView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving jobwall price"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class EditionNumberView(APIView):
    """
    Public edition number for app name / browser title (no auth).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        try:
            settings = Settings.get_settings()
            return Response({
                'edition_number': settings.edition_number,
                'day1_date': settings.day1_date.strftime('%d.%m.%Y') if settings.day1_date else None,
                'day2_date': settings.day2_date.strftime('%d.%m.%Y') if settings.day2_date else None,
                'early_bird_discount_percent': int(settings.early_bird_discount_percent),
                'early_bird_discount_deadline': (
                    settings.early_bird_discount_deadline.strftime('%d.%m.%Y')
                    if settings.early_bird_discount_deadline
                    else None
                ),
                'early_bird_discount_default': bool(
                    settings.early_bird_discount_percent > 0
                    and settings.early_bird_discount_deadline
                    and timezone.localdate() <= settings.early_bird_discount_deadline
                ),
            }, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error in EditionNumberView.get: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while retrieving edition number"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class TermsPdfView(APIView):
    """
    Get the current terms PDF URL from system settings (Stage 1 dialog).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            system_settings = Settings.get_settings()
            terms_pdf_url = None
            if system_settings.terms_pdf:
                terms_pdf_url = request.build_absolute_uri(system_settings.terms_pdf.url)
            return Response({
                'terms_pdf_url': terms_pdf_url,
            }, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error in TermsPdfView.get: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while retrieving terms PDF"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class CarpetCatalogView(APIView):
    """
    Get the current carpet catalog image URL from system settings (Stage 2 dialog).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            system_settings = Settings.get_settings()
            carpet_catalog_image_url = None
            if system_settings.carpet_catalog_image:
                carpet_catalog_image_url = request.build_absolute_uri(
                    system_settings.carpet_catalog_image.url
                )
            return Response(
                {'carpet_catalog_image_url': carpet_catalog_image_url},
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.error(f"Error in CarpetCatalogView.get: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while retrieving carpet catalog"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class LunchPriceView(APIView):
    """
    Get the current lunch price from system settings.
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        try:
            from companies.fire_cert_deadline import (
                fire_cert_auto_reject_start,
                fire_cert_upload_deadline,
                format_deadline_pl,
            )

            settings = Settings.get_settings()
            day_opt = dict(settings.get_day_opt())
            fire_cert_deadline = None
            fire_cert_auto_reject_date = None
            if settings.day1_date:
                fire_cert_deadline = format_deadline_pl(
                    fire_cert_upload_deadline(settings.day1_date)
                )
                fire_cert_auto_reject_date = format_deadline_pl(
                    fire_cert_auto_reject_start(settings.day1_date)
                )
            company = _resolve_company_for_pricing_request(request)
            lunches_free_per_day = (
                get_free_lunches_per_day(company, settings)
                if company
                else int(settings.lunches_free_basic)
            )
            return Response({
                'lunch_price': str(settings.lunch_price),
                'lunches_free_per_day': lunches_free_per_day,
                'lunches_free_basic': int(settings.lunches_free_basic),
                'lunches_free_partner': int(settings.lunches_free_partner),
                'lunches_free_main': int(settings.lunches_free_main),
                'day1': day_opt.get('day1', '09.03.2027'),
                'day2': day_opt.get('day2', '10.03.2027'),
                'fire_cert_deadline': fire_cert_deadline,
                'fire_cert_auto_reject_date': fire_cert_auto_reject_date,
            }, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error in LunchPriceView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving lunch price"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class StageDeadlinesView(APIView):
    """
    Get the global deadlines for all form stages from system settings.
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        try:
            settings = Settings.get_settings()
            # Convert datetime fields to ISO format strings, or None if not set
            return Response({
                'stage_1_deadline': settings.stage_1_deadline.isoformat() if settings.stage_1_deadline else None,
                'stage_2_deadline': settings.stage_2_deadline.isoformat() if settings.stage_2_deadline else None,
                'stage_3_deadline': settings.stage_3_deadline.isoformat() if settings.stage_3_deadline else None,
                'stage_4_deadline': settings.stage_4_deadline.isoformat() if settings.stage_4_deadline else None,
                'stage_5_deadline': settings.stage_5_deadline.isoformat() if settings.stage_5_deadline else None,
            }, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error in StageDeadlinesView.get: {e}", exc_info=True)
            return Response({"detail": "An error occurred while retrieving stage deadlines"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class InvitationReminderSettingsView(APIView):
    """Current automatic invitation expiry reminder configuration from Settings."""
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def get(self, request):
        try:
            settings_obj = Settings.get_settings()
            reminder_days = settings_obj.get_invitation_reminder_days()
            return Response(
                {
                    "invitation_validity_days": settings_obj.invitation_validity_days,
                    "invitation_reminder_days": reminder_days,
                    "invitation_reminders_enabled": bool(reminder_days),
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.error(f"Error in InvitationReminderSettingsView.get: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while retrieving invitation reminder settings"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


_LEGAL_SUFFIX_RE = re.compile(
    r'(?:,?\s*(?:'
    r'spółka\s+z\s+ograniczoną\s+odpowiedzialnością|'
    r'spolka\s+z\s+ograniczona\s+odpowiedzialnoscia|'
    r'spółka\s+z\s*o\.?\s*o\.?|'
    r'spolka\s+z\s*o\.?\s*o\.?|'
    r'sp\.?\s*z\s*o\.?\s*o\.?|'
    r'spółka\s+akcyjna|'
    r'spolka\s+akcyjna|'
    r's\.?\s*a\.?'
    r'))\s*$',
    re.IGNORECASE,
)


def _truncate_slug(slug: str, max_len: int = 20) -> str:
    slug = slug.strip('._-')
    if len(slug) <= max_len:
        return slug
    head = slug[:max_len]
    last_sep = head.rfind('_')
    if last_sep >= 8:
        head = head[:last_sep]
    return head.strip('._-')


def _build_order_summary_filename(company: Company, language: str) -> tuple[str, str]:
    """Return compact (ascii_filename, utf8_filename) including the company name."""
    raw_name = (getattr(company, 'name', '') or '').strip()
    stripped_name = _LEGAL_SUFFIX_RE.sub('', raw_name).strip() or raw_name

    utf8_slug = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', stripped_name)
    utf8_slug = re.sub(r'\s+', '_', utf8_slug)
    utf8_slug = _truncate_slug(utf8_slug, max_len=20)
    if not utf8_slug:
        utf8_slug = f'company_{company.id}' if language == 'en' else f'firma_{company.id}'

    ascii_base = utf8_slug.replace('ł', 'l').replace('Ł', 'L')
    ascii_norm = unicodedata.normalize('NFKD', ascii_base).encode('ascii', 'ignore').decode('ascii')
    ascii_slug = re.sub(r'[^A-Za-z0-9._-]+', '_', ascii_norm)
    ascii_slug = re.sub(r'_+', '_', ascii_slug)
    ascii_slug = _truncate_slug(ascii_slug, max_len=20)
    if not ascii_slug:
        ascii_slug = f'company_{company.id}' if language == 'en' else f'firma_{company.id}'

    prefix = 'summary_' if language == 'en' else 'podsumowanie_'
    return f'{prefix}{ascii_slug}.pdf', f'{prefix}{utf8_slug}.pdf'


class OrderSummaryPDFView(APIView):
    """
    Generate and download order summary PDF for a company.
    Only available when all stages are completed and accepted by staff.
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request, company_id):
        try:
            validate_company_id(company_id)
            company = Company.objects.get(id=company_id)
            
            # Company representative or FR (order summary is part of the FR panel).
            if company.representative != request.user and not user_has_staff_role(request.user, 'fr'):
                return Response(
                    {"detail": "You don't have permission to access this order summary"},
                    status=status.HTTP_403_FORBIDDEN
                )
            
            # Get form to check completion status
            try:
                form = Form.objects.get(company=company)
            except Form.DoesNotExist:
                return Response(
                    {"detail": "Form not found for this company"},
                    status=status.HTTP_404_NOT_FOUND
                )
            
            # Basic exhibitors skip Stage 3 (workshops); partners/main require all 5 stages.
            required_stages = (
                [1, 2, 3, 4, 5]
                if company_can_access_stage3(company)
                else [1, 2, 4, 5]
            )
            all_stages_completed = all(
                getattr(form, f'stage_{stage_num}_completed')
                for stage_num in required_stages
            )
            
            if not all_stages_completed:
                return Response(
                    {"detail": "Not all stages are completed. Please complete all stages before downloading the order summary."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Check that all required stages have accepted feedback
            for stage_num in required_stages:
                stage_feedback = get_latest_feedback(company, stage_num)
                if not stage_feedback or stage_feedback.status != 'accepted':
                    return Response(
                        {"detail": f"Stage {stage_num} has not been accepted by staff yet. All stages must be accepted before downloading the order summary."},
                        status=status.HTTP_400_BAD_REQUEST
                    )
            
            # Check that at least one stand is assigned
            stands = Stand.objects.filter(company=company)
            if not stands.exists():
                return Response(
                    {"detail": "No stands have been assigned by staff yet. Please wait for stand assignments before downloading the order summary."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Get user language preference
            user_language = getattr(request.user, 'language', 'pl') or 'pl'
            if user_language not in ['en', 'pl']:
                user_language = 'pl'
            
            # Generate PDF
            try:
                from .pdf_generator import OrderSummaryPDFGenerator
                generator = OrderSummaryPDFGenerator(company, language=user_language)
                pdf_buffer = generator.generate()
                
                # Prepare response
                from django.http import HttpResponse
                response = HttpResponse(pdf_buffer, content_type='application/pdf')
                ascii_filename, utf8_filename = _build_order_summary_filename(company, user_language)
                response['Content-Disposition'] = (
                    f'attachment; filename="{ascii_filename}"; '
                    f"filename*=UTF-8''{quote(utf8_filename)}"
                )
                
                return response
                
            except Exception as e:
                logger.error(f"Error generating PDF for company {company_id}: {e}", exc_info=True)
                return Response(
                    {"detail": "An error occurred while generating the PDF"},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
                
        except ValidationError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Company.DoesNotExist:
            return Response({"detail": "Company not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            logger.error(f"Error in OrderSummaryPDFView.get: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while processing the request"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class SendStageReminderView(APIView):
    """
    Send stage reminder emails for selected companies that haven't completed
    a stage or have rejected feedback. Accessible by admin and staff.
    """
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def post(self, request):
        try:
            stage = request.data.get('stage')
            company_ids = request.data.get('company_ids')

            if stage is None or stage == '':
                return Response({"detail": "Stage parameter is required"}, status=status.HTTP_400_BAD_REQUEST)

            try:
                stage_num = int(stage)
                if stage_num not in [1, 2, 3, 4, 5]:
                    return Response({"detail": "Stage must be between 1 and 5"}, status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, TypeError):
                return Response({"detail": "Stage must be a valid integer"}, status=status.HTTP_400_BAD_REQUEST)

            if not isinstance(company_ids, list) or not company_ids:
                return Response(
                    {"detail": "company_ids must be a non-empty list"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                unique_ids = list({int(cid) for cid in company_ids})
            except (ValueError, TypeError):
                return Response(
                    {"detail": "company_ids must contain valid integers"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            selected_count = len(unique_ids)
            companies = list(
                Company.objects.filter(id__in=unique_ids).select_related(
                    "representative", "fr_resp"
                )
            )
            found_ids = {c.id for c in companies}
            skipped = selected_count - len(found_ids)

            emails_sent = 0
            emails_failed = 0

            for company in companies:
                if not company.representative or not company.representative.email:
                    skipped += 1
                    continue

                if not self._company_needs_stage_reminder(company, stage_num):
                    skipped += 1
                    continue

                try:
                    self._send_stage_reminder_email(company, stage_num)
                    emails_sent += 1
                    try:
                        create_stage_reminder_system_notification(
                            company,
                            stage_num,
                            created_by=request.user,
                            email_sent=True,
                        )
                    except Exception as notif_err:
                        logger.error(
                            f"Error creating stage {stage_num} reminder system notification "
                            f"for company {company.id}: {notif_err}",
                            exc_info=True,
                        )
                    logger.info(
                        f"Stage {stage_num} reminder email sent to "
                        f"{company.representative.email} for company {company.id}"
                    )
                except Exception as e:
                    emails_failed += 1
                    logger.error(
                        f"Error sending stage {stage_num} reminder email to "
                        f"{company.representative.email} for company {company.id}: {e}",
                        exc_info=True,
                    )

            return Response(
                {
                    "message": f"Reminder emails sent for stage {stage_num}",
                    "selected_count": selected_count,
                    "emails_sent": emails_sent,
                    "emails_failed": emails_failed,
                    "skipped": skipped,
                    "total_companies": len(companies),
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Error in SendStageReminderView.post: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while sending reminder emails"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _company_needs_stage_reminder(self, company, stage_num):
        stage_data_exists = False
        if stage_num == 1:
            stage_data_exists = BasicData.objects.filter(company=company).exists()
        elif stage_num == 2:
            stage_data_exists = StandDetails.objects.filter(company=company).exists()
        elif stage_num == 3:
            if not company_can_access_stage3(company):
                return False
            stage_data_exists = Workshop.objects.filter(company=company).exists()
        elif stage_num == 4:
            stage_data_exists = (
                Jobwall.objects.filter(company=company).exists()
                or Description.objects.filter(company=company).exists()
            )
        elif stage_num == 5:
            stage_data_exists = FinalData.objects.filter(company=company).exists()

        if not stage_data_exists:
            return True
        latest_feedback = get_latest_feedback(company, stage_num)
        return bool(latest_feedback and latest_feedback.status == "rejected")
    
    def _send_stage_reminder_email(self, company, stage_num):
        """Send reminder email for a specific stage"""
        representative = company.representative
        if not representative or not representative.email:
            logger.warning(f"No representative email found for company {company.id}")
            return
        
        # Get language preference (default to Polish)
        language = getattr(representative, 'language', 'pl') or 'pl'
        if language not in ['en', 'pl']:
            language = 'pl'
        
        # Stage name mapping
        stage_names = {
            1: {'en': 'Stage 1: Basic Data', 'pl': 'Etap 1: Dane podstawowe'},
            2: {'en': 'Stage 2: Equipment', 'pl': 'Etap 2: Wyposażenie'},
            3: {'en': 'Stage 3: Workshops', 'pl': 'Etap 3: Warsztaty'},
            4: {'en': 'Stage 4: Jobwall', 'pl': 'Etap 4: Jobwall'},
            5: {'en': 'Stage 5: Final Data', 'pl': 'Etap 5: Dane końcowe'},
        }
        stage_name = stage_names.get(stage_num, {}).get(language, f'Stage {stage_num}')
        
        # Dashboard link
        dashboard_link = f"{settings.FRONTEND_BASE_URL}/panel/exhibitor"
        
        # Use backend URL for static files (logo is hosted on backend)
        logo_url = f"{settings.BACKEND_BASE_URL}{settings.STATIC_URL}images/ITP_LOGO_horizontal_black.png"
        
        # Select template based on language
        template_name = f"emails/stage_reminder_{language}.html"
        
        # Subject based on language
        if language == 'en':
            subject = f"Reminder: Complete Stage {stage_num} - ITP System"
        else:
            subject = f"Przypomnienie: Uzupełnij etap {stage_num} - ITP System"
        
        # Get staff contact email (fr_resp) or default
        staff_email = None
        if company.fr_resp and company.fr_resp.email:
            staff_email = company.fr_resp.email
        default_email = Settings.get_settings().get_general_contact_email()
        
        # Plain text message
        if language == 'en':
            plain_message = f"""This is a reminder that {stage_name} for {company.name} has not yet been completed.

Please complete this stage of your application as soon as possible to ensure your participation in the Engineering Job Fair.

You can access your dashboard here: {dashboard_link}

If you have any questions, please contact{' your account manager at ' + staff_email if staff_email else ' us at ' + default_email}."""
        else:
            plain_message = f"""Przypominamy, że {stage_name} dla firmy {company.name} nie został jeszcze uzupełniony.

Prosimy o uzupełnienie tego etapu zgłoszenia jak najszybciej, aby zapewnić Państwu udział w Inżynierskich Targach Pracy.

Mogą Państwo uzyskać dostęp do panelu tutaj: {dashboard_link}

W razie pytań prosimy o kontakt{' z Państwa opiekunem pod adresem ' + staff_email if staff_email else ' z nami pod adresem ' + default_email}."""
        
        # Render HTML template
        try:
            html_content = render_to_string(template_name, {
                'company_name': company.name,
                'stage_name': stage_name,
                'dashboard_link': dashboard_link,
                'logo_url': logo_url,
                'staff_email': staff_email,
                'default_email': default_email,
            })
            logger.info(f"Email template '{template_name}' rendered successfully")
        except Exception as e:
            logger.error(f"Error rendering email template '{template_name}': {e}", exc_info=True)
            raise
        
        # Send email with HTML and plain text alternatives
        try:
            email_message = EmailMultiAlternatives(
                subject=subject,
                body=plain_message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[representative.email],
            )
            email_message.attach_alternative(html_content, "text/html")
            email_message.send(fail_silently=False)
            logger.info(f"Reminder email sent successfully to {representative.email}")
        except Exception as e:
            logger.error(f"Error sending email to {representative.email}: {e}", exc_info=True)
            raise


class SendInvitationRemindersView(APIView):
    """
    Manually send invitation expiry reminder emails to exhibitors for selected
    invitations. Writes InvitationExpiryReminderSent (exhibitor) after a real send.
    """
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def post(self, request):
        try:
            invitation_ids = request.data.get("invitation_ids")
            if not isinstance(invitation_ids, list) or not invitation_ids:
                return Response(
                    {"detail": "invitation_ids must be a non-empty list"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                unique_ids = list({int(iid) for iid in invitation_ids})
            except (ValueError, TypeError):
                return Response(
                    {"detail": "invitation_ids must contain valid integers"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            selected_count = len(unique_ids)
            today = today_in_invitation_tz()
            now = timezone.now()
            invitations = list(
                CompanyInvitation.objects.filter(id__in=unique_ids).select_related(
                    "created_by"
                )
            )
            found_ids = {inv.id for inv in invitations}
            skipped = selected_count - len(found_ids)
            emails_sent = 0
            emails_failed = 0

            for invitation in invitations:
                if (
                    invitation.is_accepted
                    or invitation.is_cancelled
                    or invitation.expires_at <= now
                    or not invitation.email
                ):
                    skipped += 1
                    continue

                days_before = (invitation_calendar_date(invitation.expires_at) - today).days
                if days_before < 0:
                    skipped += 1
                    continue

                if InvitationExpiryReminderSent.objects.filter(
                    invitation=invitation,
                    days_before=days_before,
                    recipient=InvitationExpiryReminderSent.RECIPIENT_EXHIBITOR,
                ).exists():
                    skipped += 1
                    continue

                try:
                    was_sent = send_invitation_expiry_reminder_exhibitor(
                        invitation, days_before
                    )
                    if not was_sent:
                        skipped += 1
                        continue
                    InvitationExpiryReminderSent.objects.create(
                        invitation=invitation,
                        days_before=days_before,
                        recipient=InvitationExpiryReminderSent.RECIPIENT_EXHIBITOR,
                    )
                    emails_sent += 1
                except IntegrityError:
                    skipped += 1
                except Exception as e:
                    emails_failed += 1
                    logger.error(
                        f"Error sending invitation expiry reminder for "
                        f"invitation {invitation.id}: {e}",
                        exc_info=True,
                    )

            return Response(
                {
                    "message": "Invitation expiry reminders processed",
                    "selected_count": selected_count,
                    "emails_sent": emails_sent,
                    "emails_failed": emails_failed,
                    "skipped": skipped,
                    "total_companies": len(invitations),
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.error(f"Error in SendInvitationRemindersView.post: {e}", exc_info=True)
            return Response(
                {"detail": "An error occurred while sending invitation reminders"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


MEDIA_CATEGORIES = (
    'logo_sign',
    'catalogue_logo',
    'stand_visualization',
    'fire_cert',
    'order_pdf',
)
DEFAULT_MEDIA_CATEGORIES = (
    'logo_sign',
    'catalogue_logo',
    'stand_visualization',
    'fire_cert',
)


def _parse_company_ids(raw_ids, *, required: bool = True):
    if raw_ids is None:
        if required:
            return None, Response(
                {
                    'error': 'company_ids required',
                    'detail': 'Provide a non-empty list of company_ids.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return None, None

    if not isinstance(raw_ids, list) or len(raw_ids) == 0:
        return None, Response(
            {
                'error': 'company_ids required',
                'detail': 'Provide a non-empty list of company_ids.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    parsed_ids = []
    seen = set()
    for raw_id in raw_ids:
        if isinstance(raw_id, bool):
            return None, Response(
                {
                    'error': 'invalid company_ids',
                    'detail': 'All company_ids must be integers.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            pk = int(raw_id)
        except (TypeError, ValueError):
            return None, Response(
                {
                    'error': 'invalid company_ids',
                    'detail': 'All company_ids must be integers.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if pk in seen:
            continue
        seen.add(pk)
        parsed_ids.append(pk)

    if not parsed_ids:
        return None, Response(
            {
                'error': 'company_ids required',
                'detail': 'Provide a non-empty list of company_ids.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    return parsed_ids, None


def _parse_tabular_export_params(request):
    from companies.services.export_service import EXPORT_SECTIONS

    parsed_ids, err = _parse_company_ids(request.data.get('company_ids'), required=True)
    if err is not None:
        return None, err

    raw_sections = request.data.get('sections')
    if raw_sections is None:
        sections = list(EXPORT_SECTIONS)
    else:
        if not isinstance(raw_sections, list) or len(raw_sections) == 0:
            return None, Response(
                {
                    'error': 'invalid sections',
                    'detail': 'sections must be a non-empty list of section keys.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        valid_set = set(EXPORT_SECTIONS)
        requested = set()
        for item in raw_sections:
            if not isinstance(item, str) or item not in valid_set:
                return None, Response(
                    {
                        'error': 'invalid sections',
                        'detail': f'Unknown export section: {item!r}.',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            requested.add(item)
        sections = [sec for sec in EXPORT_SECTIONS if sec in requested]

    combine = request.data.get('combine', 'merge')
    if combine not in ('merge', 'separate'):
        return None, Response(
            {
                'error': 'invalid combine',
                'detail': "combine must be 'merge' or 'separate'.",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    return (parsed_ids, sections, combine), None


def _check_order_summary_eligibility(company: Company) -> tuple[bool, str]:
    """Check if company meets OrderSummaryPDFView prerequisites without raising."""
    try:
        form = company.form
    except Form.DoesNotExist:
        return False, 'brak formularza'

    required_stages = (
        [1, 2, 3, 4, 5]
        if company_can_access_stage3(company)
        else [1, 2, 4, 5]
    )
    missing_completed = [
        str(s) for s in required_stages if not getattr(form, f'stage_{s}_completed', False)
    ]
    if missing_completed:
        return False, f"nieukończone etapy: {', '.join(missing_completed)}"

    latest_feedback = {}
    for fb in company.feedback.all():
        cur = latest_feedback.get(fb.form)
        if cur is None or fb.id > cur.id:
            latest_feedback[fb.form] = fb

    unaccepted = []
    for stage_num in required_stages:
        fb = latest_feedback.get(f'stage_{stage_num}')
        if not fb or fb.status != 'accepted':
            unaccepted.append(str(stage_num))
    if unaccepted:
        return False, f"niezaakceptowane etapy: {', '.join(unaccepted)}"

    if not list(company.stand_all.all()):
        return False, 'brak przypisanego stoiska'

    return True, ''


class ExportCSVView(APIView):
    """
    Export selected companies to CSV (or ZIP of per-section CSVs).

    Accessible only to FR/admin users via JWT authentication.
    Requires POST with ordered company_ids; GET is rejected to avoid full dumps.
    """
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def get(self, request):
        return Response(
            {
                'error': 'company_ids required',
                'detail': 'Use POST with a non-empty company_ids list to export CSV.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    def post(self, request):
        from django.http import HttpResponse, StreamingHttpResponse, HttpResponseServerError, JsonResponse
        from companies.services.export_service import ExportService
        from datetime import datetime

        parsed, err = _parse_tabular_export_params(request)
        if err is not None:
            return err
        parsed_ids, sections, combine = parsed

        try:
            export_service = ExportService(
                user=request.user,
                filters={'company_ids': parsed_ids, 'sections': sections},
            )

            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

            if combine == 'separate' and len(sections) > 1:
                zip_bytes = export_service.generate_csv_zip()
                filename = f'companies_export_csv_{timestamp}.zip'
                response = HttpResponse(zip_bytes, content_type='application/zip')
                response['Content-Disposition'] = (
                    f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
                )
                logger.info(
                    "CSV ZIP export completed by user %s for %s companies",
                    request.user.username,
                    len(parsed_ids),
                )
                return response

            filename = f'companies_export_{timestamp}.csv'

            def csv_generator():
                try:
                    for chunk in export_service.generate_csv():
                        if chunk:
                            yield chunk
                except Exception as e:
                    logger.error(
                        f"Error during CSV streaming for user {request.user.username}: {str(e)}",
                        exc_info=True
                    )
                    raise

            response = StreamingHttpResponse(
                csv_generator(),
                content_type='text/csv; charset=utf-8-sig'
            )
            response['Content-Disposition'] = (
                f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
            )

            logger.info(
                f"CSV export initiated by user {request.user.username} "
                f"for {len(parsed_ids)} companies"
            )
            return response

        except Exception as e:
            error_message = f"Error generating CSV export: {str(e)}"
            logger.error(
                f"CSV export failed for user {request.user.username}: {error_message}",
                exc_info=True
            )

            if request.headers.get('Accept', '').startswith('application/json'):
                return JsonResponse(
                    {'error': 'CSV export failed', 'detail': str(e)},
                    status=500
                )

            return HttpResponseServerError(
                error_message,
                content_type='text/plain; charset=utf-8'
            )


class ExportXLSXView(APIView):
    """
    Export selected companies to a styled XLSX workbook.

    Accessible only to FR/admin users via JWT authentication.
    Requires POST with ordered company_ids.
    """
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def get(self, request):
        return Response(
            {
                'error': 'company_ids required',
                'detail': 'Use POST with a non-empty company_ids list to export XLSX.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    def post(self, request):
        from django.http import HttpResponse
        from companies.services.export_service import ExportService
        from datetime import datetime

        parsed, err = _parse_tabular_export_params(request)
        if err is not None:
            return err
        parsed_ids, sections, combine = parsed

        try:
            export_service = ExportService(
                user=request.user,
                filters={'company_ids': parsed_ids, 'sections': sections},
            )
            xlsx_bytes = export_service.generate_xlsx(combine=combine)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f'companies_export_{timestamp}.xlsx'
            response = HttpResponse(
                xlsx_bytes,
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            )
            response['Content-Disposition'] = (
                f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
            )
            logger.info(
                "XLSX export completed by user %s for %s companies (combine=%s)",
                request.user.username,
                len(parsed_ids),
                combine,
            )
            return response
        except Exception as exc:
            logger.error(
                "XLSX export failed for user %s: %s",
                request.user.username,
                exc,
                exc_info=True,
            )
            return Response(
                {'error': 'XLSX export failed', 'detail': str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class ExportLogosView(APIView):
    """
    Export all company logos as a ZIP file.
    
    Accessible only to admin/staff users via JWT authentication.
    Creates a ZIP archive containing all logo files from stand_details.
    """
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def get(self, request):
        from django.http import HttpResponse
        from datetime import datetime
        import zipfile
        from io import BytesIO

        companies = Company.objects.filter(
            stand_details__logo_sign_file__isnull=False
        ).select_related('stand_details')

        buffer = BytesIO()
        
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for company in companies:
                if company.stand_details.logo_sign_file:
                    try:
                        file_path = company.stand_details.logo_sign_file.path
                        file_name = f"{company.name}_{os.path.basename(file_path)}"
                        zip_file.write(file_path, arcname=file_name)
                    except Exception as e:
                        logger.warning(f"Could not add logo for company {company.name}: {e}")
                        continue

        buffer.seek(0)
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'company_logos_{timestamp}.zip'
        
        response = HttpResponse(buffer.getvalue(), content_type='application/zip')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        logger.info(f"Logos ZIP export initiated by user {request.user.username}")
        return response


class ExportMediaFilesView(APIView):
    """
    Export active media files (and optionally order summary PDFs) as a ZIP file.

    GET: all companies, default media categories (logos, fire certs, visualizations, catalogue logos).
    POST: optional company_ids and categories filtering, plus optional order_pdf generation.
    """
    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def _format_filename(self, company, original_filename, folder_prefix):
        """
        Format filename as: "folder_prefix/[stand_code_day1][stand_code_day2] full company name.extension"
        """
        stands = list(company.stand_all.all())
        day1_stand = next((s for s in stands if s.day == 'day1'), None)
        day2_stand = next((s for s in stands if s.day == 'day2'), None)

        stand_code_day1 = ''
        if day1_stand and day1_stand.stand_number and day1_stand.stand_number != 'brak':
            stand_code_day1 = day1_stand.stand_number

        stand_code_day2 = ''
        if day2_stand and day2_stand.stand_number and day2_stand.stand_number != 'brak':
            stand_code_day2 = day2_stand.stand_number

        stand_prefix = f"[{stand_code_day1}][{stand_code_day2}]"

        try:
            if hasattr(company, 'basic_data') and company.basic_data:
                full_company_name = company.basic_data.full_name or company.name
            else:
                full_company_name = company.name
        except Exception:
            full_company_name = company.name

        _, ext = os.path.splitext(original_filename)
        if not ext:
            ext = os.path.splitext(os.path.basename(original_filename))[1]

        sanitized_name = re.sub(r'[<>:"/\\|?*]', '_', full_company_name).strip()
        return f"{folder_prefix}{stand_prefix} {sanitized_name}{ext}"

    def _unique_arcname(self, arcnames_added: set[str], formatted_name: str, company_id: int) -> str:
        if formatted_name not in arcnames_added:
            arcnames_added.add(formatted_name)
            return formatted_name
        name_part, ext = os.path.splitext(formatted_name)
        candidate = f"{name_part}_{company_id}{ext}"
        suffix = 2
        while candidate in arcnames_added:
            candidate = f"{name_part}_{company_id}_{suffix}{ext}"
            suffix += 1
        arcnames_added.add(candidate)
        return candidate

    def _add_model_files_to_zip(
        self,
        zip_file,
        queryset,
        field_name: str,
        folder_prefix: str,
        arcnames_added: set[str],
    ) -> int:
        added = 0
        for record in queryset:
            file_field = getattr(record, field_name, None)
            if not file_field:
                continue
            try:
                file_path = file_field.path
                if os.path.exists(file_path):
                    formatted_name = self._format_filename(
                        record.company,
                        file_field.name,
                        folder_prefix,
                    )
                    arcname = self._unique_arcname(
                        arcnames_added,
                        formatted_name,
                        record.company.id,
                    )
                    zip_file.write(file_path, arcname=arcname)
                    added += 1
                else:
                    logger.warning(
                        "File does not exist: %s for company %s",
                        file_path,
                        record.company.name,
                    )
            except Exception as exc:
                logger.warning(
                    "Could not add %s for company %s: %s",
                    field_name,
                    record.company.name,
                    exc,
                    exc_info=True,
                )
        return added

    def _build_media_response(
        self,
        request,
        *,
        company_ids: list[int] | None,
        categories: tuple[str, ...] | list[str],
        allow_empty_204: bool,
    ):
        from django.db.models import Case, IntegerField, When
        from django.http import HttpResponse
        from datetime import datetime
        from io import BytesIO
        import zipfile

        category_set = set(categories)
        buffer = BytesIO()
        arcnames_added: set[str] = set()
        files_count = 0
        pdf_included = 0
        skipped_pdfs: list[str] = []

        def _stand_qs(field_name: str):
            qs = StandDetails.objects.filter(
                **{f'{field_name}__isnull': False}
            ).exclude(**{field_name: ''})
            if company_ids is not None:
                qs = qs.filter(company_id__in=company_ids)
            return qs.select_related('company').prefetch_related(
                'company__stand_all',
                'company__basic_data',
            )

        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            if 'logo_sign' in category_set:
                files_count += self._add_model_files_to_zip(
                    zip_file, _stand_qs('logo_sign_file'), 'logo_sign_file', 'logos/', arcnames_added
                )
            if 'fire_cert' in category_set:
                files_count += self._add_model_files_to_zip(
                    zip_file, _stand_qs('fire_cert'), 'fire_cert', 'fire_certs/', arcnames_added
                )
            if 'stand_visualization' in category_set:
                files_count += self._add_model_files_to_zip(
                    zip_file,
                    _stand_qs('stand_visualization'),
                    'stand_visualization',
                    'stand_visualizations/',
                    arcnames_added,
                )
            if 'catalogue_logo' in category_set:
                desc_qs = Description.objects.filter(
                    logo_file__isnull=False
                ).exclude(logo_file='')
                if company_ids is not None:
                    desc_qs = desc_qs.filter(company_id__in=company_ids)
                desc_qs = desc_qs.select_related('company').prefetch_related(
                    'company__stand_all',
                    'company__basic_data',
                )
                files_count += self._add_model_files_to_zip(
                    zip_file, desc_qs, 'logo_file', 'catalogue_logos/', arcnames_added
                )

            if 'order_pdf' in category_set:
                from .pdf_generator import OrderSummaryPDFGenerator

                user_language = getattr(request.user, 'language', 'pl') or 'pl'
                if user_language not in ('en', 'pl'):
                    user_language = 'pl'

                if company_ids is not None:
                    order = Case(
                        *[When(id=pk, then=pos) for pos, pk in enumerate(company_ids)],
                        output_field=IntegerField(),
                    )
                    pdf_companies = (
                        Company.objects.filter(id__in=company_ids)
                        .select_related('form', 'basic_data')
                        .prefetch_related('stand_all', 'feedback')
                        .order_by(order)
                    )
                else:
                    pdf_companies = (
                        Company.objects.all()
                        .select_related('form', 'basic_data')
                        .prefetch_related('stand_all', 'feedback')
                        .order_by('id')
                    )

                for company in pdf_companies:
                    eligible, reason = _check_order_summary_eligibility(company)
                    if not eligible:
                        skipped_pdfs.append(f"{company.name} (ID {company.id}): {reason}")
                        continue
                    try:
                        pdf_bytes = OrderSummaryPDFGenerator(
                            company, language=user_language
                        ).generate().getvalue()
                        formatted_name = self._format_filename(
                            company, 'podsumowanie.pdf', 'order_pdfs/'
                        )
                        arcname = self._unique_arcname(
                            arcnames_added, formatted_name, company.id
                        )
                        zip_file.writestr(arcname, pdf_bytes)
                        files_count += 1
                        pdf_included += 1
                    except Exception as exc:
                        logger.warning(
                            "Could not generate order summary PDF for company %s: %s",
                            company.id,
                            exc,
                            exc_info=True,
                        )
                        skipped_pdfs.append(f"{company.name} (ID {company.id}): błąd generowania PDF")

            if skipped_pdfs and files_count > 0:
                notes_lines = [
                    'Firmy pominięte przy generowaniu PDF podsumowania zamówienia:',
                    '',
                    *skipped_pdfs,
                    '',
                ]
                zip_file.writestr(
                    'order_pdfs/_pominiete_pdf.txt',
                    '\n'.join(notes_lines).encode('utf-8'),
                )

        if allow_empty_204 and files_count == 0:
            response = HttpResponse(status=status.HTTP_204_NO_CONTENT)
            response['X-Export-Files-Count'] = '0'
            response['X-Export-Pdf-Included'] = '0'
            response['X-Export-Pdf-Skipped'] = str(len(skipped_pdfs))
            return response

        buffer.seek(0)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'media_files_{timestamp}.zip'

        response = HttpResponse(buffer.getvalue(), content_type='application/zip')
        response['Content-Disposition'] = (
            f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
        )
        response['X-Export-Files-Count'] = str(files_count)
        response['X-Export-Pdf-Included'] = str(pdf_included)
        response['X-Export-Pdf-Skipped'] = str(len(skipped_pdfs))

        logger.info(
            "Media files ZIP export initiated by user %s - %s files exported (pdfs=%s, skipped=%s)",
            request.user.username,
            files_count,
            pdf_included,
            len(skipped_pdfs),
        )
        return response

    def get(self, request):
        return self._build_media_response(
            request,
            company_ids=None,
            categories=DEFAULT_MEDIA_CATEGORIES,
            allow_empty_204=False,
        )

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        parsed_ids, err = _parse_company_ids(data.get('company_ids'), required=False)
        if err is not None:
            return err

        raw_categories = data.get('categories')
        if raw_categories is None:
            categories = list(DEFAULT_MEDIA_CATEGORIES)
        else:
            if not isinstance(raw_categories, list) or len(raw_categories) == 0:
                return Response(
                    {
                        'error': 'invalid categories',
                        'detail': 'categories must be a non-empty list of media category keys.',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            valid = set(MEDIA_CATEGORIES)
            categories = []
            seen = set()
            for item in raw_categories:
                if not isinstance(item, str) or item not in valid:
                    return Response(
                        {
                            'error': 'invalid categories',
                            'detail': f'Unknown media category: {item!r}.',
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if item not in seen:
                    seen.add(item)
                    categories.append(item)

        return self._build_media_response(
            request,
            company_ids=parsed_ids,
            categories=categories,
            allow_empty_204=True,
        )


class MapLayoutView(APIView):
    """GET/PATCH hall map layout (staff/admin). Companies may GET for exhibitor map."""

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [IsAuthenticated(), HasStaffRole("fr", "lg")()]

    def get(self, request):
        layout = MapLayout.get_solo()
        return Response(serialize_layout(layout))

    def patch(self, request):
        layout = MapLayout.get_solo()
        if "sync_days" in request.data:
            layout.sync_days = bool(request.data["sync_days"])
        # Optional full day replace (advanced)
        for day in ("day1", "day2"):
            if day in request.data and isinstance(request.data[day], dict):
                data = request.data[day]
                if "tracks" in data:
                    for letter, segs in data["tracks"].items():
                        validate_track_segments(letter, segs)
                    setattr(layout, day, data)
        layout.updated_by = request.user
        layout.save()
        return Response(serialize_layout(layout))


class MapLayoutRepartitionOptionsView(APIView):
    permission_classes = [IsAuthenticated, HasStaffRole("fr", "lg")]

    def get(self, request):
        day = request.query_params.get("day", "day1")
        track = request.query_params.get("track")
        labels_raw = request.query_params.get("labels", "")
        labels = [x.strip() for x in labels_raw.split(",") if x.strip()]
        if not track or not labels:
            return Response(
                {"detail": "track and labels are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        layout = MapLayout.get_solo()
        data = get_day_layout(layout, day)
        resolved = find_track_for_labels(data, labels) or track
        segments = data.get("tracks", {}).get(resolved)
        if not segments:
            return Response({"detail": "Unknown track"}, status=status.HTTP_404_NOT_FOUND)
        try:
            options = repartition_options(
                segments, labels, track_letter=resolved
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"options": options, "track": resolved})


class MapLayoutRepartitionValidateView(APIView):
    """Suggest + validate a custom partition (manual editor)."""

    permission_classes = [IsAuthenticated, HasStaffRole("fr", "lg")]

    def post(self, request):
        day = request.data.get("day", "day1")
        track = request.data.get("track")
        selected = request.data.get("selected_labels") or []
        areas = [int(a) for a in (request.data.get("areas") or [])]
        labels = request.data.get("labels") or []
        if not selected:
            return Response(
                {"detail": "selected_labels are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        layout = MapLayout.get_solo()
        data = get_day_layout(layout, day)
        resolved = find_track_for_labels(data, selected) or track
        if not resolved:
            return Response(
                {"detail": "Nie znaleziono toru dla zaznaczenia"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        segments = data.get("tracks", {}).get(resolved)
        if not segments:
            return Response({"detail": "Unknown track"}, status=status.HTTP_404_NOT_FOUND)
        try:
            suggested = (
                suggest_labels_for_manual(
                    segments, selected, areas, track_letter=resolved
                )
                if areas
                else None
            )
            errors = (
                validate_manual_partition(segments, selected, areas, labels)
                if areas and labels
                else []
            )
            seed_opt = seed_span_for_selection(resolved, segments, selected)
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        total = 0
        idx = {s["label"]: i for i, s in enumerate(segments)}
        if all(l in idx for l in selected):
            positions = sorted(idx[l] for l in selected)
            total = sum(int(segments[i]["area_m2"]) for i in positions)
        return Response(
            {
                "total_m2": total,
                "suggested_labels": suggested,
                "errors": errors,
                "valid": len(errors) == 0 and bool(areas) and bool(labels),
                "track": resolved,
                "seed_original": (
                    {
                        "areas": seed_opt["areas"],
                        "labels": seed_opt["labels"],
                        "description": seed_opt["description"],
                    }
                    if seed_opt
                    else None
                ),
            }
        )


class MapLayoutRepartitionView(APIView):
    permission_classes = [IsAuthenticated, HasStaffRole("fr", "lg")]

    def post(self, request):
        day = request.data.get("day", "day1")
        track = request.data.get("track")
        selected = request.data.get("selected_labels") or []
        areas = request.data.get("areas") or []
        labels = request.data.get("labels") or []
        confirm = bool(request.data.get("confirm"))
        variant_id = request.data.get("variant_id") or None
        if not selected or not areas or not labels:
            return Response(
                {"detail": "selected_labels, areas, labels required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        layout_probe = MapLayout.get_solo()
        day_data = get_day_layout(layout_probe, day)
        resolved = find_track_for_labels(day_data, selected) or track
        if not resolved:
            return Response(
                {"detail": "Nie znaleziono toru dla zaznaczenia"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            layout, warnings, applied = apply_repartition_to_layout(
                day=day,
                track=resolved,
                selected_labels=selected,
                areas=[int(a) for a in areas],
                labels=labels,
                confirm=confirm,
                user=request.user,
                variant_id=variant_id,
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        payload = serialize_layout(layout)
        payload["warnings"] = warnings
        payload["applied"] = applied
        if warnings and not applied:
            return Response(payload, status=status.HTTP_409_CONFLICT)
        return Response(payload)


class MapLayoutResetView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request):
        if not request.data.get("confirm"):
            return Response(
                {
                    "detail": "Potwierdź reset (confirm=true). Usunie układ niestandardowy i wszystkie przypisania stoisk.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        layout = reset_layout(request.user)
        return Response(serialize_layout(layout))


class WebsiteCataloguePreviewView(APIView):
    """Preview catalogue payload that would be pushed to Strapi (staff only)."""

    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def get(self, request):
        raw_ids = request.query_params.getlist("company_ids")
        if len(raw_ids) == 1 and "," in raw_ids[0]:
            raw_ids = [p.strip() for p in raw_ids[0].split(",") if p.strip()]
        try:
            company_ids = [int(x) for x in raw_ids]
        except (TypeError, ValueError):
            return Response(
                {"detail": "company_ids must be a list of integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not company_ids:
            return Response(
                {"detail": "Provide at least one company_ids value."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from companies.services.catalogue_export_service import CatalogueExportService

        return Response(CatalogueExportService().preview(company_ids))


def _parse_request_bool(raw, default: bool = True) -> bool:
    if raw is None:
        return default
    if isinstance(raw, str):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return bool(raw)


class WebsiteCatalogueExportView(APIView):
    """Push catalogue company/jobs to Strapi for selected companies (staff only)."""

    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def post(self, request):
        raw_ids = request.data.get("company_ids") or []
        if not isinstance(raw_ids, list):
            return Response(
                {"detail": "company_ids must be a list."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            company_ids = [int(x) for x in raw_ids]
        except (TypeError, ValueError):
            return Response(
                {"detail": "company_ids must be integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not company_ids:
            return Response(
                {"detail": "Provide at least one company id."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from companies.services.catalogue_export_service import CatalogueExportService
        from companies.services.strapi_client import StrapiConfigError

        publish_content = _parse_request_bool(
            request.data.get("publish_content", True), default=True
        )
        publish_hall_map = _parse_request_bool(
            request.data.get("publish_hall_map", publish_content),
            default=publish_content,
        )
        notify_in_system = _parse_request_bool(
            request.data.get("notify_in_system", False), default=False
        )
        send_email = _parse_request_bool(
            request.data.get("send_email", False), default=False
        )

        service = CatalogueExportService()
        try:
            payload = service.export(
                company_ids,
                publish_hall_map=publish_hall_map,
                publish_content=publish_content,
            )
        except StrapiConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        notif_stats = {
            "system_created": 0,
            "emails_sent": 0,
            "emails_failed": 0,
        }
        if publish_content and (notify_in_system or send_email):
            exported_ids = [
                r["company_id"]
                for r in payload.get("results", [])
                if r.get("ok") and not r.get("skipped")
            ]
            if exported_ids:
                for company in Company.objects.filter(id__in=exported_ids).select_related(
                    "representative", "fr_resp"
                ):
                    email_sent = False
                    if send_email:
                        try:
                            if send_website_published_email(company):
                                email_sent = True
                                notif_stats["emails_sent"] += 1
                        except Exception:
                            notif_stats["emails_failed"] += 1
                            logger.error(
                                "Error sending website published email for company %s",
                                company.id,
                                exc_info=True,
                            )
                    if notify_in_system:
                        try:
                            create_website_published_system_notification(
                                company,
                                created_by=request.user,
                                email_sent=email_sent,
                            )
                            notif_stats["system_created"] += 1
                        except Exception:
                            logger.error(
                                "Error creating website published system notification for company %s",
                                company.id,
                                exc_info=True,
                            )

        payload["notifications"] = notif_stats
        return Response(payload)


class WebsiteCatalogueRemoveView(APIView):
    """Delete selected companies (+ jobs) from Strapi / public catalogue (staff only)."""

    permission_classes = [IsAuthenticated, HasStaffRole("fr")]

    def post(self, request):
        raw_ids = request.data.get("company_ids") or []
        if not isinstance(raw_ids, list):
            return Response(
                {"detail": "company_ids must be a list."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            company_ids = [int(x) for x in raw_ids]
        except (TypeError, ValueError):
            return Response(
                {"detail": "company_ids must be integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not company_ids:
            return Response(
                {"detail": "Provide at least one company id."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from companies.services.catalogue_export_service import CatalogueExportService
        from companies.services.strapi_client import StrapiConfigError

        service = CatalogueExportService()
        try:
            payload = service.remove(company_ids)
        except StrapiConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload)


class FAQListCreateView(APIView):
    """
    List FAQ items (all active for authenticated users; include_inactive=1 for FR/Admin)
    or create a new FAQ entry (FR/Admin only).
    """

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), HasStaffRole('fr')()]
        return [IsAuthenticated()]

    def get(self, request):
        include_inactive = str(request.query_params.get('include_inactive', '')).lower() in ('1', 'true', 'yes')
        can_see_inactive = include_inactive and (
            request.user.is_staff or user_has_staff_role(request.user, 'fr')
        )
        qs = FAQItem.objects.all() if can_see_inactive else FAQItem.objects.filter(is_active=True)
        category = request.query_params.get('category')
        if category:
            qs = qs.filter(category=category)
        return Response(FAQItemSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = FAQItemSerializer(data=request.data)
        if serializer.is_valid():
            item = serializer.save()
            return Response(FAQItemSerializer(item).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class FAQDetailView(APIView):
    """Retrieve, update, or delete an FAQ entry (FR/Admin only)."""

    permission_classes = [IsAuthenticated, HasStaffRole('fr')]

    def _get_item(self, pk):
        try:
            return FAQItem.objects.get(pk=pk)
        except FAQItem.DoesNotExist:
            return None

    def get(self, request, pk):
        item = self._get_item(pk)
        if not item:
            return Response({'detail': 'FAQ entry not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(FAQItemSerializer(item).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        item = self._get_item(pk)
        if not item:
            return Response({'detail': 'FAQ entry not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = FAQItemSerializer(item, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def put(self, request, pk):
        item = self._get_item(pk)
        if not item:
            return Response({'detail': 'FAQ entry not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = FAQItemSerializer(item, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        item = self._get_item(pk)
        if not item:
            return Response({'detail': 'FAQ entry not found.'}, status=status.HTTP_404_NOT_FOUND)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyNotificationListCreateView(APIView):
    """
    GET:
      - company: returns popup config, unread_count, and active notifications matching this company
      - admin: returns popup config and all notifications with recipient/dismissed stats
    POST:
      - admin only: creates a new company notification
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        settings_obj = Settings.get_settings()
        popup_enabled = bool(settings_obj.company_notification_popup_enabled)
        lock_seconds = int(settings_obj.company_notification_lock_seconds)

        if request.user.type == "company":
            company = Company.objects.filter(representative=request.user).first()
            if not company:
                return Response(
                    {
                        "popup_enabled": popup_enabled,
                        "lock_seconds": lock_seconds,
                        "unread_count": 0,
                        "items": [],
                    },
                    status=status.HTTP_200_OK,
                )

            notifications = CompanyNotification.for_company(company)
            notif_ids = [n.id for n in notifications]
            states_by_notif = (
                {
                    state.notification_id: state
                    for state in CompanyNotificationState.objects.filter(
                        company=company,
                        notification_id__in=notif_ids,
                    )
                }
                if notif_ids
                else {}
            )
            items = [
                serialize_company_notification_for_company(
                    n,
                    states_by_notif.get(n.id),
                    settings_obj=settings_obj,
                )
                for n in notifications
            ]
            unread_count = sum(1 for item in items if item["is_new"])
            return Response(
                {
                    "popup_enabled": popup_enabled,
                    "lock_seconds": lock_seconds,
                    "unread_count": unread_count,
                    "items": items,
                },
                status=status.HTTP_200_OK,
            )

        if request.user.type == "admin":
            notifications = (
                CompanyNotification.objects.filter(is_system=False)
                .select_related("created_by")
                .prefetch_related("target_companies")
            )
            items = [
                serialize_company_notification_for_admin(
                    n,
                    settings_obj=settings_obj,
                    can_manage=True,
                )
                for n in notifications
            ]
            return Response(
                {
                    "popup_enabled": popup_enabled,
                    "lock_seconds": lock_seconds,
                    "items": items,
                },
                status=status.HTTP_200_OK,
            )

        if user_has_staff_role(request.user, "fr", "opiekun"):
            my_company_ids = set(
                Company.objects.filter(
                    Q(fr_resp=request.user) | Q(opiekun=request.user)
                ).values_list("id", flat=True)
            )
            notifications = (
                CompanyNotification.objects.filter(is_system=False)
                .select_related("created_by")
                .prefetch_related("target_companies")
            )
            matched = []
            for n in notifications:
                scoped_qs = n.get_recipient_companies().filter(id__in=my_company_ids)
                if scoped_qs.exists():
                    matched.append((n, scoped_qs))
            read_map = {
                sr.notification_id: sr.read_at
                for sr in CompanyNotificationStaffRead.objects.filter(
                    user=request.user,
                    notification_id__in=[n.id for n, _ in matched],
                )
            } if matched else {}
            items = [
                serialize_company_notification_for_admin(
                    n,
                    settings_obj=settings_obj,
                    scoped_companies=scoped_qs,
                    staff_read_at=read_map.get(n.id),
                    can_manage=False,
                )
                for n, scoped_qs in matched
            ]
            staff_unread_count = sum(1 for item in items if not item["staff_read_at"])
            return Response(
                {
                    "popup_enabled": popup_enabled,
                    "lock_seconds": lock_seconds,
                    "staff_unread_count": staff_unread_count,
                    "items": items,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {"detail": "Permission denied."},
            status=status.HTTP_403_FORBIDDEN,
        )

    def post(self, request):
        if request.user.type != "admin":
            return Response(
                {"detail": "Only administrators can create company notifications."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CompanyNotificationCreateSerializer(
            data=request.data,
            context={"created_by": request.user},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        notification = serializer.save()
        if notification.send_email:
            email_stats = send_company_notification_emails_for_notification(notification)
        else:
            email_stats = {"sent": 0, "skipped": 0, "failed": 0}
        settings_obj = Settings.get_settings()
        payload = serialize_company_notification_for_admin(
            notification,
            include_recipients=True,
            settings_obj=settings_obj,
        )
        payload["email_stats"] = email_stats
        return Response(payload, status=status.HTTP_201_CREATED)


class CompanyNotificationDetailView(APIView):
    """Admin-only detail, update (toggle active/future/email/lock), and delete for company notifications."""

    permission_classes = [IsAuthenticated]

    def _check_admin(self, request):
        if request.user.type != "admin":
            return Response(
                {"detail": "Only administrators can manage company notifications."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def _get_notification(self, pk):
        return (
            CompanyNotification.objects.select_related("created_by")
            .prefetch_related("target_companies")
            .filter(pk=pk, is_system=False)
            .first()
        )

    def get(self, request, pk):
        notification = self._get_notification(pk)
        if not notification:
            return Response({"detail": "Notification not found."}, status=status.HTTP_404_NOT_FOUND)
        settings_obj = Settings.get_settings()

        if request.user.type == "admin":
            return Response(
                serialize_company_notification_for_admin(
                    notification,
                    include_recipients=True,
                    settings_obj=settings_obj,
                    can_manage=True,
                ),
                status=status.HTTP_200_OK,
            )

        if user_has_staff_role(request.user, "fr", "opiekun"):
            scoped_qs = notification.get_recipient_companies().filter(
                Q(fr_resp=request.user) | Q(opiekun=request.user)
            )
            if not scoped_qs.exists():
                return Response(
                    {"detail": "Permission denied."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            sr = CompanyNotificationStaffRead.objects.filter(
                notification=notification,
                user=request.user,
            ).first()
            return Response(
                serialize_company_notification_for_admin(
                    notification,
                    include_recipients=True,
                    settings_obj=settings_obj,
                    scoped_companies=scoped_qs,
                    staff_read_at=sr.read_at if sr else None,
                    can_manage=False,
                ),
                status=status.HTTP_200_OK,
            )

        return Response(
            {"detail": "Permission denied."},
            status=status.HTTP_403_FORBIDDEN,
        )

    def patch(self, request, pk):
        denied = self._check_admin(request)
        if denied:
            return denied
        notification = self._get_notification(pk)
        if not notification:
            return Response({"detail": "Notification not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = CompanyNotificationUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        update_fields = []
        scope_fields = ("target_mode", "target_statuses", "target_company_ids", "include_future_companies")
        scope_changed = any(field in data for field in scope_fields)
        snapshot_to_set = None
        clear_targets = False

        if scope_changed:
            old_mode = notification.target_mode
            old_statuses = set(notification.target_statuses or [])
            old_include_future = notification.include_future_companies
            old_recipient_ids = set(
                notification.get_recipient_companies().values_list("id", flat=True)
            )

            new_mode = data.get("target_mode", old_mode)
            new_statuses = (
                list(dict.fromkeys(data["target_statuses"]))
                if "target_statuses" in data
                else list(notification.target_statuses or [])
            )
            new_include_future = data.get("include_future_companies", old_include_future)

            if new_mode == CompanyNotification.TARGET_COMPANIES and new_include_future:
                return Response(
                    {"include_future_companies": "Cannot enable future companies for manually selected companies."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if new_mode == CompanyNotification.TARGET_STATUSES and not new_statuses:
                return Response(
                    {"target_statuses": "Select at least one package status."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if old_include_future and new_include_future:
                if old_mode == CompanyNotification.TARGET_ALL and new_mode != CompanyNotification.TARGET_ALL:
                    return Response(
                        {"target_mode": "Cannot narrow scope from all companies."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if old_mode == CompanyNotification.TARGET_STATUSES and new_mode == CompanyNotification.TARGET_COMPANIES:
                    return Response(
                        {"target_mode": "Cannot narrow scope from packages to selected companies."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if old_mode == CompanyNotification.TARGET_STATUSES and new_mode == CompanyNotification.TARGET_STATUSES:
                    if not old_statuses.issubset(set(new_statuses)):
                        return Response(
                            {"target_statuses": "Expanded scope must keep all existing package statuses."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )

            if old_mode == CompanyNotification.TARGET_STATUSES and new_mode == CompanyNotification.TARGET_STATUSES:
                if not old_statuses.issubset(set(new_statuses)):
                    return Response(
                        {"target_statuses": "Expanded scope must keep all existing package statuses."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            if new_mode == CompanyNotification.TARGET_ALL and new_include_future:
                new_ids = set(Company.objects.values_list("id", flat=True))
                clear_targets = True
            elif new_mode == CompanyNotification.TARGET_ALL and not new_include_future:
                if "target_mode" in data or not notification.uses_frozen_recipients():
                    snapshot_to_set = list(Company.objects.all())
                    new_ids = {c.id for c in snapshot_to_set}
                else:
                    new_ids = old_recipient_ids
            elif new_mode == CompanyNotification.TARGET_STATUSES and new_include_future:
                new_ids = set(Company.objects.filter(status__in=new_statuses).values_list("id", flat=True))
                clear_targets = True
            elif new_mode == CompanyNotification.TARGET_STATUSES and not new_include_future:
                if "target_mode" in data or "target_statuses" in data:
                    candidate_companies = list(
                        Company.objects.filter(
                            Q(id__in=old_recipient_ids) | Q(status__in=new_statuses)
                        ).distinct()
                    )
                    snapshot_to_set = candidate_companies
                    new_ids = {c.id for c in snapshot_to_set}
                elif old_include_future and not new_include_future:
                    snapshot_to_set = list(notification.get_recipient_companies())
                    new_ids = {c.id for c in snapshot_to_set}
                else:
                    new_ids = old_recipient_ids
            else:
                # TARGET_COMPANIES (always frozen)
                if "target_company_ids" in data:
                    requested_ids = list(dict.fromkeys(data["target_company_ids"]))
                    snapshot_to_set = list(Company.objects.filter(id__in=requested_ids))
                    found_ids = {c.id for c in snapshot_to_set}
                    missing_ids = [cid for cid in requested_ids if cid not in found_ids]
                    if missing_ids:
                        return Response(
                            {"target_company_ids": f"Unknown company IDs: {missing_ids}"},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    new_ids = found_ids
                else:
                    snapshot_to_set = list(notification.get_recipient_companies())
                    new_ids = {c.id for c in snapshot_to_set}

            if not old_recipient_ids.issubset(new_ids):
                return Response(
                    {"detail": "Expanded scope must include all existing recipients."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if new_mode != old_mode:
                notification.target_mode = new_mode
                update_fields.append("target_mode")
            if new_mode == CompanyNotification.TARGET_STATUSES:
                if list(notification.target_statuses or []) != new_statuses:
                    notification.target_statuses = new_statuses
                    update_fields.append("target_statuses")
            elif new_mode == CompanyNotification.TARGET_ALL and notification.target_statuses:
                notification.target_statuses = []
                update_fields.append("target_statuses")

            if new_include_future != old_include_future:
                notification.include_future_companies = new_include_future
                update_fields.append("include_future_companies")
                if new_include_future and notification.auto_send_order == 0:
                    max_order = (
                        CompanyNotification.objects.aggregate(max_val=Max("auto_send_order"))[
                            "max_val"
                        ]
                        or 0
                    )
                    notification.auto_send_order = max_order + 1
                    update_fields.append("auto_send_order")

        if "is_active" in data:
            notification.is_active = data["is_active"]
            update_fields.append("is_active")

        if "send_email" in data:
            notification.send_email = data["send_email"]
            update_fields.append("send_email")

        if "lock_seconds" in data:
            notification.lock_seconds = data["lock_seconds"]
            update_fields.append("lock_seconds")

        with transaction.atomic():
            if update_fields:
                update_fields.append("updated_at")
                notification.save(update_fields=update_fields)

            if clear_targets:
                notification.target_companies.clear()
            elif snapshot_to_set is not None:
                notification.target_companies.set(snapshot_to_set)

        email_stats = None
        if data.get("send_pending_emails") and notification.is_active:
            notification = self._get_notification(pk)
            email_stats = send_company_notification_emails_for_notification(notification)

        notification = self._get_notification(pk)
        settings_obj = Settings.get_settings()
        payload = serialize_company_notification_for_admin(
            notification,
            include_recipients=True,
            settings_obj=settings_obj,
        )
        if email_stats is not None:
            payload["email_stats"] = email_stats
        return Response(payload, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        denied = self._check_admin(request)
        if denied:
            return denied
        notification = CompanyNotification.objects.filter(pk=pk, is_system=False).first()
        if not notification:
            return Response({"detail": "Notification not found."}, status=status.HTTP_404_NOT_FOUND)
        notification.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CompanyNotificationSendPendingEmailsView(APIView):
    """Admin-only endpoint to send emails to current recipients who have not received one yet."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if request.user.type != "admin":
            return Response(
                {"detail": "Only administrators can send company notification emails."},
                status=status.HTTP_403_FORBIDDEN,
            )
        notification = (
            CompanyNotification.objects.select_related("created_by")
            .prefetch_related("target_companies")
            .filter(pk=pk, is_system=False)
            .first()
        )
        if not notification:
            return Response({"detail": "Notification not found."}, status=status.HTTP_404_NOT_FOUND)
        if not notification.is_active:
            return Response(
                {"detail": "Cannot send emails for a hidden notification."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if request.data.get("enable_send_email") and not notification.send_email:
            notification.send_email = True
            notification.save(update_fields=["send_email", "updated_at"])

        email_stats = send_company_notification_emails_for_notification(notification)
        notification = (
            CompanyNotification.objects.select_related("created_by")
            .prefetch_related("target_companies")
            .filter(pk=pk, is_system=False)
            .first()
        )
        settings_obj = Settings.get_settings()
        payload = serialize_company_notification_for_admin(
            notification,
            include_recipients=True,
            settings_obj=settings_obj,
        )
        payload["email_stats"] = email_stats
        return Response(payload, status=status.HTTP_200_OK)


class CompanyNotificationAutoOrderView(APIView):
    """Admin-only reorder endpoint for automatic notifications sent to newly registered companies."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if request.user.type != "admin":
            return Response(
                {"detail": "Only administrators can reorder automatic company notifications."},
                status=status.HTTP_403_FORBIDDEN,
            )
        ordered_ids = request.data.get("ordered_ids")
        if (
            not isinstance(ordered_ids, list)
            or not ordered_ids
            or not all(type(x) is int and x > 0 for x in ordered_ids)
        ):
            return Response(
                {"ordered_ids": "Provide a non-empty list of positive integer notification IDs."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(ordered_ids) != len(set(ordered_ids)):
            return Response(
                {"ordered_ids": "Duplicate IDs are not allowed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            matching = {
                n.id: n
                for n in CompanyNotification.objects.select_for_update().filter(
                    id__in=ordered_ids,
                    include_future_companies=True,
                    is_system=False,
                )
            }
            if len(matching) != len(ordered_ids):
                missing = [nid for nid in ordered_ids if nid not in matching]
                return Response(
                    {"ordered_ids": f"Unknown or non-automatic notification IDs: {missing}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            for idx, nid in enumerate(ordered_ids, start=1):
                notif = matching[nid]
                if notif.auto_send_order != idx:
                    notif.auto_send_order = idx
                    notif.save(update_fields=["auto_send_order", "updated_at"])

            remaining = list(
                CompanyNotification.objects.select_for_update()
                .filter(include_future_companies=True, is_system=False)
                .exclude(id__in=ordered_ids)
                .order_by("auto_send_order", "created_at", "id")
            )
            for idx, notif in enumerate(remaining, start=len(ordered_ids) + 1):
                if notif.auto_send_order != idx:
                    notif.auto_send_order = idx
                    notif.save(update_fields=["auto_send_order", "updated_at"])

        settings_obj = Settings.get_settings()
        items = [
            serialize_company_notification_for_admin(n, settings_obj=settings_obj)
            for n in CompanyNotification.objects.filter(
                include_future_companies=True,
                is_system=False,
            )
            .select_related("created_by")
            .prefetch_related("target_companies")
            .order_by("auto_send_order", "created_at", "id")
        ]
        return Response({"items": items}, status=status.HTTP_200_OK)


def _resolve_company_notification_for_user(user, pk):
    company = Company.objects.filter(representative=user).first()
    if not company:
        return None, None
    try:
        notification = CompanyNotification.objects.get(pk=pk, is_active=True)
    except CompanyNotification.DoesNotExist:
        return company, None
    if not notification.applies_to_company(company):
        return company, None
    return company, notification


class CompanyNotificationCompleteLockView(APIView):
    """Record that the company waited out the initial display lock for this notification."""

    permission_classes = [IsAuthenticated, IsCompany]

    def post(self, request, pk):
        company, notification = _resolve_company_notification_for_user(request.user, pk)
        if not company or not notification:
            return Response(
                {"detail": "Notification not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        state, _ = CompanyNotificationState.objects.get_or_create(
            notification=notification,
            company=company,
        )
        if state.lock_completed_at is None:
            state.lock_completed_at = timezone.now()
            state.save(update_fields=["lock_completed_at", "updated_at"])

        return Response(
            {
                "id": notification.id,
                "lock_completed_at": state.lock_completed_at.isoformat(),
                "dismissed_at": state.dismissed_at.isoformat() if state.dismissed_at else None,
                "is_new": state.dismissed_at is None,
            },
            status=status.HTTP_200_OK,
        )


class CompanyNotificationDismissView(APIView):
    """Mark a notification as permanently dismissed ('Nie przypominaj') for the company."""

    permission_classes = [IsAuthenticated, IsCompany]

    def post(self, request, pk):
        company, notification = _resolve_company_notification_for_user(request.user, pk)
        if not company or not notification:
            return Response(
                {"detail": "Notification not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        state, _ = CompanyNotificationState.objects.get_or_create(
            notification=notification,
            company=company,
        )
        now = timezone.now()
        updated_fields = []
        if state.lock_completed_at is None:
            state.lock_completed_at = now
            updated_fields.append("lock_completed_at")
        if state.dismissed_at is None:
            state.dismissed_at = now
            updated_fields.append("dismissed_at")
        if updated_fields:
            updated_fields.append("updated_at")
            state.save(update_fields=updated_fields)

        return Response(
            {
                "id": notification.id,
                "lock_completed_at": state.lock_completed_at.isoformat(),
                "dismissed_at": state.dismissed_at.isoformat(),
                "is_new": False,
            },
            status=status.HTTP_200_OK,
        )


class CompanyNotificationRemindLaterView(APIView):
    """Record that the company clicked 'Przypomnij później' for this notification."""

    permission_classes = [IsAuthenticated, IsCompany]

    def post(self, request, pk):
        company, notification = _resolve_company_notification_for_user(request.user, pk)
        if not company or not notification:
            return Response(
                {"detail": "Notification not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        state, _ = CompanyNotificationState.objects.get_or_create(
            notification=notification,
            company=company,
        )
        now = timezone.now()
        updated_fields = []
        if state.lock_completed_at is None:
            state.lock_completed_at = now
            updated_fields.append("lock_completed_at")
        state.remind_later_at = now
        updated_fields.append("remind_later_at")
        updated_fields.append("updated_at")
        state.save(update_fields=updated_fields)

        return Response(
            {
                "id": notification.id,
                "lock_completed_at": state.lock_completed_at.isoformat(),
                "remind_later_at": state.remind_later_at.isoformat(),
                "dismissed_at": state.dismissed_at.isoformat() if state.dismissed_at else None,
                "is_new": state.dismissed_at is None,
            },
            status=status.HTTP_200_OK,
        )


class CompanyNotificationActionClickView(APIView):
    """Record that the company clicked a CTA link button inside a notification."""

    permission_classes = [IsAuthenticated, IsCompany]

    def post(self, request, pk):
        company, notification = _resolve_company_notification_for_user(request.user, pk)
        if not company or not notification:
            return Response(
                {"detail": "Notification not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        label = str(request.data.get("label") or "").strip()[:80]
        url = str(request.data.get("url") or "").strip()[:1000]
        if not label or not url:
            return Response(
                {"detail": "label and url are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            state, _ = CompanyNotificationState.objects.select_for_update().get_or_create(
                notification=notification,
                company=company,
            )
            now_iso = timezone.now().isoformat()
            actions = list(state.clicked_actions or [])
            found = False
            for entry in actions:
                if isinstance(entry, dict) and entry.get("label") == label and entry.get("url") == url:
                    entry["clicked_at"] = now_iso
                    found = True
                    break
            if not found:
                actions.append({"label": label, "url": url, "clicked_at": now_iso})
            state.clicked_actions = actions
            state.save(update_fields=["clicked_actions", "updated_at"])

        return Response(
            {"id": notification.id, "clicked_actions": state.clicked_actions},
            status=status.HTTP_200_OK,
        )


class CompanyNotificationStaffReadView(APIView):
    """Mark company notification announcements as read in FR / guardian bell inbox."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if request.user.type != "admin" and not user_has_staff_role(request.user, "fr", "opiekun"):
            return Response(
                {"detail": "Permission denied."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data if isinstance(request.data, dict) else {}
        mark_all = bool(data.get("all"))
        raw_ids = data.get("ids")

        if mark_all:
            my_company_ids = set(
                Company.objects.filter(
                    Q(fr_resp=request.user) | Q(opiekun=request.user)
                ).values_list("id", flat=True)
            )
            target_ids = [
                n.id
                for n in CompanyNotification.objects.filter(is_system=False).prefetch_related("target_companies")
                if request.user.type == "admin"
                or n.get_recipient_companies().filter(id__in=my_company_ids).exists()
            ]
        elif isinstance(raw_ids, list) and all(type(x) is int and x > 0 for x in raw_ids):
            unique_ids = list(dict.fromkeys(raw_ids))
            qs = CompanyNotification.objects.filter(
                id__in=unique_ids,
                is_system=False,
            ).prefetch_related("target_companies")
            if request.user.type == "admin":
                target_ids = [n.id for n in qs]
            else:
                my_company_ids = set(
                    Company.objects.filter(
                        Q(fr_resp=request.user) | Q(opiekun=request.user)
                    ).values_list("id", flat=True)
                )
                target_ids = [
                    n.id
                    for n in qs
                    if n.get_recipient_companies().filter(id__in=my_company_ids).exists()
                ]
        else:
            return Response(
                {"detail": "Provide ids list or all=true."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if target_ids:
            CompanyNotificationStaffRead.objects.bulk_create(
                [
                    CompanyNotificationStaffRead(notification_id=nid, user=request.user)
                    for nid in target_ids
                ],
                ignore_conflicts=True,
            )

        return Response({"marked": len(target_ids)}, status=status.HTTP_200_OK)
