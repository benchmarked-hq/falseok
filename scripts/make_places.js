// Writes src/falseok/places.json (and its copy in js/): how each country is written in 13 languages and in its own, from
// Unicode CLDR through Intl, plus the big cities whose name changes from one language to another (not Luxembourg and Singapore: they are countries).
// The cities of the world come from GeoNames: https://download.geonames.org/export/dump/cities15000.zip
// node scripts/make_places.js cities15000.txt
const fs = require("fs"), path = require("path");
const { fold } = require("../js/lib/answer.js");
const LANGS = "en de fr es it pt nl pl ro cs hu sv tr".split(" ");
const MORE = { US: ["us", "usa", "u s a", "america"], GB: ["uk", "great britain", "england", "scotland", "wales", "northern ireland"], AE: ["uae"], CZ: ["czech republic"], TR: ["turkey"], NL: ["holland"], KR: ["south korea", "korea"], RU: ["russia"] };
const CITIES = `DE|Munich|Munchen|Muenchen|Monachium|Monaco di Baviera|Mnichov
DE|Nuremberg|Nurnberg|Nuernberg|Norymberga|Norimberga
DE|Cologne|Koln|Koeln|Colonia|Kolonia|Keulen
DE|Frankfurt|Francfort|Francoforte|Frankfurt am Main
DE|Hanover|Hannover
DE|Brunswick|Braunschweig
DE|Dusseldorf|Duesseldorf
DE|Hamburg|Hambourg|Hamburgo|Amburgo
DE|Berlin|Berlino|Berlim|Berlijn
DE|Leipzig|Lipsia|Lipsk
DE|Dresden|Dresde|Dresda|Drezno
AT|Vienna|Wien|Vienne|Viena|Wieden|Bec|Becs|Wenen|Viden
CH|Zurich|Zuerich|Zurigo|Zurych
CH|Geneva|Geneve|Genf|Ginevra|Ginebra|Genewa
CH|Basel|Bale|Basilea|Bazylea
CH|Bern|Berne|Berna|Berno
CH|Lucerne|Luzern|Lucerna
FR|Paris|Parigi|Paryz|Parijs|Pariz
FR|Lyon|Lyons|Lione
FR|Marseille|Marseilles|Marsiglia|Marsella|Marsylia
FR|Nice|Nizza|Niza|Nicea
FR|Strasbourg|Strassburg|Strasburgo|Estrasburgo
IT|Rome|Roma|Rom|Rzym|Rim
IT|Milan|Milano|Mailand|Mediolan|Milao
IT|Turin|Torino|Turyn
IT|Florence|Firenze|Florenz|Florencia|Florencja|Florenta
IT|Venice|Venezia|Venedig|Venise|Venecia|Wenecja|Venetia
IT|Naples|Napoli|Neapel|Napoles|Neapol
IT|Genoa|Genova|Genua|Genes
ES|Seville|Sevilla|Siviglia|Sewilla
ES|Barcelona|Barcelone|Barcellona
ES|Saragossa|Zaragoza
PT|Lisbon|Lisboa|Lissabon|Lisbonne|Lisbona|Lizbona|Lisabona
PT|Porto|Oporto
NL|The Hague|Den Haag|s Gravenhage|La Haye|La Haya|Haga
BE|Brussels|Bruxelles|Brussel|Brussel|Bruselas|Bruksela|Brusel
BE|Antwerp|Antwerpen|Anvers|Amberes|Antwerpia
BE|Ghent|Gent|Gand
BE|Bruges|Brugge|Brujas
GB|London|Londres|Londra|Londyn|Londen|Londyn
GB|Edinburgh|Edimbourg|Edimburgo|Edynburg
IE|Dublin|Dublino|Baile Atha Cliath
DK|Copenhagen|Kobenhavn|Kopenhagen|Copenhague|Copenaghen|Kopenhaga|Copenhaga
SE|Gothenburg|Goteborg
SE|Stockholm|Estocolmo|Stoccolma|Sztokholm
FI|Helsinki|Helsingfors
PL|Warsaw|Warszawa|Warschau|Varsovie|Varsovia|Varsavia
PL|Krakow|Cracow|Krakau|Cracovie|Cracovia
PL|Wroclaw|Breslau|Breslavia
PL|Gdansk|Danzig
PL|Poznan|Posen
PL|Lodz|Lodsch
CZ|Prague|Praha|Prag|Praga
CZ|Brno|Brunn
SK|Bratislava|Pressburg|Pozsony
HU|Budapest|Budapeszt|Budapesta
RO|Bucharest|Bucuresti|Bukarest|Bucarest|Bukareszt|Bucareste
RO|Cluj Napoca|Cluj|Klausenburg|Kolozsvar
RO|Timisoara|Temeswar|Temesvar
RO|Iasi|Jassy
BG|Sofia|Sofija|София
RS|Belgrade|Beograd|Belgrad|Belgrado|Београд
HR|Zagreb|Agram|Zagabria
SI|Ljubljana|Laibach|Lubiana
GR|Athens|Athina|Athen|Athenes|Atene|Atenas|Ateny|Atena|Αθήνα|Αθήναι
GR|Thessaloniki|Salonica|Saloniki|Salonic|Θεσσαλονίκη
TR|Istanbul|Estambul|Stambul|Stambul
UA|Kyiv|Kiev|Kiew|Kijow|Київ|Киев
UA|Lviv|Lvov|Lemberg|Lwow|Львів|Львов
RU|Moscow|Moskva|Moskau|Moscou|Moscu|Mosca|Moskwa|Moscova|Москва
RU|Saint Petersburg|St Petersburg|Sankt Peterburg|San Pietroburgo|Санкт-Петербург
MD|Chisinau|Kishinev
LT|Vilnius|Wilno|Wilna
EE|Tallinn|Tallin|Reval
MX|Mexico City|Ciudad de Mexico|CDMX|Mexico DF|Mexico D F|Mexiko Stadt
BR|Sao Paulo|San Pablo
CU|Havana|La Habana|Havanna
CN|Beijing|Peking|Pekin|Pechino|北京
CN|Guangzhou|Canton|广州|廣州
JP|Tokyo|Tokio|東京|东京
KR|Seoul|Seul|서울
IN|Mumbai|Bombay|मुंबई|मुम्बई
IN|Bengaluru|Bangalore|ಬೆಂಗಳೂರು|बेंगलुरु
IN|Kolkata|Calcutta|কলকাতা|कोलकाता
IN|Chennai|Madras|சென்னை|चेन्नई
VN|Ho Chi Minh City|Ho Chi Minh|TP HCM|TPHCM|HCMC|Saigon
EG|Cairo|Le Caire|Kairo|El Cairo|القاهرة
AE|Dubai|Dubay|دبي`;
const STATES = "AL Alabama,AK Alaska,AZ Arizona,AR Arkansas,CA California,CO Colorado,CT Connecticut,DE Delaware,DC District of Columbia,FL Florida,GA Georgia,HI Hawaii,ID Idaho,IL Illinois,IN Indiana,IA Iowa,KS Kansas,KY Kentucky,LA Louisiana,ME Maine,MD Maryland,MA Massachusetts,MI Michigan,MN Minnesota,MS Mississippi,MO Missouri,MT Montana,NE Nebraska,NV Nevada,NH New Hampshire,NJ New Jersey,NM New Mexico,NY New York,NC North Carolina,ND North Dakota,OH Ohio,OK Oklahoma,OR Oregon,PA Pennsylvania,RI Rhode Island,SC South Carolina,SD South Dakota,TN Tennessee,TX Texas,UT Utah,VT Vermont,VA Virginia,WA Washington,WV West Virginia,WI Wisconsin,WY Wyoming";
// Two-letter regions written after a city: "Milano, MI" is not Michigan. From CLDR's validity/subdivision.xml; for AR, CO
// and MX also the letters people write, which are not ISO's; for GB the parts of London and Northern Ireland; for CA and US the quarters of a city.
const REGIONS = {
  AE: "AJ AZ DU FU RK SH UQ",
  AL: "BR BU DI DL DR DV EL ER FR GJ GR HA KA KB KC KO KR KU LB LE LU MK MM MR MT PG PQ PR PU SH SK SR TE TP TR VL",
  AM: "AG AR AV ER GR KT LO SH SU TV VD",
  AR: "BA CB CC CF CH CN CT DF ER FM JY LP LR MN MZ NQ RN SA SC SE SF SJ SL TF TM",
  AU: "ACT NSW NT QLD SA TAS VIC WA",
  AZ: "BA GA LA MI NA NV NX SA SM SR XA YE",
  BI: "BB BL BM BR CA CI GI KI KR KY MA MU MW MY NG RM RT RY",
  BJ: "AK AL AQ BO CO DO KO LI MO OU PL ZO",
  BN: "BE BM TE TU",
  BQ: "BO SA SE",
  BR: "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO",
  BS: "AK BI BP BY CE CI CK CO CS EG EX FP GC HI HT IN LI MC MG MI NE NO NP NS RC RI SA SE SO SS SW WG",
  BT: "GA TY",
  BW: "CE CH FR GA GH JW KG KL KW LO NE NW SE SO SP ST",
  BY: "BR HM HO HR MA MI VI",
  BZ: "BZ CY OW SC",
  CA: "AB BC MB NB NE NL NS NT NU NW ON PE QC SE SK SW YT",
  CD: "BC BN BU EQ HK HL HU IT KA KC KE KG KL KN KS KW LO LU MA MN MO NK NU OR SA SK SU TA TO TU",
  CF: "AC BB BK HK HM HS KB KG LB MB MP NM OP SE UK VK",
  CH: "AG AI AR BE BL BS FR GE GL GR JU LU NE NW OW SG SH SO SZ TG TI UR VD VS ZG ZH",
  CI: "AB BS CM DN GD LC LG MG SM SV VB WR YM ZZ",
  CL: "AI AN AP AR AT BI CO LI LL LR MA ML NB RM TA VS",
  CM: "AD CE EN ES LT NO NW OU SU SW",
  CN: "AH BJ CQ FJ GD GS GX GZ HA HB HE HI HK HL HN JL JS JX LN MO NM NX QH SC SD SH SN SX TJ TW XJ XZ YN ZJ",
  CO: "AM AN AR AT BL BY CA CE CH CL CO CQ CS CU DC GN GV HU LG MA ME NA NS PU QD RI SA ST SU TO VC VD VP",
  CR: "SJ",
  CV: "BR BV CA CF CR MA MO PA PN PR RB RG RS SD SF SL SM SO SS SV TA TS",
  CZ: "JC JM KA KR LI MO OL PA PL PR ST US VY ZL",
  DE: "BB BE BW BY HB HE HH MV NI NW RP SH SL SN ST TH",
  DJ: "AR AS DI DJ OB TA",
  EC: "SD SE",
  EG: "BA BH DK DT GH GZ IS JS KB KN LX MN MT",
  ER: "AN DK DU GB MA SK",
  ES: "AB AL AN AR AS AV BA BI BU CA CB CC CE CL CM CN CO CR CS CT CU EX GA GC GI GR GU HU IB LE LO LU MA MC MD ML MU NA NC OR PM PO PV RI SA SE SG SO SS TE TF TO VA VC VI ZA",
  ET: "AA AF AM BE DD GA HA OR SI SN SO SW TI",
  FR: "BL CP GF GP MF MQ NC PF PM RE TF WF YT",
  GB: "EC NE NI NW SE SW WC",
  GE: "AB AJ GU IM KA KK MM RL SJ SK SZ TB",
  GH: "AA AF AH BA BE BO CP EP NE NP OT SV TV UE UW WN WP",
  GL: "AV KU QA QE QT SM",
  GN: "BE BF BK CO DB DI DL DU FA FO FR GA GU KA KB KD KE KN KO KS LA LE LO MC MD ML MM NZ PI SI TE TO YO",
  GQ: "AN BN BS CS DJ KN LI WN",
  GT: "AV BV CM CQ ES GU HU IZ JA JU PE PR QC QZ RE SA SM SO SR SU TO ZA",
  GW: "BA BL BM BS CA GA OI QU TO",
  GY: "BA CU DE EB ES MA PM PT UD UT",
  HN: "AT CH CL CM CP CR EP FM GD IB IN LE LP OC OL SB VA YO",
  HT: "AR CE GA ND NE NI NO OU SD SE",
  HU: "BA BC BE BK BU BZ CS DE DU EG ER FE GS GY HB HE HV JN KE KM KV MI NK NO NY PE PS SD SF SH SK SN SO SS ST SZ TB TO VA VE VM ZA ZE",
  ID: "AC BA BB BE BT GO JA JB JI JK JT JW KA KB KI KR KS KT KU LA MA ML MU NB NT NU PA PB PD PE PP PS PT RI SA SB SG SL SM SN SR SS ST SU YO",
  IE: "CE CN CO CW DL KE KK KY LD LH LK LM LS MH MN MO OY RN SO TA WD WH WW WX",
  IL: "HA JM TA",
  IN: "AN AP AR AS BR CG CH CT DD DH DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY RJ SK TG TN TR TS UK UP UT WB",
  IQ: "AN AR BA BB BG DA DI DQ KA KI KR MA MU NA NI QA SD SU WA",
  IT: "AG AL AN AO AP AQ AR AT AV BA BG BI BL BN BO BR BS BT BZ CA CB CE CH CI CL CN CO CR CS CT CZ EN FC FE FG FI FM FR GE GO GR IM IS KR LC LE LI LO LT LU MB MC ME MI MN MO MS MT NA NO NU OG OR OT PA PC PD PE PG PI PN PO PR PT PU PV PZ RA RC RE RG RI RM RN RO SA SD SI SO SP SR SS SU SV TA TE TN TO TP TR TS TV UD VA VB VC VE VI VR VS VT VV",
  JO: "AJ AM AQ AT AZ BA IR JA KA MA MD MN",
  KG: "GB GO",
  KW: "AH FA HA JA KU MU",
  LA: "AT BK BL CH HO KH LM LP OU PH SL SV VI VT XA XE XI XN XS",
  LB: "AK AS BA BH BI JA JL NA",
  LR: "BG BM CM GB GG GK GP LO MG MO MY NI RG RI SI",
  LT: "AL KL KU MR PN SA TA TE UT VL",
  LU: "CA CL DI EC ES GR LU ME RD RM VD WI",
  LY: "BA BU DR GT JA JG JI JU KF MB MI MJ MQ NL NQ SB SR TB WA WD WS ZA",
  MC: "CL CO FO GA JE LA MA MC MG MO MU PH SD SO SP SR VR",
  MD: "AN BA BD BR BS CA CL CM CR CS CT CU DO DR DU ED FA FL GA GL HI IA LE NI OC OR RE RI SD SI SN SO ST SV TA TE UN",
  MU: "AG BL BR CC CU FL GP MO PA PL PU PW QB RO RR SA VP",
  MV: "CE NC NO SC SU UN US",
  MW: "BA BL CK CR CT DE DO KR KS LI LK MC MG MH MU MW MZ NB NE NI NK NS NU PH RU SA TH ZO",
  MX: "AG AS BC BN BS CC CH CI CL CM CO CP CS CX DF DG EM GR GT HG HI JA JC MC MI MN MO MS MX NA NL NT OA OC PL PU QR QT SI SL SO SP SR TB TC TL TM TS VE VZ YN YU ZA ZS",
  NA: "CA ER HA KA KE KH KU KW OD OH ON OS OT OW",
  NG: "AB AD AK AN BA BE BO BY CR DE EB ED EK EN FC GO IM JI KD KE KN KO KT KW LA NA NI OG ON OS OY PL RI SO TA YO ZA",
  NI: "AN AS BO CA CI CO ES GR JI LE MD MN MS MT NS RI SJ",
  NL: "AW CW DR FL FR GE GR LI NB NH OV SX UT ZE ZH",
  NP: "BA BH DH GA JA KA KO LU MA ME NA RA SA SE",
  OM: "BA BJ BS BU DA MA MU SH SJ SS WU ZA ZU",
  PA: "EM KY NB NT",
  PK: "BA GB IS JK KP PB SD TA",
  PL: "DS KP LB LD LU MA MZ OP PD PK PM SK SL WN WP ZP",
  QA: "DA KH MS RA SH US WA ZA",
  RO: "AB AG AR BC BH BN BR BT BV BZ CJ CL CS CT CV DB DJ GJ GL GR HD HR IF IL IS MH MM MS NT OT PH SB SJ SM SV TL TM TR VL VN VS",
  RS: "KM VO",
  RU: "AD AL BA BU CE CU DA IN KB KC KK KL KO KR ME MO SA SE TA TY UD",
  SB: "CE CH CT GU IS MK ML RB TE WE",
  SD: "DC DE DN DS DW GD GK GZ KA KH KN KS NB NO NR NW RS SI",
  SE: "AB AC BD",
  SH: "AC HL TA",
  SK: "BC BL KI NI PV TA TC ZI",
  SL: "NW",
  SN: "DB DK FK KA KD KE KL LG MT SE SL TC TH ZG",
  SO: "AW BK BN BR BY GA GE HI JD JH MU NU SA SD SH SO TO WO",
  SR: "BR CM CR MA NI PM PR SA SI WA",
  SS: "BN BW EC EE EW JG LK NU UY WR",
  SV: "AH CA CH CU LI MO PA SA SM SO SS SV UN US",
  SY: "DI DR DY HA HI HL HM ID LA QU RA RD SU TA",
  SZ: "HH LU MA SH",
  TD: "BA BG BO CB EE EO GR HL KA LC LO LR MA MC ME MO ND OD SA SI TA TI WF",
  TJ: "DU GB KT RA SU",
  TL: "AL AN BA BO CO DI ER LA LI MF MT OE VI",
  US: "AK AL AR AS AZ CA CO CT DC DE FL GA GU HI IA ID IL IN KS KY LA MA MD ME MI MN MO MP MS MT NC ND NE NH NJ NM NV NW NY OH OK OR PA PR RI SC SD SE SW TN TX UM UT VA VI VT WA WI WV WY",
  UY: "AR CA CL CO DU FD FS LA MA MO PA RN RO RV SA SJ SO TA TT",
  UZ: "AN BU FA JI NG NW QA QR SA SI SU TK TO XO",
  VN: "CT DN HN HP SG",
  WF: "AL SG UV",
  WS: "AA AL AT FA GE GI PA SA TU VF VS",
  YE: "AB AD AM BA DA DH HD HJ HU IB JA LA MA MR MW RA SA SD SH SN SU TA",
  ZA: "EC FS GP GT LP MP NC NL NW WC",
  ZW: "BU HA MA MC ME MI MN MS MV MW",
};
// Overseas parts that sites also file under their country: "San Juan, Puerto Rico" is in the United States.
const PARTS = { US: "PR GU VI AS MP UM", FR: "MQ GP GF RE YT MF BL PM NC PF WF TF", ES: "IC EA", GB: "JE GG IM GI", NL: "AW CW SX BQ",
  DK: "GL FO", FI: "AX", NO: "SJ BV", AU: "NF CX CC HM", CN: "HK MO" };
