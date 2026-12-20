"""Live data for the board, from Transport for NSW Open Data.

Serves the board and admin pages at http://127.0.0.1:PORT, plus two JSON endpoints:
  /api/stations                          every station and its platforms (admin dropdowns)
  /api/board?station=Central&platform=   next train, 2 following, stopping pattern, trackwork,
                                         keyed by the board's own field names (see board-data.js)
Feeds used:
  timetable  /v1/gtfs/schedule/sydneytrains          ZIP, checked hourly, downloaded again only when it changes
  live       /v2/gtfs/realtime/sydneytrains          delays, cancellations, skipped stops, replaced and added trains (every 30 s)
  trackwork  /v2/gtfs/alerts/sydneytrains?format=json  (every 5 min)

Run:  data\\.venv\\Scripts\\python data\\feed.py      (API key in data/.env, see .env.example)
Test: data\\.venv\\Scripts\\python data\\test_feed.py
"""
import collections
import csv
import datetime
import io
import itertools
import json
import os
import shutil
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import gtfs_tfnsw_pb2 as pb   # generated from TfNSW's gtfs_tfnsw.proto (GTFS-realtime + their extensions)

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)                      # the board's folder
ZIP = os.path.join(HERE, "cache", "sydneytrains.zip")
API = "https://api.transport.nsw.gov.au"
SCHEDULE = "/v1/gtfs/schedule/sydneytrains"
REALTIME = "/v2/gtfs/realtime/sydneytrains"
ALERTS = "/v2/gtfs/alerts/sydneytrains?format=json"
SERVE = {".html", ".css", ".js", ".svg", ".otf", ".ttf", ".woff", ".woff2", ".png"}  # never .env/.txt/.py
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def read_env():
    env = {}
    try:
        with open(os.path.join(HERE, ".env"), encoding="utf-8-sig") as f:
            for line in f:
                k, sep, v = line.strip().partition("=")
                if sep and not k.startswith("#"):
                    env[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return env


ENV = read_env()
KEY = ENV.get("TFNSW_API_KEY", "")
PORT = int(ENV.get("PORT", "8080"))


def fetch(path, method="GET"):
    if not KEY:
        raise RuntimeError("No API key: copy data/.env.example to data/.env and fill in TFNSW_API_KEY")
    req = urllib.request.Request(API + path, method=method, headers={"Authorization": "apikey " + KEY})
    return urllib.request.urlopen(req, timeout=60)


# ---------- small pure helpers (tested in test_feed.py) ----------

def gtfs_secs(t):
    """GTFS "HH:MM:SS" → seconds; hours go past 24 for trains after midnight."""
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def split_headsign(h):
    """"City Circle via Museum" → ("City Circle", "via Museum"), as the board shows them."""
    title, sep, via = h.partition(" via ")
    return title, ("via " + via if sep else "")


def departs_text(secs):
    mins = int(secs // 60)                    # rounded down, like the station signs
    if mins < 1:
        return "Now"                          # under a minute, or at the platform and not left yet
    if mins < 60:
        return f"{mins} min"
    return f"{mins // 60} hr {mins % 60}m"


def stops_between(patterns):
    """For each station pair (a, b) on a line: every station some train stops at between them.
    Uses the nearest a before b, so a City Circle lap doesn't count as stops in between."""
    between = {}
    for p in patterns:
        for j, b in enumerate(p):
            seen = set()
            for i in range(j - 1, -1, -1):
                if p[i] == b:
                    break                      # further back is the previous lap
                if p[i] not in seen:
                    seen.add(p[i])
                    between.setdefault((p[i], b), set()).update(p[i + 1:j])
    return between


def is_all_stops(stations, between):
    """Limited Stops = between two of its stops, it passes a station other trains on the line stop at,
    and doesn't stop there later either (the City Circle can be run either way round)."""
    served = set(stations)
    return all(between.get((a, b), set()) <= served for a, b in zip(stations, stations[1:]))


def servable(path):
    """Only the board's own files; never data/ (the API key lives there), dotfiles or other types."""
    parts = urllib.parse.unquote(path).split("/")
    return ("\\" not in path and len(parts) > 1 and parts[1] != "data"
            and not any(p in ("", ".", "..") or p.startswith(".") for p in parts[1:])
            and os.path.splitext(parts[-1])[1].lower() in SERVE)


def day_start(d):
    # GTFS times count from noon minus 12 h, which stays right on daylight-saving days.
    # shortcut: uses this computer's time zone, so its clock must be set to Sydney time.
    return time.mktime((d.year, d.month, d.day, 12, 0, 0, 0, 0, -1)) - 43200


# ---------- the board ----------

def guess_line(stations, between):
    """The line (e.g. "T8") whose trains run between the most of these stations, next to each other; "" if none."""
    pairs = list(zip(stations, stations[1:]))
    score = {short: sum(p in b for p in pairs) for short, b in between.items()}
    best = max(score, key=score.get, default="")
    return best if score.get(best) else ""


def build_overlay(deps, between, updates, now, platform, stop_info):
    """Departures + live updates → the board's fields for the next train and the 2 after it.
    deps: from Timetable.departures; updates: from parse_trip_updates; platform: "" = all."""
    trains = []
    for d in deps:
        stops, at = d["stops"], d["at"]
        if stops[at][1] < now - 7200:          # long gone even with a big delay
            continue
        u = updates.get(d["trip"], {"canceled": False, "stops": []})
        if u["canceled"]:
            continue
        when, plat_stop, delay, skipped, pos = None, stops[at][0], 0, set(), 0
        for k, (sid, t, dl, skip) in enumerate(u["stops"]):   # in trip order: each update to its own visit
            st = stop_info.get(sid, (None,))[0]
            visits = [i for i in range(pos, len(stops)) if stop_info[stops[i][0]][0] == st]
            if not visits:
                continue
            i = visits[0]
            if sum(stop_info.get(x[0], (None,))[0] == st for x in u["stops"][k:]) < len(visits):
                # The feed left out a visit already passed: the one on this update's platform is meant.
                i = next((i for i in visits if stops[i][0] == sid), i)
            pos = i + 1
            if skip:
                skipped.add(i)
            elif i == at:                      # a different stop_id here = platform change
                plat_stop, when = sid, t or stops[at][1] + dl
            elif i < at:
                delay = dl                     # a delay at an earlier stop carries on to this one
        if at in skipped:
            continue                           # not stopping here today
        when = stops[at][1] + delay if when is None else when
        plat = stop_info[plat_stop][2]
        if when + d.get("dwell", 0) < now or (platform and plat != platform):
            continue
        here = stop_info[stops[at][0]][0]
        rest = [stop_info[sid] for i, (sid, _) in enumerate(stops) if i > at and i not in skipped]
        chip = "All Stops" if is_all_stops([here] + [s[0] for s in rest], between.get(d["short"], {})) else "Limited Stops"
        trains.append((when, d, plat, [s[1] for s in rest], chip))
    trains.sort(key=lambda t: t[0])
    sources = [t[1].get("source", "") for t in trains[:3]]

    if not trains:
        return {}
    when, d, plat, names, chip = trains[0]
    title, via = split_headsign(d["headsign"])
    o = {"lineName": title, "viaMain": via, "platNum": plat, "departsTime": departs_text(when - now),
         "chipLimited": chip, "logo": f"icons/{d['short']}.svg",
         "stations": [n + (" *" if "Airport" in n else "") for n in names],   # "*" = plane icon
         "sources": sources}                   # not a board field: "timetable" / "replaced" / "added…", to check odd trains
    if d["cars"]:
        o["chipCars"] = f"{d['cars']} cars"
    for n in (1, 2):
        if n < len(trains):
            when, d, plat, _, chip = trains[n]
            line, via = split_headsign(d["headsign"])
            row = (line, via, chip, plat, departs_text(when - now))
        else:
            row = ("", "", "", "", "")
        o.update(zip((f"f{n}Line", f"f{n}Via", f"f{n}Chip", f"f{n}Plat", f"f{n}Dep"), row))
    return o


def parse_trip_updates(raw):
    """GTFS-realtime bytes → {trip_id: {"canceled": bool, "stops": [(stop_id, time, delay, skipped)]}}."""
    m = pb.FeedMessage()
    m.ParseFromString(raw)
    skipped = pb.TripUpdate.StopTimeUpdate.SKIPPED
    out = {}
    for e in m.entity:
        if e.HasField("trip_update"):
            tu = e.trip_update
            out[tu.trip.trip_id] = {
                "canceled": tu.trip.schedule_relationship == pb.TripDescriptor.CANCELED,
                "replacement": tu.trip.schedule_relationship == pb.TripDescriptor.REPLACEMENT,
                "stops": [(u.stop_id, u.arrival.time or u.departure.time,     # arrivals, like the timetable's times
                           u.arrival.delay if u.HasField("arrival") else u.departure.delay,
                           u.schedule_relationship == skipped) for u in tu.stop_time_update]}
    return out


def _text(alert, field):
    for t in alert.get(field, {}).get("translation", []):
        if t.get("language", "en") == "en":
            return t.get("text", "").strip()
    return ""


def _date_range(starts):
    a, b = time.localtime(starts[0]), time.localtime(starts[-1])
    day = lambda t: time.strftime("%a ", t) + str(t.tm_mday)
    if (a.tm_year, a.tm_yday) == (b.tm_year, b.tm_yday):
        return day(a) + time.strftime(" %b", a)
    return day(a) + (time.strftime(" %b", a) if a.tm_mon != b.tm_mon else "") + " – " + day(b) + time.strftime(" %b", b)


def select_trackwork(alerts, lines, now):
    """The trackwork on this station's lines that is on now, else the next one; None if there is none.
    alerts: the feed's "entity" list; lines: {route_id: line name} for routes serving the station."""
    best = None
    for e in alerts:
        a = e.get("alert", {})
        # Trackwork always has an end; open-ended MAINTENANCE alerts are notices (e.g. New Year's Eve).
        if a.get("cause") != "MAINTENANCE" or not all(p.get("end") for p in a.get("activePeriod", [{}])):
            continue
        names = sorted({lines[i["routeId"]] for i in a.get("informedEntity", []) if i.get("routeId") in lines})
        periods = sorted((int(p.get("start") or 0), int(p["end"])) for p in a.get("activePeriod", []))
        upcoming = [p for p in periods if p[1] > now]
        if names and upcoming and (best is None or max(upcoming[0][0], now) < best[0]):
            best = (max(upcoming[0][0], now), a, names, periods)
    if not best:
        return None
    _, a, names, periods = best
    desc = _text(a, "descriptionText")
    rest = desc.split("\n", 1)[1] if "\n" in desc else desc   # shortcut: TfNSW puts the dates on line 1
    body = "\n\n".join(line.strip() for line in rest.splitlines() if line.strip())
    return {"twTitle": "Trackwork", "twDate": _date_range([p[0] for p in periods]),
            "twBody": f"**{_text(a, 'headerText')}**\n\n{body}", "twLineNames": names}


# ---------- timetable ----------

class Timetable:
    """The parts of the timetable ZIP kept in memory; stop_times.txt (155 MB) is streamed per station."""

    def __init__(self, path):
        self.path = path
        with zipfile.ZipFile(path) as z:
            rows = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), encoding="utf-8-sig"))
            stops = list(rows("stops.txt"))
            names = {s["stop_id"]: s["stop_name"].removesuffix(" Station") for s in stops if s["location_type"] == "1"}
            self.stop_info = {}   # platform stop_id → (station stop_id, station name, platform number)
            self.stations = {}    # station name → {platform number: stop_id}
            for s in stops:
                if s["parent_station"] in names and " Platform " in s["stop_name"]:
                    plat = s["stop_name"].rsplit(" Platform ", 1)[1]
                    self.stop_info[s["stop_id"]] = (s["parent_station"], names[s["parent_station"]], plat)
                    self.stations.setdefault(names[s["parent_station"]], {})[plat] = s["stop_id"]
            self.routes = {r["route_id"]: r for r in rows("routes.txt")}
            cars = collections.Counter(r["parent_id"] for r in rows("vehicle_couplings.txt"))
            self.trips = {t["trip_id"]: (t["route_id"], t["service_id"], t["trip_headsign"],
                                         cars.get(t["vehicle_category_id"], 0), t["block_id"]) for t in rows("trips.txt")}
            self.blocks = collections.defaultdict(list)   # block_id → its trips: one train's day of work
            for trip_id, trip in self.trips.items():
                if trip[4]:
                    self.blocks[trip[4]].append(trip_id)
            self.calendar = {c["service_id"]: c for c in rows("calendar.txt")}

    def runs(self, service_id, d):
        c = self.calendar.get(service_id)
        return bool(c) and c["start_date"] <= d.strftime("%Y%m%d") <= c["end_date"] and c[DAYS[d.weekday()]] == "1"

    def departures(self, station, days):
        """Every passenger train you can board at `station` on these service days.
        Returns (deps, between per line for All/Limited Stops, {route_id: line name})."""
        mine = set(self.stations[station].values())
        starts = {d: day_start(d) for d in days}
        deps, patterns, lines, wanted = [], collections.defaultdict(set), {}, set()
        for trip_id, rows in self._stop_times():
            trip = self.trips.get(trip_id)
            if not trip or not any(r[self.col["stop_id"]] in mine for r in rows):
                continue
            route_id, service, headsign, cars, block = trip
            route = self.routes[route_id]
            active = [d for d in days if self.runs(service, d)]
            if not active or not route["route_short_name"]:       # no short name = empty / out of service
                continue
            kept = self._kept(rows)
            patterns[route["route_short_name"]].add(tuple(self.stop_info[s][0] for s, *_ in kept))
            at = next((i for i, (s, _, pickup, *_) in enumerate(kept[:-1]) if s in mine and pickup != "1"), None)
            if at is None:                                         # ends here, or no pick-up
                continue
            lines[route_id] = route["route_desc"]
            wanted.update(t for t in self.blocks.get(block, []) if t != trip_id)
            _, arrive, _, leave, shown = kept[at]
            for d in active:
                deps.append({"trip": trip_id, "short": route["route_short_name"], "route": route_id,
                             "headsign": shown or headsign,   # the text the station's own sign shows
                             "cars": cars, "at": at, "block": block, "day": d, "source": "timetable",
                             "dwell": gtfs_secs(leave) - gtfs_secs(arrive),
                             "stops": [(s, starts[d] + gtfs_secs(t)) for s, t, *_ in kept]})
        self._carry_on(deps, wanted)
        return deps, {k: stops_between(v) for k, v in patterns.items()}, lines

    def with_live(self, deps, between, updates, station):
        """deps, with replaced and added trains taken from the live feed: their own stops, times and platforms.
        The feed names no line for these, so it comes from the timetable trip, or is guessed from the stations."""
        mine = set(self.stations[station].values())
        shown = {d["trip"]: d["headsign"] for d in deps}   # this station's destination text, from the timetable
        replaced, live = set(), []
        for trip_id, u in updates.items():
            stops = [(s, t) for s, t, _, skip in u["stops"] if t and not skip and s in self.stop_info]
            if u["canceled"] or not stops or not (u["replacement"] or trip_id not in self.trips):
                continue                       # added trains with only a delay: no times to place them
            replaced.add(trip_id)
            at = next((i for i, (s, _) in enumerate(stops[:-1]) if s in mine), None)
            if at is None:
                continue
            route_id, _, headsign, cars, _ = self.trips.get(trip_id, ("", "", "", 0, ""))
            headsign = shown.get(trip_id, headsign)
            names = [self.stop_info[s][1] for s, _ in stops]
            short = self.routes.get(route_id, {}).get("route_short_name")
            source = "replaced" if trip_id in self.trips else "added"
            if not short:
                short, source = guess_line([self.stop_info[s][0] for s, _ in stops], between), source + ", line guessed"
            if split_headsign(headsign)[0] not in names[at + 1:]:
                headsign = names[-1]           # ends somewhere else now (or "Empty Train", or unknown)
            # shortcut: no dwell for live-built trains, so they go at arrival; read departure times if that shows.
            live.append({"trip": trip_id, "short": short, "headsign": headsign, "cars": cars, "at": at,
                         "stops": stops, "source": source})
        return [d for d in deps if d["trip"] not in replaced] + live

    def _stop_times(self):
        """(trip_id, rows) for every trip, streamed: the file is 155 MB, and its rows come grouped by trip."""
        with zipfile.ZipFile(self.path) as z:
            reader = csv.reader(io.TextIOWrapper(z.open("stop_times.txt"), encoding="utf-8-sig"))
            self.col = {name: i for i, name in enumerate(next(reader))}
            for trip_id, group in itertools.groupby(reader, key=lambda r: r[self.col["trip_id"]]):
                yield trip_id, list(group)

    def _kept(self, rows):
        """[(stop_id, arrives "HH:MM:SS", pickup_type, leaves, stop_headsign)] in order,
        without stops the train passes (pick-up 1 & drop-off 1)."""
        c = self.col
        S, A, D, P, O = c["stop_id"], c["arrival_time"], c["departure_time"], c["pickup_type"], c["drop_off_type"]
        rows = sorted((r for r in rows if r[S] in self.stop_info and (r[D] or r[A]) and not (r[P] == "1" and r[O] == "1")),
                      key=lambda r: int(r[c["stop_sequence"]]))
        H = c["stop_headsign"]
        return [(r[S], r[A] or r[D], r[P], r[D] or r[A], r[H]) for r in rows]

    def _carry_on(self, deps, wanted):
        """A trip that ends short of its headsign (e.g. at Central) carries on onto the same train's next trip,
        up to that destination, so a "Gordon" train shows its stops to Gordon. One more pass over stop_times."""
        if not wanted:
            return
        follow = {t: self._kept(rows) for t, rows in self._stop_times() if t in wanted}
        for d in deps:
            dest = split_headsign(d["headsign"])[0]
            end_station, end_time = self.stop_info[d["stops"][-1][0]][:2], d["stops"][-1][1]
            if end_station[1] == dest:
                continue                       # already there
            start, best = day_start(d["day"]), None
            for t in self.blocks.get(d["block"], []):
                kept = follow.get(t)
                if not kept or not self.runs(self.trips[t][1], d["day"]):
                    continue
                names = [self.stop_info[s][1] for s, *_ in kept]
                first = start + gtfs_secs(kept[0][1])
                if (self.stop_info[kept[0][0]][0] == end_station[0] and dest in names and first >= end_time
                        and (best is None or first < best[0])):
                    best = (first, kept[:names.index(dest) + 1])   # up to the destination, not its next run
            if best:
                d["stops"] = d["stops"][:-1] + [(s, start + gtfs_secs(t)) for s, t, *_ in best[1]]


