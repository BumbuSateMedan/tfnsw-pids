/* ===========================================================
   Shared data layer for the Next Service board.
   Used by both the board (app.js) and the admin page (admin.js).
   Everything is stored in one localStorage entry, so editing on
   the admin page updates the board live (via the storage event).

   NOTE: "Next Service" (header title) and the clock are deliberately
   NOT included here — they are fixed / driven by local time.
   =========================================================== */

const BOARD_STORAGE_KEY = "nextServiceBoard";

/* The five cells (line, via, chip, platform, departs) of each following-services row.
   Keys are prefix + row number + part, e.g. "icF" → icF1Line … icF2Dep; index.html builds
   each row from data-row="icF1". */
const BOARD_ROW_PARTS = [
  { part: "Line", label: "Line" },
  { part: "Via",  label: "Via" },
  { part: "Chip", label: "Chip" },
  { part: "Plat", label: "Platform" },
  { part: "Dep",  label: "Departs" },
];
function boardRowFields(screen, prefix, rows) {
  const out = [];
  rows.forEach(function (row, i) {
    BOARD_ROW_PARTS.forEach(function (p, j) {
      out.push({ screen: screen, key: prefix + (i + 1) + p.part, row: i + 1, part: p.part,
                 label: "Row " + (i + 1) + " — " + p.label.toLowerCase(), def: row[j] });
    });
  });
  return out;
}

/* Every editable piece of text, per screen. Each screen lists its fields in the same order:
   headings, via, platform, departs, chips, messages, then the two following-service rows.
   key   = the data-field attribute on the matching element in index.html (saved under this name)
   label = what the admin page shows next to the input
   def   = the default value
   multiline: true = a text box; row/part = a following-services cell (admin shows these as a table) */
