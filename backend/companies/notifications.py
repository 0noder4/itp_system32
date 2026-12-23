import logging
from textwrap import dedent
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from companies.models import CompanyNotification, CompanyNotificationState, Settings

logger = logging.getLogger(__name__)

INVITATION_REMINDER_TZ = ZoneInfo("Europe/Warsaw")

STAGE_NAMES = {
    1: {"en": "Stage 1: Basic Data", "pl": "Etap 1: Dane podstawowe"},
    2: {"en": "Stage 2: Equipment", "pl": "Etap 2: Wyposażenie"},
    3: {"en": "Stage 3: Workshops", "pl": "Etap 3: Warsztaty"},
    4: {"en": "Stage 4: Jobwall", "pl": "Etap 4: Jobwall"},
    5: {"en": "Stage 5: Final Data", "pl": "Etap 5: Dane końcowe"},
}


def _logo_url():
    return f"{settings.BACKEND_BASE_URL}{settings.STATIC_URL}images/ITP_LOGO_horizontal_black.png"


def _general_contact_email():
    return Settings.get_settings().get_general_contact_email()


def _system_admin_email():
    return Settings.get_settings().get_system_admin_email()


def _user_language(user, fallback="pl"):
    language = getattr(user, "language", fallback) or fallback
    if language not in ("en", "pl"):
        return fallback
    return language


def _send_html_email(subject, plain_message, template_name, context, to_email):
    html_content = render_to_string(template_name, context)
    email_message = EmailMultiAlternatives(
        subject=subject,
        body=plain_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to_email],
    )
    email_message.attach_alternative(html_content, "text/html")
    email_message.send(fail_silently=False)


def send_stage_pending_fr_email(company, stage_num, previous_status):
    fr_resp = company.fr_resp
    if not fr_resp or not fr_resp.email:
        logger.warning("No FR email found for company %s", company.id)
        return

    language = _user_language(fr_resp)
    stage_name = STAGE_NAMES.get(stage_num, {}).get(language, f"Stage {stage_num}")
    review_link = f"{settings.FRONTEND_BASE_URL}/panel/staff/companies/{company.id}"
    is_correction = previous_status in ("rejected", "accepted")
    admin_email = _system_admin_email()

    if language == "en":
        subject = f"Stage {stage_num} awaiting review - {company.name}"
        if is_correction:
            intro = (
                f"{company.name} updated {stage_name}. The stage is waiting for your review again."
            )
        else:
            intro = f"{company.name} submitted {stage_name}. The stage is waiting for your review."
        plain_message = dedent(
            f"""
            {intro}

            Open the staff panel to review the submission:
            {review_link}
            """
        ).strip()
    else:
        subject = f"Etap {stage_num} oczekuje na akceptację - {company.name}"
        if is_correction:
            intro = (
                f"{company.name} poprawiła {stage_name}. Etap ponownie oczekuje na Twoją akceptację."
            )
        else:
            intro = f"{company.name} przesłała {stage_name}. Etap oczekuje na Twoją akceptację."
        plain_message = dedent(
            f"""
            {intro}

            Otwórz panel staff, aby sprawdzić zgłoszenie:
            {review_link}
            """
        ).strip()

    _send_html_email(
        subject=subject,
        plain_message=plain_message,
        template_name=f"emails/stage_pending_fr_{language}.html",
        context={
            "company_name": company.name,
            "stage_name": stage_name,
            "is_correction": is_correction,
            "review_link": review_link,
            "logo_url": _logo_url(),
            "default_email": admin_email,
        },
        to_email=fr_resp.email,
    )


def invitation_calendar_date(dt):
    return timezone.localtime(dt, INVITATION_REMINDER_TZ).date()


def today_in_invitation_tz():
    return timezone.now().astimezone(INVITATION_REMINDER_TZ).date()


