"""
Configuration for Captain Rostering Problem.
Supports JSON save/load, fractional hours, date-specific maintenance holds,
and calendar date mapping.

Work pattern: 4 work days (3 trip + 1 spare at home) + 2 off days = 6 day cycle
"""

from dataclasses import dataclass, field
from typing import List, Dict, Tuple
from collections import deque
from datetime import date, timedelta
import json


@dataclass
class Station:
    name: str
    num_captains: int
    is_turnaround: bool = False


@dataclass
class Route:
    origin: str
    destination: str
    duration_hours: float
    departure_times: List[str]

    @property
    def name(self) -> str:
        return f"{self.origin}-{self.destination}"

    @property
    def duration_minutes(self) -> int:
        return round(self.duration_hours * 60)


@dataclass
class Config:
    stations: List[Station]
    routes: List[Route]
    start_date: str = "2026-03-01"
    num_days: int = 28
    work_days: int = 4          # 3 trip days + 1 spare day
    off_days: int = 2
    min_gap_minutes: int = 60
    rest_between_days_minutes: int = 240
    max_daily_minutes: int = 960
    hard_max_daily_minutes: int = 1440
    spare_min_per_depot: int = 1    # per depot per day
    spare_max_per_depot: int = 2    # per depot per day
    spare_max_monthly: int = 3      # hard cap per captain per month
    spare_ideal_monthly: int = 2    # soft ideal per captain per month
    # Long routes to distribute evenly (auto-detected if empty)
    long_routes: List[str] = field(default_factory=list)
    # {date_str: [(route_name, departure), ...]}
    maintenance_holds: Dict[str, List[Tuple[str, str]]] = field(
        default_factory=dict)

    @property
    def cycle_length(self) -> int:
        return self.work_days + self.off_days

    @property
    def trip_days_per_cycle(self) -> int:
        return self.work_days - 1  # 1 spare day per cycle

    def day_to_date(self, day: int) -> date:
        y, m, d = (int(x) for x in self.start_date.split("-"))
        return date(y, m, d) + timedelta(days=day - 1)

    def day_to_date_str(self, day: int) -> str:
        return self.day_to_date(day).isoformat()

    def date_to_day(self, dt: str) -> int:
        y, m, d = (int(x) for x in self.start_date.split("-"))
        base = date(y, m, d)
        target = date.fromisoformat(dt)
        return (target - base).days + 1

    def depot_names(self) -> List[str]:
        return [s.name for s in self.stations if not s.is_turnaround]

    def all_station_names(self) -> List[str]:
        return [s.name for s in self.stations]

    def adjacency(self) -> Dict[str, List[str]]:
        adj: Dict[str, List[str]] = {s.name: [] for s in self.stations}
        for r in self.routes:
            if r.destination not in adj[r.origin]:
                adj[r.origin].append(r.destination)
        return adj

    def hop_distances(self) -> Dict[Tuple[str, str], int]:
        adj = self.adjacency()
        stations = self.all_station_names()
        dist: Dict[Tuple[str, str], int] = {}
        for src in stations:
            visited = {src: 0}
            q = deque([src])
            while q:
                curr = q.popleft()
                for nxt in adj.get(curr, []):
                    if nxt not in visited:
                        visited[nxt] = visited[curr] + 1
                        q.append(nxt)
            for dst in stations:
                dist[(src, dst)] = visited.get(dst, 99)
        return dist

    def total_captains(self) -> int:
        return sum(s.num_captains for s in self.stations
                   if not s.is_turnaround)

    def base_slot_count(self) -> int:
        return sum(len(r.departure_times) for r in self.routes)

    def slot_count_for_day(self, day: int) -> int:
        dt = self.day_to_date_str(day)
        holds = self.maintenance_holds.get(dt, [])
        return self.base_slot_count() - len(holds)

    def total_active_slots(self) -> int:
        return sum(self.slot_count_for_day(d)
                   for d in range(1, self.num_days + 1))

    def is_slot_active(self, day: int, route_name: str,
                       dep_str: str) -> bool:
        dt = self.day_to_date_str(day)
        holds = self.maintenance_holds.get(dt, [])
        return (route_name, dep_str) not in holds

    def get_long_routes(self) -> List[str]:
        """Return long route names. Auto-detect if not specified."""
        if self.long_routes:
            return self.long_routes
        if not self.routes:
            return []
        max_dur = max(r.duration_hours for r in self.routes)
        return [r.name for r in self.routes
                if r.duration_hours >= max_dur * 0.9]

    def maintenance_summary(self) -> str:
        if not self.maintenance_holds:
            return "None"
        total = sum(len(v) for v in self.maintenance_holds.values())
        days = len(self.maintenance_holds)
        return f"{total} slot-holds across {days} day(s)"

    def to_dict(self) -> dict:
        holds_dict = {}
        for dt, slots in self.maintenance_holds.items():
            holds_dict[dt] = [
                {"route": r, "departure": d} for r, d in slots
            ]
        return {
            "stations": [
                {"name": s.name, "captains": s.num_captains,
                 "turnaround": s.is_turnaround}
                for s in self.stations
            ],
            "routes": [
                {"origin": r.origin, "destination": r.destination,
                 "hours": r.duration_hours,
                 "departures": r.departure_times}
                for r in self.routes
            ],
            "start_date": self.start_date,
            "num_days": self.num_days,
            "work_days": self.work_days,
            "off_days": self.off_days,
            "gap_minutes": self.min_gap_minutes,
            "rest_minutes": self.rest_between_days_minutes,
            "spare_min_per_depot": self.spare_min_per_depot,
            "spare_max_per_depot": self.spare_max_per_depot,
            "spare_max_monthly": self.spare_max_monthly,
            "spare_ideal_monthly": self.spare_ideal_monthly,
            "long_routes": self.long_routes,
            "maintenance_holds": holds_dict,
        }

    def save_json(self, path: str):
        with open(path, 'w') as f:
            json.dump(self.to_dict(), f, indent=2)
        print(f"  Config saved to {path}")

    @staticmethod
    def from_dict(d: dict) -> 'Config':
        stations = [
            Station(s["name"], s["captains"], s.get("turnaround", False))
            for s in d["stations"]
        ]
        routes = [
            Route(r["origin"], r["destination"],
                  r["hours"], r["departures"])
            for r in d["routes"]
        ]
        holds = {}
        for dt, slot_list in d.get("maintenance_holds", {}).items():
            holds[dt] = [(i["route"], i["departure"]) for i in slot_list]
        return Config(
            stations=stations, routes=routes,
            start_date=d.get("start_date", "2026-03-01"),
            num_days=d.get("num_days", 28),
            work_days=d.get("work_days", 4),
            off_days=d.get("off_days", 2),
            min_gap_minutes=d.get("gap_minutes", 60),
            rest_between_days_minutes=d.get("rest_minutes", 240),
            spare_min_per_depot=d.get("spare_min_per_depot", 1),
            spare_max_per_depot=d.get("spare_max_per_depot", 2),
            spare_max_monthly=d.get("spare_max_monthly", 3),
            spare_ideal_monthly=d.get("spare_ideal_monthly", 2),
            long_routes=d.get("long_routes", []),
            maintenance_holds=holds,
        )

    @staticmethod
    def load_json(path: str) -> 'Config':
        with open(path) as f:
            return Config.from_dict(json.load(f))


