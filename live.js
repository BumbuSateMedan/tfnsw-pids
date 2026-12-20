/* ===========================================================
   Live data from data/feed.py. When the admin's "Live data" switch is on,
   fetch the chosen station's departures + trackwork every 10 s and hand them
   to app.js as window.boardLive, which it lays over the saved text.
   Typed admin text is never overwritten: switch off (or feed.py stopped) = it shows again.
   =========================================================== */
(function () {
  const EVERY = 10 * 1000;
  const STALE = 2 * 60 * 1000;   // after this without an answer, old times would mislead
  let gotAt = 0;
  let asked = "";

  async function poll() {
    const d = loadBoardData();
    asked = [d.live, d.station, d.platform].join("|");
    if (!d.live || !d.station) {
      window.boardLive = null;
    } else {
      try {
        const r = await fetch("/api/board?" + new URLSearchParams({ station: d.station, platform: d.platform }));
        if (!r.ok) throw new Error("feed.py answered " + r.status);
        const live = (await r.json()).overlay;
        // Only badges the board has; line names → the trackwork line pictures in BOARD_LINES.
        if (live.logo && !BOARD_ICONS.some(function (i) { return i.file === live.logo; })) delete live.logo;
        if (live.twLineNames) {
          live.twLines = BOARD_LINES.filter(function (l) { return live.twLineNames.indexOf(l.label) !== -1; })
            .map(function (l) { return l.key; });
          delete live.twLineNames;
        }
        window.boardLive = live;
        gotAt = Date.now();
      } catch (e) {
        if (Date.now() - gotAt > STALE) window.boardLive = null;
      }
    }
    if (window.refreshBoard) window.refreshBoard();
  }

  poll();
  setInterval(poll, EVERY);
  // Admin changed the switch, station or platform → ask now instead of waiting up to 10 s.
  window.addEventListener("storage", function () {
    const d = loadBoardData();
    if ([d.live, d.station, d.platform].join("|") !== asked) poll();
  });
})();
