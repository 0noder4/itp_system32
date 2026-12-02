import type { Locale } from "./i18n";

type LocalizedPair = {
  pl: string;
  en: string;
};

const UNSAFE_OR_TECHNICAL_RE =
  /<html|<!doctype|traceback|\bexception\b|request failed with status code|\{.*:.*\}|\n/i;

const EXACT_MESSAGES: Record<string, LocalizedPair> = {
  // Generic / DRF required & type errors
  "This field is required": {
    pl: "To pole jest wymagane.",
    en: "This field is required.",
  },
  "This field is required.": {
    pl: "To pole jest wymagane.",
    en: "This field is required.",
  },
  "This field may not be blank.": {
    pl: "To pole nie może być puste.",
    en: "This field may not be blank.",
  },
  "This field may not be null.": {
    pl: "To pole nie może być puste.",
    en: "This field may not be null.",
  },
  "Enter a valid URL.": {
    pl: "Podaj prawidłowy adres URL.",
    en: "Enter a valid URL.",
  },
  "Enter a valid email address.": {
    pl: "Podaj prawidłowy adres e-mail.",
    en: "Enter a valid email address.",
  },
  "A valid integer is required.": {
    pl: "Podaj prawidłową liczbę całkowitą.",
    en: "A valid integer is required.",
  },
  "A valid number is required.": {
    pl: "Podaj prawidłową liczbę.",
    en: "A valid number is required.",
  },
  "The submitted file is empty.": {
    pl: "Wybrany plik jest pusty.",
    en: "The submitted file is empty.",
  },
  "The submitted data was not a file. Check the encoding type on the form.": {
    pl: "Przesłane dane nie są poprawnym plikiem.",
    en: "The submitted data was not a file.",
  },
  "Cannot save a draft while this stage is pending approval or accepted": {
    pl: "Nie można zapisać wersji roboczej, gdy etap oczekuje na akceptację lub jest zaakceptowany.",
    en: "Cannot save a draft while this stage is pending approval or accepted.",
  },

  // Stage 1
  "Full name is required": {
    pl: "Pełna nazwa firmy jest wymagana.",
    en: "Full name is required.",
  },
  "Full name must be 255 characters or less": {
    pl: "Pełna nazwa firmy może mieć maksymalnie 255 znaków.",
    en: "Full name must be 255 characters or less.",
  },
  "NIP is required": {
    pl: "Numer NIP jest wymagany.",
    en: "NIP is required.",
  },
  "NIP must be 20 characters or less": {
    pl: "Numer NIP może mieć maksymalnie 20 znaków.",
    en: "NIP must be 20 characters or less.",
  },
  "Street is required": {
    pl: "Nazwa ulicy jest wymagana.",
    en: "Street is required.",
  },
  "Street must be 255 characters or less": {
    pl: "Nazwa ulicy może mieć maksymalnie 255 znaków.",
    en: "Street must be 255 characters or less.",
  },
  "Home number must be 10 characters or less": {
    pl: "Numer domu może mieć maksymalnie 10 znaków.",
    en: "Home number must be 10 characters or less.",
  },
  "Apartment number must be 10 characters or less": {
    pl: "Numer lokalu może mieć maksymalnie 10 znaków.",
    en: "Apartment number must be 10 characters or less.",
  },
  "City is required": {
    pl: "Miasto jest wymagane.",
    en: "City is required.",
  },
  "City must be 100 characters or less": {
    pl: "Miasto może mieć maksymalnie 100 znaków.",
    en: "City must be 100 characters or less.",
  },
  "Country is required": {
    pl: "Kraj jest wymagany.",
    en: "Country is required.",
  },
  "Country must be 100 characters or less": {
    pl: "Kraj może mieć maksymalnie 100 znaków.",
    en: "Country must be 100 characters or less.",
  },
  "Postal code is required": {
    pl: "Kod pocztowy jest wymagany.",
    en: "Postal code is required.",
  },
  "Postal code must be 20 characters or less": {
    pl: "Kod pocztowy może mieć maksymalnie 20 znaków.",
    en: "Postal code must be 20 characters or less.",
  },

  // Stage 2
  "Stand type is required": {
    pl: "Wybierz rodzaj zabudowy stoiska.",
    en: "Stand type is required.",
  },
  "Acknowledgement of electrical power in stage 2 is required": {
    pl: "Wymagane jest potwierdzenie informacji o mocy elektrycznej.",
    en: "Acknowledgement of electrical power is required.",
  },
  "Acknowledgement of electrical power in stage 2 is required.": {
    pl: "Wymagane jest potwierdzenie informacji o mocy elektrycznej.",
    en: "Acknowledgement of electrical power is required.",
  },
  "Description must be 255 characters or less": {
    pl: "Opis może mieć maksymalnie 255 znaków.",
    en: "Description must be 255 characters or less.",
  },
  "Name sign text must be 255 characters or less": {
    pl: "Tekst na fryzie może mieć maksymalnie 255 znaków.",
    en: "Name sign text must be 255 characters or less.",
  },
  "Name sign text is required for provided stand": {
    pl: "Podaj tekst na fryz dla zabudowy organizatora.",
    en: "Name sign text is required for provided stand.",
  },
  "Construction dimensions are required for self construction": {
    pl: "Podaj wymiary zabudowy własnej (długość x szerokość x wysokość).",
    en: "Construction dimensions are required for self construction.",
  },
  "Stand visualization is required for self construction": {
    pl: "Wizualizacja stoiska jest wymagana przy własnej zabudowie.",
    en: "Stand visualization is required for self construction.",
  },
  "Carpet selection is required": {
    pl: "Wybierz rodzaj wykładziny.",
    en: "Carpet selection is required.",
  },
  "Carpet color is required": {
    pl: "Wybierz kolor wykładziny.",
    en: "Carpet color is required.",
  },
  "Quantity must be 0 or greater": {
    pl: "Liczba nie może być mniejsza niż 0.",
    en: "Quantity must be 0 or greater.",
  },
  "Quantity must be 50 or less": {
    pl: "Maksymalna liczba to 50.",
    en: "Quantity must be 50 or less.",
  },

  // Stage 3
  "Choose whether you will conduct a workshop": {
    pl: "Zaznacz, czy firma poprowadzi warsztaty.",
    en: "Choose whether you will conduct a workshop.",
  },
  "Choose whether you will conduct a workshop (yes or no).": {
    pl: "Zaznacz, czy firma poprowadzi warsztaty.",
    en: "Choose whether you will conduct a workshop.",
  },
  "Select a preferred fair day": {
    pl: "Wybierz preferowany dzień targów.",
    en: "Select a preferred fair day.",
  },
  "Add at least one workshop facilitator": {
    pl: "Dodaj co najmniej jednego prowadzącego warsztat.",
    en: "Add at least one workshop facilitator.",
  },
  "Phone number is required": {
    pl: "Numer telefonu jest wymagany.",
    en: "Phone number is required.",
  },
  "Please enter a valid phone number.": {
    pl: "Podaj prawidłowy numer telefonu.",
    en: "Please enter a valid phone number.",
  },
  "Phone number must contain between 7 and 15 digits.": {
    pl: "Numer telefonu musi zawierać od 7 do 15 cyfr.",
    en: "Phone number must contain between 7 and 15 digits.",
  },
  "Phone number must contain at least 7 digits.": {
    pl: "Numer telefonu musi zawierać co najmniej 7 cyfr.",
    en: "Phone number must contain at least 7 digits.",
  },
  "Phone number is too long.": {
    pl: "Numer telefonu jest za długi.",
    en: "Phone number is too long.",
  },
  "Select at least one facilitator phone number.": {
    pl: "Wybierz co najmniej jeden numer telefonu prowadzącego.",
    en: "Select at least one facilitator phone number.",
  },

  // Stage 4
  "Position name is required": {
    pl: "Nazwa stanowiska jest wymagana.",
    en: "Position name is required.",
  },
  "Work form is required": {
    pl: "Forma pracy jest wymagana.",
    en: "Work form is required.",
  },
  "Workload is required": {
    pl: "Wymiar etatu jest wymagany.",
    en: "Workload is required.",
  },
  "Contract type is required": {
    pl: "Rodzaj umowy jest wymagany.",
    en: "Contract type is required.",
  },
  "Description is required": {
    pl: "Opis jest wymagany.",
    en: "Description is required.",
  },
  "Benefits are required": {
    pl: "Oferowane benefity są wymagane.",
    en: "Benefits are required.",
  },
  "Requirements are required": {
    pl: "Wymagania są wymagane.",
    en: "Requirements are required.",
  },
  "Application URL or email is required": {
    pl: "Link do aplikacji lub adres e-mail jest wymagany.",
    en: "Application URL or email is required.",
  },
  "Must be a valid URL or email address": {
    pl: "Podaj prawidłowy adres URL lub adres e-mail.",
    en: "Must be a valid URL or email address.",
  },
  "Catalogue logo is required": {
    pl: "Logo do katalogu jest wymagane.",
    en: "Catalogue logo is required.",
  },
  "Unsupported file format. Allowed logo formats: PNG, JPG, WEBP, SVG.": {
    pl: "Nieobsługiwany format pliku. Dozwolone formaty logo: PNG, JPG, WEBP, SVG.",
    en: "Unsupported file format. Allowed logo formats: PNG, JPG, WEBP, SVG.",
  },
  "Unsupported logo format. Allowed formats: PNG, JPG, JPEG, WEBP, SVG.": {
    pl: "Nieobsługiwany format pliku logo. Dozwolone formaty: PNG, JPG, JPEG, WEBP, SVG.",
    en: "Unsupported logo format. Allowed formats: PNG, JPG, JPEG, WEBP, SVG.",
  },
  "Nieobsługiwany format pliku logo. Dozwolone formaty: PNG, JPG, JPEG, WEBP, SVG.": {
    pl: "Nieobsługiwany format pliku logo. Dozwolone formaty: PNG, JPG, JPEG, WEBP, SVG.",
    en: "Unsupported logo format. Allowed formats: PNG, JPG, JPEG, WEBP, SVG.",
  },
  "Nieobsługiwany format pliku. Dozwolone formaty logo: PNG, JPG, WEBP, SVG.": {
    pl: "Nieobsługiwany format pliku. Dozwolone formaty logo: PNG, JPG, WEBP, SVG.",
    en: "Unsupported file format. Allowed logo formats: PNG, JPG, WEBP, SVG.",
  },

  // Stage 5
  "Electric devices must be 255 characters or less": {
    pl: "Lista urządzeń elektrycznych może mieć maksymalnie 255 znaków.",
    en: "Electric devices must be 255 characters or less.",
  },
  "Electric power must be 255 characters or less": {
    pl: "Łączna moc urządzeń może mieć maksymalnie 255 znaków.",
    en: "Electric power must be 255 characters or less.",
  },
  "Day is required": {
    pl: "Wybierz dzień.",
    en: "Day is required.",
  },
  "Lunch quantity must be 0 or greater": {
    pl: "Liczba obiadów nie może być mniejsza niż 0.",
    en: "Lunch quantity must be 0 or greater.",
  },
  "Lunch quantity must be 100 or less": {
    pl: "Maksymalna liczba obiadów to 100.",
    en: "Lunch quantity must be 100 or less.",
  },
  "Tickets quantity must be 0 or greater": {
    pl: "Liczba biletów nie może być mniejsza niż 0.",
    en: "Tickets quantity must be 0 or greater.",
  },
  "List devices separated by commas, or select low power": {
    pl: "Wpisz urządzenia po przecinku albo zaznacz opcję niskiej mocy.",
    en: "List devices separated by commas, or select low power.",
  },
  "Enter total power in watts, or select low power": {
    pl: "Podaj łączną moc w watach albo zaznacz opcję niskiej mocy.",
    en: "Enter total power in watts, or select low power.",
  },
  "Power must contain digits only": {
    pl: "Moc może zawierać wyłącznie cyfry.",
    en: "Power must contain digits only.",
  },
  "Choose lunch orders or select decline lunches": {
    pl: "Wybierz liczbę obiadów albo zaznacz rezygnację z obiadów.",
    en: "Choose lunch orders or select decline lunches.",
  },
  "First name is required": {
    pl: "Imię jest wymagane.",
    en: "First name is required.",
  },
  "Last name is required": {
    pl: "Nazwisko jest wymagane.",
    en: "Last name is required.",
  },
  "Attendance selection is required": {
    pl: "Wybierz obecność na targach.",
    en: "Attendance selection is required.",
  },
  "Add delegates or select no other delegates": {
    pl: "Dodaj delegatów albo zaznacz brak innych delegatów.",
    en: "Add delegates or select no other delegates.",
  },

  // Auth / registration / password reset
  "Invalid or expired token": {
    pl: "Link jest nieprawidłowy lub wygasł.",
    en: "The link is invalid or has expired.",
  },
  "Invalid token": {
    pl: "Link jest nieprawidłowy.",
    en: "The link is invalid.",
  },
  "Invitation has expired": {
    pl: "Zaproszenie wygasło.",
    en: "Invitation has expired.",
  },
  "Invitation has already been accepted": {
    pl: "Zaproszenie zostało już wykorzystane.",
    en: "Invitation has already been accepted.",
  },
  "Invitation has been cancelled": {
    pl: "Zaproszenie zostało anulowane.",
    en: "Invitation has been cancelled.",
  },
  "A user with this email already exists.": {
    pl: "Użytkownik o takim adresie e-mail już istnieje.",
    en: "A user with this email already exists.",
  },
  "This password is too common.": {
    pl: "To hasło jest zbyt popularne. Wybierz trudniejsze.",
    en: "This password is too common. Choose a stronger one.",
  },
  "This password is entirely numeric.": {
    pl: "Hasło nie może składać się wyłącznie z cyfr.",
    en: "This password cannot be entirely numeric.",
  },
};

