from django.urls import path
from . import views

urlpatterns = [
    path('companies/', views.CompanyListView.as_view(), name='company-list'),
    path('company/<int:id>/', views.CompanyDetailView.as_view(), name='company-detail'),

    path('invitations/', views.CompanyInvitationListView.as_view(), name='invitation-list'),
    path('invitation/<int:id>/', views.CompanyInvitationDetailView.as_view(), name='invitation-detail'),
    path('invite/', views.CompanyInvitationView.as_view()),
    path('register/', views.CompanyRegistrationView.as_view()),

    # Equipment items - public catalog
    path('equipment-items/', views.EquipmentItemsView.as_view(), name='equipment-items'),
    
    # Form stages - każdy etap ma endpoint który obsługuje wszystkie powiązane dane
    path('company/<int:company_id>/form/stage-1/', views.FormStage1View.as_view(), name='form-stage-1'),
    path('company/<int:company_id>/form/stage-2/', views.FormStage2View.as_view(), name='form-stage-2'),
    path('company/<int:company_id>/form/stage-3/', views.FormStage3View.as_view(), name='form-stage-3'),
    path('company/<int:company_id>/form/stage-4/', views.FormStage4View.as_view(), name='form-stage-4'),
    path('company/<int:company_id>/form/stage-5/', views.FormStage5View.as_view(), name='form-stage-5'),

    # Form review - FR może akceptować/odrzucać etapy formularza
    path('company/<int:company_id>/form/stage-<int:stage_num>/review/', views.FormReviewView.as_view(), name='form-review'),

    # Feedbacks - pobierz wszystkie feedbacki dla firmy
    path('company/<int:company_id>/feedbacks/', views.CompanyFeedbackListView.as_view(), name='company-feedbacks'),
    
    # Form status - consolidates form completion flags and latest feedbacks
    path('company/<int:company_id>/form/status/', views.FormStatusView.as_view(), name='form-status'),
    
    # Jobwall price
    path('jobwall-price/', views.JobwallPriceView.as_view(), name='jobwall-price'),
    path('company/<int:company_id>/cost-summary/', views.CompanyCostSummaryView.as_view(), name='company-cost-summary'),

    # Edition number (public — app name / browser title)
    path('edition/', views.EditionNumberView.as_view(), name='edition-number'),

    # Terms PDF (Stage 1 dialog)
    path('terms-pdf/', views.TermsPdfView.as_view(), name='terms-pdf'),

    # Carpet catalog image (Stage 2 dialog for partners)
    path('carpet-catalog/', views.CarpetCatalogView.as_view(), name='carpet-catalog'),
    
    # Lunch price
    path('lunch-price/', views.LunchPriceView.as_view(), name='lunch-price'),
    
    # Stage deadlines / invitation reminder settings
    path('stage-deadlines/', views.StageDeadlinesView.as_view(), name='stage-deadlines'),
    path(
        'invitation-reminder-settings/',
        views.InvitationReminderSettingsView.as_view(),
        name='invitation-reminder-settings',
    ),
    
    # Send stage / invitation reminders
    path('companies/send-stage-reminders/', views.SendStageReminderView.as_view(), name='send-stage-reminders'),
    path('invitations/send-reminders/', views.SendInvitationRemindersView.as_view(), name='send-invitation-reminders'),
    
    # Order summary PDF
    path('company/<int:company_id>/order-summary-pdf/', views.OrderSummaryPDFView.as_view(), name='order-summary-pdf'),

    # Export - CSV/XLSX/media export of company data
    path('export/csv/', views.ExportCSVView.as_view(), name='export-csv'),
    path('export/xlsx/', views.ExportXLSXView.as_view(), name='export-xlsx'),
    path('export/logos/', views.ExportLogosView.as_view(), name='export-logos'),
    path('export/media/', views.ExportMediaFilesView.as_view(), name='export-media'),

    # Hall map layout editor
    path('map-layout/', views.MapLayoutView.as_view(), name='map-layout'),
    path(
        'map-layout/repartition-options/',
        views.MapLayoutRepartitionOptionsView.as_view(),
        name='map-layout-repartition-options',
    ),
    path(
        'map-layout/repartition-validate/',
        views.MapLayoutRepartitionValidateView.as_view(),
        name='map-layout-repartition-validate',
    ),
    path(
        'map-layout/repartition/',
        views.MapLayoutRepartitionView.as_view(),
        name='map-layout-repartition',
    ),
    path('map-layout/reset/', views.MapLayoutResetView.as_view(), name='map-layout-reset'),

    # Catalogue export → Strapi (targus website)
    path(
        'website-export/catalogue/preview/',
        views.WebsiteCataloguePreviewView.as_view(),
        name='website-catalogue-preview',
    ),
    path(
        'website-export/catalogue/remove/',
        views.WebsiteCatalogueRemoveView.as_view(),
        name='website-catalogue-remove',
    ),
    path(
        'website-export/catalogue/',
        views.WebsiteCatalogueExportView.as_view(),
        name='website-catalogue-export',
    ),
    path('faq/', views.FAQListCreateView.as_view(), name='faq-list-create'),
    path('faq/<int:pk>/', views.FAQDetailView.as_view(), name='faq-detail'),
    path(
        'company-notifications/',
        views.CompanyNotificationListCreateView.as_view(),
        name='company-notifications',
    ),
    path(
        'company-notifications/auto-order/',
        views.CompanyNotificationAutoOrderView.as_view(),
        name='company-notification-auto-order',
    ),
    path(
        'company-notifications/staff-read/',
        views.CompanyNotificationStaffReadView.as_view(),
        name='company-notification-staff-read',
    ),
    path(
        'company-notifications/<int:pk>/',
        views.CompanyNotificationDetailView.as_view(),
        name='company-notification-detail',
    ),
    path(
        'company-notifications/<int:pk>/send-pending-emails/',
        views.CompanyNotificationSendPendingEmailsView.as_view(),
        name='company-notification-send-pending-emails',
    ),
    path(
        'company-notifications/<int:pk>/complete-lock/',
        views.CompanyNotificationCompleteLockView.as_view(),
        name='company-notification-complete-lock',
    ),
    path(
        'company-notifications/<int:pk>/remind-later/',
        views.CompanyNotificationRemindLaterView.as_view(),
        name='company-notification-remind-later',
    ),
    path(
        'company-notifications/<int:pk>/action-click/',
        views.CompanyNotificationActionClickView.as_view(),
        name='company-notification-action-click',
    ),
    path(
        'company-notifications/<int:pk>/dismiss/',
        views.CompanyNotificationDismissView.as_view(),
        name='company-notification-dismiss',
    ),
]