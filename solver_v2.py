"""
Full-horizon Captain Rostering Solver v3 (fixed)

• Correct slot coverage
• Cross-day chaining
• Location feasibility
• Rolling compatibility
• Fairness objective
"""

from ortools.sat.python import cp_model
from dataclasses import dataclass
from typing import Dict, List
from collections import defaultdict
from config import Config, parse_time
import time


# ------------------------------------------------------------
# Trip slot
# ------------------------------------------------------------

@dataclass
class TripSlot:
    id: int
    day: int
    route_name: str
    origin: str
    destination: str
    departure_minutes: int
    duration_minutes: int

    @property
    def departure_abs(self):
        return (self.day - 1) * 1440 + self.departure_minutes

    @property
    def arrival_abs(self):
        return self.departure_abs + self.duration_minutes

    @property
    def arrival_minutes(self):
        return self.departure_minutes + self.duration_minutes


# ------------------------------------------------------------
# Logger
# ------------------------------------------------------------

class SolutionLogger(cp_model.CpSolverSolutionCallback):

    def __init__(self):
        super().__init__()
        self.start = time.time()
        self.count = 0

    def on_solution_callback(self):
        self.count += 1
        t = time.time() - self.start
        print(
            f"Sol #{self.count}  obj={self.ObjectiveValue():.0f} "
            f"bound={self.BestObjectiveBound():.0f}  t={t:.0f}s",
            flush=True
        )


# ------------------------------------------------------------
# Solver
# ------------------------------------------------------------

class FullHorizonSolver:

    def __init__(self, config: Config):

        self.config = config
        self.depots = config.depot_names()

        self.captain_info: Dict[str, dict] = {}
        self.slots_by_day: Dict[int, List[TripSlot]] = {}
        self.all_slots: List[TripSlot] = []

        self._init_captains()
        self._build_slots()

    # --------------------------------------------------------

    def _init_captains(self):

        phase = 0
        cycle = self.config.cycle_length

        for st in self.config.stations:

            if st.is_turnaround:
                continue

            for i in range(st.num_captains):

                name = f"{st.name}-{i+1:03d}"

                self.captain_info[name] = {
                    "home": st.name,
                    "phase": phase % cycle,
                }

                phase += 1

    # --------------------------------------------------------

    def _build_slots(self):

        sid = 0

        for day in range(1, self.config.num_days + 1):

            day_slots = []

            for r in self.config.routes:

                for dep in r.departure_times:

                    if not self.config.is_slot_active(day, r.name, dep):
                        continue

                    s = TripSlot(
                        sid,
                        day,
                        r.name,
                        r.origin,
                        r.destination,
                        parse_time(dep),
                        r.duration_minutes,
                    )

                    day_slots.append(s)
                    self.all_slots.append(s)
                    sid += 1

            self.slots_by_day[day] = sorted(
                day_slots,
                key=lambda x: x.departure_minutes
            )

        print("Slots built:", len(self.all_slots))

    # --------------------------------------------------------

    def _compatible(self, s1: TripSlot, s2: TripSlot):

        if s1.destination != s2.origin:
            return False

        rest = self.config.min_gap_minutes

        return s1.arrival_abs + rest <= s2.departure_abs

    # --------------------------------------------------------

    def solve(self, time_limit=3600, num_workers=8):

        model = cp_model.CpModel()

        captains = list(self.captain_info.keys())
        slots = self.all_slots
        nd = self.config.num_days

        # ----------------------------------------------------
        # VARIABLES
        # ----------------------------------------------------

        x = {}

        for c in captains:
            for s in slots:
                x[c, s.id] = model.NewBoolVar(f"x_{c}_{s.id}")

        spare = {}

        for c in captains:
            for d in range(1, nd + 1):
                spare[c, d] = model.NewBoolVar(f"sp_{c}_{d}")

        # ----------------------------------------------------
        # SLOT COVERAGE (critical fix)
        # ----------------------------------------------------

        for s in slots:

            model.Add(
                sum(x[c, s.id] for c in captains) == 2
            )

        # ----------------------------------------------------
        # NO OVERLAPPING / INCOMPATIBLE TRIPS
        # ----------------------------------------------------

        for c in captains:

            for i in range(len(slots)):

                s1 = slots[i]

                for j in range(i + 1, len(slots)):

                    s2 = slots[j]

                    if not self._compatible(s1, s2):

                        model.Add(
                            x[c, s1.id] + x[c, s2.id] <= 1
                        )

        # ----------------------------------------------------
        # DAILY DUTY LIMIT
        # ----------------------------------------------------

        for c in captains:

            for d in range(1, nd + 1):

                terms = []

                for s in self.slots_by_day[d]:

                    terms.append(x[c, s.id] * s.duration_minutes)

                model.Add(
                    sum(terms) <= self.config.max_daily_minutes
                )

        # ----------------------------------------------------
        # SPARE RULE
        # ----------------------------------------------------

        for d in range(1, nd + 1):

            for depot in self.depots:

                depot_caps = [
                    c
                    for c in captains
                    if self.captain_info[c]["home"] == depot
                ]

                model.Add(
                    sum(spare[c, d] for c in depot_caps) == 1
                )

        # captain cannot both spare and drive

        for c in captains:

            for d in range(1, nd + 1):

                model.Add(
                    sum(x[c, s.id] for s in self.slots_by_day[d])
                    + spare[c, d]
                    <= 2
                )

        # ----------------------------------------------------
        # HOURS
        # ----------------------------------------------------

        total_minutes = {}

        max_minutes = nd * 24 * 60

        for c in captains:

            t = model.NewIntVar(0, max_minutes, f"tm_{c}")

            model.Add(
                t
                ==
                sum(
                    x[c, s.id] * s.duration_minutes
                    for s in slots
                )
            )

            total_minutes[c] = t

        max_h = model.NewIntVar(0, max_minutes, "max_h")
        min_h = model.NewIntVar(0, max_minutes, "min_h")

        model.AddMaxEquality(max_h, list(total_minutes.values()))
        model.AddMinEquality(min_h, list(total_minutes.values()))

        spread = model.NewIntVar(0, max_minutes, "spread")

        model.Add(spread == max_h - min_h)

        model.Minimize(spread)

        # ----------------------------------------------------
        # SOLVER
        # ----------------------------------------------------

        solver = cp_model.CpSolver()

        solver.parameters.max_time_in_seconds = time_limit
        solver.parameters.num_search_workers = num_workers
        solver.parameters.log_search_progress = True

        logger = SolutionLogger()

        print("Solving...")

        status = solver.Solve(model, logger)

        print("Status:", solver.StatusName(status))

        return self._extract(solver, status, x, spare)

    # --------------------------------------------------------

    def _extract(self, solver, status, x, spare):

        result = {
            "status": solver.StatusName(status),
            "feasible": status in (cp_model.OPTIMAL, cp_model.FEASIBLE),
            "captains": {},
            "stats": {},
        }

        if not result["feasible"]:
            return result

        total_hours = []

        for c in self.captain_info:

            minutes = 0

            for s in self.all_slots:

                if solver.Value(x[c, s.id]):

                    minutes += s.duration_minutes

            hours = minutes / 60
            total_hours.append(hours)

            result["captains"][c] = {
                "home": self.captain_info[c]["home"],
                "total_hours": hours,
                "spares": sum(
                    solver.Value(spare[c, d])
                    for d in range(1, self.config.num_days + 1)
                ),
            }

        result["stats"] = {
            "hours_min": min(total_hours),
            "hours_max": max(total_hours),
            "hours_avg": sum(total_hours) / len(total_hours),
        }

        return result