def parse_time(t: str) -> int:
    t = t.strip()
    h = int(t[:2])
    m = int(t[2:4]) if len(t) >= 4 else 0
    return h * 60 + m


def create_default_config(num_days: int = 14,
                          start_date: str = "2026-03-01") -> Config:
    return Config(
        stations=[
            Station("BNG", 51),
            Station("CHN", 47),
            Station("TPT", 27),
            Station("PND", 0, is_turnaround=True),
        ],
        routes=[
            Route("BNG", "CHN", 12.0,
                  ["0400", "0500", "0630", "0730", "0830",
                   "1530", "1730", "1830", "1930", "2100", "2200"]),
            Route("CHN", "BNG", 12.0,
                  ["0400", "0630", "0730", "0830", "1530",
                   "1630", "1730", "1830", "1930", "2100", "2200"]),
            Route("BNG", "TPT", 7.5,
                  ["0500", "0530", "0600", "0700", "1000", "1230", "1300",
                   "1400", "1700", "1930", "2030", "2130", "2230", "2330"]),
            Route("TPT", "BNG", 7.5,
                  ["0530", "0700", "0800", "1000", "1115", "1230", "1400",
                   "1600", "1700", "2030", "2200", "2250", "2315", "2350"]),
            Route("CHN", "PND", 5.5,
                  ["0500", "0730", "0900", "1515", "1800", "2000"]),
            Route("PND", "CHN", 5.5,
                  ["0500", "0750", "0900", "1400", "1800", "1930"]),
        ],
        start_date=start_date,
        num_days=num_days,
    )


def build_config_interactive() -> Config:
    print("\n=== Station Setup ===")
    n_stations = int(input("Number of stations: "))
    stations = []
    for i in range(n_stations):
        print(f"\n  Station {i+1}:")
        name = input("    Name (e.g. BNG): ").strip().upper()
        caps = int(input("    Number of captains (0 for turnaround-only): "))
        ta = caps == 0
        if caps > 0:
            ta_input = input("    Is turnaround-only? (y/N): ").strip().lower()
            ta = ta_input == 'y'
        stations.append(Station(name, caps, ta))

    print("\n=== Route Setup ===")
    print("  Type 'done' when finished.\n")
    routes = []
    while True:
        origin = input("  Route origin (or 'done'): ").strip().upper()
        if origin == 'DONE':
            break
        dest = input("  Route destination: ").strip().upper()
        hours = float(input(
            f"  Travel time {origin}->{dest} (hours, e.g. 12 or 5.5): "))
        dep_str = input(
            "  Departure times (HHMM comma-separated): ")
        deps = [d.strip() for d in dep_str.split(",") if d.strip()]
        routes.append(Route(origin, dest, hours, deps))

    print("\n=== Work Pattern ===")
    work = int(input("  Work days per cycle [4]: ").strip() or "4")
    off = int(input("  Off days per cycle [2]: ").strip() or "2")
    gap = int(input("  Min gap between trips (min) [60]: ").strip() or "60")
    rest = int(input("  Rest between days (min) [240]: ").strip() or "240")
    sp_max = int(input("  Max spare days per captain/month [3]: ").strip()
                 or "3")

    print("\n=== Schedule ===")
    start = input("  Start date (YYYY-MM-DD) [2026-03-01]: ").strip()
    start = start or "2026-03-01"
    num_days = int(input("  Days to schedule [28]: ").strip() or "28")

    config = Config(
        stations=stations, routes=routes, start_date=start,
        num_days=num_days, work_days=work, off_days=off,
        min_gap_minutes=gap, rest_between_days_minutes=rest,
        spare_max_monthly=sp_max,
    )

    save = input("\nSave config to JSON? (y/N): ").strip().lower()
    if save == 'y':
        path = input("  Filename [config.json]: ").strip() or "config.json"
        config.save_json(path)

    return config