def download_if_changed():
    """Fetch the timetable ZIP when TfNSW's copy changed (HEAD Last-Modified). True if a new one was saved."""
    stamp = ZIP + ".last-modified"
    new = fetch(SCHEDULE, "HEAD").headers.get("Last-Modified", "")
    old = open(stamp, encoding="utf-8").read() if os.path.exists(stamp) else ""
    if os.path.exists(ZIP) and new and new == old:
        return False
    os.makedirs(os.path.dirname(ZIP), exist_ok=True)
    with fetch(SCHEDULE) as r, open(ZIP + ".part", "wb") as f:
        shutil.copyfileobj(r, f)
    os.replace(ZIP + ".part", ZIP)        # never leave a half-downloaded ZIP in place
    with open(stamp, "w", encoding="utf-8") as f:
        f.write(new)
    return True


class Feed:
    """Caches, so the sign stays well inside the API's daily limit. One lock: requests take turns,
    which also keeps the ZIP from being replaced while it is being read."""

    def __init__(self):
        self.lock = threading.Lock()
        self.tt, self.checked = None, 0
        self.station_key, self.station_data = None, None
        self.updates, self.updates_at = {}, 0
        self.alerts, self.alerts_at = [], 0

    def timetable(self):
        if self.tt is None or time.time() - self.checked > 3600:
            self.checked = time.time()
            try:
                changed = download_if_changed()
            except OSError:
                if not os.path.exists(ZIP):
                    raise
                changed = False                # offline: keep using the copy we have
            if changed or self.tt is None:
                self.tt, self.station_key = Timetable(ZIP), None
        return self.tt

    def stations(self):
        with self.lock:
            tt = self.timetable()
            return [{"name": n, "platforms": sorted(p, key=lambda x: (len(x), x))} for n, p in sorted(tt.stations.items())]

    def board(self, station, platform):
        with self.lock:
            tt = self.timetable()
            if station not in tt.stations:
                raise LookupError(f"Unknown station: {station!r}")
            today = datetime.date.today()
            key = (station, today, id(tt))
            if self.station_key != key:        # yesterday/tomorrow too: trains run past midnight
                days = [today + datetime.timedelta(days=n) for n in (-1, 0, 1)]
                self.station_key, self.station_data = key, tt.departures(station, days)
            deps, between, lines = self.station_data
            now = time.time()
            if now - self.updates_at > 30:
                try:
                    self.updates, self.updates_at = parse_trip_updates(fetch(REALTIME).read()), now
                except OSError:
                    if now - self.updates_at > 120:
                        self.updates = {}      # too old to trust: fall back to the timetable
            if now - self.alerts_at > 300:
                try:
                    self.alerts, self.alerts_at = json.loads(fetch(ALERTS).read()).get("entity", []), now
                except (OSError, ValueError):
                    pass
            deps = tt.with_live(deps, between, self.updates, station)
            overlay = build_overlay(deps, between, self.updates, now, platform, tt.stop_info)
            overlay.update(select_trackwork(self.alerts, lines, now) or {})
            return overlay