const BOARD_FIELDS = [
  /* Next Service — Sydney Trains (Figma Frame 1) */
  { screen: "classic", key: "lineName",    label: "Line name",       def: "City Circle" },
  { screen: "classic", key: "viaMain",     label: "Via",             def: "via Town Hall" },
  { screen: "classic", key: "platNum",     label: "Platform number", def: "4" },
  { screen: "classic", key: "departsTime", label: "Departs time",    def: "2 min" },
  { screen: "classic", key: "chipCars",    label: "Cars chip",       def: "4 cars" },
  { screen: "classic", key: "chipLimited", label: "Stops chip",      def: "All Stops" },
  ...boardRowFields("classic", "f", [
    ["City Circle", "via Town Hall", "All Stops", "7", "5 min"],
    ["City Circle", "via Town Hall", "All Stops", "7", "9 min"],
  ]),

  /* Next Service — Intercity (Figma Frame 9) */
  { screen: "intercity", key: "icTime",      label: "Departure time",  def: "23:01" },
  { screen: "intercity", key: "icDest",      label: "Destination",     def: "Newcastle Intg" },
  { screen: "intercity", key: "icVia",       label: "Via",             def: "via Epping" },
  { screen: "intercity", key: "icPlat",      label: "Platform number", def: "12" },
  { screen: "intercity", key: "icDeparts",   label: "Departs time",    def: "4 min" },
  { screen: "intercity", key: "icChipCars",  label: "Cars chip",       def: "4 cars" },
  { screen: "intercity", key: "icChipStops", label: "Stops chip",      def: "Limited Stops" },
  ...boardRowFields("intercity", "icF", [
    ["Newcastle Intg", "via Epping", "Limited Stops", "2", "1 hr 13m"],
    ["Newcastle Intg", "via Epping", "Limited Stops", "2", "2 hr 13m"],
  ]),

  /* Next Service — Metro (Figma Frame 11) */
  { screen: "metronext", key: "mnLine",    label: "Line name",       def: "Bankstown" },
  { screen: "metronext", key: "mnVia",     label: "Via",             def: "via City" },
  { screen: "metronext", key: "mnPlat",    label: "Platform number", def: "2" },
  { screen: "metronext", key: "mnDeparts", label: "Departs time",    def: "10 min" },
  { screen: "metronext", key: "mnChip",    label: "Stops chip",      def: "All Stops" },
  ...boardRowFields("metronext", "mnF", [
    ["Tallawong", "", "All Stops", "3", "7 min"],
    ["Sydenham", "via City", "All Stops", "2", "14 min"],
  ]),

  /* Service alerts (Figma Frames 3, 4, 5). Messages: each new line in the box is a line on the board. */
  { screen: "nopickup", key: "npTitle",   label: "Heading",         def: "Does not pick up" },
  { screen: "nopickup", key: "npSub",     label: "Second heading",  def: "Does not pick up" },
  { screen: "nopickup", key: "npPlat",    label: "Platform number", def: "12" },
  { screen: "nopickup", key: "npDeparts", label: "Departs time",    def: "4 min" },
  ...boardRowFields("nopickup", "npF", [
    ["Penrith", "via Parramatta", "Limited Stops", "7", "5 min"],
    ["Does not pick up", "", "", "7", "9 min"],
  ]),

  { screen: "noboard", key: "nbTitle", label: "Heading",         def: "Do not board" },
  { screen: "noboard", key: "nbPlat",  label: "Platform number", def: "19" },
  { screen: "noboard", key: "nbMsg1",  label: "Message 1", multiline: true, def: "This train is not in\nservice." },
  { screen: "noboard", key: "nbMsg2",  label: "Message 2", multiline: true, def: "Please do not board\nthis train." },
  ...boardRowFields("noboard", "nbF", [
    ["Homebush", "via Strathfield", "All Stops", "19", "5 min"],
    ["Leppington", "via Granville", "Limited Stops", "19", "15 min"],
  ]),

  { screen: "charter", key: "chTitle", label: "Heading",         def: "Charter train" },
  { screen: "charter", key: "chPlat",  label: "Platform number", def: "2" },
  { screen: "charter", key: "chMsg",   label: "Message", multiline: true, def: "This train is for special\nticket holders only." },
  ...boardRowFields("charter", "chF", [ // Frame 5 shows no rows; fill these in to add some
    ["", "", "", "", ""],
    ["", "", "", "", ""],
  ]),

  /* Notices — Metro closed (Figma Frames 7 & 8) */
  { screen: "metro", key: "mcTitle", label: "Heading", def: "Metro closed" },
  { screen: "metro", key: "mcDate",  label: "Date",    def: "Sunday 13 September" },
  { screen: "metro", key: "mcBody",  label: "Message", multiline: true, def:
      "**Metro services do not run**.\nTesting is underway for\nSouthwest Metro.\n\n" +
      "Buses replace services between\n**Tallawong** and **Chatswood**.\n\n" +
      "Use trains between Epping\nor Chatswood, the City and\nSydenham." },

  /* Notices — Trackwork (Figma Frame 10) */
  { screen: "trackwork", key: "twTitle", label: "Heading", def: "Trackwork" },
  { screen: "trackwork", key: "twDate",  label: "Date",    def: "Sat 10 – Sun 11 Oct" },
  { screen: "trackwork", key: "twBody",  label: "Message", multiline: true, def:
      "**Buses replace trains** between\nOlympic Park, Lidcombe and\nParramatta.\n\n" +
      "Trains run between:\n- the City and Olympic Park\n- Lidcombe and Liverpool or Bankstown\n" +
      "- Parramatta and Penrith, Richmond\nor Leppington\n\n" +
      "T8 Airport Line trains also run between the City and Glenfield." },
];

/* Which layout the board shows, in the admin's dropdown order and groups. */
const BOARD_SCREENS = [
  { key: "classic",   group: "Next Service",   label: "Sydney Trains" },
  { key: "intercity", group: "Next Service",   label: "Intercity" },
  { key: "metronext", group: "Next Service",   label: "Metro" },
  { key: "nopickup",  group: "Service alerts", label: "Does not pick up" },
  { key: "noboard",   group: "Service alerts", label: "Do not board" },
  { key: "charter",   group: "Service alerts", label: "Charter train" },
  { key: "metro",     group: "Notices",        label: "Metro closed" },
  { key: "trackwork", group: "Notices",        label: "Trackwork" },
];

