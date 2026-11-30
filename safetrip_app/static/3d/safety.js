// SafeTrip · безопасность: «После дождя», «Перед выездом», «Человек пропал» (зона поиска → облёт → пакет спасателям),
// периметры и знаки опасности в 3D/VR, демо-сценарий для жюри. Всё офлайн.
// Тексты правил — только из найденных источников (ДЧС, egov.kz, администрация парка); где источника нет — так и сказано.
import qrcode from './vendor/qrcode.mjs';

const SRC = {
  egov112: 'https://egov.kz/cms/ru/articles/emergency_number_112',
  dchsMount: 'https://tengrinews.kz/my-country/chto-delat-esli-zastryal-v-gorah-otvetili-v-dchs-almatyi-564890/',
  dchsSteppe: 'https://www.nur.kz/society/2201225-meteli-i-snezhnye-zanosy-chto-delat-kazahstancam-esli-zastryali-na-trasse/',
  park: 'https://www.lada.kz/aktau_news/society/153870-turistov-predupredili-o-riskakh-na-bozzhyre.html',
  tuzbair: 'https://www.lada.kz/aktau_news/society/157288-na-tuzbaire-v-mangistau-turistov-na-avtomobiliakh-predupredili-ob-opasnosti.html',
  drones: 'https://www.lada.kz/aktau_news/society/139867-mangistauskie-spasateli-obuchilis-poisku-liudei-s-pomoshchiu-dronov.html',
};
const SRC_NAME = { egov112: 'egov.kz', dchsMount: 'ДЧС (Tengrinews)', dchsSteppe: 'ДЧС (Nur.kz)', park: 'Адм. парка (Lada.kz)', tuzbair: 'ДЧС Мангистау (Lada.kz)', drones: 'ДЧС Мангистау (Lada.kz)' };