def send_stage_rejected_email(company, stage_num, comment):
    """Notify company representative that a stage requires corrections. Return True if sent."""
    representative = company.representative
    if not representative or not representative.email:
        logger.warning("No representative email found for company %s", company.id)
        return False

    language = _user_language(representative)
    stage_name = STAGE_NAMES.get(stage_num, {}).get(language, f"Stage {stage_num}")
    dashboard_link = f"{settings.FRONTEND_BASE_URL}/panel/exhibitor"
    staff_email = company.fr_resp.email if company.fr_resp and company.fr_resp.email else None
    default_email = _general_contact_email()
    # Strip internal auto marker from exhibitor-facing email body
    from companies.fire_cert_deadline import public_feedback_comment

    display_comment = public_feedback_comment(comment)

    if staff_email:
        contact_text_en = f" your account manager at {staff_email}"
        contact_text_pl = f" z Państwa opiekunem pod adresem {staff_email}"
    else:
        contact_text_en = f" us at {default_email}"
        contact_text_pl = f" z nami pod adresem {default_email}"

    if language == "en":
        subject = f"Stage {stage_num} Requires Corrections - ITP System"
        plain_message = dedent(
            f"""
            {stage_name} for {company.name} requires corrections.

            {f'Comment: {display_comment}' if display_comment else ''}

            Please review and update the stage in the panel: {dashboard_link}

            If you have any questions, please contact{contact_text_en}.
            """
        ).strip()
    else:
        subject = f"Etap {stage_num} wymaga poprawek - ITP System"
        plain_message = dedent(
            f"""
            {stage_name} dla firmy {company.name} wymaga poprawek.

            {f'Komentarz: {display_comment}' if display_comment else ''}

            Prosimy o sprawdzenie i zaktualizowanie etapu w panelu: {dashboard_link}

            W razie pytań prosimy o kontakt{contact_text_pl}.
            """
        ).strip()

    email_sent = False
    try:
        _send_html_email(
            subject=subject,
            plain_message=plain_message,
            template_name=f"emails/stage_rejected_{language}.html",
            context={
                "company_name": company.name,
                "stage_name": stage_name,
                "comment": display_comment,
                "dashboard_link": dashboard_link,
                "logo_url": _logo_url(),
                "staff_email": staff_email,
                "default_email": default_email,
            },
            to_email=representative.email,
        )
        email_sent = True
    except Exception:
        logger.error(
            "Failed to send stage rejected email (company=%s, stage=%s)",
            company.id,
            stage_num,
            exc_info=True,
        )
    try:
        create_stage_rejected_system_notification(
            company,
            stage_num,
            comment=comment,
            email_sent=email_sent,
        )
    except Exception:
        logger.error(
            "Failed to create in-system rejected notification (company=%s, stage=%s)",
            company.id,
            stage_num,
            exc_info=True,
        )
    return email_sent


def send_invitation_expiry_reminder_exhibitor(invitation, days_before):
    """Return True if email was sent, False if skipped (no recipient)."""
    if not invitation.email:
        logger.warning("No exhibitor email for invitation %s", invitation.id)
        return False

    language = invitation.language if invitation.language in ("en", "pl") else "en"
    registration_link = (
        f"{settings.FRONTEND_BASE_URL}/auth/register?token={invitation.token}&lang={language}"
    )
    staff_email = invitation.created_by.email if invitation.created_by and invitation.created_by.email else None
    contact_email = _general_contact_email()

    if language == "pl":
        subject = f"Przypomnienie: zaproszenie wygasa za {days_before} dni - ITP System"
        plain_message = dedent(
            f"""
            Państwa zaproszenie do platformy wystawców Inżynierskich Targów Pracy wygasa za {days_before} dni.
            Państwa login: {invitation.company_name}

            Prosimy o dokończenie rejestracji:
            {registration_link}
            """
        ).strip()
    else:
        subject = f"Reminder: invitation expires in {days_before} days - ITP System"
        plain_message = dedent(
            f"""
            Your invitation to the Engineering Job Fair exhibitor platform expires in {days_before} days.
            Your login: {invitation.company_name}

            Complete your registration:
            {registration_link}
            """
        ).strip()

    _send_html_email(
        subject=subject,
        plain_message=plain_message,
        template_name=f"emails/invitation_expiry_exhibitor_{language}.html",
        context={
            "company_name": invitation.company_name,
            "days_before": days_before,
            "registration_link": registration_link,
            "logo_url": _logo_url(),
            "staff_email": staff_email,
            "default_email": contact_email,
        },
        to_email=invitation.email,
    )
    return True


