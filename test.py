"""
Test runner for Full Horizon CP-SAT solver v2 (Tiered Penalty).

Usage:
  python test_v2.py                   # 7 days, 1hr, 8 workers
  python test_v2.py 7 3600           # 7 days, 1 hour
  python test_v2.py 28 3600          # 28 days, 1 hour
  python test_v2.py 28 86400         # 28 days, 24 hours
  python test_v2.py 7 3600 1         # 7 days, 1hr, deterministic
"""
import sys
import csv
import time
from config import create_default_config
from solver_v2 import FullHorizonSolver


class Tee:
    def __init__(self, path):
        self.terminal = sys.stdout
        self.log = open(path, 'w', encoding='utf-8')
    def write(self, msg):
        self.terminal.write(msg)
        self.log.write(msg)
    def flush(self):
        self.terminal.flush()
        self.log.flush()
    def close(self):
        self.log.close()


def print_summary(result, config):
    s = result['stats']
    print("\n" + "=" * 70)
    print("ROSTER SUMMARY (Full Horizon v2 - Tiered Penalty)")
    print("=" * 70)
    print(f"  Solve status              : {result['status']}")
    print(f"  Schedule period           : {config.start_date} → "
          f"{config.day_to_date_str(config.num_days)} "
          f"({config.num_days} days)")
    print(f"  Total active trip slots   : {s['total_slots']}")
    print(f"  Captain-slots needed      : {s['total_captain_slots']}")
    print(f"  Unfilled captain-slots    : {s['unfilled']}")
    print(f"  Fill rate                 : {s['filled_pct']:.1f}%")
    print(f"  Chain violations          : {s['chain_violations']}")
    print(f"  Home violations           : {s['home_violations']}")
    print(f"  Hours (min/avg/max)       : "
          f"{s['hours_min']:.0f} / {s['hours_avg']:.0f} / "
          f"{s['hours_max']:.0f}h")
    print(f"  Hours spread              : {s['hours_spread']:.0f}h")
    print(f"  Spare/captain (min/avg/max): "
          f"{s['spare_min']} / {s['spare_avg']:.1f} / {s['spare_max']}")
    print(f"  Spare/depot/day (min/avg) : "
          f"{s['spare_per_depot_day_min']} / "
          f"{s['spare_per_depot_day_avg']:.1f}")
    print(f"  --- Spare distribution ---")
    print(f"    0 spares: {s['captains_with_0_spares']} captains")
    print(f"    1 spare : {s['captains_with_1_spare']} captains")
    print(f"    2 spares: {s['captains_with_2_spares']} captains")
    print(f"    3+ spare: {s['captains_with_3plus_spares']} captains")
    print(f"  Long route/captain        : "
          f"{s['long_route_min']} / {s['long_route_avg']:.1f} / "
          f"{s['long_route_max']}")
    print("=" * 70)


def print_samples(result, config, n=10):
    captains = result['captains']
    nd = config.num_days
    show = min(nd, 14)
    print(f"\n--- Sample Schedules (first {show} days, {n} captains) ---")
    for cname, cs in list(captains.items())[:n]:
        hrs = cs['total_hours']
        print(f"\n{cname} (Home: {cs['home']}, Hours: {hrs:.0f}h, "
              f"Spare: {cs['total_spares']})")
        for d in range(1, show + 1):
            dt = config.day_to_date_str(d)
            di = cs['days'].get(d, {})
            st = di.get('status', '?')
            sl = di.get('start_loc', '?')
            el = di.get('end_loc', '?')
            trips = di.get('trips', [])
            hm = 'H' if el == cs['home'] else ' '
            trip_str = ' → '.join(
                f"{t[1].route_name}@{t[1].dep_str}({t[0]})"
                for t in trips) if trips else '-'
            print(f"  {dt}: [{st:<5}] {sl}→{el} {hm} | {trip_str}")


