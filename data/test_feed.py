"""Self-check for feed.py's logic, on a tiny made-up timetable (no API key needed).
Run:  data\\.venv\\Scripts\\python data\\test_feed.py
"""
import unittest

import feed

# Two stations on one line, plus one in between that only all-stops trains use.
#   A (platforms 1, 2) -> M -> B
STOPS = {
    "A1": ("A", "Alpha", "1"), "A2": ("A", "Alpha", "2"),
    "M1": ("M", "Middle", "1"),
    "B1": ("B", "Domestic Airport", "1"),
}
NOW = 1_000_000


def dep(trip, stops, at=0, short="T1", headsign="Bravo via Middle", cars=8):
    """A departure from stops[at]; stops = [(stop_id, scheduled epoch), ...] for the whole trip."""
    return {"trip": trip, "short": short, "route": short + "_1", "headsign": headsign,
            "cars": cars, "stops": stops, "at": at}


ALL = [("A1", NOW + 120), ("M1", NOW + 300), ("B1", NOW + 600)]     # stops everywhere
EXPRESS = [("A1", NOW + 400), ("B1", NOW + 700)]                    # skips Middle


class Small(unittest.TestCase):
    def test_gtfs_time_can_pass_midnight(self):
        self.assertEqual(feed.gtfs_secs("25:10:30"), 25 * 3600 + 10 * 60 + 30)

    def test_headsign_splits_into_title_and_via(self):
        self.assertEqual(feed.split_headsign("City Circle via Museum"), ("City Circle", "via Museum"))
        self.assertEqual(feed.split_headsign("Penrith"), ("Penrith", ""))

    def test_departs_text_matches_board_style(self):
        self.assertEqual(feed.departs_text(-20), "Now")       # at the platform, not left yet
        self.assertEqual(feed.departs_text(59), "Now")
        self.assertEqual(feed.departs_text(125), "2 min")      # rounded down, like the station signs
        self.assertEqual(feed.departs_text(4380), "1 hr 13m")
        self.assertEqual(feed.departs_text(4390), "1 hr 13m")

    def test_express_is_limited_stops(self):
        gaps = feed.stops_between([["A", "M", "B"], ["A", "B"]])
        self.assertTrue(feed.is_all_stops(["A", "M", "B"], gaps))
        self.assertFalse(feed.is_all_stops(["A", "B"], gaps))

    def test_city_circle_either_way_round_is_not_limited(self):
        # C → (T, W, M loop) → C → R, the other way round, and straight C → R: all stop everywhere.
        gaps = feed.stops_between([["C", "T", "W", "M", "C", "R"], ["C", "M", "W", "T", "C", "R"], ["C", "R"]])
        self.assertTrue(feed.is_all_stops(["C", "M", "W", "T", "C", "R"], gaps))
        self.assertTrue(feed.is_all_stops(["C", "R"], gaps))

    def test_only_board_files_are_served(self):
        for ok in ["/index.html", "/admin.html", "/app.js", "/styles.css", "/icons/T1.svg",
                   "/fonts/BioSans-Regular.otf"]:
            self.assertTrue(feed.servable(ok), ok)
        for bad in ["/data/.env", "/data/feed.py", "/data/page.html", "/apikey.txt", "/.env", "/data/cache/x.zip",
                    "/../secret.html", "/icons/"]:
            self.assertFalse(feed.servable(bad), bad)


class Server(unittest.TestCase):
    def test_a_second_copy_cannot_share_the_port(self):
        first = feed.Server(("127.0.0.1", 0), feed.Handler)
        try:
            with self.assertRaises(OSError):
                feed.Server(("127.0.0.1", first.server_address[1]), feed.Handler)
        finally:
            first.server_close()


