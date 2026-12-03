# Adapter contact fingerprint model

A DC model of the camera's six back contacts with a high-impedance sensing adapter on top. It answers whether the adapter can tell, before it powers anything, that all six of its pins sit on their own dots. The result is written up in [../p4-adapter-study.md](../p4-adapter-study.md), "Sense before arming".

The geometry comes from `tools/build_contacts_footprint.py`, which the model imports but never runs, so it does not rewrite the footprint. That geometry gives the dots, the bare-gold ground outline and the magnet collars.

The camera side uses the board's values:
- R111 1 k bleed on 3V3;
- R202 and R203 1 k on TX and RX;
- R205 510 Ω and R204 4.7 k on BOOT;
- F201 on BAT+;
- the module's ESD diodes.

The adapter side is one particular network: 47 k stimulus to 3.3 V or ground, and a 100 k-series ADC input on each pin. The voltage bands it gives hold for that network only. Re-run it on the network actually drawn before any band goes into firmware.

| Script | What it does |
|---|---|
| `geometry.py` | Where each pin lands (dot, ground outline or collar, nothing) for an offset, a turn and a lift-off |
| `circuit.py` | Batched DC solver over placements, camera states, tolerance corners and stimulus patterns |
| `run.py [tip_radius]` | Solves every case and writes `results_<r>.npz` and `.json` (about 110 MB at 0.35 mm, not kept: rerun it, about 6 min) |
| `analyze.py results_<r>` | Smallest set of readings that accepts the seated adapter in every state; bands; the wrong placements no reading can reject (`analyze_0.35.txt`) |
| `verify_rules.py results_<r> [A\|B]` | The two-step rule set as plain thresholds, checked against every instance. A accepts a cell at 0 V; B rejects a hard-low BAT+ |
| `robust.py`, `noise.py` | Seated acceptance beyond the four corners; reading noise |
| `census.py` | If the adapter powered blindly: how many wrong placements would do harm |
| `powered.py` | The first study's power paths switched on at once, as the worst case |
| `geo_report.py` | Mechanical limits: where a tip bridges a dot to ground, and how far off a pin can be and stay seated |

The run logs are `run_0.35.log` and `run_0.15.log`. Their "unconverged" count is instances not at the solver's strict tolerance. `analyze.py` reports the final Newton step: above 0.1 mV in 161 of 5,837,216 instances, and above 1 mV in none.