def send_invitation_expiry_reminder_staff(invitation, days_before):
    """Return True if email was sent, False if skipped (no recipient)."""
    staff = invitation.created_by
    if not staff or not staff.email:
        logger.warning("No staff email for invitation %s", invitation.id)
        return False

    language = _user_language(staff)
    invitation_link = f"{settings.FRONTEND_BASE_URL}/panel/staff/invitations/{invitation.id}"
    admin_email = _system_admin_email()

    if language == "pl":
        subject = f"Zaproszenie {invitation.company_name} wygasa za {days_before} dni"
        plain_message = dedent(
            f"""
            Zaproszenie dla {invitation.company_name} ({invitation.email}) wygasa za {days_before} dni i nie zostało jeszcze zaakceptowane.

            Szczegóły zaproszenia:
            {invitation_link}
            """
        ).strip()
    else:
        subject = f"Invitation for {invitation.company_name} expires in {days_before} days"
        plain_message = dedent(
            f"""
            The invitation for {invitation.company_name} ({invitation.email}) expires in {days_before} days and has not been accepted yet.

            Invitation details:
            {invitation_link}
            """
        ).strip()

    _send_html_email(
        subject=subject,
        plain_message=plain_message,
        template_name=f"emails/invitation_expiry_staff_{language}.html",
        context={
            "company_name": invitation.company_name,
            "invitee_email": invitation.email,
            "days_before": days_before,
            "invitation_link": invitation_link,
            "logo_url": _logo_url(),
            "default_email": admin_email,
        },
        to_email=staff.email,
    )
    return True


def _resolve_company_notification_locale_fields(notification: CompanyNotification, language: str) -> dict:
    if language == "en":
        title = (notification.title_en or "").strip() or notification.title
        heading = (notification.heading_en or "").strip() or notification.heading
        body = (notification.body_en or "").strip() or notification.body
        raw_actions = (
            notification.actions_en
            if notification.actions_en
            else (notification.actions or [])
        )
    else:
        title = notification.title
        heading = notification.heading
        body = notification.body
        raw_actions = notification.actions or []

    actions = []
    frontend_base = (settings.FRONTEND_BASE_URL or "").rstrip("/")
    for entry in raw_actions:
        if not isinstance(entry, dict):
            continue
        label = str(entry.get("label") or "").strip()
        url = str(entry.get("url") or "").strip()
        if not label or not url or url == "#":
            continue
        lowered = url.lower()
        if url.startswith("/") and not url.startswith("//"):
            url = f"{frontend_base}{url}"
        elif not (lowered.startswith("https://") or lowered.startswith("http://")):
            logger.warning(
                "Skipping unsafe notification action URL for notification=%s: %r",
                getattr(notification, "id", None),
                url,
            )
            continue
        actions.append({"label": label, "url": url})

    return {
        "title": title,
        "heading": heading,
        "body": body,
        "actions": actions,
    }


def send_company_notification_email_once(notification: CompanyNotification, company) -> str:
    """Send a notification email at most once per (notification, company). Returns 'sent', 'skipped', or 'failed'."""
    if not notification or not company or not notification.is_active:
        return "skipped"

    representative = getattr(company, "representative", None)
    recipient_email = (getattr(representative, "email", None) or getattr(company, "email", None) or "").strip()
    if not recipient_email:
        return "skipped"

    fallback_lang = getattr(company, "language", None) or "pl"
    language = _user_language(representative, fallback=fallback_lang) if representative else (
        fallback_lang if fallback_lang in ("en", "pl") else "pl"
    )

    localized = _resolve_company_notification_locale_fields(notification, language)
    dashboard_link = f"{(settings.FRONTEND_BASE_URL or '').rstrip('/')}/panel/exhibitor"
    fr_resp = getattr(company, "fr_resp", None)
    staff_email = (getattr(fr_resp, "email", None) or "").strip() or None
    default_email = _general_contact_email()

    subject = f"{localized['title']} - ITP System"
    lines = []
    if language == "en":
        lines.append(f"You have a new notification in the ITP system for {company.name}:")
    else:
        lines.append(f"Pojawiło się nowe powiadomienie w systemie ITP dla firmy {company.name}:")
    lines.append("")
    if localized["heading"]:
        lines.append(localized["heading"])
        lines.append("")
    lines.append(localized["body"])
    if localized["actions"]:
        lines.append("")
        for action in localized["actions"]:
            lines.append(f"{action['label']}: {action['url']}")
    lines.append("")
    if language == "en":
        lines.append(f"Open Exhibitor Panel: {dashboard_link}")
    else:
        lines.append(f"Otwórz panel wystawcy: {dashboard_link}")
    plain_message = "\n".join(lines)

    with transaction.atomic():
        state, _ = CompanyNotificationState.objects.select_for_update().get_or_create(
            notification=notification,
            company=company,
        )
        if state.email_sent_at is not None:
            return "skipped"

        try:
            _send_html_email(
                subject=subject,
                plain_message=plain_message,
                template_name=f"emails/company_notification_{language}.html",
                context={
                    "company_name": company.name,
                    "title": localized["title"],
                    "heading": localized["heading"],
                    "body": localized["body"],
                    "actions": localized["actions"],
                    "dashboard_link": dashboard_link,
                    "logo_url": _logo_url(),
                    "staff_email": staff_email,
                    "default_email": default_email,
                },
                to_email=recipient_email,
            )
        except Exception:
            logger.error(
                "Failed to send company notification email (notification=%s, company=%s)",
                notification.id,
                company.id,
                exc_info=True,
            )
            return "failed"

        state.email_sent_at = timezone.now()
        state.save(update_fields=["email_sent_at", "updated_at"])
        return "sent"


