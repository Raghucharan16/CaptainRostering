config:
  from config file

Constraints:
  1. Chain connectivity (captain starts where they ended)
  2. Captain at home depot on last work day of each cycle
  3. Exactly 1 spare per depot per day
  4. At least 1 spare duty for captain across month.[every one should get spare duty to normalize working duty hrs]
  5. Max 3 spares per captain per month (hard cap)
  6. Off-day = idle only; spare only at home depot
  7. Gap 180-240 min (3-4 hr rest between legs of double trips)
  8. Captains can work have 4 days work and 2 days off.
  9. In 4 days, 3 days should be travelling and one day is spare duty.
  10. spare duty can be done in any order but captain must be in his home depo/station to do spare duty.
  11. captain must reach to his home in his last working day to take leave for 2 days [i.e 2 off days he must stay at home]. 
  12. captain can do 2-3 trips in a 24hr period. [max 2 trips for longer trips and 3 for shorter trips]
  13. every Trip must have 2 captains [one to drive and one to onboard passengers] (Slot coverage == 2)
  14. for captain, co-captain scenario, we should consider both captains to be in working [driving].

OBJECTIVE:
  - minimize hours spread (fairness) [Avg work hour should be almost equal to all captains].
  - given slots should be filled for given whole month or days.
