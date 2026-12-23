"use client";

import React from "react";
import useSWR, { mutate as globalMutate } from "swr";
import { AlertTriangle, ChevronDown, ChevronRight, ListOrdered, Plus, Search, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { apiClient, fetcher } from "@/lib/api";
import { STAFF_ACCENT_COLOR } from "@/lib/colors";
import { useTranslation, type Locale } from "@/lib/i18n";
import { Company } from "@/lib/types";
import {
  COMPANY_NOTIFICATIONS_SWR_KEY,
  isSafeActionUrl,
  resolveLocalizedNotification,
  type AdminCompanyNotificationsResponse,
  type CompanyNotificationAction,
  type CompanyNotificationTargetMode,
  type CreateCompanyNotificationResponse,
} from "@/lib/companyNotifications";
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
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

interface CreateCompanyNotificationDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onOpenAutoQueue?: () => void;
}

const PACKAGE_OPTIONS: Array<"main" | "partner" | "basic"> = [
  "main",
  "partner",
  "basic",
];

const MAX_ACTIONS = 5;

export function CreateCompanyNotificationDialog({
  open,
  onOpenChange,
  onOpenAutoQueue,
}: CreateCompanyNotificationDialogProps) {
  const { t } = useTranslation();

  const { data: companies } = useSWR<Company[]>(
    open ? "/api/companies/" : null,
    fetcher
  );
  const { data: adminConfig } = useSWR<AdminCompanyNotificationsResponse>(
    open ? COMPANY_NOTIFICATIONS_SWR_KEY : null,
    fetcher
  );

  const [targetMode, setTargetMode] =
    React.useState<CompanyNotificationTargetMode>("all");
  const [targetStatuses, setTargetStatuses] = React.useState<string[]>([]);
  const [targetCompanyIds, setTargetCompanyIds] = React.useState<number[]>([]);
  const [includeFutureCompanies, setIncludeFutureCompanies] = React.useState(true);
  const [companySearch, setCompanySearch] = React.useState("");

  const [lockSecondsInput, setLockSecondsInput] = React.useState("10");
  const [lockSecondsTouched, setLockSecondsTouched] = React.useState(false);
  const [sendEmail, setSendEmail] = React.useState(false);

  const [title, setTitle] = React.useState("");
  const [heading, setHeading] = React.useState("");
  const [body, setBody] = React.useState("");
  const [actions, setActions] = React.useState<CompanyNotificationAction[]>([]);

  const [showEnglish, setShowEnglish] = React.useState(false);
  const [titleEn, setTitleEn] = React.useState("");
  const [headingEn, setHeadingEn] = React.useState("");
  const [bodyEn, setBodyEn] = React.useState("");
  const [actionsEn, setActionsEn] = React.useState<CompanyNotificationAction[]>([]);

  const [previewLocale, setPreviewLocale] = React.useState<Locale>("pl");
  const [previewDontRemind, setPreviewDontRemind] = React.useState(false);

  const [showConfirm, setShowConfirm] = React.useState(false);
  const [isSending, setIsSending] = React.useState(false);

  const resetForm = React.useCallback(() => {
    setTargetMode("all");
    setTargetStatuses([]);
    setTargetCompanyIds([]);
    setIncludeFutureCompanies(true);
    setCompanySearch("");
    setLockSecondsInput("10");
    setLockSecondsTouched(false);
    setSendEmail(false);
    setTitle("");
    setHeading("");
    setBody("");
    setActions([]);
    setShowEnglish(false);
    setTitleEn("");
    setHeadingEn("");
    setBodyEn("");
    setActionsEn([]);
    setPreviewLocale("pl");
    setPreviewDontRemind(false);
    setShowConfirm(false);
    setIsSending(false);
  }, []);

  React.useEffect(() => {
    if (!open) {
      resetForm();
    }
  }, [open, resetForm]);

  React.useEffect(() => {
    if (!open || lockSecondsTouched || adminConfig?.lock_seconds === undefined) {
      return;
    }
    const clamped = Math.min(60, Math.max(0, Math.round(adminConfig.lock_seconds)));
    setLockSecondsInput(String(clamped));
  }, [open, lockSecondsTouched, adminConfig?.lock_seconds]);

  const sortedCompanies = React.useMemo(() => {
    if (!companies) return [];
    return [...companies].sort((a, b) =>
      a.name.localeCompare(b.name, "pl", { sensitivity: "base" })
    );
  }, [companies]);

  const filteredCompanies = React.useMemo(() => {
    const q = companySearch.trim().toLowerCase();
    if (!q) return sortedCompanies;
    return sortedCompanies.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        (c.email || "").toLowerCase().includes(q)
    );
  }, [sortedCompanies, companySearch]);

  const resolvedRecipients = React.useMemo(() => {
    if (targetMode === "all") return sortedCompanies;
    if (targetMode === "statuses") {
      const allowed = new Set(targetStatuses);
      return sortedCompanies.filter((c) => allowed.has(c.status));
    }
    const selected = new Set(targetCompanyIds);
    return sortedCompanies.filter((c) => selected.has(c.id));
  }, [sortedCompanies, targetMode, targetStatuses, targetCompanyIds]);

  const toggleStatus = (statusCode: string) => {
    setTargetStatuses((prev) =>
      prev.includes(statusCode)
        ? prev.filter((item) => item !== statusCode)
        : [...prev, statusCode]
    );
  };

  const toggleCompany = (companyId: number) => {
    setTargetCompanyIds((prev) =>
      prev.includes(companyId)
        ? prev.filter((id) => id !== companyId)
        : [...prev, companyId]
    );
  };

  const selectVisibleCompanies = () => {
    setTargetCompanyIds((prev) => {
      const next = new Set(prev);
      for (const company of filteredCompanies) {
        next.add(company.id);
      }
      return Array.from(next);
    });
  };

  const sanitizeActionsList = (list: CompanyNotificationAction[]) =>
    list.map((item) => ({
      label: item.label.trim(),
      url: item.url.trim(),
    }));

  const validateActionsList = (list: CompanyNotificationAction[]): boolean => {
    for (const item of list) {
      const trimmedLabel = item.label.trim();
      const trimmedUrl = item.url.trim();
      if (!trimmedLabel || !trimmedUrl) {
        toast.error(t("staff.companyNotifications.validationActionIncomplete"));
        return false;
      }
      if (trimmedLabel.length > 80) {
        toast.error(t("staff.companyNotifications.validationActionLabelTooLong"));
        return false;
      }
      if (trimmedUrl.length > 1000) {
        toast.error(t("staff.companyNotifications.validationActionUrlTooLong"));
        return false;
      }
      if (!isSafeActionUrl(trimmedUrl)) {
        toast.error(t("staff.companyNotifications.validationActionUrlInvalid"));
        return false;
      }
    }
    return true;
  };

  const parseLockSeconds = (): number | null => {
    const trimmed = lockSecondsInput.trim();
    if (trimmed === "") return null;
    const parsed = Number(trimmed);
    if (!Number.isInteger(parsed) || parsed < 0 || parsed > 60) return null;
    return parsed;
  };

  const handleOpenConfirm = () => {
    if (!title.trim()) {
      toast.error(t("staff.companyNotifications.validationTitleRequired"));
      return;
    }
    if (!body.trim()) {
      toast.error(t("staff.companyNotifications.validationBodyRequired"));
      return;
    }
    if (!validateActionsList(actions) || !validateActionsList(actionsEn)) {
      return;
    }
    if (targetMode === "statuses" && targetStatuses.length === 0) {
      toast.error(t("staff.companyNotifications.validationStatusesRequired"));
      return;
    }
    if (targetMode === "companies" && targetCompanyIds.length === 0) {
      toast.error(t("staff.companyNotifications.validationCompaniesRequired"));
      return;
    }
    if (parseLockSeconds() === null) {
      toast.error(t("staff.companyNotifications.validationLockSecondsRange"));
      return;
    }
    setSendEmail(false);
    setShowConfirm(true);
  };

  const effectiveIncludeFuture =
    targetMode !== "companies" && includeFutureCompanies;

  const handleSend = async () => {
    const parsedLockSeconds = parseLockSeconds();
    if (parsedLockSeconds === null) {
      toast.error(t("staff.companyNotifications.validationLockSecondsRange"));
      return;
    }
    setIsSending(true);
    try {
      const payload = {
        title: title.trim(),
        heading: heading.trim(),
        body: body.trim(),
        actions: sanitizeActionsList(actions),
        title_en: titleEn.trim(),
        heading_en: headingEn.trim(),
        body_en: bodyEn.trim(),
        actions_en: sanitizeActionsList(actionsEn),
        target_mode: targetMode,
        target_statuses: targetMode === "statuses" ? targetStatuses : [],
        target_company_ids: targetMode === "companies" ? targetCompanyIds : [],
        include_future_companies: effectiveIncludeFuture,
        lock_seconds: parsedLockSeconds,
        send_email: sendEmail,
      };
      const response = await apiClient.post<CreateCompanyNotificationResponse>(
        COMPANY_NOTIFICATIONS_SWR_KEY,
        payload
      );
      await globalMutate(COMPANY_NOTIFICATIONS_SWR_KEY);
      const emailStats = response.data.email_stats;
      toast.success(t("staff.companyNotifications.sendSuccess"), {
        description:
          sendEmail && emailStats
            ? t("staff.companyNotifications.sendSuccessWithEmailDescription", {
                count: response.data.recipients_count,
                sent: emailStats.sent,
                failed: emailStats.failed,
              })
            : t("staff.companyNotifications.sendSuccessDescription", {
                count: response.data.recipients_count,
              }),
      });
      setShowConfirm(false);
      onOpenChange(false);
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
      toast.error(t("staff.companyNotifications.sendError"), {
        description,
      });
    } finally {
      setIsSending(false);
    }
  };

  const previewResolved = React.useMemo(() => {
    const resolved = resolveLocalizedNotification(
      {
        title: title.trim() || t("staff.companyNotifications.titlePlaceholder"),
        heading: heading.trim(),
        body: body.trim() || t("staff.companyNotifications.bodyPlaceholder"),
        actions: actions.filter((a) => a.label.trim()),
        title_en: titleEn.trim(),
        heading_en: headingEn.trim(),
        body_en: bodyEn.trim(),
        actions_en: actionsEn.filter((a) => a.label.trim()),
      },
      previewLocale
    );
    return {
      ...resolved,
      actions: resolved.actions.map((a) => ({
        label: a.label.trim(),
        url: a.url.trim() || "#",
      })),
    };
  }, [
    title,
    heading,
    body,
    actions,
    titleEn,
    headingEn,
    bodyEn,
    actionsEn,
    previewLocale,
    t,
  ]);

  const lockSecondsPreview = parseLockSeconds() ?? Math.min(60, Math.max(0, adminConfig?.lock_seconds ?? 10));
  const popupEnabled = adminConfig?.popup_enabled ?? true;

  const renderActionsEditor = (
    list: CompanyNotificationAction[],
    setList: React.Dispatch<React.SetStateAction<CompanyNotificationAction[]>>
  ) => (
    <div className="space-y-2">
      {list.map((action, index) => (
        <div key={index} className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <Input
            value={action.label}
            maxLength={80}
            onChange={(e) => {
              const value = e.target.value;
              setList((prev) =>
                prev.map((item, idx) =>
                  idx === index ? { ...item, label: value } : item
                )
              );
            }}
            placeholder={t("staff.companyNotifications.buttonLabelPlaceholder")}
            disabled={isSending}
            className="sm:w-44"
          />
          <Input
            value={action.url}
            maxLength={1000}
            onChange={(e) => {
              const value = e.target.value;
              setList((prev) =>
                prev.map((item, idx) =>
                  idx === index ? { ...item, url: value } : item
                )
              );
            }}
            placeholder={t("staff.companyNotifications.buttonUrlPlaceholder")}
            disabled={isSending}
            className="flex-1"
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            disabled={isSending}
            onClick={() =>
              setList((prev) => prev.filter((_, idx) => idx !== index))
            }
            aria-label={t("staff.companyNotifications.removeButton")}
            className="h-9 w-9 shrink-0 text-muted-foreground hover:text-destructive"
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      ))}
      {list.length < MAX_ACTIONS && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={isSending}
          onClick={() => setList((prev) => [...prev, { label: "", url: "" }])}
          className="gap-1.5"
        >
          <Plus className="h-3.5 w-3.5" />
          {t("staff.companyNotifications.addButton")}
        </Button>
      )}
    </div>
  );

  return (
    <>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          if (isSending) return;
          if (!next) setShowConfirm(false);
          onOpenChange(next);
        }}
      >
        <DialogContent className="sm:max-w-[980px] max-h-[90vh] flex flex-col gap-4 overflow-hidden">
          <DialogHeader className="shrink-0">
            <div className="flex flex-wrap items-start justify-between gap-2 pr-6">
              <div>
                <DialogTitle>{t("staff.companyNotifications.dialogTitle")}</DialogTitle>
                <DialogDescription>
                  {t("staff.companyNotifications.dialogDescription")}
                </DialogDescription>
              </div>
              {onOpenAutoQueue && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-8 gap-1.5 text-xs shrink-0"
                  disabled={isSending}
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
          </DialogHeader>

          <div className="min-h-0 flex-1 overflow-y-auto custom-scrollbar pr-1">
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              {/* Left column: Form */}
              <div className="space-y-5">
                {/* Recipients */}
                <div className="space-y-2.5 rounded-md border p-3.5">
                  <p className="text-sm font-medium text-foreground">
                    {t("staff.companyNotifications.recipientsLabel")}
                  </p>
                  <div className="space-y-2">
                    <label className="flex items-center gap-2 text-sm cursor-pointer">
                      <input
                        type="radio"
                        name="company-notif-target-mode"
                        checked={targetMode === "all"}
                        onChange={() => setTargetMode("all")}
                        disabled={isSending}
                        className="accent-[#DB5ABA]"
                      />
                      <span className="font-medium">
                        {t("staff.companyNotifications.targetAll")}
                      </span>
                    </label>

                    <label className="flex items-center gap-2 text-sm cursor-pointer">
                      <input
                        type="radio"
                        name="company-notif-target-mode"
                        checked={targetMode === "statuses"}
                        onChange={() => setTargetMode("statuses")}
                        disabled={isSending}
                        className="accent-[#DB5ABA]"
                      />
                      <span className="font-medium">
                        {t("staff.companyNotifications.targetStatuses")}
                      </span>
                    </label>

                    {targetMode === "statuses" && (
                      <div className="ml-6 flex flex-wrap gap-3 pt-1">
                        {PACKAGE_OPTIONS.map((code) => (
                          <label
                            key={code}
                            className="flex items-center gap-1.5 text-sm cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={targetStatuses.includes(code)}
                              onChange={() => toggleStatus(code)}
                              disabled={isSending}
                              className="h-4 w-4 accent-[#DB5ABA]"
                            />
                            <span>{t(`companies.status.${code}`)}</span>
                          </label>
                        ))}
                      </div>
                    )}

                    <label className="flex items-center gap-2 text-sm cursor-pointer">
                      <input
                        type="radio"
                        name="company-notif-target-mode"
                        checked={targetMode === "companies"}
                        onChange={() => setTargetMode("companies")}
                        disabled={isSending}
                        className="accent-[#DB5ABA]"
                      />
                      <span className="font-medium">
                        {t("staff.companyNotifications.targetCompanies")}
                      </span>
                    </label>

                    {targetMode === "companies" && (
                      <div className="ml-6 space-y-2 pt-1">
                        <div className="relative">
                          <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                          <Input
                            value={companySearch}
                            onChange={(e) => setCompanySearch(e.target.value)}
                            placeholder={t(
                              "staff.companyNotifications.searchCompaniesPlaceholder"
                            )}
                            disabled={isSending}
                            className="pl-8 h-9"
                          />
                        </div>
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <span className="text-muted-foreground">
                            {t("staff.companyNotifications.recipientsCount", {
                              count: targetCompanyIds.length,
                            })}
                          </span>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              className="text-foreground hover:underline"
                              onClick={selectVisibleCompanies}
                              disabled={isSending || filteredCompanies.length === 0}
                            >
                              {t("staff.companyNotifications.selectAll")}
                            </button>
                            <button
                              type="button"
                              className="text-muted-foreground hover:underline"
                              onClick={() => setTargetCompanyIds([])}
                              disabled={isSending || targetCompanyIds.length === 0}
                            >
                              {t("staff.companyNotifications.clearSelection")}
                            </button>
                          </div>
                        </div>
                        <div className="max-h-40 overflow-y-auto rounded-md border divide-y">
                          {filteredCompanies.length === 0 ? (
                            <p className="px-3 py-2 text-xs text-muted-foreground">
                              {t("staff.companyNotifications.noCompaniesSelected")}
                            </p>
                          ) : (
                            filteredCompanies.map((company) => (
                              <label
                                key={company.id}
                                className="flex items-center justify-between gap-2 px-3 py-1.5 text-sm cursor-pointer hover:bg-muted/50"
                              >
                                <span className="flex items-center gap-2 min-w-0">
                                  <input
                                    type="checkbox"
                                    checked={targetCompanyIds.includes(company.id)}
                                    onChange={() => toggleCompany(company.id)}
                                    disabled={isSending}
                                    className="h-4 w-4 shrink-0 accent-[#DB5ABA]"
                                  />
                                  <span className="truncate">{company.name}</span>
                                </span>
                                <span className="text-xs text-muted-foreground shrink-0">
                                  {t(`companies.status.${company.status}`)}
                                </span>
                              </label>
                            ))
                          )}
                        </div>
                      </div>
                    )}

                    {(targetMode === "all" || targetMode === "statuses") && (
                      <div className="border-t pt-2.5 mt-2">
                        <label className="flex items-start gap-2 text-sm cursor-pointer select-none">
                          <input
                            type="checkbox"
                            checked={includeFutureCompanies}
                            onChange={(e) => setIncludeFutureCompanies(e.target.checked)}
                            disabled={isSending}
                            className="mt-0.5 h-4 w-4 shrink-0 accent-[#DB5ABA]"
                          />
                          <span>
                            <span className="font-medium text-foreground">
                              {t("staff.companyNotifications.includeFutureLabel")}
                            </span>
                            <span className="block text-xs text-muted-foreground">
                              {targetMode === "all"
                                ? t("staff.companyNotifications.includeFutureAllHint")
                                : t("staff.companyNotifications.includeFutureStatusesHint")}
                            </span>
                          </span>
                        </label>
                      </div>
                    )}
                  </div>
                </div>

                {/* Main Content */}
                <div className="space-y-3">
                  <p className="text-sm font-medium text-foreground">
                    {t("staff.companyNotifications.contentSectionTitle")}
                  </p>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="company-notif-title"
                      className="text-xs font-medium text-muted-foreground"
                    >
                      {t("staff.companyNotifications.titleLabel")}
                    </label>
                    <Input
                      id="company-notif-title"
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder={t(
                        "staff.companyNotifications.titlePlaceholder"
                      )}
                      disabled={isSending}
                      maxLength={200}
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="company-notif-heading"
                      className="text-xs font-medium text-muted-foreground"
                    >
                      {t("staff.companyNotifications.headingLabel")}
                    </label>
                    <Input
                      id="company-notif-heading"
                      value={heading}
                      onChange={(e) => setHeading(e.target.value)}
                      placeholder={t(
                        "staff.companyNotifications.headingPlaceholder"
                      )}
                      disabled={isSending}
                      maxLength={300}
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="company-notif-body"
                      className="text-xs font-medium text-muted-foreground"
                    >
                      {t("staff.companyNotifications.bodyLabel")}
                    </label>
                    <Textarea
                      id="company-notif-body"
                      value={body}
                      onChange={(e) => setBody(e.target.value)}
                      placeholder={t(
                        "staff.companyNotifications.bodyPlaceholder"
                      )}
                      disabled={isSending}
                      rows={5}
                    />
                  </div>

                  <div className="space-y-1.5">
                    <p className="text-xs font-medium text-muted-foreground">
                      {t("staff.companyNotifications.buttonsLabel")}
                    </p>
                    {renderActionsEditor(actions, setActions)}
                    <p className="text-xs text-muted-foreground">
                      {t("staff.companyNotifications.autoButtonsHint")}
                    </p>
                  </div>
                </div>

                {/* Optional English version */}
                <div className="rounded-md border p-3.5 space-y-3">
                  <button
                    type="button"
                    onClick={() => setShowEnglish((prev) => !prev)}
                    className="flex w-full items-center justify-between text-sm font-medium text-foreground"
                  >
                    <span>{t("staff.companyNotifications.englishToggle")}</span>
                    {showEnglish ? (
                      <ChevronDown className="h-4 w-4 text-muted-foreground" />
                    ) : (
                      <ChevronRight className="h-4 w-4 text-muted-foreground" />
                    )}
                  </button>

                  {showEnglish && (
                    <div className="space-y-3 pt-1">
                      <p className="text-xs text-muted-foreground">
                        {t("staff.companyNotifications.englishHint")}
                      </p>
                      <Input
                        value={titleEn}
                        onChange={(e) => setTitleEn(e.target.value)}
                        placeholder={t("staff.companyNotifications.titleLabel")}
                        disabled={isSending}
                        maxLength={200}
                      />
                      <Input
                        value={headingEn}
                        onChange={(e) => setHeadingEn(e.target.value)}
                        placeholder={t("staff.companyNotifications.headingLabel")}
                        disabled={isSending}
                        maxLength={300}
                      />
                      <Textarea
                        value={bodyEn}
                        onChange={(e) => setBodyEn(e.target.value)}
                        placeholder={t("staff.companyNotifications.bodyLabel")}
                        disabled={isSending}
                        rows={4}
                      />
                      {renderActionsEditor(actionsEn, setActionsEn)}
                    </div>
                  )}
                </div>
              </div>

              {/* Right column: Live Preview */}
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

                <div className="rounded-lg border bg-background p-5 shadow-sm flex flex-col max-h-[520px]">
                  <CompanyNotificationCardContent
                    title={previewResolved.title}
                    heading={previewResolved.heading}
                    body={previewResolved.body}
                    actions={previewResolved.actions}
                    createdAt={new Date().toISOString()}
                    isNew
                    locale={previewLocale}
                    dontRemind={previewDontRemind}
                    onDontRemindChange={setPreviewDontRemind}
                    previewMode
                  />
                </div>

                <div className="rounded-md border p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-3">
                    <label
                      htmlFor="company-notif-lock-seconds"
                      className="text-xs font-medium text-foreground"
                    >
                      {t("staff.companyNotifications.lockSecondsLabel")}
                    </label>
                    <Input
                      id="company-notif-lock-seconds"
                      type="number"
                      min={0}
                      max={60}
                      step={1}
                      value={lockSecondsInput}
                      onChange={(e) => {
                        setLockSecondsTouched(true);
                        setLockSecondsInput(e.target.value);
                      }}
                      disabled={isSending}
                      className="h-8 w-20 text-right tabular-nums"
                    />
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    {t("staff.companyNotifications.lockSecondsHint")}
                  </p>
                </div>

                <div
                  className={cn(
                    "rounded-md border px-3 py-2 text-xs flex items-start gap-2",
                    popupEnabled
                      ? "bg-muted/40 text-muted-foreground"
                      : "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-200"
                  )}
                >
                  {!popupEnabled && (
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  )}
                  <span>
                    {popupEnabled
                      ? lockSecondsPreview > 0
                        ? t("staff.companyNotifications.previewSettingsInfo", {
                            seconds: lockSecondsPreview,
                          })
                        : t("staff.companyNotifications.previewSettingsInfoNoLock")
                      : t("staff.companyNotifications.previewPopupDisabledWarning")}
                  </span>
                </div>
              </div>
            </div>
          </div>

          <DialogFooter className="shrink-0 border-t pt-3">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={isSending}
            >
              {t("common.cancel")}
            </Button>
            <Button
              type="button"
              disabled={isSending}
              style={{
                backgroundColor: isSending ? undefined : STAFF_ACCENT_COLOR,
              }}
              onClick={handleOpenConfirm}
            >
              {t("staff.companyNotifications.sendButton")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Confirmation Dialog: Czy na pewno? */}
      <Dialog
        open={showConfirm}
        onOpenChange={(next) => {
          if (!isSending) setShowConfirm(next);
        }}
      >
        <DialogContent className="sm:max-w-[520px]">
          <DialogHeader>
            <DialogTitle>{t("staff.companyNotifications.confirmTitle")}</DialogTitle>
            <DialogDescription>
              {t("staff.companyNotifications.confirmDescription", {
                title: title.trim(),
              })}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3 text-sm">
            <p className="rounded-md border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
              {effectiveIncludeFuture
                ? targetMode === "all"
                  ? t("staff.companyNotifications.confirmTargetAllFutureNote")
                  : t("staff.companyNotifications.confirmTargetStatusesFutureNote")
                : t("staff.companyNotifications.confirmTargetFrozenNote")}
            </p>

            <p className="font-medium text-foreground">
              {t("staff.companyNotifications.confirmRecipientsHeader", {
                count: resolvedRecipients.length,
              })}
            </p>

            {resolvedRecipients.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                {t("staff.companyNotifications.confirmNoCurrentRecipients")}
              </p>
            ) : (
              <ul className="max-h-56 overflow-y-auto rounded-md border divide-y text-sm">
                {resolvedRecipients.map((company) => (
                  <li
                    key={company.id}
                    className="flex items-center justify-between gap-3 px-3 py-2"
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-foreground truncate">
                        {company.name}
                      </p>
                      <p className="text-xs text-muted-foreground truncate">
                        {company.email}
                      </p>
                    </div>
                    <span className="text-xs text-muted-foreground shrink-0">
                      {t(`companies.status.${company.status}`)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <DialogFooter className="flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <label className="flex items-start gap-2 text-sm cursor-pointer select-none text-left">
              <input
                type="checkbox"
                checked={sendEmail}
                onChange={(e) => setSendEmail(e.target.checked)}
                disabled={isSending}
                className="mt-0.5 h-4 w-4 shrink-0 accent-[#DB5ABA]"
              />
              <span>
                <span className="font-medium text-foreground block leading-tight">
                  {t("staff.companyNotifications.confirmSendEmailLabel")}
                </span>
                <span className="text-[11px] text-muted-foreground block leading-snug mt-0.5">
                  {effectiveIncludeFuture
                    ? t("staff.companyNotifications.confirmSendEmailAutoHint")
                    : t("staff.companyNotifications.confirmSendEmailHint")}
                </span>
              </span>
            </label>
            <div className="flex items-center justify-end gap-2 shrink-0">
              <Button
                type="button"
                variant="outline"
                onClick={() => setShowConfirm(false)}
                disabled={isSending}
              >
                {t("common.cancel")}
              </Button>
              <Button
                type="button"
                disabled={isSending}
                style={{
                  backgroundColor: isSending ? undefined : STAFF_ACCENT_COLOR,
                }}
                onClick={() => void handleSend()}
              >
                {isSending
                  ? t("staff.companyNotifications.sending")
                  : t("staff.companyNotifications.confirmSubmit")}
              </Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