def send_company_notification_emails_for_notification(notification: CompanyNotification) -> dict:
    stats = {"sent": 0, "skipped": 0, "failed": 0}
    recipients = notification.get_recipient_companies().select_related("representative", "fr_resp")
    for company in recipients:
        result = send_company_notification_email_once(notification, company)
        stats[result] = stats.get(result, 0) + 1
    return stats


def send_auto_company_notification_emails_for_new_company(company) -> dict:
    stats = {"sent": 0, "skipped": 0, "failed": 0}
    if company is None:
        return stats
    notifications = CompanyNotification.objects.filter(
        is_active=True,
        include_future_companies=True,
        send_email=True,
    ).order_by("auto_send_order", "created_at", "id")
    for notif in notifications:
        if not notif.applies_to_company(company):
            continue
        result = send_company_notification_email_once(notif, company)
        stats[result] = stats.get(result, 0) + 1
    return stats


STAND_SIZE_LABELS = {
    "podstawowy": "4m²",
    "standardowy": "6m²",
    "rozszerzony": "8m²",
    "12m2": "12m²",
}


def create_system_company_notification(
    company,
    *,
    title: str,
    heading: str = "",
    body: str,
    actions: list[dict] | None = None,
    title_en: str = "",
    heading_en: str = "",
    body_en: str = "",
    actions_en: list[dict] | None = None,
    show_popup: bool = False,
    created_by=None,
    email_sent: bool = False,
) -> CompanyNotification:
    notif = CompanyNotification.objects.create(
        title=title,
        heading=heading,
        body=body,
        actions=actions or [],
        title_en=title_en,
        heading_en=heading_en,
        body_en=body_en,
        actions_en=actions_en or [],
        target_mode=CompanyNotification.TARGET_COMPANIES,
        target_statuses=[],
        include_future_companies=False,
        lock_seconds=0,
        send_email=False,
        is_active=True,
        show_popup=show_popup,
        is_system=True,
        created_by=created_by,
    )
    notif.target_companies.set([company])
    if email_sent:
        CompanyNotificationState.objects.get_or_create(
            notification=notif,
            company=company,
            defaults={"email_sent_at": timezone.now()},
        )
    return notif


def create_stand_assignment_system_notification(
    company,
    *,
    created_by=None,
    email_sent: bool = False,
) -> CompanyNotification:
    from companies.models import Stand

    day1_stand = Stand.objects.filter(company=company, day="day1").first()
    day2_stand = Stand.objects.filter(company=company, day="day2").first()
    sys_settings = Settings.get_settings()
    day1_pl = sys_settings.get_day1_display_pl()
    day2_pl = sys_settings.get_day2_display_pl()
    day1_en = sys_settings.get_day1_display_en()
    day2_en = sys_settings.get_day2_display_en()

    pl_lines = []
    en_lines = []
    if day1_stand:
        size_label = STAND_SIZE_LABELS.get(day1_stand.stand_size, day1_stand.stand_size)
        pl_lines.append(
            f"Stoisko dzień 1 ({day1_pl}): {day1_stand.stand_number} ({size_label})"
        )
        en_lines.append(
            f"Day 1 Stand ({day1_en}): {day1_stand.stand_number} ({size_label})"
        )
    if day2_stand:
        size_label = STAND_SIZE_LABELS.get(day2_stand.stand_size, day2_stand.stand_size)
        pl_lines.append(
            f"Stoisko dzień 2 ({day2_pl}): {day2_stand.stand_number} ({size_label})"
        )
        en_lines.append(
            f"Day 2 Stand ({day2_en}): {day2_stand.stand_number} ({size_label})"
        )

    if not pl_lines:
        body_pl = "Przypisania stoisk dla Państwa firmy zostały usunięte."
        body_en = "Stand assignments for your company have been removed."
    else:
        body_pl = "\n".join(pl_lines)
        body_en = "\n".join(en_lines)

    return create_system_company_notification(
        company,
        title="Aktualizacja przypisania stoiska",
        heading="Przypisanie stoiska zostało zaktualizowane",
        body=body_pl,
        actions=[{"label": "Zobacz mapę", "url": "/panel/exhibitor/map"}],
        title_en="Stand Assignment Update",
        heading_en="Your stand assignment has been updated",
        body_en=body_en,
        actions_en=[{"label": "View map", "url": "/panel/exhibitor/map"}],
        show_popup=True,
        created_by=created_by,
        email_sent=email_sent,
    )