type DynamicRule = {
  pattern: RegExp;
  format: (match: RegExpMatchArray, locale: Locale) => string;
};

const DYNAMIC_RULES: DynamicRule[] = [
  {
    pattern: /^Stage (\d+) must be submitted before accessing stage (\d+)\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Najpierw prześlij etap ${m[1]}, zanim przejdziesz do etapu ${m[2]}.`
        : `Submit stage ${m[1]} before accessing stage ${m[2]}.`,
  },
  {
    pattern:
      /^Combined description, benefits and requirements must be at most (\d+) characters\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Łączna długość opisu, benefitów i wymagań to maksymalnie ${m[1]} znaków.`
        : `Combined description, benefits and requirements can be at most ${m[1]} characters.`,
  },
  {
    pattern:
      /^(?:Catalogue description must be at most|Must be at most) (\d+) characters\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Maksymalna długość to ${m[1]} znaków.`
        : `Maximum length is ${m[1]} characters.`,
  },
  {
    pattern:
      /^(?:Logo file is too large(?:\. Maximum size is| \(max)|Plik logo jest za duży(?:\. Maksymalny rozmiar to| \(maksymalnie)) (\d+) MB\)?\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Plik logo jest za duży (maksymalnie ${m[1]} MB).`
        : `Logo file is too large (max ${m[1]} MB).`,
  },
  {
    pattern:
      /^Maximum number of JobWall offers for this package is (\d+) \((\d+) included in the package plus up to (\d+) extra paid offers\)\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Maksymalna liczba ofert JobWall dla wybranego pakietu to ${m[1]} (${m[2]} w cenie pakietu oraz maksymalnie ${m[3]} dodatkowo płatnych).`
        : `Maximum number of JobWall offers for this package is ${m[1]} (${m[2]} included in the package plus up to ${m[3]} extra paid offers).`,
  },
  {
    pattern:
      /^Maksymalna liczba ofert JobWall dla wybranego pakietu to (\d+) \((\d+) w cenie pakietu oraz maksymalnie (\d+) dodatkowo płatnych\)\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Maksymalna liczba ofert JobWall dla wybranego pakietu to ${m[1]} (${m[2]} w cenie pakietu oraz maksymalnie ${m[3]} dodatkowo płatnych).`
        : `Maximum number of JobWall offers for this package is ${m[1]} (${m[2]} included in the package plus up to ${m[3]} extra paid offers).`,
  },
  {
    pattern: /^Ensure this field has no more than (\d+) characters\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Maksymalna długość to ${m[1]} znaków.`
        : `Maximum length is ${m[1]} characters.`,
  },
  {
    pattern: /^Ensure this field has at least (\d+) characters\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Minimalna długość to ${m[1]} znaków.`
        : `Minimum length is ${m[1]} characters.`,
  },
  {
    pattern: /^Ensure this value is greater than or equal to (\d+)\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Wartość nie może być mniejsza niż ${m[1]}.`
        : `Value must be at least ${m[1]}.`,
  },
  {
    pattern: /^Ensure this value is less than or equal to (\d+)\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Wartość nie może być większa niż ${m[1]}.`
        : `Value must be at most ${m[1]}.`,
  },
  {
    pattern: /^Time has wrong format/i,
    format: (_m, locale) =>
      locale === "pl"
        ? "Nieprawidłowy format godziny (GG:MM)."
        : "Invalid time format (HH:MM).",
  },
  {
    pattern: /is not a valid choice\.?$/i,
    format: (_m, locale) =>
      locale === "pl"
        ? "Wybrano nieprawidłową opcję."
        : "Invalid option selected.",
  },
  {
    pattern:
      /^This password is too short\. It must contain at least (\d+) characters\.?$/,
    format: (m, locale) =>
      locale === "pl"
        ? `Hasło jest za krótkie (minimum ${m[1]} znaków).`
        : `This password is too short (minimum ${m[1]} characters).`,
  },
  {
    pattern: /^The password is too similar to/i,
    format: (_m, locale) =>
      locale === "pl"
        ? "Hasło jest zbyt podobne do pozostałych danych konta."
        : "The password is too similar to your account details.",
  },
];

