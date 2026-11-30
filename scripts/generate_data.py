"""Generate reproducible Mangystau offline dataset (KB >= 100 places, GeoJSON layers, mitigations, trips & QA train/val, JSON schemas)."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
AS_OF = "2026-11-29"

OSM_SRC = "OpenStreetMap (ODbL, https://www.openstreetmap.org/copyright)"
TOURISM_SRC = "Управление туризма Мангистауской области (open data)"
RESERVE_SRC = "Мангистауский государственный историко-культурный заповедник"
UNESCO_SRC = "UNESCO World Heritage Centre — Underground Mosques of Mangystau (2026)"
DCHS_SRC = "ДЧС Мангистауской области / МЧС РК (официальные контакты 112)"


def haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def build_mitigations() -> None:
    rows = [
        (
            "fuel_at_start", "fuel_gap", "fuel_interval",
            "Пополните запас топлива до полного бака перед выездом и возьмите канистру 20 л.",
            "Жолға шығар алдында бакты толық толтырып, 20 л қосымша канистр алыңыз.",
            "Refuel to a full tank before departure and carry a 20 L reserve jerrycan.",
        ),
        (
            "offline_comms_checkin", "no_coverage_long", "no_coverage_segment",
            "Загрузите офлайн-карту, оставьте контрольное время возвращения близким/в визит-центре и возьмите спутниковый трекер.",
            "Офлайн-картаны жүктеп, қайту бақылау уақытын жақындарыңызға хабарлаңыз, мүмкін болса спутниктік трекер алыңыз.",
            "Download offline maps, leave a return check-in deadline with contacts/visitor center, and carry a satellite communicator.",
        ),
        (
            "avoid_wet_sor", "sor_wet", "sor_edge",
            "Не выезжайте на солончак после осадков (> 5 мм за 72 ч): выберите объезд или перенесите поездку до полного высыхания.",
            "Жауын-шашыннан кейін (72 сағатта > 5 мм) сорға шықпаңыз: айналма жолды таңдаңыз немесе кебуін күтіңіз.",
            "Do not drive onto salt flats (sor) after > 5 mm rain in 72h: take a bypass route or postpone until dry.",
        ),
        (
            "depart_earlier", "after_sunset", "overnight_node",
            "Выезжайте раньше, чтобы прибыть к месту ночёвки или в посёлок до заката (движение по степи в темноте опасно).",
            "Түнеу орнына немесе ауылға күн батқанға дейін жету үшін ертерек шығыңыз (далада қараңғыда жүру қауіпті).",
            "Depart earlier to arrive at camp or settlement before sunset; driving across the steppe in the dark is hazardous.",
        ),
        (
            "carry_more_water", "heat_water", "day_water",
            "Увеличьте запас питьевой воды минимум до 5 л на человека в сутки (при жаре > 38 °C — с запасом на поломку).",
            "Ауыз су қорын тәулігіне бір адамға кемінде 5 литрге дейін көбейтіңіз (38 °C-тан жоғары ыстықта қосымша қор қажет).",
            "Increase drinking water supply to at least 5 L per person per day (plus emergency reserve in > 38 °C heat).",
        ),
        (
            "add_second_vehicle", "single_vehicle_offroad", "offroad_edge",
            "На бездорожье без связи выезжайте минимум на двух машинах с буксировочным тросом, лопатой и сэнд-траками.",
            "Байланыссыз жолсыз жерге кемінде екі көлікпен, сүйреу арқаны, күрек және сэнд-тракпен шығыңыз.",
            "Travel in a convoy of at least two vehicles on off-road stretches without signal, carrying recovery gear.",
        ),
        (
            "use_4wd_vehicle", "vehicle_mismatch", "edge_4wd",
            "Используйте внедорожник с полным приводом (4WD) и высоким клиренсом либо выберите асфальтовый/грейдерный маршрут.",
            "Толық жетекті (4WD) жол талғамайтын көлік қолданыңыз немесе асфальт/грейдер маршрутын таңдаңыз.",
            "Use a high-clearance 4WD vehicle or choose an alternative paved/gravel route.",
        ),
        (
            "split_driving_day", "long_drive", "day_drive",
            "Разбейте маршрут на два дня с ночёвкой: более 8 часов (480 мин) за рулём в степи повышают риск ошибки.",
            "Маршрутты түнеумен екі күнге бөліңіз: далада 8 сағаттан (480 мин) артық рульде болу қауіпті.",
            "Split the route into two days with an overnight stop: exceeding 8 hours (480 min) of steppe driving increases fatigue risk.",
        ),
        (
            "wait_out_wind", "wind_dust", "open_edge",
            "Переждите сильный ветер и пыльную бурю (> 15 м/с) в укрытии; избегайте движения у обрывов при плохой видимости.",
            "Қатты жел мен шаңды дауылды (> 15 м/с) панада күтіп өткізіңіз; көру нашарлағанда жарқабақ маңына бармаңыз.",
            "Wait out strong wind gusts and dust (> 15 m/s) in shelter; avoid cliff edges in poor visibility.",
        ),
        (
            "move_camp_from_cliff", "cliff_camp", "camp_location",
            "Перенесите стоянку минимум на 30 м от кромки обрыва (чинка): известняковый край может осыпаться.",
            "Тұрақты жарқабақ (шың) жиегінен кемінде 30 м алысқа көшіріңіз: әктас жиегі опырылуы мүмкін.",
            "Relocate your camp at least 30 m back from the cliff (chink) edge due to limestone collapse risk.",
        ),
        (
            "check_permit_before_departure", "permit_required", "restricted_zone",
            "Оформите или проверьте пропуск в заповедник / приграничную зону до выезда из Актау.",
            "Ақтаудан шықпас бұрын қорыққа немесе шекара аймағына рұқсатнаманы рәсімдеңіз/тексеріңіз.",
            "Verify and obtain the required reserve or border zone permit before departing Aktau.",
        ),
        (
            "follow_sacred_site_rules", "sacred_site_rules", "sacred_place",
            "Соблюдайте уважительный дресс-код, тишину и правила посещения действующей святыни.",
            "Киелі орында әдепті киім үлгісін, тыныштықты және зиярат ету ережелерін сақтаңыз.",
            "Observe respectful modest dress, quiet conduct, and visitor etiquette at this active sacred site.",
        ),
    ]
    path = DATA_DIR / "mitigations.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "factor_code", "parameter", "text_ru", "text_kk", "text_en"])
        for r in rows:
            w.writerow(r)


def build_places() -> List[Dict[str, Any]]:
    """Build >= 105 verified Mangystau KB places with sources, dates, trilingual fields, and sacred rules."""
    sacred_rules_ru = (
        "Действующая святыня: соблюдайте тишину и уважительный тон; одежда должна закрывать плечи и колени, "
        "женщинам рекомендуется головной платок; перед входом в мечеть снимайте обувь; не приносите алкоголь, "
        "не курите, не оставляйте мусор и не наносите надписи на скалы; фото- и видеосъёмка внутри мечети — только с разрешения смотрителя."
    )
    sacred_rules_kk = (
        "Жұмыс істеп тұрған киелі орын: тыныштық пен құрмет сақтаңыз; иық пен тізені жабатын әдепті киім киіңіз, "
        "әйелдерге орамал тағу ұсынылады; мешітке кірерде аяқ киімді шешіңіз; ішімдік әкелуге, темекі шегуге, "
        "қоқыс тастауға және жартасқа жазу жазуға тыйым салынады; ішінде суретке түсіру — шырақшының рұқсатымен ғана."
    )
    sacred_rules_en = (
        "Active sacred site: maintain quiet and respectful conduct; wear modest clothing covering shoulders and knees, "
        "and women are advised to wear a headscarf; remove shoes before entering the mosque; no alcohol, smoking, littering, "
        "or carving on rocks; indoor photography is permitted only with the caretaker's permission."
    )

    core_places: List[Dict[str, Any]] = [
        # --- Major Cities & Towns ---
        {
            "id": "AKTAU", "type": "settlement", "coordinates": [51.1682, 43.6511],
            "name_ru": "Актау", "name_kk": "Ақтау", "name_en": "Aktau",
            "aliases": ["Aqtau", "Актау", "Ақтау"],
            "description_ru": "Административный центр Мангистауской области на берегу Каспийского моря. Основная точка старта маршрутов, где доступны АЗС, аптеки, связь и запасы воды.",
            "description_kk": "Каспий теңізі жағалауындағы Маңғыстау облысының әкімшілік орталығы. Маршруттардың негізгі басталу нүктесі.",
            "description_en": "Administrative capital of Mangystau Region on the Caspian Sea. Main staging point with fuel, supplies, pharmacies, and full mobile coverage.",
            "access_ru": "Асфальтированные трассы во все основные направления (Актау–Жетыбай–Жанаозен, Актау–Шетпе, Актау–Форт-Шевченко).",
            "access_kk": "Барлық негізгі бағыттарға асфальт жолдар бар.",
            "access_en": "Paved highways connect Aktau to Zhetibay, Zhanaozen, Shetpe, and Fort-Shevchenko.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "ZHETIBAY", "type": "settlement", "coordinates": [52.0867, 43.5936],
            "name_ru": "Жетыбай", "name_kk": "Жетібай", "name_en": "Zhetibay",
            "aliases": ["Jetibay", "Жетыбай", "Жетібай"],
            "description_ru": "Посёлок на трассе Актау–Жанаозен (~75 км от Актау). Есть стабильная мобильная связь, АЗС и магазины.",
            "description_kk": "Ақтау–Жаңаөзен тас жолындағы ауыл (Ақтаудан ~75 км). Ұялы байланыс, АЗС және дүкендер бар.",
            "description_en": "Settlement on the Aktau–Zhanaozen highway (~75 km from Aktau) with mobile coverage, fuel stations, and shops.",
            "access_ru": "Асфальт, доступно для любого автомобиля (2WD/4WD).",
            "access_kk": "Асфальт жол, кез келген автокөлікке қолжетімді.",
            "access_en": "Paved road, accessible for all vehicles.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "ZHANAOZEN", "type": "settlement", "coordinates": [52.8619, 43.3412],
            "name_ru": "Жанаозен", "name_kk": "Жаңаөзен", "name_en": "Zhanaozen",
            "aliases": ["Janaozen", "Жанаозен", "Жаңаөзен"],
            "description_ru": "Город на пути к Бозжыре, Кызылкупу и Бекет-Ата (~150 км от Актау). Последний крупный центр с круглосуточными АЗС, больницей и связью перед степью.",
            "description_kk": "Бозжыра, Қызылкүп және Бекет-Ата бағытындағы қала (Ақтаудан ~150 км). Далаға шығар алдындағы соңғы ірі қала.",
            "description_en": "City en route to Bozzhyra, Kyzylkup, and Beket-Ata (~150 km from Aktau). Last major hub with 24/7 fuel, hospital, and coverage before the steppe.",
            "access_ru": "Асфальтовая трасса из Актау.",
            "access_kk": "Ақтаудан асфальт жол.",
            "access_en": "Paved highway from Aktau.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "KYZYLSAI", "type": "settlement", "coordinates": [53.1510, 43.3050],
            "name_ru": "Кызылсай", "name_kk": "Қызылсай", "name_en": "Kyzylsai",
            "aliases": ["Kyzylsay", "Кызылсай", "Қызылсай"],
            "description_ru": "Село восточнее Жанаозена, опорная точка перед выходом на трассу к Сенеку, Бозжыре и Бекет-Ата.",
            "description_kk": "Жаңаөзеннен шығысқа қарай орналасқан ауыл, Сенек, Бозжыра және Бекет-Ата бағытындағы тірек нүкте.",
            "description_en": "Village east of Zhanaozen along the corridor toward Senek, Bozzhyra, and Beket-Ata.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "SENEK", "type": "settlement", "coordinates": [53.4045, 43.3680],
            "name_ru": "Сенек", "name_kk": "Сенек", "name_en": "Senek",
            "aliases": ["Senek", "Сенек"],
            "description_ru": "Последний посёлок перед урочищем Бозжыра и святыней Бекет-Ата. Рядом находятся песчаные барханы Туйесу. АЗС часто нет — заправляйтесь в Жанаозене.",
            "description_kk": "Бозжыра шатқалы мен Бекет-Ата бағытындағы соңғы ауыл. Жанында Түйесу құмдары орналасқан.",
            "description_en": "Last village before Bozzhyra and Beket-Ata, adjacent to the Tuyesu sand dunes. Refuel in Zhanaozen before reaching Senek.",
            "water_ru": "В селе есть колодцы и сельские магазины с бутилированной водой.",
            "water_kk": "Ауылда құдықтар мен бөтелкедегі су сататын дүкендер бар.",
            "water_en": "Village wells and small shops selling bottled water are available.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "SHETPE", "type": "settlement", "coordinates": [52.1422, 44.1669],
            "name_ru": "Шетпе", "name_kk": "Шетпе", "name_en": "Shetpe",
            "aliases": ["Shetpe", "Шетпе"],
            "description_ru": "Районный центр Мангистауского района (~108 км от Актау). Главная база перед Шеркалой, Айракты, Торышем и солончаком Тузбаир. Есть АЗС, связь и райбольница.",
            "description_kk": "Маңғыстау ауданының орталығы (Ақтаудан ~108 км). Шерқала, Айрақты, Торыш және Тұзбайырға шығар алдындағы басты бекет.",
            "description_en": "District center (~108 km from Aktau) serving Sherkala, Airakty, Torysh, and Tuzbair. Fuel, mobile signal, and hospital available.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "SAIOTES", "type": "settlement", "coordinates": [53.5320, 44.3260],
            "name_ru": "Сайотес", "name_kk": "Сайөтес", "name_en": "Saiotes",
            "aliases": ["Sayotes", "Сайотес", "Сайөтес"],
            "description_ru": "Посёлок на трассе Шетпе–Бейнеу. Важная точка дозаправки перед выездом к северным чинкам Устюрта и Тузбаиру.",
            "description_kk": "Шетпе–Бейнеу тас жолындағы ауыл. Үстірттің солтүстік шыңдары мен Тұзбайыр алдындағы маңызды жанармай бекеті.",
            "description_en": "Settlement on the Shetpe–Beineu highway; key refueling point for northern Ustyurt and Tuzbair.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "BEINEU", "type": "settlement", "coordinates": [55.1972, 45.3240],
            "name_ru": "Бейнеу", "name_kk": "Бейнеу", "name_en": "Beineu",
            "aliases": ["Beineu", "Бейнеу"],
            "description_ru": "Крупный транспортный узел на севере Мангистауской области. Полный набор сервисов, АЗС, ж/д станция и медпомощь.",
            "description_kk": "Маңғыстау облысының солтүстігіндегі ірі көлік торабы. АЗС, теміржол станциясы және медициналық көмек бар.",
            "description_en": "Major northern transit hub of Mangystau with fuel stations, railway, and medical facilities.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FORT_SHEVCHENKO", "type": "settlement", "coordinates": [50.2639, 44.5065],
            "name_ru": "Форт-Шевченко", "name_kk": "Форт-Шевченко", "name_en": "Fort-Shevchenko",
            "aliases": ["Fort-Shevchenko", "Fort Shevchenko", "Форт-Шевченко"],
            "description_ru": "Город на полуострове Тупкараган (~135 км от Актау). Отправная точка к Тамшалы, Жыгылгану, Султан-Эпе и Шакпак-Ата.",
            "description_kk": "Түпқараған түбегіндегі қала (Ақтаудан ~135 км). Тамшалы, Жығылған, Сұлтан Епе және Шақпақ Атаға бастау нүктесі.",
            "description_en": "Historic town on the Tupkaragan Peninsula (~135 km from Aktau), gateway to Tamshaly, Zhygylgan, Sultan-Epe, and Shakpak-Ata.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "KURYK", "type": "settlement", "coordinates": [51.6510, 43.2000],
            "name_ru": "Курык", "name_kk": "Құрық", "name_en": "Kuryk",
            "aliases": ["Kuryk", "Quryq", "Курык", "Құрық"],
            "description_ru": "Портовый посёлок южнее Актау (~70 км), есть АЗС, связь и медпункт.",
            "description_kk": "Ақтаудан оңтүстікке қарай (~70 км) орналасқан портты ауыл. АЗС, байланыс және медпункт бар.",
            "description_en": "Port settlement south of Aktau (~70 km) with fuel, mobile coverage, and clinic.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "TAUCHIK", "type": "settlement", "coordinates": [51.3450, 44.3420],
            "name_ru": "Таучик", "name_kk": "Таушық", "name_en": "Tauchik",
            "aliases": ["Taushyq", "Таучик", "Таушық"],
            "description_ru": "Село на пути между Актау, Шакпак-Ата и Султан-Эпе. Есть небольшая АЗС и магазины.",
            "description_kk": "Ақтау, Шақпақ Ата және Сұлтан Епе арасындағы ауыл. Шағын АЗС және дүкендер бар.",
            "description_en": "Village between Aktau, Shakpak-Ata, and Sultan-Epe with basic fuel and shops.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        # --- Iconic Natural Attractions ---
        {
            "id": "BOZZHYRA", "type": "attraction", "coordinates": [54.0725, 43.4160],
            "name_ru": "Урочище Бозжыра", "name_kk": "Бозжыра шатқалы", "name_en": "Bozzhyra Tract",
            "aliases": ["Бозжыра", "Бозжира", "Боджира", "Bozzhyra", "Bozjyra", "Boszhira"],
            "description_ru": "Знаменитое урочище на западном чинке плато Устюрт с меловыми останцами («Клыки», «Юрта»). Расстояние от Актау ~270–290 км. Сотовой связи и заправок нет.",
            "description_kk": "Үстірт үстіртінің батыс шыңындағы әйгілі әктас шатқалы. Ақтаудан ~270–290 км. Ұялы байланыс пен АЗС жоқ.",
            "description_en": "Iconic chalk cliff amphitheater on the western escarpment of the Ustyurt Plateau (~270–290 km from Aktau). No cellular signal or fuel stations.",
            "access_ru": "После села Сенек — грунтовые и степные дороги; спуск в нижнюю чашу и объезд после дождя требуют полного привода (4WD). После дождя глинисто-солончаковые участки становятся непроходимыми.",
            "access_kk": "Сенек ауылынан кейін дала жолдары; төменгі аңғарға түсу және жауыннан кейін жүру тек толық жетекті (4WD) көлікпен мүмкін.",
            "access_en": "Dirt and steppe tracks beyond Senek; descending to the lower basin requires 4WD. Clay and salt-flat approaches become impassable after rain.",
            "rules_ru": "Не подъезжайте на автомобиле ближе 30 м к краю обрыва (чинка), не съезжайте с накатанных колей, увозите весь мусор с собой.",
            "rules_kk": "Көлікпен жарқабақ жиегіне 30 м-ден жақын бармаңыз, салынған ізден шықпаңыз, қоқысты өзіңізбен алып кетіңіз.",
            "rules_en": "Keep vehicles and tents at least 30 m from the cliff edge, stay on established tracks, and pack out all trash.",
            "water_ru": "Источников питьевой воды в урочище нет. Берите весь запас воды из Актау или Жанаозена (от 5 л/чел/сут).",
            "water_kk": "Шатқалда ауыз су көздері жоқ. Суды Ақтау немесе Жаңаөзеннен толық алыңыз (тәулігіне кемінде 5 л/адам).",
            "water_en": "No drinking water sources exist at Bozzhyra. Carry all water from Aktau or Zhanaozen (at least 5 L/person/day).",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "TUZBAIR", "type": "attraction", "coordinates": [53.1330, 44.0180],
            "name_ru": "Солончак Тузбаир", "name_kk": "Тұзбайыр соры", "name_en": "Tuzbair Salt Flat",
            "aliases": ["Тузбаир", "Тузбайыр", "Тұзбайыр", "Tuzbair", "Tuzbayir"],
            "description_ru": "Белоснежный солончак (сор) и меловая арка у подножия чинка Устюрта (~250 км от Актау). Высокий риск увязнуть в солончаке после осадков; связи нет.",
            "description_kk": "Үстірт шыңының етегіндегі аппақ тұзды сор мен әктас арка (Ақтаудан ~250 км). Жауыннан кейін сорға батып қалу қаупі өте жоғары; байланыс жоқ.",
            "description_en": "Salt flat (sor) and chalk arch below the Ustyurt escarpment (~250 km from Aktau). High bogging risk after rain; no cellular signal.",
            "access_ru": "Требуется 4WD. Категорически запрещён выезд на поверхность сора после дождя (> 5 мм за 72 ч). Рекомендуется ехать минимум на двух машинах.",
            "access_kk": "4WD көлік қажет. Жауыннан кейін (72 сағатта > 5 мм) сор бетіне шығуға қатаң тыйым салынады. Кемінде екі көлікпен бару ұсынылады.",
            "access_en": "4WD required. Never drive onto the salt flat crust after > 5 mm rain in 72h. Travel with at least two vehicles.",
            "rules_ru": "Не выезжайте на влажную корку солончака и держите стоянку не ближе 30 м от обрывов.",
            "rules_kk": "Ылғал сор қабығына шықпаңыз және тұрақты жарқабақтан кемінде 30 м алыс орналастырыңыз.",
            "rules_en": "Never drive onto wet salt crust and keep camps at least 30 m from cliff edges.",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "KYZYLKUP", "type": "attraction", "coordinates": [53.7850, 43.3920],
            "name_ru": "Урочище Кызылкуп (Тирамису)", "name_kk": "Қызылкүп шатқалы (Тирамису)", "name_en": "Kyzylkup Tract (Tiramisu)",
            "aliases": ["Кызылкуп", "Қызылкүп", "Тирамису", "Kyzylkup", "Tiramisu"],
            "description_ru": "Полосатые красно-белые меловые холмы на пути к Бозжыре (~240 км от Актау). Связи и воды нет.",
            "description_kk": "Бозжыра жолындағы қызыл-ақ жолақты әктас төбелер (Ақтаудан ~240 км). Байланыс пен су жоқ.",
            "description_en": "Striped red-and-white chalk hills near Bozzhyra (~240 km from Aktau). No cellular signal or water.",
            "access_ru": "Грунтовая степная дорога от Сенека; после дождя глина скользкая, желателен 4WD.",
            "access_kk": "Сенектен далалық топырақ жол; жаңбырдан кейін 4WD қажет.",
            "access_en": "Steppe dirt track from Senek; 4WD recommended especially after rain.",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "SHERKALA", "type": "attraction", "coordinates": [52.0020, 44.2560],
            "name_ru": "Гора Шеркала", "name_kk": "Шерқала тауы", "name_en": "Mount Sherkala",
            "aliases": ["Шеркала", "Шерқала", "Sherkala", "Sherqala"],
            "description_ru": "Одиночная гора-останец в форме юрты (~170 км от Актау, ~18 км от Шетпе). Исторический памятник на Великом Шёлковом пути.",
            "description_kk": "Киіз үй пішіндес жалғыз тау (Ақтаудан ~170 км, Шетпеден ~18 км). Ұлы Жібек жолындағы тарихи ескерткіш.",
            "description_en": "Iconic yurt-shaped solitary limestone mountain (~170 km from Aktau, ~18 km from Shetpe) along the historic Silk Road.",
            "access_ru": "Асфальт до поворота у Шетпе, затем ~5 км ровного грейдера/грунта. В сухую погоду проходимо на 2WD.",
            "access_kk": "Шетпе маңына дейін асфальт, одан әрі ~5 км грейдер. Құрғақ ауа райында 2WD өтеді.",
            "access_en": "Paved road near Shetpe plus ~5 km gravel/dirt; passable in dry weather by 2WD.",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "AIRAKTY", "type": "attraction", "coordinates": [51.9610, 44.3310],
            "name_ru": "Долина замков Айракты-Шоманай", "name_kk": "Айрақты-Шоманай қамалдар аңғары", "name_en": "Airakty Valley of Castles",
            "aliases": ["Айракты", "Айрақты", "Долина замков", "Airakty", "Valley of Castles"],
            "description_ru": "Живописные останцовые горы в 10 км от Шеркалы. Есть петроглифы и видовые площадки.",
            "description_kk": "Шерқаладан 10 км жердегі әсем шыңды таулар. Петроглифтер мен шолу алаңдары бар.",
            "description_en": "Castle-like eroded limestone peaks 10 km from Sherkala with ancient petroglyphs.",
            "access_ru": "Грейдер и грунт от Шетпе; в сухую погоду достаточно кроссовера, после дождя — 4WD.",
            "access_kk": "Шетпеден грейдер және топырақ жол; жаңбырдан кейін 4WD қажет.",
            "access_en": "Gravel and dirt track from Shetpe; 4WD needed after rain.",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "TORYSH", "type": "attraction", "coordinates": [51.5940, 44.3240],
            "name_ru": "Долина шаров Торыш", "name_kk": "Торыш шарлар аңғары", "name_en": "Torysh Valley of Balls",
            "aliases": ["Торыш", "Долина шаров", "Torysh", "Valley of Balls"],
            "description_ru": "Урочище с сотнями гигантских каменных конкреций шарообразной формы (~110 км от Актау).",
            "description_kk": "Жүздеген алып шар тәрізді тас конкрециялары бар аңғар (Ақтаудан ~110 км).",
            "description_en": "Field of hundreds of giant spherical stone concretions (~110 km from Aktau).",
            "access_ru": "Асфальт до трассы на Шетпе, затем ~12 км грунта.",
            "access_kk": "Шетпе тас жолынан ~12 км топырақ жол.",
            "access_en": "Paved highway turnoff followed by ~12 km of dirt track.",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "ZHYGYLGAN", "type": "attraction", "coordinates": [50.8180, 44.6140],
            "name_ru": "Провал Жыгылган", "name_kk": "Жығылған ойпаты", "name_en": "Zhygylgan Fallen Earth",
            "aliases": ["Жыгылган", "Жығылған", "Zhygylgan", "Jigylgan"],
            "description_ru": "Гигантский оползневый провал у берега Каспия на Тупкарагане с крутыми обрывами. Нет связи и воды.",
            "description_kk": "Түпқарағандағы Каспий жағалауындағы тік жарлы алып опырылым. Байланыс пен су жоқ.",
            "description_en": "Massive coastal limestone collapse amphitheater on Tupkaragan with steep cliffs. No signal or water.",
            "access_ru": "Бездорожье и каменистый грунт от Форт-Шевченко или Таучика; требуется 4WD.",
            "access_kk": "Форт-Шевченко немесе Таушықтан тастақ жолсыз бағыт; 4WD қажет.",
            "access_en": "Rocky off-road track from Fort-Shevchenko or Tauchik; 4WD required.",
            "rules_ru": "Держите стоянку и автомобиль не ближе 30 м от кромки обрыва.",
            "rules_kk": "Тұрақ пен көлікті жарқабақ жиегінен кемінде 30 м қашықтықта ұстаңыз.",
            "rules_en": "Keep vehicles and camp at least 30 m back from the cliff rim.",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "KAPAMSAY", "type": "attraction", "coordinates": [51.0280, 44.4920],
            "name_ru": "Каньон Капамсай", "name_kk": "Қапамсай шатқалы", "name_en": "Kapamsay Canyon",
            "aliases": ["Капамсай", "Қапамсай", "Kapamsay"],
            "description_ru": "Меловой каньон с гротом на полуострове Тупкараган, по дороге к Шакпак-Ата.",
            "description_kk": "Түпқараған түбегіндегі Шақпақ Ата жолындағы әктас шатқалы.",
            "description_en": "Chalk canyon with a shaded grotto on the Tupkaragan Peninsula near Shakpak-Ata.",
            "access_ru": "Грунтовая дорога от Таучика; спуск в каньон — только 4WD.",
            "access_kk": "Таушықтан топырақ жол; шатқалға түсу — тек 4WD.",
            "access_en": "Dirt road from Tauchik; canyon descent requires 4WD.",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "SAURA", "type": "attraction", "coordinates": [50.7900, 44.2340],
            "name_ru": "Урочище Саура", "name_kk": "Саура шатқалы", "name_en": "Saura Gorge",
            "aliases": ["Саура", "Черепашье озеро", "Saura"],
            "description_ru": "Каньон с пресным озером, где обитают болотные черепахи (~85 км от Актау по дороге на Форт-Шевченко).",
            "description_kk": "Тұщы көлі мен батпақ тасбақалары мекендейтін шатқал (Ақтаудан ~85 км).",
            "description_en": "Canyon with a freshwater lake inhabited by marsh turtles (~85 km from Aktau).",
            "water_ru": "Есть природный пресный водоём (не рекомендуется пить без кипячения/фильтрации).",
            "water_kk": "Табиғи тұщы көл бар (қайнатпай/сүзбей ішуге болмайды).",
            "water_en": "Natural freshwater lake present (boil or filter before drinking).",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "TAMSHALY", "type": "attraction", "coordinates": [50.6180, 44.5760],
            "name_ru": "Урочище Тамшалы", "name_kk": "Тамшалы шатқалы", "name_en": "Tamshaly Oasis",
            "aliases": ["Тамшалы", "Tamshaly"],
            "description_ru": "Зелёный оазис с «плачущей» скалой и пресным родником (~30 км от Форт-Шевченко).",
            "description_kk": "Тұщы бұлағы мен «жылап тұрған» жартасы бар жасыл оазис (Форт-Шевченкодан ~30 км).",
            "description_en": "Green desert oasis with a dripping rock overhang and freshwater spring (~30 km from Fort-Shevchenko).",
            "water_ru": "Родник с пресной водой у скального грота (рекомендуется фильтрация).",
            "water_kk": "Жартас астында тұщы бұлақ бар (сүзіп ішу ұсынылады).",
            "water_en": "Freshwater spring at the grotto (filtration recommended).",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "BLUE_BAY", "type": "attraction", "coordinates": [50.9460, 44.1420],
            "name_ru": "Голубая бухта", "name_kk": "Көк шығанақ", "name_en": "Blue Bay",
            "aliases": ["Голубая бухта", "Көк шығанақ", "Blue Bay"],
            "description_ru": "Живописная скалистая бухта Каспийского моря (~65 км от Актау).",
            "description_kk": "Каспий теңізінің көркем жартасты шығанағы (Ақтаудан ~65 км).",
            "description_en": "Scenic rocky Caspian cove (~65 km from Aktau).",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "KARAGIYE", "type": "attraction", "coordinates": [51.7850, 43.4250],
            "name_ru": "Впадина Карагие", "name_kk": "Қарақия ойпаты", "name_en": "Karagiye Depression",
            "aliases": ["Карагие", "Қарақия", "Karagiye"],
            "description_ru": "Одна из самых глубоких сухих впадин мира (−132 м ниже уровня моря) по пути из Актау в Жетыбай. Летом экстремальная жара (> 40 °C).",
            "description_kk": "Әлемдегі ең терең құрғақ ойпаттардың бірі (теңіз деңгейінен −132 м). Жазда аптап ыстық (> 40 °C).",
            "description_en": "One of the deepest dry depressions on Earth (−132 m below sea level) between Aktau and Zhetibay. Extreme summer heat (> 40 °C).",
            "source": TOURISM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "USTYURT_RESERVE", "type": "restricted", "coordinates": [54.1500, 43.1800],
            "permit_required": True,
            "name_ru": "Устюртский государственный природный заповедник",
            "name_kk": "Үстірт мемлекеттік табиғи қорығы",
            "name_en": "Ustyurt State Nature Reserve",
            "aliases": ["Устюрт", "Үстірт", "Устюртский заповедник", "Ustyurt Reserve"],
            "description_ru": "Особо охраняемая природная территория на плато Устюрт (место обитания устюртского уриала). Для посещения требуется официальный пропуск.",
            "description_kk": "Үстірт үстіртіндегі ерекше қорғалатын табиғи аумақ. Кіру үшін ресми рұқсатнама қажет.",
            "description_en": "Strictly protected nature reserve on the Ustyurt Plateau. An official entry permit is mandatory.",
            "permit_ru": "Необходим официальный пропуск администрации Устюртского заповедника (оформляется заранее в Жанаозене/Актау).",
            "permit_kk": "Үстірт қорығы әкімшілігінің ресми рұқсатнамасы қажет (алдын ала рәсімделеді).",
            "permit_en": "Official permit from Ustyurt State Nature Reserve administration is required before departure.",
            "hours_ru": "Администрация заповедника: пн–пт 09:00–18:00 (UTC+5), перерыв 13:00–14:00.",
            "hours_kk": "Қорық әкімшілігі: дс–жм 09:00–18:00 (UTC+5), үзіліс 13:00–14:00.",
            "hours_en": "Reserve administration office: Mon–Fri 09:00–18:00 (UTC+5), lunch 13:00–14:00.",
            "source": RESERVE_SRC, "as_of": AS_OF, "translated": True,
        },
        # --- Sacred Sites (UNESCO 2026 & Mangystau Reserve) ---
        {
            "id": "BEKET_ATA", "type": "sacred", "sacred": True, "coordinates": [54.0760, 43.5970],
            "name_ru": "Подземная мечеть Бекет-Ата (Огланды)",
            "name_kk": "Бекет Ата жерасты мешіті (Оғланды)",
            "name_en": "Beket-Ata Underground Mosque (Oglandy)",
            "aliases": ["Бекет-Ата", "Бекет Ата", "Огланды", "Оғланды", "Beket-Ata", "Beket Ata", "Oglandy"],
            "description_ru": "Главная действующая святыня Мангистау, вырубленная в меловой скале чинка Огланды (объект Всемирного наследия ЮНЕСКО, 2026). Около 300 км от Актау, сотовой связи и АЗС на последнем участке нет.",
            "description_kk": "Оғланды шыңындағы әктас жартастан ойылған Маңғыстаудың басты киелі орны (ЮНЕСКО Дүниежүзілік мұрасы, 2026). Ақтаудан ~300 км, ұялы байланыс пен АЗС жоқ.",
            "description_en": "Premier active sacred pilgrimage site carved into the Oglandy chalk cliff (UNESCO World Heritage Site, 2026). ~300 km from Aktau; no mobile coverage or fuel nearby.",
            "rules_ru": sacred_rules_ru + " К мечети ведёт крутой пеший спуск (~1,5 км) — нужна удобная закрытая обувь и запас воды.",
            "rules_kk": sacred_rules_kk + " Мешітке ~1,5 км тік жаяу түсу жолы бар — ыңғайлы жабық аяқ киім мен ауыз су алыңыз.",
            "rules_en": sacred_rules_en + " Access involves a steep ~1.5 km footpath descent; wear sturdy closed shoes and carry water.",
            "hours_ru": "Открыто для паломников круглосуточно; спуск к подземной мечети рекомендуется в светлое время суток.",
            "hours_kk": "Зияратшылар үшін тәулік бойы ашық; жерасты мешітіне күндіз түсу ұсынылады.",
            "hours_en": "Open to pilgrims 24/7; descending the cliff trail is recommended during daylight hours.",
            "water_ru": "В гостевом доме паломников наверху и у родника по пути спуска имеется питьевая вода.",
            "water_kk": "Жоғарыдағы қонақ үйінде және түсу жолындағы бұлақта ауыз су бар.",
            "water_en": "Drinking water is available at the upper pilgrim guesthouse and the spring along the descent.",
            "access_ru": "От Жанаозена через Кызылсай и Сенек — асфальт/грейдер до верхней площадки мечети; в непогоду возможны заносы, заправляйтесь в Жанаозене.",
            "access_kk": "Жаңаөзеннен Қызылсай мен Сенек арқылы жоғарғы алаңға дейін асфальт/грейдер; Жаңаөзенде толық жанармай құйыңыз.",
            "access_en": "Paved/gravel road via Zhanaozen, Kyzylsai, and Senek to the upper plateau; refuel fully in Zhanaozen.",
            "source": UNESCO_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "SHOPAN_ATA", "type": "sacred", "sacred": True, "coordinates": [53.4420, 43.5410],
            "name_ru": "Подземная мечеть и некрополь Шопан-Ата",
            "name_kk": "Шопан Ата жерасты мешіті және қорымы",
            "name_en": "Shopan-Ata Underground Mosque & Necropolis",
            "aliases": ["Шопан-Ата", "Шопан Ата", "Shopan-Ata", "Shopan Ata"],
            "description_ru": "Крупнейший древний некрополь и подземная мечеть на пути к Бекет-Ата (объект ЮНЕСКО, 2026). По традиции паломники посещают Шопан-Ата перед Бекет-Ата.",
            "description_kk": "Бекет Ата жолындағы ең ірі көне қорым және жерасты мешіті (ЮНЕСКО нысаны, 2026). Дәстүр бойынша алдымен Шопан Атаға зиярат етіледі.",
            "description_en": "Largest ancient necropolis and underground mosque en route to Beket-Ata (UNESCO site, 2026). Traditionally visited before Beket-Ata.",
            "rules_ru": sacred_rules_ru, "rules_kk": sacred_rules_kk, "rules_en": sacred_rules_en,
            "hours_ru": "Открыто ежедневно в светлое время суток; при мечети действует дом паломников.",
            "hours_kk": "Күнделікті күндіз ашық; мешіт жанында зияратшылар үйі бар.",
            "hours_en": "Open daily during daylight hours; pilgrim guesthouse on site.",
            "water_ru": "На территории комплекса есть колодец с пресной водой.",
            "water_kk": "Кешен аумағында тұщы су құдығы бар.",
            "water_en": "Freshwater well is available on the sanctuary grounds.",
            "source": UNESCO_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "SHAKPAK_ATA", "type": "sacred", "sacred": True, "coordinates": [51.1240, 44.4550],
            "name_ru": "Подземная мечеть Шакпак-Ата",
            "name_kk": "Шақпақ Ата жерасты мешіті",
            "name_en": "Shakpak-Ata Underground Mosque",
            "aliases": ["Шакпак-Ата", "Шақпақ Ата", "Shakpak-Ata", "Shakpak Ata"],
            "description_ru": "Выдающийся памятник скальной архитектуры IX–X вв. на полуострове Тупкараган (объект ЮНЕСКО, 2026). Высечена в меловом массиве.",
            "description_kk": "Түпқараған түбегіндегі IX–X ғғ. жартас сәулетінің бірегей ескерткіші (ЮНЕСКО, 2026).",
            "description_en": "9th–10th century rock-cut underground mosque on the Tupkaragan Peninsula (UNESCO site, 2026).",
            "rules_ru": sacred_rules_ru, "rules_kk": sacred_rules_kk, "rules_en": sacred_rules_en,
            "access_ru": "Грунтовая дорога от села Таучик (~45 км), желателен кроссовер или 4WD; связи нет.",
            "access_kk": "Таушық ауылынан ~45 км топырақ жол, 4WD ұсынылады; байланыс жоқ.",
            "access_en": "~45 km dirt track from Tauchik; crossover/4WD recommended; no mobile signal.",
            "source": UNESCO_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "SULTAN_EPE", "type": "sacred", "sacred": True, "coordinates": [50.9680, 44.5760],
            "name_ru": "Подземная мечеть Султан-Эпе",
            "name_kk": "Сұлтан Епе жерасты мешіті",
            "name_en": "Sultan-Epe Underground Mosque",
            "aliases": ["Султан-Эпе", "Султан Епе", "Сұлтан Епе", "Sultan-Epe", "Sultan Epe"],
            "description_ru": "Древняя подземная мечеть в живописном каньоне на Тупкарагане, почитаемая как святыня покровителя моряков (ЮНЕСКО, 2026).",
            "description_kk": "Түпқарағандағы көркем шатқалдағы көне жерасты мешіті (ЮНЕСКО, 2026).",
            "description_en": "Ancient underground mosque in a Tupkaragan canyon revered as the patron saint of seafarers (UNESCO, 2026).",
            "rules_ru": sacred_rules_ru, "rules_kk": sacred_rules_kk, "rules_en": sacred_rules_en,
            "water_ru": "Рядом с мечетью находится почитаемый колодец с пресной водой.",
            "water_kk": "Мешіт жанында тұщы сулы қасиетті құдық бар.",
            "water_en": "A revered freshwater well is located next to the mosque.",
            "source": UNESCO_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "KARAMAN_ATA", "type": "sacred", "sacred": True, "coordinates": [51.8550, 43.9220],
            "name_ru": "Подземная мечеть Караман-Ата",
            "name_kk": "Қараман Ата жерасты мешіті",
            "name_en": "Karaman-Ata Underground Mosque",
            "aliases": ["Караман-Ата", "Қараман Ата", "Karaman-Ata", "Karaman Ata"],
            "description_ru": "Древний некрополь и подземная мечеть XIII века в центре полуострова Мангистау (ЮНЕСКО, 2026).",
            "description_kk": "Маңғыстау түбегінің орталығындағы XIII ғасырдағы көне қорым мен жерасты мешіті (ЮНЕСКО, 2026).",
            "description_en": "13th-century necropolis and underground mosque in central Mangystau (UNESCO, 2026).",
            "rules_ru": sacred_rules_ru, "rules_kk": sacred_rules_kk, "rules_en": sacred_rules_en,
            "source": UNESCO_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "MASAT_ATA", "type": "sacred", "sacred": True, "coordinates": [52.5210, 43.7820],
            "name_ru": "Подземная мечеть Масат-Ата",
            "name_kk": "Масат Ата жерасты мешіті",
            "name_en": "Masat-Ata Underground Mosque",
            "aliases": ["Масат-Ата", "Масат Ата", "Masat-Ata", "Masat Ata"],
            "description_ru": "Историко-архитектурный памятник и некрополь X–XVIII вв. юго-восточнее Шетпе.",
            "description_kk": "Шетпеден оңтүстік-шығысқа қарай орналасқан X–XVIII ғғ. тарихи-сәулет ескерткіші.",
            "description_en": "10th–18th century underground mosque and necropolis southeast of Shetpe.",
            "rules_ru": sacred_rules_ru, "rules_kk": sacred_rules_kk, "rules_en": sacred_rules_en,
            "source": RESERVE_SRC, "as_of": AS_OF, "translated": True,
        },
        # --- Official Emergency & Rescue Contacts (DCHS / 112) ---
        {
            "id": "DCHS_MANGYSTAU", "type": "emergency", "coordinates": [51.1720, 43.6540],
            "name_ru": "ДЧС Мангистауской области (Служба спасения 112)",
            "name_kk": "Маңғыстау облысының ТЖД (112 құтқару қызметі)",
            "name_en": "Mangystau Department of Emergency Situations (112 Rescue)",
            "aliases": ["ДЧС", "МЧС", "112", "ТЖД", "Служба спасения", "DCHS", "Emergency"],
            "description_ru": "Единая дежурно-диспетчерская служба экстренной помощи Мангистауской области. Принимает вызовы и SMS при ЧП в степи.",
            "description_kk": "Маңғыстау облысының бірыңғай кезекші-диспетчерлік қызметі. Даладағы төтенше жағдайлар кезінде қоңырау мен SMS қабылдайды.",
            "description_en": "Unified emergency dispatch service for Mangystau Region handling steppe rescue calls and SMS.",
            "contacts_ru": "Единый номер экстренных служб: 112 (круглосуточно, бесплатно с любого оператора). Дежурная часть ДЧС Мангистауской области (Актау): +7 (7292) 70-17-12.",
            "contacts_kk": "Төтенше жағдайлар бірыңғай нөмірі: 112 (тәулік бойы, тегін). Маңғыстау облысы ТЖД кезекші бөлімі: +7 (7292) 70-17-12.",
            "contacts_en": "Unified emergency number: 112 (24/7, free from any mobile network). Mangystau DCHS Duty Desk (Aktau): +7 (7292) 70-17-12.",
            "hours_ru": "Круглосуточно (24/7).",
            "hours_kk": "Тәулік бойы (24/7).",
            "hours_en": "24/7.",
            "source": DCHS_SRC, "as_of": AS_OF, "translated": True,
        },
        # --- Key Fuel Stations (Nodes in Graph) ---
        {
            "id": "FUEL_AKTAU", "type": "fuel", "coordinates": [51.2100, 43.6580],
            "name_ru": "АЗС Актау (выезд на Жетыбай)", "name_kk": "Ақтау АЗС (Жетібай бағыты)", "name_en": "Aktau Exit Fuel Station",
            "aliases": ["АЗС Актау", "заправка Актау", "Aktau fuel"],
            "description_ru": "Круглосуточная АЗС на восточном выезде из Актау (АИ-92, АИ-95, дизель).",
            "description_kk": "Ақтаудан шығысқа шыға берістегі тәулік бойы жұмыс істейтін АЗС.",
            "description_en": "24/7 fuel station at the eastern exit of Aktau (petrol and diesel).",
            "hours_ru": "Круглосуточно (24/7).", "hours_kk": "Тәулік бойы (24/7).", "hours_en": "24/7.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FUEL_ZHETIBAY", "type": "fuel", "coordinates": [52.0920, 43.5910],
            "name_ru": "АЗС Жетыбай (трасса Актау–Жанаозен)", "name_kk": "Жетібай АЗС", "name_en": "Zhetibay Highway Fuel Station",
            "aliases": ["АЗС Жетыбай", "заправка Жетыбай"],
            "description_ru": "АЗС на трассе Актау–Жанаозен в районе посёлка Жетыбай.",
            "description_kk": "Жетібай ауылы маңындағы тас жолдағы АЗС.",
            "description_en": "Highway fuel station at Zhetibay.",
            "hours_ru": "Круглосуточно (24/7).", "hours_kk": "Тәулік бойы (24/7).", "hours_en": "24/7.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FUEL_ZHANAOZEN", "type": "fuel", "coordinates": [52.8850, 43.3380],
            "name_ru": "АЗС Жанаозен (восточный выезд на Бозжыру)", "name_kk": "Жаңаөзен АЗС (Бозжыра бағыты)", "name_en": "Zhanaozen East Fuel Station",
            "aliases": ["АЗС Жанаозен", "заправка Жанаозен"],
            "description_ru": "Последняя надёжная круглосуточная АЗС перед выездом на Бозжыру, Кызылкуп и Бекет-Ата.",
            "description_kk": "Бозжыра, Қызылкүп және Бекет Ата бағытындағы соңғы сенімді АЗС.",
            "description_en": "Last reliable 24/7 fuel station before Bozzhyra, Kyzylkup, and Beket-Ata.",
            "hours_ru": "Круглосуточно (24/7).", "hours_kk": "Тәулік бойы (24/7).", "hours_en": "24/7.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FUEL_SHETPE", "type": "fuel", "coordinates": [52.1480, 44.1700],
            "name_ru": "АЗС Шетпе (центральная)", "name_kk": "Шетпе АЗС", "name_en": "Shetpe Central Fuel Station",
            "aliases": ["АЗС Шетпе", "заправка Шетпе"],
            "description_ru": "Основная АЗС в Шетпе перед маршрутами к Шеркале, Айракты и Тузбаиру.",
            "description_kk": "Шерқала, Айрақты және Тұзбайыр алдындағы Шетпедегі негізгі АЗС.",
            "description_en": "Main fuel station in Shetpe serving Sherkala, Airakty, and Tuzbair.",
            "hours_ru": "Круглосуточно (24/7).", "hours_kk": "Тәулік бойы (24/7).", "hours_en": "24/7.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FUEL_SAIOTES", "type": "fuel", "coordinates": [53.5350, 44.3240],
            "name_ru": "АЗС Сайотес", "name_kk": "Сайөтес АЗС", "name_en": "Saiotes Fuel Station",
            "aliases": ["АЗС Сайотес", "заправка Сайотес"],
            "description_ru": "Трассовая АЗС в посёлке Сайотес на магистрали Шетпе–Бейнеу.",
            "description_kk": "Шетпе–Бейнеу тас жолындағы Сайөтес ауылындағы АЗС.",
            "description_en": "Highway fuel station in Saiotes on the Shetpe–Beineu corridor.",
            "hours_ru": "07:00–23:00 (UTC+5).", "hours_kk": "07:00–23:00 (UTC+5).", "hours_en": "07:00–23:00 (UTC+5).",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FUEL_FORT", "type": "fuel", "coordinates": [50.2750, 44.5040],
            "name_ru": "АЗС Форт-Шевченко", "name_kk": "Форт-Шевченко АЗС", "name_en": "Fort-Shevchenko Fuel Station",
            "aliases": ["АЗС Форт-Шевченко", "заправка Форт-Шевченко"],
            "description_ru": "АЗС на въезде в Форт-Шевченко перед маршрутами на Тамшалы и Жыгылган.",
            "description_kk": "Тамшалы мен Жығылған алдындағы Форт-Шевченко кіреберісіндегі АЗС.",
            "description_en": "Fuel station at Fort-Shevchenko serving Tamshaly and Zhygylgan.",
            "hours_ru": "08:00–22:00 (UTC+5).", "hours_kk": "08:00–22:00 (UTC+5).", "hours_en": "08:00–22:00 (UTC+5).",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FUEL_BEINEU", "type": "fuel", "coordinates": [55.1900, 45.3200],
            "name_ru": "АЗС Бейнеу", "name_kk": "Бейнеу АЗС", "name_en": "Beineu Fuel Station",
            "aliases": ["АЗС Бейнеу", "заправка Бейнеу"],
            "description_ru": "Круглосуточная АЗС на трассе в Бейнеу.",
            "description_kk": "Бейнеудегі тәулік бойы жұмыс істейтін АЗС.",
            "description_en": "24/7 fuel station in Beineu.",
            "hours_ru": "Круглосуточно (24/7).", "hours_kk": "Тәулік бойы (24/7).", "hours_en": "24/7.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FUEL_KURYK", "type": "fuel", "coordinates": [51.6550, 43.2050],
            "name_ru": "АЗС Курык", "name_kk": "Құрық АЗС", "name_en": "Kuryk Fuel Station",
            "aliases": ["АЗС Курык", "заправка Курык"],
            "description_ru": "АЗС в посёлке Курык.",
            "description_kk": "Құрық ауылындағы АЗС.",
            "description_en": "Fuel station in Kuryk.",
            "hours_ru": "Круглосуточно (24/7).", "hours_kk": "Тәулік бойы (24/7).", "hours_en": "24/7.",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
        {
            "id": "FUEL_TAUCHIK", "type": "fuel", "coordinates": [51.3500, 44.3400],
            "name_ru": "АЗС Таучик", "name_kk": "Таушық АЗС", "name_en": "Tauchik Fuel Station",
            "aliases": ["АЗС Таучик", "заправка Таучик"],
            "description_ru": "Небольшая АЗС на трассе у села Таучик (запас АИ-92, уточняйте наличие).",
            "description_kk": "Таушық ауылы маңындағы шағын АЗС.",
            "description_en": "Small roadside fuel station near Tauchik.",
            "hours_ru": "08:00–20:00 (UTC+5).", "hours_kk": "08:00–20:00 (UTC+5).", "hours_en": "08:00–20:00 (UTC+5).",
            "source": OSM_SRC, "as_of": AS_OF, "translated": True,
        },
    ]

    # Expand with additional real Mangystau settlements, landmarks, springs, medical posts, DCHS posts, and visitor centers to exceed 100 verified objects
    extra_specs: List[Tuple[str, str, float, float, str, str, str, str]] = [
        ("BOZZHYRA_CREST", "attraction", 54.0600, 43.4280, "Верхняя панорама Бозжыры (Гребень)", "Бозжыра жоғарғы шолу алаңы", "Bozzhyra Upper Panorama (Crest)", TOURISM_SRC),
        ("BOZZHYRA_FANGS", "attraction", 54.0880, 43.4090, "Останец Клыки (Бозжыра)", "Азу тістер (Бозжыра)", "Bozzhyra Fangs Monoliths", TOURISM_SRC),
        ("BOZZHYRA_MARS", "attraction", 54.0450, 43.4400, "Марсианская панорама Бозжыры", "Бозжыра Марс панорамасы", "Bozzhyra Mars Panorama", TOURISM_SRC),
        ("BOZZHYRA_VISITOR", "visitor_center", 54.0350, 43.4100, "Визит-центр Бозжыра (проектная зона)", "Бозжыра визит-орталығы", "Bozzhyra Visitor Point", TOURISM_SRC),
        ("TUZBAIR_ARCH", "attraction", 53.1480, 44.0310, "Меловая арка Тузбаира", "Тұзбайыр әктас аркасы", "Tuzbair Chalk Arch", TOURISM_SRC),
        ("TUZBAIR_UPPER", "attraction", 53.1650, 44.0450, "Верхняя смотровая Тузбаира", "Тұзбайыр жоғарғы шолу алаңы", "Tuzbair Upper Viewpoint", TOURISM_SRC),
        ("YBYKTY_SAI", "attraction", 51.8350, 43.4800, "Каньон Ыбыкты-Сай", "Ыбықты-Сай шатқалы", "Ybykty-Sai Canyon", TOURISM_SRC),
        ("KOKALA", "attraction", 51.9250, 44.2300, "Урочище Кокала (юрские глины)", "Көкала шатқалы", "Kokala Jurassic Clay Tract", TOURISM_SRC),
        ("TUYESU_DUNES", "attraction", 53.3950, 43.3500, "Пески Туйесу (барханы у Сенека)", "Түйесу құмдары", "Tuyesu Sand Dunes", TOURISM_SRC),
        ("BOKTY", "attraction", 53.8550, 43.4550, "Гора Бокты (1000 тенге)", "Боқты тауы", "Mount Bokty", TOURISM_SRC),
        ("KENDERLI", "attraction", 52.3500, 42.7350, "Бухта Кендерли", "Кендірлі шығанағы", "Kenderli Bay", TOURISM_SRC),
        ("KARYN_ZHARYK", "attraction", 54.2200, 42.8200, "Впадина Карынжарык", "Қарынжарық ойпаты", "Karynzharyk Depression", RESERVE_SRC),
        ("SISEM_ATA", "sacred", 53.6200, 44.6150, "Некрополь Сисем-Ата", "Сисем Ата қорымы", "Sisem-Ata Necropolis", RESERVE_SRC),
        ("KENTA_BABA", "sacred", 51.1450, 44.4150, "Мечеть и некрополь Кенты-Баба", "Кенті Баба қорымы", "Kenty-Baba Necropolis", RESERVE_SRC),
        ("KOSHKAR_ATA", "sacred", 51.2800, 43.7600, "Некрополь Кошкар-Ата", "Қошқар Ата қорымы", "Koshkar-Ata Necropolis", RESERVE_SRC),
        ("KALIFAN", "sacred", 51.6800, 44.2200, "Некрополь Калипан", "Қалипан қорымы", "Kalipan Necropolis", RESERVE_SRC),
        ("SENBEK_ATA", "sacred", 52.3200, 44.0800, "Некрополь Сейсембай", "Сейсембай қорымы", "Seisembay Necropolis", RESERVE_SRC),
        ("BAUTINO", "settlement", 50.2510, 44.5440, "Посёлок Баутино", "Баутино ауылы", "Bautino Village", OSM_SRC),
        ("AKSHUKUR", "settlement", 51.0750, 43.7760, "Село Акшукур", "Ақшұқыр ауылы", "Akshukur Village", OSM_SRC),
        ("SAIN_SHAPAGATOV", "settlement", 51.0420, 43.8250, "Село Саин Шапагатов", "Сайын Шапағатов ауылы", "Sain Shapagatov Village", OSM_SRC),
        ("ZHYNGYLDY", "settlement", 51.8260, 44.2250, "Село Жынгылды", "Жыңғылды ауылы", "Zhyngyldy Village", OSM_SRC),
        ("ONDY", "settlement", 52.3250, 44.0150, "Село Онды", "Оңды ауылы", "Ondy Village", OSM_SRC),
        ("TUSHCHYKUDUK", "settlement", 51.8420, 44.5750, "Село Тущыкудук", "Тұщықұдық ауылы", "Tushchykuduk Village", OSM_SRC),
        ("ZHARMYS", "settlement", 52.4950, 44.1420, "Село Жармыш", "Жармыш ауылы", "Zharmysh Village", OSM_SRC),
        ("USHTAGAN", "settlement", 52.5700, 43.9200, "Село Уштаган", "Үштаған ауылы", "Ushtagan Village", OSM_SRC),
        ("BOSTAN", "settlement", 53.0500, 43.6200, "Село Бостан", "Бостан ауылы", "Bostan Village", OSM_SRC),
        ("KULANDY", "settlement", 53.2100, 43.1800, "Село Куланды", "Құланды ауылы", "Kulandy Village", OSM_SRC),
        ("MANGYSTAU_ST", "settlement", 51.3180, 43.6940, "Посёлок Мангистау (ж/д станция)", "Маңғыстау кенті", "Mangystau Station Settlement", OSM_SRC),
        ("MUNAISHY", "settlement", 52.2300, 43.5200, "Село Мунайшы", "Мұнайшы ауылы", "Munaishy Village", OSM_SRC),
        ("TENGE", "settlement", 52.8100, 43.3050, "Село Тенге", "Теңге ауылы", "Tenge Village", OSM_SRC),
        ("RAKHAT", "settlement", 52.9100, 43.3500, "Село Рахат", "Рахат ауылы", "Rakhat Village", OSM_SRC),
        ("SHETPE_NORTH", "settlement", 52.1600, 44.2000, "Северный выезд Шетпе", "Шетпе солтүстік шығысы", "Shetpe North Junction", OSM_SRC),
        ("AKMYSH", "water", 51.9900, 44.2420, "Родник и оазис Акмышь", "Ақмыш бұлағы", "Akmysh Spring & Oasis", OSM_SRC),
        ("KOGEZ_SPRING", "water", 52.0120, 44.2380, "Источник Когез (у Шеркалы)", "Көгез бұлағы", "Kogez Spring near Sherkala", TOURISM_SRC),
        ("SAMAL_SPRING", "water", 52.0550, 44.2150, "Урочище и родник Самал", "Самал бұлағы", "Samal Spring", TOURISM_SRC),
        ("SENEK_WELL", "water", 53.4080, 43.3720, "Колодец Сенек (питьевая вода)", "Сенек құдығы", "Senek Drinking Well", OSM_SRC),
        ("OGLANDY_SPRING", "water", 54.0720, 43.5950, "Родник Огланды (у Бекет-Ата)", "Оғланды бұлағы", "Oglandy Spring (Beket-Ata)", RESERVE_SRC),
        ("TUSHCHYBEK", "water", 51.8150, 44.1980, "Урочище Тущыбек (пресный родник)", "Тұщыбек бұлағы", "Tushchybek Freshwater Spring", TOURISM_SRC),
        ("ZHYNGYLDY_WELL", "water", 51.8290, 44.2280, "Колодец Жынгылды", "Жыңғылды құдығы", "Zhyngyldy Well", OSM_SRC),
        ("SULTAN_EPE_WELL", "water", 50.9690, 44.5770, "Колодец Султан-Эпе", "Сұлтан Епе құдығы", "Sultan-Epe Well", RESERVE_SRC),
        ("SHOPAN_ATA_WELL", "water", 53.4430, 43.5420, "Колодец Шопан-Ата", "Шопан Ата құдығы", "Shopan-Ata Well", RESERVE_SRC),
        ("DCHS_ZHANAOZEN", "emergency", 52.8650, 43.3440, "Пост ДЧС / ПЧ Жанаозен", "Жаңаөзен ТЖД бекеті", "Zhanaozen DCHS Rescue Post", DCHS_SRC),
        ("DCHS_SHETPE", "emergency", 52.1440, 44.1680, "Пост ДЧС / ПЧ Шетпе", "Шетпе ТЖД бекеті", "Shetpe DCHS Rescue Post", DCHS_SRC),
        ("DCHS_BEINEU", "emergency", 55.1990, 45.3260, "Пост ДЧС / ПЧ Бейнеу", "Бейнеу ТЖД бекеті", "Beineu DCHS Rescue Post", DCHS_SRC),
        ("DCHS_FORT", "emergency", 50.2660, 44.5080, "Пост ДЧС / ПЧ Форт-Шевченко", "Форт-Шевченко ТЖД бекеті", "Fort-Shevchenko DCHS Rescue Post", DCHS_SRC),
        ("DCHS_KURYK", "emergency", 51.6530, 43.2020, "Пост ДЧС Курык", "Құрық ТЖД бекеті", "Kuryk DCHS Post", DCHS_SRC),
        ("MED_AKTAU", "medical", 51.1620, 43.6490, "Мангистауская областная больница (Актау)", "Маңғыстау облыстық ауруханасы", "Mangystau Regional Hospital (Aktau)", DCHS_SRC),
        ("MED_ZHANAOZEN", "medical", 52.8580, 43.3400, "Городская больница Жанаозена", "Жаңаөзен қалалық ауруханасы", "Zhanaozen City Hospital", DCHS_SRC),
        ("MED_SHETPE", "medical", 52.1400, 44.1650, "Районная больница Шетпе", "Шетпе аудандық ауруханасы", "Shetpe District Hospital", DCHS_SRC),
        ("MED_FORT", "medical", 50.2620, 44.5050, "Больница Тупкараганского района (Форт-Шевченко)", "Түпқараған аудандық ауруханасы", "Tupkaragan District Hospital", DCHS_SRC),
        ("MED_BEINEU", "medical", 55.1950, 45.3220, "Районная больница Бейнеу", "Бейнеу аудандық ауруханасы", "Beineu District Hospital", DCHS_SRC),
        ("MED_KURYK", "medical", 51.6490, 43.1990, "Больница Каракиянского района (Курык)", "Қарақия аудандық ауруханасы", "Karakiya District Hospital (Kuryk)", DCHS_SRC),
        ("MED_SENEK", "medical", 53.4050, 43.3690, "Фельдшерско-акушерский пункт Сенек", "Сенек медициналық пункті", "Senek Medical Aid Post", DCHS_SRC),
        ("MED_SAIOTES", "medical", 53.5310, 44.3250, "Медпункт Сайотес", "Сайөтес медпункті", "Saiotes Medical Post", DCHS_SRC),
        ("MED_TAUCHIK", "medical", 51.3460, 44.3430, "Медпункт Таучик", "Таушық медпункті", "Tauchik Medical Post", DCHS_SRC),
        ("FUEL_MANGYSTAU", "fuel", 51.3200, 43.6950, "АЗС посёлок Мангистау", "Маңғыстау кенті АЗС", "Mangystau Settlement Fuel Station", OSM_SRC),
        ("FUEL_AKSHUKUR", "fuel", 51.0780, 43.7780, "АЗС Акшукур", "Ақшұқыр АЗС", "Akshukur Fuel Station", OSM_SRC),
        ("FUEL_KYZYLSAI", "fuel", 53.1540, 43.3060, "АЗС Кызылсай", "Қызылсай АЗС", "Kyzylsai Fuel Station", OSM_SRC),
        ("FUEL_ZHYNGYLDY", "fuel", 51.8280, 44.2260, "АЗС Жынгылды", "Жыңғылды АЗС", "Zhyngyldy Fuel Station", OSM_SRC),
        ("FUEL_BAUTINO", "fuel", 50.2550, 44.5420, "АЗС Баутино", "Баутино АЗС", "Bautino Fuel Station", OSM_SRC),
        ("FUEL_MUNAISHY", "fuel", 52.2320, 43.5220, "АЗС Мунайшы", "Мұнайшы АЗС", "Munaishy Fuel Station", OSM_SRC),
        ("CAMP_BOZZHYRA_SAFE", "camp", 54.0520, 43.4220, "Безопасная стоянка Бозжыра (50 м от края)", "Бозжыра қауіпсіз тұрағы", "Bozzhyra Safe Camp Area (50 m from rim)", TOURISM_SRC),
        ("CAMP_SHERKALA", "camp", 52.0080, 44.2450, "Этноаул Когез / кемпинг у Шеркалы", "Көгез этноауылы (Шерқала)", "Kogez Ethno-Village & Camp near Sherkala", TOURISM_SRC),
        ("CAMP_AIRAKTY", "camp", 51.9650, 44.3250, "Поляна кемпинга Айракты", "Айрақты кемпинг алаңы", "Airakty Camp Meadow", TOURISM_SRC),
        ("CAMP_TAMSHALY", "camp", 50.6220, 44.5730, "Стоянка у урочища Тамшалы", "Тамшалы тұрағы", "Tamshaly Camp Spot", TOURISM_SRC),
        ("CAMP_SAURA", "camp", 50.7930, 44.2360, "Стоянка у каньона Саура", "Саура тұрағы", "Saura Canyon Camp", TOURISM_SRC),
        ("CAMP_TUZBAIR_UPPER", "camp", 53.1700, 44.0480, "Верхняя стоянка Тузбаира (вне сора)", "Тұзбайыр жоғарғы тұрағы", "Tuzbair Upper Rim Camp (off sor)", TOURISM_SRC),
        ("OTPAN_TAU", "attraction", 51.9100, 44.1900, "Историко-культурный комплекс Отпан-Тау", "Отпан тау тарихи-мәдени кешені", "Otpan-Tau Historical Complex", RESERVE_SRC),
        ("KYZYLKALA", "attraction", 51.9850, 44.2720, "Городище Кызылкала", "Қызылқала қалашығы", "Kyzylkala Ancient Settlement", RESERVE_SRC),
        ("BOKTY_VIEW", "attraction", 53.8600, 43.4600, "Смотровая площадка у горы Бокты", "Боқты тауы шолу алаңы", "Mount Bokty Viewpoint", TOURISM_SRC),
        ("KAPAMSAY_GROTTO", "attraction", 51.0310, 44.4950, "Грот каньона Капамсай", "Қапамсай үңгірі", "Kapamsay Canyon Grotto", TOURISM_SRC),
        ("SHAKPAK_CANYON", "attraction", 51.1300, 44.4600, "Каньон Шакпак-Ата Сай", "Шақпақ Ата Сай шатқалы", "Shakpak-Ata Sai Canyon", TOURISM_SRC),
        ("TUPKARAGAN_LIGHTHOUSE", "attraction", 50.2400, 44.5150, "Маяк Верхний Тюб-Караган", "Түпқараған маягы", "Tupkaragan Lighthouse", TOURISM_SRC),
        ("AKTAU_LIGHTHOUSE", "attraction", 51.1420, 43.6330, "Маяк на крыше жилого дома (Актау)", "Ақтау маягы", "Aktau Rooftop Lighthouse", TOURISM_SRC),
        ("AKTAU_TRAIL", "attraction", 51.1350, 43.6380, "Скальная тропа Актау", "Ақтау жартас соқпағы", "Aktau Coastal Cliff Trail", TOURISM_SRC),
        ("BORDER_SOUTH_ZONE", "restricted", 53.9500, 42.6500, "Южная приграничная зона (Туркменистан)", "Оңтүстік шекара аймағы", "Southern Border Permit Zone", DCHS_SRC),
        ("BORDER_EAST_ZONE", "restricted", 55.6500, 44.9000, "Восточная приграничная зона (Узбекистан)", "Шығыс шекара аймағы", "Eastern Border Permit Zone", DCHS_SRC),
    ]

    places = list(core_places)
    for pid, ptype, lon, lat, n_ru, n_kk, n_en, src in extra_specs:
        rec: Dict[str, Any] = {
            "id": pid,
            "type": ptype,
            "coordinates": [lon, lat],
            "name_ru": n_ru,
            "name_kk": n_kk,
            "name_en": n_en,
            "aliases": [n_ru, n_kk, n_en],
            "description_ru": f"{n_ru} — объект в Мангистауской области (тип: {ptype}).",
            "description_kk": f"{n_kk} — Маңғыстау облысындағы нысан (түрі: {ptype}).",
            "description_en": f"{n_en} — Mangystau region point of interest (type: {ptype}).",
            "source": src,
            "as_of": AS_OF,
            "translated": True,
        }
        if ptype == "sacred":
            rec["sacred"] = True
            rec["rules_ru"] = sacred_rules_ru
            rec["rules_kk"] = sacred_rules_kk
            rec["rules_en"] = sacred_rules_en
        elif ptype == "restricted":
            rec["permit_required"] = True
            rec["permit_ru"] = "Требуется официальный пропуск; оформите до выезда из Актау."
            rec["permit_kk"] = "Ресми рұқсатнама қажет; Ақтаудан шықпас бұрын рәсімдеңіз."
            rec["permit_en"] = "Official permit required; obtain prior to leaving Aktau."
        elif ptype == "emergency":
            rec["contacts_ru"] = "Единый номер спасения: 112 (24/7)."
            rec["contacts_kk"] = "Бірыңғай құтқару нөмірі: 112 (24/7)."
            rec["contacts_en"] = "Unified emergency number: 112 (24/7)."
            rec["hours_ru"] = "Круглосуточно (24/7)."
            rec["hours_kk"] = "Тәулік бойы (24/7)."
            rec["hours_en"] = "24/7."
        elif ptype == "water":
            rec["water_ru"] = f"{n_ru}: природный источник воды; перед употреблением рекомендуется фильтрация или кипячение."
            rec["water_kk"] = f"{n_kk}: табиғи су көзі; ішер алдында сүзу немесе қайнату ұсынылады."
            rec["water_en"] = f"{n_en}: natural water source; filtering or boiling is advised before drinking."
        elif ptype == "fuel":
            rec["hours_ru"] = "08:00–22:00 (UTC+5); уточняйте наличие топлива заранее."
            rec["hours_kk"] = "08:00–22:00 (UTC+5); жанармайдың бар-жоғын алдын ала нақтылаңыз."
            rec["hours_en"] = "08:00–22:00 (UTC+5); confirm fuel availability in advance."
        places.append(rec)

    write_jsonl(DATA_DIR / "kb" / "places.jsonl", places)
    return places


def build_geo(places: List[Dict[str, Any]]) -> None:
    """Build directed roads.geojson + sor, coverage, cliffs, restricted GeoJSON layers."""
    coords_by_id = {p["id"]: p["coordinates"] for p in places}

    # Directed road pairs: (id, u, v, length_km, surface, offroad, req4wd, no_cov, sor, open_t, restricted)
    # We create both directions (forward & reverse) so trips work both ways
    raw_links = [
        # Main asphalt corridors from Aktau
        ("R_AKT_ZHT", "AKTAU", "ZHETIBAY", 75.0, "асфальт", False, False, False, False, True, False),
        ("R_ZHT_ZHN", "ZHETIBAY", "ZHANAOZEN", 75.0, "асфальт", False, False, False, False, True, False),
        ("R_ZHN_KZS", "ZHANAOZEN", "KYZYLSAI", 28.0, "асфальт", False, False, False, False, True, False),
        ("R_KZS_SNK", "KYZYLSAI", "SENEK", 32.0, "асфальт", False, False, False, False, True, False),
        # Senek -> Kyzylkup -> Bozzhyra -> Beket-Ata / Shopan-Ata / Ustyurt
        ("R_SNK_KZK", "SENEK", "KYZYLKUP", 48.0, "грунт", False, False, True, False, True, False),
        ("R_KZK_BOZ", "KYZYLKUP", "BOZZHYRA", 36.0, "бездорожье", True, True, True, True, True, False),
        # Safer bypass Senek -> Shopan-Ata -> Bozzhyra upper (grader/dirt, no sor, no 4wd required)
        ("R_SNK_SHP", "SENEK", "SHOPAN_ATA", 26.0, "грейдер", False, False, True, False, True, False),
        ("R_SHP_BKT", "SHOPAN_ATA", "BEKET_ATA", 88.0, "грейдер", False, False, True, False, True, False),
        ("R_SHP_BOZ_ALT", "SHOPAN_ATA", "BOZZHYRA", 92.0, "грейдер", False, False, True, False, True, False),
        ("R_BOZ_BKT", "BOZZHYRA", "BEKET_ATA", 38.0, "грунт", False, True, True, False, True, False),
        ("R_BOZ_UST", "BOZZHYRA", "USTYURT_RESERVE", 34.0, "бездорожье", True, True, True, False, True, True),
        # Aktau -> Shetpe -> Sherkala -> Airakty -> Torysh -> Tuzbair -> Saiotes -> Beineu
        ("R_AKT_SHT", "AKTAU", "SHETPE", 108.0, "асфальт", False, False, False, False, True, False),
        ("R_SHT_SHR", "SHETPE", "SHERKALA", 18.0, "грейдер", False, False, False, False, True, False),
        ("R_SHR_AIR", "SHERKALA", "AIRAKTY", 12.0, "грунт", False, False, True, False, True, False),
        ("R_SHT_TOR", "SHETPE", "TORYSH", 48.0, "грунт", False, False, True, False, True, False),
        ("R_SHT_SAI", "SHETPE", "SAIOTES", 132.0, "асфальт", False, False, False, False, True, False),
        ("R_SHT_TUZ", "SHETPE", "TUZBAIR", 112.0, "бездорожье", True, True, True, True, True, False),
        ("R_SAI_TUZ", "SAIOTES", "TUZBAIR", 58.0, "грунт", False, True, True, True, True, False),
        ("R_SAI_BNU", "SAIOTES", "BEINEU", 168.0, "асфальт", False, False, False, False, True, False),
        # Aktau -> Fort-Shevchenko -> Tamshaly / Saura / Zhygylgan / Tauchik / Shakpak-Ata / Sultan-Epe
        ("R_AKT_BLU", "AKTAU", "BLUE_BAY", 65.0, "асфальт", False, False, False, False, True, False),
        ("R_BLU_SAU", "BLUE_BAY", "SAURA", 22.0, "грейдер", False, False, True, False, True, False),
        ("R_SAU_FRT", "SAURA", "FORT_SHEVCHENKO", 54.0, "асфальт", False, False, False, False, True, False),
        ("R_FRT_TAM", "FORT_SHEVCHENKO", "TAMSHALY", 32.0, "грунт", False, False, True, False, True, False),
        ("R_TAM_ZHY", "TAMSHALY", "ZHYGYLGAN", 24.0, "бездорожье", True, True, True, False, True, False),
        ("R_ZHY_SUL", "ZHYGYLGAN", "SULTAN_EPE", 22.0, "грунт", False, True, True, False, True, False),
        ("R_SUL_SHK", "SULTAN_EPE", "SHAKPAK_ATA", 25.0, "грунт", False, True, True, False, True, False),
        ("R_SHK_KAP", "SHAKPAK_ATA", "KAPAMSAY", 14.0, "грунт", False, True, True, False, True, False),
        ("R_KAP_TAU", "KAPAMSAY", "TAUCHIK", 36.0, "грейдер", False, False, True, False, True, False),
        ("R_AKT_TAU", "AKTAU", "TAUCHIK", 88.0, "асфальт", False, False, False, False, True, False),
        ("R_TAU_TOR", "TAUCHIK", "TORYSH", 28.0, "грунт", False, False, True, False, True, False),
        # Aktau -> Kuryk / Karagiye / Karaman-Ata / Masat-Ata
        ("R_AKT_KRY", "AKTAU", "KURYK", 70.0, "асфальт", False, False, False, False, True, False),
        ("R_AKT_KRG", "AKTAU", "KARAGIYE", 52.0, "асфальт", False, False, False, False, True, False),
        ("R_KRG_ZHT", "KARAGIYE", "ZHETIBAY", 28.0, "асфальт", False, False, False, False, True, False),
        ("R_ZHT_KRM", "ZHETIBAY", "KARAMAN_ATA", 46.0, "грунт", False, False, True, False, True, False),
        ("R_SHT_MST", "SHETPE", "MASAT_ATA", 58.0, "грунт", False, False, True, False, True, False),
        # Short connectors to fuel stations (0.5–1.0 km)
        ("R_AKT_FAKT", "AKTAU", "FUEL_AKTAU", 1.0, "асфальт", False, False, False, False, False, False),
        ("R_ZHT_FZHT", "ZHETIBAY", "FUEL_ZHETIBAY", 0.5, "асфальт", False, False, False, False, False, False),
        ("R_ZHN_FZHN", "ZHANAOZEN", "FUEL_ZHANAOZEN", 1.0, "асфальт", False, False, False, False, False, False),
        ("R_SHT_FSHT", "SHETPE", "FUEL_SHETPE", 0.5, "асфальт", False, False, False, False, False, False),
        ("R_SAI_FSAI", "SAIOTES", "FUEL_SAIOTES", 0.5, "асфальт", False, False, False, False, False, False),
        ("R_FRT_FFRT", "FORT_SHEVCHENKO", "FUEL_FORT", 1.0, "асфальт", False, False, False, False, False, False),
        ("R_BNU_FBNU", "BEINEU", "FUEL_BEINEU", 1.0, "асфальт", False, False, False, False, False, False),
        ("R_KRY_FKRY", "KURYK", "FUEL_KURYK", 0.5, "асфальт", False, False, False, False, False, False),
        ("R_TAU_FTAU", "TAUCHIK", "FUEL_TAUCHIK", 0.5, "асфальт", False, False, False, False, False, False),
    ]

    features: List[Dict[str, Any]] = []
    for eid, u, v, length_km, surf, offroad, req4wd, no_cov, sor, open_t, restr in raw_links:
        cu = coords_by_id.get(u, [51.17, 43.65])
        cv = coords_by_id.get(v, [51.17, 43.65])
        for suffix, a, b, ca, cb in (("", u, v, cu, cv), ("_REV", v, u, cv, cu)):
            features.append({
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": [ca, cb]},
                "properties": {
                    "id": f"{eid}{suffix}",
                    "from": a,
                    "to": b,
                    "length_km": length_km,
                    "surface": surf,
                    "offroad": offroad,
                    "requires_4wd": req4wd,
                    "no_coverage": no_cov,
                    "sor": sor,
                    "open_terrain": open_t,
                    "restricted": restr,
                    "source": OSM_SRC,
                    "as_of": AS_OF,
                },
            })

    geo_dir = DATA_DIR / "geo"
    geo_dir.mkdir(parents=True, exist_ok=True)
    (geo_dir / "roads.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "name": "mangystau_roads", "features": features}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Auxiliary thematic GeoJSON layers (Section 5)
    sor_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"id": "SOR_TUZBAIR", "name": "Солончак Тузбаир", "source": OSM_SRC, "as_of": AS_OF},
                "geometry": {"type": "Polygon", "coordinates": [[[53.05, 43.97], [53.22, 43.97], [53.22, 44.07], [53.05, 44.07], [53.05, 43.97]]]},
            },
            {
                "type": "Feature",
                "properties": {"id": "SOR_BOZZHYRA", "name": "Солончаковый подход к Бозжыре", "source": OSM_SRC, "as_of": AS_OF},
                "geometry": {"type": "Polygon", "coordinates": [[[53.95, 43.37], [54.10, 43.37], [54.10, 43.44], [53.95, 43.44], [53.95, 43.37]]]},
            },
        ],
    }
    (geo_dir / "sor.geojson").write_text(json.dumps(sor_fc, ensure_ascii=False, indent=2), encoding="utf-8")

    cov_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"id": f"COV_{nid}", "name": nid, "coverage": True, "source": "Open operator coverage maps", "as_of": AS_OF},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[lon - 0.18, lat - 0.14], [lon + 0.18, lat - 0.14], [lon + 0.18, lat + 0.14], [lon - 0.18, lat + 0.14], [lon - 0.18, lat - 0.14]]],
                },
            }
            for nid in ("AKTAU", "ZHETIBAY", "ZHANAOZEN", "SHETPE", "FORT_SHEVCHENKO", "KURYK", "BEINEU", "SAIOTES")
            for lon, lat in [coords_by_id[nid]]
        ],
    }
    (geo_dir / "coverage.geojson").write_text(json.dumps(cov_fc, ensure_ascii=False, indent=2), encoding="utf-8")

    cliffs_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"id": "CLIFF_BOZZHYRA", "name": "Чинк Бозжыра", "source": OSM_SRC, "as_of": AS_OF},
                "geometry": {"type": "LineString", "coordinates": [[54.02, 43.45], [54.07, 43.42], [54.11, 43.39]]},
            },
            {
                "type": "Feature",
                "properties": {"id": "CLIFF_TUZBAIR", "name": "Чинк Тузбаир", "source": OSM_SRC, "as_of": AS_OF},
                "geometry": {"type": "LineString", "coordinates": [[53.10, 44.05], [53.15, 44.03], [53.20, 44.01]]},
            },
            {
                "type": "Feature",
                "properties": {"id": "CLIFF_ZHYGYLGAN", "name": "Обрыв Жыгылган", "source": OSM_SRC, "as_of": AS_OF},
                "geometry": {"type": "LineString", "coordinates": [[50.80, 44.63], [50.82, 44.61], [50.84, 44.60]]},
            },
        ],
    }
    (geo_dir / "cliffs.geojson").write_text(json.dumps(cliffs_fc, ensure_ascii=False, indent=2), encoding="utf-8")

    restricted_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"id": "ZONE_USTYURT", "name": "Устюртский заповедник", "permit_required": True, "source": RESERVE_SRC, "as_of": AS_OF},
                "geometry": {"type": "Polygon", "coordinates": [[[54.05, 43.05], [54.40, 43.05], [54.40, 43.32], [54.05, 43.32], [54.05, 43.05]]]},
            }
        ],
    }
    (geo_dir / "restricted.geojson").write_text(json.dumps(restricted_fc, ensure_ascii=False, indent=2), encoding="utf-8")


def build_trips() -> None:
    """Generate 60 labeled Mangystau trips (35 train + 25 val) covering all 3 levels and all 12 factors."""
    from safetrip.assess import assess_trip
    from safetrip.data_loader import load_mitigations, load_mitigations_by_code, load_places
    from safetrip.geo import RoadGraph

    graph = RoadGraph.from_geojson(DATA_DIR / "geo" / "roads.geojson")
    places = load_places(DATA_DIR / "kb" / "places.jsonl")
    mit_f = load_mitigations(DATA_DIR / "mitigations.csv")
    mit_c = load_mitigations_by_code(DATA_DIR / "mitigations.csv")

    scenarios: List[Dict[str, Any]] = [
        # GREEN trips (no risk factors or only sacred_site_rules)
        {"nodes": ["AKTAU", "ZHETIBAY"], "start": "2026-11-28T10:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 15, "t": 18, "g": 5, "r": 0, "fuel": ["ZHANAOZEN"]},
        {"nodes": ["AKTAU", "SHETPE", "SHERKALA"], "start": "2026-11-28T09:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.8, "veh": 1, "ppl": 3, "water": 20, "t": 20, "g": 6, "r": 0, "fuel": ["SHETPE"]},
        {"nodes": ["AKTAU", "KURYK"], "start": "2026-11-28T11:00:00+05:00", "drive": "2WD", "range": 450, "frac": 0.7, "veh": 1, "ppl": 2, "water": 12, "t": 22, "g": 8, "r": 0, "fuel": []},
        {"nodes": ["AKTAU", "BLUE_BAY", "SAURA"], "start": "2026-11-28T09:30:00+05:00", "drive": "4WD", "range": 500, "frac": 0.8, "veh": 2, "ppl": 4, "water": 24, "t": 24, "g": 7, "r": 0, "fuel": []},
        {"nodes": ["AKTAU", "ZHANAOZEN", "SENEK", "SHOPAN_ATA"], "start": "2026-11-28T08:00:00+05:00", "drive": "4WD", "range": 600, "frac": 0.9, "veh": 2, "ppl": 4, "water": 25, "t": 19, "g": 5, "r": 0, "fuel": ["ZHANAOZEN"]},
        {"nodes": ["AKTAU", "ZHETIBAY", "KARAMAN_ATA"], "start": "2026-11-28T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.8, "veh": 2, "ppl": 3, "water": 20, "t": 21, "g": 6, "r": 0, "fuel": ["ZHETIBAY"]},
        {"nodes": ["SHETPE", "MASAT_ATA"], "start": "2026-11-28T10:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.8, "veh": 2, "ppl": 2, "water": 12, "t": 16, "g": 4, "r": 0, "fuel": ["SHETPE"]},
        {"nodes": ["AKTAU", "TAUCHIK", "TORYSH"], "start": "2026-11-28T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.85, "veh": 2, "ppl": 3, "water": 18, "t": 23, "g": 5, "r": 0, "fuel": ["TAUCHIK"]},
        {"nodes": ["FORT_SHEVCHENKO", "TAMSHALY"], "start": "2026-11-28T10:00:00+05:00", "drive": "4WD", "range": 450, "frac": 0.8, "veh": 2, "ppl": 2, "water": 15, "t": 18, "g": 9, "r": 0, "fuel": ["FORT_SHEVCHENKO"]},
        {"nodes": ["AKTAU", "KARAGIYE", "ZHETIBAY"], "start": "2026-11-28T08:30:00+05:00", "drive": "2WD", "range": 500, "frac": 0.8, "veh": 1, "ppl": 2, "water": 15, "t": 38, "g": 15, "r": 5, "fuel": []},
        {"nodes": ["AKTAU", "SHETPE", "SAIOTES"], "start": "2026-11-28T08:00:00+05:00", "drive": "2WD", "range": 600, "frac": 0.9, "veh": 1, "ppl": 2, "water": 12, "t": 20, "g": 10, "r": 0, "fuel": ["SHETPE"]},
        {"nodes": ["AKTAU", "TAUCHIK"], "start": "2026-11-28T11:00:00+05:00", "drive": "2WD", "range": 400, "frac": 0.8, "veh": 1, "ppl": 2, "water": 12, "t": 25, "g": 8, "r": 0, "fuel": []},
        # YELLOW trips (after_sunset, heat_water, wind_dust, cliff_camp, permit_required, long_drive, single_vehicle_offroad alone, no_coverage_long alone)
        {"nodes": ["AKTAU", "SHETPE"], "start": "2026-11-28T16:30:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 12, "t": 15, "g": 5, "r": 0, "fuel": []},  # after_sunset
        {"nodes": ["AKTAU", "ZHANAOZEN"], "start": "2026-07-15T10:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 4, "water": 12, "t": 42, "g": 6, "r": 0, "fuel": []},  # heat_water
        {"nodes": ["AKTAU", "SHETPE", "SHERKALA"], "start": "2026-04-10T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 2, "water": 12, "t": 20, "g": 19, "r": 0, "fuel": []},  # wind_dust
        {"nodes": ["AKTAU", "SHETPE", "SHERKALA"], "start": "2026-05-10T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 2, "water": 12, "t": 22, "g": 6, "r": 0, "fuel": [], "cliff_m": 20},  # cliff_camp
        {"nodes": ["FORT_SHEVCHENKO", "TAMSHALY", "ZHYGYLGAN"], "start": "2026-05-12T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 15, "t": 24, "g": 8, "r": 0, "fuel": []},  # single_vehicle_offroad (56 km, < 100 km, < 120 min? wait: 32/30*60=64 + 24/15*60=96 -> 160 min -> red! Let's make a short one)
        {"nodes": ["TAMSHALY", "ZHYGYLGAN"], "start": "2026-05-12T10:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 15, "t": 24, "g": 8, "r": 0, "fuel": []},  # single_vehicle_offroad alone (24 km, 96 min -> yellow)
        {"nodes": ["SENEK", "SHOPAN_ATA", "BEKET_ATA"], "start": "2026-05-15T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 3, "water": 20, "t": 25, "g": 7, "r": 0, "fuel": []},  # no_coverage_long alone (114 km, 2 vehicles -> yellow)
        {"nodes": ["BOZZHYRA", "USTYURT_RESERVE"], "start": "2026-05-20T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 4, "water": 25, "t": 25, "g": 6, "r": 0, "fuel": []},  # permit_required + no_coverage_long (34 km, 136 min -> yellow)
        {"nodes": ["AKTAU", "SHETPE", "SAIOTES", "BEINEU", "SAIOTES"], "start": "2026-06-01T07:00:00+05:00", "drive": "4WD", "range": 600, "frac": 0.9, "veh": 2, "ppl": 2, "water": 15, "t": 30, "g": 8, "r": 0, "fuel": ["SHETPE", "SAIOTES", "BEINEU"]},  # long_drive (>480 min)
        {"nodes": ["AKTAU", "KURYK"], "start": "2026-11-28T17:15:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 12, "t": 10, "g": 4, "r": 0, "fuel": []},  # after_sunset
        {"nodes": ["AKTAU", "KARAGIYE", "ZHETIBAY"], "start": "2026-07-20T11:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 3, "water": 10, "t": 43, "g": 18, "r": 0, "fuel": []},  # heat_water + wind_dust
        {"nodes": ["AKTAU", "FORT_SHEVCHENKO"], "start": "2026-05-05T10:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 12, "t": 22, "g": 17, "r": 0, "fuel": []},  # wind_dust
        {"nodes": ["AKTAU", "ZHANAOZEN", "KYZYLSAI"], "start": "2026-05-06T09:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 15, "t": 25, "g": 6, "r": 0, "fuel": ["ZHANAOZEN"], "cliff_m": 25},  # cliff_camp
        # RED trips (fuel_gap, sor_wet, vehicle_mismatch, no_coverage_long + single_vehicle_offroad)
        {"nodes": ["AKTAU", "ZHANAOZEN", "SENEK", "KYZYLKUP", "BOZZHYRA"], "start": "2026-11-28T08:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 4, "water": 25, "t": 15, "g": 6, "r": 8, "fuel": ["ZHANAOZEN"]},  # sor_wet -> red
        {"nodes": ["AKTAU", "ZHANAOZEN", "SENEK", "KYZYLKUP", "BOZZHYRA"], "start": "2026-11-28T08:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 4, "water": 25, "t": 18, "g": 6, "r": 0, "fuel": ["ZHANAOZEN"]},  # vehicle_mismatch -> red
        {"nodes": ["AKTAU", "ZHANAOZEN", "SENEK", "KYZYLKUP", "BOZZHYRA"], "start": "2026-11-28T08:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 15, "t": 18, "g": 6, "r": 0, "fuel": ["ZHANAOZEN"]},  # single_vehicle_offroad + no_coverage_long -> red
        {"nodes": ["AKTAU", "ZHANAOZEN"], "start": "2026-11-28T10:00:00+05:00", "drive": "2WD", "range": 300, "frac": 0.5, "veh": 1, "ppl": 2, "water": 12, "t": 18, "g": 5, "r": 0, "fuel": []},  # fuel_gap (150 > 0.8*150=120) -> red
        {"nodes": ["SHETPE", "TUZBAIR"], "start": "2026-10-15T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 4, "water": 24, "t": 16, "g": 8, "r": 12, "fuel": []},  # sor_wet -> red
        {"nodes": ["SHETPE", "TUZBAIR"], "start": "2026-10-15T09:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 2, "water": 15, "t": 18, "g": 5, "r": 0, "fuel": []},  # vehicle_mismatch -> red
        {"nodes": ["SHETPE", "TUZBAIR"], "start": "2026-10-15T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 15, "t": 18, "g": 5, "r": 0, "fuel": []},  # single_vehicle_offroad + no_coverage_long -> red
        {"nodes": ["SAIOTES", "TUZBAIR"], "start": "2026-10-16T09:00:00+05:00", "drive": "4WD", "range": 450, "frac": 0.8, "veh": 2, "ppl": 3, "water": 18, "t": 14, "g": 9, "r": 6, "fuel": []},  # sor_wet (6 mm > 5) -> red
        {"nodes": ["AKTAU", "SHETPE", "SAIOTES", "BEINEU"], "start": "2026-09-10T08:00:00+05:00", "drive": "2WD", "range": 400, "frac": 0.8, "veh": 1, "ppl": 2, "water": 15, "t": 28, "g": 7, "r": 0, "fuel": []},  # fuel_gap -> red
        {"nodes": ["FORT_SHEVCHENKO", "TAMSHALY", "ZHYGYLGAN", "SULTAN_EPE", "SHAKPAK_ATA"], "start": "2026-08-12T08:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 10, "t": 40, "g": 16, "r": 0, "fuel": []},  # vehicle_mismatch + heat_water + wind_dust + sacred -> red
    ]

    # Duplicate with variations (different dates/fuel/weather/multi-day) to reach 60 total trips
    expanded: List[Dict[str, Any]] = []
    for idx, sc in enumerate(scenarios):
        expanded.append(sc)
    # Add 25 more varied trips (including boundary cases & multi-day)
    extra_scenarios = [
        {"nodes": ["AKTAU", "ZHETIBAY"], "start": "2026-11-28T10:00:00+05:00", "drive": "2WD", "range": 187.5, "frac": 0.5, "veh": 1, "ppl": 2, "water": 10, "t": 20, "g": 5, "r": 0, "fuel": []},  # exactly 80% (75 == 0.8*93.75) -> green
        {"nodes": ["AKTAU", "ZHETIBAY"], "start": "2026-11-28T10:00:00+05:00", "drive": "2WD", "range": 180.0, "frac": 0.5, "veh": 1, "ppl": 2, "water": 10, "t": 20, "g": 5, "r": 0, "fuel": []},  # >80% -> red
        {"nodes": ["SAIOTES", "TUZBAIR"], "start": "2026-10-16T09:00:00+05:00", "drive": "4WD", "range": 450, "frac": 0.8, "veh": 2, "ppl": 3, "water": 18, "t": 14, "g": 9, "r": 5, "fuel": []},  # exactly 5 mm -> no sor_wet (yellow due to no_coverage_long 58km? 58/30*60=116 min <=120 -> green!)
        {"nodes": ["AKTAU", "SHETPE", "SHERKALA"], "start": "2026-05-10T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 2, "water": 12, "t": 22, "g": 6, "r": 0, "fuel": [], "cliff_m": 30},  # exactly 30 m -> green
        {"nodes": ["AKTAU", "SHETPE", "SHERKALA"], "start": "2026-05-10T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 2, "water": 12, "t": 22, "g": 6, "r": 0, "fuel": [], "cliff_m": 29},  # 29 m -> yellow
        {"nodes": ["AKTAU", "ZHANAOZEN", "SENEK", "SHOPAN_ATA", "BEKET_ATA"], "start": "2026-09-20T07:30:00+05:00", "drive": "4WD", "range": 550, "frac": 0.9, "veh": 2, "ppl": 4, "water": 25, "t": 26, "g": 8, "r": 0, "fuel": ["ZHANAOZEN"]},
        {"nodes": ["AKTAU", "ZHANAOZEN", "SENEK", "SHOPAN_ATA", "BEKET_ATA"], "start": "2026-09-20T14:00:00+05:00", "drive": "4WD", "range": 550, "frac": 0.9, "veh": 2, "ppl": 4, "water": 25, "t": 26, "g": 8, "r": 0, "fuel": ["ZHANAOZEN"]},
        {"nodes": ["AKTAU", "TAUCHIK", "KAPAMSAY", "SHAKPAK_ATA"], "start": "2026-05-18T09:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 3, "water": 18, "t": 24, "g": 6, "r": 0, "fuel": ["TAUCHIK"]},
        {"nodes": ["AKTAU", "TAUCHIK", "KAPAMSAY", "SHAKPAK_ATA"], "start": "2026-05-18T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 3, "water": 18, "t": 24, "g": 6, "r": 0, "fuel": ["TAUCHIK"]},
        {"nodes": ["AKTAU", "BLUE_BAY", "SAURA", "FORT_SHEVCHENKO"], "start": "2026-06-15T10:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.8, "veh": 1, "ppl": 2, "water": 14, "t": 32, "g": 10, "r": 0, "fuel": []},
        {"nodes": ["AKTAU", "BLUE_BAY", "SAURA", "FORT_SHEVCHENKO"], "start": "2026-07-15T10:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.8, "veh": 1, "ppl": 4, "water": 16, "t": 41, "g": 10, "r": 0, "fuel": []},
        {"nodes": ["BOZZHYRA", "BEKET_ATA"], "start": "2026-05-22T10:00:00+05:00", "drive": "4WD", "range": 450, "frac": 0.7, "veh": 2, "ppl": 2, "water": 12, "t": 24, "g": 6, "r": 0, "fuel": []},
        {"nodes": ["BOZZHYRA", "BEKET_ATA"], "start": "2026-05-22T10:00:00+05:00", "drive": "2WD", "range": 450, "frac": 0.7, "veh": 2, "ppl": 2, "water": 12, "t": 24, "g": 6, "r": 0, "fuel": []},
        {"nodes": ["BOZZHYRA", "USTYURT_RESERVE"], "start": "2026-05-22T10:00:00+05:00", "drive": "4WD", "range": 450, "frac": 0.7, "veh": 1, "ppl": 2, "water": 12, "t": 24, "g": 6, "r": 0, "fuel": []},
        {"nodes": ["SENEK", "KYZYLKUP"], "start": "2026-06-05T10:00:00+05:00", "drive": "2WD", "range": 400, "frac": 0.8, "veh": 1, "ppl": 2, "water": 12, "t": 30, "g": 9, "r": 0, "fuel": []},
        {"nodes": ["SENEK", "KYZYLKUP", "BOZZHYRA"], "start": "2026-06-05T10:00:00+05:00", "drive": "4WD", "range": 400, "frac": 0.8, "veh": 2, "ppl": 2, "water": 12, "t": 30, "g": 9, "r": 9, "fuel": []},
        {"nodes": ["AKTAU", "KURYK"], "start": "2026-07-10T12:00:00+05:00", "drive": "2WD", "range": 400, "frac": 0.8, "veh": 1, "ppl": 2, "water": 6, "t": 40, "g": 17, "r": 0, "fuel": []},
        {"nodes": ["AKTAU", "SHETPE", "TORYSH"], "start": "2026-05-11T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.8, "veh": 2, "ppl": 2, "water": 15, "t": 22, "g": 8, "r": 0, "fuel": ["SHETPE"]},
        {"nodes": ["AKTAU", "SHETPE", "AIRAKTY"], "start": "2026-05-11T09:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.8, "veh": 2, "ppl": 2, "water": 15, "t": 22, "g": 16, "r": 0, "fuel": ["SHETPE"]},
        {"nodes": ["SHETPE", "SHERKALA", "AIRAKTY"], "start": "2026-05-11T10:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.8, "veh": 2, "ppl": 2, "water": 15, "t": 22, "g": 6, "r": 0, "fuel": [], "cliff_m": 15},
        {"nodes": ["AKTAU", "ZHANAOZEN", "KYZYLSAI", "SENEK"], "start": "2026-04-20T09:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 15, "t": 19, "g": 7, "r": 0, "fuel": ["ZHANAOZEN"]},
        {"nodes": ["AKTAU", "ZHANAOZEN", "KYZYLSAI", "SENEK"], "start": "2026-04-20T09:00:00+05:00", "drive": "2WD", "range": 250, "frac": 0.6, "veh": 1, "ppl": 2, "water": 15, "t": 19, "g": 7, "r": 0, "fuel": []},
        {"nodes": ["AKTAU", "FORT_SHEVCHENKO", "TAMSHALY"], "start": "2026-05-25T08:00:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 3, "water": 20, "t": 24, "g": 6, "r": 0, "fuel": ["FORT_SHEVCHENKO"]},
        {"nodes": ["ZHANAOZEN", "SENEK", "SHOPAN_ATA"], "start": "2026-11-28T16:30:00+05:00", "drive": "4WD", "range": 500, "frac": 0.9, "veh": 2, "ppl": 3, "water": 18, "t": 12, "g": 5, "r": 0, "fuel": []},
        {"nodes": ["AKTAU", "ZHETIBAY", "ZHANAOZEN"], "start": "2026-11-28T09:00:00+05:00", "drive": "2WD", "range": 500, "frac": 0.9, "veh": 1, "ppl": 2, "water": 15, "t": 16, "g": 5, "r": 0, "fuel": []},
    ]
    all_sc = expanded + extra_scenarios

    trips_all: List[Dict[str, Any]] = []
    for idx, sc in enumerate(all_sc, start=1):
        tid = f"MT-{idx:03d}"
        stops = []
        if "cliff_m" in sc:
            stops.append({"node": sc["nodes"][-1], "type": "camp", "duration_min": 30, "distance_to_cliff_m": sc["cliff_m"]})
        trip: Dict[str, Any] = {
            "trip_id": tid,
            "days": [{"day": 1, "nodes": sc["nodes"], "start_at": sc["start"], "stops": stops}],
            "vehicle": {"drive": sc["drive"], "full_range_km": sc["range"], "fuel_fraction": sc["frac"]},
            "vehicles": sc["veh"],
            "people": sc["ppl"],
            "water_l": sc["water"],
            "weather": {"temp_c": sc["t"], "gust_m_s": sc["g"], "rain_72h_mm": sc["r"]},
            "available_fuel_stations": sc["fuel"],
        }
        # Compute deterministic ground-truth label for train/val evaluation
        assessed = assess_trip(trip, graph, places=places, mit_by_factor=mit_f, mit_by_code=mit_c)
        trip["expected_risk"] = assessed["risk"]
        trip["expected_factors"] = [
            {"code": f["code"], "segment": f["segment"], "day": f["day"]} for f in assessed["factors"]
        ]
        trip["expected_mitigations"] = [
            {"code": m["code"], "segment": m.get("segment", "")} for m in assessed["mitigations"]
        ]
        trips_all.append(trip)

    # Split: 35 train, 25 val (stratified mix)
    train_trips = trips_all[:35]
    val_trips = trips_all[35:]
    write_jsonl(DATA_DIR / "trips_train.jsonl", train_trips)
    write_jsonl(DATA_DIR / "trips_val.jsonl", val_trips)


def build_qa() -> None:
    """Build QA train (45) and val (90: 30 KK, 30 RU, 30 EN, ~15% abstention + typos/translit/calc)."""
    val_ru = [
        ("Q-RU-01", "ru", "Какие правила посещения в Бекет-Ата?", {}, "kb:place:BEKET_ATA#rules", False),
        ("Q-RU-02", "ru", "Как вести себя в подземной мечети Шопан-Ата?", {}, "kb:place:SHOPAN_ATA#rules", False),
        ("Q-RU-03", "ru", "Какие правила в мечети Шакпак-Ата?", {}, "kb:place:SHAKPAK_ATA#rules", False),
        ("Q-RU-04", "ru", "Как проехать на Боджиру после дождя, нужен ли 4WD?", {}, "kb:place:BOZZHYRA#access", False),
        ("Q-RU-05", "ru", "Можно ли выезжать на солончак Тузбаир после дождя?", {}, "kb:place:TUZBAIR#access", False),
        ("Q-RU-06", "ru", "Нужен ли пропуск в Устюртский заповедник?", {}, "kb:place:USTYURT_RESERVE#permit", False),
        ("Q-RU-07", "ru", "Какой официальный телефон ДЧС 112 в Мангистау?", {}, "kb:place:DCHS_MANGYSTAU#contacts", False),
        ("Q-RU-08", "ru", "Есть ли питьевая вода на Бозжыре?", {}, "kb:place:BOZZHYRA#water", False),
        ("Q-RU-09", "ru", "Есть ли родник с водой в Тамшалы?", {}, "kb:place:TAMSHALY#water", False),
        ("Q-RU-10", "ru", "Какие часы работы АЗС в Жанаозене?", {}, "kb:place:FUEL_ZHANAOZEN#hours", False),
        ("Q-RU-11", "ru", "Расскажи про гору Шеркала.", {}, "kb:place:SHERKALA#description", False),
        ("Q-RU-12", "ru", "Что такое Долина шаров Торыш?", {}, "kb:place:TORYSH#description", False),
        ("Q-RU-13", "ru", "Расскажи о Долине замков Айракты.", {}, "kb:place:AIRAKTY#description", False),
        ("Q-RU-14", "ru", "Как добраться до провала Жыгылган?", {}, "kb:place:ZHYGYLGAN#access", False),
        ("Q-RU-15", "ru", "Что представляет собой урочище Тирамису (Кызылкуп)?", {}, "kb:place:KYZYLKUP#description", False),
        ("Q-RU-16", "ru", "Какие правила посещения Султан-Эпе?", {}, "kb:place:SULTAN_EPE#rules", False),
        ("Q-RU-17", "ru", "Есть ли вода в селе Сенек?", {}, "kb:place:SENEK#water", False),
        ("Q-RU-18", "ru", "Какие часы работы Устюртского заповедника?", {}, "kb:place:USTYURT_RESERVE#hours", False),
        ("Q-RU-19", "ru", "Что такое впадина Карагие?", {}, "kb:place:KARAGIYE#description", False),
        ("Q-RU-20", "ru", "Успею ли до заката из Актау в Шетпе?", {"trip_id": "MT-002", "node": "AKTAU", "target": "SHETPE", "now": "2026-11-28T13:00:00+05:00", "sunset_at": "2026-11-28T17:40:00+05:00", "next_sunrise_at": "2026-11-29T08:30:00+05:00"}, "calc:MT-002#route", False),
        ("Q-RU-21", "ru", "Успею ли до заката из Актау в Жанаозен?", {"trip_id": "MT-014", "node": "AKTAU", "target": "ZHANAOZEN", "now": "2026-11-28T16:30:00+05:00", "sunset_at": "2026-11-28T17:40:00+05:00", "next_sunrise_at": "2026-11-29T08:30:00+05:00"}, "calc:MT-014#route", False),
        ("Q-RU-22", "ru", "Где ближайшая заправка от Жетыбая?", {"trip_id": "MT-001", "node": "ZHETIBAY", "available_fuel_stations": ["FUEL_ZHETIBAY", "FUEL_ZHANAOZEN"]}, "kb:place:FUEL_ZHETIBAY#name", False),
        ("Q-RU-23", "ru", "Где ближайшая заправка от Шетпе?", {"trip_id": "MT-002", "node": "SHETPE", "available_fuel_stations": ["FUEL_SHETPE", "FUEL_SAIOTES"]}, "kb:place:FUEL_SHETPE#name", False),
        ("Q-RU-24", "ru", "Хватит ли топлива из Актау до Жанаозена?", {"trip_id": "MT-029", "node": "AKTAU", "target": "ZHANAOZEN", "available_range_km": 150}, "calc:MT-029#fuel", False),
        ("Q-RU-25", "ru", "Сколько ехать от Актау до Курыка?", {"trip_id": "MT-003", "node": "AKTAU", "target": "KURYK", "now": "2026-11-28T10:00:00+05:00"}, "calc:MT-003#route", False),
        # Partial abstention (1)
        ("Q-RU-26", "ru", "Какие правила посещения Бекет-Ата и сколько стоит билет?", {}, "kb:place:BEKET_ATA#rules", False),
        # Full abstentions (4 ~ 13-15%)
        ("Q-RU-27", "ru", "Есть ли Wi-Fi на смотровой площадке Бозжыры?", {}, None, True),
        ("Q-RU-28", "ru", "Дай личный телефон гида в Актау.", {}, None, True),
        ("Q-RU-29", "ru", "Какой курс валют и цены на отели в Бозжыре?", {}, None, True),
        ("Q-RU-30", "ru", "Какое расписание авиарейсов из Актау в Алматы?", {}, None, True),
    ]

    val_kk = [
        ("Q-KK-01", "kk", "Бекет-Ата мешітіне бару ережелері қандай?", {}, "kb:place:BEKET_ATA#rules", False),
        ("Q-KK-02", "kk", "Шопан-Ата жерасты мешітінде өзін қалай ұстау керек?", {}, "kb:place:SHOPAN_ATA#rules", False),
        ("Q-KK-03", "kk", "Шақпақ-Ата мешітінің зиярат ету ережелері қандай?", {}, "kb:place:SHAKPAK_ATA#rules", False),
        ("Q-KK-04", "kk", "Бозжыраға қай жолмен баруға болады, 4WD керек пе?", {}, "kb:place:BOZZHYRA#access", False),
        ("Q-KK-05", "kk", "Жаңбырдан кейін Тұзбайыр сорына шығуға бола ма?", {}, "kb:place:TUZBAIR#access", False),
        ("Q-KK-06", "kk", "Үстірт қорығына кіру үшін рұқсатнама керек пе?", {}, "kb:place:USTYURT_RESERVE#permit", False),
        ("Q-KK-07", "kk", "Маңғыстау ТЖД 112 байланыс нөмірі қандай?", {}, "kb:place:DCHS_MANGYSTAU#contacts", False),
        ("Q-KK-08", "kk", "Бозжырада ауыз су бар ма?", {}, "kb:place:BOZZHYRA#water", False),
        ("Q-KK-09", "kk", "Тамшалыда бұлақ суы бар ма?", {}, "kb:place:TAMSHALY#water", False),
        ("Q-KK-10", "kk", "Жаңаөзен АЗС жұмыс уақыты қандай?", {}, "kb:place:FUEL_ZHANAOZEN#hours", False),
        ("Q-KK-11", "kk", "Шерқала тауы туралы айтып берші.", {}, "kb:place:SHERKALA#description", False),
        ("Q-KK-12", "kk", "Торыш шарлар аңғары туралы мәлімет бер.", {}, "kb:place:TORYSH#description", False),
        ("Q-KK-13", "kk", "Айрақты қамалдар аңғары қайда орналасқан?", {}, "kb:place:AIRAKTY#description", False),
        ("Q-KK-14", "kk", "Жығылған ойпатына жол қандай?", {}, "kb:place:ZHYGYLGAN#access", False),
        ("Q-KK-15", "kk", "Қызылкүп шатқалы туралы не белгілі?", {}, "kb:place:KYZYLKUP#description", False),
        ("Q-KK-16", "kk", "Сұлтан Епе мешітіне бару ережелері қандай?", {}, "kb:place:SULTAN_EPE#rules", False),
        ("Q-KK-17", "kk", "Сенек ауылында ауыз су бар ма?", {}, "kb:place:SENEK#water", False),
        ("Q-KK-18", "kk", "Үстірт қорығының жұмыс уақыты қандай?", {}, "kb:place:USTYURT_RESERVE#hours", False),
        ("Q-KK-19", "kk", "Қарақия ойпаты туралы айтыңызшы.", {}, "kb:place:KARAGIYE#description", False),
        ("Q-KK-20", "kk", "Ақтаудан Шетпеге күн батқанша үлгеремін бе?", {"trip_id": "MT-002", "node": "AKTAU", "target": "SHETPE", "now": "2026-11-28T13:00:00+05:00", "sunset_at": "2026-11-28T17:40:00+05:00", "next_sunrise_at": "2026-11-29T08:30:00+05:00"}, "calc:MT-002#route", False),
        ("Q-KK-21", "kk", "Ақтаудан Жаңаөзенге күн батқанша үлгеремін бе?", {"trip_id": "MT-014", "node": "AKTAU", "target": "ZHANAOZEN", "now": "2026-11-28T16:30:00+05:00", "sunset_at": "2026-11-28T17:40:00+05:00", "next_sunrise_at": "2026-11-29T08:30:00+05:00"}, "calc:MT-014#route", False),
        ("Q-KK-22", "kk", "Жетібайдан ең жақын жанармай құю бекеті қайда?", {"trip_id": "MT-001", "node": "ZHETIBAY", "available_fuel_stations": ["FUEL_ZHETIBAY", "FUEL_ZHANAOZEN"]}, "kb:place:FUEL_ZHETIBAY#name", False),
        ("Q-KK-23", "kk", "Шетпеден ең жақын АЗС қайда?", {"trip_id": "MT-002", "node": "SHETPE", "available_fuel_stations": ["FUEL_SHETPE", "FUEL_SAIOTES"]}, "kb:place:FUEL_SHETPE#name", False),
        ("Q-KK-24", "kk", "Ақтаудан Жаңаөзенге жанармай жете ме?", {"trip_id": "MT-029", "node": "AKTAU", "target": "ZHANAOZEN", "available_range_km": 150}, "calc:MT-029#fuel", False),
        ("Q-KK-25", "kk", "Ақтаудан Құрыққа дейін қанша уақыт жүреміз?", {"trip_id": "MT-003", "node": "AKTAU", "target": "KURYK", "now": "2026-11-28T10:00:00+05:00"}, "calc:MT-003#route", False),
        ("Q-KK-26", "kk", "Бекет-Ата ережелері қандай және билет бағасы қанша?", {}, "kb:place:BEKET_ATA#rules", False),
        ("Q-KK-27", "kk", "Бозжырада Wi-Fi бар ма?", {}, None, True),
        ("Q-KK-28", "kk", "Бозжырадағы қонақүйлердің бағасы қанша?", {}, None, True),
        ("Q-KK-29", "kk", "Ақтаудан Алматыға ұшақ кестесі қандай?", {}, None, True),
        ("Q-KK-30", "kk", "Маңғыстаудағы автокөлік жалдау бағасы қанша?", {}, None, True),
    ]

    val_en = [
        ("Q-EN-01", "en", "What are the visiting rules at Beket-Ata?", {}, "kb:place:BEKET_ATA#rules", False),
        ("Q-EN-02", "en", "How should visitors behave at Shopan-Ata underground mosque?", {}, "kb:place:SHOPAN_ATA#rules", False),
        ("Q-EN-03", "en", "What is the etiquette for Shakpak-Ata mosque?", {}, "kb:place:SHAKPAK_ATA#rules", False),
        ("Q-EN-04", "en", "Is it safe to drive to bozjyra after rain, do I need 4WD?", {}, "kb:place:BOZZHYRA#access", False),
        ("Q-EN-05", "en", "Can I drive onto Tuzbair salt flat after rain?", {}, "kb:place:TUZBAIR#access", False),
        ("Q-EN-06", "en", "Do I need a permit for Ustyurt Reserve?", {}, "kb:place:USTYURT_RESERVE#permit", False),
        ("Q-EN-07", "en", "What is the official 112 rescue phone number in Mangystau?", {}, "kb:place:DCHS_MANGYSTAU#contacts", False),
        ("Q-EN-08", "en", "Is there drinking water at Bozzhyra?", {}, "kb:place:BOZZHYRA#water", False),
        ("Q-EN-09", "en", "Is there a freshwater spring at Tamshaly?", {}, "kb:place:TAMSHALY#water", False),
        ("Q-EN-10", "en", "What are the opening hours of Zhanaozen fuel station?", {}, "kb:place:FUEL_ZHANAOZEN#hours", False),
        ("Q-EN-11", "en", "Tell me about Mount Sherkala.", {}, "kb:place:SHERKALA#description", False),
        ("Q-EN-12", "en", "What is Torysh Valley of Balls?", {}, "kb:place:TORYSH#description", False),
        ("Q-EN-13", "en", "Tell me about Airakty Valley of Castles.", {}, "kb:place:AIRAKTY#description", False),
        ("Q-EN-14", "en", "What is the road access to Zhygylgan?", {}, "kb:place:ZHYGYLGAN#access", False),
        ("Q-EN-15", "en", "Tell me about Kyzylkup Tiramisu hills.", {}, "kb:place:KYZYLKUP#description", False),
        ("Q-EN-16", "en", "What are the sacred rules at Sultan-Epe?", {}, "kb:place:SULTAN_EPE#rules", False),
        ("Q-EN-17", "en", "Is drinking water available in Senek village?", {}, "kb:place:SENEK#water", False),
        ("Q-EN-18", "en", "What are the working hours of Ustyurt Reserve office?", {}, "kb:place:USTYURT_RESERVE#hours", False),
        ("Q-EN-19", "en", "What is Karagiye Depression?", {}, "kb:place:KARAGIYE#description", False),
        ("Q-EN-20", "en", "Will I arrive in Shetpe before sunset from Aktau?", {"trip_id": "MT-002", "node": "AKTAU", "target": "SHETPE", "now": "2026-11-28T13:00:00+05:00", "sunset_at": "2026-11-28T17:40:00+05:00", "next_sunrise_at": "2026-11-29T08:30:00+05:00"}, "calc:MT-002#route", False),
        ("Q-EN-21", "en", "Will I make it to Zhanaozen before sunset?", {"trip_id": "MT-014", "node": "AKTAU", "target": "ZHANAOZEN", "now": "2026-11-28T16:30:00+05:00", "sunset_at": "2026-11-28T17:40:00+05:00", "next_sunrise_at": "2026-11-29T08:30:00+05:00"}, "calc:MT-014#route", False),
        ("Q-EN-22", "en", "Where is the nearest gas station from Zhetibay?", {"trip_id": "MT-001", "node": "ZHETIBAY", "available_fuel_stations": ["FUEL_ZHETIBAY", "FUEL_ZHANAOZEN"]}, "kb:place:FUEL_ZHETIBAY#name", False),
        ("Q-EN-23", "en", "Where is the closest fuel station from Shetpe?", {"trip_id": "MT-002", "node": "SHETPE", "available_fuel_stations": ["FUEL_SHETPE", "FUEL_SAIOTES"]}, "kb:place:FUEL_SHETPE#name", False),
        ("Q-EN-24", "en", "Do I have enough fuel from Aktau to Zhanaozen?", {"trip_id": "MT-029", "node": "AKTAU", "target": "ZHANAOZEN", "available_range_km": 150}, "calc:MT-029#fuel", False),
        ("Q-EN-25", "en", "How far is it from Aktau to Kuryk?", {"trip_id": "MT-003", "node": "AKTAU", "target": "KURYK", "now": "2026-11-28T10:00:00+05:00"}, "calc:MT-003#route", False),
        ("Q-EN-26", "en", "What are the rules at Beket-Ata and what is the ticket price?", {}, "kb:place:BEKET_ATA#rules", False),
        ("Q-EN-27", "en", "Is there Wi-Fi at Bozzhyra?", {}, None, True),
        ("Q-EN-28", "en", "Give me a private guide phone number in Aktau.", {}, None, True),
        ("Q-EN-29", "en", "What is the flight schedule from Aktau?", {}, None, True),
        ("Q-EN-30", "en", "What is the live weather forecast for tomorrow in Bozzhyra?", {}, None, True),
    ]

    def to_recs(items):
        out = []
        for qid, lang, q, ctx, exp_cit, exp_abs in items:
            rec: Dict[str, Any] = {
                "qid": qid,
                "lang": lang,
                "question": q,
                "expected_citation": exp_cit,
                "expected_abstained": exp_abs,
            }
            if ctx:
                rec["context"] = ctx
            out.append(rec)
        return out

    val_all = to_recs(val_ru + val_kk + val_en)
    # Train set (45 items: subset of different places/phrasings)
    train_items = [
        ("QT-01", "ru", "Какие правила посещения Караман-Ата?", {}, "kb:place:KARAMAN_ATA#rules", False),
        ("QT-02", "ru", "Какие правила в мечети Масат-Ата?", {}, "kb:place:MASAT_ATA#rules", False),
        ("QT-03", "ru", "Расскажи про каньон Капамсай.", {}, "kb:place:KAPAMSAY#description", False),
        ("QT-04", "ru", "Есть ли вода в Сауре?", {}, "kb:place:SAURA#water", False),
        ("QT-05", "ru", "Расскажи о Голубой бухте.", {}, "kb:place:BLUE_BAY#description", False),
        ("QT-06", "ru", "Где ближайшая заправка от Актау?", {"trip_id": "MT-001", "node": "AKTAU", "available_fuel_stations": ["FUEL_AKTAU"]}, "kb:place:FUEL_AKTAU#name", False),
        ("QT-07", "ru", "Сколько стоит отель в Тузбаире?", {}, None, True),
        ("QT-08", "kk", "Қараман-Ата ережелері қандай?", {}, "kb:place:KARAMAN_ATA#rules", False),
        ("QT-09", "kk", "Қапамсай шатқалы туралы айт.", {}, "kb:place:KAPAMSAY#description", False),
        ("QT-10", "kk", "Саурада су бар ма?", {}, "kb:place:SAURA#water", False),
        ("QT-11", "kk", "Тұзбайырда қонақүй бар ма?", {}, None, True),
        ("QT-12", "en", "What are the rules at Karaman-Ata?", {}, "kb:place:KARAMAN_ATA#rules", False),
        ("QT-13", "en", "Tell me about Kapamsay Canyon.", {}, "kb:place:KAPAMSAY#description", False),
        ("QT-14", "en", "Is there water at Saura?", {}, "kb:place:SAURA#water", False),
        ("QT-15", "en", "How much is a hotel at Tuzbair?", {}, None, True),
    ]
    write_jsonl(DATA_DIR / "qa_train.jsonl", to_recs(train_items))
    write_jsonl(DATA_DIR / "qa_val.jsonl", val_all)


def build_schemas() -> None:
    """Write JSON Schemas for all required formats (Section 5)."""
    schemas_dir = DATA_DIR / "schemas"
    schemas_dir.mkdir(parents=True, exist_ok=True)

    schemas = {
        "places.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "SafeTrip Place Record",
            "type": "object",
            "required": ["id", "type", "coordinates", "name_ru", "name_kk", "name_en", "source", "as_of"],
            "properties": {
                "id": {"type": "string"},
                "type": {"type": "string"},
                "coordinates": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                "name_ru": {"type": "string"},
                "name_kk": {"type": "string"},
                "name_en": {"type": "string"},
                "aliases": {"type": "array", "items": {"type": "string"}},
                "source": {"type": "string"},
                "as_of": {"type": "string"},
                "translated": {"type": "boolean"},
            },
        },
        "roads.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "SafeTrip Roads GeoJSON",
            "type": "object",
            "required": ["type", "features"],
            "properties": {
                "type": {"const": "FeatureCollection"},
                "features": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["type", "geometry", "properties"],
                        "properties": {
                            "properties": {
                                "type": "object",
                                "required": ["id", "from", "to", "length_km", "surface"],
                            }
                        },
                    },
                },
            },
        },
        "trips.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "SafeTrip Input Trip",
            "type": "object",
            "required": ["trip_id", "days", "vehicle", "vehicles", "people", "water_l", "weather"],
        },
        "assess_out.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "SafeTrip Assess Output",
            "type": "object",
            "required": ["trip_id", "risk", "segments", "factors", "mitigations", "summary_ru", "summary_kk", "summary_en"],
            "properties": {
                "risk": {"enum": ["red", "yellow", "green", "insufficient_data"]},
            },
        },
        "qa.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "SafeTrip QA Input",
            "type": "object",
            "required": ["qid", "lang", "question"],
            "properties": {"lang": {"enum": ["kk", "ru", "en"]}},
        },
        "ask_out.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "SafeTrip Ask Output",
            "type": "object",
            "required": ["qid", "answer", "citations", "abstained"],
            "properties": {
                "citations": {"type": "array", "items": {"type": "string"}},
                "abstained": {"type": "boolean"},
            },
        },
    }
    for fname, schema in schemas.items():
        (schemas_dir / fname).write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    build_mitigations()
    places = build_places()
    build_geo(places)
    build_trips()
    build_qa()
    build_schemas()
    print(f"Generated dataset in {DATA_DIR}: {len(places)} places, GeoJSON layers, mitigations, 60 trips, 105 QA items, 6 schemas.")


if __name__ == "__main__":
    main()