/* Trackwork line headers — one picture per Figma "Line header" variant (icons/lines/).
   badge: true = has a T/M roundel whose white border overhangs the picture's box. */
const BOARD_LINES = [
  { key: "T1-North-Shore",          label: "T1 North Shore Line",                  badge: true },
  { key: "T1-Western",              label: "T1 Western Line",                      badge: true },
  { key: "T2",                      label: "T2 Leppington & Inner West Line",      badge: true },
  { key: "T2-Inner-West",           label: "T2 Inner West Line",                   badge: true },
  { key: "T2-Leppington",           label: "T2 Leppington Line",                   badge: true },
  { key: "T3",                      label: "T3 Liverpool & Inner West Line",       badge: true },
  { key: "T4",                      label: "T4 Eastern Suburbs & Illawarra Line",  badge: true },
  { key: "T5",                      label: "T5 Cumberland Line",                   badge: true },
  { key: "T6",                      label: "T6 Lidcombe & Bankstown Line",         badge: true },
  { key: "T7",                      label: "T7 Olympic Park Line",                 badge: true },
  { key: "T8",                      label: "T8 Airport & South Line",              badge: true },
  { key: "T9",                      label: "T9 Northern Line",                     badge: true },
  { key: "Blue-Mountains",          label: "Blue Mountains Line" },
  { key: "Central-Coast-Newcastle", label: "Central Coast & Newcastle Line" },
  { key: "Hunter",                  label: "Hunter Line" },
  { key: "South-Coast",             label: "South Coast Line" },
  { key: "Southern-Highlands",      label: "Southern Highlands Line" },
];
const BOARD_TW_LINES_DEFAULT = ["T1-Western", "T2", "T3"]; // Figma Frame 10

/* Notice message markup → blocks.
   Blank line = new paragraph, "- " starts a bullet (following lines continue it),
   other newlines are kept as line breaks. **bold** is handled when rendering. */
function parseNotice(text) {
  const blocks = [];
  let cur = null;
  String(text).split("\n").forEach(function (line) {
    if (line.trim() === "") { cur = null; return; }
    if (line.startsWith("- ")) {
      cur = { bullet: true, lines: [line.slice(2)] };
      blocks.push(cur);
      return;
    }
    if (!cur) { cur = { bullet: false, lines: [] }; blocks.push(cur); }
    cur.lines.push(line);
  });
  return blocks;
}

/* The scrolling station list (top to bottom). */
const BOARD_STATIONS_DEFAULT = [
  "Burwood", "Ashfield", "Newtown", "Redfern", "Central",
  "Town Hall", "Wynyard", "Circular Quay", "St James", "Museum",
];

/* Stopping pattern for the intercity board (Figma Frame 9). */
const BOARD_IC_STATIONS_DEFAULT = [
  "Strathfield", "Epping", "Eastwood", "Hornsby", "Asquith",
  "Mount Colah", "Mount Kuring-gai", "Berowra", "Cowan", "Hawkesbury River",
];

/* Stops for the Metro board (Figma Frame 11). */
const BOARD_MN_STATIONS_DEFAULT = [
  "Crows Nest", "Victoria Cross", "Barangaroo", "Martin Place", "Gadigal",
  "Central", "Waterloo", "Sydenham", "Marrickville", "Dulwich Hill",
];

/* Stations the admin can pick for live data, with their platform numbers.
   A short sample, used only when data/feed.py isn't running (it serves the real list at /api/stations). */
const BOARD_FEED_STATIONS = [
  { name: "Central", platforms: "16 17 18 19 20 21 22 23 24 25".split(" ") },
  { name: "Town Hall", platforms: "1 2 3 4 5 6".split(" ") },
  { name: "Wynyard", platforms: "3 4 5 6".split(" ") },
  { name: "Strathfield", platforms: "1 2 3 4 5 6 7 8".split(" ") },
  { name: "Parramatta", platforms: "1 2 3 4".split(" ") },
];