def create_stage_rejected_system_notification(
    company,
    stage_num: int,
    comment: str = "",
    *,
    created_by=None,
    email_sent: bool = False,
) -> CompanyNotification:
    from companies.fire_cert_deadline import public_feedback_comment

    display_comment = public_feedback_comment(comment)
    stage_pl = STAGE_NAMES.get(stage_num, {}).get("pl", f"Etap {stage_num}")
    stage_en = STAGE_NAMES.get(stage_num, {}).get("en", f"Stage {stage_num}")

    body_pl = (
        f"{stage_pl} wymaga poprawek przed akceptacją. Prosimy o sprawdzenie uwag i ponowne przesłanie formularza."
    )
    body_en = (
        f"{stage_en} requires corrections before it can be accepted. Please review the feedback and resubmit the form."
    )
    if display_comment:
        body_pl = f"{body_pl}\n\nUwagi zespołu:\n{display_comment}"
        body_en = f"{body_en}\n\nStaff feedback:\n{display_comment}"

    return create_system_company_notification(
        company,
        title=f"Etap {stage_num} wymaga poprawek",
        heading=stage_pl,
        body=body_pl,
        actions=[
            {
                "label": f"Przejdź do etapu {stage_num}",
                "url": f"/panel/exhibitor/forms?stage={stage_num}",
            }
        ],
        title_en=f"Stage {stage_num} Requires Corrections",
        heading_en=stage_en,
        body_en=body_en,
        actions_en=[
            {
                "label": f"Go to Stage {stage_num}",
                "url": f"/panel/exhibitor/forms?stage={stage_num}",
            }
        ],
        show_popup=True,
        created_by=created_by,
        email_sent=email_sent,
    )


def create_stage_accepted_system_notification(
    company,
    stage_num: int,
    comment: str = "",
    *,
    created_by=None,
    email_sent: bool = False,
) -> CompanyNotification:
    from companies.fire_cert_deadline import public_feedback_comment

    display_comment = public_feedback_comment(comment)
    stage_pl = STAGE_NAMES.get(stage_num, {}).get("pl", f"Etap {stage_num}")
    stage_en = STAGE_NAMES.get(stage_num, {}).get("en", f"Stage {stage_num}")

    body_pl = f"{stage_pl} został zaakceptowany przez nasz zespół."
    body_en = f"{stage_en} has been accepted by our staff."
    if display_comment:
        body_pl = f"{body_pl}\n\nKomentarz zespołu:\n{display_comment}"
        body_en = f"{body_en}\n\nStaff comment:\n{display_comment}"

    return create_system_company_notification(
        company,
        title=f"Etap {stage_num} zaakceptowany",
        heading=stage_pl,
        body=body_pl,
        actions=[
            {
                "label": "Otwórz formularze",
                "url": f"/panel/exhibitor/forms?stage={stage_num}",
            }
        ],
        title_en=f"Stage {stage_num} Accepted",
        heading_en=stage_en,
        body_en=body_en,
        actions_en=[
            {
                "label": "Open forms",
                "url": f"/panel/exhibitor/forms?stage={stage_num}",
            }
        ],
        show_popup=False,
        created_by=created_by,
        email_sent=email_sent,
    )


def create_stage_reminder_system_notification(
    company,
    stage_num: int,
    *,
    created_by=None,
    email_sent: bool = False,
) -> CompanyNotification:
    stage_pl = STAGE_NAMES.get(stage_num, {}).get("pl", f"Etap {stage_num}")
    stage_en = STAGE_NAMES.get(stage_num, {}).get("en", f"Stage {stage_num}")

    body_pl = (
        f"Przypominamy, że {stage_pl} nie został jeszcze uzupełniony. "
        "Prosimy o dokończenie tego etapu jak najszybciej."
    )
    body_en = (
        f"This is a reminder that {stage_en} has not yet been completed. "
        "Please complete this stage as soon as possible."
    )

    return create_system_company_notification(
        company,
        title=f"Przypomnienie: Uzupełnij etap {stage_num}",
        heading=stage_pl,
        body=body_pl,
        actions=[
            {
                "label": f"Uzupełnij etap {stage_num}",
                "url": f"/panel/exhibitor/forms?stage={stage_num}",
            }
        ],
        title_en=f"Reminder: Complete Stage {stage_num}",
        heading_en=stage_en,
        body_en=body_en,
        actions_en=[
            {
                "label": f"Complete Stage {stage_num}",
                "url": f"/panel/exhibitor/forms?stage={stage_num}",
            }
        ],
        show_popup=False,
        created_by=created_by,
        email_sent=email_sent,
    )


