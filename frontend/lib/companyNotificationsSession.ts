const COMPANY_NOTIF_SNOOZED_PREFIX = "company-notif-snoozed:";

function snoozeKey(userId: number | null, notificationId: number): string {
  const userPart = userId !== null ? String(userId) : "anon";
  return `${COMPANY_NOTIF_SNOOZED_PREFIX}${userPart}:${notificationId}`;
}

export function isNotificationSnoozedInSession(
  userId: number | null,
  notificationId: number
): boolean {
  if (typeof window === "undefined") return false;
  try {
    return sessionStorage.getItem(snoozeKey(userId, notificationId)) === "true";
  } catch {
    return false;
  }
}

export function markNotificationSnoozedInSession(
  userId: number | null,
  notificationId: number
): void {
  if (typeof window === "undefined") return;
  try {
    sessionStorage.setItem(snoozeKey(userId, notificationId), "true");
  } catch {
    /* ignore storage errors */
  }
}

export function clearSnoozedNotificationsInSession(): void {
  if (typeof window === "undefined") return;
  try {
    const keysToRemove: string[] = [];
    for (let i = 0; i < sessionStorage.length; i += 1) {
      const key = sessionStorage.key(i);
      if (key && key.startsWith(COMPANY_NOTIF_SNOOZED_PREFIX)) {
        keysToRemove.push(key);
      }
    }
    for (const key of keysToRemove) {
      sessionStorage.removeItem(key);
    }
  } catch {
    /* ignore storage errors */
  }
}