class Board(unittest.TestCase):
    gaps = {"T1": feed.stops_between([["A", "M", "B"], ["A", "B"]])}

    def overlay(self, deps, updates=None, platform=""):
        return feed.build_overlay(deps, self.gaps, updates or {}, NOW, platform, STOPS)

    def test_next_train_fills_the_board(self):
        o = self.overlay([dep("x", EXPRESS), dep("a", ALL)])
        self.assertEqual(o["lineName"], "Bravo")
        self.assertEqual(o["viaMain"], "via Middle")
        self.assertEqual(o["platNum"], "1")
        self.assertEqual(o["departsTime"], "2 min")
        self.assertEqual(o["chipCars"], "8 cars")
        self.assertEqual(o["chipLimited"], "All Stops")
        self.assertEqual(o["stations"], ["Middle", "Domestic Airport *"])   # * = plane icon
        self.assertEqual(o["logo"], "icons/T1.svg")
        self.assertEqual((o["f1Dep"], o["f1Chip"]), ("6 min", "Limited Stops"))   # 400 s, rounded down
        self.assertEqual(o["f2Line"], "")          # only one following train: row 2 blank

    def test_delay_moves_the_train_back(self):
        o = self.overlay([dep("a", ALL), dep("x", EXPRESS)],
                         {"a": {"canceled": False, "stops": [("A1", 0, 600, False)]}})
        self.assertEqual(o["departsTime"], "6 min")   # express now first
        self.assertEqual(o["f1Dep"], "12 min")        # 120 s + 600 s delay

    def test_delay_on_an_earlier_stop_carries_on(self):
        stops = [("B1", NOW - 300), ("A1", NOW + 120)]
        o = self.overlay([dep("a", stops, at=1)], {"a": {"canceled": False, "stops": [("B1", 0, 180, False)]}})
        self.assertEqual(o["departsTime"], "5 min")

    def test_cancelled_train_is_dropped(self):
        o = self.overlay([dep("a", ALL), dep("x", EXPRESS)], {"a": {"canceled": True, "stops": []}})
        self.assertEqual(o["departsTime"], "6 min")

    def test_skipped_stop_leaves_the_list_and_makes_it_limited(self):
        o = self.overlay([dep("a", ALL)], {"a": {"canceled": False, "stops": [("M1", 0, 0, True)]}})
        self.assertEqual(o["stations"], ["Domestic Airport *"])
        self.assertEqual(o["chipLimited"], "Limited Stops")

    def test_skipped_at_this_station_means_no_boarding(self):
        o = self.overlay([dep("a", ALL)], {"a": {"canceled": False, "stops": [("A1", 0, 0, True)]}})
        self.assertNotIn("lineName", o)

    def test_platform_filter_and_platform_change(self):
        deps = [dep("a", ALL), dep("x", EXPRESS)]
        self.assertNotIn("lineName", self.overlay(deps, platform="2"))
        moved = {"x": {"canceled": False, "stops": [("A2", 0, 0, False)]}}   # express moved to platform 2
        o = self.overlay(deps, moved, platform="2")
        self.assertEqual((o["platNum"], o["chipLimited"]), ("2", "Limited Stops"))

    # A loop train (like T8 round the City Circle): Alpha platform 1, Middle, Alpha again on platform 2, then on.
    LOOP = [("A1", NOW + 120), ("M1", NOW + 300), ("A2", NOW + 600), ("B1", NOW + 900)]

    def test_station_visited_twice_keeps_each_visits_update(self):
        live = {"a": {"canceled": False, "stops": [("A1", 0, 60, False), ("M1", 0, 60, False), ("A2", 0, 0, False)]}}
        o = self.overlay([dep("a", self.LOOP)], live, platform="1")
        self.assertEqual((o["platNum"], o["departsTime"]), ("1", "3 min"))   # first visit + its own delay
        self.assertEqual(o["stations"], ["Middle", "Alpha", "Domestic Airport *"])

    def test_update_for_only_the_second_visit_leaves_the_first_alone(self):
        live = {"a": {"canceled": False, "stops": [("A2", 0, 0, False)]}}
        o = self.overlay([dep("a", self.LOOP)], live, platform="1")
        self.assertEqual((o["platNum"], o["departsTime"]), ("1", "2 min"))

    def test_platform_change_onto_the_later_visits_platform(self):
        live = {"a": {"canceled": False, "stops": [("A2", 0, 0, False), ("M1", 0, 0, False), ("A2", 0, 0, False)]}}
        o = self.overlay([dep("a", self.LOOP)], live, platform="2")
        self.assertEqual((o["platNum"], o["departsTime"]), ("2", "2 min"))   # the first visit, moved to 2

    def test_skipping_the_second_visit_still_boards_at_the_first(self):
        live = {"a": {"canceled": False, "stops": [("A2", 0, 0, True)]}}
        o = self.overlay([dep("a", self.LOOP)], live)
        self.assertEqual(o["stations"], ["Middle", "Domestic Airport *"])

    def test_train_at_the_platform_shows_now_until_it_leaves(self):
        d = dep("a", [("A1", NOW - 30), ("B1", NOW + 300)])   # times are arrivals; it leaves 60 s after
        d["dwell"] = 60
        self.assertEqual(self.overlay([d])["departsTime"], "Now")

    def test_overlay_says_where_each_train_came_from(self):
        deps = [dep("a", ALL), dep("x", EXPRESS)]
        deps[0]["source"], deps[1]["source"] = "timetable", "added, line guessed"
        self.assertEqual(self.overlay(deps)["sources"], ["timetable", "added, line guessed"])

    def test_departed_train_is_not_shown(self):
        o = self.overlay([dep("gone", [("A1", NOW - 60), ("B1", NOW + 300)]), dep("a", ALL)])
        self.assertEqual(o["departsTime"], "2 min")