CATALOGUE_PUBLIC_URL = "https://targipracy.org.pl/catalogue"


def create_website_published_system_notification(
    company,
    *,
    catalogue_url: str = CATALOGUE_PUBLIC_URL,
    created_by=None,
    email_sent: bool = False,
) -> CompanyNotification:
    return create_system_company_notification(
        company,
        title="Wizytówka firmy opublikowana na stronie",
        heading="Karta firmy i oferty pracy są już widoczne w katalogu",
        body=(
            "Wizytówka Państwa firmy oraz przesłane oferty pracy zostały opublikowane "
            "w katalogu wystawców na stronie Inżynierskich Targów Pracy."
        ),
        actions=[{"label": "Zobacz katalog", "url": catalogue_url}],
        title_en="Company Profile Published on Website",
        heading_en="Your company card and job offers are now live in the catalogue",
        body_en=(
            "Your company profile and submitted job offers have been published "
            "in the exhibitor catalogue on the Engineering Job Fair website."
        ),
        actions_en=[{"label": "View catalogue", "url": catalogue_url}],
        show_popup=False,
        created_by=created_by,
        email_sent=email_sent,
    )


def send_website_published_email(
    company,
    *,
    catalogue_url: str = CATALOGUE_PUBLIC_URL,
) -> bool:
    representative = getattr(company, "representative", None)
    recipient_email = (
        getattr(representative, "email", None)
        or getattr(company, "email", None)
        or ""
    ).strip()
    if not recipient_email:
        return False

    fallback_lang = getattr(company, "language", None) or "pl"
    language = (
        _user_language(representative, fallback=fallback_lang)
        if representative
        else (fallback_lang if fallback_lang in ("en", "pl") else "pl")
    )

    if language == "en":
        title = "Company Profile Published on Website"
        heading = "Your company card and job offers are now live in the catalogue"
        body = (
            "Your company profile and submitted job offers have been published "
            "in the exhibitor catalogue on the Engineering Job Fair website."
        )
        actions = [{"label": "View catalogue", "url": catalogue_url}]
        intro = f"Your company profile for {company.name} is now live in the ITP exhibitor catalogue:"
        panel_label = "Open Exhibitor Panel"
    else:
        title = "Wizytówka firmy opublikowana na stronie"
        heading = "Karta firmy i oferty pracy są już widoczne w katalogu"
        body = (
            "Wizytówka Państwa firmy oraz przesłane oferty pracy zostały opublikowane "
            "w katalogu wystawców na stronie Inżynierskich Targów Pracy."
        )
        actions = [{"label": "Zobacz katalog", "url": catalogue_url}]
        intro = f"Wizytówka firmy {company.name} została opublikowana w katalogu wystawców ITP:"
        panel_label = "Otwórz panel wystawcy"

    dashboard_link = f"{(settings.FRONTEND_BASE_URL or '').rstrip('/')}/panel/exhibitor"
    fr_resp = getattr(company, "fr_resp", None)
    staff_email = (getattr(fr_resp, "email", None) or "").strip() or None
    default_email = _general_contact_email()
    subject = f"{title} - ITP System"
    plain_message = (
        f"{intro}\n\n"
        f"{heading}\n\n"
        f"{body}\n\n"
        f"{actions[0]['label']}: {catalogue_url}\n\n"
        f"{panel_label}: {dashboard_link}"
    )

    _send_html_email(
        subject=subject,
        plain_message=plain_message,
        template_name=f"emails/company_notification_{language}.html",
        context={
            "company_name": company.name,
            "title": title,
            "heading": heading,
            "body": body,
            "actions": actions,
            "dashboard_link": dashboard_link,
            "logo_url": _logo_url(),
            "staff_email": staff_email,
            "default_email": default_email,
        },
        to_email=recipient_email,
    )
    return True