/* Which saved station list a screen scrolls ("" = the screen has no station list). */
function boardStationsKey(screen) {
  return { classic: "stations", intercity: "icStations", metronext: "mnStations" }[screen] || "";
}

/* Line-badge icons shown as clickable thumbnails on the admin page.
   Drop your icon files into the icons/ folder and add a line here:
     { file: "icons/T2.svg", label: "T2" },
   "file" is the path used as the <img src>; "label" is the caption. */
const BOARD_ICONS = [
  { file: "icons/T1.svg", label: "T1" },
  { file: "icons/T2.svg", label: "T2" },
  { file: "icons/T3.svg", label: "T3" },
  { file: "icons/T4.svg", label: "T4" },
  { file: "icons/T5.svg", label: "T5" },
  { file: "icons/T6.svg", label: "T6" },
  { file: "icons/T7.svg", label: "T7" },
  { file: "icons/T8.svg", label: "T8" },
  { file: "icons/T9.svg", label: "T9" },
  { file: "icons/L1.svg", label: "L1" },
  { file: "icons/L2.svg", label: "L2" },
  { file: "icons/L3.svg", label: "L3" },
  { file: "icons/F1.svg", label: "F1" },
  { file: "icons/F2.svg", label: "F2" },
  { file: "icons/F3.svg", label: "F3" },
  { file: "icons/F4.svg", label: "F4" },
  { file: "icons/F5.svg", label: "F5" },
  { file: "icons/F6.svg", label: "F6" },
  { file: "icons/F7.svg", label: "F7" },
  { file: "icons/F8.svg", label: "F8" },
  { file: "icons/F9.svg", label: "F9" },
  { file: "icons/F10.svg", label: "F10" },
];

const BOARD_LOGO_DEFAULT = BOARD_ICONS[0].file;

/* Read saved values, falling back to defaults for anything missing. */
function loadBoardData() {
  let saved = {};
  try {
    saved = JSON.parse(localStorage.getItem(BOARD_STORAGE_KEY)) || {};
  } catch (e) {
    saved = {};
  }

  const data = {};
  BOARD_FIELDS.forEach(function (f) {
    data[f.key] = typeof saved[f.key] === "string" ? saved[f.key] : f.def;
  });
  data.stations = Array.isArray(saved.stations) ? saved.stations : BOARD_STATIONS_DEFAULT.slice();
  data.icStations = Array.isArray(saved.icStations) ? saved.icStations : BOARD_IC_STATIONS_DEFAULT.slice();
  data.mnStations = Array.isArray(saved.mnStations) ? saved.mnStations : BOARD_MN_STATIONS_DEFAULT.slice();
  // (an older version saved twLines as text — anything that isn't a list falls back to the default)
  data.twLines = Array.isArray(saved.twLines) ? saved.twLines : BOARD_TW_LINES_DEFAULT.slice();
  // A badge that's no longer offered (e.g. M1, removed) falls back to the default.
  data.logo = BOARD_ICONS.some(function (i) { return i.file === saved.logo; }) ? saved.logo : BOARD_LOGO_DEFAULT;
  data.screen = BOARD_SCREENS.some(function (s) { return s.key === saved.screen; }) ? saved.screen : "classic";
  // Live data (data/feed.py): on/off, station + platform ("" = none chosen / all platforms).
  // The real station list only exists while feed.py runs, so the admin checks names, not this.
  data.live = saved.live === true;
  data.station = typeof saved.station === "string" ? saved.station : "";
  data.platform = typeof saved.platform === "string" ? saved.platform : "";
  return data;
}

/* Persist the whole data object. */
function saveBoardData(data) {
  localStorage.setItem(BOARD_STORAGE_KEY, JSON.stringify(data));
}