const countries = {}, english = new Intl.DisplayNames("en", { type: "region", fallback: "none" });
const A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
for (const a of A) for (const b of A) {
  const code = a + b;
  if (["EU", "EZ", "UN", "XA", "XB", "ZZ", "QO"].includes(code) || !english.of(code)) continue;
  if (Intl.getCanonicalLocales("und-" + code)[0] !== "und-" + code) continue; // a country that is no more (DD, SU)
  const names = new Set();
  const own = new Intl.Locale("und-" + code).maximize();
  for (const l of [...LANGS, own.language, own.baseName])
    for (const style of ["long", "short"]) names.add(fold(new Intl.DisplayNames(l, { type: "region", style }).of(code)));
  for (const n of MORE[code] || []) names.add(n);
  countries[code] = [...names].filter((n) => n.length > 3 || /[^a-z ]/.test(n) || (MORE[code] || []).includes(n));
}
const states = Object.fromEntries(STATES.split(",").map((s) => [s.slice(0, 2), fold(s.slice(3))]));
// Big cities, and any that has the name of a country, a state or a famous city: Montana in Bulgaria, Florence in South Carolina.
const cities = CITIES.split("\n").map((l) => { const [c, ...n] = l.split("|"); return [c, ...new Set(n.map(fold))]; });
const taken = new Set([countries, states, cities].flatMap((x) => Object.values(x).flat()));
const world = {}, towns = { ET: new Set(["somali"]) };
for (const line of fs.readFileSync(process.argv[2], "utf8").split("\n").filter(Boolean)) {
  const f = line.split("\t");
  for (const n of [f[1], f[2], f[1].replace(/ ?\(.*/, "")].map(fold)) {
    const list = Number(f[14]) >= 50000 ? world : taken.has(n) ? towns : {};
    (list[f[8]] = list[f[8]] || new Set()).add(n);
  }
}
const joined = (list) => Object.fromEntries(Object.entries(list).sort().map(([c, n]) => [c, [...n].filter(Boolean).sort().join("|")]));
const out = {
  about: "Country names and regions: Unicode CLDR (Unicode License v3, https://www.unicode.org/license.txt). Cities of the world: GeoNames (CC BY 4.0, https://www.geonames.org). Made by scripts/make_places.js",
  countries,
  states,
  regions: Object.fromEntries(Object.entries(REGIONS).map(([c, r]) => [c, r.split(" ")])),
  parts: Object.fromEntries(Object.entries(PARTS).flatMap(([c, r]) => r.split(" ").map((x) => [x, c]))),
  world: joined(world),
  towns: joined(towns),
  cities,
};
const text = JSON.stringify(out) + "\n";
for (const p of ["../src/falseok/places.json", "../js/lib/places.json"]) fs.writeFileSync(path.join(__dirname, p), text);
console.log(Object.keys(countries).length, "countries,", out.cities.length, "cities,", text.length, "characters");
