"use client";

import React from "react";
import { useRouter } from "next/navigation";
import useSWR from "swr";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { toast } from "sonner";
import { apiClient, fetcher } from "@/lib/api";
import { getUserId } from "@/lib/auth";
import { useTranslation } from "@/lib/i18n";
import {
  COMPANY_NOTIFICATIONS_SWR_KEY,
  resolveLocalizedNotification,
  type CompanyNotificationItem,
  type CompanyNotificationsResponse,
} from "@/lib/companyNotifications";
import {
  isNotificationSnoozedInSession,
  markNotificationSnoozedInSession,
} from "@/lib/companyNotificationsSession";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";
import { CompanyNotificationCardContent } from "@/components/exhibitor/CompanyNotificationCardContent";

const POLL_MS = 30000;

interface CompanyNotificationsContextValue {
  items: CompanyNotificationItem[];
  unreadCount: number;
  isLoading: boolean;
  openNotification: (notificationId: number) => void;
  refresh: () => Promise<CompanyNotificationsResponse | undefined>;
}

const CompanyNotificationsContext = React.createContext<
  CompanyNotificationsContextValue | undefined
>(undefined);

export function useCompanyNotifications() {
  const ctx = React.useContext(CompanyNotificationsContext);
  if (!ctx) {
    throw new Error(
      "useCompanyNotifications must be used within CompanyNotificationsProvider"
    );
  }
  return ctx;
}

export function CompanyNotificationsProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const { t, locale } = useTranslation();
  const router = useRouter();
  const userId = getUserId();

  const { data, isLoading, mutate } = useSWR<CompanyNotificationsResponse>(
    COMPANY_NOTIFICATIONS_SWR_KEY,
    fetcher,
    { refreshInterval: POLL_MS, revalidateOnFocus: true }
  );

  const items = React.useMemo(() => data?.items ?? [], [data?.items]);
  const unreadCount = data?.unread_count ?? 0;
  const popupEnabled = data?.popup_enabled ?? true;
  const lockSeconds = data?.lock_seconds ?? 10;

  const [open, setOpen] = React.useState(false);
  const [mode, setMode] = React.useState<"auto" | "manual">("auto");
  const [queueIds, setQueueIds] = React.useState<number[]>([]);
  const [activeIndex, setActiveIndex] = React.useState(0);
  const [dontRemind, setDontRemind] = React.useState(false);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [completedLockIds, setCompletedLockIds] = React.useState<Set<number>>(
    () => new Set()
  );
  const [remainingSeconds, setRemainingSeconds] = React.useState(0);

  const itemsById = React.useMemo(() => {
    const map = new Map<number, CompanyNotificationItem>();
    for (const item of items) {
      map.set(item.id, item);
    }
    return map;
  }, [items]);

  // Auto-open unread notifications not yet snoozed in this session
  React.useEffect(() => {
    if (!data || !popupEnabled) return;
    if (open) return;

    const pending = data.items
      .filter(
        (item) =>
          item.is_new &&
          (item.show_popup ?? true) &&
          !isNotificationSnoozedInSession(userId, item.id)
      )
      .sort((a, b) => {
        const autoDiff =
          Number(Boolean(b.include_future_companies)) -
          Number(Boolean(a.include_future_companies));
        if (autoDiff !== 0) return autoDiff;
        if (a.include_future_companies && b.include_future_companies) {
          if (a.auto_send_order !== b.auto_send_order) {
            return a.auto_send_order - b.auto_send_order;
          }
          const createdCmp = a.created_at.localeCompare(b.created_at);
          if (createdCmp !== 0) return createdCmp;
          return a.id - b.id;
        }
        const createdCmp = b.created_at.localeCompare(a.created_at);
        if (createdCmp !== 0) return createdCmp;
        return b.id - a.id;
      });
    if (pending.length === 0) return;

    setQueueIds(pending.map((item) => item.id));
    setActiveIndex(0);
    setMode("auto");
    setDontRemind(false);
    setOpen(true);
  }, [data, popupEnabled, open, userId]);

  const queueItems = React.useMemo(
    () =>
      queueIds
        .map((id) => itemsById.get(id))
        .filter((item): item is CompanyNotificationItem => Boolean(item)),
    [queueIds, itemsById]
  );

  const safeIndex =
    queueItems.length > 0 ? Math.min(activeIndex, queueItems.length - 1) : 0;
  const activeItem = queueItems[safeIndex] ?? null;

  // Reset open state if the currently displayed notification vanished (e.g. hidden/deleted during polling)
  React.useEffect(() => {
    if (open && !activeItem) {
      setOpen(false);
      setQueueIds([]);
      setActiveIndex(0);
      setDontRemind(false);
    }
  }, [open, activeItem]);

  const activeLockSeconds = activeItem?.lock_seconds ?? lockSeconds;

  const needsInitialLock = Boolean(
    open &&
      mode === "auto" &&
      activeItem &&
      !activeItem.lock_completed_at &&
      !completedLockIds.has(activeItem.id) &&
      activeLockSeconds > 0
  );

  // Track countdown only when first-view lock applies
  React.useEffect(() => {
    if (!needsInitialLock || !activeItem) {
      setRemainingSeconds(0);
      return;
    }

    const targetId = activeItem.id;
    let current = activeLockSeconds;
    setRemainingSeconds(current);

    const interval = window.setInterval(() => {
      current -= 1;
      if (current <= 0) {
        window.clearInterval(interval);
        setRemainingSeconds(0);
        setCompletedLockIds((prev) => {
          const next = new Set(prev);
          next.add(targetId);
          return next;
        });
        apiClient
          .post(`/api/company-notifications/${targetId}/complete-lock/`)
          .then(() => mutate())
          .catch(() => {
            /* keep unlocked locally even if background sync fails */
          });
      } else {
        setRemainingSeconds(current);
      }
    }, 1000);

    return () => {
      window.clearInterval(interval);
    };
  }, [needsInitialLock, activeItem?.id, activeLockSeconds, mutate]);

  const isLocked = needsInitialLock && remainingSeconds > 0;

  const openNotification = React.useCallback(
    (notificationId: number) => {
      const target = itemsById.get(notificationId);
      if (target && target.is_system && target.show_popup === false && target.is_new) {
        apiClient
          .post(`/api/company-notifications/${notificationId}/dismiss/`)
          .then(() => mutate())
          .catch(() => {
            /* ignore background read sync failure */
          });
      }
      setQueueIds([notificationId]);
      setActiveIndex(0);
      setMode("manual");
      setDontRemind(false);
      setOpen(true);
    },
    [itemsById, mutate]
  );

  const advanceOrCloseAfterAction = React.useCallback(
    (handledId: number) => {
      setDontRemind(false);
      if (mode === "manual") {
        setOpen(false);
        setQueueIds([]);
        return;
      }
      const next = queueIds.filter((id) => id !== handledId);
      setQueueIds(next);
      if (next.length === 0) {
        setOpen(false);
        setActiveIndex(0);
        return;
      }
      setActiveIndex((idx) => Math.min(idx, next.length - 1));
    },
    [mode, queueIds]
  );

  const handleRemindLater = React.useCallback(() => {
    if (!activeItem || isLocked || isSubmitting) return;
    const targetId = activeItem.id;
    apiClient
      .post(`/api/company-notifications/${targetId}/remind-later/`)
      .then(() => mutate())
      .catch(() => {
        /* ignore background tracking failure */
      });
    if (mode === "auto") {
      markNotificationSnoozedInSession(userId, targetId);
    }
    advanceOrCloseAfterAction(targetId);
  }, [activeItem, isLocked, isSubmitting, mode, userId, mutate, advanceOrCloseAfterAction]);

  const handleActionClick = React.useCallback(
    (action: { label: string; url: string }) => {
      if (!activeItem) return;
      apiClient
        .post(`/api/company-notifications/${activeItem.id}/action-click/`, {
          label: action.label,
          url: action.url,
        })
        .then(() => mutate())
        .catch(() => {
          /* ignore background tracking failure */
        });
    },
    [activeItem, mutate]
  );

  const handleDismiss = React.useCallback(async () => {
    if (!activeItem || isLocked || isSubmitting) return;
    setIsSubmitting(true);
    try {
      await apiClient.post(`/api/company-notifications/${activeItem.id}/dismiss/`);
      await mutate();
      advanceOrCloseAfterAction(activeItem.id);
    } catch {
      toast.error(t("exhibitor.notifications.dismissError"));
    } finally {
      setIsSubmitting(false);
    }
  }, [activeItem, isLocked, isSubmitting, mutate, advanceOrCloseAfterAction, t]);

  const handleDialogOpenChange = React.useCallback(
    (nextOpen: boolean) => {
      if (!nextOpen && isLocked) {
        return;
      }
      if (!nextOpen && mode === "auto") {
        for (const id of queueIds) {
          const item = itemsById.get(id);
          if (item?.is_new) {
            markNotificationSnoozedInSession(userId, id);
          }
        }
      }
      if (!nextOpen) {
        setDontRemind(false);
        setQueueIds([]);
        setActiveIndex(0);
      }
      setOpen(nextOpen);
    },
    [isLocked, mode, queueIds, itemsById, userId]
  );

  const localized = activeItem
    ? resolveLocalizedNotification(activeItem, locale)
    : null;

  const value = React.useMemo<CompanyNotificationsContextValue>(
    () => ({
      items,
      unreadCount,
      isLoading,
      openNotification,
      refresh: () => mutate(),
    }),
    [items, unreadCount, isLoading, openNotification, mutate]
  );

  return (
    <CompanyNotificationsContext.Provider value={value}>
      {children}

      <Dialog open={open && Boolean(activeItem)} onOpenChange={handleDialogOpenChange}>
        <DialogContent
          closeDisabled={isLocked}
          onEscapeKeyDown={(e) => {
            if (isLocked) e.preventDefault();
          }}
          onPointerDownOutside={(e) => {
            if (isLocked) e.preventDefault();
          }}
          onInteractOutside={(e) => {
            if (isLocked) e.preventDefault();
          }}
          className="sm:max-w-[560px] max-h-[85vh] flex flex-col gap-0 overflow-hidden"
        >
          <DialogDescription className="sr-only">
            {t("exhibitor.notifications.tooltip")}
          </DialogDescription>

          {activeItem && localized && (
            <CompanyNotificationCardContent
              title={localized.title}
              heading={localized.heading}
              body={localized.body}
              actions={localized.actions}
              createdAt={activeItem.created_at}
              isNew={activeItem.is_new}
              locale={locale}
              dontRemind={dontRemind}
              onDontRemindChange={setDontRemind}
              isLocked={isLocked}
              remainingSeconds={remainingSeconds}
              isSubmitting={isSubmitting}
              onRemindLater={handleRemindLater}
              onDismiss={() => void handleDismiss()}
              onClose={() => handleDialogOpenChange(false)}
              onActionClick={handleActionClick}
              quietSystem={Boolean(activeItem.is_system && activeItem.show_popup === false)}
              onNavigateInternal={(url) => {
                if (isLocked) return;
                handleDialogOpenChange(false);
                router.push(url);
              }}
              titleNode={
                <DialogTitle className="text-lg font-semibold leading-snug tracking-[-0.015em]">
                  {localized.title}
                </DialogTitle>
              }
              headerRight={
                mode === "auto" && queueItems.length > 1 ? (
                  <div className="flex items-center gap-1 shrink-0">
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7"
                      disabled={isLocked || safeIndex === 0}
                      onClick={() => {
                        setDontRemind(false);
                        setActiveIndex((idx) => Math.max(0, idx - 1));
                      }}
                      aria-label={t("exhibitor.notifications.prev")}
                    >
                      <ChevronLeft className="h-4 w-4" />
                    </Button>
                    <span className="text-xs text-muted-foreground tabular-nums px-1">
                      {t("exhibitor.notifications.counter", {
                        current: safeIndex + 1,
                        total: queueItems.length,
                      })}
                    </span>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7"
                      disabled={isLocked || safeIndex >= queueItems.length - 1}
                      onClick={() => {
                        setDontRemind(false);
                        setActiveIndex((idx) =>
                          Math.min(queueItems.length - 1, idx + 1)
                        );
                      }}
                      aria-label={t("exhibitor.notifications.next")}
                    >
                      <ChevronRight className="h-4 w-4" />
                    </Button>
                  </div>
                ) : undefined
              }
            />
          )}
        </DialogContent>
      </Dialog>
    </CompanyNotificationsContext.Provider>
  );
}