def save_captain_csv(result, config, filename):
    captains = result['captains']
    nd = config.num_days
    with open(filename, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        header = ['Captain', 'Home', 'TotalHours', 'SpareDays']
        header += [config.day_to_date_str(d) for d in range(1, nd+1)]
        w.writerow(header)
        for cname, cs in captains.items():
            row = [cname, cs['home'], f"{cs['total_hours']:.1f}",
                   cs['total_spares']]
            for d in range(1, nd+1):
                di = cs['days'].get(d, {})
                st = di.get('status', '?')
                sl = di.get('start_loc', '?')
                el = di.get('end_loc', '?')
                trips = di.get('trips', [])
                if trips:
                    t_str = '; '.join(f"{t[1].route_name}@{t[1].dep_str}"
                                      for t in trips)
                    cell = f"{sl}->{el}: {t_str}"
                else:
                    cell = f"{sl}->{el}: [{st}]"
                row.append(cell)
            w.writerow(row)
    print(f"  Saved: {filename}")


def save_slot_csv(result, config, solver, filename):
    with open(filename, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['Date', 'Day', 'Route', 'Departure', 'Duration_h',
                     'Captain1', 'Captain2', 'Status'])
        for day in range(1, config.num_days + 1):
            dr = result['day_results'][day]
            for slot in solver.slots_by_day[day]:
                caps = dr['assignments'].get(slot.id, [])
                c1 = caps[0] if len(caps) > 0 else 'UNASSIGNED'
                c2 = caps[1] if len(caps) > 1 else 'UNASSIGNED'
                status = 'OK' if len(caps) >= 2 else 'PARTIAL'
                route = next(r for r in config.routes
                             if r.name == slot.route_name)
                w.writerow([config.day_to_date_str(day), day,
                            slot.route_name, slot.dep_str,
                            route.duration_hours, c1, c2, status])
    print(f"  Saved: {filename}")


def main():
    num_days =  7 #int(sys.argv[1]) if len(sys.argv) > 1 else 7
    time_limit = 3600
    num_workers = 1 #int(sys.argv[3]) if len(sys.argv) > 3 else 8

    prefix = f"v2_{num_days}d"
    log_file = f"{prefix}_terminal.log"

    tee = Tee(log_file)
    sys.stdout = tee

    print(f"Captain Rostering - Full Horizon v2 (Tiered Penalty)")
    print(f"  Date: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    tl_str = f"{time_limit}s" if time_limit > 0 else "UNLIMITED"
    det_str = "YES" if num_workers == 1 else f"NO ({num_workers} workers)"
    print(f"  Days: {num_days}, Time limit: {tl_str}, "
          f"Deterministic: {det_str}")

    config = create_default_config(num_days=num_days,
                                   start_date="2026-03-01")
    print(f"\nConfig: {config.total_captains()} captains, "
          f"{config.base_slot_count()} slots/day")
    print(f"Cycle: {config.work_days} work "
          f"({config.trip_days_per_cycle} trip + 1 spare) + "
          f"{config.off_days} off")

    solver = FullHorizonSolver(config)
    result = solver.solve(
        time_limit=time_limit,
        num_workers=num_workers,
        )

    if not result['feasible']:
        print("\n*** NO FEASIBLE SOLUTION FOUND ***")
        print("Try increasing time_limit or using more workers.")
        sys.stdout = tee.terminal
        tee.close()
        return

    # print_summary(result, config)
    # print_samples(result, config, n=10)

    # print("\nSaving output files...")
    # save_captain_csv(result, config, f"{prefix}_captains.csv")
    # save_slot_csv(result, config, solver, f"{prefix}_slots.csv")
    config.save_json(f"{prefix}_config.json")
    print(result)
    print(f"\nAll done! Files saved with prefix '{prefix}_'")
    print(f"Terminal log: {log_file}")
    print(f"Solver log: {prefix}_solver.log")

    sys.stdout = tee.terminal
    tee.close()
    

if __name__ == '__main__':
    main()
