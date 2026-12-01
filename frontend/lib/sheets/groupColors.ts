/**
 * Opaque header colours for sheet column groups (Excel Master–style bands).
 * Pastels are mixed with var(--background) so light and dark mode stay readable.
 */

/** Solid group band colours (also used in XLSX export — no CSS color-mix). */
export const GROUP_HEADER_BG: Record<string, string> = {
  "INFORMACJE BAZOWE": "#FDBA74",
  STATUSY: "#94A3B8",
  "DANE FIRMY (z formularza)": "#FCD34D",
  "STOISKO (z formularza)": "#93C5FD",
  "PAKIET (wyliczany)": "#A5B4FC",
  "WYPOSAŻENIE (z formularza)": "#6EE7B7",
  "PRĄD (z formularza)": "#C4B5FD",
  "FRYZ (z formularza)": "#F9A8D4",
  "WYKŁADZINA (z formularza)": "#D8B4FE",
  "PRZYJAZD (z formularza)": "#7DD3FC",
  "OBIADY (z formularza)": "#FDE047",
  "DELEGACI NA TARGI (z formularza)": "#FCA5A5",
  "GALA PDI (Mail #2)": "#FB7185",
  "KATALOG (z formularza)": "#86EFAC",
  "ROZLICZENIE (wyliczane)": "#FCD34D",
  "OPIEKUN (edytowalne)": "#FDA4AF",
  "WŁASNA ZABUDOWA": "#FDBA74",
  "MAIL #1": "#FDE68A",
  "MAIL #2": "#FCA5A5",
  "MAIL #3": "#93C5FD",
  "MAIL #4": "#C4B5FD",
  "MAIL #5": "#86EFAC",
  "FINAŁ BIURO NZS": "#6EE7B7",
  "FINAŁ NZS": "#6EE7B7",
  "WELCOME PACKI": "#F9A8D4",
  "OBIADY BEŚCIAKÓW": "#FDE047",
  "LOGISTYKA (edytowalne)": "#67E8F9",
  "WARSZTAT (z formularza firmy)": "#A5B4FC",
  "SALA (z formularza firmy)": "#99F6E4",
  "USTALENIA TR (edytowalne)": "#F9A8D4",
};

export const GROUP_HEADER_HELP: Record<string, string> = {
  "INFORMACJE BAZOWE": "Informacje bazowe: dane identyfikacyjne firmy, opiekunowie i przypisane stoisko.",
  STATUSY: "Statusy: pakiet firmy, postęp etapów 1-5 formularza, opóźnienia, rezygnacje i uwagi.",
  "DANE FIRMY (z formularza)": "Dane firmy z formularza: pełna nazwa, NIP, adres i kontakt.",
  "STOISKO (z formularza)": "Stoisko z formularza: typ zabudowy, wymiary i sprzęt przywożony przez firmę.",
  "PAKIET (wyliczany)": "Pakiet (wyliczany): elementy wliczone w cenę stoiska (światło, gniazdka, kosz, wieszak, fryz).",
  "WYPOSAŻENIE (z formularza)": "Wyposażenie z formularza: ilości elementów z katalogu ITP oraz montaż TV.",
  "PRĄD (z formularza)": "Prąd z formularza: urządzenia elektryczne i łączna moc na stoisku.",
  "FRYZ (z formularza)": "Fryz i pliki z formularza: napis, logo, wizualizacja oraz certyfikat niepalności.",
  "WYKŁADZINA (z formularza)": "Wykładzina z formularza: rodzaj (RIPS / welur) i wybrany kolor.",
  "PRZYJAZD (z formularza)": "Przyjazd z formularza: deklarowane godziny wejścia na targi.",
  "OBIADY (z formularza)": "Obiady z formularza: zamówione obiady i sztuki ponad limit pakietu.",
  "DELEGACI NA TARGI (z formularza)": "Delegaci na targi z formularza: główny przedstawiciel i pozostali wystawcy.",
  "GALA PDI (Mail #2)": "Gala PDI (Mail #2): liczba biletów, dodatkowe bilety i lista uczestników z mailami.",
  "KATALOG (z formularza)": "Katalog i JobWall z formularza: opis, logo, oferty pracy i status publikacji.",
  "ROZLICZENIE (wyliczane)": "Rozliczenie (wyliczane): koszty netto pakietu, dodatków, obiadów, JobWall i PDF zamówienia.",
  "OPIEKUN (edytowalne)": "Kolumny edytowalne opiekuna: akceptacja logo i komentarz przy firmie.",
  "WŁASNA ZABUDOWA": "Własna zabudowa: dane transportu, sloty montażu i odbioru oraz sprawdzenie certyfikatu.",
  "MAIL #1": "potwierdzenie zamówienia, wyposażenia i logo.",
  "MAIL #2": "zaproszenie na galę PDI, liczba osób i maile uczestników.",
  "MAIL #3": "informator, parking, kurier z gadżetami, przyjazd od 6:30 i liczba osób.",
  "MAIL #4": "zaproszenia PDI: kontakt HR i wysyłka imiennych zaproszeń dla każdej osoby z listy.",
  "MAIL #5": "powitanie na targach i uwagi przed startem.",
  "FINAŁ BIURO NZS": "Finał (Taski dla osoby siedzącej w biurze NZS)",
  "FINAŁ NZS": "Finał (Taski dla osoby siedzącej w biurze NZS)",
  "WELCOME PACKI": "Welcome packi: wydanie obiadów, identyfikatorów i gotowość pakietu do odbioru.",
  "OBIADY BEŚCIAKÓW": "Obiady Beściaków: wydawanie bonów na obiady i uwagi przy osobach ze staffu.",
  "LOGISTYKA (edytowalne)": "Kolumny edytowalne logistyki: dodatkowe zamówienia i ustalenia poza katalogiem.",
  "WARSZTAT (z formularza firmy)": "Warsztat z formularza firmy: temat, opis, preferowany termin, prowadzący i uwagi.",
  "SALA (z formularza firmy)": "Sala z formularza firmy: wymagania techniczne sali warsztatowej (rzutnik, HDMI, inne).",
  "USTALENIA TR (edytowalne)": "Ustalenia TR (edytowalne): przypisana sala, ostateczny termin, status i uwagi TR.",
};