export function localizeKnownMessage(
  raw: unknown,
  locale: Locale
): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > 240) return null;
  if (UNSAFE_OR_TECHNICAL_RE.test(trimmed)) return null;

  const exact = EXACT_MESSAGES[trimmed];
  if (exact) {
    return locale === "pl" ? exact.pl : exact.en;
  }

  for (const rule of DYNAMIC_RULES) {
    const match = trimmed.match(rule.pattern);
    if (match) {
      return rule.format(match, locale);
    }
  }

  return null;
}

export function localizeFieldError(raw: unknown, locale: Locale): string {
  const first = Array.isArray(raw) ? raw[0] : raw;
  return (
    localizeKnownMessage(first, locale) ??
    (locale === "pl"
      ? "Nieprawidłowa wartość w tym polu."
      : "Invalid value in this field.")
  );
}

export function extractFirstErrorString(data: unknown): string | null {
  if (typeof data === "string") {
    const trimmed = data.trim();
    return trimmed || null;
  }
  if (Array.isArray(data)) {
    for (const item of data) {
      const found = extractFirstErrorString(item);
      if (found) return found;
    }
    return null;
  }
  if (data && typeof data === "object") {
    const record = data as Record<string, unknown>;
    for (const priorityKey of ["detail", "message", "non_field_errors"]) {
      if (priorityKey in record) {
        const found = extractFirstErrorString(record[priorityKey]);
        if (found) return found;
      }
    }
    for (const val of Object.values(record)) {
      const found = extractFirstErrorString(val);
      if (found) return found;
    }
  }
  return null;
}