def make_zip(path):
    """A tiny timetable: Alpha → Central (trip t1), then the same train goes on Central → Delta (t2)."""
    files = {
        "stops.txt": "stop_id,stop_name,location_type,parent_station\n"
                     "A,Alpha Station,1,\nA1,Alpha Station Platform 1,0,A\n"
                     "C,Central Station,1,\nC1,Central Station Platform 1,0,C\nC2,Central Station Platform 2,0,C\n"
                     "X,Express Station,1,\nX1,Express Station Platform 1,0,X\n"
                     "D,Delta Station,1,\nD1,Delta Station Platform 1,0,D\n",
        "routes.txt": "route_id,route_short_name,route_desc\nR1,T9,T9 Northern Line\nNR,,Non Revenue trips\n",
        "trips.txt": "route_id,service_id,trip_id,trip_headsign,block_id,vehicle_category_id\n"
                     "R1,S,t1,Delta via Central,B1,K4\nR1,S,t2,Delta,B1,K4\nR1,S,t3,Central,B1,K4\n"
                     "NR,S,empty,Empty Train,B2,K4\nR1,S,ends,Alpha,B3,K4\n"
                     "R1,S,home,Central,B4,K4\nR1,S,home2,Delta,B4,K4\n"
                     "R1,S,cc,City Circle,B5,K4\nR1,S,cc2,Delta,B5,K4\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                        "S,1,1,1,1,1,1,1,20000101,20991231\n",
        "vehicle_couplings.txt": "parent_id,child_id,child_sequence\n" + "".join(f"K4,K,{i}\n" for i in range(1, 5)),
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type,stop_headsign\n"
                          "t1,09:59:00,10:00:00,A1,1,0,0,Delta via Express\nt1,10:05:00,10:05:00,X1,2,1,1\n"
                          "t1,10:10:00,10:10:00,C1,3,1,0\n"                                  # terminates
                          "t2,10:15:00,10:15:00,C2,1,0,0\nt2,25:20:00,25:20:00,D1,2,0,0\n"    # after midnight
                          "empty,10:00:00,10:00:00,A1,1,0,0\nempty,10:10:00,10:10:00,C1,2,0,0\n"
                          "t3,25:30:00,25:30:00,D1,1,0,0\nt3,25:40:00,25:40:00,C1,2,0,0\n"    # then back: not shown
                          "ends,09:00:00,09:00:00,C1,1,0,0\nends,09:10:00,09:10:00,A1,2,0,0\n"   # ends at Alpha
                          "home,11:00:00,11:00:00,A1,1,0,0,Central via Express\nhome,11:10:00,11:10:00,C1,2,0,0\n"
                          "home2,11:20:00,11:20:00,C1,1,0,0\nhome2,11:30:00,11:30:00,D1,2,0,0\n"
                          "cc,12:00:00,12:00:00,A1,1,0,0\ncc,12:10:00,12:10:00,C1,2,0,0\n"       # "City Circle"
                          "cc2,12:20:00,12:20:00,C1,1,0,0\ncc2,12:30:00,12:30:00,D1,2,0,0\n",
    }
    # stop_headsign (last column) is blank unless given, as in TfNSW's file
    files["stop_times.txt"] = "".join(l + ("" if l.count(",") == 7 else ",") + "\n" for l in files["stop_times.txt"].splitlines())
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)


class TimetableFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import datetime, os, tempfile
        cls.dir = tempfile.TemporaryDirectory()
        path = os.path.join(cls.dir.name, "t.zip")
        make_zip(path)
        cls.tt = feed.Timetable(path)
        cls.day = datetime.date(2026, 12, 15)
        cls.deps, cls.between, cls.lines = cls.tt.departures("Alpha", [cls.day])

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_stations_and_platforms(self):
        self.assertEqual(self.tt.stations["Central"], {"1": "C1", "2": "C2"})

    def stops_of(self, trip):
        return [s for s, _ in next(d for d in self.deps if d["trip"] == trip)["stops"]]

    def test_only_boardable_passenger_trains(self):
        self.assertEqual(sorted(d["trip"] for d in self.deps), ["cc", "home", "t1"])   # not "empty", not "ends"
        self.assertEqual(self.lines, {"R1": "T9 Northern Line"})

    def test_train_at_its_destination_does_not_carry_on(self):
        self.assertEqual(self.stops_of("home"), ["A1", "C1"])   # "Central via Express" reached; home2 is another run
        self.assertEqual(self.stops_of("cc"), ["A1", "C1"])     # "City Circle" is not a station

    def test_same_train_continues_onto_its_next_trip(self):
        d = next(d for d in self.deps if d["trip"] == "t1")
        self.assertEqual([s for s, _ in d["stops"]], ["A1", "C2", "D1"])    # passes Express; on to Delta
        self.assertEqual(d["cars"], 4)
        start = feed.day_start(self.day)
        self.assertEqual(d["stops"][-1][1], start + 25 * 3600 + 20 * 60)


    def test_destination_is_the_one_shown_at_this_station(self):
        d = next(d for d in self.deps if d["trip"] == "t1")
        self.assertEqual(d["headsign"], "Delta via Express")          # stop_headsign, not the trip's "Delta via Central"
        self.assertEqual(d["source"], "timetable")

    def test_counts_down_to_arrival_and_keeps_the_train_until_it_leaves(self):
        d = next(d for d in self.deps if d["trip"] == "t1")
        self.assertEqual(d["stops"][0][1], feed.day_start(self.day) + 9 * 3600 + 59 * 60)   # arrives 09:59
        self.assertEqual(d["dwell"], 60)                                                    # leaves 10:00

    def live(self, updates):
        deps = self.tt.with_live(self.deps, self.between, updates, "Alpha")
        return {d["trip"]: d for d in deps}

    def test_replaced_train_uses_its_live_stops_times_and_destination(self):
        d = self.live({"home": {"canceled": False, "replacement": True,
                                "stops": [("A1", NOW, 0, False), ("X1", NOW + 300, 0, False), ("D1", NOW + 900, 0, False)]}})["home"]
        self.assertEqual(d["stops"], [("A1", NOW), ("X1", NOW + 300), ("D1", NOW + 900)])
        self.assertEqual((d["short"], d["headsign"], d["cars"], d["at"]), ("T9", "Delta", 4, 0))   # not "Central" any more
        self.assertEqual(d["source"], "replaced")

    def test_replaced_train_keeps_this_stations_destination_text(self):
        d = self.live({"home": {"canceled": False, "replacement": True,
                                "stops": [("A1", NOW, 0, False), ("C1", NOW + 600, 0, False)]}})["home"]
        self.assertEqual(d["headsign"], "Central via Express")

    def test_replaced_train_that_now_stops_here_appears(self):
        deps = self.live({"t2": {"canceled": False, "replacement": True,
                                 "stops": [("A1", NOW, 0, False), ("C2", NOW + 600, 0, False), ("D1", NOW + 900, 0, False)]}})
        self.assertEqual((deps["t2"]["short"], deps["t2"]["headsign"]), ("T9", "Delta"))

    def test_replaced_train_that_no_longer_stops_here_goes(self):
        deps = self.live({"home": {"canceled": False, "replacement": True,
                                   "stops": [("X1", NOW, 0, False), ("C1", NOW + 600, 0, False)]}})
        self.assertNotIn("home", deps)

    def test_added_train_gets_a_guessed_line_and_its_last_stop_as_destination(self):
        deps = self.live({"new": {"canceled": False, "replacement": False,
                                  "stops": [("A1", NOW, 0, False), ("C1", NOW + 600, 0, False)]},
                          "ghost": {"canceled": False, "replacement": False, "stops": [("A1", 0, 60, False)]}})
        self.assertEqual((deps["new"]["short"], deps["new"]["headsign"], deps["new"]["cars"]), ("T9", "Central", 0))
        self.assertEqual(deps["new"]["source"], "added, line guessed")
        self.assertNotIn("ghost", deps)                          # a delay with no times: nothing to place

    def test_feed_marks_replacement_trips(self):
        m = feed.pb.FeedMessage()
        m.header.gtfs_realtime_version = "2.0"
        e = m.entity.add(id="1")
        e.trip_update.trip.trip_id = "r"
        e.trip_update.trip.schedule_relationship = feed.pb.TripDescriptor.REPLACEMENT
        u = e.trip_update.stop_time_update.add(stop_id="A1")
        u.departure.time = NOW
        self.assertEqual(feed.parse_trip_updates(m.SerializeToString())["r"],
                         {"canceled": False, "replacement": True, "stops": [("A1", NOW, 0, False)]})

    def test_feed_times_are_arrivals_like_the_timetable(self):
        m = feed.pb.FeedMessage()
        m.header.gtfs_realtime_version = "2.0"
        u = m.entity.add(id="1").trip_update
        u.trip.trip_id = "a"
        s = u.stop_time_update.add(stop_id="A1")
        s.arrival.time, s.arrival.delay, s.departure.time, s.departure.delay = NOW, 30, NOW + 60, 90
        self.assertEqual(feed.parse_trip_updates(m.SerializeToString())["a"]["stops"], [("A1", NOW, 30, False)])


