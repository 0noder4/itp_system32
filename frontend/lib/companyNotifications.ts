import type { Locale } from "./i18n";

export const COMPANY_NOTIFICATIONS_SWR_KEY = "/api/company-notifications/";

export type CompanyNotificationTargetMode = "all" | "statuses" | "companies";

export interface CompanyNotificationAction {
  label: string;
  url: string;
}

export interface CompanyNotificationClickedAction {
  label: string;
  url: string;
  clicked_at: string;
}

export interface CompanyNotificationItem {
  id: number;
  title: string;
  heading: string;
  body: string;
  actions: CompanyNotificationAction[];
  title_en: string;
  heading_en: string;
  body_en: string;
  actions_en: CompanyNotificationAction[];
  lock_seconds: number;
  include_future_companies: boolean;
  auto_send_order: number;
  created_at: string;
  lock_completed_at: string | null;
  remind_later_at?: string | null;
  clicked_actions?: CompanyNotificationClickedAction[];
  dismissed_at: string | null;
  email_sent_at?: string | null;
  show_popup?: boolean;
  is_system?: boolean;
  is_new: boolean;
}

export interface CompanyNotificationsResponse {
  popup_enabled: boolean;
  lock_seconds: number;
  unread_count: number;
  items: CompanyNotificationItem[];
}

export interface AdminCompanyNotificationItem {
  id: number;
  title: string;
  heading: string;
  body: string;
  actions: CompanyNotificationAction[];
  title_en: string;
  heading_en: string;
  body_en: string;
  actions_en: CompanyNotificationAction[];
  target_mode: CompanyNotificationTargetMode;
  target_statuses: string[];
  target_company_ids: number[];
  include_future_companies: boolean;
  lock_seconds: number;
  custom_lock_seconds: number | null;
  send_email: boolean;
  auto_send_order: number;
  is_active: boolean;
  recipients_count: number;
  dismissed_count: number;
  remind_later_count?: number;
  read_count?: number;
  unopened_count?: number;
  clicked_actions_count?: number;
  email_sent_count: number;
  can_manage?: boolean;
  staff_read_at?: string | null;
  created_by_label: string;
  created_at: string;
}

export interface AdminCompanyNotificationRecipient {
  id: number;
  name: string;
  email: string;
  status: string;
  dismissed_at: string | null;
  remind_later_at?: string | null;
  lock_completed_at: string | null;
  clicked_actions?: CompanyNotificationClickedAction[];
  email_sent_at: string | null;
}

export interface AdminCompanyNotificationDetailResponse
  extends AdminCompanyNotificationItem {
  recipients: AdminCompanyNotificationRecipient[];
}

export interface AdminCompanyNotificationsResponse {
  popup_enabled: boolean;
  lock_seconds: number;
  staff_unread_count?: number;
  items: AdminCompanyNotificationItem[];
}

export interface CreateCompanyNotificationPayload {
  title: string;
  heading: string;
  body: string;
  actions: CompanyNotificationAction[];
  title_en: string;
  heading_en: string;
  body_en: string;
  actions_en: CompanyNotificationAction[];
  target_mode: CompanyNotificationTargetMode;
  target_statuses: string[];
  target_company_ids: number[];
  include_future_companies: boolean;
  lock_seconds: number;
  send_email: boolean;
}

export interface CreateCompanyNotificationResponse
  extends AdminCompanyNotificationDetailResponse {
  email_stats?: {
    sent: number;
    skipped: number;
    failed: number;
  };
}

export function resolveLocalizedNotification(
  item: Pick<
    CompanyNotificationItem,
    "title" | "heading" | "body" | "actions" | "title_en" | "heading_en" | "body_en" | "actions_en"
  >,
  locale: Locale
): {
  title: string;
  heading: string;
  body: string;
  actions: CompanyNotificationAction[];
} {
  if (locale === "en") {
    return {
      title: item.title_en?.trim() || item.title,
      heading: item.heading_en?.trim() || item.heading,
      body: item.body_en?.trim() || item.body,
      actions:
        item.actions_en && item.actions_en.length > 0
          ? item.actions_en
          : item.actions || [],
    };
  }
  return {
    title: item.title,
    heading: item.heading,
    body: item.body,
    actions: item.actions || [],
  };
}

export function isPlaceholderActionUrl(url: string): boolean {
  const trimmed = (url || "").trim();
  return !trimmed || trimmed === "#";
}

export function isSafeActionUrl(url: string): boolean {
  const trimmed = (url || "").trim();
  if (!trimmed) return false;
  if (trimmed === "#") return true;
  if (trimmed.startsWith("/") && !trimmed.startsWith("//")) return true;
  const lowered = trimmed.toLowerCase();
  return lowered.startsWith("https://") || lowered.startsWith("http://");
}