FEED = Feed()


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"     # on Windows it lets a second copy share the port, silently unused


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SITE, **kwargs)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/api/stations":
            return self.send_json(FEED.stations)
        if url.path == "/api/board":
            q = urllib.parse.parse_qs(url.query)
            return self.send_json(lambda: {"overlay": FEED.board(q.get("station", [""])[0], q.get("platform", [""])[0])})
        if url.path == "/":
            self.send_response(302)
            self.send_header("Location", "/index.html")
            return self.end_headers()
        if not servable(url.path):
            return self.send_error(404)
        super().do_GET()

    def do_HEAD(self):
        if not servable(urllib.parse.urlsplit(self.path).path):
            return self.send_error(404)
        super().do_HEAD()

    def send_json(self, make):
        try:
            body, status = make(), 200
        except LookupError as e:
            body, status = {"error": str(e)}, 404
        except Exception as e:                 # TfNSW down, bad key, …: the board keeps its own text
            body, status = {"error": f"{type(e).__name__}: {e}"}, 502
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def warm_up():
    try:
        FEED.stations()
        print("Timetable ready.")
    except Exception as e:
        print(f"Timetable not loaded yet: {type(e).__name__}: {e}")


if __name__ == "__main__":
    try:
        server = Server(("127.0.0.1", PORT), Handler)   # this computer only, never the network
    except OSError:
        raise SystemExit(f"Port {PORT} is already in use: is feed.py already running? Stop it first.")
    print(f"Board: http://127.0.0.1:{PORT}/index.html\nAdmin: http://127.0.0.1:{PORT}/admin.html")
    threading.Thread(target=warm_up, daemon=True).start()
    server.serve_forever()