class Trackwork(unittest.TestCase):
    def alert(self, routes, start, cause="MAINTENANCE"):
        return {"alert": {
            "activePeriod": [{"start": str(start), "end": str(start + 3600)},
                             {"start": str(start + 86400), "end": str(start + 90000)}],
            "informedEntity": [{"routeId": r} for r in routes],
            "cause": cause,
            "headerText": {"translation": [{"text": "Buses replace trains", "language": "en"}]},
            "descriptionText": {"translation": [
                {"text": "Saturday 10 and Sunday 11 October\nBuses replace trains between A and B.", "language": "en"},
                {"text": "<p>html copy</p>", "language": "en/html"}]},
        }}

    def test_picks_the_trackwork_for_this_stations_lines(self):
        start = 1_791_500_000   # a Saturday
        alerts = [self.alert(["T9_1"], start - 86400),
                  self.alert(["T1_1"], start),
                  self.alert(["T1_1"], start - 86400, cause="OTHER_CAUSE")]
        tw = feed.select_trackwork(alerts, {"T1_1": "T1 Western Line"}, start - 100)
        self.assertEqual(tw["twTitle"], "Trackwork")
        self.assertEqual(tw["twBody"], "**Buses replace trains**\n\nBuses replace trains between A and B.")
        self.assertEqual(tw["twLineNames"], ["T1 Western Line"])   # live.js maps names to BOARD_LINES
        self.assertRegex(tw["twDate"], r"^\w{3} \d+ – \w{3} \d+ \w{3}$")

    def test_open_ended_notice_is_not_trackwork(self):
        # e.g. "New Year's Eve 2026": tagged MAINTENANCE too, but has no end time.
        notice = self.alert(["T1_1"], NOW - 100)
        notice["alert"]["activePeriod"] = [{"start": str(NOW - 100)}]
        later = self.alert(["T1_1"], NOW + 3600)
        tw = feed.select_trackwork([notice, later], {"T1_1": "T1 Western Line"}, NOW)
        self.assertEqual(tw["twDate"], feed._date_range([NOW + 3600, NOW + 3600 + 86400]))

    def test_finished_trackwork_is_ignored(self):
        alerts = [self.alert(["T1_1"], NOW - 200_000)]
        self.assertIsNone(feed.select_trackwork(alerts, {"T1_1": "T1 Western Line"}, NOW))


if __name__ == "__main__":
    unittest.main(verbosity=1)