export function formatApiErrorMessage(
  error: unknown,
  locale: Locale,
  options?: { fallback?: string }
): string {
  const err = error as {
    code?: string;
    message?: string;
    response?: { status?: number; data?: unknown };
  } | null;

  if (!err?.response) {
    const rawMsg = typeof err?.message === "string" ? err.message : "";
    if (err?.code === "ECONNABORTED" || /timeout/i.test(rawMsg)) {
      return locale === "pl"
        ? "Przekroczono czas oczekiwania na serwer. Spróbuj ponownie."
        : "The server took too long to respond. Please try again.";
    }
    if (err?.code === "ERR_NETWORK" || /^network error$/i.test(rawMsg.trim())) {
      return locale === "pl"
        ? "Brak połączenia z serwerem. Sprawdź internet i spróbuj ponownie."
        : "Could not connect to the server. Check your connection and try again.";
    }
    const knownClientError = localizeKnownMessage(rawMsg, locale);
    if (knownClientError) {
      return knownClientError;
    }
    if (rawMsg && !options?.fallback) {
      return locale === "pl"
        ? "Brak połączenia z serwerem. Sprawdź internet i spróbuj ponownie."
        : "Could not connect to the server. Check your connection and try again.";
    }
    return (
      options?.fallback ??
      (locale === "pl"
        ? "Wystąpił nieoczekiwany błąd. Spróbuj ponownie."
        : "An unexpected error occurred. Please try again.")
    );
  }

  const status = err.response.status;
  if (status === 413) {
    return locale === "pl"
      ? "Przesyłany plik jest za duży (błąd 413). Zmniejsz rozmiar pliku i spróbuj ponownie."
      : "The uploaded file is too large (error 413). Reduce the file size and try again.";
  }
  if (status === 401) {
    return locale === "pl"
      ? "Sesja wygasła (błąd 401). Zaloguj się ponownie."
      : "Your session expired (error 401). Please log in again.";
  }
  if (status === 403) {
    return locale === "pl"
      ? "Brak uprawnień do tej operacji (błąd 403)."
      : "You do not have permission for this action (error 403).";
  }
  if (status === 404) {
    return locale === "pl"
      ? "Nie znaleziono danych (błąd 404). Odśwież stronę i spróbuj ponownie."
      : "Data not found (error 404). Refresh the page and try again.";
  }
  if (status === 429) {
    return locale === "pl"
      ? "Zbyt wiele prób (błąd 429). Odczekaj chwilę i spróbuj ponownie."
      : "Too many requests (error 429). Please wait a moment and try again.";
  }
  if (typeof status === "number" && status >= 500) {
    return locale === "pl"
      ? `Nie udało się zapisać danych (błąd ${status}). Spróbuj ponownie lub skontaktuj się z organizatorem.`
      : `Could not save data (error ${status}). Please try again or contact the organizer.`;
  }
  if (status === 400) {
    const extracted = extractFirstErrorString(err.response.data);
    const known = localizeKnownMessage(extracted, locale);
    if (known) return known;
    return (
      options?.fallback ??
      (locale === "pl"
        ? "Sprawdź poprawność wpisanych danych (błąd 400)."
        : "Please check the entered data (error 400).")
    );
  }
  if (typeof status === "number") {
    return locale === "pl"
      ? `Wystąpił błąd (błąd ${status}). Spróbuj ponownie.`
      : `An error occurred (error ${status}). Please try again.`;
  }

  return (
    options?.fallback ??
    (locale === "pl"
      ? "Wystąpił nieoczekiwany błąd. Spróbuj ponownie."
      : "An unexpected error occurred. Please try again.")
  );
}
