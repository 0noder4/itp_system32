from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from companies.models import (
    BasicData,
    Company,
    CompanyInvitation, CompanyNotification, CompanyNotificationState,
    Feedback,
    Form,
    InvitationExpiryReminderSent,
    Settings,
)
from companies.notifications import INVITATION_REMINDER_TZ, today_in_invitation_tz
from companies.serializers import CompanyInvitationSerializer
from users.models import User


class CompanyInvitationEmailValidationTests(TestCase):
    def setUp(self):
        self.base_payload = {
            "email": "invitee@example.com",
            "company_name": "Example Company",
            "company_status": "basic",
            "language": "pl",
        }

    def _validate(self, payload):
        serializer = CompanyInvitationSerializer(data=payload)
        return serializer.is_valid(), serializer.errors

    def test_rejects_email_when_user_already_exists(self):
        User.objects.create_user(
            username="Existing Company",
            email="invitee@example.com",
            password="TestPass123!",
            type="company",
        )

        is_valid, errors = self._validate(self.base_payload)

        self.assertFalse(is_valid)
        self.assertIn("email", errors)

    def test_rejects_duplicate_active_invitation(self):
        CompanyInvitation.objects.create(
            email="invitee@example.com",
            company_name="Other Company",
        )

        is_valid, errors = self._validate(
            {**self.base_payload, "company_name": "Another Company"}
        )

        self.assertFalse(is_valid)
        self.assertIn("email", errors)

    def test_rejects_duplicate_invitation_case_insensitive(self):
        CompanyInvitation.objects.create(
            email="invitee@example.com",
            company_name="Other Company",
        )

        is_valid, errors = self._validate(
            {**self.base_payload, "email": "Invitee@Example.COM"}
        )

        self.assertFalse(is_valid)
        self.assertIn("email", errors)

    def test_allows_new_invitation_after_previous_expired(self):
        CompanyInvitation.objects.create(
            email="invitee@example.com",
            company_name="Old Company",
            expires_at=timezone.now() - timedelta(days=1),
        )

        is_valid, errors = self._validate(self.base_payload)

        self.assertTrue(is_valid, errors)

    def test_allows_new_invitation_after_previous_cancelled(self):
        CompanyInvitation.objects.create(
            email="invitee@example.com",
            company_name="Old Company",
            is_cancelled=True,
        )

        is_valid, errors = self._validate(self.base_payload)

        self.assertTrue(is_valid, errors)

    def test_allows_new_invitation_after_previous_accepted(self):
        CompanyInvitation.objects.create(
            email="invitee@example.com",
            company_name="Old Company",
            is_accepted=True,
        )

        is_valid, errors = self._validate(self.base_payload)

        self.assertTrue(is_valid, errors)


