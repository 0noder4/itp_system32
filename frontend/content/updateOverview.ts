/**
 * Przegląd aktualizacji dla panelu staff.
 * Aktualizuj przy commicie batcha na main (reguła: update-overview-przed-deployem),
 * nie dopiero przy tar — wpis ma wejść w ten sam commit co zmiany.
 * Najnowszy wpis pierwszy; trzymaj ok. 10 ostatnich.
 */

export type UpdateOverviewEntry = {
  releaseDate: string; // ISO YYYY-MM-DD
  highlights: readonly string[];
  worthChecking: readonly string[];
};

export const updateOverviews: readonly UpdateOverviewEntry[] = [
  {
    releaseDate: "2026-12-24",
    highlights: [
      "Powiadomienia dla firm: administrator może wysyłać ogłoszenia (PL/EN) z przyciskami CTA, blokadą czasową przy pierwszym wyświetleniu, opcjonalną wysyłką e-mail, kolejką automatyczną dla nowo zarejestrowanych firm oraz późniejszym rozszerzaniem grona odbiorców. Wystawcy widzą nowe komunikaty po zalogowaniu oraz w dzwonku powiadomień.",
      "Powiadomienia systemowe i podgląd dla staff: akceptacja lub odrzucenie etapu, przypisanie stoiska, przypomnienia i publikacja wizytówki na stronie targów trafiają automatycznie do dzwonka firmy. FR i Opiekun widzą wysłane ogłoszenia dotyczące swoich firm w trybie tylko do odczytu.",
      "Rabat za wczesne zgłoszenie (early bird) i planowane dni: dodano obsługę rabatu procentowego na pakiet lub stoisko (bez wyposażenia i dodatków, z darmową ofertą JobWall dla Wystawcy) oraz wybór planowanych dni udziału (Dzień 1 / Dzień 2 / Oba dni) w zaproszeniach, tabeli firm, arkuszu FR Rozliczenia, podsumowaniu kosztów wystawcy i PDF zamówienia.",
      "Przypisanie stoiska i eksport na stronę: dodano okno potwierdzenia przy zapisie stoiska z wyborem, czy wysłać powiadomienie do firmy (wyłączone przy braku zmian). Uproszczono dialog eksportu na stronę do bezpośredniej publikacji z opcjonalnym powiadomieniem w systemie i e-mailem oraz ostrzeżeniem przy błędach wysyłki maila.",
      "Usprawnienia panelu i maili: ujednolicono stopki wiadomości e-mail (wskazują bezpośrednio opiekuna firmy), dodano nieprzeczytany Przegląd aktualizacji w dzwonku staff, poprawiono szerokości nagłówków arkuszy z zawijaniem na dwie linie oraz niezawodność pobierania mapy stoisk jako PNG.",
    ],
    worthChecking: [
      "Dzwonek staff -> sprawdź zakładki powiadomień (oraz u admina przyciski Nowe dla firm i Kolejka automatyczna) i pozycję Przegląd aktualizacji.",
      "Panel FR -> Zaproś firmę -> sprawdź domyślny checkbox rabatu early bird oraz wybór planowanych dni z datami edycji.",
      "Panel FR -> Szczegóły firmy -> Edytuj stoisko -> zapisz bez zmian i sprawdź okno potwierdzenia (checkbox powiadomienia zablokowany przy braku zmian).",
      "Arkusze -> FR -> Rozliczenia -> sprawdź kolumny Planowany rozmiar, Planowane dni, Rabat oraz odświeżanie sum po edycji.",
      "Panel FR -> Eksportuj na stronę -> sprawdź w oknie potwierdzenia wyłącznie dwa przełączniki (powiadomienie w systemie oraz e-mail).",
      "Panel firmy -> Dzwonek powiadomień oraz Mapa -> sprawdź odbiór powiadomień i pobieranie mapy jako PNG.",
      "Po zalogowaniu -> przegląd aktualizacji -> data 24.12.2026.",
    ],
  },
  {
    releaseDate: "2026-12-02",
    highlights: [
      "Przygotowanie do udostępnienia firmom: system został całościowo uporządkowany i dopracowany pod kątem startu rejestracji oraz codziennej pracy wystawców i zespołu.",
      "FAQ dla wystawców: dopisano informację o konieczności wcześniejszego zgłoszenia wjazdu na teren PW (z numerem rejestracyjnym pojazdu do pisma dla ochrony), a także ujednolicono treści pomiędzy wersją polską i angielską.",
      "Arkusze (LG -> Wykładziny): dodano kolumnę „Status firmy” (Główny Partner / Partner / Wystawca), aby od razu było widać, komu przysługuje wybór wykładziny.",
      "Arkusze (Opiekun -> Obiady Beściaków): doprecyzowano nagłówki kolumn na „Bon wydany dzień 1” i „Bon wydany dzień 2” oraz wyłączono zbędne zamrożenie pierwszej kolumny.",
      "Etap 1 i PDF zamówienia: uproszczono okno akceptacji regulaminu przed zapisem formularza oraz poprawiono odstępy i układ nagłówka w podsumowaniu PDF.",
      "Formularze (Etap 4): dodano obsługę emoji i znaków specjalnych (utf8mb4) oraz walidację formatu i rozmiaru logo katalogowego (PNG, JPG, WEBP lub SVG do 10 MB, bez plików .tif), dzięki czemu zapis etapu nie kończy się już błędem serwera ani problemem przy ponownym zapisie wersji roboczej.",
      "Czytelniejsze komunikaty błędów: w formularzach wystawcy, pobieraniu PDF oraz logowaniu i rejestracji użytkownicy widzą teraz krótkie, zrozumiałe komunikaty w języku interfejsu (PL/EN) lub numer błędu zamiast długich technicznych opisów.",
      "Etap 3 (Warsztaty) w szczegółach firmy: ukryto i zablokowano możliwość akceptacji lub odrzucenia etapu 3 dla zwykłych wystawców, którym warsztaty nie przysługują.",
      "Zaproszenia firm: dodano trwałe usuwanie anulowanych zaproszeń dla staff (z oknem potwierdzenia oraz ostrzeżeniem dla logistyki przy statusie „Firma rezygnuje”), bez dodawania nowych akcji dla zaproszeń niezrealizowanych.",
      "Status zaproszenia i czytelność: zmieniono etykietę „Zaproszenie nie zaakceptowane” na „Zaproszenie nie zrealizowane” oraz poprawiono kontrast żółto-bursztynowych oznaczeń w trybie jasnym i ciemnym.",
    ],
    worthChecking: [
      "Panel firmy / Panel staff -> FAQ -> sprawdź wpis o rozładunku i wjeździe na teren PW (PL i EN) oraz spójność odpowiedzi w obu językach.",
      "Arkusze -> LG -> Wykładziny -> sprawdź kolumnę „Status firmy” przed wyborem wykładziny.",
      "Arkusze -> Opiekun -> Obiady Beściaków -> sprawdź etykiety „Bon wydany dzień 1 / 2” i brak zablokowanej lewej kolumny.",
      "Panel firmy -> Etap 1 -> kliknij zapisz/prześlij i sprawdź odświeżone okno akceptacji regulaminu oraz pobierz PDF podsumowania zamówienia.",
      "Panel firmy -> Etap 4 -> zapisz opis z emoji i sprawdź walidację logo katalogowego (PNG/JPG/WEBP/SVG do 10 MB, podpowiedź formatu pod polem).",
      "Panel FR -> Szczegóły firmy (zwykły wystawca) -> rozwiń Etap 3 (Warsztaty) -> brak przycisków Zaakceptuj / Odrzuć.",
      "Panel FR -> Lista firm -> sprawdź czytelność etykiety „Zaproszenie nie zrealizowane” w trybie jasnym i ciemnym; otwórz anulowane zaproszenie i sprawdź przycisk „Usuń zaproszenie” (wraz z ostrzeżeniem logistycznym przy statusie „Firma rezygnuje”).",
      "Po zalogowaniu -> przegląd aktualizacji -> data 02.12.2026.",
    ],
  },
  {
    releaseDate: "2026-12-01",
    highlights: [
      "Logo ITP w trybie ciemnym: białe logo bezpośrednio na ciemnym tle (bez białego prostokąta) w pasku górnym i na stronach logowania, a także nieco wyższy pasek nawigacji zapewniający właściwe pole ochronne logotypu w obu motywach.",
      "Mapa stoisk: poprawiona nazwa hali z „Wielkiej Auli” na „Dużą Aulę Gmachu Głównego” w panelu staff i wystawcy (również w wersji angielskiej: Main Hall).",
      "Arkusze: podpowiedzi po najechaniu na nagłówki grup kolumn (opisy sekcji i Maili #1-#5) oraz zmiana nazwy sekcji „FINAŁ NZS” na „FINAŁ BIURO NZS”.",
      "Okna eksportu i dialogi: stały nagłówek i stopka z przyciskami oraz przewijana treść w oknach eksportu (Panel FR i Arkusze), dzięki czemu formularze nie ucinają się na mniejszych ekranach.",
      "Backupy i Google Drive: automatyczna synchronizacja 3 razy dziennie (02:00, 12:00, 18:00), arkusze XLSX z 14-dniową historią, 10 wariantów mapek PNG oraz uporządkowany katalog mediów firm z krótszymi nazwami plików.",
      "Harmonogram montażu (Opiekun -> Poniedziałek / Wtorek / Środa): usunięto limit 5 firm w slocie, dodano niezależne przewijanie każdej kolumny z jednym przyciskiem „+ przypisz” oraz przeciąganie firm myszką między kolumnami, w ramach kolumny (z zapisem kolejności) i z powrotem do panelu „Do ustawienia”.",
      "Panel FR i pasek górny: podpowiedzi przycisków (dzwonek powiadomień, Wyślij przypomnienia, Eksportuj na stronę, Eksportuj, Zaproś) pojawiają się z lekkim opóźnieniem (0,5 s) po najechaniu kursorem, a w tabeli firm usunięto rozpraszającą chmurkę „Zobacz szczegóły”.",
      "Rejestrowanie ostatniego logowania: logowania przez aplikację (JWT) zapisują datę ostatniego logowania konta, a w szczegółach firmy (karta „Informacje o wystawcy”) oraz na liście użytkowników w panelu admina widoczna jest data i godzina ostatniego logowania firmy.",
    ],
    worthChecking: [
      "Pasek górny (jasny i ciemny motyw) oraz ekran logowania -> sprawdź białe logo ITP bez białej ramki i odstępy wokół logotypu.",
      "Panel staff i Panel firmy -> Mapa -> sprawdź opis „Plan Dużej Auli Gmachu Głównego” (oraz w EN „Main Hall (Duża Aula)”).",
      "Arkusze -> najedź kursorem na nagłówki grup (np. MAIL #1-#5, FINAŁ BIURO NZS) -> sprawdź podpowiedzi.",
      "Arkusze -> Opiekun -> Poniedziałek / Wtorek / Środa -> przeciągnij firmę z „Do ustawienia” do kolumny, zmień kolejność w kolumnie, przenieś między kolumnami i cofnij z powrotem; sprawdź przycisk „+ przypisz” u dołu kolumny.",
      "Panel FR -> Eksportuj oraz Arkusze -> Eksport -> sprawdź przewijanie treści i widoczny pasek z przyciskiem na dole okna.",
      "Panel FR -> najedź na przyciski akcji i dzwonek w pasku górnym (podpowiedź po chwili) oraz na wiersz firmy (brak chmurki „Zobacz szczegóły”).",
      "Panel FR -> Szczegóły firmy -> karta „Informacje o wystawcy” -> sprawdź pole „Ostatnie logowanie” obok daty wejścia do systemu (uzupełnia się przy kolejnych logowaniach firmy).",
      "Po zalogowaniu -> przegląd aktualizacji -> data 01.12.2026.",
    ],
  },
  {
    releaseDate: "2026-11-23",
    highlights: [
      "Zaproszenia członków zespołu FR, LG i TR bezpośrednio z panelu FR (dla admina) oraz skrócone wpisywanie adresu Best — wystarczy sama nazwa przed @.",
      "Nowe zbiorcze okno „Eksportuj” w Panelu FR (XLSX, CSV oraz paczka ZIP z plikami mediowymi i opcjonalnymi PDF-ami zamówienia, z wyborem sekcji i zakresu firm) oraz pobieranie mediów jako jedno archiwum ZIP w Arkuszach.",
      "Rozróżnienie statusu „Szkic w Strapi” od pełnej publikacji na stronie (w dialogu eksportu na stronę, przy usuwaniu szkicu oraz w arkuszu FR → Katalog i Jobwall) i zaktualizowane treści FAQ dla 33. ITP.",
      "Zaproszenie Wystawcy z opcjonalnym planowanym rozmiarem stoiska (4/6/8 m²) i liczbą dni (1/2), dzięki czemu firma od razu widzi cenę pakietu w Etapie 1 przed przypisaniem numeru na mapie.",
      "Rozliczenia (FR → Rozliczenia): nowe edytowalne kolumny „Dodatkowe koszty (netto)” i „Opis dodatkowych kosztów” (np. kary lub wycena 12 m²), wliczane do Sumy netto, widoczne w formularzu firmy i w PDF zamówienia.",
      "Poprawki formularzy i mapy: usuwanie stoiska dla pojedynczego dnia i odznaczanie kliknięciem na mapie, nieobowiązkowy plik logotypu na fryz w Etapie 2 oraz usunięcie godzin przyjazdu z Etapu 5 (w LG → Przyjazdy jest teraz kolumna „Przyjazd od 6:30”).",
      "Arkusze i backup: dni montażu przesunięte na poniedziałek–środę (bez czwartku), listy rozwijane dla dnia i godziny odbioru zabudowy (14–18), dopasowanie szerokości kolumn do nagłówków oraz spłaszczona mapa hali 2D i lista stoisk w nocnym backupie Excela.",
    ],
    worthChecking: [
      "Panel FR → Zaproś → zakładki FR / LG / TR (konto admina) i Opiekun → wpisz samą nazwę przed @; przy zaproszeniu Wystawcy sprawdź opcjonalny wybór rozmiaru stoiska i liczby dni.",
      "Panel FR → Eksportuj → wybierz XLSX / CSV / Pliki mediowe ZIP (w tym PDF-y zamówienia), zakres firm i sekcje danych; w Arkuszach sprawdź Eksport → Pliki mediowe (ZIP).",
      "Panel FR → Edytuj stoisko firmy → odznacz wybrane (niebieskie) stoisko kliknięciem albo wyczyść jeden dzień i zapisz.",
      "Arkusze → FR → Rozliczenia → wpisz „Dodatkowe koszty (netto)” i opis → sprawdź aktualizację Sumy netto, podsumowania kosztów u wystawcy oraz PDF zamówienia.",
      "Arkusze → Opiekun / LG → Przyjazdy → sprawdź zakładki montażu (poniedziałek–środa), listy rozwijane „Kiedy odbiór” / „Godzina odbioru” (14–18), kolumnę „Przyjazd od 6:30” oraz przycisk dopasowania szerokości w Ustawieniach.",
      "Panel firmy → Etap 2 (zabudowa organizatora bez pliku logo) oraz Etap 5 (brak sekcji godzin przyjazdu); sprawdź też Eksport na stronę z odznaczoną publikacją („Szkic w Strapi”).",
      "Po zalogowaniu → przegląd aktualizacji → data 23.11.2026.",
    ],
  },
  {
    releaseDate: "2026-11-22",
    highlights: [
      "Cennik w ustawieniach systemu (stoiska 4–12 m², pakiety Partner / Partner Główny, pakiety JobWall +2/+3 i limity obiadów) oraz podsumowanie kosztów netto w formularzach wystawcy i w arkuszu FR.",
      "Nowy, zwięzły PDF podsumowania zamówienia z rozliczeniem kosztów netto, krótszą nazwą pliku, poprawnym tytułem dokumentu oraz przyciskiem pobierania w szczegółach firmy dla FR.",
      "Zarządzanie pytaniami FAQ w panelu staff (dla roli FR): dodawanie, edycja PL/EN, kolejność, ukrywanie i kategorie — z dynamiczną listą FAQ u wystawcy.",
      "Filtry na liście firm: wielokrotny wybór statusów, opiekunów FR i etapów, nowy filtr Opiekuna firmy, oznaczenie języka EN przy firmie oraz podpowiedź o komentarzu po angielsku przy ocenie etapu.",
      "Mapa stoisk: pobieranie mapy do pliku PNG (z legendą aktywnego widoku) u wystawcy i staff oraz nowy widok „Czysty układ (bez firm)”.",
      "Arkusze: dodawanie i usuwanie osób bez konta (gości) na zakładce Obiady Beściaków oraz podgląd propozycji i wersji roboczych w historii komórki.",
      "Poprawione pobieranie archiwum .zip w „Eksportuj Pliki Mediowe” (bez podkreślnika na końcu rozszerzenia) oraz spójny polski panel Django Admin z odchudzonymi opisami.",
    ],
    worthChecking: [
      "Panel staff → FAQ w menu bocznym → dodaj / edytuj pytanie PL i EN → sprawdź widok FAQ w panelu wystawcy.",
      "Panel FR → Edytuj filtry → zaznacz kilka statusów oraz filtr Opiekun firmy → sprawdź badge EN przy firmie anglojęzycznej i pobierz PDF podsumowania zamówienia z karty firmy.",
      "Panel staff → Mapa → Widoki → „Czysty układ (bez firm)” oraz przycisk Pobierz PNG (także w panelu wystawcy → Mapa).",
      "Arkusze → Opiekun → Obiady Beściaków → Dodaj osobę (bez konta) → edytuj komórki i usuń wiersz; w arkuszu FR sprawdź kolumnę kosztu pakietu.",
      "Panel FR → Eksportuj Pliki Mediowe → sprawdź, że pobrany plik ma rozszerzenie .zip i otwiera się bezpośrednio.",
      "Django Admin (/admin/) → Ustawienia systemu → sprawdź spójne polskie nazewnictwo i cennik.",
      "Po zalogowaniu → przegląd aktualizacji → daty 22.11.2026 oraz 21.11.2026.",
    ],
  },
  {
    releaseDate: "2026-11-21",
    highlights: [
      "Arkusze: własne kolumny (tekst, długi opis, pliki mediowe z wieloma załącznikami) oraz własne kategorie kolumn z wyborem koloru.",
      "Ustawienia arkusza: przenoszenie kolumn między kategoriami (przeciągnij i upuść), ukrywanie własnych kolumn dla wszystkich oraz przycisk Cofnij zmiany układu.",
      "Etap 2 i arkusze: rozdzielenie wymiarów własnej zabudowy od listy przywożonego sprzętu i elementów zabudowy.",
      "Backupy i bezpieczeństwo danych: nocny ratunkowy eksport arkuszy do plików XLSX, kopia zapasowa mediafiles oraz alerty e-mail przy awarii backupu.",
    ],
    worthChecking: [
      "Arkusze → Ustawienia → Dodaj kategorię i własną kolumnę (np. Pliki mediowe) → wgraj załączniki dwuklikiem w komórce.",
      "Arkusze → Ustawienia → przeciągnij kolumnę do innej kategorii → użyj Cofnij lub Zapisz układ.",
      "Panel firmy → Etap 2 (własna zabudowa) → osobne pole wymiarów i przywożonego sprzętu; sprawdź oba pola w arkuszu LG / Opiekun.",
      "Po zalogowaniu → przegląd aktualizacji → przełącz datę na 21.11.2026.",
    ],
  },
  {
    releaseDate: "2026-11-18",
    highlights: [
      "Arkusze: komentarze w komórkach z @oznaczeniem osób — dzwonek powiadomień w nagłówku staff.",
      "Propozycje zmian: zaproponuj wersję roboczą w komentarzu; FR/LG zapisuje ją do bazy albo odrzuca (status w toku / zaakceptowane / niezaakceptowane).",
      "Wersje robocze w siatce: widać, że komórka ma draft; można przywrócić wartość z formularza firmy.",
      "Edycja bogatszych pól z arkusza: listy (delegaci, PDI…), pliki grafik oraz złożone dane (np. imię i telefon) w osobnym oknie.",
      "Ustawienia arkusza: kolejność kolumn per zakładka oraz synchronizacja układu z domyślnym.",
      "Montaż: komentarze i propozycje slotu przyjazdu z harmonogramu trafiają do tej samej komórki co na Głównym.",
    ],
    worthChecking: [
      "Arkusze → Główny → róg komórki / komentarze → napisz z @osobą → sprawdź dzwonek w nagłówku.",
      "Arkusze → zaproponuj wersję roboczą → FR/LG: status → Zapisz do bazy / odrzuć; odśwież siatkę.",
      "Arkusze → komórka z draftem → przywróć / zapisz; otwórz edycję listy albo pliku graficznego.",
      "Arkusze → Ustawienia → zmień kolejność kolumn → synchronizuj układ.",
      "Arkusze → Opiekun → Montaż → komentarz przy firmie w slocie → propozycja godziny → zapis na Głównym.",
      "Po zalogowaniu → przegląd aktualizacji → data 18.11.2026.",
    ],
  },
  {
    releaseDate: "2026-11-15",
    highlights: [
      "Arkusze Opiekuna: zakładki montażu (harmonogram slotów z kolorami i przypisywaniem firm), Welcome packi, Obiady Beściaków, tony statusu zabudowy oraz stopki SUMA / DZIEŃ 1 / DZIEŃ 2.",
      "W arkuszu: podgląd pełnej treści komórki, zawijanie tekstu, ustawienia ukrytych kolumn wg grup i synchronizacja układu z domyślnym.",
      "Wykładzina obowiązkowa: partnerzy wybierają typ i kolor; pozostali wystawcy dostają automatycznie RIPS EXPO 892 szary (bez rezygnacji).",
      "Mapa: przy wyłączonej synchronizacji dni edycja dotyczy tylko aktywnego dnia — nie kopiuje już zmian na drugi dzień.",
      "Zaproszenie firmy: limit 100 znaków nazwy oraz podpowiedź, że ta nazwa staje się loginem w mailu powitalnym.",
      "Podgląd etapu 5: informacja, że listę PDI / gali zbiera Opiekun w Mailu #2 w arkuszu (nie firma w formularzu).",
    ],
    worthChecking: [
      "Arkusze → Opiekun → Montaż (dzień) → kliknij pusty slot → przypisz firmę → sprawdź kolor i etykietę; usuń przypisanie.",
      "Arkusze → Opiekun → Główny / Welcome / Obiady Beściaków → stopki sum i tonów; ustawienia → ukryj grupę → synchronizuj układ.",
      "Panel firmy (wystawca) → Etap 2 → wykładzina bez wyboru (892); partner → wybór koloru bez opcji rezygnacji.",
      "Mapa → wyłącz sync dni → przesuń stoiska tylko w dniu 1 → dzień 2 bez zmian.",
      "Zaproszenia → nazwa firmy > 100 znaków / hint o loginie.",
      "Staff → firma → Etap 5 → żółty box PDI / gala.",
      "Po zalogowaniu → przegląd aktualizacji → data 15.11.2026.",
    ],
  },
  {
    releaseDate: "2026-11-11",
    highlights: [
      "Nowe Arkusze w menu staff: siatka firm jak w Excelu (edycja komórek, cofnij/ponów, kolory wypełnienia, zamrożone kolumny, ukrywanie kolumn).",
      "Arkusze zależą od roli: FR, LG, TR i Opiekun widzą swoje zakładki; Opiekun tylko swoje firmy.",
      "Eksport z arkusza: CSV / XLSX (z kolorami i pinami) oraz pliki mediów; zaznaczenie, jedna zakładka albo kilka naraz.",
      "Konta staff mają role (FR / LG / TR / Opiekun). Zaproszenie nowego staff może od razu ustawić role.",
      "Firma może mieć opiekuna (osoba ze stowarzyszenia) — widać go i da się ustawić w arkuszu.",
      "Mapa: widoki kolorów (rozmiary stoisk, partnerzy, moje firmy) pod przyciskiem Widoki.",
      "Menu staff dopasowuje się do roli — sam TR nie widzi mapy ani Panelu FR.",
    ],
    worthChecking: [
      "Zaloguj FR → Arkusze → LG Główny → edytuj komórkę → odśwież (zapis) → Cofnij.",
      "Arkusze → zaznacz komórki → kolor wypełnienia → Eksport → XLSX z pinami jak na siatce.",
      "Konto Opiekun / TR → tylko dostępne pozycje menu i właściwy arkusz.",
      "Zaproszenie staff z rolami → rejestracja → role w profilu.",
      "Mapa → Widoki → rozmiary / partnerzy / moje firmy → kolory na hali.",
      "Po zalogowaniu → przegląd aktualizacji → data 11.11.2026.",
    ],
  },
  {
    releaseDate: "2026-11-08",
    highlights: [
      "Filtry listy firm są teraz w osobnym oknie pod przyciskiem „Edytuj filtry” — lista firm ma więcej miejsca. Przycisk pokazuje, ile filtrów jest włączonych.",
      "Nowy filtr „Status etapu”: np. pokaż firmy z etapem „Wymaga poprawy” albo „Oczekuje na akceptację” — w dowolnym etapie albo w wybranym.",
      "W podglądzie eksportu na stronę statusy firm mają kolory (Gotowa — zielony, Pominięta — czerwony, Bez zmian — szary).",
      "W podglądzie eksportu jest sekcja „Potrzebujesz pomocy?”: przy błędzie w treści albo złym formacie (np. link oferty) FR prosi firmę o poprawkę w formularzu; do IT tylko gdy formularz tego nie naprawi.",
      "Przy wysyłce na stronę: przełącznik „Opublikuj firmę i oferty od razu” oraz „Opublikuj też mapę hali” (oba domyślnie włączone) — karta, oferty i mapa od razu w katalogu publicznym.",
      "Z listy firm można „Usunąć ze strony” wcześniej wysłane firmy i ich oferty (znikają z katalogu publicznego).",
    ],
    worthChecking: [
      "Panel FR → Edytuj filtry → Status etapu → „Wymaga poprawy” → sprawdź, czy lista pokazuje właściwe firmy; zmień zakres na konkretny etap.",
      "Panel FR → Edytuj filtry → Wyczyść filtry → licznik na przycisku znika.",
      "Panel FR → zaznacz kilka firm → Eksportuj na stronę → kolory statusów → rozwiń „Potrzebujesz pomocy?”.",
      "Panel staff → Eksportuj na stronę → Dalej → oba przełączniki publikacji zaznaczone → Wyślij → karta, oferty i mapa widoczne w katalogu na stronie.",
      "Panel staff → zaznacz firmę już wysłaną → Usuń ze strony → potwierdź → sprawdź, że zniknęła z katalogu publicznego.",
    ],
  },
];

export const latestUpdateOverview = updateOverviews[0];
