"use client";

import React from "react";
import useSWR, { mutate as globalMutate } from "swr";
import {
  Eye,
  EyeOff,
  ListOrdered,
  Mail,
  MousePointerClick,
  RotateCcw,
  Send,
  UserPlus,
} from "lucide-react";
import { toast } from "sonner";
import { apiClient, fetcher } from "@/lib/api";
import { useTranslation, type Locale } from "@/lib/i18n";
import {
  COMPANY_NOTIFICATIONS_SWR_KEY,
  resolveLocalizedNotification,
  type AdminCompanyNotificationDetailResponse,
  type CompanyNotificationTargetMode,
  type CreateCompanyNotificationResponse,
} from "@/lib/companyNotifications";
import type { Company } from "@/lib/types";
import { CompanyNotificationCardContent } from "@/components/exhibitor/CompanyNotificationCardContent";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

const PACKAGE_OPTIONS: Array<"main" | "partner" | "basic"> = [
  "main",
  "partner",
  "basic",
];

const MODE_RANK: Record<CompanyNotificationTargetMode, number> = {
  companies: 1,
  statuses: 2,
  all: 3,
};

interface SentCompanyNotificationDetailDialogProps {
  notificationId: number | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onOpenAutoQueue?: () => void;
}

export function SentCompanyNotificationDetailDialog({
  notificationId,
  open,
  onOpenChange,
  onOpenAutoQueue,
}: SentCompanyNotificationDetailDialogProps) {
  const { t, locale } = useTranslation();
  const [previewLocale, setPreviewLocale] = React.useState<Locale>("pl");
  const [previewDontRemind, setPreviewDontRemind] = React.useState(false);
  const [isUpdating, setIsUpdating] = React.useState(false);
  const [confirmSendEmails, setConfirmSendEmails] = React.useState(false);
  const [isSendingEmails, setIsSendingEmails] = React.useState(false);
  const [expandOpen, setExpandOpen] = React.useState(false);
  const [expandMode, setExpandMode] = React.useState<CompanyNotificationTargetMode>("companies");
  const [expandStatuses, setExpandStatuses] = React.useState<string[]>([]);
  const [expandCompanyIds, setExpandCompanyIds] = React.useState<number[]>([]);
  const [expandIncludeFuture, setExpandIncludeFuture] = React.useState(false);
  const [expandSendEmails, setExpandSendEmails] = React.useState(false);
  const [expandSearch, setExpandSearch] = React.useState("");

  const detailKey =
    open && notificationId !== null
      ? `${COMPANY_NOTIFICATIONS_SWR_KEY}${notificationId}/`
      : null;

  const { data, isLoading, mutate } =
    useSWR<AdminCompanyNotificationDetailResponse>(detailKey, fetcher);

  const { data: allCompanies } = useSWR<Company[]>(
    open && expandOpen ? "/api/companies/" : null,
    fetcher
  );

  React.useEffect(() => {
    if (!open) {
      setPreviewLocale("pl");
      setPreviewDontRemind(false);
      setIsUpdating(false);
      setConfirmSendEmails(false);
      setIsSendingEmails(false);
      setExpandOpen(false);
      setExpandSearch("");
    }
  }, [open, notificationId]);

  const canManage = data?.can_manage ?? false;
  const pendingEmailCount = data
    ? Math.max(0, data.recipients_count - data.email_sent_count)
    : 0;
  const canExpandScope = Boolean(
    canManage && data && !(data.target_mode === "all" && data.include_future_companies)
  );

  const existingRecipientIds = React.useMemo(
    () => new Set((data?.recipients ?? []).map((r) => r.id)),
    [data?.recipients]
  );

  const recipientStatuses = React.useMemo(() => {
    const set = new Set<string>();
    for (const r of data?.recipients ?? []) {
      set.add(r.status);
    }
    return set;
  }, [data?.recipients]);

  const lockedStatuses = React.useMemo(() => {
    const locked = new Set<string>(data?.target_statuses ?? []);
    if (data?.target_mode === "statuses") {
      for (const s of recipientStatuses) {
        locked.add(s);
      }
    }
    return locked;
  }, [data?.target_mode, data?.target_statuses, recipientStatuses]);

  const openExpandPanel = () => {
    if (!data) return;
    setExpandMode(data.target_mode);
    const initialStatuses =
      data.target_mode === "statuses"
        ? Array.from(lockedStatuses)
        : Array.from(new Set([...(data.target_statuses ?? [])]));
    setExpandStatuses(initialStatuses);
    setExpandCompanyIds((data.recipients ?? []).map((r) => r.id));
    setExpandIncludeFuture(data.include_future_companies);
    setExpandSendEmails(data.is_active && data.send_email);
    setExpandSearch("");
    setConfirmSendEmails(false);
    setExpandOpen(true);
  };

  const sortedAllCompanies = React.useMemo(() => {
    if (!allCompanies) return [];
    return [...allCompanies].sort((a, b) =>
      a.name.localeCompare(b.name, locale === "pl" ? "pl" : "en")
    );
  }, [allCompanies, locale]);

  const filteredExpandCompanies = React.useMemo(() => {
    const q = expandSearch.trim().toLowerCase();
    if (!q) return sortedAllCompanies;
    return sortedAllCompanies.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        (c.email || "").toLowerCase().includes(q)
    );
  }, [sortedAllCompanies, expandSearch]);

  const expandAddedCount = React.useMemo(() => {
    if (!data) return 0;
    if (expandMode === "all") {
      return sortedAllCompanies.filter((c) => !existingRecipientIds.has(c.id)).length;
    }
    if (expandMode === "statuses") {
      const allowed = new Set(expandStatuses);
      return sortedAllCompanies.filter(
        (c) => allowed.has(c.status) && !existingRecipientIds.has(c.id)
      ).length;
    }
    const selected = new Set(expandCompanyIds);
    let added = 0;
    for (const id of selected) {
      if (!existingRecipientIds.has(id)) added += 1;
    }
    return added;
  }, [data, expandMode, expandStatuses, expandCompanyIds, sortedAllCompanies, existingRecipientIds]);

  const expandEnablesFuture = Boolean(
    data && !data.include_future_companies && expandMode !== "companies" && expandIncludeFuture
  );

  const handlePatch = async (payload: Record<string, unknown>, successKey: string) => {
    if (!data || isUpdating || !canManage) return;
    setIsUpdating(true);
    try {
      await apiClient.patch(`${COMPANY_NOTIFICATIONS_SWR_KEY}${data.id}/`, payload);
      await Promise.all([mutate(), globalMutate(COMPANY_NOTIFICATIONS_SWR_KEY)]);
      toast.success(t(successKey));
    } catch (error: unknown) {
      const errData = (
        error as { response?: { data?: Record<string, unknown> } }
      ).response?.data;
      let description: string | undefined;
      if (errData && typeof errData === "object") {
        if (typeof errData.detail === "string" && errData.detail.trim()) {
          description = errData.detail;
        } else {
          for (const value of Object.values(errData)) {
            if (Array.isArray(value) && value.length > 0) {
              description = String(value[0]);
              break;
            }
            if (typeof value === "string" && value.trim()) {
              description = value;
              break;
            }
          }
        }
      }
      toast.error(t("staff.companyNotifications.detailError"), {
        description,
      });
    } finally {
      setIsUpdating(false);
    }
  };

  const handleSendPendingEmails = async () => {
    if (!data || isSendingEmails || !canManage || !data.is_active) return;
    setIsSendingEmails(true);
    try {
      const resp = await apiClient.post<CreateCompanyNotificationResponse>(
        `${COMPANY_NOTIFICATIONS_SWR_KEY}${data.id}/send-pending-emails/`,
        {}
      );
      await Promise.all([mutate(), globalMutate(COMPANY_NOTIFICATIONS_SWR_KEY)]);
      setConfirmSendEmails(false);
      const stats = resp.data.email_stats;
      if (stats && stats.sent === 0 && stats.failed === 0) {
        toast.info(t("staff.companyNotifications.sendPendingEmailsNone"));
      } else if (stats && stats.failed > 0) {
        toast.warning(
          t("staff.companyNotifications.sendPendingEmailsSuccessWithFailed", {
            sent: stats.sent,
            failed: stats.failed,
          })
        );
      } else {
        toast.success(
          t("staff.companyNotifications.sendPendingEmailsSuccess", {
            sent: stats?.sent ?? pendingEmailCount,
          })
        );
      }
    } catch {
      toast.error(t("staff.companyNotifications.detailError"));
    } finally {
      setIsSendingEmails(false);
    }
  };

  const handleSaveExpandScope = async () => {
    if (!data || isUpdating || !canManage) return;
    if (expandMode === "statuses" && expandStatuses.length === 0) {
      toast.error(t("staff.companyNotifications.validationStatusesRequired"));
      return;
    }
    setIsUpdating(true);
    try {
      const payload: Record<string, unknown> = {
        target_mode: expandMode,
        include_future_companies: expandMode === "companies" ? false : expandIncludeFuture,
        send_pending_emails: data.is_active ? expandSendEmails : false,
      };
      if (expandMode === "statuses") {
        payload.target_statuses = expandStatuses;
      } else if (expandMode === "companies") {
        payload.target_company_ids = Array.from(
          new Set([...Array.from(existingRecipientIds), ...expandCompanyIds])
        );
      }
      const resp = await apiClient.patch<CreateCompanyNotificationResponse>(
        `${COMPANY_NOTIFICATIONS_SWR_KEY}${data.id}/`,
        payload
      );
      await Promise.all([mutate(), globalMutate(COMPANY_NOTIFICATIONS_SWR_KEY)]);
      setExpandOpen(false);
      if (data.is_active && expandSendEmails && resp.data.email_stats) {
        toast.success(
          t("staff.companyNotifications.expandScopeSuccessWithEmail", {
            sent: resp.data.email_stats.sent,
            failed: resp.data.email_stats.failed,
          })
        );
      } else {
        toast.success(t("staff.companyNotifications.expandScopeSuccess"));
      }
    } catch (error: unknown) {
      const errData = (
        error as { response?: { data?: Record<string, unknown> } }
      ).response?.data;
      let description: string | undefined;
      if (errData && typeof errData === "object") {
        if (typeof errData.detail === "string" && errData.detail.trim()) {
          description = errData.detail;
        } else {
          for (const value of Object.values(errData)) {
            if (Array.isArray(value) && value.length > 0) {
              description = String(value[0]);
              break;
            }
            if (typeof value === "string" && value.trim()) {
              description = value;
              break;
            }
          }
        }
      }
      toast.error(t("staff.companyNotifications.detailError"), {
        description,
      });
    } finally {
      setIsUpdating(false);
    }
  };

  const scopeLabel = React.useMemo(() => {
    if (!data) return "";
    if (data.target_mode === "all") {
      return t("staff.companyNotifications.detailScopeAll");
    }
    if (data.target_mode === "statuses") {
      const names = data.target_statuses
        .map((code) => t(`companies.status.${code}`))
        .join(", ");
      return t("staff.companyNotifications.detailScopeStatuses", {
        statuses: names || "-",
      });
    }
    return t("staff.companyNotifications.detailScopeCompanies");
  }, [data, t]);

  const localized = React.useMemo(() => {
    if (!data) return null;
    return resolveLocalizedNotification(data, previewLocale);
  }, [data, previewLocale]);

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && (isUpdating || isSendingEmails)) return;
        onOpenChange(next);
      }}
    >
      <DialogContent className="sm:max-w-[960px] max-h-[90vh] flex flex-col gap-4 overflow-hidden">
        <DialogHeader className="shrink-0">
          <div className="flex flex-wrap items-center justify-between gap-2 pr-6">
            <div>
              <DialogTitle>
                {data?.title || t("staff.companyNotifications.detailTitle")}
              </DialogTitle>
              <DialogDescription>
                {data
                  ? new Date(data.created_at).toLocaleString(
                      locale === "pl" ? "pl-PL" : "en-GB"
                    )
                  : t("common.loading")}
              </DialogDescription>
            </div>
            {data && (
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={cn(
                    "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium",
                    data.is_active
                      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                      : "bg-muted text-muted-foreground"
                  )}
                >
                  {data.is_active
                    ? t("staff.companyNotifications.statusActive")
                    : t("staff.companyNotifications.statusHidden")}
                </span>
                {canManage && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={isUpdating}
                    onClick={() =>
                      void handlePatch(
                        { is_active: !data.is_active },
                        "staff.companyNotifications.detailUpdated"
                      )
                    }
                    className="gap-1.5"
                  >
                    {data.is_active ? (
                      <>
                        <EyeOff className="h-3.5 w-3.5" />
                        <span>{t("staff.companyNotifications.detailToggleHide")}</span>
                      </>
                    ) : (
                      <>
                        <Eye className="h-3.5 w-3.5" />
                        <span>{t("staff.companyNotifications.detailToggleShow")}</span>
                      </>
                    )}
                  </Button>
                )}
              </div>
            )}
          </div>
        </DialogHeader>

        <div className="min-h-0 flex-1 overflow-y-auto custom-scrollbar pr-1">
          {isLoading || !data || !localized ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              {t("common.loading")}
            </p>
          ) : (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              {/* Left: Preview */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-medium text-foreground">
                    {t("staff.companyNotifications.previewTitle")}
                  </p>
                  <div className="inline-flex rounded-md border p-0.5 text-xs">
                    {(["pl", "en"] as const).map((lang) => (
                      <button
                        key={lang}
                        type="button"
                        onClick={() => setPreviewLocale(lang)}
                        className={cn(
                          "rounded px-2.5 py-1 font-medium uppercase transition-colors",
                          previewLocale === lang
                            ? "bg-muted text-foreground"
                            : "text-muted-foreground hover:text-foreground"
                        )}
                      >
                        {lang}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="rounded-lg border bg-background p-5 shadow-sm flex flex-col max-h-[480px]">
                  <CompanyNotificationCardContent
                    title={localized.title}
                    heading={localized.heading}
                    body={localized.body}
                    actions={localized.actions}
                    createdAt={data.created_at}
                    isNew
                    locale={previewLocale}
                    dontRemind={previewDontRemind}
                    onDontRemindChange={setPreviewDontRemind}
                    previewMode
                  />
                </div>
              </div>

              {/* Right: Metadata & Recipients */}
              <div className="space-y-4">
                <div className="rounded-md border bg-muted/30 p-3.5 text-sm space-y-2.5">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-medium text-foreground">{scopeLabel}</span>
                    <span className="rounded-full border px-2 py-0.5 text-muted-foreground">
                      {data.include_future_companies
                        ? t("staff.companyNotifications.detailFutureYes")
                        : t("staff.companyNotifications.detailFutureNo")}
                    </span>
                    <span className="rounded-full border px-2 py-0.5 text-muted-foreground tabular-nums">
                      {data.lock_seconds} s
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded border bg-background px-2.5 py-1.5">
                      <span className="text-muted-foreground block">
                        {t("staff.companyNotifications.statDismissedLabel")}
                      </span>
                      <span className="font-semibold tabular-nums">
                        {data.dismissed_count}/{data.recipients_count}
                      </span>
                    </div>
                    <div className="rounded border bg-background px-2.5 py-1.5">
                      <span className="text-muted-foreground block">
                        {t("staff.companyNotifications.statRemindLaterLabel")}
                      </span>
                      <span className="font-semibold tabular-nums">
                        {data.remind_later_count ?? 0}/{data.recipients_count}
                      </span>
                    </div>
                    <div className="rounded border bg-background px-2.5 py-1.5">
                      <span className="text-muted-foreground block">
                        {t("staff.companyNotifications.statUnopenedLabel")}
                      </span>
                      <span className="font-semibold tabular-nums">
                        {data.unopened_count ?? 0}/{data.recipients_count}
                      </span>
                    </div>
                    <div className="rounded border bg-background px-2.5 py-1.5">
                      <span className="text-muted-foreground block">
                        {t("staff.companyNotifications.statClickedLabel")}
                      </span>
                      <span className="font-semibold tabular-nums">
                        {data.clicked_actions_count ?? 0}/{data.recipients_count}
                      </span>
                    </div>
                  </div>
                  {(canManage || data.send_email || data.email_sent_count > 0) && (
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                      <span className="inline-flex items-center gap-1.5">
                        <Mail className="h-3.5 w-3.5" />
                        <span>
                          {t("staff.companyNotifications.emailStats", {
                            sent: data.email_sent_count,
                            total: data.recipients_count,
                          })}
                        </span>
                      </span>
                      {canManage && data.is_active && pendingEmailCount > 0 && (
                        <div className="flex items-center gap-1.5">
                          {confirmSendEmails ? (
                            <>
                              <Button
                                type="button"
                                size="sm"
                                className="h-7 px-2 text-xs"
                                disabled={isSendingEmails}
                                onClick={() => void handleSendPendingEmails()}
                              >
                                {t("staff.companyNotifications.sendPendingEmailsConfirm", {
                                  count: pendingEmailCount,
                                })}
                              </Button>
                              <Button
                                type="button"
                                size="sm"
                                variant="ghost"
                                className="h-7 px-2 text-xs"
                                disabled={isSendingEmails}
                                onClick={() => setConfirmSendEmails(false)}
                              >
                                {t("staff.companyNotifications.expandScopeCancel")}
                              </Button>
                            </>
                          ) : (
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              className="h-7 gap-1.5 text-xs"
                              disabled={isSendingEmails || isUpdating}
                              onClick={() => setConfirmSendEmails(true)}
                            >
                              <Send className="h-3 w-3" />
                              <span>
                                {t("staff.companyNotifications.sendPendingEmailsButton", {
                                  count: pendingEmailCount,
                                })}
                              </span>
                            </Button>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                  {canManage && (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {canExpandScope && !expandOpen && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={isUpdating || isSendingEmails}
                          className="h-7 gap-1.5 text-xs"
                          onClick={openExpandPanel}
                        >
                          <UserPlus className="h-3.5 w-3.5" />
                          <span>{t("staff.companyNotifications.expandScopeButton")}</span>
                        </Button>
                      )}
                      {data.target_mode !== "companies" && !data.include_future_companies && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={isUpdating}
                          className="h-7 gap-1.5 text-xs"
                          onClick={() =>
                            void handlePatch(
                              { include_future_companies: true },
                              "staff.companyNotifications.detailFutureRestored"
                            )
                          }
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          <span>{t("staff.companyNotifications.detailRestoreFuture")}</span>
                        </Button>
                      )}
                      {data.include_future_companies && onOpenAutoQueue && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="h-7 gap-1.5 text-xs"
                          onClick={() => {
                            onOpenChange(false);
                            onOpenAutoQueue();
                          }}
                        >
                          <ListOrdered className="h-3.5 w-3.5" />
                          <span>{t("staff.companyNotifications.autoQueueOpenButton")}</span>
                        </Button>
                      )}
                    </div>
                  )}
                  {canManage && expandOpen && (
                    <div className="mt-2 rounded-md border bg-background p-3 space-y-3 text-xs">
                      <div>
                        <p className="font-medium text-foreground">
                          {t("staff.companyNotifications.expandScopeTitle")}
                        </p>
                        <p className="text-muted-foreground">
                          {t("staff.companyNotifications.expandScopeHint")}
                        </p>
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        {(["companies", "statuses", "all"] as const).map((mode) => {
                          const disabled = MODE_RANK[mode] < MODE_RANK[data.target_mode];
                          const labelKey =
                            mode === "all"
                              ? "staff.companyNotifications.expandScopeModeAll"
                              : mode === "statuses"
                                ? "staff.companyNotifications.expandScopeModeStatuses"
                                : "staff.companyNotifications.expandScopeModeCompanies";
                          return (
                            <button
                              key={mode}
                              type="button"
                              disabled={disabled}
                              onClick={() => {
                                setExpandMode(mode);
                                if (mode === "companies") {
                                  setExpandIncludeFuture(false);
                                } else if (mode === "statuses" && expandIncludeFuture) {
                                  setExpandStatuses((prev) =>
                                    Array.from(
                                      new Set([...prev, ...Array.from(recipientStatuses)])
                                    )
                                  );
                                }
                              }}
                              className={cn(
                                "rounded border px-2.5 py-1 font-medium transition-colors",
                                expandMode === mode
                                  ? "border-primary bg-primary/10 text-foreground"
                                  : "text-muted-foreground hover:text-foreground",
                                disabled && "opacity-40 cursor-not-allowed"
                              )}
                            >
                              {t(labelKey)}
                            </button>
                          );
                        })}
                      </div>

                      {expandMode === "statuses" && (
                        <div className="flex flex-wrap gap-3">
                          {PACKAGE_OPTIONS.map((code) => {
                            const locked =
                              (data.target_mode === "statuses" && lockedStatuses.has(code)) ||
                              (expandIncludeFuture && recipientStatuses.has(code));
                            const checked = expandStatuses.includes(code);
                            return (
                              <label
                                key={code}
                                className={cn(
                                  "flex items-center gap-1.5",
                                  locked ? "opacity-70 cursor-not-allowed" : "cursor-pointer"
                                )}
                              >
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  disabled={locked}
                                  onChange={() => {
                                    if (locked) return;
                                    setExpandStatuses((prev) =>
                                      prev.includes(code)
                                        ? prev.filter((item) => item !== code)
                                        : [...prev, code]
                                    );
                                  }}
                                />
                                <span>{t(`companies.status.${code}`)}</span>
                              </label>
                            );
                          })}
                        </div>
                      )}

                      {expandMode === "companies" && (
                        <div className="space-y-2">
                          <input
                            type="text"
                            value={expandSearch}
                            onChange={(e) => setExpandSearch(e.target.value)}
                            placeholder={t("staff.companyNotifications.searchCompaniesPlaceholder")}
                            className="h-8 w-full rounded border bg-background px-2 text-xs outline-none focus:ring-1"
                          />
                          <div className="max-h-36 overflow-y-auto rounded border divide-y">
                            {filteredExpandCompanies.length === 0 ? (
                              <p className="p-2 text-muted-foreground">
                                {t("staff.companyNotifications.noCompaniesSelected")}
                              </p>
                            ) : (
                              filteredExpandCompanies.map((company) => {
                                const locked = existingRecipientIds.has(company.id);
                                const checked = locked || expandCompanyIds.includes(company.id);
                                return (
                                  <label
                                    key={company.id}
                                    className={cn(
                                      "flex items-center gap-2 px-2 py-1.5",
                                      locked ? "opacity-70 cursor-not-allowed bg-muted/30" : "cursor-pointer hover:bg-muted/40"
                                    )}
                                  >
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      disabled={locked}
                                      onChange={() => {
                                        if (locked) return;
                                        setExpandCompanyIds((prev) =>
                                          prev.includes(company.id)
                                            ? prev.filter((id) => id !== company.id)
                                            : [...prev, company.id]
                                        );
                                      }}
                                    />
                                    <span className="truncate font-medium text-foreground">
                                      {company.name}
                                    </span>
                                    <span className="ml-auto shrink-0 text-[11px] text-muted-foreground">
                                      {t(`companies.status.${company.status}`)}
                                    </span>
                                  </label>
                                );
                              })
                            )}
                          </div>
                        </div>
                      )}

                      {expandMode !== "companies" && (
                        <label
                          className={cn(
                            "flex items-center gap-2",
                            data.include_future_companies
                              ? "opacity-70 cursor-not-allowed"
                              : "cursor-pointer"
                          )}
                        >
                          <input
                            type="checkbox"
                            checked={expandIncludeFuture}
                            disabled={data.include_future_companies}
                            onChange={(e) => {
                              const checked = e.target.checked;
                              setExpandIncludeFuture(checked);
                              if (checked && expandMode === "statuses") {
                                setExpandStatuses((prev) =>
                                  Array.from(
                                    new Set([...prev, ...Array.from(recipientStatuses)])
                                  )
                                );
                              }
                            }}
                          />
                          <span>{t("staff.companyNotifications.expandScopeIncludeFuture")}</span>
                        </label>
                      )}

                      {data.is_active && (
                        <label className="flex items-center gap-2 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={expandSendEmails}
                            onChange={(e) => setExpandSendEmails(e.target.checked)}
                          />
                          <span>{t("staff.companyNotifications.expandScopeSendEmails")}</span>
                        </label>
                      )}

                      <div className="text-[11px] text-muted-foreground space-y-0.5">
                        {expandAddedCount > 0 ? (
                          <p className="font-medium text-foreground">
                            {t("staff.companyNotifications.expandScopeSummaryAdd", {
                              count: expandAddedCount,
                            })}
                          </p>
                        ) : (
                          !expandEnablesFuture && (
                            <p>{t("staff.companyNotifications.expandScopeSummaryNoNew")}</p>
                          )
                        )}
                        {expandEnablesFuture && (
                          <p className="font-medium text-foreground">
                            {t("staff.companyNotifications.expandScopeSummaryFuture")}
                          </p>
                        )}
                      </div>

                      <div className="flex items-center justify-end gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-7 px-2 text-xs"
                          disabled={isUpdating}
                          onClick={() => setExpandOpen(false)}
                        >
                          {t("staff.companyNotifications.expandScopeCancel")}
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          className="h-7 px-2.5 text-xs"
                          disabled={
                            isUpdating ||
                            (expandAddedCount === 0 &&
                              !expandEnablesFuture &&
                              !(expandSendEmails && pendingEmailCount > 0))
                          }
                          onClick={() => void handleSaveExpandScope()}
                        >
                          {t("staff.companyNotifications.expandScopeSave")}
                        </Button>
                      </div>
                    </div>
                  )}
                </div>

                <div className="space-y-2">
                  <p className="text-sm font-medium text-foreground">
                    {t("staff.companyNotifications.detailRecipientsTitle", {
                      count: data.recipients.length,
                    })}
                  </p>
                  {data.recipients.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      {t("staff.companyNotifications.confirmNoCurrentRecipients")}
                    </p>
                  ) : (
                    <ul className="max-h-72 overflow-y-auto rounded-md border divide-y text-sm">
                      {data.recipients.map((recipient) => {
                        const clicked = recipient.clicked_actions ?? [];
                        const statusLabel = recipient.dismissed_at
                          ? t("staff.companyNotifications.detailStatusDismissed")
                          : recipient.remind_later_at
                            ? t("staff.companyNotifications.detailStatusRemindLater")
                            : recipient.lock_completed_at
                              ? t("staff.companyNotifications.detailStatusRead")
                              : t("staff.companyNotifications.detailStatusUnopened");
                        const statusClass = recipient.dismissed_at
                          ? "bg-muted text-muted-foreground"
                          : recipient.remind_later_at
                            ? "bg-blue-500/15 text-blue-700 dark:text-blue-300"
                            : recipient.lock_completed_at
                              ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                              : "bg-amber-500/15 text-amber-800 dark:text-amber-200";

                        return (
                          <li key={recipient.id} className="px-3 py-2 space-y-1.5">
                            <div className="flex items-center justify-between gap-3">
                              <div className="min-w-0">
                                <p className="font-medium text-foreground truncate">
                                  {recipient.name}
                                </p>
                                <p className="text-xs text-muted-foreground truncate">
                                  {recipient.email} · {t(`companies.status.${recipient.status}`)}
                                </p>
                              </div>
                              <div className="flex items-center gap-1.5 shrink-0">
                                {recipient.email_sent_at && (
                                  <span
                                    className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] text-muted-foreground"
                                    title={new Date(recipient.email_sent_at).toLocaleString(
                                      locale === "pl" ? "pl-PL" : "en-GB"
                                    )}
                                  >
                                    <Mail className="h-3 w-3" />
                                    {t("staff.companyNotifications.badgeEmail")}
                                  </span>
                                )}
                                <span
                                  className={cn(
                                    "inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium",
                                    statusClass
                                  )}
                                >
                                  {statusLabel}
                                </span>
                              </div>
                            </div>
                            {clicked.length > 0 && (
                              <div className="flex flex-wrap gap-1.5">
                                {clicked.map((act, idx) => (
                                  <span
                                    key={`${act.label}-${idx}`}
                                    className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 px-2 py-0.5 text-[11px] text-emerald-700 dark:text-emerald-300"
                                    title={new Date(act.clicked_at).toLocaleString(
                                      locale === "pl" ? "pl-PL" : "en-GB"
                                    )}
                                  >
                                    <MousePointerClick className="h-3 w-3" />
                                    {t("staff.companyNotifications.detailClickedAction", {
                                      label: act.label,
                                    })}
                                  </span>
                                ))}
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>

        <DialogFooter className="shrink-0 border-t pt-3">
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            {t("exhibitor.notifications.closeButton")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