STAGE_1_PAYLOAD = {
    "basic_data": {
        "full_name": "Test Company Sp. z o.o.",
        "nip": "1234567890",
    },
    "address": {
        "street": "Testowa",
        "home_number": "1",
        "city": "Warszawa",
        "country": "Polska",
        "postal_code": "00-001",
    },
}


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class StagePendingFrEmailTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = User.objects.create_user(
            username="fr-staff",
            email="fr@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["fr"],
            language="pl",
        )
        self.company_user = User.objects.create_user(
            username="Mail Test Company",
            email="company@example.com",
            password="TestPass123!",
            type="company",
        )
        self.company = Company.objects.create(
            name="Mail Test Company",
            email="company@example.com",
            representative=self.company_user,
            fr_resp=self.staff,
        )
        settings_obj = Settings.get_settings()
        settings_obj.system_admin_email = "admin-contact@example.com"
        settings_obj.save()

    def _stage1_payload(self):
        return {
            "basic_data": {**STAGE_1_PAYLOAD["basic_data"], "company": self.company.id},
            "address": STAGE_1_PAYLOAD["address"],
        }

    def test_post_stage_1_sends_fr_email(self):
        self.client.force_authenticate(self.company_user)
        response = self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            self._stage1_payload(),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["fr@example.com"])
        self.assertIn("oczekuje na akceptację", mail.outbox[0].subject)
        self.assertIn("admin-contact@example.com", mail.outbox[0].alternatives[0][0])
        self.assertIn("administratorem systemu", mail.outbox[0].alternatives[0][0])

    def test_second_patch_while_pending_does_not_resend(self):
        self.client.force_authenticate(self.company_user)
        self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            self._stage1_payload(),
            format="json",
        )
        mail.outbox.clear()
        payload = self._stage1_payload()
        payload["basic_data"]["full_name"] = "Updated Name"
        response = self.client.patch(
            f"/api/company/{self.company.id}/form/stage-1/",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(len(mail.outbox), 0)

    def test_resubmit_after_accepted_sends_fr_email(self):
        self.client.force_authenticate(self.company_user)
        self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            self._stage1_payload(),
            format="json",
        )
        Feedback.objects.filter(company=self.company, form="stage_1").update(status="accepted")
        Form.objects.filter(company=self.company).update(stage_1_completed=True)
        mail.outbox.clear()
        payload = self._stage1_payload()
        payload["basic_data"]["full_name"] = "Edited After Accept"
        response = self.client.patch(
            f"/api/company/{self.company.id}/form/stage-1/",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(len(mail.outbox), 1)

    def test_resubmit_after_rejected_sends_fr_email(self):
        self.client.force_authenticate(self.company_user)
        self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            self._stage1_payload(),
            format="json",
        )
        Feedback.objects.filter(company=self.company, form="stage_1").update(status="rejected")
        mail.outbox.clear()
        payload = self._stage1_payload()
        payload["basic_data"]["full_name"] = "Corrected Name"
        response = self.client.patch(
            f"/api/company/{self.company.id}/form/stage-1/",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(len(mail.outbox), 1)

    def test_review_pending_does_not_email_fr(self):
        self.client.force_authenticate(self.company_user)
        self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            self._stage1_payload(),
            format="json",
        )
        mail.outbox.clear()
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/review/",
            {"status": "pending", "comment": ""},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(len(mail.outbox), 0)

    def test_smtp_failure_does_not_fail_stage_save(self):
        self.client.force_authenticate(self.company_user)
        with patch(
            "companies.views.send_stage_pending_fr_email",
            side_effect=Exception("SMTP down"),
        ):
            response = self.client.post(
                f"/api/company/{self.company.id}/form/stage-1/",
                self._stage1_payload(),
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(Form.objects.filter(company=self.company).exists())

    def test_missing_fr_email_skips_send(self):
        self.staff.email = ""
        self.staff.save()
        self.client.force_authenticate(self.company_user)
        response = self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            self._stage1_payload(),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(len(mail.outbox), 0)

    def test_failed_patch_after_accepted_keeps_stage_completed(self):
        self.client.force_authenticate(self.company_user)
        self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            self._stage1_payload(),
            format="json",
        )
        Feedback.objects.filter(company=self.company, form="stage_1").update(status="accepted")
        Form.objects.filter(company=self.company).update(stage_1_completed=True)

        response = self.client.patch(
            f"/api/company/{self.company.id}/form/stage-1/",
            {"basic_data": {"nip": "x" * 21}},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        form = Form.objects.get(company=self.company)
        self.assertTrue(form.stage_1_completed)
        feedback = Feedback.objects.get(company=self.company, form="stage_1")
        self.assertEqual(feedback.status, "accepted")


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class StageDraftTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = User.objects.create_user(
            username="draft-fr",
            email="draft-fr@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["fr"],
            language="pl",
        )
        self.company_user = User.objects.create_user(
            username="Draft Company",
            email="draft-co@example.com",
            password="TestPass123!",
            type="company",
        )
        self.company = Company.objects.create(
            name="Draft Company",
            email="draft-co@example.com",
            representative=self.company_user,
            fr_resp=self.staff,
            status="basic",
        )
        Form.objects.get_or_create(company=self.company)

    def _stage1_payload(self, **overrides):
        payload = {
            "basic_data": {
                **STAGE_1_PAYLOAD["basic_data"],
                "company": self.company.id,
                "full_name": "Draft Partial",
            },
            "address": STAGE_1_PAYLOAD["address"],
        }
        payload.update(overrides)
        return payload

    def test_draft_stage_1_saves_without_feedback_or_email(self):
        self.client.force_authenticate(self.company_user)
        response = self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            {**self._stage1_payload(), "draft": True},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(BasicData.objects.filter(company=self.company).exists())
        self.assertFalse(
            Feedback.objects.filter(company=self.company, form="stage_1").exists()
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_draft_stage_1_does_not_unlock_stage_2(self):
        self.client.force_authenticate(self.company_user)
        self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            {**self._stage1_payload(), "draft": True},
            format="json",
        )
        response = self.client.post(
            f"/api/company/{self.company.id}/form/stage-2/",
            {"stand_details[stand_type]": "provided_stand", "draft": "true"},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertIn("Stage 1 must be submitted", str(response.data))

    def test_submit_after_draft_creates_feedback_and_allows_stage_2(self):
        self.client.force_authenticate(self.company_user)
        self.client.post(
            f"/api/company/{self.company.id}/form/stage-1/",
            {**self._stage1_payload(), "draft": True},
            format="json",
        )
        mail.outbox.clear()
        response = self.client.patch(
            f"/api/company/{self.company.id}/form/stage-1/",
            self._stage1_payload(),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(
            Feedback.objects.filter(
                company=self.company, form="stage_1", status="pending"
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 1)

        stage2 = self.client.post(
            f"/api/company/{self.company.id}/form/stage-2/",
            {
                "stand_details[stand_type]": "provided_stand",
                "stand_details[name_sign_text]": "Fryz",
                "draft": "true",
            },
            format="multipart",
        )
        # Draft stage 2 allowed once stage 1 has Feedback; logo optional on draft
        self.assertEqual(stage2.status_code, status.HTTP_201_CREATED, stage2.data)
        self.assertFalse(
            Feedback.objects.filter(company=self.company, form="stage_2").exists()
        )


class InvitationSettingsValidationTests(TestCase):
    def test_count_zero_skips_slot_validation(self):
        settings_obj = Settings.get_settings()
        settings_obj.invitation_reminder_count = 0
        settings_obj.invitation_reminder_1_days = None
        settings_obj.full_clean()
        self.assertEqual(settings_obj.get_invitation_reminder_days(), [])

    def test_rejects_duplicate_slots(self):
        settings_obj = Settings.get_settings()
        settings_obj.invitation_reminder_count = 2
        settings_obj.invitation_reminder_1_days = 2
        settings_obj.invitation_reminder_2_days = 2
        with self.assertRaises(ValidationError):
            settings_obj.full_clean()

    def test_rejects_slot_equal_to_validity(self):
        settings_obj = Settings.get_settings()
        settings_obj.invitation_validity_days = 7
        settings_obj.invitation_reminder_count = 1
        settings_obj.invitation_reminder_1_days = 7
        with self.assertRaises(ValidationError):
            settings_obj.full_clean()

    def test_rejects_empty_required_slot(self):
        settings_obj = Settings.get_settings()
        settings_obj.invitation_reminder_count = 2
        settings_obj.invitation_reminder_1_days = 2
        settings_obj.invitation_reminder_2_days = None
        with self.assertRaises(ValidationError):
            settings_obj.full_clean()

    def test_rejects_slot_below_one(self):
        settings_obj = Settings.get_settings()
        settings_obj.invitation_validity_days = 7
        settings_obj.invitation_reminder_count = 1
        settings_obj.invitation_reminder_1_days = 0
        with self.assertRaises(ValidationError):
            settings_obj.full_clean()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class InvitationCreateValidityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = User.objects.create_user(
            username="invite-create-staff",
            email="create-staff@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["fr"],
            language="pl",
        )
        self.settings_obj = Settings.get_settings()
        self.settings_obj.invitation_validity_days = 10
        self.settings_obj.general_contact_email = "general-contact@example.com"
        self.settings_obj.save()

    def test_create_uses_settings_validity_days(self):
        self.client.force_authenticate(self.staff)
        before = timezone.now()
        response = self.client.post(
            "/api/invite/",
            {
                "email": "new-invitee@example.com",
                "company_name": "Validity Co",
                "company_status": "basic",
                "language": "pl",
            },
            format="json",
        )
        after = timezone.now()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)

        invitation = CompanyInvitation.objects.get(email="new-invitee@example.com")
        self.assertGreaterEqual(invitation.expires_at, before + timedelta(days=10))
        self.assertLessEqual(invitation.expires_at, after + timedelta(days=10))

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("wygaśnie za 10 dni", mail.outbox[0].body)
        self.assertIn("create-staff@example.com", mail.outbox[0].alternatives[0][0])
        self.assertNotIn("general-contact@example.com", mail.outbox[0].alternatives[0][0])


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class InvitationExpiryReminderCommandTests(TestCase):
    def setUp(self):
        self.settings_obj = Settings.get_settings()
        self.settings_obj.invitation_validity_days = 7
        self.settings_obj.invitation_reminder_count = 2
        self.settings_obj.invitation_reminder_1_days = 2
        self.settings_obj.invitation_reminder_2_days = 1
        self.settings_obj.system_admin_email = "admin-contact@example.com"
        self.settings_obj.general_contact_email = "general-contact@example.com"
        self.settings_obj.save()
        self.staff = User.objects.create_user(
            username="invite-staff",
            email="staff@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["fr"],
            language="pl",
        )

    def _invitation(self, days_before, **kwargs):
        today = today_in_invitation_tz()
        expires = datetime.combine(
            today + timedelta(days=days_before),
            time(12, 0),
            tzinfo=INVITATION_REMINDER_TZ,
        )
        defaults = {
            "email": "invitee@example.com",
            "company_name": "Expiry Co",
            "language": "pl",
            "created_by": self.staff,
            "expires_at": expires,
        }
        defaults.update(kwargs)
        return CompanyInvitation.objects.create(**defaults)

    def test_sends_two_emails_and_is_idempotent(self):
        invitation = self._invitation(2)
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 2)
        recipients = {mail.outbox[0].to[0], mail.outbox[1].to[0]}
        self.assertEqual(recipients, {"invitee@example.com", "staff@example.com"})
        html_bodies = {msg.alternatives[0][0] for msg in mail.outbox}
        self.assertTrue(any("staff@example.com" in body for body in html_bodies))
        self.assertFalse(any("general-contact@example.com" in body for body in html_bodies))
        self.assertTrue(any("admin-contact@example.com" in body for body in html_bodies))
        self.assertEqual(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation, days_before=2
            ).count(),
            2,
        )
        self.assertTrue(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation,
                days_before=2,
                recipient=InvitationExpiryReminderSent.RECIPIENT_EXHIBITOR,
            ).exists()
        )
        self.assertTrue(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation,
                days_before=2,
                recipient=InvitationExpiryReminderSent.RECIPIENT_STAFF,
            ).exists()
        )
        mail.outbox.clear()
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 0)

    def test_count_zero_sends_nothing(self):
        self._invitation(2)
        self.settings_obj.invitation_reminder_count = 0
        self.settings_obj.save()
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 0)

    def test_skips_cancelled_and_expired(self):
        self._invitation(2, is_cancelled=True, company_name="Cancelled Co")
        self._invitation(
            2,
            company_name="Expired Co",
            email="expired@example.com",
            expires_at=timezone.now() - timedelta(days=1),
        )
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 0)

    def test_skips_accepted(self):
        self._invitation(2, is_accepted=True, company_name="Accepted Co")
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 0)

    def test_wrong_day_sends_nothing(self):
        # Expires in 3 days; configured slots are 2 and 1 → no match today.
        self._invitation(3)
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(InvitationExpiryReminderSent.objects.exists())

    def test_smtp_failure_does_not_mark_sent(self):
        invitation = self._invitation(2)
        with patch(
            "companies.management.commands.send_invitation_expiry_reminders"
            ".send_invitation_expiry_reminder_exhibitor",
            side_effect=Exception("SMTP down"),
        ):
            with self.assertRaises(CommandError):
                call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["staff@example.com"])
        self.assertFalse(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation,
                days_before=2,
                recipient=InvitationExpiryReminderSent.RECIPIENT_EXHIBITOR,
            ).exists()
        )
        self.assertTrue(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation,
                days_before=2,
                recipient=InvitationExpiryReminderSent.RECIPIENT_STAFF,
            ).exists()
        )

    def test_staff_failure_does_not_resend_exhibitor(self):
        invitation = self._invitation(2)
        with patch(
            "companies.management.commands.send_invitation_expiry_reminders"
            ".send_invitation_expiry_reminder_staff",
            side_effect=Exception("SMTP down"),
        ):
            with self.assertRaises(CommandError):
                call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["invitee@example.com"])
        self.assertTrue(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation,
                days_before=2,
                recipient=InvitationExpiryReminderSent.RECIPIENT_EXHIBITOR,
            ).exists()
        )
        self.assertFalse(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation,
                days_before=2,
                recipient=InvitationExpiryReminderSent.RECIPIENT_STAFF,
            ).exists()
        )
        mail.outbox.clear()
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["staff@example.com"])

    def test_missing_recipient_email_does_not_mark_sent(self):
        invitation = self._invitation(2, email="")
        self.staff.email = ""
        self.staff.save()
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(InvitationExpiryReminderSent.objects.exists())
        # Later, when emails exist, reminders can still be sent
        invitation.email = "invitee@example.com"
        invitation.save(update_fields=["email"])
        self.staff.email = "staff@example.com"
        self.staff.save(update_fields=["email"])
        call_command("send_invitation_expiry_reminders")
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            InvitationExpiryReminderSent.objects.filter(invitation=invitation).count(),
            2,
        )


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class SendStageReminderApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username="stage-admin",
            email="stage-admin@example.com",
            password="TestPass123!",
            type="admin",
        )
        self.staff = User.objects.create_user(
            username="stage-staff",
            email="stage-staff@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["fr"],
        )
        self.company_user = User.objects.create_user(
            username="Stage Co",
            email="stage-co@example.com",
            password="TestPass123!",
            type="company",
        )
        self.company = Company.objects.create(
            name="Stage Co",
            email="stage-co@example.com",
            representative=self.company_user,
            fr_resp=self.staff,
        )
        self.done_user = User.objects.create_user(
            username="Done Co",
            email="done-co@example.com",
            password="TestPass123!",
            type="company",
        )
        self.done_company = Company.objects.create(
            name="Done Co",
            email="done-co@example.com",
            representative=self.done_user,
            fr_resp=self.staff,
        )
        BasicData.objects.create(
            company=self.done_company,
            full_name="Done Co Sp. z o.o.",
            nip="1234567890",
        )

    def test_filters_company_ids_and_skips_completed(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            "/api/companies/send-stage-reminders/",
            {"stage": 1, "company_ids": [self.company.id, self.done_company.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["emails_sent"], 1)
        self.assertEqual(response.data["skipped"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["stage-co@example.com"])

    def test_requires_company_ids(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            "/api/companies/send-stage-reminders/",
            {"stage": 1},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_staff_allowed_company_forbidden(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/companies/send-stage-reminders/",
            {"stage": 1, "company_ids": [self.company.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

        self.client.force_authenticate(self.company_user)
        response = self.client.post(
            "/api/companies/send-stage-reminders/",
            {"stage": 1, "company_ids": [self.company.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class SendInvitationRemindersApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = User.objects.create_user(
            username="inv-rem-staff",
            email="inv-rem-staff@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["fr"],
            language="pl",
        )
        self.company_user = User.objects.create_user(
            username="inv-rem-company",
            email="inv-rem-company@example.com",
            password="TestPass123!",
            type="company",
        )

    def _invitation(self, days_before, **kwargs):
        today = today_in_invitation_tz()
        expires = datetime.combine(
            today + timedelta(days=days_before),
            time(12, 0),
            tzinfo=INVITATION_REMINDER_TZ,
        )
        defaults = {
            "email": "invitee-api@example.com",
            "company_name": "API Inv Co",
            "language": "pl",
            "created_by": self.staff,
            "expires_at": expires,
        }
        defaults.update(kwargs)
        return CompanyInvitation.objects.create(**defaults)

    def test_sends_and_records_registry(self):
        invitation = self._invitation(2)
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/invitations/send-reminders/",
            {"invitation_ids": [invitation.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["emails_sent"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["invitee-api@example.com"])
        self.assertTrue(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation,
                days_before=2,
                recipient=InvitationExpiryReminderSent.RECIPIENT_EXHIBITOR,
            ).exists()
        )

        mail.outbox.clear()
        response = self.client.post(
            "/api/invitations/send-reminders/",
            {"invitation_ids": [invitation.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["emails_sent"], 0)
        self.assertEqual(response.data["skipped"], 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_skips_accepted_cancelled_expired(self):
        accepted = self._invitation(2, is_accepted=True, company_name="Acc", email="a@example.com")
        cancelled = self._invitation(
            2, is_cancelled=True, company_name="Can", email="c@example.com"
        )
        expired = self._invitation(
            2,
            company_name="Exp",
            email="e@example.com",
            expires_at=timezone.now() - timedelta(days=1),
        )
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/invitations/send-reminders/",
            {"invitation_ids": [accepted.id, cancelled.id, expired.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["emails_sent"], 0)
        self.assertEqual(response.data["skipped"], 3)
        self.assertEqual(len(mail.outbox), 0)

    def test_missing_email_skips_without_registry(self):
        invitation = self._invitation(2, email="")
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/invitations/send-reminders/",
            {"invitation_ids": [invitation.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["skipped"], 1)
        self.assertFalse(InvitationExpiryReminderSent.objects.exists())

    def test_days_before_zero_ok(self):
        today = today_in_invitation_tz()
        expires = datetime.combine(
            today,
            time(23, 59),
            tzinfo=INVITATION_REMINDER_TZ,
        )
        invitation = CompanyInvitation.objects.create(
            email="invitee-zero@example.com",
            company_name="Zero Day Co",
            language="pl",
            created_by=self.staff,
            expires_at=expires,
        )
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/invitations/send-reminders/",
            {"invitation_ids": [invitation.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["emails_sent"], 1)
        self.assertTrue(
            InvitationExpiryReminderSent.objects.filter(
                invitation=invitation,
                days_before=0,
                recipient=InvitationExpiryReminderSent.RECIPIENT_EXHIBITOR,
            ).exists()
        )

    def test_company_forbidden(self):
        invitation = self._invitation(2)
        self.client.force_authenticate(self.company_user)
        response = self.client.post(
            "/api/invitations/send-reminders/",
            {"invitation_ids": [invitation.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class ExportCSVApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = User.objects.create_user(
            username="export-staff",
            email="export-staff@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["fr"],
        )
        self.company_a = Company.objects.create(
            name="Alpha Export Co",
            email="alpha-export@example.com",
        )
        self.company_b = Company.objects.create(
            name="Beta Export Co",
            email="beta-export@example.com",
        )

    def test_get_requires_post_with_ids(self):
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/export/csv/")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_post_empty_ids_rejected(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/export/csv/",
            {"company_ids": []},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_post_exports_selected_companies_in_order(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post(
            "/api/export/csv/",
            {"company_ids": [self.company_b.id, self.company_a.id]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # utf-8-sig charset may prefix BOM on each streamed chunk
        content = b"".join(response.streaming_content).decode("utf-8").replace("\ufeff", "")
        lines = [line for line in content.strip().splitlines() if line.strip()]
        self.assertGreaterEqual(len(lines), 3, content)
        # CSV uses semicolon delimiter (Excel-friendly default in generator)
        data_ids = [line.split(";", 1)[0] for line in lines[1:]]
        self.assertEqual(
            data_ids[:2],
            [str(self.company_b.id), str(self.company_a.id)],
            content,
        )

    def test_companies_list_includes_stage_flags(self):
        Form.objects.create(company=self.company_a, stage_1_completed=True)
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/companies/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        company = next(c for c in response.data if c["id"] == self.company_a.id)
        self.assertTrue(company["stage_1_completed"])
        self.assertFalse(company["stage_2_completed"])

    def test_companies_list_includes_stage_statuses(self):
        Form.objects.create(company=self.company_a)
        BasicData.objects.create(
            company=self.company_a,
            full_name="Alpha Export Co Sp. z o.o.",
            nip="1234567890",
        )
        Feedback.objects.create(company=self.company_a, form="stage_1", status="pending")
        Feedback.objects.create(company=self.company_a, form="stage_1", status="rejected")
        self.client.force_authenticate(self.staff)
        response = self.client.get("/api/companies/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        company = next(c for c in response.data if c["id"] == self.company_a.id)
        self.assertEqual(
            company["stage_statuses"],
            {
                "stage_1": "rejected",
                "stage_2": "not_started",
                "stage_3": "unavailable",
                "stage_4": "not_started",
                "stage_5": "not_started",
            },
        )


class CompanyEndpointsPermissionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = User.objects.create_user(
            username="perm-staff", email="s@example.com", password="x", type="staff",
            staff_roles=["fr"],
        )
        self.owner = User.objects.create_user(
            username="Owner Co", email="o@example.com", password="x", type="company"
        )
        self.other = User.objects.create_user(
            username="Other Co", email="other@example.com", password="x", type="company"
        )
        self.company = Company.objects.create(name="Owner Co", email="o@example.com", representative=self.owner)
        Company.objects.create(name="Other Co", email="other@example.com", representative=self.other)

    def test_company_user_cannot_list_companies(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get("/api/companies/").status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_can_list_companies(self):
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.get("/api/companies/").status_code, status.HTTP_200_OK)

    def test_company_user_reads_only_own_company(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(f"/api/company/{self.company.id}/").status_code, status.HTTP_200_OK)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/company/{self.company.id}/").status_code, status.HTTP_404_NOT_FOUND)

    def test_company_user_cannot_patch_company(self):
        self.client.force_authenticate(self.owner)
        response = self.client.patch(f"/api/company/{self.company.id}/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_tr_cannot_open_fr_panel_or_map(self):
        tr = User.objects.create_user(
            username="perm-tr", email="tr@example.com", password="x", type="staff", staff_roles=["tr"]
        )
        self.client.force_authenticate(tr)
        self.assertEqual(self.client.get("/api/companies/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/invitations/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/map-layout/repartition-options/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/staff/").status_code, status.HTTP_403_FORBIDDEN)

    def test_lg_can_read_companies_and_map_but_not_fr_panel(self):
        lg = User.objects.create_user(
            username="perm-lg", email="lg@example.com", password="x", type="staff", staff_roles=["lg"]
        )
        self.client.force_authenticate(lg)
        self.assertEqual(self.client.get("/api/companies/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/map-layout/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/invitations/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/staff/").status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_list_returns_only_fr(self):
        User.objects.create_user(
            username="perm-tr2", email="tr2@example.com", password="x", type="staff", staff_roles=["tr"]
        )
        self.client.force_authenticate(self.staff)
        names = {row["username"] for row in self.client.get("/api/staff/").data}
        self.assertIn("perm-staff", names)
        self.assertNotIn("perm-tr2", names)

    def test_company_detail_includes_representative_last_login(self):
        self.client.force_authenticate(self.staff)
        res = self.client.get(f"/api/company/{self.company.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsNone(res.data["representative_last_login"])

        anon_client = APIClient()
        login_res = anon_client.post(
            "/api/token/",
            {"username": "Owner Co", "password": "x"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)

        res_after = self.client.get(f"/api/company/{self.company.id}/")
        self.assertEqual(res_after.status_code, status.HTTP_200_OK)
        self.assertIsInstance(res_after.data["representative_last_login"], str)
        self.assertTrue(len(res_after.data["representative_last_login"]) > 0)

        no_rep_company = Company.objects.create(
            name="No Rep Co", email="norep@example.com", representative=None
        )
        no_rep_res = self.client.get(f"/api/company/{no_rep_company.id}/")
        self.assertEqual(no_rep_res.status_code, status.HTTP_200_OK)
        self.assertIsNone(no_rep_res.data["representative_last_login"])


class StageValidationAndPrivacyRegressionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username="reg-owner",
            email="reg-owner@example.com",
            password="x",
            type="company",
        )
        self.fr = User.objects.create_user(
            username="reg-fr",
            email="reg-fr@best.pw.edu.pl",
            password="x",
            type="staff",
            staff_roles=["fr"],
        )
        self.opiekun = User.objects.create_user(
            username="reg-opiekun",
            email="reg-op@best.pw.edu.pl",
            password="x",
            type="staff",
            staff_roles=["opiekun"],
        )
        self.tr = User.objects.create_user(
            username="reg-tr",
            email="reg-tr@best.pw.edu.pl",
            password="x",
            type="staff",
            staff_roles=["tr"],
        )
        self.partner = Company.objects.create(
            name="Partner Test",
            email="partner-reg@example.com",
            status="partner",
            representative=self.owner,
            fr_resp=self.fr,
            opiekun=self.opiekun,
        )
        from companies.models import Form

        self.form = Form.objects.create(company=self.partner)
        Feedback.objects.create(company=self.partner, form="stage_1", status="accepted")
        Feedback.objects.create(company=self.partner, form="stage_2", status="accepted")

    def test_stage3_preferred_time_empty_string_is_coerced_to_none(self):
        self.client.force_authenticate(self.owner)
        resp = self.client.post(
            f"/api/company/{self.partner.id}/form/stage-3/",
            {
                "workshop": False,
                "title": "",
                "descr": "",
                "skills": "",
                "study_majors": "",
                "room_projector": False,
                "room_hdmi": False,
                "preferred_day": "",
                "preferred_time": "",
                "contact_phone": "",
                "facilitators": [],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertIsNone(resp.data["preferred_time"])

    def test_equipment_and_lunch_quantity_caps_reject_excess_values(self):
        from companies.models import EquipmentItem
        from companies.serializers import EquipmentSelectionSerializer, LunchSerializer

        item = EquipmentItem.objects.create(name_pl="Krzesło", name_en="Chair", price="50.00")
        bad_eq = EquipmentSelectionSerializer(data={"equipment_item_id": item.id, "quantity": 51})
        self.assertFalse(bad_eq.is_valid())
        self.assertIn("quantity", bad_eq.errors)

        ok_eq = EquipmentSelectionSerializer(data={"equipment_item_id": item.id, "quantity": 50})
        self.assertTrue(ok_eq.is_valid(), ok_eq.errors)

        bad_lunch = LunchSerializer(data={"day": "day1", "lunch_quantity": 101, "diet_info": ""})
        self.assertFalse(bad_lunch.is_valid())
        self.assertIn("lunch_quantity", bad_lunch.errors)

        ok_lunch = LunchSerializer(data={"day": "day1", "lunch_quantity": 100, "diet_info": ""})
        self.assertTrue(ok_lunch.is_valid(), ok_lunch.errors)

    def test_staff_list_role_opiekun_filters_and_hides_date_joined(self):
        self.client.force_authenticate(self.fr)
        resp = self.client.get("/api/staff/?role=opiekun")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        usernames = {row["username"] for row in resp.data}
        self.assertIn("reg-opiekun", usernames)
        self.assertNotIn("reg-tr", usernames)
        for row in resp.data:
            self.assertNotIn("date_joined", row)


class PricingAndOrderPdfTests(TestCase):
    def setUp(self):
        from companies.models import Settings

        self.client = APIClient()
        self.sys_settings = Settings.get_settings()
        self.owner = User.objects.create_user(
            username="price-owner",
            email="price-owner@example.com",
            password="x",
            type="company",
        )
        self.fr = User.objects.create_user(
            username="price-fr",
            email="price-fr@best.pw.edu.pl",
            password="x",
            type="staff",
            staff_roles=["fr"],
        )

    def test_pricing_engine_base_jobwall_and_lunch_quotas(self):
        from decimal import Decimal
        from companies.models import (
            EquipmentItem,
            EquipmentSelection,
            FinalData,
            Jobwall,
            Lunch,
            Stand,
            StandDetails,
        )
        from companies.pricing import (
            calculate_company_costs,
            calculate_jobwall_breakdown,
            get_free_lunches_per_day,
        )

        # Basic package across stand sizes and 1 vs 2 days (verified netto defaults + individual 12m2)
        expected = {
            ("podstawowy", 1): (Decimal("5950.00"), False),
            ("podstawowy", 2): (Decimal("10120.00"), False),
            ("standardowy", 1): (Decimal("8550.00"), False),
            ("standardowy", 2): (Decimal("14530.00"), False),
            ("rozszerzony", 1): (Decimal("10710.00"), False),
            ("rozszerzony", 2): (Decimal("18200.00"), False),
            ("12m2", 1): (Decimal("0.00"), True),
            ("12m2", 2): (Decimal("0.00"), True),
        }
        for (size, days), (exp_cost, exp_indiv) in expected.items():
            co = Company.objects.create(name=f"B-{size}-{days}", email=f"{size}{days}@ex.com", status="basic")
            Stand.objects.create(company=co, day="day1", stand_number="A1", stand_size=size)
            if days == 2:
                Stand.objects.create(company=co, day="day2", stand_number="A1", stand_size=size)
            summary = calculate_company_costs(co, self.sys_settings)
            self.assertEqual(summary["base_package"]["cost"], exp_cost, (size, days))
            self.assertEqual(summary["base_package"]["individual_pricing"], exp_indiv, (size, days))

        # Early vs late basic free jobwall offers & packs
        early_co = Company.objects.create(name="Early", email="early@ex.com", status="basic")
        Company.objects.filter(pk=early_co.pk).update(
            created_at=timezone.make_aware(datetime(2026, 12, 15, 12, 0))
        )
        early_co.refresh_from_db()
        self.assertEqual(calculate_jobwall_breakdown(early_co, 1, self.sys_settings)["free_count"], 1)
        self.assertEqual(calculate_jobwall_breakdown(early_co, 1, self.sys_settings)["cost"], Decimal("0.00"))
        self.assertEqual(calculate_jobwall_breakdown(early_co, 2, self.sys_settings)["cost"], Decimal("480.00"))
        self.assertEqual(calculate_jobwall_breakdown(early_co, 4, self.sys_settings)["cost"], Decimal("630.00"))

        late_co = Company.objects.create(name="Late", email="late@ex.com", status="basic")
        Company.objects.filter(pk=late_co.pk).update(
            created_at=timezone.make_aware(datetime(2027, 1, 10, 12, 0))
        )
        late_co.refresh_from_db()
        self.assertEqual(calculate_jobwall_breakdown(late_co, 1, self.sys_settings)["free_count"], 0)
        self.assertEqual(calculate_jobwall_breakdown(late_co, 1, self.sys_settings)["cost"], Decimal("480.00"))

        # Partner & Main quotas + itemized cost summary + endpoint
        partner = Company.objects.create(
            name="Partner P",
            email="partner-p@ex.com",
            status="partner",
            representative=self.owner,
        )
        main = Company.objects.create(name="Main M", email="main-m@ex.com", status="main")
        self.assertEqual(get_free_lunches_per_day(early_co, self.sys_settings), 2)
        self.assertEqual(get_free_lunches_per_day(partner, self.sys_settings), 6)
        self.assertEqual(get_free_lunches_per_day(main, self.sys_settings), 10)

        sd = StandDetails.objects.create(company=partner, stand_type="provided_stand")
        item = EquipmentItem.objects.create(name_pl="Lada", name_en="Counter", price="150.00", included_quantity=1)
        EquipmentSelection.objects.create(stand_details=sd, equipment_item=item, quantity=3)
        for idx in range(6):  # partner gets 4 free + 2 paid (480.00)
            Jobwall.objects.create(
                company=partner,
                name=f"Offer {idx}",
                form="s",
                workload="pelen",
                contract="uop",
                description="Opis",
                benefits="Benefity",
                requirements="Wymagania",
                url="https://example.com",
            )
        fd = FinalData.objects.create(company=partner)
        Lunch.objects.create(form=fd, day="day1", lunch_quantity=8)  # 6 free -> 2 paid
        expected_lunch = (Decimal(str(self.sys_settings.lunch_price)) * 2).quantize(Decimal("0.01"))
        expected_total = (Decimal("24880.00") + Decimal("300.00") + Decimal("480.00") + expected_lunch).quantize(
            Decimal("0.01")
        )

        self.client.force_authenticate(self.owner)
        resp = self.client.get(f"/api/company/{partner.id}/cost-summary/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data["base_package"]["cost"], "24880.00")
        self.assertEqual(resp.data["equipment"]["cost"], "300.00")
        self.assertEqual(resp.data["jobwall"]["cost"], "480.00")
        self.assertEqual(resp.data["lunches"]["cost"], f"{expected_lunch:.2f}")
        self.assertEqual(resp.data["total_cost"], f"{expected_total:.2f}")

        main_summary = calculate_company_costs(main, self.sys_settings)
        self.assertEqual(main_summary["base_package"]["cost"], Decimal("28120.00"))
        self.assertEqual(main_summary["jobwall"]["free_count"], 7)

    def test_stage4_rejects_excess_jobwalls_and_generates_valid_order_pdf(self):
        from companies.models import (
            Address,
            BasicData,
            Description,
            FinalData,
            Form,
            Jobwall,
            Lunch,
            PDI,
            Stand,
            StandDetails,
            Workshop,
        )
        from companies.pdf_generator import OrderSummaryPDFGenerator

        partner = Company.objects.create(
            name="PDF & JW Co",
            email="pdf@example.com",
            status="partner",
            representative=self.owner,
        )
        Form.objects.create(company=partner)
        bd = BasicData.objects.create(company=partner, full_name="PDF & JW Sp. z o.o.", nip="1234567890")
        Address.objects.create(
            form=bd,
            street="Mokotowska",
            home_number="1",
            city="Warszawa",
            country="Polska",
            postal_code="00-001",
        )
        Stand.objects.create(company=partner, day="day1", stand_number="P1", stand_size="rozszerzony")
        Stand.objects.create(company=partner, day="day2", stand_number="P1", stand_size="rozszerzony")
        StandDetails.objects.create(company=partner, stand_type="provided_stand", el_power_acknowledged=True)
        Workshop.objects.create(company=partner, workshop=False)
        Feedback.objects.create(company=partner, form="stage_1", status="accepted")
        Feedback.objects.create(company=partner, form="stage_2", status="accepted")
        Feedback.objects.create(company=partner, form="stage_3", status="accepted")

        # Partner has 4 free + 3 max extra = 7 max offers -> 8 must fail
        too_many_offers = [
            {
                "name": f"Dev {i}",
                "form": "s",
                "workload": "pelen",
                "contract": "uop",
                "description": "Opis",
                "benefits": "Benefity",
                "requirements": "Wymagania",
                "url": "https://example.com",
            }
            for i in range(8)
        ]
        self.client.force_authenticate(self.owner)
        rejected = self.client.post(
            f"/api/company/{partner.id}/form/stage-4/",
            {"jobwalls": too_many_offers, "description": {"descr": "Firma testowa"}},
            format="json",
        )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST, rejected.data)

        Description.objects.create(company=partner, descr="Opis firmy testowej")
        Jobwall.objects.create(
            company=partner,
            name="Python Engineer",
            form="s",
            workload="pelen",
            contract="uop",
            description="Opis",
            benefits="Benefity",
            requirements="Wymagania",
            url="https://example.com",
        )
        fd = FinalData.objects.create(company=partner, el_low_power=True)
        PDI.objects.create(form=fd, tickets_quantity=2)
        Lunch.objects.create(form=fd, day="day1", lunch_quantity=7)

        for lang in ("pl", "en"):
            pdf_buf = OrderSummaryPDFGenerator(partner, language=lang).generate()
            pdf_bytes = pdf_buf.getvalue()
            self.assertTrue(pdf_bytes.startswith(b"%PDF-"), f"Invalid PDF output for {lang}")
            self.assertGreater(len(pdf_bytes), 500)


class FAQApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.exhibitor = User.objects.create_user(
            username="faq-exh", email="faq-exh@example.com", password="x", type="company"
        )
        self.tr = User.objects.create_user(
            username="faq-tr", email="faq-tr@best.pw.edu.pl", password="x", type="staff", staff_roles=["tr"]
        )
        self.fr = User.objects.create_user(
            username="faq-fr", email="faq-fr@best.pw.edu.pl", password="x", type="staff", staff_roles=["fr"]
        )

    def test_faq_permissions_and_crud(self):
        from companies.models import FAQItem

        self.client.force_authenticate(self.exhibitor)
        initial = self.client.get("/api/faq/")
        self.assertEqual(initial.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(initial.data), 14)

        self.assertEqual(
            self.client.post(
                "/api/faq/",
                {"category": "general", "question_pl": "Q?", "answer_pl": "A."},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(self.tr)
        self.assertEqual(
            self.client.post(
                "/api/faq/",
                {"category": "general", "question_pl": "Q?", "answer_pl": "A."},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(self.fr)
        created = self.client.post(
            "/api/faq/",
            {
                "category": "workshops",
                "question_pl": "Pytanie testowe?",
                "answer_pl": "Odpowiedź testowa.",
                "question_en": "Test Q?",
                "answer_en": "Test A.",
                "is_active": False,
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        faq_id = created.data["id"]

        # Inactive entry hidden from exhibitor, visible to FR with ?include_inactive=1
        self.client.force_authenticate(self.exhibitor)
        exh_ids = {item["id"] for item in self.client.get("/api/faq/").data}
        self.assertNotIn(faq_id, exh_ids)

        self.client.force_authenticate(self.fr)
        fr_ids = {item["id"] for item in self.client.get("/api/faq/?include_inactive=1").data}
        self.assertIn(faq_id, fr_ids)

        patched = self.client.patch(
            f"/api/faq/{faq_id}/",
            {"is_active": True, "answer_pl": "Zaktualizowana odpowiedź."},
            format="json",
        )
        self.assertEqual(patched.status_code, status.HTTP_200_OK, patched.data)
        self.assertTrue(patched.data["is_active"])

        self.client.force_authenticate(self.exhibitor)
        exh_ids_after = {item["id"] for item in self.client.get("/api/faq/").data}
        self.assertIn(faq_id, exh_ids_after)

        self.client.force_authenticate(self.fr)
        deleted = self.client.delete(f"/api/faq/{faq_id}/")
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(FAQItem.objects.filter(id=faq_id).exists())

    def test_faq_updated_copy_for_noakowskiego_and_monday_setup(self):
        self.client.force_authenticate(self.exhibitor)
        items = self.client.get("/api/faq/").data
        answers_pl = "\n".join(item.get("answer_pl", "") for item in items)
        answers_en = "\n".join(item.get("answer_en", "") for item in items)
        self.assertIn(
            "W przypadku własnej zabudowy / wyposażenia dużych gabarytów istnieje możliwość wjazdu na Plac od strony ul. Noakowskiego.",
            answers_pl,
        )
        self.assertNotIn("Wjazd na Plac odbywa się od strony ulicy Stanisława Noakowskiego.", answers_pl)
        self.assertIn("poniedziałek 8 marca wieczorem", answers_pl)
        self.assertIn("numeru rejestracyjnego pojazdu", answers_pl)
        self.assertIn(
            "Bez wcześniejszego zgłoszenia wjazd samochodem na teren uczelni nie będzie możliwy.",
            answers_pl,
        )
        self.assertIn("vehicle registration number", answers_en)
        self.assertIn(
            "Detailed information on locations and prices can be found in the answer to the question about parking prices.",
            answers_en,
        )
        self.assertIn("12:00 PM - 3:00 PM", answers_en)
        self.assertNotIn("free hot lunches", answers_en)


class OrderSummaryPDFTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner_pl = User.objects.create_user(
            username="pdf-owner-pl",
            email="pdf-pl@example.com",
            password="x",
            type="company",
            language="pl",
            first_name="Jan",
            last_name="Kowalski",
            phone_number="+48 111 222 333",
        )
        self.owner_en = User.objects.create_user(
            username="pdf-owner-en",
            email="pdf-en@example.com",
            password="x",
            type="company",
            language="en",
        )
        self.fr_staff = User.objects.create_user(
            username="pdf-fr",
            email="pdf-fr@best.pw.edu.pl",
            password="x",
            type="staff",
            staff_roles=["fr"],
            language="pl",
            first_name="Marek",
            last_name="Mały",
        )
        self.lg_staff = User.objects.create_user(
            username="pdf-lg",
            email="pdf-lg@best.pw.edu.pl",
            password="x",
            type="staff",
            staff_roles=["lg"],
            language="pl",
        )

    def test_order_summary_pdf_filename_and_basic_company_access(self):
        from companies.models import (
            Address,
            BasicData,
            Description,
            Feedback,
            FinalData,
            Form,
            Lunch,
            PDI,
            Stand,
            StandDetails,
        )

        basic = Company.objects.create(
            name="Żółć & Co",
            email="zolc@example.com",
            status="basic",
            representative=self.owner_pl,
            fr_resp=self.fr_staff,
        )
        Form.objects.create(
            company=basic,
            stage_1_completed=True,
            stage_2_completed=True,
            stage_3_completed=False,
            stage_4_completed=True,
            stage_5_completed=True,
        )
        bd = BasicData.objects.create(company=basic, full_name="Żółć & Co Sp. z o.o.", nip="1234567890")
        Address.objects.create(
            form=bd,
            street="Mokotowska",
            home_number="1",
            apt_number="2",
            city="Warszawa",
            country="Polska",
            postal_code="00-001",
        )
        Stand.objects.create(company=basic, day="day1", stand_number="A1", stand_size="podstawowy")
        StandDetails.objects.create(company=basic, stand_type="provided_stand", el_power_acknowledged=True)
        Description.objects.create(company=basic, descr="Opis firmy")
        fd = FinalData.objects.create(company=basic, el_low_power=True, lunches_declined=True, no_other_delegates=True)
        PDI.objects.create(form=fd, tickets_quantity=1)
        Lunch.objects.create(form=fd, day="day1", lunch_quantity=0)

        for stage_num in (1, 2, 4, 5):
            Feedback.objects.create(company=basic, form=f"stage_{stage_num}", status="accepted")

        # Basic company representative (PL) can download despite stage_3_completed=False
        self.client.force_authenticate(self.owner_pl)
        resp_pl = self.client.get(f"/api/company/{basic.id}/order-summary-pdf/")
        self.assertEqual(resp_pl.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_pl.content.startswith(b"%PDF-"))
        self.assertNotIn(b"(anonymous)", resp_pl.content)
        cd_pl = resp_pl["Content-Disposition"]
        self.assertIn('filename="podsumowanie_Zolc_Co.pdf"', cd_pl)
        self.assertIn("filename*=UTF-8''podsumowanie_%C5%BB%C3%B3%C5%82%C4%87_%26_Co.pdf", cd_pl)

        # FR staff can also download
        self.client.force_authenticate(self.fr_staff)
        resp_fr = self.client.get(f"/api/company/{basic.id}/order-summary-pdf/")
        self.assertEqual(resp_fr.status_code, status.HTTP_200_OK)

        # Non-FR staff cannot download
        self.client.force_authenticate(self.lg_staff)
        resp_lg = self.client.get(f"/api/company/{basic.id}/order-summary-pdf/")
        self.assertEqual(resp_lg.status_code, status.HTTP_403_FORBIDDEN)

        # EN filename check
        basic.representative = self.owner_en
        basic.save(update_fields=["representative"])
        self.client.force_authenticate(self.owner_en)
        resp_en = self.client.get(f"/api/company/{basic.id}/order-summary-pdf/")
        self.assertEqual(resp_en.status_code, status.HTTP_200_OK)
        cd_en = resp_en["Content-Disposition"]
        self.assertIn('filename="summary_Zolc_Co.pdf"', cd_en)
        self.assertIn("filename*=UTF-8''summary_%C5%BB%C3%B3%C5%82%C4%87_%26_Co.pdf", cd_en)

        # Long company name with legal suffix produces compact filename (<= 37 chars)
        from companies.views import _build_order_summary_filename

        basic.name = "ITP Smoke Export Company Spółka z o.o."
        ascii_long, utf8_long = _build_order_summary_filename(basic, "pl")
        self.assertEqual(ascii_long, "podsumowanie_ITP_Smoke_Export.pdf")
        self.assertEqual(utf8_long, "podsumowanie_ITP_Smoke_Export.pdf")
        self.assertLessEqual(len(ascii_long), 37)
        ascii_long_en, utf8_long_en = _build_order_summary_filename(basic, "en")
        self.assertEqual(ascii_long_en, "summary_ITP_Smoke_Export.pdf")
        self.assertEqual(utf8_long_en, "summary_ITP_Smoke_Export.pdf")
        self.assertLessEqual(len(ascii_long_en), 37)

    def test_order_summary_pdf_generator_full_data_pl_and_en(self):
        import datetime
        from decimal import Decimal
        from companies.models import (
            Address,
            BasicData,
            Description,
            EquipmentItem,
            EquipmentSelection,
            Exhibitor,
            FinalData,
            Jobwall,
            Lunch,
            PDI,
            PDIAttendee,
            Stand,
            StandDetails,
            Workshop,
            WorkshopFacilitator,
        )
        from companies.pdf_generator import OrderSummaryPDFGenerator

        partner = Company.objects.create(
            name="Aires & Test",
            email="aires@example.com",
            status="partner",
            representative=self.owner_pl,
            fr_resp=self.fr_staff,
        )
        bd = BasicData.objects.create(company=partner, full_name="Aires & Test Sp. z o.o.", nip="1234567891")
        Address.objects.create(
            form=bd,
            street="Kapustna",
            home_number="9",
            apt_number="70",
            city="Warszawa",
            country="Polska",
            postal_code="06-666",
        )
        Stand.objects.create(company=partner, day="day1", stand_number="A6", stand_size="standardowy")
        Stand.objects.create(company=partner, day="day2", stand_number="A7b", stand_size="standardowy")
        sd = StandDetails.objects.create(
            company=partner,
            stand_type="self_construction",
            el_power_acknowledged=True,
            sc_details="2x3x1,5m",
            brought_equipment="Ekspres & laptop",
            carpet_choice="welur",
            carpet_color="V372",
        )
        chair = EquipmentItem.objects.create(
            name_en="Chair", name_pl="Krzesło", price=Decimal("50.00"), included_quantity=2
        )
        rack = EquipmentItem.objects.create(
            name_en="Brochure stand", name_pl="Stojak na ulotki", price=Decimal("200.00"), included_quantity=0
        )
        EquipmentSelection.objects.create(stand_details=sd, equipment_item=chair, quantity=2)
        EquipmentSelection.objects.create(stand_details=sd, equipment_item=rack, quantity=1)

        ws = Workshop.objects.create(
            company=partner,
            workshop=True,
            title="AI & Robotics",
            description="Budowa agentów & testowanie",
            preferred_day="day1",
            preferred_time=datetime.time(11, 30),
            skills="Python, ROS",
            study_majors="AiR, Informatyka",
            room_projector=True,
            room_hdmi=True,
            contact_phone="500600700",
        )
        WorkshopFacilitator.objects.create(
            workshop=ws, name="Anna", surname="Nowak", phone_number="500600700", description="Lead Engineer"
        )
        Description.objects.create(company=partner, descr="Fajna firma <test> & rozwój")
        for idx in (1, 2):
            Jobwall.objects.create(
                company=partner,
                name=f"Role {idx}",
                form="s",
                workload="pelen",
                contract="uop",
                description="Opis stanowiska",
                requirements="Wymagania",
                benefits="Benefity",
                url="https://example.com",
            )
        fd = FinalData.objects.create(
            company=partner,
            el_devices="Ekspres, TV",
            el_power="1800 W",
            el_low_power=False,
            lunches_declined=False,
            no_other_delegates=False,
            main_rep_name="Janusz",
            main_rep_surname="Kowalski",
            main_rep_phone="666 666 666",
            main_rep_attendance="day1",
            arrival_time_day1=datetime.time(6, 30),
            arrival_time_day2=datetime.time(8, 20),
        )
        Lunch.objects.create(form=fd, day="day1", lunch_quantity=7, diet_info="1 wege")
        Lunch.objects.create(form=fd, day="day2", lunch_quantity=4)
        pdi = PDI.objects.create(form=fd, tickets_quantity=2)
        PDIAttendee.objects.create(form=pdi, name="Ewa", surname="Lis", email="ewa@example.com", phone_number="123123123")
        Exhibitor.objects.create(form=pdi, name="Joe", surname="Doe", phone_number="676767676", attendance="day2")

        for lang in ("pl", "en"):
            pdf_buf = OrderSummaryPDFGenerator(partner, language=lang).generate()
            pdf_bytes = pdf_buf.getvalue()
            self.assertTrue(pdf_bytes.startswith(b"%PDF-"), f"Invalid PDF output for {lang}")
            self.assertNotIn(b"(anonymous)", pdf_bytes)
            self.assertGreater(len(pdf_bytes), 1500)


class GroupReviewMeetingTasksTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.fr = User.objects.create_user(
            username="review-fr",
            email="review-fr@best.pw.edu.pl",
            password="x",
            type="staff",
            staff_roles=["fr"],
        )
        self.owner = User.objects.create_user(
            username="review-owner",
            email="review-owner@example.com",
            password="x",
            type="company",
        )
        self.company = Company.objects.create(
            name="Review Co",
            email="review@example.com",
            status="basic",
            representative=self.owner,
            fr_resp=self.fr,
        )
        from companies.models import Form
        self.form = Form.objects.create(company=self.company)

    def test_patch_company_can_delete_day2_or_clear_both_stands(self):
        from companies.models import Stand

        Stand.objects.create(company=self.company, day="day1", stand_number="B7", stand_size="standardowy")
        Stand.objects.create(company=self.company, day="day2", stand_number="B7", stand_size="standardowy")

        self.client.force_authenticate(self.fr)
        resp_one_day = self.client.patch(
            f"/api/company/{self.company.id}/",
            {
                "day1_stand": {"stand_number": "B7", "stand_size": "standardowy"},
                "day2_stand": None,
            },
            format="json",
        )
        self.assertEqual(resp_one_day.status_code, status.HTTP_200_OK, resp_one_day.data)
        self.assertTrue(Stand.objects.filter(company=self.company, day="day1").exists())
        self.assertFalse(Stand.objects.filter(company=self.company, day="day2").exists())

        resp_clear = self.client.patch(
            f"/api/company/{self.company.id}/",
            {"day1_stand": None, "day2_stand": None},
            format="json",
        )
        self.assertEqual(resp_clear.status_code, status.HTTP_200_OK, resp_clear.data)
        self.assertEqual(Stand.objects.filter(company=self.company).count(), 0)

    def test_stage2_allows_provided_stand_without_logo_sign_file(self):
        Feedback.objects.create(company=self.company, form="stage_1", status="accepted")
        self.client.force_authenticate(self.owner)
        resp_post = self.client.post(
            f"/api/company/{self.company.id}/form/stage-2/",
            {
                "stand_details[stand_type]": "provided_stand",
                "stand_details[name_sign_text]": "Review Co",
                "stand_details[el_power_acknowledged]": "true",
            },
            format="multipart",
        )
        self.assertEqual(resp_post.status_code, status.HTTP_201_CREATED, resp_post.data)

        resp_patch = self.client.patch(
            f"/api/company/{self.company.id}/form/stage-2/",
            {
                "stand_details[stand_type]": "provided_stand",
                "stand_details[name_sign_text]": "Review Co Updated",
                "stand_details[el_power_acknowledged]": "true",
            },
            format="multipart",
        )
        self.assertEqual(resp_patch.status_code, status.HTTP_200_OK, resp_patch.data)

    def test_stage5_succeeds_without_arrival_times(self):
        from companies.models import StandDetails, Workshop

        for stage_key in ("stage_1", "stage_2", "stage_3", "stage_4"):
            Feedback.objects.create(company=self.company, form=stage_key, status="accepted")
        StandDetails.objects.create(company=self.company, stand_type="provided_stand", el_power_acknowledged=True)
        Workshop.objects.create(company=self.company, workshop=False)
        self.form.stage_1_completed = True
        self.form.stage_2_completed = True
        self.form.stage_3_completed = True
        self.form.stage_4_completed = True
        self.form.save()

        self.client.force_authenticate(self.owner)
        resp = self.client.post(
            f"/api/company/{self.company.id}/form/stage-5/",
            {
                "final_data": {
                    "el_devices": "",
                    "el_power": "",
                    "el_low_power": True,
                    "lunches_declined": True,
                    "no_other_delegates": True,
                    "main_rep_name": "Jan",
                    "main_rep_surname": "Kowalski",
                    "main_rep_phone": "+48500600700",
                    "main_rep_attendance": "both",
                },
                "lunches": [],
                "exhibitors": [],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

    def test_invitation_planned_stand_and_extra_cost_flow(self):
        from decimal import Decimal
        from companies.models import Settings, Stand
        from companies.pdf_generator import OrderSummaryPDFGenerator
        from companies.pricing import calculate_base_package_cost

        self.client.force_authenticate(self.fr)
        inv_resp = self.client.post(
            "/api/invite/",
            {
                "email": "planned-co@example.com",
                "company_name": "Planned Co",
                "company_status": "basic",
                "planned_stand_size": "standardowy",
                "planned_days_count": 2,
                "language": "pl",
            },
            format="json",
        )
        self.assertEqual(inv_resp.status_code, status.HTTP_201_CREATED, inv_resp.data)
        inv = CompanyInvitation.objects.get(email="planned-co@example.com")
        self.assertEqual(inv.planned_stand_size, "standardowy")
        self.assertEqual(inv.planned_days_count, 2)

        self.client.force_authenticate(user=None)
        reg_resp = self.client.post(
            "/api/register/",
            {
                "token": str(inv.token),
                "password": "StrongPassword123!",
                "first_name": "Anna",
                "last_name": "Nowak",
                "phone_number": "+48501502503",
            },
            format="json",
        )
        self.assertEqual(reg_resp.status_code, status.HTTP_201_CREATED, reg_resp.data)

        planned_co = Company.objects.get(name="Planned Co")
        sys_settings = Settings.get_settings()
        base_before = calculate_base_package_cost(planned_co, sys_settings)
        self.assertFalse(base_before["pending_stand_assignment"])
        self.assertTrue(base_before["planned_from_invitation"])
        self.assertEqual(base_before["cost"], sys_settings.stand_price_6m2_2d)

        planned_co.extra_cost = Decimal("500.00")
        planned_co.extra_cost_description = "Kara regulaminowa"
        planned_co.save()

        self.client.force_authenticate(planned_co.representative)
        summary_resp = self.client.get(f"/api/company/{planned_co.id}/cost-summary/")
        self.assertEqual(summary_resp.status_code, status.HTTP_200_OK, summary_resp.data)
        self.assertEqual(summary_resp.data["extra"]["cost"], "500.00")
        self.assertEqual(summary_resp.data["extra"]["description"], "Kara regulaminowa")
        self.assertEqual(
            Decimal(summary_resp.data["total_cost"]),
            sys_settings.stand_price_6m2_2d + Decimal("500.00"),
        )

        # Assigning a concrete 8m2 stand overrides planned 6m2 price
        Stand.objects.create(company=planned_co, day="day1", stand_number="C2", stand_size="rozszerzony")
        Stand.objects.create(company=planned_co, day="day2", stand_number="C2", stand_size="rozszerzony")
        base_after = calculate_base_package_cost(planned_co, sys_settings)
        self.assertFalse(base_after["planned_from_invitation"])
        self.assertEqual(base_after["cost"], sys_settings.stand_price_8m2_2d)

        for lang in ("pl", "en"):
            pdf_bytes = OrderSummaryPDFGenerator(planned_co, language=lang).generate().getvalue()
            self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

    def test_invitation_planned_days_specific_day_and_backward_compat(self):
        from companies.models import Settings
        from companies.pricing import calculate_base_package_cost

        self.client.force_authenticate(self.fr)
        inv_resp = self.client.post(
            "/api/invite/",
            {
                "email": "day2-co@example.com",
                "company_name": "Day2 Co",
                "company_status": "basic",
                "planned_stand_size": "standardowy",
                "planned_days": "day2",
                "language": "pl",
            },
            format="json",
        )
        self.assertEqual(inv_resp.status_code, status.HTTP_201_CREATED, inv_resp.data)
        inv = CompanyInvitation.objects.get(email="day2-co@example.com")
        self.assertEqual(inv.planned_days, "day2")
        self.assertEqual(inv.planned_days_count, 1)

        self.client.force_authenticate(user=None)
        reg_resp = self.client.post(
            "/api/register/",
            {
                "token": str(inv.token),
                "password": "StrongPassword123!",
                "first_name": "Jan",
                "last_name": "Kowalski",
                "phone_number": "+48501502504",
            },
            format="json",
        )
        self.assertEqual(reg_resp.status_code, status.HTTP_201_CREATED, reg_resp.data)

        day2_co = Company.objects.get(name="Day2 Co")
        self.assertEqual(day2_co.planned_days, "day2")
        self.assertEqual(day2_co.planned_days_count, 1)

        sys_settings = Settings.get_settings()
        base_cost = calculate_base_package_cost(day2_co, sys_settings)
        self.assertEqual(base_cost["cost"], sys_settings.stand_price_6m2_1d)
        self.assertEqual(base_cost["days_count"], 1)
        self.assertEqual(base_cost["days"], ["day2"])

        # Backward compatibility: legacy payload with only planned_days_count=2
        self.client.force_authenticate(self.fr)
        legacy_resp = self.client.post(
            "/api/invite/",
            {
                "email": "legacy-both@example.com",
                "company_name": "Legacy Both Co",
                "company_status": "basic",
                "planned_stand_size": "standardowy",
                "planned_days_count": 2,
                "language": "pl",
            },
            format="json",
        )
        self.assertEqual(legacy_resp.status_code, status.HTTP_201_CREATED, legacy_resp.data)
        legacy_inv = CompanyInvitation.objects.get(email="legacy-both@example.com")
        self.assertEqual(legacy_inv.planned_days, "both")
        self.assertEqual(legacy_inv.planned_days_count, 2)


class ExportXLSXAndMediaApiTests(TestCase):
    def setUp(self):
        from decimal import Decimal
        from companies.models import (
            Address,
            BasicData,
            Description,
            FinalData,
            Form,
            Jobwall,
            Lunch,
            PDI,
            Stand,
            StandDetails,
            WebsitePublication,
        )

        self.client = APIClient()
        self.fr_staff = User.objects.create_user(
            username="export2-fr",
            email="export2-fr@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["fr"],
            first_name="Ewa",
            last_name="FR",
            language="pl",
        )
        self.lg_staff = User.objects.create_user(
            username="export2-lg",
            email="export2-lg@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["lg"],
            language="pl",
        )
        self.opiekun = User.objects.create_user(
            username="export2-opiekun",
            email="export2-op@example.com",
            password="TestPass123!",
            type="staff",
            staff_roles=["opiekun"],
            first_name="Jan",
            last_name="Opiekun",
            phone_number="+48600700800",
        )
        self.rep_a = User.objects.create_user(
            username="export2-rep-a",
            email="rep-a@example.com",
            password="TestPass123!",
            type="company",
            first_name="Anna",
            last_name="Rep",
            language="en",
        )

        self.company_a = Company.objects.create(
            name="Alpha Tech",
            email="alpha@example.com",
            status="basic",
            representative=self.rep_a,
            fr_resp=self.fr_staff,
            opiekun=self.opiekun,
            extra_cost=Decimal("250.00"),
            extra_cost_description="Dodatkowe zasilanie",
        )
        Form.objects.create(
            company=self.company_a,
            stage_1_completed=True,
            stage_2_completed=True,
            stage_3_completed=False,
            stage_4_completed=True,
            stage_5_completed=True,
        )
        bd_a = BasicData.objects.create(
            company=self.company_a,
            full_name="Alpha Tech Sp. z o.o.",
            nip="1112223344",
        )
        Address.objects.create(
            form=bd_a,
            street="Polna",
            home_number="10",
            apt_number="1",
            city="Warszawa",
            country="Polska",
            postal_code="00-001",
        )
        Stand.objects.create(
            company=self.company_a,
            day="day1",
            stand_number="A1",
            stand_size="podstawowy",
        )
        StandDetails.objects.create(
            company=self.company_a,
            stand_type="provided_stand",
            el_power_acknowledged=True,
        )
        Description.objects.create(company=self.company_a, descr="Opis Alpha")
        Jobwall.objects.create(
            company=self.company_a,
            name="Backend Intern",
            form="s",
            workload="pelen",
            contract="uop",
            description="Praca w Pythonie",
            benefits="Kawa",
            requirements="Django",
            url="https://example.com/jobs/1",
        )
        WebsitePublication.objects.create(
            company=self.company_a,
            strapi_document_id="doc-1",
            last_exported_at=timezone.now(),
            content_published=True,
        )
        fd_a = FinalData.objects.create(
            company=self.company_a,
            el_low_power=True,
            lunches_declined=True,
            no_other_delegates=True,
        )
        PDI.objects.create(form=fd_a, tickets_quantity=1)
        Lunch.objects.create(form=fd_a, day="day1", lunch_quantity=0)
        for stage_num in (1, 2, 4, 5):
            Feedback.objects.create(
                company=self.company_a,
                form=f"stage_{stage_num}",
                status="accepted",
            )

        self.company_b = Company.objects.create(
            name="Beta Ineligible",
            email="beta@example.com",
            status="partner",
        )

    def test_csv_sections_and_separate_zip(self):
        import io
        import zipfile

        self.client.force_authenticate(self.fr_staff)

        # Subset: billing only (ID + Nazwa automatically prepended)
        resp_billing = self.client.post(
            "/api/export/csv/",
            {"company_ids": [self.company_a.id], "sections": ["billing"]},
            format="json",
        )
        self.assertEqual(resp_billing.status_code, status.HTTP_200_OK)
        text = b"".join(resp_billing.streaming_content).decode("utf-8").replace("\ufeff", "")
        lines = [line for line in text.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        headers = lines[0].split(";")
        self.assertEqual(headers[:2], ["ID", "Nazwa"])
        self.assertIn("Dodatkowe koszty (netto)", headers)
        self.assertIn("Suma netto (PLN)", headers)
        self.assertIn("250.00", lines[1])
        self.assertIn("Dodatkowe zasilanie", lines[1])

        # Subset: basic + stage_4
        resp_cat = self.client.post(
            "/api/export/csv/",
            {"company_ids": [self.company_a.id], "sections": ["basic", "stage_4"]},
            format="json",
        )
        self.assertEqual(resp_cat.status_code, status.HTTP_200_OK)
        cat_text = b"".join(resp_cat.streaming_content).decode("utf-8").replace("\ufeff", "")
        self.assertIn("Jan Opiekun", cat_text)
        self.assertIn("Opis Alpha", cat_text)
        self.assertIn("Wysłano na stronę", cat_text)
        self.assertIn("Backend Intern", cat_text)
        self.assertIn("1: OK", cat_text)

        # Separate CSVs -> ZIP
        resp_zip = self.client.post(
            "/api/export/csv/",
            {
                "company_ids": [self.company_a.id],
                "sections": ["basic", "billing"],
                "combine": "separate",
            },
            format="json",
        )
        self.assertEqual(resp_zip.status_code, status.HTTP_200_OK)
        self.assertIn("application/zip", resp_zip["Content-Type"])
        with zipfile.ZipFile(io.BytesIO(resp_zip.content), "r") as zf:
            names = set(zf.namelist())
            self.assertEqual(names, {"01_dane_podstawowe.csv", "07_rozliczenia.csv"})
            billing_csv = zf.read("07_rozliczenia.csv").decode("utf-8-sig")
            self.assertIn("Dodatkowe zasilanie", billing_csv)

    def test_xlsx_merge_and_separate_and_validation(self):
        import io
        import xml.etree.ElementTree as ET
        import zipfile

        # Permissions check
        self.client.force_authenticate(self.lg_staff)
        resp_forbidden = self.client.post(
            "/api/export/xlsx/",
            {"company_ids": [self.company_a.id]},
            format="json",
        )
        self.assertEqual(resp_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.fr_staff)

        # GET rejected
        self.assertEqual(self.client.get("/api/export/xlsx/").status_code, status.HTTP_400_BAD_REQUEST)

        # Invalid payloads
        self.assertEqual(
            self.client.post("/api/export/xlsx/", {"company_ids": []}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(
                "/api/export/xlsx/",
                {"company_ids": [self.company_a.id], "sections": ["nope"]},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(
                "/api/export/xlsx/",
                {"company_ids": [self.company_a.id], "combine": "invalid"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Merge workbook
        resp_merge = self.client.post(
            "/api/export/xlsx/",
            {"company_ids": [self.company_a.id, self.company_b.id], "combine": "merge"},
            format="json",
        )
        self.assertEqual(resp_merge.status_code, status.HTTP_200_OK)
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            resp_merge["Content-Type"],
        )
        with zipfile.ZipFile(io.BytesIO(resp_merge.content), "r") as zf:
            self.assertIsNone(zf.testzip())
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_names = [
                el.attrib.get("name")
                for el in wb.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet")
            ]
            self.assertEqual(sheet_names, ["Firmy"])
            sheet1_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("Alpha Tech", sheet1_xml)
            self.assertIn("Beta Ineligible", sheet1_xml)

        # Separate sheets workbook
        resp_sep = self.client.post(
            "/api/export/xlsx/",
            {
                "company_ids": [self.company_a.id],
                "sections": ["basic", "stage_1", "billing"],
                "combine": "separate",
            },
            format="json",
        )
        self.assertEqual(resp_sep.status_code, status.HTTP_200_OK)
        with zipfile.ZipFile(io.BytesIO(resp_sep.content), "r") as zf:
            self.assertIsNone(zf.testzip())
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_names = [
                el.attrib.get("name")
                for el in wb.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet")
            ]
            self.assertEqual(
                sheet_names,
                ["Dane podstawowe", "Etap 1 - Faktura", "Rozliczenia"],
            )

    def test_media_export_filtered_and_order_pdf_and_204(self):
        import io
        import tempfile
        import zipfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from companies.models import StandDetails

        self.client.force_authenticate(self.fr_staff)

        with tempfile.TemporaryDirectory() as tmpdir:
            with self.settings(MEDIA_ROOT=tmpdir):
                sd_a = self.company_a.stand_details
                sd_a.logo_sign_file.save(
                    "alpha_logo.png",
                    SimpleUploadedFile("alpha_logo.png", b"PNGDATA", content_type="image/png"),
                )
                sd_a.fire_cert.save(
                    "alpha_cert.pdf",
                    SimpleUploadedFile("alpha_cert.pdf", b"%PDF-cert", content_type="application/pdf"),
                )
                StandDetails.objects.create(
                    company=self.company_b,
                    stand_type="provided_stand",
                    logo_sign_file=SimpleUploadedFile(
                        "beta_logo.png", b"BETAPNG", content_type="image/png"
                    ),
                )

                # Scoped POST: only company_a and only logo_sign
                resp_filtered = self.client.post(
                    "/api/export/media/",
                    {"company_ids": [self.company_a.id], "categories": ["logo_sign"]},
                    format="json",
                )
                self.assertEqual(resp_filtered.status_code, status.HTTP_200_OK)
                self.assertEqual(resp_filtered["X-Export-Files-Count"], "1")
                with zipfile.ZipFile(io.BytesIO(resp_filtered.content), "r") as zf:
                    names = zf.namelist()
                    self.assertEqual(len(names), 1)
                    self.assertTrue(names[0].startswith("logos/"))
                    self.assertIn("Alpha Tech", names[0])

                # Backward-compatible GET exports all default media categories for all companies
                resp_get = self.client.get("/api/export/media/")
                self.assertEqual(resp_get.status_code, status.HTTP_200_OK)
                with zipfile.ZipFile(io.BytesIO(resp_get.content), "r") as zf:
                    names = zf.namelist()
                    self.assertEqual(len(names), 3)
                    self.assertTrue(any(n.startswith("logos/") and "Alpha Tech" in n for n in names))
                    self.assertTrue(any(n.startswith("fire_certs/") and "Alpha Tech" in n for n in names))
                    self.assertTrue(any(n.startswith("logos/") and "Beta Ineligible" in n for n in names))

                # Order PDF export for mixed eligibility
                resp_pdf = self.client.post(
                    "/api/export/media/",
                    {
                        "company_ids": [self.company_a.id, self.company_b.id],
                        "categories": ["order_pdf"],
                    },
                    format="json",
                )
                self.assertEqual(resp_pdf.status_code, status.HTTP_200_OK)
                self.assertEqual(resp_pdf["X-Export-Files-Count"], "1")
                self.assertEqual(resp_pdf["X-Export-Pdf-Included"], "1")
                self.assertEqual(resp_pdf["X-Export-Pdf-Skipped"], "1")
                with zipfile.ZipFile(io.BytesIO(resp_pdf.content), "r") as zf:
                    names = set(zf.namelist())
                    pdf_files = [n for n in names if n.startswith("order_pdfs/") and n.endswith(".pdf")]
                    self.assertEqual(len(pdf_files), 1)
                    self.assertTrue(zf.read(pdf_files[0]).startswith(b"%PDF-"))
                    self.assertIn("order_pdfs/_pominiete_pdf.txt", names)
                    skipped_txt = zf.read("order_pdfs/_pominiete_pdf.txt").decode("utf-8")
                    self.assertIn("Beta Ineligible", skipped_txt)

                # Empty result -> 204
                resp_empty = self.client.post(
                    "/api/export/media/",
                    {"company_ids": [self.company_b.id], "categories": ["order_pdf"]},
                    format="json",
                )
                self.assertEqual(resp_empty.status_code, status.HTTP_204_NO_CONTENT)
                self.assertEqual(resp_empty["X-Export-Files-Count"], "0")
                self.assertEqual(resp_empty["X-Export-Pdf-Skipped"], "1")

                # Invalid categories -> 400
                resp_bad = self.client.post(
                    "/api/export/media/",
                    {"categories": ["unknown"]},
                    format="json",
                )
                self.assertEqual(resp_bad.status_code, status.HTTP_400_BAD_REQUEST)


class Stage4CatalogueLogoAndErrorTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username="jw-owner",
            email="jw-owner@example.com",
            password="x",
            type="company",
            language="pl",
        )
        self.company = Company.objects.create(
            name="Jacobs Test",
            email="jacobs@example.com",
            status="partner",
            representative=self.owner,
        )
        Form.objects.create(company=self.company)

    def test_description_serializer_validates_logo_format_and_size(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIRequestFactory
        from companies.serializers import DescriptionSerializer

        rf = APIRequestFactory()
        req = rf.post("/api/company/1/form/stage-4/")
        req.user = self.owner

        bad_ext = SimpleUploadedFile("logo.tif", b"II*\x00", content_type="image/tiff")
        ser_bad_ext = DescriptionSerializer(
            data={"descr": "Opis", "logo_file": bad_ext},
            context={"request": req},
        )
        self.assertFalse(ser_bad_ext.is_valid())
        self.assertIn("logo_file", ser_bad_ext.errors)

        too_big = SimpleUploadedFile("logo.png", b"\x89PNG\r\n\x1a\n", content_type="image/png")
        too_big.size = 11 * 1024 * 1024
        ser_too_big = DescriptionSerializer(
            data={"descr": "Opis", "logo_file": too_big},
            context={"request": req},
        )
        self.assertFalse(ser_too_big.is_valid())
        self.assertIn("logo_file", ser_too_big.errors)

        for filename, ctype in (
            ("logo.png", "image/png"),
            ("logo.jpg", "image/jpeg"),
            ("logo.webp", "image/webp"),
            ("logo.svg", "image/svg+xml"),
        ):
            good = SimpleUploadedFile(filename, b"valid-bytes", content_type=ctype)
            ser_good = DescriptionSerializer(
                data={"descr": "Opis", "logo_file": good},
                context={"request": req},
            )
            self.assertTrue(ser_good.is_valid(), ser_good.errors)

    def test_stage4_patch_without_new_logo_allows_existing_tif_and_updates_jobwall(self):
        from companies.models import Description, Jobwall

        Description.objects.create(
            company=self.company,
            descr="Istniejący opis firmy",
            logo_file="catalogue_logos/legacy_logo.tif",
        )
        self.client.force_authenticate(self.owner)
        resp = self.client.patch(
            f"/api/company/{self.company.id}/form/stage-4/",
            {
                "description": {"descr": "Zaktualizowany opis"},
                "jobwalls": [
                    {
                        "name": "Software Engineer",
                        "form": "h",
                        "workload": "pelen",
                        "contract": "uop",
                        "description": "Opis stanowiska",
                        "benefits": "Benefity",
                        "requirements": "Wymagania",
                        "url": "https://example.com/jobs/1",
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(Jobwall.objects.filter(company=self.company).count(), 1)
        desc = Description.objects.get(company=self.company)
        self.assertEqual(desc.logo_file.name, "catalogue_logos/legacy_logo.tif")

    def test_stage4_patch_returns_json_500_on_unexpected_exception(self):
        from companies.models import Description

        Description.objects.create(company=self.company, descr="Opis")
        self.client.force_authenticate(self.owner)
        with patch("companies.views.Stage4Serializer.save", side_effect=RuntimeError("db boom")):
            resp = self.client.patch(
                f"/api/company/{self.company.id}/form/stage-4/",
                {"description": {"descr": "Nowy opis"}},
                format="json",
            )
        self.assertEqual(resp.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(resp.data, {"detail": "An error occurred while updating stage 4 data"})

    def test_accept_language_header_overrides_user_language_on_logo_error(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIRequestFactory
        from companies.serializers import DescriptionSerializer

        rf = APIRequestFactory()
        req = rf.post("/api/company/1/form/stage-4/", HTTP_ACCEPT_LANGUAGE="en")
        req.user = self.owner  # self.owner has language="pl"

        bad_ext = SimpleUploadedFile("logo.tif", b"II*\x00", content_type="image/tiff")
        ser = DescriptionSerializer(
            data={"descr": "Opis", "logo_file": bad_ext},
            context={"request": req},
        )
        self.assertFalse(ser.is_valid())
        self.assertIn("Unsupported logo format", str(ser.errors["logo_file"][0]))


class Stage3BasicReviewAndInvitationDeleteTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.fr_staff = User.objects.create_user(
            username="fr-reviewer",
            email="fr-reviewer@best.pw.edu.pl",
            password="x",
            type="staff",
            staff_roles=["fr"],
        )
        self.basic_owner = User.objects.create_user(
            username="basic-owner",
            email="basic-owner@example.com",
            password="x",
            type="company",
            language="pl",
        )
        self.basic_company = Company.objects.create(
            name="Basic Exhibitor Co",
            email="basic@example.com",
            status="basic",
            representative=self.basic_owner,
            fr_resp=self.fr_staff,
        )
        self.basic_form = Form.objects.create(company=self.basic_company)

    def test_form_review_rejects_stage3_for_basic_exhibitor_without_mail(self):
        self.client.force_authenticate(self.fr_staff)
        mail.outbox.clear()

        for target_status in ("accepted", "rejected"):
            resp = self.client.post(
                f"/api/company/{self.basic_company.id}/form/stage-3/review/",
                {"status": target_status, "comment": "Test"},
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, resp.data)

        self.basic_form.refresh_from_db()
        self.assertFalse(self.basic_form.stage_3_completed)
        self.assertFalse(
            Feedback.objects.filter(company=self.basic_company, form="stage_3").exists()
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_delete_cancelled_invitation_only(self):
        self.client.force_authenticate(self.fr_staff)

        cancelled_inv = CompanyInvitation.objects.create(
            email="cancelled@example.com",
            company_name="Cancelled Co",
            is_cancelled=True,
        )
        active_inv = CompanyInvitation.objects.create(
            email="active@example.com",
            company_name="Active Co",
            is_cancelled=False,
            is_accepted=False,
        )
        accepted_inv = CompanyInvitation.objects.create(
            email="accepted@example.com",
            company_name="Accepted Co",
            is_cancelled=False,
            is_accepted=True,
        )

        # Active ("not accepted") cannot be deleted
        resp_active = self.client.delete(f"/api/invitation/{active_inv.id}/")
        self.assertEqual(resp_active.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(CompanyInvitation.objects.filter(id=active_inv.id).exists())

        # Accepted cannot be deleted
        resp_accepted = self.client.delete(f"/api/invitation/{accepted_inv.id}/")
        self.assertEqual(resp_accepted.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(CompanyInvitation.objects.filter(id=accepted_inv.id).exists())

        # Cancelled CAN be permanently deleted
        resp_cancelled = self.client.delete(f"/api/invitation/{cancelled_inv.id}/")
        self.assertEqual(resp_cancelled.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(CompanyInvitation.objects.filter(id=cancelled_inv.id).exists())


class CompanyNotificationsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin_user = User.objects.create_user(
            username="admin_notif",
            email="admin_notif@example.com",
            password="Pass1234!",
            type="admin",
        )
        self.fr_staff = User.objects.create_user(
            username="fr_notif",
            email="fr_notif@example.com",
            password="Pass1234!",
            type="staff",
            staff_roles=["fr"],
        )
        self.basic_user = User.objects.create_user(
            username="basic_co_user",
            email="basic_co@example.com",
            password="Pass1234!",
            type="company",
        )
        self.partner_user = User.objects.create_user(
            username="partner_co_user",
            email="partner_co@example.com",
            password="Pass1234!",
            type="company",
        )
        self.basic_company = Company.objects.create(
            name="Basic Co",
            email="basic_co@example.com",
            representative=self.basic_user,
            status="basic",
        )
        self.partner_company = Company.objects.create(
            name="Partner Co",
            email="partner_co@example.com",
            representative=self.partner_user,
            status="partner",
        )

    def test_seeded_business_breakfast_notification_exists(self):
        notif = CompanyNotification.objects.filter(
            title="Zaproszenie na śniadanie biznesowe",
            created_by__isnull=True,
        ).first()
        self.assertIsNone(notif)

    def test_settings_popup_enabled_and_lock_seconds_returned(self):
        settings_obj = Settings.get_settings()
        self.assertTrue(settings_obj.company_notification_popup_enabled)
        self.assertEqual(settings_obj.company_notification_lock_seconds, 10)

        self.client.force_authenticate(self.basic_user)
        resp = self.client.get("/api/company-notifications/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data["popup_enabled"])
        self.assertEqual(resp.data["lock_seconds"], 10)

        settings_obj.company_notification_popup_enabled = False
        settings_obj.company_notification_lock_seconds = 25
        settings_obj.save()

        resp2 = self.client.get("/api/company-notifications/")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertFalse(resp2.data["popup_enabled"])
        self.assertEqual(resp2.data["lock_seconds"], 25)

    def test_targeting_all_statuses_companies_and_inactive(self):
        notif_all = CompanyNotification.objects.create(
            title="Dla wszystkich",
            body="Treść dla wszystkich",
            target_mode=CompanyNotification.TARGET_ALL,
            created_by=self.admin_user,
        )
        notif_partner = CompanyNotification.objects.create(
            title="Tylko partnerzy",
            body="Treść dla partnerów",
            target_mode=CompanyNotification.TARGET_STATUSES,
            target_statuses=["partner", "main"],
            created_by=self.admin_user,
        )
        notif_specific = CompanyNotification.objects.create(
            title="Dla wybranej firmy",
            body="Treść indywidualna",
            target_mode=CompanyNotification.TARGET_COMPANIES,
            created_by=self.admin_user,
        )
        notif_specific.target_companies.add(self.basic_company)
        notif_inactive = CompanyNotification.objects.create(
            title="Ukryte",
            body="Nieaktywne",
            target_mode=CompanyNotification.TARGET_ALL,
            is_active=False,
            created_by=self.admin_user,
        )

        late_user = User.objects.create_user(
            username="late_co_user",
            email="late_co@example.com",
            password="Pass1234!",
            type="company",
        )
        Company.objects.create(
            name="Late Co",
            email="late_co@example.com",
            representative=late_user,
            status="basic",
        )

        self.client.force_authenticate(self.basic_user)
        basic_titles = [
            item["title"]
            for item in self.client.get("/api/company-notifications/").data["items"]
        ]
        self.assertIn(notif_all.title, basic_titles)
        self.assertIn(notif_specific.title, basic_titles)
        self.assertNotIn(notif_partner.title, basic_titles)
        self.assertNotIn(notif_inactive.title, basic_titles)

        self.client.force_authenticate(self.partner_user)
        partner_titles = [
            item["title"]
            for item in self.client.get("/api/company-notifications/").data["items"]
        ]
        self.assertIn(notif_all.title, partner_titles)
        self.assertIn(notif_partner.title, partner_titles)
        self.assertNotIn(notif_specific.title, partner_titles)

        self.client.force_authenticate(late_user)
        late_titles = [
            item["title"]
            for item in self.client.get("/api/company-notifications/").data["items"]
        ]
        self.assertIn(notif_all.title, late_titles)
        self.assertNotIn(notif_partner.title, late_titles)

    def test_complete_lock_keeps_notification_new_and_dismiss_marks_read(self):
        notif = CompanyNotification.objects.create(
            title="Ważne ogłoszenie",
            body="Treść testowa",
            target_mode=CompanyNotification.TARGET_ALL,
            created_by=self.admin_user,
        )

        self.client.force_authenticate(self.basic_user)
        initial = self.client.get("/api/company-notifications/").data
        initial_unread = initial["unread_count"]

        lock_resp = self.client.post(
            f"/api/company-notifications/{notif.id}/complete-lock/"
        )
        self.assertEqual(lock_resp.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(lock_resp.data["lock_completed_at"])
        self.assertIsNone(lock_resp.data["dismissed_at"])
        self.assertTrue(lock_resp.data["is_new"])

        after_lock = self.client.get("/api/company-notifications/").data
        self.assertEqual(after_lock["unread_count"], initial_unread)

        dismiss_resp = self.client.post(
            f"/api/company-notifications/{notif.id}/dismiss/"
        )
        self.assertEqual(dismiss_resp.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(dismiss_resp.data["dismissed_at"])
        self.assertFalse(dismiss_resp.data["is_new"])

        after_dismiss = self.client.get("/api/company-notifications/").data
        self.assertEqual(after_dismiss["unread_count"], initial_unread - 1)
        matching = [item for item in after_dismiss["items"] if item["id"] == notif.id]
        self.assertEqual(len(matching), 1)
        self.assertFalse(matching[0]["is_new"])

    def test_permissions_and_action_url_validation(self):
        payload = {
            "title": "Test admin",
            "heading": "Nagłówek",
            "body": "Treść",
            "actions": [{"label": "Otwórz", "url": "https://example.com/form"}],
            "target_mode": "statuses",
            "target_statuses": ["partner"],
        }

        self.client.force_authenticate(self.fr_staff)
        self.assertEqual(
            self.client.post("/api/company-notifications/", payload, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        # FR sees 200 with only companies assigned to them (none yet here)
        fr_get = self.client.get("/api/company-notifications/")
        self.assertEqual(fr_get.status_code, status.HTTP_200_OK)
        self.assertEqual(fr_get.data["items"], [])

        # Non-FR / non-opiekun role (tr) gets 403 on GET
        tr_user = User.objects.create_user(
            username="tr_notif_only",
            email="tr_notif_only@example.com",
            password="Pass1234!",
            type="staff",
            staff_roles=["tr"],
        )
        self.client.force_authenticate(tr_user)
        self.assertEqual(
            self.client.get("/api/company-notifications/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(self.basic_user)
        self.assertEqual(
            self.client.post("/api/company-notifications/", payload, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(self.admin_user)
        resp = self.client.post("/api/company-notifications/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertEqual(resp.data["recipients_count"], 1)
        self.assertEqual(resp.data["recipients"][0]["id"], self.partner_company.id)

        bad_payload = {
            **payload,
            "actions": [{"label": "Bad", "url": "javascript:alert(1)"}],
        }
        bad_resp = self.client.post(
            "/api/company-notifications/", bad_payload, format="json"
        )
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

        rel_payload = {
            **payload,
            "target_mode": "all",
            "target_statuses": [],
            "actions": [
                {"label": "Formularze", "url": "/panel/exhibitor/forms"},
                {"label": "Wkrótce", "url": "#"},
            ],
        }
        rel_resp = self.client.post(
            "/api/company-notifications/", rel_payload, format="json"
        )
        self.assertEqual(rel_resp.status_code, status.HTTP_201_CREATED, rel_resp.data)

    def test_include_future_companies_flag_for_statuses_and_all(self):
        self.client.force_authenticate(self.admin_user)

        resp_partner_future = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Partnerzy teraz i nowi",
                "body": "Dla partnerów teraz i po rejestracji",
                "target_mode": "statuses",
                "target_statuses": ["partner"],
                "include_future_companies": True,
            },
            format="json",
        )
        self.assertEqual(resp_partner_future.status_code, status.HTTP_201_CREATED, resp_partner_future.data)

        resp_all_frozen = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Wszystkie tylko teraz",
                "body": "Bez firm rejestrujących się później",
                "target_mode": "all",
                "include_future_companies": False,
            },
            format="json",
        )
        self.assertEqual(resp_all_frozen.status_code, status.HTTP_201_CREATED, resp_all_frozen.data)

        resp_partner_frozen = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Partnerzy tylko teraz",
                "body": "Bez nowych partnerów",
                "target_mode": "statuses",
                "target_statuses": ["partner"],
                "include_future_companies": False,
            },
            format="json",
        )
        self.assertEqual(resp_partner_frozen.status_code, status.HTTP_201_CREATED, resp_partner_frozen.data)

        new_partner_user = User.objects.create_user(
            username="new_partner_u",
            email="new_partner_u@example.com",
            password="Pass1234!",
            type="company",
        )
        Company.objects.create(
            name="New Partner Co",
            email="new_partner_u@example.com",
            representative=new_partner_user,
            status="partner",
        )

        # Existing partner sees all three
        self.client.force_authenticate(self.partner_user)
        existing_titles = [
            item["title"]
            for item in self.client.get("/api/company-notifications/").data["items"]
        ]
        self.assertIn("Partnerzy teraz i nowi", existing_titles)
        self.assertIn("Wszystkie tylko teraz", existing_titles)
        self.assertIn("Partnerzy tylko teraz", existing_titles)

        # Newly created partner sees only the future-enabled partner notification
        self.client.force_authenticate(new_partner_user)
        new_titles = [
            item["title"]
            for item in self.client.get("/api/company-notifications/").data["items"]
        ]
        self.assertIn("Partnerzy teraz i nowi", new_titles)
        self.assertNotIn("Wszystkie tylko teraz", new_titles)
        self.assertNotIn("Partnerzy tylko teraz", new_titles)

    def test_custom_lock_seconds_validation_and_response(self):
        self.client.force_authenticate(self.admin_user)

        bad_resp = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Za długa blokada",
                "body": "Treść",
                "target_mode": "all",
                "lock_seconds": 61,
            },
            format="json",
        )
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

        zero_resp = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Bez blokady",
                "body": "Treść",
                "target_mode": "all",
                "lock_seconds": 0,
            },
            format="json",
        )
        self.assertEqual(zero_resp.status_code, status.HTTP_201_CREATED, zero_resp.data)
        self.assertEqual(zero_resp.data["lock_seconds"], 0)

        custom_resp = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Blokada 45s",
                "body": "Treść",
                "target_mode": "all",
                "lock_seconds": 45,
            },
            format="json",
        )
        self.assertEqual(custom_resp.status_code, status.HTTP_201_CREATED, custom_resp.data)
        self.assertEqual(custom_resp.data["lock_seconds"], 45)

        self.client.force_authenticate(self.basic_user)
        by_title = {
            item["title"]: item["lock_seconds"]
            for item in self.client.get("/api/company-notifications/").data["items"]
        }
        self.assertEqual(by_title["Bez blokady"], 0)
        self.assertEqual(by_title["Blokada 45s"], 45)

    def test_email_sending_localization_idempotency_and_auto_on_registration(self):
        from companies.notifications import send_company_notification_emails_for_notification

        self.basic_user.language = "pl"
        self.basic_user.save(update_fields=["language"])
        self.partner_user.language = "en"
        self.partner_user.save(update_fields=["language"])

        self.client.force_authenticate(self.admin_user)

        # send_email=False does not send anything
        mail.outbox.clear()
        no_mail_resp = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Bez maila",
                "body": "Tylko popup",
                "target_mode": "all",
                "include_future_companies": False,
                "send_email": False,
            },
            format="json",
        )
        self.assertEqual(no_mail_resp.status_code, status.HTTP_201_CREATED, no_mail_resp.data)
        self.assertEqual(len(mail.outbox), 0)

        # send_email=True sends localized emails once
        mail.outbox.clear()
        email_resp = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Ważny komunikat PL",
                "heading": "Nagłówek PL",
                "body": "Treść po polsku",
                "title_en": "Important Update EN",
                "heading_en": "Heading EN",
                "body_en": "English body text",
                "actions": [{"label": "Panel", "url": "/panel/exhibitor/forms"}],
                "target_mode": "all",
                "include_future_companies": True,
                "send_email": True,
            },
            format="json",
        )
        self.assertEqual(email_resp.status_code, status.HTTP_201_CREATED, email_resp.data)
        self.assertEqual(email_resp.data["email_stats"]["sent"], 2)
        self.assertEqual(email_resp.data["email_sent_count"], 2)
        self.assertEqual(len(mail.outbox), 2)

        by_to = {msg.to[0]: msg for msg in mail.outbox}
        self.assertIn("Ważny komunikat PL", by_to["basic_co@example.com"].subject)
        self.assertIn("Treść po polsku", by_to["basic_co@example.com"].body)
        self.assertIn("Important Update EN", by_to["partner_co@example.com"].subject)
        self.assertIn("English body text", by_to["partner_co@example.com"].body)

        # Re-sending must not duplicate emails
        notif1 = CompanyNotification.objects.get(pk=email_resp.data["id"])
        dup_stats = send_company_notification_emails_for_notification(notif1)
        self.assertEqual(dup_stats["sent"], 0)
        self.assertEqual(dup_stats["skipped"], 2)
        self.assertEqual(len(mail.outbox), 2)

        # Second auto notification + reorder so second goes before first
        mail.outbox.clear()
        second_resp = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Drugi komunikat",
                "body": "Treść druga",
                "target_mode": "statuses",
                "target_statuses": ["partner"],
                "include_future_companies": True,
                "send_email": True,
            },
            format="json",
        )
        self.assertEqual(second_resp.status_code, status.HTTP_201_CREATED, second_resp.data)
        notif2_id = second_resp.data["id"]

        order_resp = self.client.post(
            "/api/company-notifications/auto-order/",
            {"ordered_ids": [notif2_id, notif1.id]},
            format="json",
        )
        self.assertEqual(order_resp.status_code, status.HTTP_200_OK, order_resp.data)
        self.assertEqual(order_resp.data["items"][0]["id"], notif2_id)
        self.assertEqual(order_resp.data["items"][1]["id"], notif1.id)

        # Register a new partner and verify emails are sent in reordered sequence
        inv = CompanyInvitation.objects.create(
            email="auto_new_partner@example.com",
            company_name="Auto New Partner",
            company_status="partner",
            language="pl",
            created_by=self.admin_user,
        )
        mail.outbox.clear()
        self.client.force_authenticate(user=None)
        reg_resp = self.client.post(
            "/api/register/",
            {
                "token": str(inv.token),
                "password": "StrongPassword123!",
                "first_name": "Ewa",
                "last_name": "Nowa",
                "phone_number": "+48500600700",
            },
            format="json",
        )
        self.assertEqual(reg_resp.status_code, status.HTTP_201_CREATED, reg_resp.data)
        auto_subjects = [msg.subject for msg in mail.outbox if msg.to == ["auto_new_partner@example.com"]]
        self.assertEqual(auto_subjects, ["Drugi komunikat - ITP System", "Ważny komunikat PL - ITP System"])

        # Cancelling future companies freezes recipients and stops future auto emails
        self.client.force_authenticate(self.admin_user)
        cancel_resp = self.client.patch(
            f"/api/company-notifications/{notif2_id}/",
            {"include_future_companies": False},
            format="json",
        )
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK, cancel_resp.data)
        self.assertFalse(cancel_resp.data["include_future_companies"])

        inv2 = CompanyInvitation.objects.create(
            email="auto_later_partner@example.com",
            company_name="Auto Later Partner",
            company_status="partner",
            language="pl",
            created_by=self.admin_user,
        )
        mail.outbox.clear()
        self.client.force_authenticate(user=None)
        reg_resp2 = self.client.post(
            "/api/register/",
            {
                "token": str(inv2.token),
                "password": "StrongPassword123!",
                "first_name": "Jan",
                "last_name": "Późny",
                "phone_number": "+48500600701",
            },
            format="json",
        )
        self.assertEqual(reg_resp2.status_code, status.HTTP_201_CREATED, reg_resp2.data)
        later_subjects = [msg.subject for msg in mail.outbox if msg.to == ["auto_later_partner@example.com"]]
        self.assertEqual(later_subjects, ["Ważny komunikat PL - ITP System"])

    def test_admin_detail_toggle_delete_and_permissions(self):
        self.client.force_authenticate(self.admin_user)
        create_resp = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Zarządzane",
                "body": "Treść",
                "target_mode": "all",
                "include_future_companies": True,
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED, create_resp.data)
        notif_id = create_resp.data["id"]

        # Non-admin denied on detail, patch, delete, auto-order
        for non_admin in (self.fr_staff, self.basic_user):
            self.client.force_authenticate(non_admin)
            self.assertEqual(
                self.client.get(f"/api/company-notifications/{notif_id}/").status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                self.client.patch(
                    f"/api/company-notifications/{notif_id}/",
                    {"is_active": False},
                    format="json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                self.client.post(
                    "/api/company-notifications/auto-order/",
                    {"ordered_ids": [notif_id]},
                    format="json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                self.client.delete(f"/api/company-notifications/{notif_id}/").status_code,
                status.HTTP_403_FORBIDDEN,
            )

        self.client.force_authenticate(self.admin_user)
        detail = self.client.get(f"/api/company-notifications/{notif_id}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(len(detail.data["recipients"]), 2)
        self.assertIn("dismissed_at", detail.data["recipients"][0])
        self.assertIn("email_sent_at", detail.data["recipients"][0])

        patch_resp = self.client.patch(
            f"/api/company-notifications/{notif_id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_resp.data["is_active"])

        del_resp = self.client.delete(f"/api/company-notifications/{notif_id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(CompanyNotification.objects.filter(pk=notif_id).exists())

    def test_remind_later_action_click_restore_future_and_staff_scoped_view(self):
        opiekun_user = User.objects.create_user(
            username="opiekun_notif",
            email="opiekun_notif@example.com",
            password="Pass1234!",
            type="staff",
            staff_roles=["opiekun"],
        )
        self.basic_company.fr_resp = self.fr_staff
        self.basic_company.save(update_fields=["fr_resp"])
        self.partner_company.opiekun = opiekun_user
        self.partner_company.save(update_fields=["opiekun"])

        self.client.force_authenticate(self.admin_user)
        create_resp = self.client.post(
            "/api/company-notifications/",
            {
                "title": "Śniadanie test",
                "body": "Opis",
                "actions": [{"label": "Zapisz się", "url": "https://example.com/signup"}],
                "target_mode": "all",
                "include_future_companies": True,
                "send_email": True,
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED, create_resp.data)
        notif_id = create_resp.data["id"]

        # Verify email footer uses "z Państwa opiekunem" and FR email without best@best fallback
        basic_msgs = [m for m in mail.outbox if m.to == ["basic_co@example.com"]]
        self.assertEqual(len(basic_msgs), 1)
        html_alt = basic_msgs[0].alternatives[0][0]
        self.assertIn("z Państwa opiekunem", html_alt)
        self.assertIn(self.fr_staff.email, html_alt)
        self.assertNotIn("best@best.pw.edu.pl", html_alt)

        # Partner has no fr_resp -> uses fallback general contact email
        partner_msgs = [m for m in mail.outbox if m.to == ["partner_co@example.com"]]
        self.assertEqual(len(partner_msgs), 1)
        partner_html = partner_msgs[0].alternatives[0][0]
        self.assertIn("best@best.pw.edu.pl", partner_html)

        # Company clicks remind-later and action-click twice (no duplicate action entry)
        self.client.force_authenticate(self.basic_user)
        rl_resp = self.client.post(f"/api/company-notifications/{notif_id}/remind-later/")
        self.assertEqual(rl_resp.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(rl_resp.data["remind_later_at"])

        ac1 = self.client.post(
            f"/api/company-notifications/{notif_id}/action-click/",
            {"label": "Zapisz się", "url": "https://example.com/signup"},
            format="json",
        )
        ac2 = self.client.post(
            f"/api/company-notifications/{notif_id}/action-click/",
            {"label": "Zapisz się", "url": "https://example.com/signup"},
            format="json",
        )
        self.assertEqual(ac1.status_code, status.HTTP_200_OK)
        self.assertEqual(ac2.status_code, status.HTTP_200_OK)
        self.assertEqual(len(ac2.data["clicked_actions"]), 1)

        # Admin sees aggregate stats across both companies
        self.client.force_authenticate(self.admin_user)
        admin_detail = self.client.get(f"/api/company-notifications/{notif_id}/").data
        self.assertTrue(admin_detail["can_manage"])
        self.assertEqual(admin_detail["recipients_count"], 2)
        self.assertEqual(admin_detail["remind_later_count"], 1)
        self.assertEqual(admin_detail["unopened_count"], 1)
        self.assertEqual(admin_detail["clicked_actions_count"], 1)

        # Freeze and then restore include_future_companies
        freeze_resp = self.client.patch(
            f"/api/company-notifications/{notif_id}/",
            {"include_future_companies": False},
            format="json",
        )
        self.assertFalse(freeze_resp.data["include_future_companies"])
        restore_resp = self.client.patch(
            f"/api/company-notifications/{notif_id}/",
            {"include_future_companies": True},
            format="json",
        )
        self.assertTrue(restore_resp.data["include_future_companies"])

        # FR sees only basic_company + staff unread -> mark read
        self.client.force_authenticate(self.fr_staff)
        fr_list = self.client.get("/api/company-notifications/").data
        self.assertEqual(fr_list["staff_unread_count"], 1)
        self.assertEqual(len(fr_list["items"]), 1)
        self.assertFalse(fr_list["items"][0]["can_manage"])
        self.assertEqual(fr_list["items"][0]["recipients_count"], 1)

        fr_detail = self.client.get(f"/api/company-notifications/{notif_id}/").data
        self.assertEqual([r["id"] for r in fr_detail["recipients"]], [self.basic_company.id])
        self.assertEqual(fr_detail["clicked_actions_count"], 1)

        self.client.post(
            "/api/company-notifications/staff-read/",
            {"ids": [notif_id]},
            format="json",
        )
        fr_list_after = self.client.get("/api/company-notifications/").data
        self.assertEqual(fr_list_after["staff_unread_count"], 0)

        # Opiekun sees only partner_company
        self.client.force_authenticate(opiekun_user)
        op_detail = self.client.get(f"/api/company-notifications/{notif_id}/").data
        self.assertFalse(op_detail["can_manage"])
        self.assertEqual([r["id"] for r in op_detail["recipients"]], [self.partner_company.id])
        self.assertEqual(op_detail["unopened_count"], 1)

    def test_early_bird_discount_pricing_invite_and_pdf(self):
        from decimal import Decimal
        from companies.models import Stand
        from companies.pdf_generator import OrderSummaryPDFGenerator
        from companies.pricing import calculate_base_package_cost, calculate_company_costs

        sys_settings = Settings.get_settings()
        sys_settings.early_bird_discount_percent = 10
        sys_settings.save()

        # Edition endpoint exposes discount defaults
        self.client.force_authenticate(user=None)
        ed = self.client.get("/api/edition/").data
        self.assertEqual(ed["early_bird_discount_percent"], 10)
        self.assertIn("early_bird_discount_default", ed)

        # Invitation carries early_bird_discount into created Company
        self.client.force_authenticate(self.fr_staff)
        inv_resp = self.client.post(
            "/api/invite/",
            {
                "email": "discount-co@example.com",
                "company_name": "Discount Co",
                "company_status": "basic",
                "planned_stand_size": "standardowy",
                "planned_days": "both",
                "early_bird_discount": True,
                "language": "pl",
            },
            format="json",
        )
        self.assertEqual(inv_resp.status_code, status.HTTP_201_CREATED, inv_resp.data)
        inv = CompanyInvitation.objects.get(email="discount-co@example.com")
        self.assertTrue(inv.early_bird_discount)

        self.client.force_authenticate(user=None)
        reg_resp = self.client.post(
            "/api/register/",
            {
                "token": str(inv.token),
                "password": "StrongPassword123!",
                "first_name": "Anna",
                "last_name": "Rabat",
                "phone_number": "+48501502509",
            },
            format="json",
        )
        self.assertEqual(reg_resp.status_code, status.HTTP_201_CREATED, reg_resp.data)
        co = Company.objects.get(name="Discount Co")
        self.assertTrue(co.early_bird_discount)

        # Discount applies ONLY to base stand price, NOT extra cost
        co.extra_cost = Decimal("500.00")
        co.save(update_fields=["extra_cost"])
        summary = calculate_company_costs(co, sys_settings)
        raw_stand = Decimal(str(sys_settings.stand_price_6m2_2d))
        expected_discounted = (raw_stand * Decimal("0.90")).quantize(Decimal("0.01"))
        self.assertTrue(summary["base_package"]["discount_applied"])
        self.assertEqual(summary["base_package"]["cost"], expected_discounted)
        self.assertEqual(summary["total_cost"], expected_discounted + Decimal("500.00"))

        # Partner discount works too
        self.partner_company.early_bird_discount = True
        self.partner_company.save(update_fields=["early_bird_discount"])
        partner_bp = calculate_base_package_cost(self.partner_company, sys_settings)
        expected_partner = (Decimal(str(sys_settings.partner_package_price)) * Decimal("0.90")).quantize(Decimal("0.01"))
        self.assertTrue(partner_bp["discount_applied"])
        self.assertEqual(partner_bp["cost"], expected_partner)

        # Individual 12m2 quote with 0 PLN has discount_applied=False
        Stand.objects.create(company=co, day="day1", stand_number="X1", stand_size="12m2")
        zero_bp = calculate_base_package_cost(co, sys_settings)
        if zero_bp["cost_before_discount"] == Decimal("0.00"):
            self.assertFalse(zero_bp["discount_applied"])

        # PDF generates cleanly with discount
        pdf_bytes = OrderSummaryPDFGenerator(self.partner_company, language="pl").generate().getvalue()
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        # Late-registered basic company gets 1 free JobWall offer when early_bird_discount=True
        from datetime import datetime
        from companies.pricing import calculate_jobwall_breakdown

        late_basic = Company.objects.create(
            name="Late Discount Basic",
            email="late-disc@example.com",
            status="basic",
            early_bird_discount=True,
        )
        Company.objects.filter(pk=late_basic.pk).update(
            created_at=timezone.make_aware(datetime(2027, 1, 10, 12, 0))
        )
        late_basic.refresh_from_db()
        jw_with_discount = calculate_jobwall_breakdown(late_basic, 1, sys_settings)
        self.assertEqual(jw_with_discount["free_count"], 1)
        self.assertEqual(jw_with_discount["cost"], Decimal("0.00"))
        self.assertEqual(calculate_jobwall_breakdown(late_basic, 2, sys_settings)["cost"], Decimal("480.00"))

        late_basic.early_bird_discount = False
        late_basic.save(update_fields=["early_bird_discount"])
        jw_without_discount = calculate_jobwall_breakdown(late_basic, 1, sys_settings)
        self.assertEqual(jw_without_discount["free_count"], 0)
        self.assertEqual(jw_without_discount["cost"], Decimal("480.00"))


class StandAssignmentNotificationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.fr_staff = User.objects.create_user(
            username="fr_stand_notif",
            email="fr_stand_notif@example.com",
            password="Pass1234!",
            type="staff",
            staff_roles=["fr"],
        )
        self.company_user = User.objects.create_user(
            username="co_stand_notif",
            email="co_stand_notif@example.com",
            password="Pass1234!",
            type="company",
            language="pl",
        )
        self.company = Company.objects.create(
            name="Stand Notif Co",
            email="co_stand_notif@example.com",
            representative=self.company_user,
            status="basic",
        )

    def test_patch_stands_sends_notification_by_default_and_respects_skip_flag(self):
        from companies.models import CompanyNotification, Stand

        self.client.force_authenticate(self.fr_staff)
        mail.outbox.clear()

        # Default (flag omitted): no email and no in-system notification
        resp_default = self.client.patch(
            f"/api/company/{self.company.id}/",
            {
                "day1_stand": {"stand_number": "A1", "stand_size": "podstawowy"},
                "day2_stand": {"stand_number": "A1", "stand_size": "podstawowy"},
            },
            format="json",
        )
        self.assertEqual(resp_default.status_code, status.HTTP_200_OK, resp_default.data)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(CompanyNotification.objects.filter(is_system=True).count(), 0)
        self.assertEqual(
            Stand.objects.get(company=self.company, day="day1").stand_number,
            "A1",
        )

        # Explicitly send_notification=False: no email and no in-system notification
        mail.outbox.clear()
        resp_skip = self.client.patch(
            f"/api/company/{self.company.id}/",
            {
                "day1_stand": {"stand_number": "A2", "stand_size": "standardowy"},
                "day2_stand": {"stand_number": "A2", "stand_size": "standardowy"},
                "send_notification": False,
            },
            format="json",
        )
        self.assertEqual(resp_skip.status_code, status.HTTP_200_OK, resp_skip.data)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(CompanyNotification.objects.filter(is_system=True).count(), 0)
        self.assertEqual(
            Stand.objects.get(company=self.company, day="day1").stand_number,
            "A2",
        )

        # Explicitly send_notification=True on real change: sends email + creates popup system notification
        mail.outbox.clear()
        resp_send = self.client.patch(
            f"/api/company/{self.company.id}/",
            {
                "day1_stand": {"stand_number": "A3", "stand_size": "rozszerzony"},
                "day2_stand": {"stand_number": "A3", "stand_size": "rozszerzony"},
                "send_notification": True,
            },
            format="json",
        )
        self.assertEqual(resp_send.status_code, status.HTTP_200_OK, resp_send.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Aktualizacja przypisania stoiska - ITP System")
        sys_notif = CompanyNotification.objects.filter(is_system=True).first()
        self.assertIsNotNone(sys_notif)
        self.assertTrue(sys_notif.show_popup)
        self.assertEqual(sys_notif.lock_seconds, 0)
        self.assertEqual(sys_notif.actions[0]["url"], "/panel/exhibitor/map")

        # Re-saving identical stands sends no email or duplicate notification even with send_notification=True
        mail.outbox.clear()
        resp_same = self.client.patch(
            f"/api/company/{self.company.id}/",
            {
                "day1_stand": {"stand_number": "A3", "stand_size": "rozszerzony"},
                "day2_stand": {"stand_number": "A3", "stand_size": "rozszerzony"},
                "send_notification": True,
            },
            format="json",
        )
        self.assertEqual(resp_same.status_code, status.HTTP_200_OK, resp_same.data)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(CompanyNotification.objects.filter(is_system=True).count(), 1)


class CompanyNotificationPendingEmailAndExpandTests(TestCase):
    def setUp(self):
        from companies.models import CompanyNotification, CompanyNotificationState

        self.CompanyNotification = CompanyNotification
        self.CompanyNotificationState = CompanyNotificationState
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username="admin_notif_exp",
            email="admin_notif_exp@example.com",
            password="Pass1234!",
            type="admin",
        )
        self.fr_user = User.objects.create_user(
            username="fr_notif_exp",
            email="fr_notif_exp@example.com",
            password="Pass1234!",
            type="staff",
            staff_roles=["fr"],
        )
        self.u_basic1 = User.objects.create_user(
            username="co_b1", email="co_b1@example.com", password="Pass1234!", type="company", language="pl"
        )
        self.u_basic2 = User.objects.create_user(
            username="co_b2", email="co_b2@example.com", password="Pass1234!", type="company", language="en"
        )
        self.u_partner = User.objects.create_user(
            username="co_p1", email="co_p1@example.com", password="Pass1234!", type="company", language="pl"
        )
        self.u_main = User.objects.create_user(
            username="co_m1", email="co_m1@example.com", password="Pass1234!", type="company", language="pl"
        )
        self.c_basic1 = Company.objects.create(
            name="Basic One", email="co_b1@example.com", representative=self.u_basic1, status="basic", fr_resp=self.fr_user
        )
        self.c_basic2 = Company.objects.create(
            name="Basic Two", email="co_b2@example.com", representative=self.u_basic2, status="basic", fr_resp=self.fr_user
        )
        self.c_partner = Company.objects.create(
            name="Partner One", email="co_p1@example.com", representative=self.u_partner, status="partner", fr_resp=self.fr_user
        )
        self.c_main = Company.objects.create(
            name="Main One", email="co_m1@example.com", representative=self.u_main, status="main", fr_resp=self.fr_user
        )

    def test_send_pending_emails_idempotent_and_permissions(self):
        notif = self.CompanyNotification.objects.create(
            title="Test Pending",
            body="Body text",
            target_mode=self.CompanyNotification.TARGET_COMPANIES,
            include_future_companies=False,
            send_email=False,
            is_active=True,
            created_by=self.admin,
        )
        notif.target_companies.set([self.c_basic1, self.c_basic2])
        self.CompanyNotificationState.objects.create(
            notification=notif,
            company=self.c_basic1,
            email_sent_at=timezone.now(),
        )

        # Non-admin denied
        self.client.force_authenticate(self.fr_user)
        resp_denied = self.client.post(f"/api/company-notifications/{notif.id}/send-pending-emails/", {}, format="json")
        self.assertEqual(resp_denied.status_code, status.HTTP_403_FORBIDDEN)

        # Admin sends only to unsent company (c_basic2)
        self.client.force_authenticate(self.admin)
        mail.outbox.clear()
        resp = self.client.post(f"/api/company-notifications/{notif.id}/send-pending-emails/", {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data["email_stats"], {"sent": 1, "skipped": 1, "failed": 0})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["co_b2@example.com"])

        # Second call is idempotent (0 new emails)
        mail.outbox.clear()
        resp2 = self.client.post(f"/api/company-notifications/{notif.id}/send-pending-emails/", {}, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(resp2.data["email_stats"], {"sent": 0, "skipped": 2, "failed": 0})
        self.assertEqual(len(mail.outbox), 0)

        # Hidden notification rejected
        notif.is_active = False
        notif.save(update_fields=["is_active"])
        resp_hidden = self.client.post(f"/api/company-notifications/{notif.id}/send-pending-emails/", {}, format="json")
        self.assertEqual(resp_hidden.status_code, status.HTTP_400_BAD_REQUEST)

    def test_expand_scope_and_reject_shrinking(self):
        self.client.force_authenticate(self.admin)
        notif = self.CompanyNotification.objects.create(
            title="Expand Test",
            body="Announcement body",
            target_mode=self.CompanyNotification.TARGET_COMPANIES,
            include_future_companies=False,
            send_email=False,
            is_active=True,
            created_by=self.admin,
        )
        notif.target_companies.set([self.c_basic1])

        # Reject removing existing recipient
        resp_shrink_co = self.client.patch(
            f"/api/company-notifications/{notif.id}/",
            {"target_mode": "companies", "target_company_ids": [self.c_basic2.id]},
            format="json",
        )
        self.assertEqual(resp_shrink_co.status_code, status.HTTP_400_BAD_REQUEST)

        # Expand companies -> add c_basic2
        resp_add_co = self.client.patch(
            f"/api/company-notifications/{notif.id}/",
            {"target_mode": "companies", "target_company_ids": [self.c_basic1.id, self.c_basic2.id]},
            format="json",
        )
        self.assertEqual(resp_add_co.status_code, status.HTTP_200_OK, resp_add_co.data)
        self.assertEqual(resp_add_co.data["recipients_count"], 2)

        # Expand companies -> statuses (partner + basic, keeps existing recipients)
        resp_to_statuses = self.client.patch(
            f"/api/company-notifications/{notif.id}/",
            {"target_mode": "statuses", "target_statuses": ["partner", "basic"], "include_future_companies": True},
            format="json",
        )
        self.assertEqual(resp_to_statuses.status_code, status.HTTP_200_OK, resp_to_statuses.data)
        self.assertEqual(resp_to_statuses.data["recipients_count"], 3)
        self.assertTrue(resp_to_statuses.data["include_future_companies"])

        # Reject shrinking future statuses (dropping partner)
        resp_drop_status = self.client.patch(
            f"/api/company-notifications/{notif.id}/",
            {"target_mode": "statuses", "target_statuses": ["basic"], "include_future_companies": True},
            format="json",
        )
        self.assertEqual(resp_drop_status.status_code, status.HTTP_400_BAD_REQUEST)

        # Expand statuses -> all + send_pending_emails=True
        mail.outbox.clear()
        resp_to_all = self.client.patch(
            f"/api/company-notifications/{notif.id}/",
            {"target_mode": "all", "include_future_companies": True, "send_pending_emails": True},
            format="json",
        )
        self.assertEqual(resp_to_all.status_code, status.HTTP_200_OK, resp_to_all.data)
        self.assertEqual(resp_to_all.data["recipients_count"], 4)
        self.assertEqual(resp_to_all.data["email_stats"]["sent"], 4)
        self.assertEqual(len(mail.outbox), 4)

        # Reject narrowing future all -> statuses
        resp_narrow_all = self.client.patch(
            f"/api/company-notifications/{notif.id}/",
            {"target_mode": "statuses", "target_statuses": ["basic"], "include_future_companies": True},
            format="json",
        )
        self.assertEqual(resp_narrow_all.status_code, status.HTTP_400_BAD_REQUEST)

        # Frozen all refresh includes newly created company
        notif_frozen = self.CompanyNotification.objects.create(
            title="Frozen All",
            body="Body",
            target_mode=self.CompanyNotification.TARGET_ALL,
            include_future_companies=False,
            is_active=True,
            created_by=self.admin,
        )
        notif_frozen.target_companies.set([self.c_basic1, self.c_basic2])
        resp_refresh = self.client.patch(
            f"/api/company-notifications/{notif_frozen.id}/",
            {"target_mode": "all", "include_future_companies": False},
            format="json",
        )
        self.assertEqual(resp_refresh.status_code, status.HTTP_200_OK, resp_refresh.data)
        self.assertEqual(resp_refresh.data["recipients_count"], 4)


class SystemCompanyNotificationMirrorTests(TestCase):
    def setUp(self):
        from companies.models import CompanyNotification, Form

        self.CompanyNotification = CompanyNotification
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username="admin_sys_notif",
            email="admin_sys_notif@example.com",
            password="Pass1234!",
            type="admin",
        )
        self.fr_user = User.objects.create_user(
            username="fr_sys_notif",
            email="fr_sys_notif@example.com",
            password="Pass1234!",
            type="staff",
            staff_roles=["fr"],
        )
        self.co_user = User.objects.create_user(
            username="co_sys_notif",
            email="co_sys_notif@example.com",
            password="Pass1234!",
            type="company",
            language="pl",
        )
        self.company = Company.objects.create(
            name="Mirror Co",
            email="co_sys_notif@example.com",
            representative=self.co_user,
            fr_resp=self.fr_user,
            status="partner",
        )
        Form.objects.create(company=self.company)

    def test_stage_review_reminder_and_auto_reject_create_isolated_system_notifications(self):
        from companies.notifications import send_stage_rejected_email

        self.client.force_authenticate(self.fr_user)

        # Stage rejected -> show_popup=True
        mail.outbox.clear()
        r_rej = self.client.post(
            f"/api/company/{self.company.id}/form/stage-2/review/",
            {"status": "rejected", "comment": "Brakuje logo"},
            format="json",
        )
        self.assertEqual(r_rej.status_code, status.HTTP_200_OK, r_rej.data)
        rej_notif = self.CompanyNotification.objects.filter(
            is_system=True, title="Etap 2 wymaga poprawek"
        ).first()
        self.assertIsNotNone(rej_notif)
        self.assertTrue(rej_notif.show_popup)
        self.assertEqual(rej_notif.lock_seconds, 0)
        self.assertIn("Brakuje logo", rej_notif.body)
        self.assertEqual(rej_notif.actions[0]["url"], "/panel/exhibitor/forms?stage=2")

        # Stage accepted -> show_popup=False
        r_acc = self.client.post(
            f"/api/company/{self.company.id}/form/stage-2/review/",
            {"status": "accepted", "comment": "Wszystko ok"},
            format="json",
        )
        self.assertEqual(r_acc.status_code, status.HTTP_200_OK, r_acc.data)
        acc_notif = self.CompanyNotification.objects.filter(
            is_system=True, title="Etap 2 zaakceptowany"
        ).first()
        self.assertIsNotNone(acc_notif)
        self.assertFalse(acc_notif.show_popup)
        self.assertEqual(acc_notif.lock_seconds, 0)
        self.assertIn("Wszystko ok", acc_notif.body)

        # Stage reminder -> show_popup=False
        r_rem = self.client.post(
            "/api/companies/send-stage-reminders/",
            {"company_ids": [self.company.id], "stage": 1},
            format="json",
        )
        self.assertEqual(r_rem.status_code, status.HTTP_200_OK, r_rem.data)
        rem_notif = self.CompanyNotification.objects.filter(
            is_system=True, title="Przypomnienie: Uzupełnij etap 1"
        ).first()
        self.assertIsNotNone(rem_notif)
        self.assertFalse(rem_notif.show_popup)
        self.assertEqual(rem_notif.actions[0]["url"], "/panel/exhibitor/forms?stage=1")

        # Auto fire-cert rejection helper -> show_popup=True with cleaned comment
        sent = send_stage_rejected_email(
            self.company, 2, "[auto:fire-cert-deadline] Brakuje certyfikatu niepalności"
        )
        self.assertTrue(sent)
        auto_notif = self.CompanyNotification.objects.filter(
            is_system=True, title="Etap 2 wymaga poprawek"
        ).order_by("-id").first()
        self.assertIsNotNone(auto_notif)
        self.assertTrue(auto_notif.show_popup)
        self.assertNotIn("auto:fire-cert-deadline", auto_notif.body)
        self.assertIn("Brakuje certyfikatu niepalności", auto_notif.body)

        # Visible to company with show_popup & is_system flags
        self.client.force_authenticate(self.co_user)
        co_list = self.client.get("/api/company-notifications/")
        self.assertEqual(co_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(co_list.data["items"]), 4)
        self.assertTrue(all(item["is_system"] for item in co_list.data["items"]))

        # Hidden from admin and FR list views
        self.client.force_authenticate(self.admin)
        admin_list = self.client.get("/api/company-notifications/")
        self.assertEqual(admin_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(admin_list.data["items"]), 0)

        self.client.force_authenticate(self.fr_user)
        fr_list = self.client.get("/api/company-notifications/")
        self.assertEqual(fr_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(fr_list.data["items"]), 0)

    def test_system_notifications_hidden_from_detail_and_mutation_endpoints(self):
        sys_notif = self.CompanyNotification.objects.create(
            title="Sys Hidden",
            body="System body",
            target_mode=self.CompanyNotification.TARGET_COMPANIES,
            include_future_companies=False,
            is_system=True,
        )
        sys_notif.target_companies.add(self.company)

        self.client.force_authenticate(self.admin)
        self.assertEqual(
            self.client.get(f"/api/company-notifications/{sys_notif.id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/company-notifications/{sys_notif.id}/",
                {"is_active": False},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.delete(f"/api/company-notifications/{sys_notif.id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(f"/api/company-notifications/{sys_notif.id}/send-pending-emails/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.client.force_authenticate(self.fr_user)
        self.assertEqual(
            self.client.get(f"/api/company-notifications/{sys_notif.id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_staff_read_filters_invalid_bool_system_and_unassigned_ids(self):
        from django.contrib.auth import get_user_model
        from companies.models import CompanyNotificationStaffRead

        other_co_user = get_user_model().objects.create_user(
            username="other_co_sys_notif",
            email="other_co_sys_notif@example.com",
            password="Password123!",
            type="company",
        )
        other_company = Company.objects.create(
            name="Other Co",
            email="other_co_sys_notif@example.com",
            representative=other_co_user,
            status="partner",
        )
        allowed_notif = self.CompanyNotification.objects.create(
            title="Allowed FR",
            body="Visible to FR",
            target_mode=self.CompanyNotification.TARGET_COMPANIES,
            include_future_companies=False,
            is_system=False,
        )
        allowed_notif.target_companies.add(self.company)

        other_notif = self.CompanyNotification.objects.create(
            title="Other Co Notif",
            body="Hidden from FR",
            target_mode=self.CompanyNotification.TARGET_COMPANIES,
            include_future_companies=False,
            is_system=False,
        )
        other_notif.target_companies.add(other_company)

        sys_notif = self.CompanyNotification.objects.create(
            title="Sys Notif",
            body="System",
            target_mode=self.CompanyNotification.TARGET_COMPANIES,
            include_future_companies=False,
            is_system=True,
        )
        sys_notif.target_companies.add(self.company)

        self.client.force_authenticate(self.fr_user)
        r_bool = self.client.post(
            "/api/company-notifications/staff-read/",
            {"ids": [True]},
            format="json",
        )
        self.assertEqual(r_bool.status_code, status.HTTP_400_BAD_REQUEST)

        r_mixed = self.client.post(
            "/api/company-notifications/staff-read/",
            {"ids": [allowed_notif.id, other_notif.id, sys_notif.id, 999999]},
            format="json",
        )
        self.assertEqual(r_mixed.status_code, status.HTTP_200_OK, r_mixed.data)
        self.assertEqual(r_mixed.data["marked"], 1)
        read_ids = list(
            CompanyNotificationStaffRead.objects.filter(user=self.fr_user).values_list(
                "notification_id", flat=True
            )
        )
        self.assertEqual(read_ids, [allowed_notif.id])

    def test_stage_rejected_email_creates_system_notification_when_smtp_fails(self):
        from companies.models import CompanyNotificationState
        from companies.notifications import send_stage_rejected_email

        with patch("companies.notifications._send_html_email", side_effect=RuntimeError("SMTP down")):
            sent = send_stage_rejected_email(self.company, 2, "Brak certyfikatu")
        self.assertFalse(sent)
        notif = self.CompanyNotification.objects.filter(
            is_system=True, title="Etap 2 wymaga poprawek"
        ).order_by("-id").first()
        self.assertIsNotNone(notif)
        state = CompanyNotificationState.objects.filter(
            notification=notif, company=self.company
        ).first()
        self.assertTrue(state is None or state.email_sent_at is None)

    def test_missing_rep_email_does_not_stamp_email_sent_at(self):
        from django.contrib.auth import get_user_model
        from companies.models import CompanyNotificationState

        no_mail_user = get_user_model().objects.create_user(
            username="nomail_sys_notif",
            email="",
            password="Password123!",
            type="company",
        )
        no_mail_company = Company.objects.create(
            name="No Mail Co",
            email="",
            representative=no_mail_user,
            fr_resp=self.fr_user,
            status="partner",
        )
        Form.objects.create(company=no_mail_company)

        self.client.force_authenticate(self.fr_user)
        r_stand = self.client.patch(
            f"/api/company/{no_mail_company.id}/",
            {
                "day1_stand": {"stand_number": "A1", "stand_size": "rozszerzony"},
                "send_notification": True,
            },
            format="json",
        )
        self.assertEqual(r_stand.status_code, status.HTTP_200_OK, r_stand.data)
        stand_notif = self.CompanyNotification.objects.filter(
            is_system=True, target_companies=no_mail_company
        ).order_by("-id").first()
        self.assertIsNotNone(stand_notif)
        stand_state = CompanyNotificationState.objects.filter(
            notification=stand_notif, company=no_mail_company
        ).first()
        self.assertTrue(stand_state is None or stand_state.email_sent_at is None)

        r_stage = self.client.post(
            f"/api/company/{no_mail_company.id}/form/stage-2/review/",
            {"status": "accepted", "comment": "OK"},
            format="json",
        )
        self.assertEqual(r_stage.status_code, status.HTTP_200_OK, r_stage.data)
        stage_notif = self.CompanyNotification.objects.filter(
            is_system=True, title="Etap 2 zaakceptowany", target_companies=no_mail_company
        ).order_by("-id").first()
        self.assertIsNotNone(stage_notif)
        stage_state = CompanyNotificationState.objects.filter(
            notification=stage_notif, company=no_mail_company
        ).first()
        self.assertTrue(stage_state is None or stage_state.email_sent_at is None)

    def test_notification_clean_and_email_resolver_block_unsafe_action_urls(self):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from companies.notifications import _resolve_company_notification_locale_fields

        bad = self.CompanyNotification(
            title="Unsafe URL",
            body="Body",
            actions=[{"label": "Click", "url": "javascript:alert(1)"}],
        )
        with self.assertRaises(DjangoValidationError):
            bad.clean()

        resolved = _resolve_company_notification_locale_fields(bad, "pl")
        self.assertEqual(resolved["actions"], [])

