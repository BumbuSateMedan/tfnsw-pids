/* ===========================================================
   Admin page — builds the editor for the chosen screen from
   BOARD_SCREENS / BOARD_FIELDS (board-data.js), saves every change
   to localStorage, and refreshes the embedded live preview.
   =========================================================== */
(function () {
  const data = loadBoardData();
  const previewFrame = document.getElementById("preview");

  // Save, then push the change straight into the preview iframe.
  function commit() {
    saveBoardData(data);
    try {
      const win = previewFrame && previewFrame.contentWindow;
      if (win && typeof win.refreshBoard === "function") win.refreshBoard();
    } catch (e) {
      // Opened as a file (file://): Chrome blocks reaching into the iframe, so reload it instead.
      // Without this catch the error stopped the caller, e.g. the form never switched screens.
      previewFrame.src = previewFrame.src;
    }
  }

  // Everything saves live; never let Enter submit (and reload) the page.
  document.getElementById("editor").addEventListener("submit", function (e) { e.preventDefault(); });

  // An input/textarea bound to one saved field.
  function fieldInput(f) {
    const input = document.createElement(f.multiline ? "textarea" : "input");
    if (f.multiline) input.rows = 3; else input.type = "text";
    input.id = "f-" + f.key;
    input.name = f.key;
    input.value = data[f.key];
    input.addEventListener("input", function () {
      data[f.key] = input.value;
      commit();
    });
    return input;
  }

  // A toggle button showing a picture (line badge / trackwork line).
  function pictureButton(src, label, pressed, extraClass, onClick) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pick" + (extraClass ? " " + extraClass : "");
    btn.title = label;
    btn.setAttribute("aria-pressed", String(pressed));
    const img = document.createElement("img");
    img.src = src;
    img.alt = label;
    btn.appendChild(img);
    btn.addEventListener("click", onClick);
    return btn;
  }

  /* --- line badge (Sydney Trains board) --------------------- */
  const iconsWrap = document.getElementById("icons");
  function renderIcons() {
    iconsWrap.textContent = "";
    BOARD_ICONS.forEach(function (icon) {
      iconsWrap.appendChild(pictureButton(icon.file, icon.label, data.logo === icon.file, "", function () {
        data.logo = icon.file;
        commit();
        renderIcons(); // refresh the selected highlight
      }));
    });
  }
  renderIcons();

  /* --- trackwork lines: click to add / remove --------------- */
  const linesWrap = document.getElementById("lines");
  function renderLinePicker() {
    linesWrap.textContent = "";
    BOARD_LINES.forEach(function (line) {
      const on = data.twLines.indexOf(line.key) !== -1;
      linesWrap.appendChild(pictureButton("icons/lines/" + line.key + ".svg", line.label, on, "pick--line", function () {
        data.twLines = on
          ? data.twLines.filter(function (k) { return k !== line.key; })
          : data.twLines.concat(line.key);
        commit();
        renderLinePicker(); // refresh the selected highlight
      }));
    });
  }
  renderLinePicker();

  /* --- stations: one per line (each board with a list keeps its own) --- */
  const stationsEl = document.getElementById("stations");
  const stationsKey = function () { return boardStationsKey(data.screen) || "stations"; };
  stationsEl.addEventListener("input", function () {
    data[stationsKey()] = stationsEl.value
      .split("\n")
      .map(function (s) { return s.trim(); })
      .filter(function (s) { return s.length > 0; });
    commit();
  });

  /* --- live-data station + platform: searchable lists (<input list> + <datalist>) --- */
  const stationEl = document.getElementById("station");
  const platformEl = document.getElementById("platform");
  const ALL = "All platforms";
  let stations = BOARD_FEED_STATIONS;   // replaced by the real list when data/feed.py is running
  const findStation = function (name) {
    const n = name.trim().toLowerCase();
    return stations.find(function (s) { return s.name.toLowerCase() === n; });
  };
  const platformLabel = function () { return data.platform ? "Platform " + data.platform : ALL; };

  function fillList(id, values) {
    document.getElementById(id).replaceChildren(...values.map(function (v) { return new Option(v, v); }));
  }

  function setError(input, msg) {
    if (msg) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid");
    document.getElementById(input.id + "Error").textContent = msg;
  }

  // Each returns true when the text is a valid choice (and saves it if it changed).
  function pickStation(text) {
    const s = findStation(text);
    if (!s) return false;
    if (s.name !== data.station) {
      data.station = s.name;
      data.platform = "";          // a new station starts on "All platforms"
      commit();
      renderPlatforms();
    }
    return true;
  }
  function pickPlatform(text) {
    const s = findStation(data.station);
    const t = text.trim().toLowerCase().replace(/^platform\s*/, "");   // "Platform 4" or just "4"
    const p = t === ALL.toLowerCase() || t === "all" ? "" : t;
    if (!s || !t || (p && s.platforms.indexOf(p) === -1)) return false;
    if (p !== data.platform) { data.platform = p; commit(); }
    return true;
  }

  // Focus empties the box so the whole list shows (a filled box only suggests itself);
  // the current choice stays visible as the placeholder. Errors show on leaving, never mid-typing.
  function searchable(input, label, pick, noun) {
    input.value = label();
    input.addEventListener("focus", function () {
      input.placeholder = label() || "Type to search…";
      input.value = "";
    });
    input.addEventListener("input", function () {
      setError(input, "");
      pick(input.value);
    });
    input.addEventListener("blur", function () {
      if (!input.value.trim() || pick(input.value)) { input.value = label(); setError(input, ""); }
      else setError(input, "Pick a " + noun + " from the list.");
    });
  }

  function renderPlatforms() {
    const s = findStation(data.station);
    fillList("platformList", s ? [ALL].concat(s.platforms.map(function (p) { return "Platform " + p; })) : []);
    platformEl.disabled = !s;
    platformEl.placeholder = s ? "" : "Pick a station first";
    platformEl.value = s ? platformLabel() : "";
    setError(platformEl, "");
  }

  searchable(stationEl, function () { return data.station; }, pickStation, "station");
  searchable(platformEl, platformLabel, pickPlatform, "platform");

  /* --- live data switch + the real station list from data/feed.py (sample list without it) --- */
  const liveEl = document.getElementById("live");
  const liveStatus = document.getElementById("liveStatus");
  liveEl.checked = data.live;
  liveEl.addEventListener("change", function () { data.live = liveEl.checked; commit(); });

  function useStations(list, status) {
    stations = list;
    liveStatus.textContent = status;
    fillList("stationList", stations.map(function (s) { return s.name; }));
    renderPlatforms();
  }
  useStations(stations, "Checking for data\\feed.py…");
  fetch("/api/stations")
    .then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
    .then(function (list) { useStations(list, "Connected to feed.py (" + list.length + " stations)."); })
    .catch(function () { useStations(BOARD_FEED_STATIONS, "Needs data\\feed.py running; sample stations shown."); });

  /* --- text fields + following-services table for the chosen screen --- */
  const fieldsWrap = document.getElementById("fields");
  const rowsWrap = document.getElementById("rows");

  function renderForm() {
    const s = data.screen;
    const fields = BOARD_FIELDS.filter(function (f) { return f.screen === s; });
    const rowFields = fields.filter(function (f) { return f.row; });

    document.getElementById("iconsSection").hidden = s !== "classic";
    document.getElementById("linesSection").hidden = s !== "trackwork";
    document.getElementById("stationsSection").hidden = !boardStationsKey(s);
    document.getElementById("rowsSection").hidden = rowFields.length === 0;
    document.getElementById("noticeHint").hidden = s !== "metro" && s !== "trackwork";
    stationsEl.value = data[stationsKey()].join("\n");

    // Label + input per field
    fieldsWrap.textContent = "";
    fields.filter(function (f) { return !f.row; }).forEach(function (f) {
      const label = document.createElement("label");
      label.htmlFor = "f-" + f.key;
      label.textContent = f.label;
      if (f.multiline) label.className = "top";
      fieldsWrap.append(label, fieldInput(f));
    });

    // Following services: a header line, then one line of five inputs per row
    rowsWrap.textContent = "";
    if (!rowFields.length) return;
    rowsWrap.appendChild(document.createElement("span"));
    BOARD_ROW_PARTS.forEach(function (p) {
      const head = document.createElement("span");
      head.className = "head";
      head.textContent = p.label;
      rowsWrap.appendChild(head);
    });
    rowFields.forEach(function (f) {
      if (f.part === BOARD_ROW_PARTS[0].part) {
        const num = document.createElement("span");
        num.className = "num";
        num.textContent = f.row;
        rowsWrap.appendChild(num);
      }
      const input = fieldInput(f);
      input.setAttribute("aria-label", f.label);   // the column header is the visible label
      rowsWrap.appendChild(input);
    });
  }

  /* --- screen picker, grouped like BOARD_SCREENS ------------- */
  const screenEl = document.getElementById("screen");
  const groups = {};
  BOARD_SCREENS.forEach(function (s) {
    if (!groups[s.group]) {
      groups[s.group] = document.createElement("optgroup");
      groups[s.group].label = s.group;
      screenEl.appendChild(groups[s.group]);
    }
    groups[s.group].appendChild(new Option(s.label, s.key, false, s.key === data.screen));
  });
  screenEl.addEventListener("change", function () {
    data.screen = screenEl.value;
    renderForm();
    commit();
  });
  renderForm();

  /* --- reset everything back to defaults -------------------- */
  document.getElementById("reset").addEventListener("click", function () {
    if (!confirm("Reset every screen's text, stations and lines to the defaults?")) return;
    localStorage.removeItem(BOARD_STORAGE_KEY);
    location.reload();
  });
})();
