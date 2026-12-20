/* ===========================================================
   Next Service board behaviour:
     1. fill every editable text field + the station list from
        saved data (see board-data.js / admin.html),
     2. scroll the station list upward in an endless loop,
     3. keep the header clock on local time,
     4. live-update when the admin page saves a change.
   =========================================================== */
(function () {
  let track = null; // station track of the screen currently shown (null on notices)

  /* ---------- 1. apply saved text + stations ---------------- */

  // A trailing "*" on a station or the via line means "show a plane icon".
  const PLANE_MARK = /\s*\*\s*$/;
  function makePlane(cls) {
    const img = document.createElement("img");
    img.className = cls;
    img.src = "icons/airport.svg";
    img.alt = "Airport";
    return img;
  }

  // Build the two identical station sets the marquee needs.
  function renderStations(stations) {
    if (!track) return;
    track.replaceChildren();
    for (let copy = 0; copy < 2; copy++) {
      const ul = document.createElement("ul");
      ul.className = "stations__set";
      if (copy === 1) ul.setAttribute("aria-hidden", "true"); // duplicate
      stations.forEach(function (raw) {
        const li = document.createElement("li");
        li.textContent = raw.replace(PLANE_MARK, "");
        if (PLANE_MARK.test(raw)) li.appendChild(makePlane("station-plane"));
        ul.appendChild(li);
      });
      track.appendChild(ul);
    }
  }

  // Set an element's text; if it opts in with data-plane, a trailing "*"
  // appends a plane icon instead of printing the asterisk.
  function setFieldText(el, value) {
    if (el.hasAttribute("data-markup")) return renderMarkup(el, value);
    if (el.hasAttribute("data-plane")) {
      el.textContent = value.replace(PLANE_MARK, "");
      if (PLANE_MARK.test(value)) el.appendChild(makePlane("via-plane"));
      return;
    }
    el.textContent = value;
  }

  // "**bold**" → <strong>. Built with text nodes, never innerHTML, so typed text can't inject markup.
  function appendInline(parent, line) {
    line.split("**").forEach(function (part, i) {
      if (!part) return;
      if (i % 2) {
        const b = document.createElement("strong");
        b.textContent = part;
        parent.appendChild(b);
      } else {
        parent.appendChild(document.createTextNode(part));
      }
    });
  }

  // Notice message: paragraphs / bullets from parseNotice() (board-data.js).
  function renderMarkup(el, text) {
    el.textContent = "";
    parseNotice(text).forEach(function (block) {
      const p = document.createElement("p");
      if (block.bullet) p.className = "bullet";
      block.lines.forEach(function (line, i) {
        if (i) p.appendChild(document.createElement("br"));
        appendInline(p, line);
      });
      el.appendChild(p);
    });
  }

  // Trackwork line headers: one Figma picture per chosen line, in BOARD_LINES order.
  function renderLines(el, keys) {
    el.textContent = "";
    BOARD_LINES.forEach(function (line) {
      if (keys.indexOf(line.key) === -1) return;
      const img = document.createElement("img");
      img.className = "tw-line" + (line.badge ? " tw-line--badge" : "");
      img.src = "icons/lines/" + line.key + ".svg";
      img.alt = line.label;
      el.appendChild(img);
    });
  }

  // Following-service rows: <tr data-row="icF1"> gets the same three cells on every board —
  // service (line, then via + chip under it), platform, departs — wired to the fields
  // icF1Line, icF1Via, icF1Chip, icF1Plat, icF1Dep (board-data.js).
  function buildRows() {
    document.querySelectorAll("[data-row]").forEach(function (row) {
      const prefix = row.getAttribute("data-row");
      function field(tag, part) {
        const el = document.createElement(tag);
        el.className = "row__" + part.toLowerCase();
        el.setAttribute("data-field", prefix + part);
        return el;
      }
      function td(...children) {
        const cell = document.createElement("td");
        cell.append(...children);
        return cell;
      }
      const pattern = document.createElement("div");
      pattern.className = "row__pattern";
      pattern.append(field("span", "Via"), field("span", "Chip"));
      row.append(td(field("div", "Line"), pattern), td(field("div", "Plat")), td(field("div", "Dep")));
    });
  }

  function applyBoardData() {
    const data = loadBoardData();
    if (data.live && window.boardLive) Object.assign(data, window.boardLive); // live.js (data/feed.py)

    // Show only the chosen screen; the marquee follows that screen's station track.
    let shown = null;
    document.querySelectorAll("[data-screen]").forEach(function (b) {
      b.hidden = b.getAttribute("data-screen") !== data.screen;
      if (!b.hidden) shown = b;
    });
    const newTrack = shown && shown.querySelector(".stations__track");
    if (newTrack !== track) offset = 0;
    track = newTrack;

    document.querySelectorAll("[data-field]").forEach(function (el) {
      const key = el.getAttribute("data-field");
      if (key in data) setFieldText(el, data[key]);
    });
    const linesEl = document.querySelector("[data-lines]");
    if (linesEl) renderLines(linesEl, data.twLines);
    const logoEl = document.querySelector("[data-logo]");
    if (logoEl && data.logo) {
      logoEl.src = data.logo;
      logoEl.alt = BOARD_ICONS.find(function (i) { return i.file === data.logo; }).label; // loadBoardData only allows listed icons
    }
    const stationsKey = boardStationsKey(data.screen);
    if (stationsKey) renderStations(data[stationsKey]);
    recomputeLoop(); // station count may have changed
  }

  /* ---------- 2. station marquee ---------------------------- */

  const SPEED = 50; // scroll speed in pixels per second (lower = slower)
  let loopDistance = 0;
  let offset = 0;
  let last = null;

  // One loop = the height of a single set + the gap that follows it.
  function recomputeLoop() {
    const firstSet = track && track.querySelector(".stations__set");
    if (!track || !firstSet) {
      loopDistance = 0;
      return;
    }
    const gap = parseFloat(getComputedStyle(track).rowGap) || 0;
    loopDistance = firstSet.offsetHeight + gap;
    if (offset <= -loopDistance) offset = 0; // keep us inside the new range
  }

  function frame(now) {
    const dt = last === null ? 0 : (now - last) / 1000;
    last = now;

    if (track && loopDistance > 0) {
      offset -= SPEED * dt;
      if (offset <= -loopDistance) offset += loopDistance; // seamless wrap
      track.style.transform = "translateY(" + offset + "px)";
    }
    requestAnimationFrame(frame);
  }

  /* ---------- 3. header clock (local time) ------------------ */

  function initClock() {
    const clocks = document.querySelectorAll(".header__clock");
    if (!clocks.length) return;
    const pad = (n) => String(n).padStart(2, "0");
    function tick() {
      const now = new Date();
      const text =
        pad(now.getHours()) + ":" + pad(now.getMinutes()) + ":" + pad(now.getSeconds());
      // data-short: hours and minutes only (Metro board)
      clocks.forEach(function (c) {
        c.textContent = c.hasAttribute("data-short") ? text.slice(0, 5) : text;
        c.dateTime = text;
      });
    }
    tick();
    setInterval(tick, 1000);
  }

  /* ---------- boot ------------------------------------------ */

  buildRows();
  applyBoardData();
  initClock();
  requestAnimationFrame(frame);

  // The list was measured before Bio Sans finished loading; measure again once it has.
  document.fonts.ready.then(recomputeLoop);

  // The admin page (another tab) saved a change → refresh the board.
  window.addEventListener("storage", function (e) {
    if (!e || e.key === null || e.key === BOARD_STORAGE_KEY) applyBoardData();
  });

  // Let the admin preview (which embeds this page in an iframe) refresh us
  // instantly on every keystroke, without relying on the storage event.
  window.refreshBoard = applyBoardData;
})();
