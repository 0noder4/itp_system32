"use client";

import React from "react";
import { ArrowRight, Clock, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import { ACCENT_COLOR } from "@/lib/colors";
import { useTranslation, type Locale } from "@/lib/i18n";
import {
  isPlaceholderActionUrl,
  isSafeActionUrl,
  type CompanyNotificationAction,
} from "@/lib/companyNotifications";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface CompanyNotificationCardContentProps {
  title: string;
  heading: string;
  body: string;
  actions: CompanyNotificationAction[];
  createdAt?: string | null;
  isNew: boolean;
  locale: Locale;
  dontRemind: boolean;
  onDontRemindChange: (checked: boolean) => void;
  isLocked?: boolean;
  remainingSeconds?: number;
  isSubmitting?: boolean;
  onRemindLater?: () => void;
  onDismiss?: () => void;
  onClose?: () => void;
  onActionClick?: (action: CompanyNotificationAction) => void;
  quietSystem?: boolean;
  onNavigateInternal?: (url: string) => void;
  previewMode?: boolean;
  titleNode?: React.ReactNode;
  headerRight?: React.ReactNode;
}

export function CompanyNotificationCardContent({
  title,
  heading,
  body,
  actions,
  createdAt,
  isNew,
  locale,
  dontRemind,
  onDontRemindChange,
  isLocked = false,
  remainingSeconds = 0,
  isSubmitting = false,
  onRemindLater,
  onDismiss,
  onClose,
  onActionClick,
  quietSystem = false,
  onNavigateInternal,
  previewMode = false,
  titleNode,
  headerRight,
}: CompanyNotificationCardContentProps) {
  const { t } = useTranslation();

  const formattedDate = React.useMemo(() => {
    if (!createdAt) return null;
    const date = new Date(createdAt);
    if (Number.isNaN(date.getTime())) return null;
    return date.toLocaleDateString(locale === "pl" ? "pl-PL" : "en-GB", {
      day: "numeric",
      month: "long",
      year: "numeric",
    });
  }, [createdAt, locale]);

  const validActions = React.useMemo(
    () => actions.filter((a) => a.label.trim() && isSafeActionUrl(a.url)),
    [actions]
  );

  const renderActionButton = (action: CompanyNotificationAction, index: number) => {
    const isPrimary = index === 0;
    const isPlaceholder = isPlaceholderActionUrl(action.url);

    const commonStyle = isPrimary
      ? { backgroundColor: ACCENT_COLOR, color: "#ffffff" }
      : undefined;

    if (isPlaceholder) {
      return (
        <Button
          key={`${action.label}-${index}`}
          type="button"
          variant={isPrimary ? "default" : "outline"}
          style={commonStyle}
          className={cn(
            "gap-1.5",
            isPrimary && "hover:opacity-90"
          )}
          onClick={() => {
            toast.info(t("exhibitor.notifications.linkComingSoon"));
          }}
        >
          <span>{action.label}</span>
        </Button>
      );
    }

    const isInternal =
      action.url.startsWith("/") && !action.url.startsWith("//");

    if (isInternal && !previewMode && onNavigateInternal) {
      return (
        <Button
          key={`${action.label}-${index}`}
          type="button"
          variant={isPrimary ? "default" : "outline"}
          disabled={isLocked}
          style={commonStyle}
          className={cn("gap-1.5", isPrimary && "hover:opacity-90")}
          onClick={() => {
            if (isLocked) return;
            onActionClick?.(action);
            onNavigateInternal(action.url);
          }}
        >
          <span>{action.label}</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </Button>
      );
    }

    return (
      <Button
        key={`${action.label}-${index}`}
        asChild
        variant={isPrimary ? "default" : "outline"}
        style={commonStyle}
        className={cn("gap-1.5", isPrimary && "hover:opacity-90")}
      >
        <a
          href={action.url}
          target="_blank"
          rel="noopener noreferrer"
          onClick={() => {
            if (!previewMode) {
              onActionClick?.(action);
            }
          }}
        >
          <span>{action.label}</span>
          <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </Button>
    );
  };

  const lockSuffix = isLocked && remainingSeconds > 0 ? ` (${remainingSeconds}s)` : "";

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      {/* Header */}
      <div className="shrink-0 space-y-1.5 pr-6">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            {titleNode ? (
              titleNode
            ) : (
              <h3 className="text-lg font-semibold leading-snug tracking-[-0.015em] text-foreground">
                {title}
              </h3>
            )}
          </div>
          {headerRight}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {isNew && (
            <span
              className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium text-white"
              style={{ backgroundColor: ACCENT_COLOR }}
            >
              {t("exhibitor.notifications.newBadge")}
            </span>
          )}
          {formattedDate && <span>{formattedDate}</span>}
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="min-h-0 flex-1 overflow-y-auto custom-scrollbar space-y-3 pr-1">
        {heading.trim().length > 0 && (
          <p className="text-base font-semibold leading-snug tracking-[-0.01em] text-foreground">
            {heading}
          </p>
        )}
        <div className="rounded-md border bg-muted/40 px-4 py-3 text-sm leading-relaxed text-foreground/90 whitespace-pre-line break-words">
          {body}
        </div>

        {isLocked && remainingSeconds > 0 && (
          <div
            aria-live="polite"
            className="flex items-center gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200"
          >
            <Clock className="h-3.5 w-3.5 shrink-0" />
            <span>
              {t("exhibitor.notifications.countdownHint", {
                seconds: remainingSeconds,
              })}
            </span>
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="shrink-0 flex flex-col gap-3 border-t pt-3 sm:flex-row sm:items-center sm:justify-between">
        {isNew && !quietSystem ? (
          <label className="flex items-center gap-2 text-sm text-foreground cursor-pointer select-none">
            <input
              type="checkbox"
              checked={dontRemind}
              onChange={(e) => onDontRemindChange(e.target.checked)}
              disabled={isSubmitting}
              className="h-4 w-4 accent-[#F55718] cursor-pointer"
            />
            <span>{t("exhibitor.notifications.dontRemindCheckbox")}</span>
          </label>
        ) : (
          <span />
        )}

        <div className="flex flex-wrap items-center justify-end gap-2">
          {validActions.map((action, index) => renderActionButton(action, index))}

          {isNew && !quietSystem ? (
            dontRemind ? (
              <Button
                type="button"
                variant="secondary"
                disabled={isLocked || isSubmitting}
                onClick={onDismiss}
                className={cn(isLocked && "opacity-50")}
              >
                {t("exhibitor.notifications.dontRemindButton")}
                {lockSuffix}
              </Button>
            ) : (
              <Button
                type="button"
                variant="outline"
                disabled={isLocked || isSubmitting}
                onClick={onRemindLater}
                className={cn(isLocked && "opacity-50")}
              >
                {t("exhibitor.notifications.remindLaterButton")}
                {lockSuffix}
              </Button>
            )
          ) : (
            <Button type="button" variant="outline" onClick={onClose}>
              {t("exhibitor.notifications.closeButton")}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
