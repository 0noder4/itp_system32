from django.db import migrations


LOGISTICS_UNLOADING_PL = (
    "W celu rozładunku samochodu możliwy jest krótki postój (5 min) przy Gmachu Głównym "
    "od strony ulicy Noakowskiego. W przypadku własnej zabudowy / wyposażenia dużych "
    "gabarytów istnieje możliwość wjazdu na Plac od strony ul. Noakowskiego. Wjazd na "
    "teren Politechniki Warszawskiej wymaga wcześniejszego zgłoszenia opiekunowi firmy "
    "lub opiekunowi FR (logistyka) oraz podania numeru rejestracyjnego pojazdu, który jest "
    "wpisywany do pisma dla ochrony PW. Bez wcześniejszego zgłoszenia wjazd samochodem "
    "na teren uczelni nie będzie możliwy."
)

LOGISTICS_UNLOADING_EN = (
    "For unloading your vehicle, a short stop (5 min) is possible at the Main Building "
    "from Noakowskiego Street. For own stand construction or oversized equipment, vehicle "
    "access to the Square is possible from Noakowskiego Street. Vehicle entry onto the "
    "Warsaw University of Technology campus requires prior notification to your company "
    "supervisor or FR coordinator (logistics) and providing the vehicle registration "
    "number in advance so it can be included in the official access letter for university "
    "security. Without prior registration, vehicle entry onto campus will not be possible."
)

LOGISTICS_PARKING_EN = (
    "We do not provide parking spaces. Paid parking lots are available near the Main "
    "Building of Warsaw University of Technology. Detailed information on locations and "
    "prices can be found in the answer to the question about parking prices."
)

MATERIALS_WALL_EN = (
    "Printed materials cannot be stuck to construction walls, as this damages the wall. "
    "In case of wall damage resulting from sticking promotional materials on it, the "
    "company will incur an additional cost."
)


def update_faq_items(apps, schema_editor):
    FAQItem = apps.get_model("companies", "FAQItem")

    for item in FAQItem.objects.filter(category="logistics"):
        changed = []
        answer_pl = item.answer_pl or ""
        answer_en = item.answer_en or ""

        if "od strony ul. Noakowskiego" in answer_pl or "Noakowskiego Street" in answer_en:
            if "numeru rejestracyjnego" not in answer_pl:
                item.answer_pl = LOGISTICS_UNLOADING_PL
                changed.append("answer_pl")
            if "registration number" not in answer_en:
                item.answer_en = LOGISTICS_UNLOADING_EN
                changed.append("answer_en")

        if answer_en.startswith("We do not provide parking spaces.") and "parking prices" not in answer_en:
            item.answer_en = LOGISTICS_PARKING_EN
            changed.append("answer_en")

        if changed:
            item.save(update_fields=changed)

    for item in FAQItem.objects.filter(category="materials"):
        answer_en = item.answer_en or ""
        if "cannot be glued to construction walls" in answer_en:
            item.answer_en = MATERIALS_WALL_EN
            item.save(update_fields=["answer_en"])

    for item in FAQItem.objects.filter(category="workshops"):
        answer_pl = item.answer_pl or ""
        if "nazwę i tematykę warsztatu" in answer_pl:
            item.answer_pl = answer_pl.replace(
                " — prosimy podać nazwę i tematykę warsztatu",
                " - prosimy podać tytuł i opis warsztatu",
            ).replace("nazwę i tematykę warsztatu", "tytuł i opis warsztatu")
            item.save(update_fields=["answer_pl"])

    for item in FAQItem.objects.filter(category="support"):
        answer_en = item.answer_en or ""
        updated_en = answer_en
        if "free hot lunches" in updated_en:
            updated_en = updated_en.replace("free hot lunches", "free lunches")
        if "12:00–15:00" in updated_en:
            updated_en = updated_en.replace("12:00–15:00", "12:00 PM - 3:00 PM")
        if "12:00-15:00" in updated_en:
            updated_en = updated_en.replace("12:00-15:00", "12:00 PM - 3:00 PM")
        if updated_en != answer_en:
            item.answer_en = updated_en
            item.save(update_fields=["answer_en"])


class Migration(migrations.Migration):

    dependencies = [
        ("companies", "0040_company_media_upload_naming"),
    ]

    operations = [
        migrations.RunPython(update_faq_items, migrations.RunPython.noop),
    ]