const TX = {
  ru: {
    dry: '☀ Сухо', wet: '🌧 После дождя', trip: '📋 Перед выездом', lost: '🆘 Человек пропал', demo: '▶ Демо', sosRules: '☎ Если случилось',
    rainT: 'После дождя', rainOn: 'Режим «после дождя»: сор и грунтовки — красные. Порог «5 мм за 72 ч» — наша оценка; официального порога не нашли.',
    rainCases: 'Реальные случаи', rainRule: 'Держитесь обозначенного маршрута, не заезжайте на солончак: часть поверхности выглядит прочной, но машина увязнет.',
    rainPark: 'Не ездить по удалённым маршрутам при сильном ветре, дожде, тумане.', wetS: 'Грунтовка {l} км', wetL: 'Грунтовая дорога {l} км: после дождя — колеи и грязь, автобусы и легковые машины здесь застревали', wetM: 'После дождя не ехать; ждать, пока просохнет, или искать асфальтовый объезд.',
    tripT: 'Перед выездом', tripLead: 'Отправьте это сообщение близким до выезда. В реальных случаях поиск начинали поздно — из-за этого он длился сутками.',
    people: 'Сколько человек', car: 'Машина (марка, цвет, номер)', dep: 'Выезд', ret: 'Вернусь не позже', route: 'Маршрут',
    msg: 'SafeTrip. Маршрут: {route}. Выезд: {dep}. Вернусь не позже: {ret}. Нас {n}. Машина: {car}. Конечная точка: {ll}. Опасные места по пути: {spots}. Если я не выйду на связь к {ret} — звоните 112 и перешлите это сообщение.',
    copy: 'Копировать', copied: 'Скопировано', qr: 'QR-код: наведите камеру телефона', print: 'Печать',
    checkT: 'Чек-лист', check: [
      ['Сообщить маршрут, ориентиры и время в пути близким', 'dchsMount'],
      ['Зарядить телефон до 100%', 'dchsMount'],
      ['Вода, еда, тёплая одежда, трос, лопата', 'dchsSteppe'],
      ['При сильном ветре, дожде, тумане на удалённые маршруты не ехать', 'park'],
      ['Не заезжать на солончак, держаться обозначенного маршрута', 'tuzbair'],
      ['Скачать этот офлайн-макет на телефон/ноутбук', null],
    ],
    rulesT: 'Если случилось', yourPos: 'Где вы сейчас', rules: [
      ['Звоните 112 сразу, не ждите. Работает без SIM-карты, без баланса, через любую мобильную сеть — но нужен сигнал хоть какого-то оператора.', 'egov112'],
      ['Сообщите: где вы (координаты ниже), откуда и куда ехали, ориентиры, сколько людей и их состояние.', 'dchsMount'],
      ['Застряли в степи — оставайтесь у машины, сделайте её заметной, экономьте топливо.', 'dchsSteppe'],
      ['Не сходите с маршрута. Сигналы: днём — свисток или дым, ночью — фонарь или костёр.', 'dchsMount'],
      ['Нет связи здесь — ищите возвышенность или вернитесь туда, где связь была (по карте связи — оценка).', null],
    ],
    noSrc: 'общий совет, источника нет',
    lostT: 'Человек пропал', lostLead: 'Последняя известная точка и время → где человек может быть сейчас (пешком). Это оценка для планирования поиска, решения принимает руководитель поиска ДЧС.',
    lkp: 'Последняя точка', pickLkp: '📍 Указать на карте', picking: 'Кликните по местности — последнюю известную точку', hours: 'Прошло часов', speed: 'Скорость по ровному, км/ч',
    calc: 'Построить зону', zone: 'Зона пешего хода', zoneInfo: '{a} км² · до {r} км от точки', zoneHow: 'Скорость пешехода по формуле Тоблера (1993) от уклона; обрывы (уклон >100% и линии обрыва) непроходимы.',
    prio: 'Приоритет для дрона: ближний круг', prioInfo: 'круг {r} м · ячеек: {c} ({cs}×{cs} м) · ~{t} мин полёта · батарей: {b}', all: 'Вся зона дроном', allInfo: 'не менее {b} батарей (~{h} ч полёта, {c} ячеек): облёт всей зоны нереален; дрон подтверждает или исключает ближние ячейки',
    battR: 'Одна батарея закрывает круг радиуса ≈ {r1} м (оценка); две — ≈ {r2} м, три — ≈ {r3} м.', leftover: 'Остальное облететь не успеем: приоритет — ближний круг.', assume: 'допущения, полем не подтверждены',
    droneHow: '{name}: высота {alt} м, кадр {fw}×{fh} м, шаг прохода {lane} м, ячейка {cell}×{cell} м (~{cs} с + {hs} с на переход), {v} м/с, ~{cpb} ячеек на батарею ({bm} мин). Порядок: от последней точки наружу по кольцам. ДЧС Мангистау обучено искать дронами — наш план им в помощь.',
    battK: 'Охват по батареям', droneName_esp32cam: 'Дрон с ESP32-CAM', droneName_dji_main: 'Основная камера DJI',
    found: 'Находки нейросети в зоне',
    expZone: '⬇ Зона (GeoJSON)', expPrio: '⬇ Приоритет (GeoJSON)', expKml: '⬇ KML для спасателей', pack: '📄 Пакет для спасателей',
    cmd: 'Миссия Litchi с учётом рельефа:', cmdManual: 'Облёт ручной, по ячейкам 40×40 м от точки наружу; миссия Litchi для этого профиля не строится.', hazIn: 'Опасности в зоне', none: 'нет', why: 'Почему важно не ждать',
    packT: 'Пакет для спасателей', gen: 'Создан', method: 'Метод', disclaimer: 'Оценка по открытым данным (SRTM ~30 м, OSM). Не замер на месте. Решения о поиске принимает ДЧС.',
    noRegionT: 'Нет данных региона', noRegionBody: 'Рельеф и дороги не загружены, поэтому зона пешего хода не строится: выдуманный рельеф мы не рисуем. Ниже — оценка без рельефа и расчёт дрона (он от рельефа не зависит).', noRegionHow: 'Один раз, пока есть интернет: python tools/fetch_region.py (см. README.md рядом с макетом).',
    outsideT: 'Точка вне макета', outsideBody: 'Точка вне загруженных детальных макетов (Бозжыра, Тузбаир, Шеркала): зона по рельефу не строится. Показан расчёт дрона и оценка без рельефа.', flatEst: 'Без рельефа (верхняя граница)', flatEstV: 'по ровной местности не дальше {r} км от точки; рельеф и обрывы зону сузят',
    liveAuth: 'Откройте 3D кнопкой на пульте 112 — нужен вход смены', liveOn: 'Связь с пультом 112', liveLost: 'Нет связи с пультом — данные устарели', liveSeen: 'осмотрено {a} из {n} ячеек', liveCur: 'дрон: {c}', liveFind: 'кандидат в {c} — проверить на месте', incGo: 'К инциденту', incNow: 'Инцидент', badLkp: 'Координаты в ссылке не распознаны', outsideToast: 'Точка вне макета: зона не построена', placeUnknown: 'Такого места нет в макете', tripBad: 'Маршрут из ссылки не разобран: показан обычный вид', tripOk: 'Маршрут из ссылки', tripOutside: 'Маршрут вне загруженного макета места: откройте обзор региона',
    vrZone: '🆘 Зона поиска (3 ч)', demoDone: 'Демо окончено', demo1: 'Шаг 1/4 · После дождя: сор и грунтовки становятся красными', demo2: 'Шаг 2/4 · Опасное место и что делать', demo3: 'Шаг 3/4 · Человек пропал 3 часа назад: зона пешего хода и облёт дрона', demo4: 'Шаг 4/4 · Пакет для спасателей и сообщение близким',
  },
  kk: {
    dry: '☀ Құрғақ', wet: '🌧 Жаңбырдан кейін', trip: '📋 Жолға шығар алдында', lost: '🆘 Адам жоғалды', demo: '▶ Демо', sosRules: '☎ Бірдеңе болса',
    rainT: 'Жаңбырдан кейін', rainOn: '«Жаңбырдан кейін» режимі: сор мен топырақ жолдар — қызыл. «72 сағатта 5 мм» шегі — біздің бағалау; ресми шек табылмады.',
    rainCases: 'Нақты оқиғалар', rainRule: 'Белгіленген бағыттан шықпаңыз, сорға кірмеңіз: беті берік көрінгенімен, көлік батып қалады.',
    rainPark: 'Қатты жел, жаңбыр, тұманда алыс бағыттарға шықпаңыз.', wetS: 'Топырақ жол {l} км', wetL: 'Топырақ жол {l} км: жаңбырдан кейін жыралар мен балшық, мұнда автобустар мен жеңіл көліктер батып қалған', wetM: 'Жаңбырдан кейін жүрмеңіз; кепкенін күтіңіз немесе асфальт айналма жол іздеңіз.',
    tripT: 'Жолға шығар алдында', tripLead: 'Бұл хабарды шығар алдында жақындарыңызға жіберіңіз. Нақты оқиғаларда іздеу кеш басталған — сондықтан тәуліктерге созылған.',
    people: 'Неше адам', car: 'Көлік (маркасы, түсі, нөмірі)', dep: 'Шығу', ret: 'Кешіктірмей ораламын', route: 'Бағыт',
    msg: 'SafeTrip. Бағыт: {route}. Шығу: {dep}. Кешіктірмей ораламын: {ret}. Бізде {n} адам. Көлік: {car}. Соңғы нүкте: {ll}. Жолдағы қауіпті жерлер: {spots}. Егер {ret} дейін хабарласпасам — 112-ге қоңырау шалып, осы хабарды жіберіңіз.',
    copy: 'Көшіру', copied: 'Көшірілді', qr: 'QR-код: телефон камерасын бағыттаңыз', print: 'Басып шығару',
    checkT: 'Тексеру тізімі', check: [
      ['Бағытты, бағдарларды және жол уақытын жақындарға хабарлау', 'dchsMount'],
      ['Телефонды 100%-ға дейін зарядтау', 'dchsMount'],
      ['Су, тамақ, жылы киім, трос, күрек', 'dchsSteppe'],
      ['Қатты жел, жаңбыр, тұманда алыс бағыттарға бармау', 'park'],
      ['Сорға кірмеу, белгіленген бағыттан шықпау', 'tuzbair'],
      ['Осы офлайн-макетті телефонға/ноутбукке жүктеп алу', null],
    ],
    rulesT: 'Бірдеңе болса', yourPos: 'Сіз қазір қайдасыз', rules: [
      ['Бірден 112-ге қоңырау шалыңыз, күтпеңіз. SIM-картасыз, теңгерімсіз, кез келген ұялы желі арқылы жұмыс істейді — бірақ қандай да бір оператордың сигналы керек.', 'egov112'],
      ['Хабарлаңыз: қайдасыз (төмендегі координаттар), қайдан қайда бара жатқансыз, бағдарлар, неше адам және олардың жағдайы.', 'dchsMount'],
      ['Далада қалып қойсаңыз — көліктің жанында болыңыз, оны көзге түсетін етіңіз, отынды үнемдеңіз.', 'dchsSteppe'],
      ['Бағыттан шықпаңыз. Белгі: күндіз — ысқырық немесе түтін, түнде — шам немесе от.', 'dchsMount'],
      ['Мұнда байланыс жоқ — биік жерді іздеңіз немесе байланыс болған жерге оралыңыз (байланыс картасы — бағалау).', null],
    ],
    noSrc: 'жалпы кеңес, дереккөз жоқ',
    lostT: 'Адам жоғалды', lostLead: 'Соңғы белгілі нүкте мен уақыт → адам қазір қай жерде болуы мүмкін (жаяу). Бұл іздеуді жоспарлауға арналған бағалау, шешімді ТЖД іздеу басшысы қабылдайды.',
    lkp: 'Соңғы нүкте', pickLkp: '📍 Картадан көрсету', picking: 'Жерді басыңыз — соңғы белгілі нүкте', hours: 'Өткен сағат', speed: 'Тегіс жердегі жылдамдық, км/сағ',
    calc: 'Аймақ құру', zone: 'Жаяу жүру аймағы', zoneInfo: '{a} км² · нүктеден {r} км-ге дейін', zoneHow: 'Жаяу жылдамдық Тоблер формуласы (1993) бойынша еңістен; жарлар (еңіс >100% және жар сызықтары) өтпейді.',
    prio: 'Дронға басымдық: жақын шеңбер', prioInfo: '{r} м шеңбер · ұяшық: {c} ({cs}×{cs} м) · ~{t} мин ұшу · батарея: {b}', all: 'Бүкіл аймақ дронмен', allInfo: 'кемінде {b} батарея (~{h} сағ ұшу, {c} ұяшық): бүкіл аймақты айналып ұшу мүмкін емес; дрон жақын ұяшықтарды растайды немесе жоққа шығарады',
    battR: 'Бір батарея радиусы ≈ {r1} м шеңберді жабады (бағалау); екеуі — ≈ {r2} м, үшеуі — ≈ {r3} м.', leftover: 'Қалғанын айналып ұшып үлгермейміз: басымдық — жақын шеңбер.', assume: 'болжамдар, далада расталмаған',
    droneHow: '{name}: биіктігі {alt} м, кадр {fw}×{fh} м, жүріс қадамы {lane} м, ұяшық {cell}×{cell} м (~{cs} с + өту {hs} с), {v} м/с, батареяға ~{cpb} ұяшық ({bm} мин). Тәртіп: соңғы нүктеден сыртқа қарай шеңберлермен. Маңғыстау ТЖД дронмен іздеуге оқытылған — жоспарымыз оларға көмек.',
    battK: 'Батарея бойынша қамту', droneName_esp32cam: 'ESP32-CAM дроны', droneName_dji_main: 'DJI негізгі камерасы',
    found: 'Аймақтағы нейрожелі табыстары',
    expZone: '⬇ Аймақ (GeoJSON)', expPrio: '⬇ Басымдық (GeoJSON)', expKml: '⬇ Құтқарушыларға KML', pack: '📄 Құтқарушыларға пакет',
    cmd: 'Бедерді ескеретін Litchi миссиясы:', cmdManual: 'Ұшу қолмен, 40×40 м ұяшықтар бойынша нүктеден сыртқа қарай; бұл профильге Litchi миссиясы құрылмайды.', hazIn: 'Аймақтағы қауіптер', none: 'жоқ', why: 'Неге күтуге болмайды',
    packT: 'Құтқарушыларға пакет', gen: 'Жасалды', method: 'Әдіс', disclaimer: 'Ашық деректер бойынша бағалау (SRTM ~30 м, OSM). Жерде өлшенбеген. Іздеу туралы шешімді ТЖД қабылдайды.',
    noRegionT: 'Аймақ деректері жоқ', noRegionBody: 'Бедер мен жолдар жүктелмеген, сондықтан жаяу жүру аймағы құрылмайды: ойдан шығарылған бедерді салмаймыз. Төменде — бедерсіз бағалау және дрон есебі (ол бедерге тәуелсіз).', noRegionHow: 'Бір рет, интернет бар кезде: python tools/fetch_region.py (макет жанындағы README.md қараңыз).',
    outsideT: 'Нүкте макеттен тыс', outsideBody: 'Нүкте жүктелген егжей-тегжейлі макеттерден (Бозжыра, Тұзбайыр, Шерқала) тыс: бедер бойынша аймақ құрылмайды. Дрон есебі мен бедерсіз бағалау көрсетілген.', flatEst: 'Бедерсіз (жоғарғы шек)', flatEstV: 'тегіс жермен нүктеден {r} км-ден артық емес; бедер мен жарлар аймақты тарылтады',
    liveAuth: '3D-ны 112 пультіндегі батырмамен ашыңыз — ауысымға кіру керек', liveOn: '112 пультімен байланыс', liveLost: 'Пультпен байланыс жоқ — деректер ескі', liveSeen: '{n} ұяшықтың {a} қаралды', liveCur: 'дрон: {c}', liveFind: '{c} ұяшығында үміткер — орнында тексеру', incGo: 'Оқиғаға өту', incNow: 'Оқиға', badLkp: 'Сілтемедегі координаттар танылмады', outsideToast: 'Нүкте макеттен тыс: аймақ құрылмады', placeUnknown: 'Макетте мұндай орын жоқ', tripBad: 'Сілтемедегі бағыт танылмады: әдеттегі көрініс көрсетілді', tripOk: 'Сілтемедегі бағыт', tripOutside: 'Бағыт жүктелген орын макетінен тыс: өңір шолуын ашыңыз',
    vrZone: '🆘 Іздеу аймағы (3 сағ)', demoDone: 'Демо аяқталды', demo1: '1/4 · Жаңбырдан кейін: сор мен топырақ жолдар қызылға айналады', demo2: '2/4 · Қауіпті жер және не істеу керек', demo3: '3/4 · Адам 3 сағат бұрын жоғалды: жаяу аймақ және дрон ұшуы', demo4: '4/4 · Құтқарушыларға пакет және жақындарға хабар',
  },
  en: {
    dry: '☀ Dry', wet: '🌧 After rain', trip: '📋 Before you go', lost: '🆘 Missing person', demo: '▶ Demo', sosRules: '☎ If it happens',
    rainT: 'After rain', rainOn: '“After rain” mode: salt flats and dirt roads turn red. The “5 mm in 72 h” threshold is our estimate; no official threshold found.',
    rainCases: 'Real cases', rainRule: 'Stay on the marked route, do not drive onto the salt flat: parts of it look firm but the car will sink.',
    rainPark: 'Do not take remote routes in strong wind, rain or fog.', wetS: 'Dirt road {l} km', wetL: 'Dirt road {l} km: after rain — ruts and mud; buses and cars have got stuck here', wetM: 'Do not drive after rain; wait until it dries or find a paved detour.',
    tripT: 'Before you go', tripLead: 'Send this message to someone close before leaving. In real cases the search started late — that is why it took days.',
    people: 'People', car: 'Car (make, colour, plate)', dep: 'Leaving', ret: 'Back no later than', route: 'Route',
    msg: 'SafeTrip. Route: {route}. Leaving: {dep}. Back no later than: {ret}. We are {n}. Car: {car}. Destination: {ll}. Hazards on the way: {spots}. If I do not get in touch by {ret}, call 112 and forward this message.',
    copy: 'Copy', copied: 'Copied', qr: 'QR code: point a phone camera at it', print: 'Print',
    checkT: 'Checklist', check: [
      ['Tell someone the route, landmarks and travel time', 'dchsMount'],
      ['Charge the phone to 100%', 'dchsMount'],
      ['Water, food, warm clothes, tow rope, shovel', 'dchsSteppe'],
      ['No remote routes in strong wind, rain or fog', 'park'],
      ['Do not drive onto the salt flat, stay on the marked route', 'tuzbair'],
      ['Download this offline model to a phone/laptop', null],
    ],
    rulesT: 'If it happens', yourPos: 'Where you are', rules: [
      ['Call 112 right away, do not wait. Works without a SIM, without credit, via any mobile network — but some operator’s signal is needed.', 'egov112'],
      ['Report: where you are (coordinates below), where you came from and were heading, landmarks, how many people and their condition.', 'dchsMount'],
      ['Stuck in the steppe — stay with the car, make it visible, save fuel.', 'dchsSteppe'],
      ['Do not leave the route. Signals: by day — whistle or smoke, at night — torch or fire.', 'dchsMount'],
      ['No signal here — look for high ground or go back to where you had signal (coverage map is an estimate).', null],
    ],
    noSrc: 'general advice, no source',
    lostT: 'Missing person', lostLead: 'Last known point and time → where the person may be now (on foot). This is an estimate for planning the search; decisions are made by the DChS search lead.',
    lkp: 'Last known point', pickLkp: '📍 Pick on the map', picking: 'Click the terrain — the last known point', hours: 'Hours since', speed: 'Speed on flat ground, km/h',
    calc: 'Build zone', zone: 'Walking zone', zoneInfo: '{a} km² · up to {r} km from the point', zoneHow: 'Walking speed from slope by Tobler’s formula (1993); cliffs (slope >100% and cliff lines) are impassable.',
    prio: 'Drone priority: nearest circle', prioInfo: 'circle {r} m · cells: {c} ({cs}×{cs} m) · ~{t} min of flight · batteries: {b}', all: 'Whole zone by drone', allInfo: 'at least {b} batteries (~{h} h of flight, {c} cells): sweeping the whole zone is unrealistic; the drone confirms or rules out the nearest cells',
    battR: 'One battery covers a circle of radius ≈ {r1} m (estimate); two — ≈ {r2} m, three — ≈ {r3} m.', leftover: 'We will not manage to sweep the rest: priority is the nearest circle.', assume: 'assumptions, not confirmed in the field',
    droneHow: '{name}: altitude {alt} m, frame {fw}×{fh} m, lane spacing {lane} m, cell {cell}×{cell} m (~{cs} s + {hs} s transfer), {v} m/s, ~{cpb} cells per battery ({bm} min). Order: outward from the last known point in rings. Mangystau DChS is trained in drone search — our plan supports them.',
    battK: 'Coverage per battery', droneName_esp32cam: 'ESP32-CAM drone', droneName_dji_main: 'DJI main camera',
    found: 'Neural-net detections in the zone',
    expZone: '⬇ Zone (GeoJSON)', expPrio: '⬇ Priority (GeoJSON)', expKml: '⬇ KML for rescuers', pack: '📄 Rescue package',
    cmd: 'Terrain-aware Litchi mission:', cmdManual: 'Manual flight over 40×40 m cells, outward from the point; no Litchi mission is built for this profile.', hazIn: 'Hazards in the zone', none: 'none', why: 'Why not to wait',
    packT: 'Rescue package', gen: 'Created', method: 'Method', disclaimer: 'Estimate from open data (SRTM ~30 m, OSM). Not a field measurement. Search decisions are made by DChS.',
    noRegionT: 'No region data', noRegionBody: 'Terrain and roads are not downloaded, so the walking zone is not built: we do not draw invented terrain. Below: an estimate without terrain and the drone calculation (it does not depend on terrain).', noRegionHow: 'Once, while online: python tools/fetch_region.py (see the README.md next to the model).',
    outsideT: 'Point outside the model', outsideBody: 'The point is outside the downloaded detailed models (Bozzhyra, Tuzbair, Sherkala): no terrain-based zone. Drone calculation and an estimate without terrain are shown.', flatEst: 'Without terrain (upper bound)', flatEstV: 'on flat ground no further than {r} km from the point; terrain and cliffs will narrow the zone',
    liveAuth: 'Open 3D from the 112 console — shift sign-in required', liveOn: 'Linked to 112 console', liveLost: 'Console link lost — data is stale', liveSeen: '{a} of {n} cells checked', liveCur: 'drone: {c}', liveFind: 'candidate in {c} — verify on site', incGo: 'Go to incident', incNow: 'Incident', badLkp: 'Coordinates in the link were not recognised', outsideToast: 'Point is outside the model: zone not built', placeUnknown: 'No such place in the model', tripBad: 'The route in the link could not be read: showing the normal view', tripOk: 'Route from the link', tripOutside: 'Route is outside the loaded place model: open the region overview',
    vrZone: '🆘 Search zone (3 h)', demoDone: 'Demo finished', demo1: 'Step 1/4 · After rain: salt flats and dirt roads turn red', demo2: 'Step 2/4 · A hazard and what to do', demo3: 'Step 3/4 · Person missing for 3 h: walking zone and drone sweep', demo4: 'Step 4/4 · Rescue package and a message to family',
  },
};