export function sheetGroupTooltip(group: string): string {
  const trimmed = (group ?? "").trim();
  if (!trimmed) return "";
  const base = trimmed.split(" · ")[0]?.trim() ?? "";
  if (base.startsWith("MAIL #") && GROUP_HEADER_HELP[base]) {
    return `${trimmed} - ${GROUP_HEADER_HELP[base]}`;
  }
  return GROUP_HEADER_HELP[trimmed] ?? GROUP_HEADER_HELP[base] ?? trimmed;
}

export const CUSTOM_GROUP_PALETTE = [
  "#FDBA74",
  "#FCD34D",
  "#93C5FD",
  "#A5B4FC",
  "#6EE7B7",
  "#C4B5FD",
  "#F9A8D4",
  "#7DD3FC",
  "#FCA5A5",
  "#67E8F9",
] as const;

const FALLBACK_HEADER = "#94A3B8";

function hashGroupIndex(name: string): number {
  let hash = 0;
  for (let i = 0; i < name.length; i += 1) {
    hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
  }
  return hash % CUSTOM_GROUP_PALETTE.length;
}

/** Group titles may append " · do 25.02". Colour stays on the stable name. */
function paletteHex(group: string, customColors?: Record<string, string>): string {
  if (!group) return FALLBACK_HEADER;
  const custom = customColors?.[group];
  if (custom) return custom;
  const direct = GROUP_HEADER_BG[group];
  if (direct) return direct;
  const base = group.split(" · ")[0]?.trim() ?? "";
  if (base && customColors?.[base]) return customColors[base]!;
  if (base && GROUP_HEADER_BG[base]) return GROUP_HEADER_BG[base]!;
  return CUSTOM_GROUP_PALETTE[hashGroupIndex(base || group)] ?? FALLBACK_HEADER;
}

/** Blend hex toward white (0–1). Used for column-title row under the group band. */
export function lightenHex(hex: string, amount: number): string {
  const raw = hex.replace("#", "");
  if (!/^[0-9A-Fa-f]{6}$/.test(raw)) return hex;
  const mix = Math.min(1, Math.max(0, amount));
  const parts = [0, 2, 4].map((i) => {
    const channel = parseInt(raw.slice(i, i + 2), 16);
    return Math.round(channel + (255 - channel) * mix)
      .toString(16)
      .padStart(2, "0");
  });
  return `#${parts.join("").toUpperCase()}`;
}

export function sheetGroupSolidBg(group: string, customColors?: Record<string, string>): string {
  return paletteHex(group, customColors);
}

export function sheetGroupColumnSolidBg(group: string, customColors?: Record<string, string>): string {
  return lightenHex(sheetGroupSolidBg(group, customColors), 0.45);
}

/**
 * Theme-aware opaque fill — sticky panes must not use translucent Tailwind fills.
 * Dark mode keeps a solid pastel share so group bands stay distinguishable (not muddy).
 */
function themeMix(hex: string, lightShare: number, darkShare?: number): string {
  const dark = darkShare ?? Math.max(28, Math.round(lightShare * 0.75));
  return `light-dark(color-mix(in oklch, ${hex} ${lightShare}%, var(--background)), color-mix(in oklch, ${hex} ${dark}%, var(--background)))`;
}

/** Dark ink on light bands, near-white ink on coloured dark bands. */
export function sheetGroupHeaderInk(): string {
  return "light-dark(#0f172a, #fafafa)";
}

export function sheetGroupHeaderBg(group: string, customColors?: Record<string, string>): string {
  if (!group) return themeMix(FALLBACK_HEADER, 45, 42);
  return themeMix(paletteHex(group, customColors), 55, 50);
}

/** Softer tint for the column-name row under a coloured group band. */
export function sheetGroupColumnBg(group: string, customColors?: Record<string, string>): string {
  if (!group) return themeMix(FALLBACK_HEADER, 22, 30);
  return themeMix(paletteHex(group, customColors), 32, 38);
}
