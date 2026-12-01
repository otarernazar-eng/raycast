// SafeTrip · 3D-макет Мангистау. Реальный рельеф (SRTM) + спутник (Sentinel-2) + дороги OSM + результат assess.
// Полностью офлайн: three.js в ./vendor, данные в ./region, ./places, ./data. Наружу запросов нет.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { VRButton } from 'three/addons/webxr/VRButton.js';
import { initWalk } from './walk.js';
import { initSafety } from './safety.js';
import { decodeTrip, buildTrip } from './trip.js';

// ---------- тексты ----------
const I18N = {
  ru: { vpT: 'Видовые и важные точки', vpKind: { viewpoint: 'смотровая', hazard: 'опасность', fuel: 'заправка', medical: 'медицина', descent: 'спуск', sor: 'сор', permit: 'правила, оплата' }, conf_: { high: 'высокая', medium: 'средняя', low: 'низкая' }, srcConf: 'Источник · уверенность', scale1: 'Масштаб 1:1', standNote: 'Рельеф SRTM ~30–90 м: обрывы сглажены, реальные стены вертикальные, высота у кромки ±10–25 м. Камни и кусты — декорация для масштаба, не карта.', edgeWarn: '⚠ Кромка обрыва ~{d} м (данные ±30 м). Дальше не идите.', noWeather: 'Погода и сезон не показаны', slOk: 'склон пологий', slScree: 'крутой склон, осыпь', slCliff: 'обрыв (по рельефу ±25 м, реальный круче)', hereT: 'Что здесь', around: 'Обстановка вокруг', aRoad: 'Дорога', aSlope: 'Уклон', aSignal: 'Связь', aHome: 'Ближайшее жильё', aHouse: 'Ближайшая постройка', aFuel: 'Заправка', aWater: 'Вода', aMed: 'Медпункт', aSalt: 'Сор', aCliff: 'Обрыв', noRoad: 'дороги рядом нет (по OSM)', unknown: 'нет данных', none: 'не найдено в базе', inSalt: 'точка на солончаке — после дождя не проехать', sigYes: 'вероятно есть', sigNo: 'вероятно нет', dangerN: 'Опасностей: {n}', straight: 'расстояния по прямой', walk: '🚶 Пройтись здесь', dirs: ['на север', 'на северо-восток', 'на восток', 'на юго-восток', 'на юг', 'на юго-запад', 'на запад', 'на северо-запад'], profileT: 'Профиль дороги', profileSub: '{name}, {km} км, перепад {h} м', earth: '🌍 Как Google Earth', tour: '🧭 Тур: смотровые и опасности', nextSpot: 'Следующее ▶', up: '⬆ Взгляд дрона (+120 м)', down: '⬇ На землю', sosT: 'SOS', foundT: 'Человек? {c}%', searchArea: 'Зона поиска дрона', found: 'Находка нейросети', conf: 'Уверенность', frame: 'Кадр', checkEye: 'Проверьте глазами: камни и кусты дают ложные срабатывания. Решение принимает оператор.', nocovS: 'Нет связи ~{l} км', nocovL: 'Здесь, вероятно, пропадает мобильная связь: дальше ~{l} км дороги без сети', nocovM: 'До этой точки отправьте близким маршрут и контрольное время возвращения, подготовьте SOS-текст. Дальше связи не ждите.', covEst: 'Оценка по вышкам ({src}), радиус ~{r} км. Каньоны и чинки могут закрывать сигнал — не замер.', lg_cov: 'зона связи (оценка)', covAt: 'Связь здесь', covYes: 'вероятно есть', covNo: 'вероятно нет', noTowers: 'Нет данных о вышках — зона связи не рассчитана.', demo: 'демо-слои', exag: 'Рельеф ×', fly: '▶ Пролёт по маршруту', stop: '■ Стоп', evidence: 'Основание',
    measure: 'Что делать', rules: 'Правила из базы', source: 'Источник', lg_red: 'опасно', lg_yellow: 'внимание',
    lg_green: 'без факторов', lg_sor: 'солончак (сор)', lg_cliff: 'линия обрыва', lg_road: 'дорога OSM', day: 'день', where: 'место',
    asof: 'Данные от {d}. Фактическая обстановка может измениться.', next: 'Впереди: {n} через {km} км',
    clear: 'Участок без факторов риска', km: 'км', back: '← Мангистау', places: 'Места', hard: 'Сложные места на дорогах',
    noHard: 'Расчёт не нашёл крутых спусков, обрывов у дороги или сора на дорогах OSM этого района.',
    zoom: '🔍 Приблизить', stand: '👁 Встать здесь', exitStand: '↩ К макету', est: 'Оценка по рельефу ~30 м (SRTM) и дорогам OSM — не замер на месте.',
    loading: 'Загружаю макет…', noTiles: 'Нет данных региона', noTilesHow: 'Один раз, пока есть интернет, скачайте рельеф, спутник и дороги OSM (команда ниже). Выдуманный рельеф не показываем. Подробности: README.md рядом с макетом.', asofNone: 'Данных региона нет: макет без рельефа. Фактическая обстановка может отличаться.', noNode: 'Узел маршрута', road: 'Дорога', coords: 'Координаты', coordSrc: 'Координаты места',
    vrHint: 'Левый курок — меню перед собой. Правый луч — выбрать, второй раз — встать на место. Левый стик — идти, правый — поворот и подъём. Захват — назад.', vrHintTable: 'Макет: правый стик вперёд/назад — приблизить/отдалить, влево/вправо — вращать. Левый стик — двигать карту. Правый луч — выбрать место. Левый курок — меню.', lookHint: 'Мышь — осмотреться · W/A/S/D — идти · Q/E — вниз/вверх · Shift — быстрее · Esc — выйти',
    steepS: 'Уклон {p}%', cliffS: 'Обрыв ~{h} м (по рельефу ±25 м)', cliffS0: 'Обрыв (высота не определена)', cliffEdgeAt: 'у самой кромки (данные ±30 м)', cliffEdgeTo: 'до кромки {d}', saltS: 'Сор {l} м',
    steepL: 'Крутой участок дороги: уклон до {p}%, перепад {h} м на {l} м', cliffL: 'Дорога у кромки обрыва: {d} м до края', cliffL0: 'Дорога проходит у самой кромки обрыва (ближе ±30 м по данным не определить)',
    saltL: 'Дорога идёт по солончаку {l} м', steepM: 'Пониженная передача, без обгонов и резких манёвров; не проезжать в темноте.',
    cliffM: 'Не останавливаться и не ставить лагерь у кромки; держаться дальше 50 м от края (положение кромки по данным ±30 м).',
    saltM: 'После дождя не ехать: проверьте осадки за 72 ч (порог 5 мм) и ищите объезд.', open: 'Открыть',
    levels: { red: 'опасно', yellow: 'внимание', green: 'зелёный', info: 'инфо', insufficient_data: 'нет данных' } },
  kk: { vpT: 'Көрнекі және маңызды нүктелер', vpKind: { viewpoint: 'көрініс алаңы', hazard: 'қауіп', fuel: 'жанармай', medical: 'медицина', descent: 'түсу', sor: 'сор', permit: 'ережелер, төлем' }, conf_: { high: 'жоғары', medium: 'орташа', low: 'төмен' }, srcConf: 'Дереккөз · сенімділік', scale1: 'Масштаб 1:1', standNote: 'SRTM бедері ~30–90 м: жарлар тегістелген, шын қабырғалар тік, жиектегі биіктік ±10–25 м. Тастар мен бұталар — масштаб үшін безендіру, карта емес.', edgeWarn: '⚠ Жар жиегі ~{d} м (дерек ±30 м). Әрі қарай жүрмеңіз.', noWeather: 'Ауа райы мен маусым көрсетілмейді', slOk: 'баурай жайпақ', slScree: 'тік баурай, құлама тас', slCliff: 'жар (бедер ±25 м, шын мәнінде тігірек)', hereT: 'Мұнда не бар', around: 'Айналадағы жағдай', aRoad: 'Жол', aSlope: 'Еңіс', aSignal: 'Байланыс', aHome: 'Ең жақын елді мекен', aHouse: 'Ең жақын құрылыс', aFuel: 'Жанармай', aWater: 'Су', aMed: 'Медпункт', aSalt: 'Сор', aCliff: 'Жар', noRoad: 'жақын маңда жол жоқ (OSM)', unknown: 'дерек жоқ', none: 'базада табылмады', inSalt: 'нүкте сор үстінде — жаңбырдан кейін өтпейді', sigYes: 'бар болуы мүмкін', sigNo: 'жоқ болуы мүмкін', dangerN: 'Қауіптер: {n}', straight: 'қашықтық түзу сызықпен', walk: '🚶 Осында жүріп көру', dirs: ['солтүстікке', 'солтүстік-шығысқа', 'шығысқа', 'оңтүстік-шығысқа', 'оңтүстікке', 'оңтүстік-батысқа', 'батысқа', 'солтүстік-батысқа'], profileT: 'Жол профилі', profileSub: '{name}, {km} км, биіктік айырмасы {h} м', earth: '🌍 Google Earth сияқты', tour: '🧭 Тур: көрініс алаңдары мен қауіптер', nextSpot: 'Келесі ▶', up: '⬆ Дрон көзімен (+120 м)', down: '⬇ Жерге', sosT: 'SOS', foundT: 'Адам? {c}%', searchArea: 'Дронмен іздеу аймағы', found: 'Нейрожелі тапқан', conf: 'Сенімділік', frame: 'Кадр', checkEye: 'Көзбен тексеріңіз: тастар мен бұталар қате нәтиже береді. Шешімді оператор қабылдайды.', nocovS: 'Байланыс жоқ ~{l} км', nocovL: 'Мұнда ұялы байланыс жоғалуы мүмкін: әрі қарай ~{l} км жол байланыссыз', nocovM: 'Осы нүктеге дейін жақындарыңызға маршрут пен оралу уақытын жіберіңіз, SOS мәтінін дайындаңыз. Әрі қарай байланыс күтпеңіз.', covEst: 'Мұнаралар бойынша бағалау ({src}), радиусы ~{r} км. Шатқалдар мен шыңдар сигналды жабуы мүмкін — өлшем емес.', lg_cov: 'байланыс аймағы (бағалау)', covAt: 'Мұндағы байланыс', covYes: 'бар болуы мүмкін', covNo: 'жоқ болуы мүмкін', noTowers: 'Мұнаралар туралы дерек жоқ — байланыс аймағы есептелмеді.', demo: 'демо-қабаттар', exag: 'Бедер ×', fly: '▶ Маршрутпен ұшу', stop: '■ Тоқта', evidence: 'Негіздеме',
    measure: 'Не істеу керек', rules: 'Базадағы ережелер', source: 'Дереккөз', lg_red: 'қауіпті', lg_yellow: 'назар аударыңыз',
    lg_green: 'қауіп жоқ', lg_sor: 'сор', lg_cliff: 'жар жиегі', lg_road: 'OSM жолы', day: 'күн', where: 'орын',
    asof: 'Деректер {d} күнгі. Нақты жағдай өзгеруі мүмкін.', next: 'Алда: {n}, {km} км кейін',
    clear: 'Бұл учаскеде қауіп факторы жоқ', km: 'км', back: '← Маңғыстау', places: 'Орындар', hard: 'Жолдағы күрделі жерлер',
    noHard: 'Есеп бұл аудандағы OSM жолдарынан тік еңіс, жар немесе сор таппады.',
    zoom: '🔍 Жақындату', stand: '👁 Осында тұру', exitStand: '↩ Макетке', est: 'Бедер (~30 м, SRTM) мен OSM жолдары бойынша бағалау — жергілікті өлшем емес.',
    loading: 'Макет жүктелуде…', noTiles: 'Аймақ деректері жоқ', noTilesHow: 'Бір рет, интернет бар кезде, бедер, спутник және OSM жолдарын жүктеңіз (төмендегі команда). Ойдан шығарылған бедерді көрсетпейміз. Толығырақ: макет жанындағы README.md.', asofNone: 'Аймақ деректері жоқ: макет бедерсіз. Нақты жағдай басқаша болуы мүмкін.', noNode: 'Бағыт түйіні', road: 'Жол', coords: 'Координаттар', coordSrc: 'Орын координаттары',
    vrHint: 'Сол шүріппе — мәзір. Оң сәуле — таңдау, екінші рет — сол жерге тұру. Сол стик — жүру, оң стик — бұрылу және көтерілу. Ұстау — артқа.', vrHintTable: 'Макет: оң стик алға/артқа — жақындату/алыстату, солға/оңға — бұру. Сол стик — картаны жылжыту. Оң сәуле — орын таңдау. Сол шүріппе — мәзір.', lookHint: 'Тышқан — қарау · W/A/S/D — жүру · Q/E — төмен/жоғары · Shift — жылдам · Esc — шығу',
    steepS: 'Еңіс {p}%', cliffS: 'Жар ~{h} м (бедер бойынша ±25 м)', cliffS0: 'Жар (биіктігі анықталмаған)', cliffEdgeAt: 'дәл жиегінде (дерек ±30 м)', cliffEdgeTo: 'жиегіне дейін {d}', saltS: 'Сор {l} м',
    steepL: 'Жолдың тік учаскесі: еңіс {p}%-ға дейін, {l} м-де {h} м айырма', cliffL: 'Жол жар жиегіне жақын: шетіне дейін {d} м', cliffL0: 'Жол жардың дәл жиегімен өтеді (дерек дәлдігі ±30 м, жақынырақ анықтау мүмкін емес)',
    saltL: 'Жол сор арқылы {l} м өтеді', steepM: 'Төмен беріліспен, басып озбай, кенет маневрсіз жүріңіз; қараңғыда жүрмеңіз.',
    cliffM: 'Жар жиегінде тоқтамаңыз, лагерь құрмаңыз; шетінен 50 м-ден алыс болыңыз (жиектің орны ±30 м).',
    saltM: 'Жаңбырдан кейін жүрмеңіз: 72 сағаттағы жауын-шашынды тексеріңіз (шегі 5 мм), айналма жол іздеңіз.', open: 'Ашу',
    levels: { red: 'қауіпті', yellow: 'назар', green: 'жасыл', info: 'ақпарат', insufficient_data: 'дерек жоқ' } },
  en: { vpT: 'Viewpoints and key points', vpKind: { viewpoint: 'viewpoint', hazard: 'hazard', fuel: 'fuel', medical: 'medical', descent: 'descent', sor: 'salt flat', permit: 'rules, fees' }, conf_: { high: 'high', medium: 'medium', low: 'low' }, srcConf: 'Source · confidence', scale1: 'Scale 1:1', standNote: 'SRTM terrain ~30–90 m: cliffs are smoothed, real walls are vertical, height at the edge ±10–25 m. Rocks and bushes are decoration for scale, not a map.', edgeWarn: '⚠ Cliff edge ~{d} m (data ±30 m). Do not go further.', noWeather: 'Weather and season not shown', slOk: 'gentle slope', slScree: 'steep slope, scree', slCliff: 'cliff (terrain ±25 m, real one is steeper)', hereT: 'What is here', around: 'Surroundings', aRoad: 'Road', aSlope: 'Slope', aSignal: 'Signal', aHome: 'Nearest settlement', aHouse: 'Nearest building', aFuel: 'Fuel', aWater: 'Water', aMed: 'Medical help', aSalt: 'Salt flat', aCliff: 'Cliff', noRoad: 'no road nearby (OSM)', unknown: 'no data', none: 'not in the base', inSalt: 'point is on a salt flat — impassable after rain', sigYes: 'likely yes', sigNo: 'likely no', dangerN: 'Hazards: {n}', straight: 'straight-line distances', walk: '🚶 Walk around here', dirs: ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'], profileT: 'Road profile', profileSub: '{name}, {km} km, {h} m elevation range', earth: '🌍 Like Google Earth', tour: '🧭 Tour: viewpoints and hazards', nextSpot: 'Next ▶', up: '⬆ Drone view (+120 m)', down: '⬇ Back to ground', sosT: 'SOS', foundT: 'Person? {c}%', searchArea: 'Drone search area', found: 'Neural network find', conf: 'Confidence', frame: 'Frame', checkEye: 'Check by eye: rocks and bushes cause false alarms. The operator makes the call.', nocovS: 'No signal ~{l} km', nocovL: 'Mobile signal is likely lost here: ~{l} km of road ahead without coverage', nocovM: 'Before this point, send your route and return time to someone and prepare the SOS text. Do not count on signal beyond it.', covEst: 'Estimate from towers ({src}), radius ~{r} km. Canyons and escarpments can block the signal — not a measurement.', lg_cov: 'coverage zone (estimate)', covAt: 'Signal here', covYes: 'likely yes', covNo: 'likely no', noTowers: 'No tower data — coverage not calculated.', demo: 'demo layers', exag: 'Relief ×', fly: '▶ Fly the route', stop: '■ Stop', evidence: 'Evidence',
    measure: 'What to do', rules: 'Rules from the base', source: 'Source', lg_red: 'danger', lg_yellow: 'caution',
    lg_green: 'no factors', lg_sor: 'salt flat (sor)', lg_cliff: 'cliff edge', lg_road: 'OSM road', day: 'day', where: 'location',
    asof: 'Data as of {d}. Actual conditions may differ.', next: 'Ahead: {n} in {km} km',
    clear: 'No risk factors on this segment', km: 'km', back: '← Mangystau', places: 'Places', hard: 'Difficult spots on roads',
    noHard: 'No steep grades, cliff-side roads or salt-flat crossings found on OSM roads in this area.',
    zoom: '🔍 Zoom in', stand: '👁 Stand here', exitStand: '↩ Back to model', est: 'Estimate from ~30 m terrain (SRTM) and OSM roads — not a field measurement.',
    loading: 'Loading model…', noTiles: 'No region data', noTilesHow: 'Once, while online, download terrain, satellite imagery and OSM roads (command below). We do not show invented terrain. Details: README.md next to the model.', asofNone: 'No region data: the model has no terrain. Actual conditions may differ.', noNode: 'Route node', road: 'Road', coords: 'Coordinates', coordSrc: 'Place coordinates',
    vrHint: 'Left trigger — menu in front of you. Right ray — select, again — stand there. Left stick — walk, right stick — turn and rise. Grip — back.', vrHintTable: 'Table model: right stick forward/back — zoom in/out, left/right — rotate. Left stick — move the map. Right ray — pick a place. Left trigger — menu.', lookHint: 'Mouse — look · W/A/S/D — walk · Q/E — down/up · Shift — faster · Esc — exit',
    steepS: 'Grade {p}%', cliffS: 'Cliff ~{h} m (from terrain ±25 m)', cliffS0: 'Cliff (height unknown)', cliffEdgeAt: 'right at the edge (data ±30 m)', cliffEdgeTo: '{d} to the edge', saltS: 'Sor {l} m',
    steepL: 'Steep road section: up to {p}% grade, {h} m elevation change over {l} m', cliffL: 'Road near a cliff edge: {d} m to the edge', cliffL0: 'Road runs right along the cliff edge (data are ±30 m, cannot tell closer)',
    saltL: 'Road crosses a salt flat for {l} m', steepM: 'Low gear, no overtaking or sharp manoeuvres; do not drive it in the dark.',
    cliffM: 'Do not stop or camp at the edge; stay more than 50 m away (edge position in the data is ±30 m).',
    saltM: 'Do not drive after rain: check 72 h precipitation (threshold 5 mm) and look for a detour.', open: 'Open',
    levels: { red: 'danger', yellow: 'caution', green: 'green', info: 'info', insufficient_data: 'no data' } },
};
const COLORS = { red: 0xC42B2B, yellow: 0xF2A900, green: 0x3e8657, info: 0x1f6f93, place: 0x2b241d };
const TABLE = 1.6, WORLD_POS = new THREE.Vector3(0, 0.8, -1.0), TEX_MAX = 4096;
const CAR_HW = /^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|service|track|road)/;

