"use client";

import React from "react";
import { Bell } from "lucide-react";
import { useTranslation } from "@/lib/i18n";
import { resolveLocalizedNotification } from "@/lib/companyNotifications";
import { useCompanyNotifications } from "@/components/exhibitor/CompanyNotificationsContext";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function CompanyNotificationsBell({
  accentColor,
}: {
  accentColor: string;
}) {
  const { t, locale } = useTranslation();
  const { items, unreadCount, openNotification } = useCompanyNotifications();
  const [popoverOpen, setPopoverOpen] = React.useState(false);

  return (
    <Popover open={popoverOpen} onOpenChange={setPopoverOpen}>
      <Tooltip>
        <TooltipTrigger asChild>
          <PopoverTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="relative h-9 w-9"
              aria-label={t("exhibitor.notifications.title")}
            >
              <Bell className="h-5 w-5" />
              {unreadCount > 0 && (
                <span
                  className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] font-semibold text-white"
                  style={{ backgroundColor: accentColor }}
                >
                  {unreadCount > 99 ? "99+" : unreadCount}
                </span>
              )}
            </Button>
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipContent side="bottom" className="max-w-xs">
          {t("exhibitor.notifications.tooltip")}
        </TooltipContent>
      </Tooltip>
      <PopoverContent align="end" className="w-80 p-0">
        <div className="flex items-center justify-between border-b px-3 py-2">
          <p className="text-sm font-semibold">
            {t("exhibitor.notifications.title")}
          </p>
          {unreadCount > 0 && (
            <span
              className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium text-white"
              style={{ backgroundColor: accentColor }}
            >
              {unreadCount}
            </span>
          )}
        </div>
        <ul className="max-h-80 overflow-auto">
          {items.length === 0 && (
            <li className="px-3 py-4 text-sm text-muted-foreground">
              {t("exhibitor.notifications.empty")}
            </li>
          )}
          {items.map((item) => {
            const localized = resolveLocalizedNotification(item, locale);
            const previewText = localized.heading || localized.body;
            return (
              <li
                key={item.id}
                className={cn(
                  "border-b last:border-0",
                  item.is_new && "bg-muted/40"
                )}
              >
                <button
                  type="button"
                  className="block w-full px-3 py-2.5 text-left text-sm hover:bg-muted/60 transition-colors"
                  onClick={() => {
                    setPopoverOpen(false);
                    openNotification(item.id);
                  }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-foreground line-clamp-1">
                      {localized.title}
                    </span>
                    {item.is_new && (
                      <span
                        className="h-2 w-2 shrink-0 rounded-full"
                        style={{ backgroundColor: accentColor }}
                        aria-label={t("exhibitor.notifications.newBadge")}
                      />
                    )}
                  </div>
                  {previewText && (
                    <div className="mt-0.5 text-xs text-muted-foreground line-clamp-2">
                      {previewText}
                    </div>
                  )}
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    {new Date(item.created_at).toLocaleString(
                      locale === "pl" ? "pl-PL" : "en-GB"
                    )}
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