export function initSafety(ctx) {
  const { THREE, S, G } = ctx;
  const L = (k) => TX[S.lang]?.[k] ?? TX.ru[k] ?? k;
  const fmt = (s, o) => s.replace(/\{(\w+)\}/g, (_, k) => o[k]);
  const esc = (x) => String(x ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const srcLink = (k) => (k ? `<a href="${SRC[k]}" target="_blank" rel="noopener">${SRC_NAME[k]}</a>` : `<i>${L('noSrc')}</i>`);
  const dms = (v, pos, neg) => { const a = Math.abs(v), d = Math.floor(a), m = Math.floor((a - d) * 60), s = ((a - d) * 60 - m) * 60; return `${d}°${String(m).padStart(2, '0')}′${s.toFixed(1).padStart(4, '0')}″${v >= 0 ? pos : neg}`; };
  const llTxt = (c) => `${c[1].toFixed(5)}, ${c[0].toFixed(5)}`;
  const llDms = (c) => `${dms(c[1], 'N', 'S')} ${dms(c[0], 'E', 'W')}`;
  const download = (name, text, type) => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000); };
  let incidents = null;
  fetch('./data/incidents.json').then((r) => (r.ok ? r.json() : null)).then((j) => { incidents = j; }).catch(() => {});
  const incHtml = (kind, place) => {
    const it = (incidents?.items || []).filter((x) => x.kind === kind && (!place || x.place === place || x.place === 'region'));
    return it.length ? `<ul class="inc">${it.map((x) => `<li><b>${x.date.split('-').reverse().join('.')}</b> ${esc(x[S.lang] || x.ru)} <a href="${x.url}" target="_blank" rel="noopener">${new URL(x.url).hostname}</a></li>`).join('')}</ul>` : '';
  };

  // ---------- 1) «После дождя» ----------
  function setRain(on) {
    S.rain = on; const A = S.area; if (!A) return;
    ctx.rebuildArea();
    if (on) showRain();
  }
  let active = null;   // какая панель открыта (для перерисовки при смене языка)
  function showRain() {
    active = 'rain';
    ctx.panel(L('rainT'), on => on, 'red', `<p>${L('rainOn')}</p><p>${L('rainRule')} <small>${srcLink('tuzbair')}</small></p><p>${L('rainPark')} <small>${srcLink('park')}</small></p>
      <h4>${L('rainCases')}</h4>${incHtml('rain', S.area?.meta?.id)}<p class="muted">${esc(incidents?.note || '')}</p>`);
    ctx.vrSay(`${L('rainT')}. ${L('rainOn')}`, 'red');
  }

  // ---------- 2) «Перед выездом» и «Если случилось» ----------
  const trip = { n: 2, car: '', dep: '', ret: '' };
  const pad = (x) => String(x).padStart(2, '0'), dt = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  function tripMsg() {
    const A = S.area, c = A?.meta?.center || ctx.pos();
    const spots = (A?.spots || []).slice(0, 4).map((s) => ctx.spotShort(s)).join('; ') || L('none');
    const nice = (v) => (v ? v.replace('T', ' ') : '—');
    return fmt(L('msg'), { route: ctx.nm(A?.meta) || 'Мангистау', dep: nice(trip.dep), ret: nice(trip.ret), n: trip.n, car: trip.car || '—', ll: c ? llTxt(c) : '—', spots });
  }
  function drawQR(cv, text) {
    qrcode.stringToBytes = qrcode.stringToBytesFuncs['UTF-8'];
    const q = qrcode(0, 'L'); q.addData(text); q.make();
    const n = q.getModuleCount(), k = Math.floor(260 / (n + 8)), cx = cv.getContext('2d'); cv.width = cv.height = (n + 8) * k;
    cx.fillStyle = '#fff'; cx.fillRect(0, 0, cv.width, cv.height); cx.fillStyle = '#000';
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (q.isDark(r, c)) cx.fillRect((c + 4) * k, (r + 4) * k, k, k);
  }
  function showTrip() {
    active = 'trip';
    if (!trip.dep) { const d = new Date(); trip.dep = dt(d); trip.ret = dt(new Date(d.getTime() + 10 * 3600e3)); }
    const checks = L('check').map(([txt, s]) => `<li><label><input type="checkbox"> ${txt}</label> <small>${srcLink(s)}</small></li>`).join('');
    ctx.panel(L('tripT'), null, 'info', `<p>${L('tripLead')}</p>
      <div class="frm"><label>${L('people')}<input id="tpN" type="number" min="1" max="60" value="${trip.n}"></label>
      <label>${L('car')}<input id="tpCar" value="${esc(trip.car)}"></label>
      <label>${L('dep')}<input id="tpDep" type="datetime-local" value="${trip.dep}"></label>
      <label>${L('ret')}<input id="tpRet" type="datetime-local" value="${trip.ret}"></label></div>
      <textarea id="tpMsg" rows="6" readonly></textarea>
      <div class="btns"><button id="tpCopy" class="btn primary">${L('copy')}</button><button id="tpPrint" class="btn">${L('print')}</button></div>
      <p class="muted">${L('qr')}</p><canvas id="tpQR" class="qr"></canvas>
      <h4>${L('checkT')}</h4><ul class="chk">${checks}</ul>
      <h4>${L('why')}</h4>${incHtml('lost')}`);
    const upd = () => { trip.n = +$('tpN').value || 1; trip.car = $('tpCar').value; trip.dep = $('tpDep').value; trip.ret = $('tpRet').value; const m = tripMsg(); $('tpMsg').value = m; drawQR($('tpQR'), m); };
    for (const id of ['tpN', 'tpCar', 'tpDep', 'tpRet']) $(id).oninput = upd;
    $('tpCopy').onclick = () => { navigator.clipboard?.writeText($('tpMsg').value).then(() => { $('tpCopy').textContent = L('copied'); }).catch(() => { $('tpMsg').select(); document.execCommand('copy'); }); };
    $('tpPrint').onclick = () => openPrint(L('tripT'), `<p style="font-size:15px">${esc($('tpMsg').value)}</p><img src="${$('tpQR').toDataURL()}" width="220"><h3>${L('checkT')}</h3><ul>${L('check').map(([x, s]) => `<li>☐ ${x} <small>${s ? SRC_NAME[s] : ''}</small></li>`).join('')}</ul>`);
    upd();
  }
  function showRules() {
    active = 'rules';
    const c = ctx.pos(), cov = c && ctx.covKnown() ? (ctx.covered(c) ? '📶' : '📵') : '';
    ctx.panel(L('rulesT'), null, 'red', `${c ? `<div class="bigll"><small>${L('yourPos')} ${cov}</small><b>${llTxt(c)}</b><span>${llDms(c)}</span></div>` : ''}
      <ol class="rules">${L('rules').map(([x, s]) => `<li>${x} <small>${srcLink(s)}</small></li>`).join('')}</ol>${incLink()}`);
    ctx.vrSay(`${L('rulesT')}: ${L('rules')[0][0]} ${c ? llTxt(c) : ''}${lost.inc ? ` ${L('incNow')}: ${lost.inc}` : ''}`, 'red');
  }

  // ---------- 3) «Человек пропал»: зона пешего хода → облёт → пакет ----------
  const lost = { lkp: null, hours: 3, v: 4, zone: null, picking: false, inc: null, note: null };
  const NR = 90, STEP = 40;
  // Профили дрона. Допущения, полем не подтверждены (отчёт 01_search_cells.md, п. 0.1 и «Решение 1/3»).
  // esp32cam: OV2640 VGA, FOV 65° по диагонали (вариант A), высота 12 м → кадр 12.2×9.2 м; шаг 0.675·W ≈ 8 м; ячейка 40×40 м = 5 проходов по 8 м:
  //   путь 5·40 + 4·8 = 232 м → 46.4 с + 4 поворота по 4 с = 62.4 с; взлёт/посадка 60 с + переходы + подлёт/возврат → 1-я батарея 11 ячеек, R=150 м (44 ячейки) = 5 батарей (~65 мин).
  // dji_main: основная камера DJI Mini 2 на 40 м (кадр ≈55×31 м); шаг 0.675·55 ≈ 37.5 м; ячейка 150 м = 4 прохода; 7 м/с (~5 ячеек на батарею).
  // Синхронизировано с safetrip_app/safetrip/cells.py (источник правды).
  const DRONE_PROFILES = {
    esp32cam: { id: 'esp32cam', alt: 12, fw: 12.2, fh: 9.2, lane: 8, cell: 40, speed: 5, turnS: 4, passes: 5, cellsPerBatt: 11, battMin: 18, budgetMin: 15, overheadS: 60, relocateDistM: 250, prioR: 150 },
    dji_main: { id: 'dji_main', alt: 40, fw: 55, fh: 31, lane: 37.5, cell: 150, speed: 7, turnS: 4, passes: 4, cellsPerBatt: 5, battMin: 18, budgetMin: 15, overheadS: 60, relocateDistM: 250, prioR: 600 },
  };
  for (const d of Object.values(DRONE_PROFILES)) {
    const path = d.passes * d.cell + (d.passes - 1) * d.lane;                       // м полёта внутри ячейки
    d.cellS = path / d.speed + (d.passes - 1) * d.turnS;                 // с на ячейку (esp32cam: 62.4)
    d.hopS = d.cell / d.speed;                                           // с на переход к следующей (esp32cam: 8)
    d.totS = d.cellS + d.hopS;                                                       // esp32cam: 70.4
  }
  const droneId = (() => { const q = new URLSearchParams(location.search).get('drone'); if (q && !DRONE_PROFILES[q]) console.warn(`drone=${q}: неизвестный профиль, используется esp32cam`); return DRONE_PROFILES[q] ? q : 'esp32cam'; })();
  const DP = DRONE_PROFILES[droneId], PRIO_R = DP.prioR;
  function snakeCells(list) {
    const rows = new Map();
    for (const c of list) { const j = c.j ?? Math.round(c.dy / DP.cell - 0.5); if (!rows.has(j)) rows.set(j, []); rows.get(j).push(c); }
    const keys = [...rows.keys()].sort((a, b) => a - b), out = [];
    keys.forEach((j, k) => {
      const row = rows.get(j).slice().sort((a, b) => ((a.i ?? (a.dx / DP.cell - 0.5)) - (b.i ?? (b.dx / DP.cell - 0.5))) * (k % 2 ? -1 : 1));
      out.push(...row);
    });
    return out;
  }
  function packStats(list, p = DP) {
    const order = snakeCells(list), v = p.speed, n = list.length;
    const meanD = list.reduce((s, c) => s + c.dist, 0) / n;
    const relocate = meanD > (p.relocateDistM || 250);
    const hx = relocate ? list.reduce((s, c) => s + c.dx, 0) / n : 0;
    const hy = relocate ? list.reduce((s, c) => s + c.dy, 0) / n : 0;
    let t = (p.overheadS || 60) + n * p.cellS;
    for (let k = 0; k < order.length - 1; k++) t += Math.hypot(order[k].dx - order[k + 1].dx, order[k].dy - order[k + 1].dy) / v;
    t += Math.hypot(order[0].dx - hx, order[0].dy - hy) / v;
    t += Math.hypot(order[order.length - 1].dx - hx, order[order.length - 1].dy - hy) / v;
    return { order, timeS: t, meanD, relocate };
  }
  function packBatteries(cellsList, p = DP) {
    const budget = (p.budgetMin || 15) * 60, groups = [];
    let cur = [];
    for (const c of cellsList) {
      const trial = [...cur, c];
      if (cur.length && packStats(trial, p).timeS > budget) { groups.push(cur); cur = [c]; }
      else cur = trial;
    }
    if (cur.length) groups.push(cur);
    const ordered = [], packs = [];
    groups.forEach((g, idx) => {
      const st = packStats(g, p);
      st.order.forEach((c) => { c.pkg = idx; ordered.push(c); });
      packs.push({ n: idx + 1, cells: st.order, timeS: Math.round(st.timeS) });
    });
    return { ordered, packs, totalS: packs.reduce((s, b) => s + b.timeS, 0) };
  }
  function makeCircleCells(R, p = DP) {
    const s = p.cell, n = Math.ceil(R / s) + 1, found = [];
    for (let i = -n; i < n; i++) for (let j = -n; j < n; j++) {
      const dx = (i + 0.5) * s, dy = (j + 0.5) * s, dist = Number(Math.hypot(dx, dy).toFixed(6));
      if (dist <= R) {
        const ang = (Math.atan2(dy, dx) + 2 * Math.PI) % (2 * Math.PI);
        found.push({ i, j, dx, dy, dist, ring: Math.floor(dist / s), ang });
      }
    }
    found.sort((a, b) => a.ring - b.ring || a.ang - b.ang);
    return found;
  }
  // расстояния от точки до центров ячеек (сетка с углом в точке: центры в ±(k+½)·cell), по возрастанию
  const cellDist = (() => { const o = [], K = 40; for (let i = -K; i < K; i++) for (let j = -K; j < K; j++) o.push(Math.hypot((i + 0.5) * DP.cell, (j + 0.5) * DP.cell)); return o.sort((x, y) => x - y); })();
  // радиус круга, который n батарей закрывают целиком: до расстояния (n·cpb+1)-й ячейки, вниз до 10 м (esp32cam: 60 / 100 / 140 м)
  const radiusFor = (n) => Math.floor(cellDist[n * DP.cellsPerBatt] / 10) * 10;
  const circleStats = (R) => { const cs = makeCircleCells(R, DP), pk = packBatteries(cs, DP); return { cells: cs.length, min: Math.round(pk.totalS / 60), batt: pk.packs.length }; };
  const nf = (x) => x.toLocaleString(S.lang === 'en' ? 'en' : 'ru');
  const n1 = (x) => { const v = (+x).toFixed(1).replace(/\.0$/, ''); return S.lang === 'en' ? v : v.replace('.', ','); };
  const droneTx = () => fmt(L('droneHow'), { name: L(`droneName_${DP.id}`), alt: DP.alt, fw: n1(DP.fw), fh: n1(DP.fh), lane: DP.lane, cell: DP.cell, cs: Math.round(DP.cellS), hs: Math.round(DP.hopS), v: DP.speed, cpb: DP.cellsPerBatt, bm: DP.battMin });
  const battTx = () => fmt(L('battR'), { r1: radiusFor(1), r2: radiusFor(2), r3: radiusFor(3) });
  const prioVars = (z) => ({ r: PRIO_R, c: z.cells.length, cs: DP.cell, t: z.prioMin, b: z.prioBatt });
  const incHref = () => `${new URL('../', location.href).pathname}?inc=${encodeURIComponent(lost.inc)}&tab=incident`;
  // ссылка «К инциденту»: только в 2D (в VR навигация закрывает сессию); body.xr ставит app.js на время сессии
  const incLink = () => (lost.inc ? `<div class="incLink"><a class="btn" href="${incHref()}">${L('incGo')} · ${esc(lost.inc)}</a></div>` : '');
  const tobler = (s) => 6 * Math.exp(-3.5 * Math.abs(s + 0.05));        // км/ч, Tobler (1993)
  function cliffIndex() {
    const A = S.area; if (A._cliffIdx) return A._cliffIdx;
    const idx = new Map(), cell = 100, g = G();
    for (const c of ctx.linesOf(A.layers?.cliffs)) for (const q of ctx.resample(c.cs, 20)) {
      const x = (q.c[0] - g.lon0) * g.mPerLon, y = (q.c[1] - g.lat0) * g.mPerLat, k = `${Math.floor(x / cell)},${Math.floor(y / cell)}`;
      (idx.get(k) || idx.set(k, []).get(k)).push([x, y]);
    }
    return (A._cliffIdx = { idx, cell });
  }
  function nearCliff(x, y, d) {
    const { idx, cell } = cliffIndex(), i0 = Math.floor(x / cell), j0 = Math.floor(y / cell);
    for (let i = i0 - 1; i <= i0 + 1; i++) for (let j = j0 - 1; j <= j0 + 1; j++) for (const p of idx.get(`${i},${j}`) || []) if ((p[0] - x) ** 2 + (p[1] - y) ** 2 < d * d) return true;
    return false;
  }
  function buildZone() {
    const g = G(), c0 = lost.lkp, k = lost.v / tobler(0), rays = [], rmax = 25000;
    const ll = (x, y) => [g.lon0 + x / g.mPerLon, g.lat0 + y / g.mPerLat];
    const x0 = (c0[0] - g.lon0) * g.mPerLon, y0 = (c0[1] - g.lat0) * g.mPerLat;
    for (let i = 0; i < NR; i++) {
      const a = i / NR * 2 * Math.PI, dx = Math.sin(a), dy = Math.cos(a);
      let r = 0, left = lost.hours, e0 = ctx.elevAtLL(c0[0], c0[1]), stop = 'time';
      while (r < rmax) {
        const x = x0 + dx * (r + STEP), y = y0 + dy * (r + STEP), c = ll(x, y);
        if (!ctx.inBBox(c)) { stop = 'edge'; break; }
        const e1 = ctx.elevAtLL(c[0], c[1]), s = (e1 - e0) / STEP;
        if (Math.abs(s) > 1 || nearCliff(x, y, 25)) { stop = 'cliff'; break; }
        const v = tobler(s) * k, h = STEP / 1000 / v;
        if (h > left) { r += STEP * left / h; break; }
        left -= h; r += STEP; e0 = e1;
      }
      rays.push({ a, r, stop });
    }
    const pts = (cap) => rays.map(({ a, r }) => [x0 + Math.sin(a) * Math.min(r, cap), y0 + Math.cos(a) * Math.min(r, cap)]);
    const area = (P) => Math.abs(P.reduce((s, p, i) => { const q = P[(i + 1) % P.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0)) / 2;
    const Pall = pts(Infinity), Pprio = pts(PRIO_R);
    const inside = (P, x, y) => { let o = false; for (let i = 0, j = P.length - 1; i < P.length; j = i++) { const [xi, yi] = P[i], [xj, yj] = P[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) o = !o; } return o; };
    // ячейки приоритетного круга: центры внутри Pprio, сетка с углом в последней точке; порядок: кольца по размеру ячейки, внутри кольца по углу (как cells.py)
    const rawCells = [], K = Math.ceil(PRIO_R / DP.cell) + 1;
    for (let i = -K; i < K; i++) for (let j = -K; j < K; j++) {
      const dx = (i + 0.5) * DP.cell, dy = (j + 0.5) * DP.cell, dist = Number(Math.hypot(dx, dy).toFixed(6));
      if (dist <= PRIO_R && inside(Pprio, x0 + dx, y0 + dy)) {
        rawCells.push({ i, j, dx, dy, dist, ring: Math.floor(dist / DP.cell), ang: (Math.atan2(dy, dx) + 2 * Math.PI) % (2 * Math.PI) });
      }
    }
    rawCells.sort((p, q) => p.ring - q.ring || p.ang - q.ang);
    const packed = packBatteries(rawCells, DP), cells = packed.ordered;
    cells.forEach((c) => { c.c = ll(x0 + c.dx, y0 + c.dy); });
    const segs = cells.slice(1).map((c, k) => [cells[k].c, c.c]);   // путь по центрам ячеек (для линии на макете)
    const aAll = area(Pall), cellsAll = Math.max(1, Math.round(aAll / (DP.cell * DP.cell)));
    const effPerBatt = cells.length && packed.packs.length ? (cells.length / packed.packs.length) : (DP.cellsPerBatt - 1);
    const estTotalCellS = (DP.totS + (DP.overheadS || 60) / Math.max(1, effPerBatt));
    lost.zone = {
      rays, x0, y0, ll, poly: Pall.map((p) => ll(...p)), prio: Pprio.map((p) => ll(...p)), cells, segs,
      areaKm2: aAll / 1e6, prioKm2: area(Pprio) / 1e6, rmaxKm: Math.max(...rays.map((r) => r.r)) / 1000,
      prioMin: Math.round(packed.totalS / 60), prioBatt: Math.max(1, packed.packs.length),
      cellsAll, allBatt: Math.max(1, Math.ceil(cellsAll / effPerBatt)), allH: Math.round(cellsAll * estTotalCellS / 3600),
      cliffRays: rays.filter((r) => r.stop === 'cliff').length, edgeRays: rays.filter((r) => r.stop === 'edge').length, at: new Date(),
    };
    ctx.redraw();
  }
  function zoneHazards() {
    const z = lost.zone; if (!z) return { spots: [], found: [] };
    const ins = (c) => { let o = false; const P = z.poly; for (let i = 0, j = P.length - 1; i < P.length; j = i++) { const [xi, yi] = P[i], [xj, yj] = P[j]; if ((yi > c[1]) !== (yj > c[1]) && c[0] < (xj - xi) * (c[1] - yi) / (yj - yi) + xi) o = !o; } return o; };
    return { spots: (S.area?.spots || []).filter((s) => ins(s.c)), found: (S.found?.features || []).filter((f) => ins(f.geometry.coordinates)) };
  }
  function showLost() {
    active = 'lost';
    if (!lost.lkp) lost.lkp = ctx.pos() || S.area?.meta?.center || null;
    const z = lost.zone, hz = zoneHazards(), noArea = !S.area, stub = noArea || lost.outside;
    const flatR = (lost.hours * lost.v).toFixed(1), st = circleStats(PRIO_R);
    const stubHtml = stub ? `<div class="warnNote stub"><b>${L(noArea ? 'noRegionT' : 'outsideT')}.</b> ${L(noArea ? 'noRegionBody' : 'outsideBody')}${noArea ? `<pre class="cmd">${L('noRegionHow')}</pre>` : ''}</div>
      <div class="an"><div class="an-r"><span class="an-d" style="background:#ff2d55"></span><span class="an-k">${L('flatEst')}</span><span class="an-v">${fmt(L('flatEstV'), { r: flatR.replace('.', S.lang === 'en' ? '.' : ',') })}</span></div>
        <div class="an-r"><span class="an-d" style="background:#5ce1e6"></span><span class="an-k">${L('prio')}</span><span class="an-v">${fmt(L('prioInfo'), { r: PRIO_R, c: st.cells, cs: DP.cell, t: st.min, b: st.batt })}</span></div>
        <div class="an-r"><span class="an-d" style="background:var(--caution)"></span><span class="an-k">${L('battK')}</span><span class="an-v">${battTx()} ${L('leftover')}</span></div>
        <div class="an-f">${droneTx()} <small>${srcLink('drones')}</small></div><div class="assume">${L('assume')}</div></div>` : '';
    ctx.panel(L('lostT'), null, 'red', `<p>${L('lostLead')}</p>
      <div class="frm"><label>${L('lkp')}<span class="ll">${lost.lkp ? llTxt(lost.lkp) : '—'}</span><button id="lsPick" class="btn">${L('pickLkp')}</button></label>
      <label>${L('hours')}<input id="lsH" type="number" min="0.5" max="48" step="0.5" value="${lost.hours}"></label>
      <label>${L('speed')}<input id="lsV" type="number" min="1" max="6" step="0.5" value="${lost.v}"></label></div>
      <div class="btns"><button id="lsGo" class="btn primary">${L('calc')}</button></div>${stubHtml}
      ${z ? `<div class="an">
        <div class="an-r"><span class="an-d" style="background:#ff2d55"></span><span class="an-k">${L('zone')}</span><span class="an-v">${fmt(L('zoneInfo'), { a: z.areaKm2.toFixed(1), r: z.rmaxKm.toFixed(1) })}</span></div>
        <div class="an-r"><span class="an-d" style="background:#5ce1e6"></span><span class="an-k">${L('prio')}</span><span class="an-v">${fmt(L('prioInfo'), prioVars(z))}</span></div>
        <div class="an-r"><span class="an-d" style="background:var(--caution)"></span><span class="an-k">${L('all')}</span><span class="an-v">${fmt(L('allInfo'), { b: nf(z.allBatt), h: nf(z.allH), c: nf(z.cellsAll) })}</span></div>
        <div class="an-r"><span class="an-d" style="background:#5ce1e6"></span><span class="an-k">${L('battK')}</span><span class="an-v">${battTx()} ${L('leftover')}</span></div>
        <div class="an-r"><span class="an-d" style="background:var(--danger)"></span><span class="an-k">${L('hazIn')}</span><span class="an-v">${hz.spots.map((s) => ctx.spotShort(s)).join('; ') || L('none')}</span></div>
        ${hz.found.length ? `<div class="an-r"><span class="an-d" style="background:#d946ef"></span><span class="an-k">${L('found')}</span><span class="an-v">${hz.found.map((f) => Math.round(f.properties.conf * 100) + '%').join(', ')}</span></div>` : ''}
        <div class="an-f">${L('zoneHow')} ${droneTx()} <small>${srcLink('drones')}</small></div><div class="assume">${L('assume')}</div></div>
      <div class="btns"><button id="lsPack" class="btn primary">${L('pack')}</button><button id="lsKml" class="btn">${L('expKml')}</button><button id="lsZ" class="btn">${L('expZone')}</button><button id="lsP" class="btn">${L('expPrio')}</button></div>
      <p class="muted">${DP.id === 'dji_main' ? L('cmd') : L('cmdManual')}</p>${DP.id === 'dji_main' ? `<pre class="cmd">python search_grid.py --zone sos_priority.geojson --dem ../safetrip-3d/places/${S.area?.meta?.id || '&lt;id&gt;'}/dem --out mission</pre>` : ''}` : ''}
      ${incLink()}
      <h4>${L('why')}</h4>${incHtml('lost')}`);
    $('lsPick').onclick = () => { if (!S.area) { ctx.toast(L('noRegionT')); return; } lost.picking = true; ctx.toast(L('picking')); };
    $('lsGo').onclick = () => {
      lost.hours = +$('lsH').value || 3; lost.v = +$('lsV').value || 4;
      if (!S.area || !lost.lkp || lost.outside) { lost.zone = null; showLost(); return; }
      buildZone(); showLost(); ctx.focus(lost.lkp, Math.min(0.9, 0.15 + lost.zone.rmaxKm / 12));
    };
    if (z) {
      $('lsPack').onclick = openPack; $('lsKml').onclick = () => download('safetrip_search.kml', kml(), 'application/vnd.google-earth.kml+xml');
      $('lsZ').onclick = () => download('sos_zone.geojson', geo(z.poly, 'zone'), 'application/geo+json');
      $('lsP').onclick = () => download('sos_priority.geojson', geo(z.prio, 'priority'), 'application/geo+json');
      ctx.vrSay(`${L('lostT')}: ${fmt(L('zoneInfo'), { a: z.areaKm2.toFixed(1), r: z.rmaxKm.toFixed(1) })}. ${L('prio')}: ${fmt(L('prioInfo'), prioVars(z))}. ${battTx()} ${L('leftover')} (${L('assume')})${lost.inc ? `. ${L('incNow')}: ${lost.inc}` : ''}`, 'red');
    } else if (stub) ctx.vrSay(`${L('lostT')}: ${L(noArea ? 'noRegionT' : 'outsideBody')}. ${battTx()} ${L('leftover')}${lost.inc ? `. ${L('incNow')}: ${lost.inc}` : ''}`, 'red');
  }
  // вызов из URL (?mode=lost&lat=&lon=&h=&v=&inc=): открыть модуль с этой точкой и временем и сразу построить зону.
  // Возвращает { ok, reason }: no_data (нет рельефа), outside (точка вне загруженного макета), bad (нет координат), иначе ok.
  function openLost({ lat, lon, hours, v, inc } = {}) {
    const la = +lat, lo = +lon;
    if (!Number.isFinite(la) || !Number.isFinite(lo) || Math.abs(la) > 90 || Math.abs(lo) > 180) { ctx.toast(L('badLkp')); return { ok: false, reason: 'bad' }; }
    const num = (x, d, lo2, hi2) => { const q = +x; return Number.isFinite(q) && x !== '' && x != null ? Math.min(hi2, Math.max(lo2, q)) : d; };
    lost.lkp = [lo, la]; lost.hours = num(hours, 3, 0.5, 48); lost.v = num(v, 4, 1, 6);
    lost.inc = typeof inc === 'string' && /^[A-Za-z0-9_.:-]{1,64}$/.test(inc) ? inc : null; lost.zone = null; lost.outside = false;
    let reason = 'ok';
    if (!S.area) reason = 'no_data';
    else if (S.area.kind !== 'place' || !ctx.inBBox(lost.lkp)) { reason = 'outside'; lost.outside = true; ctx.toast(L('outsideToast')); }
    else buildZone();
    showLost(); liveStart(lost.inc);
    if (reason === 'ok') ctx.focus(lost.lkp, Math.min(0.9, 0.15 + lost.zone.rmaxKm / 12));
    return { ok: reason === 'ok', reason };
  }
  function onPick(c) { if (!lost.picking) return false; lost.picking = false; lost.lkp = c; lost.zone = null; lost.outside = false; ctx.redraw(); showLost(); return true; }
  function refresh() { const box = $('info'); if (!active || !box || box.style.display === 'none' || S.selected) return; ({ lost: showLost, rules: showRules, trip: showTrip, rain: showRain })[active]?.(); }
  const geo = (poly, kind) => JSON.stringify({ type: 'FeatureCollection', features: [
    { type: 'Feature', properties: { kind, lat: lost.lkp[1], lon: lost.lkp[0], hours: lost.hours, speed_kmh: lost.v, method: 'Tobler 1993 + cliffs, SafeTrip', created: new Date().toISOString() }, geometry: { type: 'Polygon', coordinates: [[...poly, poly[0]]] } },
    { type: 'Feature', properties: { kind: 'lkp' }, geometry: { type: 'Point', coordinates: lost.lkp } }] }, null, 1);
  function kml() {
    const z = lost.zone, ring = (P) => [...P, P[0]].map((c) => `${c[0].toFixed(6)},${c[1].toFixed(6)},0`).join(' ');
    const pm = (name, geom, style) => `<Placemark><name>${esc(name)}</name><styleUrl>#${style}</styleUrl>${geom}</Placemark>`;
    const pt = (c) => `<Point><coordinates>${c[0]},${c[1]},0</coordinates></Point>`, pg = (P) => `<Polygon><outerBoundaryIs><LinearRing><coordinates>${ring(P)}</coordinates></LinearRing></outerBoundaryIs></Polygon>`;
    const hz = zoneHazards();
    return `<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>SafeTrip · ${esc(L('packT'))}</name>
<Style id="z"><LineStyle><color>ff552dff</color><width>3</width></LineStyle><PolyStyle><color>33552dff</color></PolyStyle></Style>
<Style id="p"><LineStyle><color>ffe6e15c</color><width>3</width></LineStyle><PolyStyle><color>33e6e15c</color></PolyStyle></Style><Style id="h"/>
${pm(`${L('lkp')} (${lost.hours} h)`, pt(lost.lkp), 'h')}${pm(L('zone'), pg(z.poly), 'z')}${pm(L('prio'), pg(z.prio), 'p')}
${hz.spots.map((s) => pm(ctx.spotShort(s), pt(s.c), 'h')).join('')}${hz.found.map((f) => pm(`AI ${Math.round(f.properties.conf * 100)}%`, pt(f.geometry.coordinates), 'h')).join('')}
</Document></kml>`;
  }
  function openPrint(title, body) {
    const w = window.open('', '_blank'); if (!w) return;
    w.document.write(`<!DOCTYPE html><html lang="${S.lang}"><head><meta charset="utf-8"><title>${esc(title)}</title><style>body{font:14px/1.45 system-ui,sans-serif;max-width:760px;margin:24px auto;padding:0 16px;color:#222}h1{font-size:22px;margin:0 0 4px}h3{margin:18px 0 6px}table{border-collapse:collapse;width:100%}td{border-top:1px solid #ddd;padding:5px 6px;vertical-align:top}td:first-child{width:34%;color:#555}.ll{font-size:22px;font-weight:700}.muted{color:#666;font-size:12px}img{max-width:100%}@media print{button{display:none}}</style></head><body>${body}<p><button onclick="print()">${L('print')}</button></p></body></html>`);
    w.document.close();
  }
  function openPack() {
    const z = lost.zone, an = ctx.analyze(lost.lkp), hz = zoneHazards(), base = location.href.replace(/[^/]*$/, '');
    const rows = (an?.rows || []).map((r) => `<tr><td>${esc(r.k)}</td><td>${esc(r.v)}</td></tr>`).join('');
    openPrint(L('packT'), `<h1>SafeTrip · ${L('packT')}</h1><p class="muted">${L('gen')}: ${new Date().toLocaleString()} · ${esc(ctx.nm(S.area?.meta))}</p>
      <h3>${L('lkp')}</h3><div class="ll">${llTxt(lost.lkp)}</div><div>${llDms(lost.lkp)}</div>
      <table><tr><td>${L('hours')}</td><td>${lost.hours}</td></tr><tr><td>${L('zone')}</td><td>${fmt(L('zoneInfo'), { a: z.areaKm2.toFixed(1), r: z.rmaxKm.toFixed(1) })}</td></tr>
      <tr><td>${L('prio')}</td><td>${fmt(L('prioInfo'), prioVars(z))}</td></tr><tr><td>${L('all')}</td><td>${fmt(L('allInfo'), { b: nf(z.allBatt), h: nf(z.allH), c: nf(z.cellsAll) })}</td></tr>
      <tr><td></td><td>${battTx()} ${L('leftover')}</td></tr>
      <tr><td>${L('method')}</td><td>${L('zoneHow')} ${droneTx()} <i>(${L('assume')})</i></td></tr></table>
      <h3>${L('lkp')}: ${esc(ctx.t('around'))}</h3><table>${rows}</table>
      <h3>${L('hazIn')}</h3><table>${hz.spots.map((s) => `<tr><td>${esc(ctx.spotShort(s))}</td><td>${llTxt(s.c)} · ${esc(ctx.spotLong(s))}</td></tr>`).join('') || `<tr><td colspan=2>${L('none')}</td></tr>`}</table>
      ${hz.found.length ? `<h3>${L('found')}</h3>${hz.found.map((f) => `<p><b>${Math.round(f.properties.conf * 100)}%</b> · ${llTxt(f.geometry.coordinates)} · ${esc(f.properties.frame || '')}<br>${f.properties.crop ? `<img src="${base}data/search/${f.properties.crop}" width="220">` : ''}</p>`).join('')}` : ''}
      <h3>112</h3><p>${L('rules')[0][0]}</p><p class="muted">${L('disclaimer')}</p>`);
  }

  // ---------- 4) периметры и знаки (один меш для всех стен + спрайт-знаки) ----------
  const RADIUS = { steep: 80, cliff: 120, salt: 150, wet: 150, nocov: 250, hazard: 100, sor: 150 };
  const signCache = new Map();
  function signTex(kind, lvl) {
    const key = kind + lvl; if (signCache.has(key)) return signCache.get(key);
    const cv = document.createElement('canvas'); cv.width = cv.height = 160; const cx = cv.getContext('2d');
    cx.lineJoin = 'round'; cx.beginPath(); cx.moveTo(80, 10); cx.lineTo(152, 142); cx.lineTo(8, 142); cx.closePath();
    cx.fillStyle = '#fff'; cx.fill(); cx.lineWidth = 12; cx.strokeStyle = lvl === 'red' ? '#C42B2B' : '#F2A900'; cx.stroke();
    const d = (ctx.ICONS[kind] || ctx.ICONS.risk).match(/ d="[^"]+"/g)?.map((x) => x.slice(4, -1)) || [];
    cx.save(); cx.translate(42, 52); cx.scale(3.5, 3.5); cx.strokeStyle = '#2b241d'; cx.lineWidth = 1.8; cx.lineCap = 'round';
    for (const p of d) cx.stroke(new Path2D(p));
    if (/<circle/.test(ctx.ICONS[kind] || '')) { cx.beginPath(); cx.arc(11, 6, 2.6, 0, 7); cx.stroke(); }
    cx.restore();
    const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; signCache.set(key, tex); return tex;
  }
  function buildFx(group) {
    const A = S.area; if (!A || A.kind !== 'place') return;
    const g = G(), sc = g.scale, items = A.spots.map((s) => ({ c: s.c, kind: s.kind, lvl: s.level }))
      .concat((S.vp?.features || []).filter((f) => ['hazard', 'sor'].includes(f.properties.kind) && ctx.inBBox(f.geometry.coordinates)).map((f) => ({ c: f.geometry.coordinates, kind: f.properties.kind === 'sor' ? 'salt' : 'risk', lvl: 'red', r: RADIUS[f.properties.kind] })));
    const pos = [], col = [], idx = [], H = S.stand ? 7 * sc : 0.012, base = S.stand ? 3 * sc : 0, M = 48;
    for (const it of items) {
      const R = it.r || RADIUS[it.kind] || 100, cc = new THREE.Color(it.lvl === 'red' ? 0xff3b30 : 0xffa51f), i0 = pos.length / 3;
      for (let m = 0; m <= M; m++) {
        const a = m / M * Math.PI * 2, lon = it.c[0] + Math.sin(a) * R / g.mPerLon, lat = it.c[1] + Math.cos(a) * R / g.mPerLat, p = ctx.toLocal(lon, lat, 0);
        pos.push(p.x, p.y - base, p.z, p.x, p.y + H, p.z); col.push(cc.r, cc.g, cc.b, 0.55, cc.r, cc.g, cc.b, 0);
        if (m) { const k = i0 + m * 2; idx.push(k - 2, k - 1, k, k, k - 1, k + 1); }
      }
      if (S.stand) {
        const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: signTex(it.kind, it.lvl), depthTest: false, transparent: true, sizeAttenuation: false, fog: false }));
        const p = ctx.toLocal(it.c[0], it.c[1], 0); sp.position.set(p.x, p.y + 28 * sc, p.z); sp.scale.set(0.055 * sc, 0.055 * sc, 1); sp.renderOrder = 9; group.add(sp);
      }
    }
    if (idx.length) {
      const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 4)); geo.setIndex(idx);
      const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false, side: THREE.DoubleSide, fog: false }));
      m.renderOrder = 5; m.onBeforeRender = () => { m.material.opacity = 0.75 + 0.25 * Math.sin(performance.now() / 500); }; m.name = 'hazardWalls'; group.add(m);
    }
    // зона поиска: заливка по рельефу + контур, приоритетный круг и «змейка» дрона
    const z = lost.zone; if (!z) return;
    const lift = S.stand ? 2.5 * sc : 0.002 * ctx.U(), SUB = 10, zp = [], zi = [], c0 = lost.lkp;
    const p0 = ctx.toLocal(c0[0], c0[1], lift); zp.push(p0.x, p0.y, p0.z);
    z.rays.forEach(({ a, r }) => { for (let k = 1; k <= SUB; k++) { const rr = r * k / SUB, c = z.ll(z.x0 + Math.sin(a) * rr, z.y0 + Math.cos(a) * rr), p = ctx.toLocal(c[0], c[1], lift); zp.push(p.x, p.y, p.z); } });
    const V = (i, k) => 1 + (i % NR) * SUB + (k - 1);
    for (let i = 0; i < NR; i++) { zi.push(0, V(i, 1), V(i + 1, 1)); for (let k = 1; k < SUB; k++) zi.push(V(i, k), V(i, k + 1), V(i + 1, k), V(i + 1, k), V(i, k + 1), V(i + 1, k + 1)); }
    const zg = new THREE.BufferGeometry(); zg.setAttribute('position', new THREE.Float32BufferAttribute(zp, 3)); zg.setIndex(zi);
    const zm = new THREE.Mesh(zg, new THREE.MeshBasicMaterial({ color: 0xff2d55, transparent: true, opacity: S.stand ? 0.1 : 0.14, depthWrite: false, side: THREE.DoubleSide })); zm.renderOrder = 6; group.add(zm);
    const line = (cs, color, l2 = lift * 1.5) => { const L3 = new THREE.Line(new THREE.BufferGeometry().setFromPoints(cs.map((c) => ctx.toLocal(c[0], c[1], l2))), new THREE.LineBasicMaterial({ color, depthTest: false })); L3.renderOrder = 7; group.add(L3); };
    line([...z.poly, z.poly[0]], 0xff2d55); line([...z.prio, z.prio[0]], 0x5ce1e6);
    const snake = z.segs.flat(); if (snake.length > 1) line(snake, 0x5ce1e6, lift * 2);
    if (drawLive(group, lift)) return;   // живой слой с пульта 112 заменяет расчётную сетку
    if (z.cells?.length) {   // контуры ячеек облёта (ESP32-CAM: 40×40 м)
      const hx = DP.cell / 2, pts = [];
      for (const c of z.cells) {
        const q = [[-hx, -hx], [hx, -hx], [hx, hx], [-hx, hx]].map(([dx, dy]) => { const l = z.ll(z.x0 + c.dx + dx, z.y0 + c.dy + dy); return ctx.toLocal(l[0], l[1], lift * 2); });
        for (let k = 0; k < 4; k++) pts.push(q[k], q[(k + 1) % 4]);
      }
      const ls = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: 0x5ce1e6, depthTest: false, transparent: true, opacity: 0.6 })); ls.renderOrder = 7; group.add(ls);
    }
  }


  // ---------- 6) живая связь с пультом 112 ----------
  // 3D показывает ТЕ ЖЕ ячейки и находки, что видит спасатель: сетка берётся с сервера (/api/incidents/{uid}/cells),
  // отметки пилота и находки — из /api/drone/state. Ничего не пишет. Без сервера (serve.py) слой просто не появляется.
  const live = { on: false, inc: null, cells: null, marks: {}, cur: null, finds: [], mesh: null, slot: null, timer: 0, fail: 0, at: 0 };
  // те же смыслы, что на пульте (console.css): летит = синий, осмотрено = зелёный, пропущено = янтарный, находка = фиолетовый
  const LIVE_RGB = { plan: [0.36, 0.88, 0.9], flying: [0.3, 0.64, 1], done: [0.25, 0.75, 0.46], skipped: [0.95, 0.66, 0], find: [0.75, 0.54, 0.94] };
  const LIVE_A = { plan: 0.10, flying: 0.55, done: 0.32, skipped: 0.22 };
  function liveChip() {
    let el = document.getElementById('liveLink');
    if (!live.on) { if (el) el.remove(); return; }
    if (!el) { el = document.createElement('a'); el.id = 'liveLink'; el.className = 'liveLink'; document.body.appendChild(el); }
    const n = live.cells?.length || 0, seen = Object.values(live.marks).filter((v) => v === 'done').length;
    const age = live.at ? Math.round((Date.now() - live.at) / 1000) : null, stale = live.fail > 2 || (age != null && age > 15);
    const f = live.finds[0];
    el.href = incHref();
    if (live.auth === false) { el.dataset.state = 'stale'; el.innerHTML = `<i aria-hidden="true"></i><b>${L('liveAuth')}</b><span>${esc(live.inc)}</span>`; el.setAttribute('aria-label', el.textContent); return; }
    el.dataset.state = f ? 'find' : stale ? 'stale' : 'ok';
    el.innerHTML = `<i aria-hidden="true"></i><b>${L(stale ? 'liveLost' : 'liveOn')}</b><span>${esc(live.inc)}</span>`
      + `<span>${fmt(L('liveSeen'), { a: seen, n })}</span>`
      + (live.cur ? `<span>${fmt(L('liveCur'), { c: esc(live.cur) })}</span>` : '')
      + (f ? `<span class="lf">${fmt(L('liveFind'), { c: esc(f.cell_id || '—') })}</span>` : '');
    el.setAttribute('aria-label', el.textContent);
  }
  function liveColors() {
    if (!live.mesh || !live.slot) return;
    const col = live.mesh.geometry.getAttribute('color'), fc = new Set(live.finds.map((f) => f.cell_id));
    for (const [id, i0] of live.slot) {
      const st = fc.has(id) ? 'find' : (live.marks[id] || 'plan'), rgb = LIVE_RGB[st] || LIVE_RGB.plan, a = st === 'find' ? 0.7 : LIVE_A[st] ?? 0.1;
      for (let k = 0; k < 4; k++) col.setXYZW(i0 + k, rgb[0], rgb[1], rgb[2], a);
    }
    col.needsUpdate = true;
  }
  // токен смены: пульт открывает 3D в той же сессии вкладок (rel=opener) — sessionStorage копируется, в URL токен не попадает
  const liveTok = () => { try { return JSON.parse(sessionStorage.getItem('st_session') || 'null')?.token || null; } catch { return null; } };
  const lfetch = (u) => { const t = liveTok(); return fetch(u, { cache: 'no-store', headers: t ? { 'X-Shift-Token': t } : {} }); };
  async function liveTick() {
    const inc = live.inc; if (!inc || inc !== lost.inc) return;
    try {
      if (!live.cells) {
        const r = await lfetch(`/api/incidents/${encodeURIComponent(inc)}/cells?radius_m=150&profile=esp32cam`);
        if (r.status === 401) { live.on = true; live.auth = false; liveChip(); return; }
        if (!r.ok) throw new Error('cells ' + r.status);
        const j = await r.json(); if (!j.ok || !Array.isArray(j.cells)) throw new Error('cells');
        live.cells = j.cells; live.on = true; live.auth = true; ctx.redraw();
      }
      const rs = await lfetch('/api/drone/state'); if (rs.status === 401) { live.auth = false; liveChip(); return; }
      const st = await rs.json(); live.auth = true;
      const am = st.active_mission, mine = am && am.incident_uid === inc && am.status !== 'stopped';
      live.marks = mine ? (st.cells || {}) : {};
      live.cur = mine && st.cells_current && st.cells_current.state === 'flying' ? st.cells_current.cell_id : null;
      live.finds = (st.matches || []).filter((m) => m.incident_uid === inc && m.cell_id);
      live.at = Date.now(); live.fail = 0; liveColors();
      const seen = Object.values(live.marks).filter((v) => v === 'done').length, f = live.finds[0], sig = `${seen}|${live.cur}|${f?.cell_id}`;
      if (sig !== live.sig) {   // в шлеме DOM-плашки не видно — та же строка уходит в VR-табло
        live.sig = sig;
        ctx.vrSay(`${L('liveOn')} · ${inc} · ${fmt(L('liveSeen'), { a: seen, n: live.cells.length })}${live.cur ? ' · ' + fmt(L('liveCur'), { c: live.cur }) : ''}${f ? ' · ' + fmt(L('liveFind'), { c: f.cell_id }) : ''}`, f ? 'red' : 'info');
      }
    } catch { live.fail++; if (!live.cells && live.fail > 1) { live.on = false; clearInterval(live.timer); live.timer = 0; } }
    liveChip();
  }
  function liveStart(inc) {
    clearInterval(live.timer); Object.assign(live, { inc, on: false, cells: null, marks: {}, cur: null, finds: [], mesh: null, slot: null, fail: 0, at: 0 });
    if (!inc || location.protocol === 'file:') { liveChip(); return; }
    liveTick(); live.timer = setInterval(liveTick, 3000);
  }
  function drawLive(group, lift) {
    if (!live.on || !live.cells?.length) return false;
    const pos = [], col = [], idx = [], slot = new Map(), out = [];
    for (const c of live.cells) {
      const [[s, w], [n, e]] = c.bounds, i0 = pos.length / 3;
      for (const [la, lo] of [[s, w], [s, e], [n, e], [n, w]]) { const p = ctx.toLocal(lo, la, lift * 2); pos.push(p.x, p.y, p.z); col.push(...LIVE_RGB.plan, LIVE_A.plan); out.push(p); }
      idx.push(i0, i0 + 1, i0 + 2, i0, i0 + 2, i0 + 3); slot.set(c.id, i0);
    }
    const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 4)); geo.setIndex(idx);
    const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false, depthTest: false, side: THREE.DoubleSide, fog: false }));
    m.renderOrder = 8; m.name = 'liveCells'; group.add(m);
    const seg = []; for (let k = 0; k < out.length; k += 4) for (let q = 0; q < 4; q++) seg.push(out[k + q], out[k + (q + 1) % 4]);
    const ls = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(seg), new THREE.LineBasicMaterial({ color: 0x5ce1e6, depthTest: false, transparent: true, opacity: 0.55 }));
    ls.renderOrder = 9; group.add(ls);
    // текущая ячейка пилота и находка — пульсируют (единственная постоянная анимация в сцене)
    m.onBeforeRender = () => {
      if (!live.cur && !live.finds.length) return;
      const a = live.mesh?.geometry.getAttribute('color'); if (!a) return;
      const t = 0.5 + 0.5 * Math.sin(performance.now() / 380), ids = [live.cur, ...live.finds.map((f) => f.cell_id)].filter(Boolean);
      for (const id of ids) { const i0 = slot.get(id); if (i0 == null) continue; for (let k = 0; k < 4; k++) a.setW(i0 + k, 0.35 + 0.5 * t); }
      a.needsUpdate = true;
    };
    live.mesh = m; live.slot = slot; liveColors(); return true;
  }

  // ---------- 5) демо для жюри ----------
  let demoRun = 0;
  async function demo() {
    const my = ++demoRun, wait = (ms) => new Promise((ok) => setTimeout(ok, ms)), alive = () => my === demoRun;
    if (S.area?.kind !== 'place' && S.places?.length) { await ctx.openPlace(S.places[0]); }
    if (S.stand) ctx.exitStand();
    ctx.toast(L('demo1')); setRain(true); await wait(5000); if (!alive()) return;
    const s = S.area.spots.find((x) => x.kind === 'wet' || x.kind === 'salt') || S.area.spots[0];
    if (s) { ctx.toast(L('demo2')); ctx.showSpot(s); await wait(5000); if (!alive()) return; }
    ctx.toast(L('demo3')); lost.lkp = s?.c || S.area.meta.center; lost.hours = 3; buildZone(); showLost(); ctx.focus(lost.lkp, Math.min(0.9, 0.15 + lost.zone.rmaxKm / 12)); await wait(6000); if (!alive()) return;
    ctx.toast(L('demo4')); showTrip(); await wait(4000); if (!alive()) return;
    ctx.toast(L('demoDone'));
  }
  function vrZoneHere() { const c = ctx.pos(); if (!c || !S.area) return; lost.lkp = c; lost.hours = 3; lost.outside = false; buildZone(); showLost(); }
  const $ = (id) => document.getElementById(id);
  return { L, setRain, showRain, showTrip, showRules, showLost, openLost, refresh, onPick, buildFx, demo, vrZoneHere, get lost() { return lost; }, get drone() { return DP; }, calc: { circleStats, radiusFor }, wetSpots: null };
}