const $ = (id) => document.getElementById(id);
const S = { lang: 'ru', exag: 3, cfg: {}, places: null, area: null, route: null, risks: null, demo: false, stand: null, selected: null };
const t = (k) => I18N[S.lang][k] ?? I18N.ru[k] ?? k;
const fmt = (s, o) => s.replace(/\{(\w+)\}/g, (_, k) => o[k]);
const nm = (o) => o?.[`name_${S.lang}`] || o?.name_ru || o?.name || o?.code || '';

// ---------- загрузка ----------
async function getJSON(url, optional = false) {
  try { const r = await fetch(url, { cache: 'no-store' }); if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`); return await r.json(); }
  catch (e) { if (optional) return null; throw e; }
}
const loadImage = (src) => new Promise((ok) => { const im = new Image(); im.onload = () => ok(im); im.onerror = () => ok(null); im.src = src; });
const lon2tx = (lon, z) => (lon + 180) / 360 * 2 ** z;
const lat2ty = (lat, z) => { const r = lat * Math.PI / 180; return (1 - Math.asinh(Math.tan(r)) / Math.PI) / 2 * 2 ** z; };
const ty2lat = (ty, z) => 180 / Math.PI * Math.atan(Math.sinh(Math.PI - 2 * Math.PI * ty / 2 ** z));

async function mosaic(base, L) { // склеивает тайлы в один canvas
  const z = L.zoom, [x0, x1] = L.x_range, [y0, y1] = L.y_range;
  const cv = document.createElement('canvas'); cv.width = (x1 - x0 + 1) * 256; cv.height = (y1 - y0 + 1) * 256;
  const cx = cv.getContext('2d', { willReadFrequently: true }); let missing = 0;
  const jobs = [];
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++)
    jobs.push(loadImage(`${base}/${L.path}/${z}/${x}/${y}.${L.ext || 'png'}`).then((im) => { if (im) cx.drawImage(im, (x - x0) * 256, (y - y0) * 256); else missing++; }));
  await Promise.all(jobs);
  return { cv, cx, missing };
}
function cropBox(L, bbox) { // пиксели мозаики, соответствующие bbox
  const [w, s, e, n] = bbox, z = L.zoom;
  return { u0: (lon2tx(w, z) - L.x_range[0]) * 256, u1: (lon2tx(e, z) - L.x_range[0]) * 256,
           v0: (lat2ty(n, z) - L.y_range[0]) * 256, v1: (lat2ty(s, z) - L.y_range[0]) * 256 };
}
// метров в градусе на широте φ (эллипсоид WGS84): по широте меняется от 110 574 до 111 694 м, на 43.4° — ≈111 100 м
function degM(lat) {
  const f = lat * Math.PI / 180;
  return { mPerLat: 111132.954 - 559.822 * Math.cos(2 * f) + 1.175 * Math.cos(4 * f), mPerLon: 111412.84 * Math.cos(f) - 93.5 * Math.cos(3 * f) };
}
async function loadTerrain(base, dem, bbox, gridMax) {
  const { cv, cx, missing } = await mosaic(base, dem);
  const W = cv.width, H = cv.height, px = cx.getImageData(0, 0, W, H).data;
  const elevPx = (u, v) => {   // u, v — в координатах краёв пикселей; значение пикселя k относится к центру k + 0.5
    u -= 0.5; v -= 0.5;
    u = Math.min(Math.max(u, 0), W - 1.001); v = Math.min(Math.max(v, 0), H - 1.001);
    const iu = Math.floor(u), iv = Math.floor(v), fu = u - iu, fv = v - iv;
    const e = (a, b) => { const k = (b * W + a) * 4; return px[k] * 256 + px[k + 1] + px[k + 2] / 256 - 32768; };
    return (e(iu, iv) * (1 - fu) + e(iu + 1, iv) * fu) * (1 - fv) + (e(iu, iv + 1) * (1 - fu) + e(iu + 1, iv + 1) * fu) * fv;
  };
  const [w, s, e, n] = bbox, { u0, u1, v0, v1 } = cropBox(dem, bbox);
  const lat0 = (s + n) / 2, lon0 = (w + e) / 2, { mPerLon, mPerLat } = degM(lat0);
  const widthM = (e - w) * mPerLon, heightM = (n - s) * mPerLat, aspect = widthM / heightM;
  const gw = aspect >= 1 ? gridMax : Math.max(32, Math.round(gridMax * aspect));
  const gh = aspect >= 1 ? Math.max(32, Math.round(gridMax / aspect)) : gridMax;
  const elev = new Float32Array(gw * gh); let mn = Infinity, mx = -Infinity;
  for (let j = 0; j < gh; j++) for (let i = 0; i < gw; i++) {
    const v = elevPx(u0 + (u1 - u0) * i / (gw - 1), v0 + (v1 - v0) * j / (gh - 1));
    elev[j * gw + i] = v; if (v < mn) mn = v; if (v > mx) mx = v;
  }
  return { z: dem.zoom, bbox, gw, gh, elev, min: mn, max: mx, lon0, lat0, mPerLon, mPerLat, widthM, heightM,
           scale: TABLE / Math.max(widthM, heightM), ty0: lat2ty(n, dem.zoom), ty1: lat2ty(s, dem.zoom), missing };
}
async function loadSat(base, sat, bbox) {
  if (!sat) return null;
  const { cv, missing } = await mosaic(base, sat);
  if (missing === (sat.x_range[1] - sat.x_range[0] + 1) * (sat.y_range[1] - sat.y_range[0] + 1)) return null;
  const { u0, u1, v0, v1 } = cropBox(sat, bbox);
  const sw = u1 - u0, sh = v1 - v0, k = Math.min(1, TEX_MAX / Math.max(sw, sh));
  const out = document.createElement('canvas'); out.width = Math.round(sw * k); out.height = Math.round(sh * k);
  out.getContext('2d').drawImage(cv, u0, v0, sw, sh, 0, 0, out.width, out.height);
  return out;
}

// ---------- геометрия ----------
const G = () => S.area.grid;
function gridUV(lon, lat) { const g = G(), [w, , e] = g.bbox; return [(lon - w) / (e - w), (lat2ty(lat, g.z) - g.ty0) / (g.ty1 - g.ty0)]; }
function elevAtLL(lon, lat) {
  const g = G(); let [u, v] = gridUV(lon, lat);
  u = Math.min(Math.max(u, 0), 1) * (g.gw - 1.001); v = Math.min(Math.max(v, 0), 1) * (g.gh - 1.001);
  const i = Math.floor(u), j = Math.floor(v), fu = u - i, fv = v - j, E = g.elev, W = g.gw;
  return (E[j * W + i] * (1 - fu) + E[j * W + i + 1] * fu) * (1 - fv) + (E[(j + 1) * W + i] * (1 - fu) + E[(j + 1) * W + i + 1] * fu) * fv;
}
function toLocal(lon, lat, lift = 0) {
  const g = G();
  return new THREE.Vector3((lon - g.lon0) * g.mPerLon * g.scale, (elevAtLL(lon, lat) - g.min) * S.exag * g.scale + lift, -(lat - g.lat0) * g.mPerLat * g.scale);
}
const inBBox = ([lon, lat]) => { const [w, s, e, n] = G().bbox; return lon >= w && lon <= e && lat >= s && lat <= n; };
const meters = (a, b) => Math.hypot((b[0] - a[0]) * G().mPerLon, (b[1] - a[1]) * G().mPerLat);
const linesOf = (fc) => (fc?.features || []).flatMap((f) => {
  const g = f.geometry; if (!g) return [];
  if (g.type === 'LineString') return [{ cs: g.coordinates, p: f.properties || {}, id: f.id }];
  if (g.type === 'MultiLineString') return g.coordinates.map((cs) => ({ cs, p: f.properties || {}, id: f.id }));
  return [];
});
const polysOf = (fc) => (fc?.features || []).flatMap((f) => {
  const g = f.geometry; if (!g) return [];
  return g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : [];
});

// ---------- текстура: спутник или гипсометрия + слои ----------
function hypso(tn) {
  const st = [[0, [214, 200, 168]], [0.25, [196, 170, 128]], [0.5, [170, 132, 92]], [0.75, [150, 112, 80]], [1, [238, 230, 214]]];
  for (let k = 1; k < st.length; k++) if (tn <= st[k][0]) { const [a, ca] = st[k - 1], [b, cb] = st[k], f = (tn - a) / (b - a); return ca.map((c, i) => c + (cb[i] - c) * f); }
  return st.at(-1)[1];
}
function buildTexture(A) {
  const g = A.grid, aspect = g.widthM / g.heightM;
  const TW = A.sat ? A.sat.width : (aspect >= 1 ? 2048 : Math.round(2048 * aspect)), TH = A.sat ? A.sat.height : (aspect >= 1 ? Math.round(2048 / aspect) : 2048);
  const cv = document.createElement('canvas'); cv.width = TW; cv.height = TH; const cx = cv.getContext('2d');
  if (A.sat) cx.drawImage(A.sat, 0, 0);
  else {
    const img = cx.createImageData(TW, TH), cell = g.widthM / (g.gw - 1), range = Math.max(1, g.max - g.min);
    const E = (i, j) => g.elev[Math.min(g.gh - 1, Math.max(0, j)) * g.gw + Math.min(g.gw - 1, Math.max(0, i))];
    for (let y = 0; y < TH; y++) for (let x = 0; x < TW; x++) {
      const i = Math.round(x / (TW - 1) * (g.gw - 1)), j = Math.round(y / (TH - 1) * (g.gh - 1));
      const dzdx = (E(i + 1, j) - E(i - 1, j)) / (2 * cell), dzdy = (E(i, j + 1) - E(i, j - 1)) / (2 * cell);
      const nx = -dzdx * 2.5, ny = dzdy * 2.5, len = Math.hypot(nx, ny, 1);
      const shade = Math.max(0.25, (-0.6 * nx + 0.6 * ny + 0.55) / len / 0.9), c = hypso((E(i, j) - g.min) / range), o = (y * TW + x) * 4;
      img.data[o] = Math.min(255, c[0] * shade); img.data[o + 1] = Math.min(255, c[1] * shade); img.data[o + 2] = Math.min(255, c[2] * shade); img.data[o + 3] = 255;
    }
    cx.putImageData(img, 0, 0);
  }
  const P = (c) => { const [u, v] = gridUV(c[0], c[1]); return [u * TW, v * TH]; };
  const trace = (cs) => cs.forEach((c, k) => { const [x, y] = P(c); k ? cx.lineTo(x, y) : cx.moveTo(x, y); });
  const pxPerM = TW / g.widthM;
  const L = A.layers;
  paintCoverage(cx, TW, TH);
  cx.lineJoin = 'round'; cx.lineCap = 'round';
  for (const poly of polysOf(L.salt)) { cx.beginPath(); poly.forEach(trace); cx.globalAlpha = 0.35; cx.fillStyle = '#ffffff'; cx.fill('evenodd'); cx.globalAlpha = 0.9; cx.strokeStyle = '#ffffff'; cx.lineWidth = 2; cx.stroke(); }
  if (S.rain) for (const poly of polysOf(L.salt)) { cx.beginPath(); poly.forEach(trace); cx.globalAlpha = 0.45; cx.fillStyle = '#C42B2B'; cx.fill('evenodd'); }
  cx.globalAlpha = 1;
  for (const r of linesOf(L.roads)) {
    if (!CAR_HW.test(r.p.highway || '')) continue;
    cx.beginPath(); trace(r.cs); cx.strokeStyle = S.rain && roadQuality(r.p).lv !== 'ok' ? 'rgba(214,48,39,.9)' : 'rgba(232,190,80,.75)';
    cx.lineWidth = Math.max(1.2, (/^(primary|secondary|trunk|tertiary)/.test(r.p.highway) ? 14 : 7) * pxPerM); cx.stroke();
  }
  for (const c of linesOf(L.cliffs)) { cx.beginPath(); trace(c.cs); cx.strokeStyle = '#e0402f'; cx.lineWidth = Math.max(2, 10 * pxPerM); cx.stroke(); }
  for (const Lr of A.extra || []) { // слои Команды из data/layers (sor, cliffs, restricted)
    const n = Lr.name.toLowerCase();
    if (n.includes('sor') || n.includes('salt')) for (const poly of polysOf(Lr.data)) { cx.beginPath(); poly.forEach(trace); cx.globalAlpha = 0.6; cx.fillStyle = '#f4eedc'; cx.fill('evenodd'); cx.globalAlpha = 1; }
    if (n.includes('cliff')) for (const c of linesOf(Lr.data)) { cx.beginPath(); trace(c.cs); cx.strokeStyle = '#ff3b30'; cx.lineWidth = 4; cx.stroke(); }
    if (n.includes('restrict') || n.includes('permit')) for (const poly of polysOf(Lr.data)) { cx.beginPath(); poly.forEach(trace); cx.globalAlpha = 0.3; cx.fillStyle = '#8a5cf6'; cx.fill('evenodd'); cx.globalAlpha = 1; }
  }
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  return tex;
}

// ---------- связь: оценка по вышкам (OpenCelliD / OSM) или по слою coverage Команды ----------
const COV = { buckets: null, polys: null, r: 15, src: '' };
function initCoverage() {
  COV.r = S.cfg.coverage_radius_km || 15;
  const team = (S.extraLayers || []).find((L) => L.name.toLowerCase().includes('coverage'));
  if (team) { COV.polys = polysOf(team.data); COV.src = 'coverage.geojson'; return; }
  const feats = S.towers?.features || []; if (!feats.length) return;
  COV.buckets = new Map(); COV.src = (S.towers.properties?.sources || ['OSM']).join(', ');
  for (const f of feats) {
    const [lon, lat] = f.geometry.coordinates, rm = f.properties?.range_m;
    const r = rm ? Math.min(25, Math.max(3, rm / 1000)) : COV.r;
    const key = `${Math.floor(lon * 4)},${Math.floor(lat * 4)}`;
    if (!COV.buckets.has(key)) COV.buckets.set(key, []); COV.buckets.get(key).push([lon, lat, r]);
  }
}
const covKnown = () => !!(COV.buckets || COV.polys);
function covered(c) {
  if (COV.polys) return COV.polys.some((poly) => pointInPoly(c, poly));
  if (!COV.buckets) return true;
  const bx = Math.floor(c[0] * 4), by = Math.floor(c[1] * 4), { mPerLon: mLon, mPerLat: mLat } = degM(c[1]), R = 2;   // ±2 корзины по 0.25°: охват ≥ 40 км, больше радиуса любой вышки (≤ 25 км)
  for (let dx = -R; dx <= R; dx++) for (let dy = -R; dy <= R; dy++) for (const [lon, lat, r] of COV.buckets.get(`${bx + dx},${by + dy}`) || [])
    if (Math.hypot((lon - c[0]) * mLon, (lat - c[1]) * mLat) <= r * 1000) return true;
  return false;
}
// маршрут одной линией: участок «без связи» меряем вдоль всего пути, а не внутри одного OSM-way (way режутся на перекрёстках)
function routeChain() {
  const cs = [];
  for (const f of S.route?.features || []) for (const c of f.geometry?.coordinates || []) { const l = cs.at(-1); if (!l || l[0] !== c[0] || l[1] !== c[1]) cs.push(c); }
  return cs.length > 1 ? [{ cs, p: { name: S.route.properties?.trip_id || 'route', highway: 'route' }, id: null }] : null;
}
function noCoverageRuns(lines, step, minKm) { // точки, где по дороге пропадает связь, и длина участка без связи дальше
  const out = [];
  for (const r of lines) {
    const P = resample(r.cs, step); let start = null;
    const flush = (k) => { const km = (P[k].d - P[start].d) / 1000; if (km >= minKm) out.push({ c: P[start].c, km, road: r }); start = null; };
    P.forEach((q, k) => { const cov = covered(q.c); if (!cov && start === null) start = k; if (cov && start !== null) flush(k); });
    if (start !== null) flush(P.length - 1);
  }
  return out.sort((a, b) => b.km - a.km);
}
function paintCoverage(cx, TW, TH) {
  if (!covKnown()) return;
  const g = G(); cx.save(); cx.globalAlpha = 0.16; cx.fillStyle = '#1E7A46';
  if (COV.polys) { for (const poly of COV.polys) { cx.beginPath(); poly.forEach((ring) => ring.forEach((c, k) => { const [u, v] = gridUV(c[0], c[1]); k ? cx.lineTo(u * TW, v * TH) : cx.moveTo(u * TW, v * TH); })); cx.fill('evenodd'); } }
  else {
    const pxPerM = TW / g.widthM, [w, s, e, n] = g.bbox, padLon = 0.4, padLat = 0.3;
    for (const list of COV.buckets.values()) for (const [lon, lat, r] of list) {
      if (lon < w - padLon || lon > e + padLon || lat < s - padLat || lat > n + padLat) continue;
      const [u, v] = gridUV(lon, lat); cx.beginPath(); cx.arc(u * TW, v * TH, r * 1000 * pxPerM, 0, Math.PI * 2); cx.fill();
    }
  }
  cx.restore();
}

const ROADQ = { ru: { asphalt: 'асфальт', grader: 'грейдер, гравий', dirt: 'грунт', sand: 'песок', mud: 'грязь, солончак', track: 'грунтовая колея', bad: 'плохая колея', awful: 'очень плохая, почти бездорожье', fourwd: 'только полный привод', nosurf: 'покрытие не указано' }, kk: { asphalt: 'асфальт', grader: 'грейдер, қиыршық', dirt: 'топырақ жол', sand: 'құм', mud: 'батпақ, сор', track: 'топырақ із жол', bad: 'нашар із жол', awful: 'өте нашар, жолсыз дерлік', fourwd: 'тек толық жетекті', nosurf: 'жамылғы көрсетілмеген' }, en: { asphalt: 'asphalt', grader: 'graded gravel', dirt: 'dirt', sand: 'sand', mud: 'mud, salt flat', track: 'dirt track', bad: 'rough track', awful: 'very rough, nearly off-road', fourwd: '4WD only', nosurf: 'surface not specified' } };
// ---------- «Что здесь»: всё об опасностях в точке — дорога, уклон, связь, жильё, заправка, вода, медпункт, сор, обрыв ----------
const LV_ORDER = { ok: 0, info: 0, yellow: 1, red: 2 };
function roadQuality(p) {
  const q = ROADQ[S.lang] || ROADQ.ru, sf = (p.surface || '').toLowerCase(), tt = p.tracktype || '', sm = p.smoothness || '';
  const out = []; let lv = 'ok';
  const up = (l) => { if (LV_ORDER[l] > LV_ORDER[lv]) lv = l; };
  if (/^(asphalt|paved|concrete|paving_stones|chipseal)/.test(sf)) out.push(q.asphalt);
  else if (/^(compacted|gravel|fine_gravel|pebblestone)/.test(sf)) { out.push(q.grader); up('yellow'); }
  else if (/^(sand)/.test(sf)) { out.push(q.sand); up('red'); }
  else if (/^(mud|salt|clay)/.test(sf)) { out.push(q.mud); up('red'); }
  else if (/^(dirt|ground|earth|unpaved|grass)/.test(sf)) { out.push(q.dirt); up('yellow'); }
  else if (p.highway === 'track') { out.push(`${q.track} (${q.nosurf})`); up('yellow'); }
  else if (/^(primary|secondary|trunk|tertiary)/.test(p.highway || '')) out.push(q.asphalt);
  else { out.push(q.nosurf); up('yellow'); }
  if (/grade[45]/.test(tt) || /^(very_bad|horrible)/.test(sm)) { out.push(q.awful); up('red'); }
  else if (/grade3/.test(tt) || sm === 'bad') { out.push(q.bad); up('yellow'); }
  if (/^(very_horrible|impassable)/.test(sm)) { out.push(q.awful); up('red'); }
  if (p['4wd_only'] === 'yes') { out.push(q.fourwd); up('red'); }
  return { txt: [...new Set(out)].join(', '), lv };
}
function bearingWord(a, b) {
  const dx = (b[0] - a[0]) * Math.cos(a[1] * Math.PI / 180), dy = b[1] - a[1];
  const ang = (Math.atan2(dx, dy) * 180 / Math.PI + 360) % 360;
  return t('dirs')[Math.round(ang / 45) % 8];
}
function nearestOf(c, feats, pred) {
  let best = null;
  for (const f of feats || []) { if (pred && !pred(f)) continue; const g = f.geometry?.coordinates; if (!g) continue; const d = meters(c, g); if (!best || d < best.d) best = { d, f }; }
  return best;
}
const km = (m) => (m < 1000 ? `${Math.round(m / 10) * 10} м` : `${(m / 1000).toFixed(m < 10000 ? 1 : 0)} ${t('km')}`);
const poiName = (f) => f.properties?.[`name_${S.lang}`] || f.properties?.name || f.properties?.name_ru || f.properties?.place || '';
function analyzePoint(c) {
  const A = S.area, rows = [], add = (icon, k, v, lv) => rows.push({ icon, k, v, lv });
  // дорога
  let road = null, rd = Infinity;
  for (const r of linesOf(A?.layers?.roads)) {
    if (!CAR_HW.test(r.p.highway || '')) continue;
    for (let i = 0; i < r.cs.length - 1; i++) {
      const a = r.cs[i], b = r.cs[i + 1], n = Math.max(1, Math.ceil(meters(a, b) / 30));
      for (let k = 0; k <= n; k++) { const q = [a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n], d = meters(c, q); if (d < rd) { rd = d; road = r; } }
    }
  }
  if (A?.layers?.roads) {
    if (road && rd < 200) { const q = roadQuality(road.p); add('road', t('aRoad'), q.txt + (road.p.name ? ` (${road.p.name})` : ''), q.lv); }
    else add('road', t('aRoad'), t('noRoad'), 'red');
  }
  // уклон местности (по рельефу, на 60 м)
  const d = 30, gx = (elevAtLL(c[0] + d / G().mPerLon, c[1]) - elevAtLL(c[0] - d / G().mPerLon, c[1])) / (2 * d);
  const gy = (elevAtLL(c[0], c[1] + d / G().mPerLat) - elevAtLL(c[0], c[1] - d / G().mPerLat)) / (2 * d), sl = Math.round(Math.hypot(gx, gy) * 100);
  // шкала для пешехода (не для машины): < 30% — норма, 30–60% — крутой склон/осыпь, > 60% — обрыв (SRTM занижает крутизну чинков)
  add('steep', t('aSlope'), `${sl}% · ${Math.round(elevAtLL(c[0], c[1]))} м · ${t(sl >= 60 ? 'slCliff' : sl >= 30 ? 'slScree' : 'slOk')}`, sl >= 60 ? 'red' : sl >= 30 ? 'yellow' : 'ok');
  // связь
  if (covKnown()) add('nocov', t('aSignal'), covered(c) ? t('sigYes') : t('sigNo'), covered(c) ? 'ok' : 'red');
  else add('nocov', t('aSignal'), t('unknown'), 'yellow');
  // сор, обрыв
  if (polysOf(A?.layers?.salt).some((poly) => pointInPoly(c, poly))) add('salt', t('aSalt'), t('inSalt'), 'red');
  const cl = nearestOf(c, linesOf(A?.layers?.cliffs).flatMap((x) => resample(x.cs, 25).map((q) => ({ geometry: { coordinates: q.c } }))));
  if (cl && cl.d < 300) add('cliff', t('aCliff'), cl.d < CLIFF_ACC ? t('cliffEdgeAt') : fmt(t('cliffEdgeTo'), { d: km(cl.d) }), cl.d < CLIFF_RED ? 'red' : cl.d < CLIFF_YEL ? 'yellow' : 'ok');
  // жильё и помощь
  const P = S.poi?.features;
  const st = nearestOf(c, P, (f) => f.properties.kind === 'settlement');
  if (st) add('place', t('aHome'), `${poiName(st.f)}, ${km(st.d)} ${bearingWord(c, st.f.geometry.coordinates)}`, st.d > 30000 ? 'red' : st.d > 10000 ? 'yellow' : 'ok');
  else add('place', t('aHome'), P ? t('none') : t('unknown'), 'yellow');
  const bl = nearestOf(c, A?.layers?.buildings?.features);
  if (bl && bl.d < 20000) add('house', t('aHouse'), `${km(bl.d)} ${bearingWord(c, bl.f.geometry.coordinates)}`, bl.d > 5000 ? 'yellow' : 'ok');
  for (const [kind, label, red, yellow, icon] of [['fuel', t('aFuel'), 80000, 40000, 'fuel'], ['water', t('aWater'), 30000, 10000, 'water'], ['medical', t('aMed'), 60000, 25000, 'med']]) {
    const n = nearestOf(c, P, (f) => f.properties.kind === kind);
    if (n) add(icon, label, `${poiName(n.f) ? poiName(n.f) + ', ' : ''}${km(n.d)} ${bearingWord(c, n.f.geometry.coordinates)}`, n.d > red ? 'red' : n.d > yellow ? 'yellow' : 'ok');
    else add(icon, label, P ? t('none') : t('unknown'), P ? 'red' : 'yellow');
  }
  const worst = rows.reduce((m, r) => (LV_ORDER[r.lv] > LV_ORDER[m] ? r.lv : m), 'ok');
  return { c, rows, worst, n: rows.filter((r) => r.lv === 'red').length, settlement: st };
}
function analysisHtml(an) {
  const dot = { ok: 'var(--ok)', yellow: 'var(--caution)', red: 'var(--danger)', info: 'var(--water)' };
  return `<div class="an"><div class="an-h"><b>${t('around')}</b><span>${fmt(t('dangerN'), { n: an.n })}</span></div>`
    + an.rows.map((r) => `<div class="an-r"><span class="an-d" style="background:${dot[r.lv]}"></span><span class="an-k">${r.k}</span><span class="an-v">${r.v}</span></div>`).join('')
    + `<div class="an-f">${t('straight')} · OSM ${S.poi?.properties?.downloaded_at?.slice(0, 10) || ''}</div></div>`;
}

// ---------- «сложные места»: расчёт по дорогам OSM и рельефу ----------
function resample(cs, step) {
  const out = [{ c: cs[0], d: 0 }]; let d = 0;
  for (let k = 0; k < cs.length - 1; k++) {
    const a = cs[k], b = cs[k + 1], len = meters(a, b), n = Math.max(1, Math.ceil(len / step));
    for (let s = 1; s <= n; s++) out.push({ c: [a[0] + (b[0] - a[0]) * s / n, a[1] + (b[1] - a[1]) * s / n], d: d + len * s / n });
    d += len;
  }
  return out;
}
function pointInPoly(pt, poly) {
  let inside = false;
  for (const ring of poly) for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < (xj - xi) * (pt[1] - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
// Пороги обрыва едины для всего приложения. Погрешность положения кромки по OSM и SRTM ±20–30 м, поэтому «красный» до 50 м, «внимание» до 150 м.
const CLIFF_RED = 50, CLIFF_YEL = 150, STEEP_MIN_H = 10, CLIFF_ACC = 30, CLIFF_H_ERR = 25;
// Высота обрыва по рельефу: перепад (max − min) высот в круге вокруг точки кромки. SRTM сглаживает стену на 30–90 м,
// поэтому радиус не меньше 75 м и двух ячеек сетки. Точка вне сетки, нет высот или перепад не больше погрешности
// (±25 м: «~10 м ±25 м» ничего не говорит и занижает опасность) — высота не определена (null): подписываем честно
// «высота не определена», а не «0 м». Реальная стена обычно выше: SRTM её сглаживает.
function cliffDrop(c) {
  const g = G(); if (!g?.elev?.length || !(g.gw > 1) || !(g.gh > 1)) return null;
  const [u0, v0] = gridUV(c[0], c[1]); if (!(u0 >= 0 && u0 <= 1 && v0 >= 0 && v0 <= 1)) return null;
  const cellM = (g.bbox[2] - g.bbox[0]) * g.mPerLon / (g.gw - 1), R = Math.max(75, 2 * cellM), step = Math.max(10, cellM / 2);
  let lo = Infinity, hi = -Infinity;
  for (let dx = -R; dx <= R; dx += step) for (let dy = -R; dy <= R; dy += step) {
    if (dx * dx + dy * dy > R * R) continue;
    const q = [c[0] + dx / g.mPerLon, c[1] + dy / g.mPerLat], [u, v] = gridUV(q[0], q[1]);
    if (!(u >= 0 && u <= 1 && v >= 0 && v <= 1)) continue;
    const e = elevAtLL(q[0], q[1]); if (!Number.isFinite(e)) continue;
    if (e < lo) lo = e; if (e > hi) hi = e;
  }
  const h = hi - lo;
  return Number.isFinite(h) && h > CLIFF_H_ERR ? Math.round(h / 5) * 5 : null;
}
function computeSpots(A) {
  const roads = linesOf(A.layers.roads).filter((r) => CAR_HW.test(r.p.highway || '') && r.cs.some(inBBox));
  const cliffPts = linesOf(A.layers.cliffs).flatMap((c) => resample(c.cs, 20).map((q) => q.c));
  const salt = polysOf(A.layers.salt);
  const spots = [];
  const roadInfo = (r) => [r.p.name, r.p.highway, r.p.surface, r.p.tracktype].filter(Boolean).join(' · ');
  for (const r of roads) {
    const P = resample(r.cs, 25); if (P.length < 4) continue;
    const raw = P.map((q) => elevAtLL(q.c[0], q.c[1]));
    const e = raw.map((_, i) => { let s = 0, n = 0; for (let k = Math.max(0, i - 2); k <= Math.min(raw.length - 1, i + 2); k++) { s += raw[k]; n++; } return s / n; });
    // 1) уклон на окне 150 м
    let run = null; const runs = [];
    for (let i = 0, j = 0; i < P.length; i++) {
      while (j < P.length - 1 && P[j].d - P[i].d < 150) j++;
      if (P[j].d - P[i].d < 150) break;
      const sl = (e[j] - e[i]) / (P[j].d - P[i].d);
      if (Math.abs(sl) >= 0.08) { if (run && i <= run.j) { run.j = Math.max(run.j, j); if (Math.abs(sl) > Math.abs(run.sl)) run.sl = sl; } else { run = { i, j, sl }; runs.push(run); } }
    }
    for (const u of runs) {
      const len = P[u.j].d - P[u.i].d, h = Math.abs(e[u.j] - e[u.i]), p = Math.round(Math.abs(u.sl) * 100);
      if (h < STEEP_MIN_H) continue;                           // меньше 10 м перепада — в пределах шума SRTM, не показываем
      const m = e[u.i] >= e[u.j] ? u.i : u.j;                  // метка на бровке: водителю важно начало спуска
      spots.push({ kind: 'steep', c: P[m].c, level: p >= 15 ? 'red' : 'yellow', score: p * (1 + len / 600), v: { p, h: Math.round(h), l: Math.round(len / 10) * 10 }, road: roadInfo(r), osm: r.id });
    }
    // 2) дорога у кромки обрыва
    if (cliffPts.length) {
      let best = null;
      for (const q of P) {
        let md = Infinity, mc = null; for (const c of cliffPts) { const dd = meters(q.c, c); if (dd < md) { md = dd; mc = c; } }
        if (md < CLIFF_YEL && (!best || md < best.md)) best = { md, c: q.c, edge: mc };
      }
      // d — расстояние от дороги до линии обрыва (OSM), h — высота стены по рельефу или null, если не определить
      if (best) spots.push({ kind: 'cliff', c: best.c, level: best.md < CLIFF_RED ? 'red' : 'yellow', score: 60 - best.md, v: { d: Math.round(best.md), h: cliffDrop(best.edge) }, road: roadInfo(r), osm: r.id });
    }
    // 3) дорога по солончаку
    if (salt.length) {
      let start = null;
      const flush = (k) => { const len = P[k].d - P[start].d; if (len >= 150) spots.push({ kind: 'salt', c: P[Math.floor((start + k) / 2)].c, level: S.rain ? 'red' : 'yellow', score: 15 + len / 100, v: { l: Math.round(len / 10) * 10 }, road: roadInfo(r), osm: r.id }); start = null; };
      P.forEach((q, k) => { const inside = salt.some((poly) => pointInPoly(q.c, poly)); if (inside && start === null) start = k; if (!inside && start !== null) flush(k - 1); });
      if (start !== null) flush(P.length - 1);
    }
    // 4) «после дождя»: грунтовые дороги (по тегам OSM) — колеи и грязь
    if (S.rain && roadQuality(r.p).lv !== 'ok') { const len = P.at(-1).d; if (len >= 800) spots.push({ kind: 'wet', c: P[Math.floor(P.length / 2)].c, level: 'red', score: 18 + len / 400, v: { l: (len / 1000).toFixed(1) }, road: roadInfo(r), osm: r.id }); }
  }
  if (covKnown()) for (const u of noCoverageRuns(routeChain() || roads, 50, 1).filter((x) => inBBox(x.c)).slice(0, 3))
    spots.push({ kind: 'nocov', c: u.c, level: 'yellow', score: 30 + u.km, v: { l: u.km.toFixed(1) }, road: roadInfo(u.road), osm: u.road.id });
  spots.sort((a, b) => b.score - a.score);
  const out = [];
  for (const s of spots) { if (out.length >= 12) break; if (out.every((o) => meters(o.c, s.c) > 400)) out.push(s); }
  return out.map((s, k) => ({ ...s, id: `${A.meta.id}-spot-${k + 1}` }));
}
// Обрыв: короткая подпись — высота стены (~N м по рельефу) или «высота не определена», никогда «0 м»;
// подробная — расстояние до кромки, а ближе точности данных (±30 м) — «у самой кромки» без ложной цифры.
const spotKey = (s, suf) => {
  if (s.kind === 'cliff' && suf === 'S' && !(Number(s.v?.h) > 0)) return 'cliffS0';
  if (s.kind === 'cliff' && suf === 'L' && !(Number(s.v?.d) >= CLIFF_ACC)) return 'cliffL0';
  return `${s.kind}${suf}`;
};
const spotShort = (s) => fmt(t(spotKey(s, 'S')), s.v);
const spotLong = (s) => fmt(t(spotKey(s, 'L')), s.v);

// ---------- сцена ----------
const renderer = new THREE.WebGLRenderer({ antialias: true, logarithmicDepthBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(innerWidth, innerHeight); renderer.xr.enabled = true;
$('app').appendChild(renderer.domElement);
const scene = new THREE.Scene(); scene.background = new THREE.Color(0xd6d9d0); scene.fog = new THREE.Fog(0xd6d9d0, 4, 12);
const camera = new THREE.PerspectiveCamera(50, innerWidth / innerHeight, 0.005, 60);
camera.position.set(0, 1.9, 0.7);
const rig = new THREE.Group(); scene.add(rig); rig.add(camera); // «тележка»: в VR двигаем её, голова двигается сама
const controls = new OrbitControls(camera, renderer.domElement);
controls.target.copy(WORLD_POS); controls.enableDamping = true; controls.maxPolarAngle = Math.PI * 0.49; controls.minDistance = 0.05; controls.maxDistance = 6;
const hemi = new THREE.HemisphereLight(0xfff4e0, 0x3a2f22, 1.5); scene.add(hemi);
const sun = new THREE.DirectionalLight(0xffffff, 1.2); sun.position.set(-2, 4, 2); scene.add(sun);
// солнце «на месте»: юго-восток, 38° над горизонтом (то же положение, что диск и свечение в небе)
const SUN_AZ = 0.65, SUN_EL = 0.66, SUN_DIR = new THREE.Vector3(Math.cos(SUN_EL) * Math.cos(SUN_AZ), Math.sin(SUN_EL), Math.cos(SUN_EL) * Math.sin(SUN_AZ));
function setLight(stand) {
  if (stand) { hemi.color.set(0xcfe2ff); hemi.groundColor.set(0x806a4c); hemi.intensity = 0.95; sun.color.set(0xffe8c4); sun.intensity = 2.4; sun.position.copy(SUN_DIR).multiplyScalar(10); }
  else { hemi.color.set(0xfff4e0); hemi.groundColor.set(0x3a2f22); hemi.intensity = 1.5; sun.color.set(0xffffff); sun.intensity = 1.2; sun.position.set(-2, 4, 2); }
}
const world = new THREE.Group(); world.position.copy(WORLD_POS); scene.add(world);
const terrainG = new THREE.Group(), overlays = new THREE.Group(); world.add(terrainG, overlays);
const pickables = [];
let safety = null;   // safety.js: дождь, «перед выездом», «человек пропал», периметры и знаки
let terrainMesh = null;

function dispose(obj) { obj.traverse((o) => { o.geometry?.dispose(); if (o.material) { o.material.map?.dispose(); o.material.dispose(); } }); obj.clear(); }

function buildTerrain() {
  const A = S.area, g = A.grid, pos = new Float32Array(g.gw * g.gh * 3), uv = new Float32Array(g.gw * g.gh * 2);
  for (let j = 0; j < g.gh; j++) for (let i = 0; i < g.gw; i++) {
    const k = j * g.gw + i, u = i / (g.gw - 1), v = j / (g.gh - 1);
    const lon = g.bbox[0] + (g.bbox[2] - g.bbox[0]) * u, lat = ty2lat(g.ty0 + (g.ty1 - g.ty0) * v, g.z);
    pos[k * 3] = (lon - g.lon0) * g.mPerLon * g.scale; pos[k * 3 + 1] = (g.elev[k] - g.min) * S.exag * g.scale; pos[k * 3 + 2] = -(lat - g.lat0) * g.mPerLat * g.scale;
    uv[k * 2] = u; uv[k * 2 + 1] = 1 - v;
  }
  const idx = new Uint32Array((g.gw - 1) * (g.gh - 1) * 6); let q = 0;
  for (let j = 0; j < g.gh - 1; j++) for (let i = 0; i < g.gw - 1; i++) { const a = j * g.gw + i, b = a + 1, c = a + g.gw, d = c + 1; idx.set([a, c, b, b, c, d], q); q += 6; }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setIndex(new THREE.BufferAttribute(idx, 1)); geo.computeVertexNormals();
  if (terrainMesh) { terrainMesh.geometry.dispose(); terrainMesh.geometry = geo; return; }
  dispose(terrainG);
  terrainMesh = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ map: A.tex }));
  const base = new THREE.Mesh(new THREE.BoxGeometry(g.widthM * g.scale + 0.06, 0.03, g.heightM * g.scale + 0.06), new THREE.MeshLambertMaterial({ color: 0x8a7f70 }));
  base.position.y = -0.016; base.name = 'base';
  terrainG.add(terrainMesh, base);
}

function labelSprite(text, color = '#2b241d', h = 0.03) { // h — доля высоты экрана; бирка как подпись на топокарте
  const cv = document.createElement('canvas'), cx = cv.getContext('2d'), fs = 46, font = `600 ${fs}px "Golos Text", system-ui, sans-serif`;
  cx.font = font;
  const w = Math.ceil(cx.measureText(text).width) + 46; cv.width = w; cv.height = fs + 24;
  cx.font = font; cx.fillStyle = 'rgba(238,240,234,.96)'; cx.beginPath(); cx.roundRect(0, 0, w, cv.height, 10); cx.fill();
  cx.strokeStyle = 'rgba(43,36,29,.25)'; cx.lineWidth = 2; cx.stroke();
  cx.fillStyle = color; cx.fillRect(0, 8, 8, cv.height - 16);
  cx.fillStyle = '#2b241d'; cx.fillText(text, 22, fs + 2);
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true, sizeAttenuation: false }));
  sp.scale.set(h * w / cv.height, h, 1); sp.renderOrder = 10; return sp;
}
const U = () => (S.stand ? G().scale * 600 : 1); // в режиме «на месте» метка ~36 м, а не 300 м
function pin(lon, lat, color, text, data, size = 1) {
  if (S.stand && meters([lon, lat], [S.stand.lon, S.stand.lat]) < 150) return null; // не заслонять обзор с точки стояния
  const lsize = size; size *= U();
  const p = new THREE.Group(); p.position.copy(toLocal(lon, lat, 0));
  const hex = '#' + color.toString(16).padStart(6, '0');
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.0015 * size, 0.0015 * size, 0.06 * size, 6), new THREE.MeshBasicMaterial({ color }));
  stem.position.y = 0.03 * size;
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.011 * size, 16, 12), new THREE.MeshBasicMaterial({ color }));
  head.position.y = 0.065 * size; head.userData = data;
  const lab = labelSprite(text, hex, 0.03 * Math.min(1.2, lsize) * (S.stand ? G().scale : 1)); // спрайт наследует масштаб world
  lab.position.y = 0.09 * size; lab.userData = data;
  p.add(stem, head, lab); overlays.add(p); pickables.push(head, lab); return p;
}

let routeCurve = null, routeMarks = [];
function buildOverlays() {
  dispose(overlays); pickables.length = 0;
  const A = S.area;
  if (A.kind === 'region') {
    for (const pl of S.places || []) if (inBBox([pl.lon, pl.lat])) pin(pl.lon, pl.lat, COLORS.place, nm(pl), { type: 'place', place: pl }, 1.4);
    for (const s of A.spots) pin(s.c[0], s.c[1], COLORS[s.level], '📵 ' + spotShort(s), { type: 'spot', spot: s }, 0.8);
  } else if (A.kind === 'place') {
    const c = A.meta.center; if (c) pin(c[0], c[1], COLORS.place, nm(A.meta), { type: 'center' }, 1.2);
    for (const s of A.spots) pin(s.c[0], s.c[1], COLORS[s.level], spotShort(s), { type: 'spot', spot: s });
  }
  // поиск дроном: зона, «змейка», SOS и находки нейросети (data/search/)
  for (const f of S.search?.features || []) {
    const g = f.geometry, k = f.properties?.kind;
    if (k === 'path' && g.coordinates.some(inBBox)) {
      const pts = g.coordinates.filter(inBBox).map((c) => toLocal(c[0], c[1], 0.002 * U()));
      if (pts.length > 1) overlays.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: 0x5ce1e6 })));
    }
    if (k === 'sos' && inBBox(g.coordinates)) pin(g.coordinates[0], g.coordinates[1], 0xff2d55, t('sosT'), { type: 'sos', f }, 1.3);
  }
  for (const f of vpIn()) { const c = f.geometry.coordinates; pin(c[0], c[1], f.properties.kind === 'viewpoint' ? 0x1f6f93 : 0xC42B2B, vpName(f), { type: 'vp', f }, 0.85); }
  for (const f of S.found?.features || []) {
    const c = f.geometry.coordinates; if (!inBBox(c)) continue;
    pin(c[0], c[1], 0xd946ef, fmt(t('foundT'), { c: Math.round(f.properties.conf * 100) }), { type: 'found', f }, 0.9);
  }
  // маршрут из assess (если лежит в этом районе)
  const all = [], cum = []; let distKm = 0;
  for (const f of S.route?.features || []) {
    const cs = (f.geometry?.coordinates || []).filter(inBBox); if (cs.length < 2) continue;
    const pts = [];
    for (let k = 0; k < cs.length - 1; k++) {
      const a = cs[k], b = cs[k + 1], steps = Math.max(1, Math.ceil(meters(a, b) / 120));
      for (let s = 0; s < steps; s++) {
        const lon = a[0] + (b[0] - a[0]) * s / steps, lat = a[1] + (b[1] - a[1]) * s / steps;
        pts.push(toLocal(lon, lat, 0.004 * U()));
        if (all.length) distKm += meters([all.at(-1).lon, all.at(-1).lat], [lon, lat]) / 1000;
        all.push({ lon, lat, level: f.properties?.level || 'green' }); cum.push(distKm);
      }
    }
    pts.push(toLocal(...cs.at(-1), 0.004 * U()));
    overlays.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts, false, 'centripetal'), Math.max(8, pts.length * 2), 0.0045 * U(), 6, false),
      new THREE.MeshBasicMaterial({ color: COLORS[f.properties?.level] ?? COLORS.green })));
  }
  for (const n of S.tripNodes || []) if (inBBox([n.lon, n.lat])) pin(n.lon, n.lat, COLORS.place, n.name, { type: 'node', n }, 0.8);
  routeCurve = all.length > 1 ? { pts: all, cum } : null; $('fly').style.display = routeCurve ? '' : 'none';
  routeMarks = [];
  for (const f of S.risks?.features || []) {
    const c = f.geometry?.coordinates; if (!c || !inBBox(c)) continue;
    const p = f.properties || {};
    pin(c[0], c[1], COLORS[p.level] ?? COLORS.yellow, nm(p), { type: 'risk', feature: f });
    if (routeCurve) { let best = 0, bd = Infinity; routeCurve.pts.forEach((q, k) => { const d = (q.lon - c[0]) ** 2 + (q.lat - c[1]) ** 2; if (d < bd) { bd = d; best = k; } }); routeMarks.push({ km: routeCurve.cum[best], p }); }
  }
  routeMarks.sort((a, b) => a.km - b.km);
  safety?.buildFx(overlays);
  world.add(car); buildHighlight();
}

// ---------- подсветка выбранной точки: кольцо и линия к ближайшему жилью ----------
const hlGroup = new THREE.Group(); world.add(hlGroup);
function buildHighlight() {
  dispose(hlGroup);
  const an = S.hl; if (!an || !S.area) return;
  const u = U(), col = { red: 0xC42B2B, yellow: 0xF2A900 }[an.worst] ?? 0x1f6f93;
  const p0 = toLocal(an.c[0], an.c[1], 0.002 * u);
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.014 * u, 0.019 * u, 48), new THREE.MeshBasicMaterial({ color: col, transparent: true, depthTest: false, side: THREE.DoubleSide }));
  ring.rotation.x = -Math.PI / 2; ring.position.copy(p0); ring.renderOrder = 12;
  ring.onBeforeRender = () => { const k = (performance.now() % 1600) / 1600; ring.scale.setScalar(1 + k * 1.6); ring.material.opacity = 1 - k; };
  hlGroup.add(ring);
  const st = an.settlement; if (!st) return;
  // линия «к жилью»: до посёлка, если он на макете, иначе до края макета в его сторону
  const [w, sB, e, n] = G().bbox, tgt = st.f.geometry.coordinates;
  let end = tgt, inside = inBBox(tgt);
  if (!inside) {
    let lo = 0, hi = 1;
    for (let i = 0; i < 30; i++) { const m = (lo + hi) / 2, q = [an.c[0] + (tgt[0] - an.c[0]) * m, an.c[1] + (tgt[1] - an.c[1]) * m]; if (inBBox(q)) lo = m; else hi = m; }
    end = [an.c[0] + (tgt[0] - an.c[0]) * lo, an.c[1] + (tgt[1] - an.c[1]) * lo];
  }
  const N = 80, pts = [];
  for (let i = 0; i <= N; i++) pts.push(toLocal(an.c[0] + (end[0] - an.c[0]) * i / N, an.c[1] + (end[1] - an.c[1]) * i / N, 0.004 * u));
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({ color: 0x2b241d, dashSize: 0.012 * u, gapSize: 0.008 * u, depthTest: false }));
  line.computeLineDistances(); line.renderOrder = 11; hlGroup.add(line);
  const lab = labelSprite(`${inside ? '' : '→ '}${poiName(st.f)}, ${km(st.d)}`, '#1f6f93', 0.03 * (S.stand ? G().scale : 1));
  lab.position.copy(toLocal(end[0], end[1], 0.03 * u)); hlGroup.add(lab);
}

// ---------- переходы камеры ----------
let tween = null;
function flyCamera(toPos, toTarget, ms = 1200) {
  tween = { t0: performance.now(), ms, p0: camera.position.clone(), q0: controls.target.clone(), p1: toPos, q1: toTarget };
}
function stepTween() {
  if (!tween) return;
  const k = Math.min(1, (performance.now() - tween.t0) / tween.ms), e = k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2;
  camera.position.lerpVectors(tween.p0, tween.p1, e); controls.target.lerpVectors(tween.q0, tween.q1, e);
  if (k >= 1) { const done = tween.done; tween = null; done?.(); }
}
function focusOn(lon, lat, dist = 0.4) {
  const p = toLocal(lon, lat, 0).add(world.position);
  const dir = camera.position.clone().sub(controls.target).setY(0); if (dir.lengthSq() < 1e-6) dir.set(0, 0, 1); dir.normalize();
  flyCamera(p.clone().addScaledVector(dir, dist).add(new THREE.Vector3(0, dist * 0.7, 0)), p);
}
function overview() { flyCamera(new THREE.Vector3(0, 1.9, 0.7), WORLD_POS.clone()); }

// ---------- «встать на место»: макет в натуральную величину, взгляд от первого лица ----------
const look = { yaw: 0, pitch: 0, drag: null };
const nav = { alt: 0, keys: new Set(), turnReady: true };   // alt — подъём над землёй («взгляд дрона»), м
let skyTex = null;
function tableEnv() { // «макет на столе»: на ПК — тёмная студия, в VR — небо и горизонт, чтобы не висеть в пустоте
  setLight(false);
  if (renderer.xr.isPresenting) { skyTex ??= makeSky(); scene.background = skyTex; scene.fog.color.set(0xd9d0bd); scene.fog.near = 6; scene.fog.far = 40; }
  else { scene.background = new THREE.Color(0xd6d9d0); scene.fog.color.set(0xd6d9d0); scene.fog.near = 4; scene.fog.far = 12; }
}
function makeSky() { // небо: градиент, дымка у горизонта, солнце со свечением, перистые облака; equirect работает и в VR
  const W = 2048, H = 1024, cv = document.createElement('canvas'); cv.width = W; cv.height = H; const cx = cv.getContext('2d');
  const gr = cx.createLinearGradient(0, 0, 0, H);
  gr.addColorStop(0, '#2457a0'); gr.addColorStop(0.3, '#4f89c8'); gr.addColorStop(0.45, '#a9c7e0'); gr.addColorStop(0.495, '#eadfc8'); gr.addColorStop(0.505, '#c9b48e'); gr.addColorStop(1, '#5d4c37');
  cx.fillStyle = gr; cx.fillRect(0, 0, W, H);
  let seed = 7; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  cx.globalCompositeOperation = 'lighter';
  for (let i = 0; i < 70; i++) {                      // облака: растянутые мягкие пятна между 12° и 65° над горизонтом
    const el = (12 + rnd() * 53) * Math.PI / 180, py = H * (0.5 - el / Math.PI), px = rnd() * W, w = 90 + rnd() * 260, h = w * (0.07 + rnd() * 0.07) * (1 + (el * 1.2));
    const a = 0.10 + rnd() * 0.12;
    for (const sh of [-W, 0, W]) {                    // копия по бокам: без шва там, где текстура замыкается
      cx.save(); cx.translate(px + sh, py); cx.scale(1, h / w); const g = cx.createRadialGradient(0, 0, 0, 0, 0, w);
      g.addColorStop(0, `rgba(255,255,255,${a})`); g.addColorStop(1, 'rgba(255,255,255,0)'); cx.fillStyle = g; cx.beginPath(); cx.arc(0, 0, w, 0, 7); cx.fill(); cx.restore();
    }
  }
  const sx = (SUN_AZ / (2 * Math.PI) + 0.5) * W, sy = H * (0.5 - SUN_EL / Math.PI);
  for (const [r, a] of [[260, 0.16], [90, 0.3], [26, 1]]) { const g = cx.createRadialGradient(sx, sy, 0, sx, sy, r); g.addColorStop(0, `rgba(255,244,214,${a})`); g.addColorStop(1, 'rgba(255,244,214,0)'); cx.fillStyle = g; cx.beginPath(); cx.arc(sx, sy, r, 0, 7); cx.fill(); }
  const tx = new THREE.CanvasTexture(cv); tx.mapping = THREE.EquirectangularReflectionMapping; tx.colorSpace = THREE.SRGBColorSpace; return tx;
}
function openViewYaw(lon, lat) { // куда местность открывается вниз — туда и смотрим (панорама, а не стена склона)
  let best = Infinity, yaw = 0;
  for (let k = 0; k < 16; k++) {
    const a = k * Math.PI / 8, d = 600, h = elevAtLL(lon - Math.sin(a) * d / G().mPerLon, lat + Math.cos(a) * d / G().mPerLat);
    if (h < best) { best = h; yaw = a; }
  }
  return yaw;
}
function sceneToLL(x, z) {
  const g = G(), k = world.scale.x;
  return [g.lon0 + (x - world.position.x) / k / (g.mPerLon * g.scale), g.lat0 - (z - world.position.z) / k / (g.mPerLat * g.scale)];
}
function groundAt(x, z) { const [lon, lat] = sceneToLL(x, z); return ((walk.elevAt(lon, lat) ?? elevAtLL(lon, lat)) - G().min) * S.exag * G().scale * world.scale.x + world.position.y; }
function standAt(lon, lat) {
  if (!S.area) return;
  if (fly.on) stopFly();
  if (!S.stand) { S.stand = { exag: S.exag }; S.exag = 1; buildTerrain(); }
  S.stand.lon = lon; S.stand.lat = lat; buildOverlays();
  const k = 1 / G().scale, p = toLocal(lon, lat, 0);       // 1 единица = 1 метр
  world.rotation.set(0, 0, 0); world.scale.setScalar(k); world.position.set(-p.x * k, -p.y * k, -p.z * k);
  skyTex ??= makeSky(); scene.background = skyTex; scene.fog.color.set(0xd9d0bd); scene.fog.near = 2500; scene.fog.far = 40000; setLight(true);
  camera.near = 0.3; camera.far = 60000; camera.updateProjectionMatrix();
  controls.enabled = false; nav.alt = 0; rig.position.set(0, 0, 0); rig.rotation.set(0, 0, 0);
  const yaw = openViewYaw(lon, lat);
  if (renderer.xr.isPresenting) rig.rotation.y = yaw;
  else { camera.position.set(0, 1.7, 0); look.yaw = yaw; look.pitch = -0.04; camera.rotation.set(look.pitch, look.yaw, 0, 'YXZ'); }
  $('standBtn').textContent = t('exitStand'); $('look').style.display = renderer.xr.isPresenting ? 'none' : 'block';
  standUi(true);
  refreshMenu(); drawProfile(); walk.onStand();
}
function standUi(on) { // на месте масштаб 1:1: «Рельеф ×» не действует, вместо него — подпись и плашка об ограничениях данных
  const r = document.querySelector('label.relief'); if (r) { r.querySelector('input').disabled = on; r.querySelector('span').textContent = on ? t('scale1') : t('exag'); $('exv').style.display = on ? 'none' : ''; }
  let n = $('standNote'); if (!n) { n = document.createElement('div'); n.id = 'standNote'; n.className = 'hud standnote'; document.body.appendChild(n); }
  n.textContent = t('standNote'); n.style.display = on && !renderer.xr.isPresenting ? 'block' : 'none';
}
function exitStand() {
  if (!S.stand) return;
  S.exag = S.stand.exag; S.stand = null; S.tour = null; nav.alt = 0; walk.onExit();
  world.scale.setScalar(1); world.rotation.set(0, 0, 0); world.position.copy(WORLD_POS); rig.position.set(0, 0, 0); rig.rotation.set(0, 0, 0);
  tableEnv(); camera.near = 0.005; camera.far = 60; camera.updateProjectionMatrix();
  buildTerrain(); buildOverlays(); controls.enabled = true;
  if (!renderer.xr.isPresenting) { camera.position.set(0, 1.9, 0.7); controls.target.copy(WORLD_POS); }
  $('standBtn').textContent = t('stand'); $('look').style.display = 'none';
  standUi(false);
  refreshMenu(); drawProfile();
}
// передвижение «на месте»: forward/right — м, по направлению взгляда; up — м подъёма
function moveStand(forward, right, up, dt) {
  const head = new THREE.Vector3(); camera.getWorldPosition(head);
  const dir = new THREE.Vector3(); camera.getWorldDirection(dir); dir.y = 0; if (dir.lengthSq() < 1e-6) return; dir.normalize();
  const side = new THREE.Vector3(-dir.z, 0, dir.x);
  nav.alt = Math.max(0, Math.min(600, nav.alt + up));
  const xr = renderer.xr.isPresenting;
  // в VR на земле — шаг 2 м/с (быстрее укачивает), на ПК — 4 м/с; выше земли быстрее, как у дрона, но не больше 40 м/с
  const speed = Math.min(40, (xr ? 2 : 4) + Math.min(1, nav.alt / 20) * 2 + nav.alt * (xr ? 0.12 : 0.25));
  rig.position.addScaledVector(dir, forward * speed * dt).addScaledVector(side, right * speed * dt);
  camera.getWorldPosition(head);
  const headOffset = head.y - rig.position.y;                // в VR — реальный рост, на ПК — 1.7
  const targetY = groundAt(head.x, head.z) + nav.alt + (xr ? 0 : 1.7 - headOffset);
  // в VR высоту земли сглаживаем: без рывков от граней сетки 8 м (иначе «качает»); при телепорте (dt = 0) — сразу
  rig.position.y = xr && dt > 0 ? rig.position.y + (targetY - rig.position.y) * Math.min(1, dt * 12) : targetY;
  nav.moveMag = Math.max(Math.abs(forward), Math.abs(right), Math.min(1, Math.abs(up) / (dt * 60 || 1)));
}
renderer.domElement.addEventListener('pointerdown', (e) => { if (S.stand) look.drag = { x: e.clientX, y: e.clientY, moved: 0 }; });
addEventListener('pointerup', () => { look.moved = look.drag?.moved || 0; look.drag = null; });
addEventListener('pointermove', (e) => {
  if (!S.stand || !look.drag) return;
  const dx = e.clientX - look.drag.x, dy = e.clientY - look.drag.y; look.drag.x = e.clientX; look.drag.y = e.clientY; look.drag.moved += Math.abs(dx) + Math.abs(dy);
  look.yaw += dx * 0.004; look.pitch = Math.max(-1.3, Math.min(1.3, look.pitch + dy * 0.004)); camera.rotation.set(look.pitch, look.yaw, 0, 'YXZ');
});
addEventListener('keydown', (e) => { if (!/^(INPUT|SELECT)$/.test(e.target.tagName)) nav.keys.add(e.key.toLowerCase()); if (e.key === 'Escape') exitStand(); });
addEventListener('keyup', (e) => nav.keys.delete(e.key.toLowerCase()));

// ---------- интерфейс ----------
function applyLang() {
  document.documentElement.lang = S.lang;
  document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
  $('fly').textContent = fly.on ? t('stop') : t('fly'); $('standBtn').textContent = S.stand ? t('exitStand') : t('stand');
  const head = S.route?.properties || {}, risk = head.risk;
  $('risk').style.display = risk ? '' : 'none'; $('risk').className = `badge b-${risk}`; $('risk').textContent = `${head.trip_id || ''}: ${t('levels')[risk] || risk}`;
  $('summary').textContent = head[`summary_${S.lang}`] || '';
  $('demo').style.display = S.demo ? 'inline-flex' : 'none';
  document.querySelectorAll('#langSeg button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.lang === S.lang)));
  const esc = (x) => String(x).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  $('crumb').innerHTML = S.area ? (S.area.kind === 'place' ? `${esc(t('back').replace('← ', ''))}<span class="sep">/</span>${esc(nm(S.area.meta))}` : esc(nm(S.area.meta) || '')) : '';
  $('backBtn').style.display = S.area?.kind === 'place' && S.places ? '' : 'none';
  const d = S.area?.meta?.downloaded_at?.slice(0, 10);
  $('asof').textContent = d ? fmt(t('asof'), { d }) : t('asofNone'); $('attr').textContent = [S.area?.meta?.attribution, t('noWeather'), 'three.js (MIT)'].filter(Boolean).join(' · ');
  if (S.stand) standUi(true);
  renderList(); if (S.area) buildOverlays(); if (S.selected) showInfo(S.selected); drawProfile();
  if (safety) { safetyUi(); safety.refresh(); }
  if (S.noData) showNoData();
}
const ICONS = { // рисованные знаки в духе условных обозначений топокарты
  steep: '<path d="M2 18 L20 6" stroke-width="2"/><path d="M2 18h18" stroke-width="1.2" opacity=".5"/><path d="M8 18v-4M13 18v-7M18 18v-10" stroke-width="1" opacity=".5"/>',
  salt: '<path d="M2 8q3-2 6 0t6 0 6 0M2 13q3-2 6 0t6 0 6 0M2 18q3-2 6 0t6 0 6 0" stroke-width="1.6"/>',
  cliff: '<path d="M2 20V9h7l3 4h9" stroke-width="2"/><path d="M9 9l-2 3M12 13l-2 3M15 13l-2 3M18 13l-2 3" stroke-width="1.2"/>',
  nocov: '<path d="M11 20V9M7 13a5.5 5.5 0 0 1 8 0M4 10a9.5 9.5 0 0 1 14 0" stroke-width="1.6"/><path d="M3 21L20 3" stroke-width="2"/>',
  place: '<path d="M11 3l8 15H3z" stroke-width="1.6"/><path d="M7 14l3-3 2 2 2-2" stroke-width="1.2"/>',
  risk: '<path d="M11 3l9 16H2z" stroke-width="1.6"/><path d="M11 9v5M11 16.5v.5" stroke-width="2"/>',
  found: '<circle cx="11" cy="6" r="2.6" stroke-width="1.6"/><path d="M6 20l2-8h6l2 8M8 14l-3 2M14 14l3 2" stroke-width="1.6"/>',
};
const icon = (k) => `<svg class="ico" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[k] || ICONS.risk}</svg>`;
function renderList() {
  const box = $('list'); box.innerHTML = '';
  if (!S.area) { box.style.display = 'none'; return; }
  let items = [];
  const spotItem = (s, dist) => ({ k: s.kind, t: spotShort(s), s: s.road || '', lvl: s.level, on: () => { showInfo({ type: 'spot', spot: s }); if (S.stand) standAt(s.c[0], s.c[1]); else focusOn(s.c[0], s.c[1], dist); } });
  if (S.area.kind === 'region') {
    $('listTitle').textContent = t('places');
    items = (S.places || []).map((pl) => ({ k: 'place', t: nm(pl), s: pl.name_kk !== nm(pl) ? pl.name_kk : '', lvl: 'info', on: () => openPlace(pl) }))
      .concat(S.area.spots.map((s) => spotItem(s, 0.3)));
  } else if (S.area.kind === 'place') {
    $('listTitle').textContent = t('hard');
    items = S.area.spots.map((s) => spotItem(s, 0.4));
    for (const f of vpIn()) items.push({ k: f.properties.kind === 'viewpoint' ? 'place' : 'risk', t: vpName(f), s: t('vpKind')[f.properties.kind] || f.properties.kind, lvl: vpLevel(f), on: () => { showInfo({ type: 'vp', f }); const c = f.geometry.coordinates; if (S.stand) standAt(c[0], c[1]); else focusOn(c[0], c[1], 0.3); } });
    for (const f of S.found?.features || []) if (inBBox(f.geometry.coordinates))
      items.push({ k: 'found', t: fmt(t('foundT'), { c: Math.round(f.properties.conf * 100) }), s: f.properties.frame, lvl: 'red', on: () => { showInfo({ type: 'found', f }); if (S.stand) standAt(...f.geometry.coordinates); else focusOn(...f.geometry.coordinates, 0.3); } });
    if (!items.length) box.innerHTML = `<div class="muted">${t('noHard')}</div>`;
  } else { $('listWrap').style.display = 'none'; return; }
  $('listWrap').style.display = 'block';
  for (const it of items) {
    const b = document.createElement('button'); b.className = `item l-${it.lvl}`;
    b.innerHTML = `<span class="bar"></span>${icon(it.k)}<span><span class="t">${it.t}</span>${it.s ? `<span class="s">${it.s}</span>` : ''}</span>`;
    b.onclick = it.on; box.appendChild(b);
  }
}
const vpName = (f) => f.properties[`name_${S.lang}`] || f.properties.name_ru || f.properties.id;
const vpLevel = (f) => ({ hazard: 'red', sor: 'red', descent: 'yellow', permit: 'yellow' }[f.properties.kind] || 'info');
const vpIn = () => (S.area?.kind === 'place' ? (S.vp?.features || []).filter((f) => inBBox(f.geometry.coordinates)) : []);
function row(k, v) { return v ? `<div class="row">${k ? `<span class="k">${k}</span>` : ''}<span class="v">${v}</span></div>` : ''; }
function showInfo(d) {
  S.selected = d; const box = $('info'); let html = '', lvl = 'info', title = '', ll = null;
  if (d.type === 'spot') {
    const s = d.spot; lvl = s.level; title = spotShort(s); ll = s.c;
    html = row(t('evidence'), spotLong(s)) + row(t('measure'), t(`${s.kind}M`)) + row(t('road'), s.road)
      + row(t('coords'), `${s.c[1].toFixed(5)}, ${s.c[0].toFixed(5)}`)
      + row(t('source'), `<code>${s.osm || ''}</code> ${s.kind === 'nocov' ? fmt(t('covEst'), { src: COV.src, r: COV.r }) : t('est')}`);
  } else if (d.type === 'risk') {
    const p = d.feature.properties || {}; lvl = p.level; title = nm(p); ll = d.feature.geometry.coordinates;
    const rules = p.rules && (typeof p.rules === 'object' ? (p.rules[S.lang] || Object.values(p.rules)[0]) : p.rules);
    const tpl = S.cfg.source_link_template, cite = p.citation ? (tpl ? `<a href="${tpl.replace('{ref}', encodeURIComponent(p.citation))}"><code>${p.citation}</code></a>` : `<code>${p.citation}</code>`) : '';
    html = row(`${t('where')}`, `${p.location ?? '—'} · ${t('day')} ${p.day ?? '—'}`) + row(t('evidence'), p.evidence) + row(t('measure'), p[`mitigation_${S.lang}`] || p.mitigation_code)
      + row(t('rules'), rules) + row(t('source'), cite);
  } else if (d.type === 'found') {
    const p = d.f.properties; title = fmt(t('foundT'), { c: Math.round(p.conf * 100) }); lvl = 'red'; ll = d.f.geometry.coordinates;
    html = `<img src="./data/search/${p.crop}" alt="">` + row(t('conf'), `<span class="num">${Math.round(p.conf * 100)}%</span>`) + row(t('frame'), p.frame)
      + row(t('coords'), `${ll[1].toFixed(6)}, ${ll[0].toFixed(6)}`) + row(t('source'), `YOLOX-nano · ${p.geo}`) + row('', t('checkEye'));
  } else if (d.type === 'sos') {
    const p = S.search?.properties || {}; title = 'SOS'; lvl = 'red'; ll = d.f.geometry.coordinates;
    html = row(t('coords'), `${ll[1].toFixed(6)}, ${ll[0].toFixed(6)}`) + row(t('searchArea'), p.area_km2 != null ? `${p.area_km2} км² · ${p.alt_agl_m} м · ~${p.total_time_min} мин · ${p.batteries} 🔋` : '');
  } else if (d.type === 'place') {
    const pl = d.place; title = nm(pl); ll = [pl.lon, pl.lat];
    html = row(t('coordSrc'), `${pl.lat.toFixed(5)}, ${pl.lon.toFixed(5)} · ${pl.coord_source || ''}`) + `<div class="btns"><button id="openBtn" class="btn primary">${t('open')}</button></div>`;
  } else if (d.type === 'vp') {
    const p = d.f.properties; title = vpName(d.f); ll = d.f.geometry.coordinates; lvl = vpLevel(d.f);
    const esc = (x) => String(x || '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    html = row('', esc(p[`note_${S.lang}`] || p.note_ru)) + row(t('coords'), `${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}`)
      + row(t('srcConf'), `${p.source ? `<a href="${esc(p.source)}" target="_blank" rel="noopener">${esc(new URL(p.source).hostname)}</a>` : '—'} · ${t('conf_')[p.confidence] || p.confidence || '—'}`);
  } else if (d.type === 'node') {
    title = d.n.name; ll = [d.n.lon, d.n.lat]; lvl = 'info';
    html = row(t('noNode'), d.n.id) + row(t('coords'), `${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}`);
  } else if (d.type === 'here') {
    title = t('hereT'); ll = d.c; lvl = 'info';
    html = row(t('coords'), `${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}`);
  } else if (d.type === 'center') {
    title = nm(S.area.meta); ll = S.area.meta.center; html = row(t('coordSrc'), `${ll[1].toFixed(5)}, ${ll[0].toFixed(5)} · ${S.area.meta.coord_source || ''}`)
      + row(t('covAt'), covKnown() ? `${covered(ll) ? t('covYes') : t('covNo')} · ${fmt(t('covEst'), { src: COV.src, r: COV.r })}` : t('noTowers'));
  }
  const an = ll && S.area?.kind !== 'region' && d.type !== 'place' ? analyzePoint(ll) : null;
  if (d.type === 'here' && an) lvl = an.worst === 'ok' ? 'green' : an.worst;
  S.hl = an; buildHighlight();
  box.innerHTML = `<button id="close" class="btn" aria-label="Закрыть">✕</button><h3>${title}</h3><span class="badge b-${lvl}">${t('levels')[lvl] || ''}</span>${an ? analysisHtml(an) : ''}${html}
    ${ll && d.type !== 'place' ? `<div class="btns"><button id="stand2" class="btn primary">${S.stand ? t('exitStand') : t('walk')}</button><button id="zoomBtn" class="btn">${t('zoom')}</button></div>` : ''}`;
  box.style.display = 'block';
  $('close').onclick = () => { box.style.display = 'none'; S.selected = null; S.hl = null; buildHighlight(); };
  if ($('openBtn')) $('openBtn').onclick = () => openPlace(d.place);
  if ($('zoomBtn')) $('zoomBtn').onclick = () => { if (S.stand) exitStand(); focusOn(ll[0], ll[1], 0.2); };
  if ($('stand2')) $('stand2').onclick = () => (S.stand ? exitStand() : standAt(ll[0], ll[1]));
  if (renderer.xr.isPresenting) {
    const hz = an ? an.rows.filter((r) => r.lv !== 'ok').map((r) => `${r.k}: ${r.v}`).join('. ') : '';
    vrInfo.set(`${title}. ${hz || box.innerText.replace(/\s+/g, ' ').slice(title.length, 300)}`, lvl === 'green' ? 'info' : lvl);
  }
}
document.querySelectorAll('#langSeg button').forEach((b) => { b.onclick = () => { S.lang = b.dataset.lang; applyLang(); refreshMenu(); }; });
$('exag').oninput = (e) => { if (S.stand) return; S.exag = +e.target.value; $('exv').textContent = S.exag; buildTerrain(); buildOverlays(); };
$('backBtn').onclick = () => { exitStand(); openRegion(); };
$('standBtn').onclick = () => { if (S.stand) return exitStand(); const c = S.selected?.spot?.c || S.selected?.c || S.selected?.feature?.geometry?.coordinates || S.selected?.f?.geometry?.coordinates || S.area?.meta?.center
    || (S.area && [(G().bbox[0] + G().bbox[2]) / 2, (G().bbox[1] + G().bbox[3]) / 2]); if (c) standAt(c[0], c[1]); };

const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
renderer.domElement.addEventListener('click', (e) => {
  if (S.stand && look.moved > 4) { look.moved = 0; return; }
  mouse.set(e.clientX / innerWidth * 2 - 1, -(e.clientY / innerHeight) * 2 + 1); ray.setFromCamera(mouse, camera);
  if (safety.lost.picking) { const th = terrainMesh && ray.intersectObject(terrainMesh, false)[0]; if (th) { safety.onPick(sceneToLL(th.point.x, th.point.z)); return; } }
  const hit = ray.intersectObjects(pickables, false)[0];
  if (!hit) {                                   // клик по местности: что в этой точке
    const th = terrainMesh && ray.intersectObject(terrainMesh, false)[0]; if (!th || S.area?.kind === 'region') return;
    const c = sceneToLL(th.point.x, th.point.z); showInfo({ type: 'here', c }); if (!S.stand) focusOn(c[0], c[1], 0.35); return;
  }
  const d = hit.object.userData; showInfo(d);
  if (d.type === 'place') focusOn(d.place.lon, d.place.lat, 0.35);
  else if (!S.stand) { const c = d.spot?.c || d.feature?.geometry?.coordinates || d.f?.geometry?.coordinates; if (c) focusOn(c[0], c[1]); }
});
renderer.domElement.addEventListener('dblclick', (e) => { // «на месте»: двойной клик по земле — перейти туда
  if (!S.stand) return;
  mouse.set(e.clientX / innerWidth * 2 - 1, -(e.clientY / innerHeight) * 2 + 1); ray.setFromCamera(mouse, camera); walk.teleportRay(ray);
});

// ---------- профиль дороги: разрез рельефа вдоль дороги, крутые участки и сложные места прямо на линии ----------
function pickProfileRoad() {
  const A = S.area; if (A?.kind !== 'place') return null;
  const routeCs = (S.route?.features || []).flatMap((f) => f.geometry?.coordinates || []).filter(inBBox);
  if (routeCs.length > 3) return { cs: routeCs, name: S.route.properties?.trip_id || t('profileT'), id: null };
  const roads = linesOf(A.layers.roads).filter((r) => CAR_HW.test(r.p.highway || '') && r.cs.filter(inBBox).length > 1);
  if (!roads.length) return null;
  const score = (r) => A.spots.filter((sp) => sp.osm === r.id).length * 1e6 + resample(r.cs, 200).at(-1).d;
  const r = roads.sort((a, b) => score(b) - score(a))[0];
  return { cs: r.cs.filter(inBBox), name: [r.p.name, r.p.highway, r.p.surface].filter(Boolean).join(', '), id: r.id };
}
function buildProfile() {
  const road = pickProfileRoad(); if (!road) return null;
  const total = resample(road.cs, 1e9).at(-1)?.d || 0; if (total < 200) return null;
  const P = resample(road.cs, Math.max(20, total / 500));
  const raw = P.map((q) => elevAtLL(q.c[0], q.c[1]));
  const e = raw.map((_, i) => { let a = 0, n = 0; for (let k = Math.max(0, i - 2); k <= Math.min(raw.length - 1, i + 2); k++) { a += raw[k]; n++; } return a / n; });
  const slope = e.map((v, i) => { const j = Math.min(e.length - 1, i + Math.max(1, Math.round(150 / (P[1].d || 20)))); return j > i ? (e[j] - v) / (P[j].d - P[i].d) : 0; });
  const marks = (S.area.spots || []).filter((sp) => !road.id || sp.osm === road.id).map((sp) => {
    let best = 0, bd = Infinity; P.forEach((q, k) => { const d = meters(q.c, sp.c); if (d < bd) { bd = d; best = k; } });
    return bd < 300 ? { k: best, sp } : null;
  }).filter(Boolean);
  return { road, P, e, slope, marks, total, min: Math.min(...e), max: Math.max(...e) };
}
function drawProfile() {
  const box = $('profile'), cv = $('profileCv');
  if (S.area?.kind !== 'place' || S.stand) { box.style.display = 'none'; return; }
  S.prof = S.prof && S.prof.areaId === S.area.meta.id ? S.prof : buildProfile();
  if (!S.prof) { box.style.display = 'none'; return; }
  S.prof.areaId = S.area.meta.id; box.style.display = 'block';
  const Pf = S.prof;
  $('profileSub').textContent = fmt(t('profileSub'), { name: Pf.road.name, km: (Pf.total / 1000).toFixed(1), h: Math.round(Pf.max - Pf.min) });
  const dpr = Math.min(2, devicePixelRatio || 1), W = cv.clientWidth, H = cv.clientHeight; cv.width = W * dpr; cv.height = H * dpr;
  const cx = cv.getContext('2d'); cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.clearRect(0, 0, W, H);
  const L = 40, R = 8, T = 18, B = 18, span = Math.max(10, Pf.max - Pf.min) * 1.15, base = Pf.min - span * 0.08;
  const X = (d) => L + (W - L - R) * d / Pf.total, Y = (h) => T + (H - T - B) * (1 - (h - base) / span);
  Pf.X = X; Pf.L = L; Pf.R = R; Pf.W = W;
  // пласты: от мела сверху к охре внизу, с тонкими «горизонталями»
  const gr = cx.createLinearGradient(0, T, 0, H - B); gr.addColorStop(0, '#ebe8dd'); gr.addColorStop(0.55, '#ddc49c'); gr.addColorStop(1, '#c79f72');
  cx.beginPath(); cx.moveTo(X(0), H - B); Pf.P.forEach((q, i) => cx.lineTo(X(q.d), Y(Pf.e[i]))); cx.lineTo(X(Pf.total), H - B); cx.closePath();
  cx.save(); cx.fillStyle = gr; cx.fill(); cx.clip();
  cx.strokeStyle = 'rgba(160,112,63,.35)'; cx.lineWidth = 1;
  for (let y = H - B - 5; y > T; y -= 7) { cx.beginPath(); cx.moveTo(L, y); for (let x = L; x <= W - R; x += 24) cx.lineTo(x, y + Math.sin((x + y) * 0.05) * 1.2); cx.stroke(); }
  cx.restore();
  // линия дороги: цвет по уклону
  for (let i = 0; i < Pf.P.length - 1; i++) {
    const a = Math.abs(Pf.slope[i]);
    cx.strokeStyle = a >= 0.15 ? '#C42B2B' : a >= 0.08 ? '#F2A900' : '#2b241d'; cx.lineWidth = a >= 0.08 ? 3 : 1.8;
    cx.beginPath(); cx.moveTo(X(Pf.P[i].d), Y(Pf.e[i])); cx.lineTo(X(Pf.P[i + 1].d), Y(Pf.e[i + 1])); cx.stroke();
  }
  // оси
  cx.fillStyle = '#6b5e50'; cx.font = '500 12px "Golos Text", system-ui, sans-serif'; cx.textBaseline = 'middle';
  cx.fillText(`${Math.round(Pf.max)} м`, 2, Y(Pf.max)); cx.fillText(`${Math.round(Pf.min)} м`, 2, Y(Pf.min));
  const stepKm = [0.5, 1, 2, 5, 10, 20].find((v) => Pf.total / 1000 / v <= 8) || 50;
  cx.textBaseline = 'alphabetic'; cx.textAlign = 'center';
  for (let k = 0; k * stepKm * 1000 <= Pf.total + 1; k++) { const x = X(k * stepKm * 1000); cx.fillRect(x, H - B, 1, 4); cx.fillText(`${k * stepKm} ${t('km')}`, x, H - 3); }
  // сложные места на линии
  cx.textAlign = 'center';
  for (const m of Pf.marks) {
    const x = X(Pf.P[m.k].d), y = Y(Pf.e[m.k]) - 8, col = m.sp.level === 'red' ? '#C42B2B' : '#F2A900';
    cx.fillStyle = col; cx.beginPath(); cx.moveTo(x, y + 6); cx.lineTo(x - 6, y - 5); cx.lineTo(x + 6, y - 5); cx.closePath(); cx.fill();
    cx.fillStyle = '#2b241d'; cx.font = '600 12px "Golos Text", system-ui, sans-serif'; cx.fillText(spotShort(m.sp), Math.min(W - 40, Math.max(L + 30, x)), Math.max(11, y - 9));
  }
  cx.textAlign = 'left';
  if (Pf.hover != null) {
    const i = Pf.hover, x = X(Pf.P[i].d), y = Y(Pf.e[i]);
    cx.strokeStyle = 'rgba(31,111,147,.8)'; cx.lineWidth = 1; cx.beginPath(); cx.moveTo(x, T - 6); cx.lineTo(x, H - B); cx.stroke();
    cx.fillStyle = '#1f6f93'; cx.beginPath(); cx.arc(x, y, 4, 0, 7); cx.fill();
    const txt = `${(Pf.P[i].d / 1000).toFixed(2)} ${t('km')}  ${Math.round(Pf.e[i])} м  ${Math.round(Pf.slope[i] * 100)}%`;
    cx.font = '600 13px "Golos Text", system-ui, sans-serif'; const tw = cx.measureText(txt).width + 12, tx = Math.min(W - tw - 2, Math.max(L, x + 8));
    cx.fillStyle = 'rgba(238,240,234,.95)'; cx.fillRect(tx, 1, tw, 16); cx.fillStyle = '#1f6f93'; cx.fillText(txt, tx + 6, 13);
  }
}
function profileIndexAt(ev) {
  const Pf = S.prof; if (!Pf?.X) return null; const r = $('profileCv').getBoundingClientRect();
  const d = ((ev.clientX - r.left) - Pf.L) / (Pf.W - Pf.L - Pf.R) * Pf.total; if (d < 0 || d > Pf.total) return null;
  let best = 0; Pf.P.forEach((q, k) => { if (Math.abs(q.d - d) < Math.abs(Pf.P[best].d - d)) best = k; }); return best;
}
$('profileCv').addEventListener('pointermove', (ev) => { if (!S.prof) return; S.prof.hover = profileIndexAt(ev); drawProfile(); });
$('profileCv').addEventListener('pointerleave', () => { if (S.prof) { S.prof.hover = null; drawProfile(); } });
$('profileCv').addEventListener('click', (ev) => {
  const i = profileIndexAt(ev); if (i == null) return; const c = S.prof.P[i].c;
  const m = S.prof.marks.find((mm) => Math.abs(mm.k - i) <= 3); if (m) showInfo({ type: 'spot', spot: m.sp });
  focusOn(c[0], c[1], 0.3);
});
addEventListener('resize', () => drawProfile());

// ---------- пролёт по маршруту assess ----------
const fly = { on: false, s: 0, speed: 0.025 };
const car = new THREE.Mesh(new THREE.SphereGeometry(0.006, 16, 12), new THREE.MeshBasicMaterial({ color: 0xffffff })); car.visible = false;
function stopFly() { // остановить пролёт без условий (смена района, «встать на место», маршрут вне района)
  fly.on = false; car.visible = false; $('fly').classList.remove('on'); $('fly').textContent = t('fly'); $('fly-hud').style.display = 'none'; controls.enabled = !S.stand;
}
let flyHudText = '';
function setFly(on) {
  if (!routeCurve || S.stand) return;
  fly.on = on; car.visible = on; $('fly').classList.toggle('on', on); $('fly').textContent = on ? t('stop') : t('fly');
  $('fly-hud').style.display = on ? 'block' : 'none'; fly.s = on ? 0 : fly.s; controls.enabled = !on;
}
$('fly').onclick = () => setFly(!fly.on);
function routeAt(s) {
  const P = routeCurve.pts, f = s * (P.length - 1), k = Math.min(P.length - 2, Math.floor(f)), r = f - k;
  return { lon: P[k].lon + (P[k + 1].lon - P[k].lon) * r, lat: P[k].lat + (P[k + 1].lat - P[k].lat) * r, km: routeCurve.cum[k] + (routeCurve.cum[k + 1] - routeCurve.cum[k]) * r };
}
function flyStep(dt) {
  if (!routeCurve) return stopFly();
  fly.s += dt * fly.speed; if (fly.s >= 1) { setFly(false); return; }
  const a = routeAt(fly.s), b = routeAt(Math.min(1, fly.s + 0.01)), pa = toLocal(a.lon, a.lat, 0.01), pb = toLocal(b.lon, b.lat, 0.01);
  car.position.copy(pa);
  if (!renderer.xr.isPresenting) {
    const dir = pb.clone().sub(pa).setY(0).normalize();
    camera.position.lerp(pa.clone().addScaledVector(dir, -0.32).add(new THREE.Vector3(0, 0.2, 0)).add(world.position), 0.08);
    camera.lookAt(pa.clone().addScaledVector(dir, 0.15).add(world.position));
  }
  const nxt = routeMarks.find((m) => m.km >= a.km - 0.05);
  const txt = nxt ? fmt(t('next'), { n: nm(nxt.p), km: Math.max(0, nxt.km - a.km).toFixed(1) }) : t('clear');
  $('fly-hud').innerHTML = `<b>${a.km.toFixed(1)} ${t('km')}</b> · ${txt}`;
  const vt = `${a.km.toFixed(1)} ${t('km')} · ${txt}`;   // в VR перерисовываем панель только при смене текста
  if (renderer.xr.isPresenting && vt !== flyHudText) { flyHudText = vt; vrInfo.set(vt); }
}

// ---------- VR: меню перед собой, тур по сложным местам, ходьба и «взгляд дрона» ----------
function canvasPanel(wM, hM, pxW) {
  const cv = document.createElement('canvas'); cv.width = pxW; cv.height = Math.round(pxW * hM / wM);
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(wM, hM), new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthTest: false, fog: false }));
  mesh.renderOrder = 30; return { cv, tex, mesh };
}
function wrapText(cx, text, x, y, maxW, lh, maxY) {
  let line = '';
  for (const w of String(text).split(/\s+/)) { if (line && cx.measureText(line + w).width > maxW) { cx.fillText(line, x, y); y += lh; line = ''; if (y > maxY) return y; } line += w + ' '; }
  cx.fillText(line, x, y); return y + lh;
}
const hud = new THREE.Group(); hud.visible = false; rig.add(hud);
const vrInfoP = canvasPanel(0.5, 0.3, 1024); vrInfoP.mesh.position.set(0, 0.37, 0); hud.add(vrInfoP.mesh);
const vrMenuP = canvasPanel(0.32, 0.4, 640); hud.add(vrMenuP.mesh);
const vrInfo = { set(text, level) {
  const { cv, tex } = vrInfoP, cx = cv.getContext('2d'); cx.clearRect(0, 0, cv.width, cv.height);
  cx.fillStyle = 'rgba(238,240,234,.97)'; cx.beginPath(); cx.roundRect(0, 0, cv.width, cv.height, 22); cx.fill();
  if (level) { cx.fillStyle = { red: '#C42B2B', yellow: '#F2A900', info: '#1f6f93' }[level] || '#1f6f93'; cx.fillRect(0, 14, 14, cv.height - 28); }
  cx.fillStyle = '#2b241d'; cx.font = '500 36px "Golos Text", sans-serif'; wrapText(cx, text, 36, 56, cv.width - 70, 44, cv.height - 24);
  tex.needsUpdate = true; vrInfoP.mesh.visible = true;
} };
const menu = { items: [], hover: -1, title: '', rowH: 92, top: 110 };
function tourList() {
  const L = [...vpIn().map((f) => ({ c: f.geometry.coordinates, title: vpName(f), text: `${f.properties[`note_${S.lang}`] || f.properties.note_ru || ''} (${t('vpKind')[f.properties.kind] || ''}; ${t('conf_')[f.properties.confidence] || ''})`, level: vpLevel(f) === 'info' ? 'info' : vpLevel(f) })),...(S.area?.spots || []).map((s) => ({ c: s.c, title: spotShort(s), text: `${spotLong(s)}. ${t(`${s.kind}M`)}`, level: s.level }))];
  for (const f of S.risks?.features || []) { const c = f.geometry?.coordinates; if (c && inBBox(c)) { const p = f.properties || {}; L.push({ c, title: nm(p), text: `${p.evidence || ''}. ${p[`mitigation_${S.lang}`] || ''}`, level: p.level }); } }
  for (const f of S.found?.features || []) { const c = f.geometry.coordinates; if (inBBox(c)) L.push({ c, title: fmt(t('foundT'), { c: Math.round(f.properties.conf * 100) }), text: t('checkEye'), level: 'red' }); }
  return L;
}
function tourGo(i) {
  const L = S.tour.list; if (!L.length) return;
  S.tour.i = (i + L.length) % L.length; const st = L[S.tour.i];
  fade(() => {
    standAt(st.c[0], st.c[1]);
    const an = analyzePoint(st.c), hz = an.rows.filter((r) => r.lv !== 'ok').map((r) => `${r.k}: ${r.v}`).join('. ');
    vrInfo.set(`${st.title} (${S.tour.i + 1}/${L.length}). ${st.text}${hz ? ` ${hz}.` : ''}`, st.level);
  });
}
function refreshMenu() {
  const A = S.area, it = [];
  if (!A) return;
  if (S.stand) {
    menu.title = S.tour ? `🧭 ${S.tour.i + 1}/${S.tour.list.length} · ${S.tour.list[S.tour.i].title}` : nm(A.meta);
    if (S.tour) { it.push({ l: t('nextSpot'), a: () => tourGo(S.tour.i + 1) }, { l: '◀', a: () => tourGo(S.tour.i - 1) }); }
    it.push({ l: safety.L('sosRules'), a: () => safety.showRules() }, { l: safety.L('vrZone'), a: () => safety.vrZoneHere() });
    it.push({ l: nav.alt < 50 ? t('up') : t('down'), a: () => { nav.alt = nav.alt < 50 ? 120 : 0; moveStand(0, 0, 0, 0); refreshMenu(); } });
    it.push({ l: t('exitStand'), a: () => fade(exitStand) });
  } else if (A.kind === 'region') {
    menu.title = nm(A.meta);
    for (const pl of (S.places || []).slice(0, 8)) it.push({ l: nm(pl), a: () => openPlace(pl) });
  } else {
    menu.title = nm(A.meta);
    if (S.places) it.push({ l: t('back'), a: () => openRegion() });
    const L = tourList(); if (L.length) it.push({ l: `${t('tour')} (${L.length})`, a: () => { S.tour = { list: L, i: 0 }; tourGo(0); } });
    it.push({ l: S.rain ? safety.L('dry') : safety.L('wet'), a: () => { safety.setRain(!S.rain); refreshMenu(); } });
    if (A.meta.center) it.push({ l: t('stand'), a: () => fade(() => standAt(A.meta.center[0], A.meta.center[1])) });
    it.push({ l: `${t('exag')} ${S.exag}`, a: () => { S.exag = S.exag < 2 ? 3 : S.exag < 5 ? 6 : 1; buildTerrain(); buildOverlays(); refreshMenu(); } });
  }
  menu.items = it; drawMenu();
}
function drawMenu() {
  const { cv, tex } = vrMenuP, cx = cv.getContext('2d'), W = cv.width, H = cv.height;
  cx.clearRect(0, 0, W, H); cx.fillStyle = 'rgba(238,240,234,.97)'; cx.beginPath(); cx.roundRect(0, 0, W, H, 26); cx.fill();
  cx.fillStyle = '#a0703f'; cx.font = '600 44px "Golos Text", system-ui, sans-serif'; cx.fillText(menu.title.slice(0, 26), 30, 66);
  menu.items.forEach((m, i) => {
    const y = menu.top + i * menu.rowH; if (y + menu.rowH > H) return;
    cx.fillStyle = i === menu.hover ? '#1f6f93' : '#e2e5dc'; cx.beginPath(); cx.roundRect(24, y, W - 48, menu.rowH - 14, 12); cx.fill();
    cx.fillStyle = i === menu.hover ? '#ffffff' : '#2b241d'; cx.font = '600 40px "Golos Text", system-ui, sans-serif'; cx.fillText(m.l.slice(0, 28), 48, y + 52);
  });
  // подгоняем лист меню под число пунктов: верхний край на месте, пустого низа нет
  const k = Math.min(1, (menu.top + menu.items.length * menu.rowH + 14) / H);
  tex.repeat.set(1, k); tex.offset.set(0, 1 - k); vrMenuP.mesh.scale.y = k; vrMenuP.mesh.position.y = 0.4 * (1 - k) / 2; menu.k = k;
  tex.needsUpdate = true;
}
function menuIndexAt(uv) { const py = (1 - uv.y) * vrMenuP.cv.height * (menu.k || 1), i = Math.floor((py - menu.top) / menu.rowH); return i >= 0 && i < menu.items.length ? i : -1; }
function placeHud() { // меню появляется перед взглядом, чуть ниже и левее
  const head = new THREE.Vector3(), dir = new THREE.Vector3(); camera.getWorldPosition(head); camera.getWorldDirection(dir); dir.y = 0; dir.normalize();
  const side = new THREE.Vector3(-dir.z, 0, dir.x);
  const target = head.clone().addScaledVector(dir, 0.75).addScaledVector(side, -0.25).add(new THREE.Vector3(0, -0.2, 0));
  hud.position.copy(rig.worldToLocal(target)); hud.lookAt(head); hud.visible = true; refreshMenu();
}
const fader = new THREE.Mesh(new THREE.SphereGeometry(0.6, 16, 12), new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0, side: THREE.BackSide, depthTest: false, fog: false }));
fader.renderOrder = 99; camera.add(fader);
let fading = null;
function fade(cb) { if (!renderer.xr.isPresenting) return cb(); fading = { t0: performance.now(), cb, done: false }; }
function stepFade() {
  if (!fading) return;
  const k = (performance.now() - fading.t0) / 250;
  if (k < 1) fader.material.opacity = k;
  else if (!fading.done) { fading.done = true; fading.cb(); fading.t0 = performance.now() + 0; fading.out = true; }
  if (fading.out) { const k2 = (performance.now() - fading.t0) / 300; fader.material.opacity = Math.max(0, 1 - k2); if (k2 >= 1) fading = null; }
}

// комфорт: при движении и повороте поле зрения сужается (виньетка), иначе на ходу укачивает
const vig = (() => {
  const cv = document.createElement('canvas'); cv.width = cv.height = 256; const cx = cv.getContext('2d');
  const g = cx.createRadialGradient(128, 128, 0, 128, 128, 128);
  g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(0.5, 'rgba(0,0,0,0)'); g.addColorStop(0.8, 'rgba(0,0,0,.92)'); g.addColorStop(1, 'rgba(0,0,0,1)');
  cx.fillStyle = g; cx.fillRect(0, 0, 256, 256);
  const m = new THREE.Mesh(new THREE.PlaneGeometry(3.4, 3.4), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(cv), transparent: true, depthTest: false, depthWrite: false, fog: false }));
  m.position.set(0, 0, -0.4); m.renderOrder = 98;   // дальше ближней плоскости камеры (в режиме «на месте» near = 0.3 м)
   m.visible = false; camera.add(m); return m;
})();
nav.vig = 0; nav.moveMag = 0; nav.turnPulse = 0;
const edge = { t: 0, pts: null, area: null, shown: false };
function cliffEdgeCheck(dt) {
  edge.t += dt; if (edge.t < 0.4) return; edge.t = 0;
  if (!S.stand || !S.area) { if (edge.shown) { $('edgeWarn').style.display = 'none'; edge.shown = false; } return; }
  if (edge.area !== S.area) { edge.area = S.area; edge.pts = linesOf(S.area.layers?.cliffs).flatMap((c) => resample(c.cs, 15).map((q) => q.c)); }
  if (!edge.pts.length) return;
  const h = new THREE.Vector3(); camera.getWorldPosition(h); const here = sceneToLL(h.x, h.z);
  let md = Infinity; for (const c of edge.pts) { const d = meters(here, c); if (d < md) md = d; }
  const on = md < CLIFF_RED && nav.alt < 5;
  let w = $('edgeWarn'); if (!w) { w = document.createElement('div'); w.id = 'edgeWarn'; w.className = 'hud edgewarn'; document.body.appendChild(w); }
  if (on) { const txt = fmt(t('edgeWarn'), { d: Math.round(md) }); w.textContent = txt; w.style.display = renderer.xr.isPresenting ? 'none' : 'block'; if (renderer.xr.isPresenting && !edge.shown) vrInfo.set(txt, 'red'); }
  else w.style.display = 'none';
  edge.shown = on;
}
function stepComfort(dt) {
  cliffEdgeCheck(dt);
  const on = renderer.xr.isPresenting && S.stand;
  const want = on ? Math.min(1, nav.moveMag * 0.8 + nav.turnPulse) : 0;
  nav.vig += (want - nav.vig) * Math.min(1, dt * (want > nav.vig ? 10 : 3));
  nav.moveMag = 0; nav.turnPulse = Math.max(0, nav.turnPulse - dt * 2.5);
  vig.visible = nav.vig > 0.02; vig.scale.setScalar(1 - 0.62 * nav.vig);    // 1 → круг за пределами поля зрения, 0.38 → туннель ~35°
  ambient.update(dt);
}
// фоновый звук: ветер (шум с плавающим фильтром), тише на земле у обрыва, громче при подъёме и ходьбе
const ambient = (() => {
  let ac = null, gain, filt, on = false;
  function start() {
    try {
      ac ??= new (window.AudioContext || window.webkitAudioContext)(); ac.resume?.();
      if (gain) return; const len = ac.sampleRate * 4, buf = ac.createBuffer(1, len, ac.sampleRate), d = buf.getChannelData(0); let b = 0;
      for (let i = 0; i < len; i++) { b = b * 0.985 + (Math.random() * 2 - 1) * 0.12; d[i] = b; }   // коричневый шум
      const src = ac.createBufferSource(); src.buffer = buf; src.loop = true;
      filt = ac.createBiquadFilter(); filt.type = 'lowpass'; filt.frequency.value = 600; gain = ac.createGain(); gain.gain.value = 0;
      src.connect(filt); filt.connect(gain); gain.connect(ac.destination); src.start(); on = true;
    } catch { /* без звука */ }
  }
  function update() {
    if (!gain) return; const t = ac.currentTime, k = S.stand ? 1 : 0.3;
    gain.gain.setTargetAtTime(0.35 * k * (0.7 + 0.3 * Math.sin(t * 0.35) * Math.sin(t * 0.9)) * (1 + Math.min(1, nav.alt / 80)), t, 0.4);
    filt.frequency.setTargetAtTime(420 + 500 * Math.min(1, nav.alt / 60) + 300 * (0.5 + 0.5 * Math.sin(t * 0.23)), t, 0.5);
  }
  function stop() { if (gain) gain.gain.setTargetAtTime(0, ac.currentTime, 0.2); }
  return { start, update, stop };
})();

const ctrls = [], tmpM = new THREE.Matrix4(); let lastPick = null;
function aimRay(c) { ray.camera = camera; tmpM.identity().extractRotation(c.matrixWorld); ray.ray.origin.setFromMatrixPosition(c.matrixWorld); ray.ray.direction.set(0, 0, -1).applyMatrix4(tmpM); }
for (let i = 0; i < 2; i++) {
  const c = renderer.xr.getController(i); c.userData.hand = i === 0 ? 'left' : 'right';
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(0, 0, -1)]), new THREE.LineBasicMaterial({ color: 0xf2b632 }));
  line.scale.z = 4; c.add(line); c.userData.line = line; rig.add(c); ctrls.push(c);
  c.addEventListener('connected', (e) => { c.userData.hand = e.data.handedness || c.userData.hand; });
  c.addEventListener('selectstart', () => {
    aimRay(c);
    if (hud.visible) { const h = ray.intersectObject(vrMenuP.mesh, false)[0]; if (h) { const k = menuIndexAt(h.uv); if (k >= 0) menu.items[k].a(); return; } }
    if (c.userData.hand === 'left') { placeHud(); return; }   // левый курок — меню перед собой
    const hit = ray.intersectObjects(pickables, false)[0];
    if (!hit) { walk.teleportRay(ray); return; }            // луч в землю — телепорт (в режиме «на месте»)
    const d = hit.object.userData, key = d.place?.id || d.spot?.id || d.feature?.properties?.code || d.f?.properties?.crop || d.type;
    if (d.type === 'place' && lastPick === key) { openPlace(d.place); lastPick = null; return; }
    const cc = d.spot?.c || d.feature?.geometry?.coordinates || d.f?.geometry?.coordinates;
    if (lastPick === key && cc) { fade(() => standAt(cc[0], cc[1])); lastPick = null; return; }
    showInfo(d); lastPick = key;
  });
  c.addEventListener('squeezestart', () => { if (S.stand) fade(exitStand); else if (S.area?.kind === 'place' && S.places) openRegion(); });
}
const walk = initWalk({ THREE, S, G, world, scene, rig, camera, renderer, nav, hud, menuMesh: vrMenuP.mesh, pickables, ctrls, mosaic, lon2tx, lat2ty, linesOf, CAR_HW,
  sceneToLL, groundAt, moveStand, fade, isFading: () => !!fading, getTerrainMesh: () => terrainMesh });
function vrInput(dt) {
  const session = renderer.xr.getSession(); if (!session) return;
  for (const src of session.inputSources) {
    const gp = src.gamepad; if (!gp || gp.axes.length < 2) continue;
    const x = gp.axes.length >= 4 ? gp.axes[2] : gp.axes[0], y = gp.axes.length >= 4 ? gp.axes[3] : gp.axes[1];
    const dz = (v) => (Math.abs(v) < 0.15 ? 0 : v);
    if (src.handedness === 'left') {
      if (S.stand) { if (dz(x) || dz(y)) moveStand(-dz(y), dz(x), 0, dt); }
      else if (dz(x) || dz(y)) {                                               // макет: левый стик двигает карту
        const head = new THREE.Vector3(); camera.getWorldPosition(head);
        const fwd = new THREE.Vector3(); camera.getWorldDirection(fwd); fwd.y = 0;
        if (fwd.lengthSq() < 1e-6) fwd.set(0, 0, -1); fwd.normalize();
        const right = new THREE.Vector3(-fwd.z, 0, fwd.x);
        const sp = 0.9 * dt;                                                   // ~0.9 м/с при полном отклонении
        world.position.addScaledVector(right, -dz(x) * sp).addScaledVector(fwd, dz(y) * sp);
      }
    }
    else if (S.stand) {
      if (dz(y)) { moveStand(0, 0, -dz(y) * dt * 60, dt); }                    // вверх/вниз — «взгляд дрона»
      if (Math.abs(x) > 0.7 && nav.turnReady) {                               // плавный рывок поворота 30°
        nav.turnReady = false; const head = new THREE.Vector3(); camera.getWorldPosition(head);
        nav.turnPulse = 0.7; const ang = -Math.sign(x) * Math.PI / 6; rig.position.sub(head).applyAxisAngle(new THREE.Vector3(0, 1, 0), ang).add(head); rig.rotation.y += ang;
      } else if (Math.abs(x) < 0.3) nav.turnReady = true;
    } else {                                                                   // макет на столе: вращать и масштабировать
      world.rotation.y += dz(x) * dt * 1.2;
      if (dz(y)) {                                                             // масштаб вокруг точки перед глазами
        const s0 = world.scale.x, s1 = Math.max(0.4, Math.min(40, s0 * (1 - dz(y) * dt * 1.5)));
        const head = new THREE.Vector3(); camera.getWorldPosition(head);
        const fwd = new THREE.Vector3(); camera.getWorldDirection(fwd); fwd.y = 0;
        if (fwd.lengthSq() < 1e-6) fwd.set(0, 0, -1); fwd.normalize();
        const pivot = head.clone().addScaledVector(fwd, 0.6); pivot.y = world.position.y;
        world.position.sub(pivot).multiplyScalar(s1 / s0).add(pivot);
        world.scale.setScalar(s1);
      }
    }
  }
  // подсветка пункта меню под лучом правой руки
  if (hud.visible) {
    let idx = -1;
    for (const c of ctrls) if (c.userData.hand === 'right') { aimRay(c); const h = ray.intersectObject(vrMenuP.mesh, false)[0]; if (h) idx = menuIndexAt(h.uv); c.userData.line.scale.z = h ? h.distance : 4; }
    if (idx !== menu.hover) { menu.hover = idx; drawMenu(); }
  }
}
renderer.xr.addEventListener('sessionstart', () => {
  document.body.classList.add('xr');   // прячет ссылки-переходы (навигация закрыла бы сессию)
  try { renderer.xr.setFoveation(1); } catch { /* не везде есть */ } ambient.start();
  $('look').style.display = 'none'; if (S.stand) { rig.rotation.y = look.yaw; camera.position.set(0, 0, 0); camera.rotation.set(0, 0, 0); } else tableEnv();
  setTimeout(() => { placeHud(); vrInfo.set(t(S.stand ? 'vrHint' : 'vrHintTable')); }, 300);
});
renderer.xr.addEventListener('sessionend', () => {
  document.body.classList.remove('xr');
  ambient.stop();
  hud.visible = false;
  if (!S.stand) { world.rotation.set(0, 0, 0); world.scale.setScalar(1); world.position.copy(WORLD_POS); setTimeout(() => { tableEnv(); camera.position.set(0, 1.9, 0.7); controls.target.copy(WORLD_POS); camera.lookAt(WORLD_POS); }, 0); }
  else {   // остаёмся там, куда дошли; «взгляд дрона» сбрасываем на землю
    const x = rig.position.x, z = rig.position.z; look.yaw = rig.rotation.y; nav.alt = 0;
    setTimeout(() => { rig.rotation.set(0, 0, 0); rig.position.set(x, 0, z); camera.position.set(0, 1.7, 0); camera.rotation.set(look.pitch, look.yaw, 0, 'YXZ'); moveStand(0, 0, 0, 0); }, 0);
  }
});

// ---------- районы ----------
function showMsg(html) { $('msg').innerHTML = html; $('msg').style.display = html ? 'block' : 'none'; }
async function openArea(kind, base, meta, gridMax) {
  if (S.stand) exitStand(); if (fly.on) stopFly(); S.hl = null; world.rotation.set(0, 0, 0); world.scale.setScalar(1); world.position.copy(WORLD_POS);
  showMsg(`<p>${t('loading')}</p>`);
  const grid = await loadTerrain(base, meta.dem, meta.bbox, gridMax);
  const sat = await loadSat(base, meta.sat, meta.bbox);
  const layers = {};
  for (const [k, f] of Object.entries(meta.layers || {})) layers[k] = await getJSON(`${base}/${f}`, true);
  const A = { kind, base, meta, grid, sat, layers, extra: [], spots: [] };
  if (kind !== 'region') for (const L of S.extraLayers || []) A.extra.push(L);
  S.area = A; terrainMesh = null; S.selected = null; S.prof = null; $('info').style.display = 'none';
  if (kind === 'place') A.spots = computeSpots(A);
  if (kind === 'region' && covKnown()) {
    const lines = routeChain() || linesOf(layers.roads).filter((r) => r.cs.some(inBBox)), picked = [];
    for (const u of noCoverageRuns(lines, 250, 5)) { if (picked.length >= 14) break; if (picked.every((o) => meters(o.c, u.c) > 4000)) picked.push(u); }
    A.spots = picked.map((u, k) => ({ id: `region-nocov-${k + 1}`, kind: 'nocov', c: u.c, level: u.km >= 100 ? 'red' : 'yellow', v: { l: Math.round(u.km) }, road: [u.road.p.name, u.road.p.highway].filter(Boolean).join(' · '), osm: u.road.id }));
  }
  A.tex = buildTexture(A); buildTerrain(); applyLang(); overview(); showMsg(''); S.tour = null; refreshMenu();
}
async function openRegion() { const m = await getJSON('./region/meta.json'); await openArea('region', './region', m, 420); }
async function openPlace(pl) { const m = await getJSON(`./places/${pl.id}/meta.json`); await openArea('place', `./places/${pl.id}`, m, 400); }

new ResizeObserver(() => document.documentElement.style.setProperty('--top-h', `${$('top').offsetHeight}px`)).observe($('top'));
async function main() {
  S.cfg = (await getJSON('./config.json', true)) || {};
  if (S.cfg.lang) S.lang = S.cfg.lang;
  await Promise.all(['600 46px "Golos Text"', '400 14px "Golos Text"', '500 14px "Golos Text"'].map((f) => document.fonts.load(f).catch(() => null)));
  S.route = await getJSON('./data/route.geojson', true); S.risks = await getJSON('./data/risks.geojson', true);
  if (!S.route) { S.route = await getJSON('./data/demo/route.geojson', true); S.risks = await getJSON('./data/demo/risks.geojson', true); S.demo = !!S.route; }
  const lidx = (await getJSON(S.demo ? './data/demo/layers.json' : './data/layers/index.json', true)) || [];
  S.extraLayers = [];
  for (const name of lidx) { const data = await getJSON(`${S.demo ? './data/demo' : './data/layers'}/${name}`, true); if (data) S.extraLayers.push({ name, data }); }
  S.search = await getJSON('./data/search/search.geojson', true); S.found = await getJSON('./data/search/detections.geojson', true);
  S.places = await getJSON('./places/index.json', true);
  S.poi = await getJSON('./region/poi.geojson', true);
  S.vp = await getJSON('./data/viewpoints.geojson', true);   // видовые и опасные точки с источниками (audit/viewpoints.geojson)
  S.towers = await getJSON('./region/towers.geojson', true); initCoverage();
  // VR не на критическом пути: сбой кнопки ENTER VR не должен ломать 2D-макет
  try { document.body.appendChild(VRButton.createButton(renderer)); } catch (e) { console.warn('VRButton:', e); }
  const url = readUrlMode();
  const opened = await openInitial(url);
  if (!opened) { S.noData = true; applyLang(); }
  await runUrlMode(url, opened);
}
function showNoData() {
  showMsg(`<h3>${t('noTiles')}</h3><p>${t('noTilesHow')}</p><pre>python tools/fetch_region.py\npython tools/fetch_region.py --only bozzhyra tuzbair sherkala</pre>`);
}

// ---------- параметры URL (только чтение; ничего не пишем на сервер) ----------
// ?place=bozzhyra|tuzbair|sherkala · ?mode=lost&lat&lon&h&v&inc · ?mode=route&trip=<base64url JSON>[&place=] · ?q= · ?fps · ?drone= (safety.js)
function readUrlMode() {
  const Q = new URLSearchParams(location.search), mode = Q.get('mode'), u = { mode: null, place: Q.get('place'), problems: [] };
  if (mode === 'lost') {
    const lat = Q.get('lat'), lon = Q.get('lon');
    u.mode = 'lost'; u.lost = { lat, lon, hours: Q.get('h'), v: Q.get('v'), inc: Q.get('inc') };
    if (!Number.isFinite(+lat) || !Number.isFinite(+lon) || lat === '' || lon === '' || lat == null || lon == null) u.lost.bad = true;
  } else if (mode === 'route') {
    u.mode = 'route';
    try { u.trip = buildTrip(decodeTrip(Q.get('trip'))); } catch (e) { console.warn('trip:', e.message); u.problems.push('tripBad'); u.mode = null; }
  } else if (mode && mode !== 'help') console.warn(`mode=${mode}: неизвестный режим, игнорируется`);
  return u;
}
const inBox = (bb, c) => bb && c[0] >= bb[0] && c[0] <= bb[2] && c[1] >= bb[1] && c[1] <= bb[3];
async function openInitial(u) {
  const hasRegion = !!(S.places?.length && await getJSON('./region/meta.json', true));
  if (S.places?.length) {
    let target = null;
    if (u.place) { target = S.places.find((p) => p.id === u.place); if (!target) u.problems.push('placeUnknown'); }
    if (!target && u.mode === 'lost' && !u.lost.bad) target = S.places.find((p) => inBox(p.bbox, [+u.lost.lon, +u.lost.lat]));
    if (target) { await openPlace(target); return true; }
    if (hasRegion) { await openRegion(); return true; }
    await openPlace(S.places[0]); return true;
  }
  const legacy = await getJSON('./tiles/meta.json', true); // режим одного района (tools/fetch_dem.py)
  if (legacy) { await openArea('single', './tiles', { ...legacy, id: 'single', dem: { ...legacy, path: '.', ext: 'png' }, sat: null, layers: {} }, 320); return true; }
  return false;
}
async function runUrlMode(u, opened) {
  await new Promise((ok) => setTimeout(ok, 0));   // safety уже создан (инициализируется после объявления main)
  for (const k of u.problems) toast(safety.L(k));
  if (u.mode === 'route' && u.trip) {
    S.route = u.trip.route; S.risks = u.trip.risks; S.tripNodes = u.trip.nodes; S.demo = false; S.prof = null;
    if (S.area) { if (S.area.kind === 'place') S.area.spots = computeSpots(S.area); buildOverlays(); applyLang(); toast(`${safety.L('tripOk')}: ${S.route.properties.trip_id}`); if (!u.trip.nodes.some((n) => inBBox([n.lon, n.lat]))) toast(safety.L('tripOutside')); }
    else { applyLang(); }   // данных региона нет: остаётся сообщение «нет данных региона»
  }
  if (u.mode === 'lost') {
    if (u.lost.bad) { toast(safety.L('badLkp')); return; }
    if (S.noData) { S.noData = false; showMsg(''); }   // пояснение «нет данных региона» дублирует сама панель
    safety.openLost(u.lost);
  }
}
// ---------- безопасность (safety.js) ----------
function panel(title, _u, lvl, html) {
  const box = $('info'); S.selected = null;
  box.innerHTML = `<button id="close" class="btn" aria-label="✕">✕</button><h3>${title}</h3><span class="badge b-${lvl}">${t('levels')[lvl] || ''}</span>${html}`;
  box.style.display = 'block'; box.scrollTop = 0;
  $('close').onclick = () => { box.style.display = 'none'; };
}
function toast(msg) {
  let el = $('toast'); if (!el) { el = document.createElement('div'); el.id = 'toast'; el.className = 'hud'; document.body.appendChild(el); }
  el.textContent = msg; el.style.display = 'block'; clearTimeout(toast.h); toast.h = setTimeout(() => { el.style.display = 'none'; }, 4500);
  if (renderer.xr.isPresenting) vrInfo.set(msg);
}
function curPos() {
  if (!S.area) return null;
  if (S.stand) { const h = new THREE.Vector3(); camera.getWorldPosition(h); return sceneToLL(h.x, h.z); }
  return S.hl?.c || S.selected?.spot?.c || S.selected?.c || S.selected?.f?.geometry?.coordinates || S.area.meta?.center || null;
}
safety = initSafety({
  THREE, S, G, t, nm, toLocal, elevAtLL, inBBox, meters, linesOf, polysOf, pointInPoly, resample, covKnown, covered, U: () => U(),
  get ICONS() { return ICONS; }, spotShort: (s) => spotShort(s), spotLong: (s) => spotLong(s), analyze: (c) => analyzePoint(c),
  panel, toast, pos: curPos, vrSay: (txt, lvl) => { if (renderer.xr.isPresenting) vrInfo.set(txt.slice(0, 320), lvl); },
  redraw: () => { if (S.area) buildOverlays(); },
  rebuildArea: () => { const A = S.area; if (!A) return; if (A.kind === 'place') A.spots = computeSpots(A); A.tex?.dispose?.(); A.tex = buildTexture(A); buildTerrain(); applyLang(); refreshMenu(); },
  focus: (c, d) => { if (c && !S.stand) focusOn(c[0], c[1], d); },
  showSpot: (s) => { showInfo({ type: 'spot', spot: s }); if (!S.stand) focusOn(s.c[0], s.c[1], 0.3); },
  openPlace: (pl) => openPlace(pl), exitStand: () => exitStand(), isVR: () => renderer.xr.isPresenting,
});
for (const lg of Object.keys(I18N)) for (const k of ['wetS', 'wetL', 'wetM']) { const save = S.lang; S.lang = lg; I18N[lg][k] = safety.L(k); S.lang = save; }
ICONS.wet = '<path d="M3 16q4-3 8 0t8 0" stroke-width="1.8"/><path d="M7 4v5M11 2v5M15 4v5" stroke-width="1.6"/>';
function safetyUi() {
  const on = S.area?.kind === 'place';
  for (const [id, k, f] of [['rainBtn', S.rain ? 'wet' : 'dry', () => safety.setRain(!S.rain)], ['tripBtn', 'trip', () => safety.showTrip()], ['rulesBtn', 'sosRules', () => safety.showRules()], ['lostBtn', 'lost', () => safety.showLost()], ['demoBtn', 'demo', () => safety.demo()]]) {
    const b = $(id); if (!b) continue; b.textContent = safety.L(k); b.onclick = f;
    b.style.display = on || id === 'tripBtn' || id === 'rulesBtn' || id === 'demoBtn' ? '' : 'none';
  }
  $('rainBtn')?.classList.toggle('on', !!S.rain);
}
main().catch((e) => { console.error(e); showMsg(`<h3>Ошибка</h3><pre>${String(e)}</pre>`); });

// Адаптивная «прогрузка видимости»: следим за временем кадра и сжимаем/расширяем дальность массовки.
// ?q=light|full — фиксированный режим; по умолчанию auto. В VR цель 72 fps (13.9 мс), на ПК — 50.
const QP = new URLSearchParams(location.search).get('q') || 'auto', perf = { ema: 16, t: 0, q: 1 };
const fpsBadge = new URLSearchParams(location.search).has('fps') ? Object.assign(document.body.appendChild(document.createElement('div')), { style: 'position:fixed;right:8px;bottom:40px;z-index:99;font:12px monospace;background:#000a;color:#fff;padding:3px 6px;border-radius:4px' }) : null;
// ?fps в шлеме: DOM-плашку в VR не видно, поэтому та же строка — табличкой у края поля зрения (для замера T09 на Quest)
const fpsVR = fpsBadge ? canvasPanel(0.2, 0.045, 512) : null;
if (fpsVR) { fpsVR.mesh.position.set(0.16, -0.14, -0.7); fpsVR.mesh.visible = false; camera.add(fpsVR.mesh); }
let fpsT = 0;
function stepPerf(ms) {
  perf.ema += (ms - perf.ema) * 0.05;
  if (fpsBadge && performance.now() - fpsT > 500) {
    fpsT = performance.now();
    const line = `${(1000 / perf.ema).toFixed(0)} fps · видимость ${Math.round(perf.q * 100)}%`;
    fpsBadge.textContent = line;
    fpsVR.mesh.visible = renderer.xr.isPresenting;
    if (fpsVR.mesh.visible) { const { cv, tex } = fpsVR, cx = cv.getContext('2d'); cx.clearRect(0, 0, cv.width, cv.height);
      cx.fillStyle = 'rgba(0,0,0,.65)'; cx.fillRect(0, 0, cv.width, cv.height); cx.fillStyle = '#fff'; cx.font = '600 56px monospace';
      cx.textBaseline = 'middle'; cx.fillText(line, 16, cv.height / 2); tex.needsUpdate = true; }
  }
  if (!S.stand) return;
  if (QP === 'light') perf.q = 0.5; else if (QP === 'full') perf.q = 1;
  else if (performance.now() - perf.t > 2000) {
    const target = renderer.xr.isPresenting ? 1000 / 68 : 1000 / 45;
    if (perf.ema > target * 1.08) { perf.q = Math.max(0.4, perf.q - 0.15); perf.t = performance.now(); }
    else if (perf.ema < target * 0.8 && performance.now() - perf.t > 6000) { perf.q = Math.min(1, perf.q + 0.1); perf.t = performance.now(); }
  }
  walk.setQuality(perf.q);
}
let last = performance.now();
renderer.setAnimationLoop(() => {
  const now = performance.now(), dt = Math.min(0.25, (now - last) / 1000); stepPerf(now - last); last = now;
  stepTween(); stepFade();
  if (renderer.xr.isPresenting) vrInput(dt);
  else if (S.stand) {                       // ПК: W/S/A/D — идти, Q/E — подняться/опуститься, Shift — быстрее
    const K = nav.keys, f = (K.has('w') || K.has('ц') ? 1 : 0) - (K.has('s') || K.has('ы') ? 1 : 0), r = (K.has('d') || K.has('в') ? 1 : 0) - (K.has('a') || K.has('ф') ? 1 : 0);
    const u = (K.has('e') || K.has('у') ? 1 : 0) - (K.has('q') || K.has('й') ? 1 : 0), m = K.has('shift') ? 4 : 1;
    if (f || r || u) moveStand(f * m, r * m, u * 40 * dt * m, dt);
  }
  if (fly.on) flyStep(dt); else if (!S.stand && !tween && !renderer.xr.isPresenting) controls.update(); else if (tween) camera.lookAt(controls.target);
  walk.update(dt);                          // детальный рельеф под ногами + кольцо телепорта
  stepComfort(dt);
  renderer.render(scene, camera);
});
addEventListener('resize', () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });
