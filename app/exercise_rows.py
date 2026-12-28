"""The exercise list's data: one row a movement, and the plain words. Data only: app/exercises.py builds every
view from it, and nothing else reads it.

Generated on 2026-11-19 from the owner's reviewed sheet of that day (contract docs/contracts/exercise-list.md, R1
and R16a); from then on this file is the list's one home, edited as code. 2026-12-28, twice: the lifts people name that
it lacked. The order is the order a search shows them in, 10 at most: the lifts people log most come first, so a rarer one
added later goes after them, before the cardio. A row's keys are app/exercises.py's Movement fields; a field left out
takes its default there. Muscles: the free-exercise-db entry named in source_entry (yuhonas/free-exercise-db on GitHub,
The Unlicense), its primary muscles at 1 and secondary at 0.5; muscle_source says whether the entry is the lift's own
(fedb), another movement's near it (fedb_near) or none (ours). A cardio row's MET and code are a row of the 2024 Adult
Compendium of Physical Activities (Herrmann SD et al., pacompendium.com, CC BY-NC-ND 4.0). Its works, the muscles it uses most, are Spotter's own words with no source
behind them: a limit on the knee reaches a run by them, and no set or figure is counted by them.

A comment above a row says why a pick was made: a near entry, a load, a name. Above a cardio row it first quotes
the Compendium row's description, after "Compendium:". A comment's later lines are indented two more spaces.
"""

ROWS: list[dict] = [
    {"key": "bench_press", "name": "Bench Press", "kind": "lift", "category": "push", "family": "bench_press",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"), "muscle_source": "fedb",
     "source_entry": "Barbell_Bench_Press_-_Medium_Grip", "aliases": ("barbell bench press", "flat bench press",
     "flat bench", "bb bench", "barbell bench", "bb bench press", "barbell chest press", "bb chest press")},
    {"key": "dumbbell_bench_press", "name": "Dumbbell Bench Press", "kind": "lift", "category": "push",
     "family": "bench_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Dumbbell_Bench_Press", "aliases": ("db bench press", "db bench",
     "flat dumbbell press", "dumbbell chest press", "flat db press", "dumbbell bench", "db chest press")},
    {"key": "smith_bench_press", "name": "Smith Bench Press", "kind": "lift", "category": "push",
     "family": "bench_press", "equipment": "smith", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Smith_Machine_Bench_Press", "aliases": ("smith machine bench press",
     "smith machine bench", "smith bench", "smith chest press")},
    {"key": "machine_chest_press", "name": "Machine Chest Press", "kind": "lift", "category": "push",
     "family": "bench_press", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Machine_Bench_Press", "aliases": ("chest press machine",
     "seated chest press", "machine bench press", "selectorised chest press", "machine bench")},
    # Plates as said: 40 a side and 80 are two ways of one load, so say which.
    {"key": "plate_loaded_chest_press", "name": "Plate-Loaded Chest Press", "kind": "lift", "category": "push",
     "family": "bench_press", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Leverage_Chest_Press", "aliases": ("hammer strength chest press",
     "iso-lateral chest press",
     "leverage chest press",
     "plate loaded bench", "plate loaded bench press")},
    # Standing between two stacks: the weight is one stack's.
    {"key": "cable_chest_press", "name": "Cable Chest Press", "kind": "lift", "category": "push",
     "family": "bench_press", "equipment": "cable", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Standing_Cable_Chest_Press", "aliases": ("standing cable chest press",
     "cable press standing")},
    {"key": "incline_bench_press", "name": "Incline Bench Press", "kind": "lift", "category": "push",
     "family": "incline_bench_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Barbell_Incline_Bench_Press_-_Medium_Grip",
     "aliases": ("incline barbell bench press", "barbell incline bench press", "incline barbell press",
     "barbell incline press", "barbell incline bench", "bb incline bench", "bb incline press", "bb incline bench press",
     "barbell incline chest press", "bb incline chest press")},
    {"key": "incline_dumbbell_press", "name": "Incline Dumbbell Press", "kind": "lift", "category": "push",
     "family": "incline_bench_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Incline_Dumbbell_Press", "aliases": ("db incline", "db incline press",
     "incline db press", "dumbbell incline press", "incline dumbbell bench press", "dumbbell incline chest press",
     "incline dumbbell chest press", "dumbbell incline bench", "db incline bench", "dumbbell incline bench press",
     "db incline bench press", "db incline chest press")},
    {"key": "incline_smith_press", "name": "Incline Smith Press", "kind": "lift", "category": "push",
     "family": "incline_bench_press", "equipment": "smith", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Smith_Machine_Incline_Bench_Press", "aliases": ("smith incline press",
     "smith machine incline press", "smith machine incline bench press", "incline smith bench press",
     "smith incline bench", "smith incline bench press", "smith incline chest press", "incline smith",
     "smith incline")},
    # Near entry: the plate-loaded incline press; the selector machine has none.
    {"key": "incline_machine_press", "name": "Incline Machine Press", "kind": "lift", "category": "push",
     "family": "incline_bench_press", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb_near", "source_entry": "Leverage_Incline_Chest_Press",
     "aliases": ("incline chest press machine", "machine incline press", "machine incline bench",
     "machine incline bench press", "machine incline chest press")},
    {"key": "incline_plate_loaded_press", "name": "Incline Plate-Loaded Press", "kind": "lift", "category": "push",
     "family": "incline_bench_press", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Leverage_Incline_Chest_Press",
     "aliases": ("hammer strength incline press", "incline plate-loaded chest press",
     "incline leverage chest press",
     "plate loaded incline bench", "plate loaded incline press", "plate loaded incline bench press",
     "plate loaded incline chest press", "hammer strength incline")},
    {"key": "decline_bench_press", "name": "Decline Bench Press", "kind": "lift", "category": "push",
     "family": "decline_bench_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Decline_Barbell_Bench_Press", "aliases": ("decline barbell bench press",
     "barbell decline bench press", "decline barbell press", "barbell decline bench", "bb decline bench",
     "barbell decline press", "bb decline press", "bb decline bench press")},
    {"key": "decline_dumbbell_press", "name": "Decline Dumbbell Press", "kind": "lift", "category": "push",
     "family": "decline_bench_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Decline_Dumbbell_Bench_Press", "aliases": ("decline db press",
     "dumbbell decline press", "decline dumbbell bench press", "dumbbell decline bench", "db decline bench",
     "db decline press", "dumbbell decline bench press", "db decline bench press")},
    {"key": "decline_smith_press", "name": "Decline Smith Press", "kind": "lift", "category": "push",
     "family": "decline_bench_press", "equipment": "smith", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Smith_Machine_Decline_Press", "aliases": ("smith decline press",
     "smith machine decline press", "decline smith bench press", "smith decline bench", "smith decline bench press")},
    {"key": "decline_plate_loaded_press", "name": "Decline Plate-Loaded Press", "kind": "lift", "category": "push",
     "family": "decline_bench_press", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Leverage_Decline_Chest_Press",
     "aliases": ("hammer strength decline press",
     "decline leverage chest press",
     "plate loaded decline bench", "plate loaded decline press", "plate loaded decline bench press",
     "hammer strength decline")},
    {"key": "close_grip_bench_press", "name": "Close-Grip Bench Press", "kind": "lift", "category": "push",
     "family": "close_grip_bench_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Close-Grip_Barbell_Bench_Press", "aliases": ("close grip bench", "cgbp",
     "narrow grip bench press", "close-grip barbell bench press", "barbell close grip bench press",
     "bb close grip bench press")},
    # Near entry: its entry presses one dumbbell in both hands, lying across the bench. This row is two dumbbells
    #   pressed together on the bench: one hand's weight.
    {"key": "close_grip_dumbbell_bench_press", "name": "Close-Grip Dumbbell Bench Press", "kind": "lift",
     "category": "push", "family": "close_grip_bench_press", "equipment": "dumbbell", "load_type": "per_hand",
     "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("triceps",),
     "secondary_muscles": ("chest", "shoulders"), "muscle_source": "fedb_near",
     "source_entry": "Close-Grip_Dumbbell_Press", "aliases": ("close grip dumbbell press", "close grip db press",
     "squeeze press", "dumbbell squeeze press", "crush press", "dumbbell close grip bench press",
     "db close grip bench press",
     "hex press", "dumbbell hex press")},
    {"key": "close_grip_smith_bench_press", "name": "Close-Grip Smith Bench Press", "kind": "lift", "category": "push",
     "family": "close_grip_bench_press", "equipment": "smith", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Smith_Machine_Close-Grip_Bench_Press",
     "aliases": ("smith close grip bench press", "smith machine close grip bench press",
     "smith close grip bench")},
    {"key": "barbell_jm_press", "name": "Barbell JM Press", "kind": "lift", "category": "push",
     "family": "barbell_jm_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"),
     "muscle_source": "fedb", "source_entry": "JM_Press", "aliases": ("jm press", "bb jm press")},
    {"key": "dumbbell_tate_press", "name": "Dumbbell Tate Press", "kind": "lift", "category": "push",
     "family": "dumbbell_tate_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Tate_Press",
     "aliases": ("tate press", "db tate press", "elbows out triceps press")},
    {"key": "barbell_floor_press", "name": "Barbell Floor Press", "kind": "lift", "category": "push",
     "family": "barbell_floor_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Floor_Press", "aliases": ("bb floor press",)},
    {"key": "dumbbell_floor_press", "name": "Dumbbell Floor Press", "kind": "lift", "category": "push",
     "family": "barbell_floor_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Dumbbell_Floor_Press", "aliases": ("db floor press",)},
    # Its entry touches the chest. A Spoto press stops just above it.
    {"key": "spoto_bench_press", "name": "Spoto Bench Press", "kind": "lift", "category": "push",
     "family": "spoto_bench_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb_near", "source_entry": "Barbell_Bench_Press_-_Medium_Grip", "aliases": ("spoto press",
     "spoto bench")},
    # Its entry keeps the feet on the floor. A Larsen press holds them off it.
    {"key": "larsen_bench_press", "name": "Larsen Bench Press", "kind": "lift", "category": "push",
     "family": "larsen_bench_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb_near", "source_entry": "Barbell_Bench_Press_-_Medium_Grip",
     "aliases": ("larsen press", "feet up bench press", "feet up bench")},
    {"key": "plate_svend_press", "name": "Plate Svend Press", "kind": "lift", "category": "push",
     "family": "plate_svend_press", "equipment": "plate", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",),
     "secondary_muscles": ("forearms", "shoulders", "triceps"), "muscle_source": "fedb",
     "source_entry": "Svend_Press", "aliases": ("svend press", "plate squeeze press")},
    {"key": "back_squat", "name": "Back Squat", "kind": "lift", "category": "squat", "family": "back_squat",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings", "lower back"),
     "muscle_source": "fedb", "source_entry": "Barbell_Full_Squat", "aliases": ("barbell squat", "barbell back squat",
     "high bar squat", "low bar squat", "bb squat", "high bar back squat", "low bar back squat")},
    {"key": "smith_squat", "name": "Smith Squat", "kind": "lift", "category": "squat", "family": "back_squat",
     "equipment": "smith", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings", "lower back"),
     "muscle_source": "fedb", "source_entry": "Smith_Machine_Squat",
     "aliases": ("smith machine squat", "smith back squat")},
    {"key": "dumbbell_squat", "name": "Dumbbell Squat", "kind": "lift", "category": "squat", "family": "back_squat",
     "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings", "lower back"),
     "muscle_source": "fedb", "source_entry": "Dumbbell_Squat", "aliases": ("db squat",)},
    {"key": "front_squat", "name": "Front Squat", "kind": "lift", "category": "squat", "family": "front_squat",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Front_Barbell_Squat",
     "aliases": ("barbell front squat", "front barbell squat")},
    {"key": "barbell_zercher_squat", "name": "Barbell Zercher Squat", "kind": "lift", "category": "squat",
     "family": "barbell_zercher_squat", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Zercher_Squats", "aliases": ("zercher squat", "bb zercher squat", "zercher")},
    # Its entry uses a straight bar.
    {"key": "safety_bar_squat", "name": "Safety Bar Squat", "kind": "lift", "category": "squat",
     "family": "safety_bar_squat", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings", "lower back"), "muscle_source": "fedb_near",
     "source_entry": "Barbell_Full_Squat",
     "aliases": ("ssb squat", "safety squat bar squat", "safety squat", "yoke bar squat", "ssb")},
    {"key": "kettlebell_front_squat", "name": "Kettlebell Front Squat", "kind": "lift", "category": "squat",
     "family": "front_squat", "equipment": "kettlebell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes"),
     "muscle_source": "fedb", "source_entry": "Front_Squats_With_Two_Kettlebells",
     "aliases": ("double kettlebell front squat", "kb front squat")},
    # Live name. One weight held at the chest, kettlebell (its entry) or dumbbell: its weight once.
    {"key": "goblet_squat", "name": "Goblet Squat", "kind": "lift", "category": "squat", "family": "goblet_squat",
     "equipment": "kettlebell", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Goblet_Squat", "aliases": ("dumbbell goblet squat",
     "kettlebell goblet squat", "kb goblet squat", "db goblet squat")},
    {"key": "box_squat", "name": "Box Squat", "kind": "lift", "category": "squat", "family": "box_squat",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("adductors", "calves", "glutes", "hamstrings",
     "lower back"), "muscle_source": "fedb", "source_entry": "Box_Squat", "aliases": ("barbell box squat",)},
    {"key": "overhead_squat", "name": "Overhead Squat", "kind": "lift", "category": "squat", "family": "overhead_squat",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("abdominals", "calves", "glutes", "hamstrings",
     "lower back", "shoulders", "triceps"), "muscle_source": "fedb", "source_entry": "Overhead_Squat",
     "aliases": ("ohs",)},
    # Live name. The plate-loaded 45 degree press: the plates as said.
    {"key": "leg_press", "name": "Leg Press", "kind": "lift", "category": "squat", "family": "leg_press",
     "equipment": "plate_loaded", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Leg_Press", "aliases": ("45 degree leg press", "plate loaded leg press",
     "sled leg press", "incline leg press")},
    # Near entry: the plate-loaded leg press. The selector seated press has none.
    {"key": "machine_leg_press", "name": "Machine Leg Press", "kind": "lift", "category": "squat",
     "family": "leg_press", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb_near", "source_entry": "Leg_Press",
     "aliases": ("selectorised leg press", "horizontal leg press", "seated leg press", "seated leg press machine")},
    # Near entry: the two-leg press. Reps a leg.
    {"key": "single_leg_leg_press", "name": "Single-Leg Leg Press", "kind": "lift", "category": "squat",
     "family": "single_leg_leg_press", "equipment": "plate_loaded", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb_near", "source_entry": "Leg_Press",
     "aliases": ("one leg leg press", "single leg press", "unilateral leg press")},
    {"key": "hack_squat", "name": "Hack Squat", "kind": "lift", "category": "squat", "family": "hack_squat",
     "equipment": "plate_loaded", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Hack_Squat", "aliases": ("hack squat machine", "machine hack squat",
     "hack")},
    # Near entry: the hack squat machine.
    {"key": "pendulum_squat", "name": "Pendulum Squat", "kind": "lift", "category": "squat", "family": "pendulum_squat",
     "equipment": "plate_loaded", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Hack_Squat", "aliases": ("pendulum squat machine",
     "pendulum")},
    # Near entry: the hack squat machine, a squat with no bar on the back.
    {"key": "belt_squat", "name": "Belt Squat", "kind": "lift", "category": "squat", "family": "belt_squat",
     "equipment": "plate_loaded", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Hack_Squat", "aliases": ("belt squat machine", "hip belt squat")},
    {"key": "bodyweight_squat", "name": "Bodyweight Squat", "kind": "lift", "category": "squat",
     "family": "bodyweight_squat", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Bodyweight_Squat", "aliases": ("air squat", "free squat")},
    # Its entry holds a kettlebell.
    {"key": "pistol_squat", "name": "Pistol Squat", "kind": "lift", "category": "squat", "family": "pistol_squat",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings", "shoulders"),
     "muscle_source": "fedb_near", "source_entry": "Kettlebell_Pistol_Squat",
     "aliases": ("single leg squat", "one leg squat", "pistol")},
    # Its entry holds a plate. The weight here is what is added.
    {"key": "sissy_squat", "name": "Sissy Squat", "kind": "lift", "category": "squat", "family": "sissy_squat",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Weighted_Sissy_Squat",
     "aliases": ("weighted sissy squat", "bodyweight sissy squat")},
    # A knee extension with no machine. No entry of its own.
    {"key": "reverse_nordic_curl", "name": "Reverse Nordic Curl", "kind": "lift", "category": "squat",
     "family": "reverse_nordic_curl", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Leg_Extensions",
     "aliases": ("reverse nordic",)},
    # Near entry: the bodyweight squat, held. A set is seconds.
    {"key": "wall_sit", "name": "Wall Sit", "kind": "lift", "category": "squat", "family": "wall_sit",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "time"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Bodyweight_Squat", "aliases": ("wall squat",)},
    # Live name. Its entry holds a dumbbell in each hand, rear foot raised: one hand's weight, reps a leg.
    {"key": "bulgarian_split_squat", "name": "Bulgarian Split Squat", "kind": "lift", "category": "squat",
     "family": "bulgarian_split_squat", "equipment": "dumbbell", "load_type": "per_hand", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Split_Squat_with_Dumbbells", "aliases": ("bss",
     "dumbbell bulgarian split squat", "rear foot elevated split squat", "db bulgarian split squat", "bulgarian",
     "bulgarian lunge", "bulgarian squat")},
    {"key": "smith_bulgarian_split_squat", "name": "Smith Bulgarian Split Squat", "kind": "lift", "category": "squat",
     "family": "bulgarian_split_squat", "equipment": "smith", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Smith_Single-Leg_Split_Squat", "aliases": ("smith machine bulgarian split squat",
     "smith bulgarian")},
    # Its entry rests the back foot on a bench. Reps a leg.
    {"key": "barbell_bulgarian_split_squat", "name": "Barbell Bulgarian Split Squat", "kind": "lift",
     "category": "squat", "family": "bulgarian_split_squat", "equipment": "barbell", "load_type": "bar_total",
     "sides": "each", "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "One_Leg_Barbell_Squat", "aliases": ("barbell rear foot elevated split squat",
     "barbell bulgarian")},
    # Its entry has the back foot raised. Here both feet are on the floor.
    {"key": "dumbbell_split_squat", "name": "Dumbbell Split Squat", "kind": "lift", "category": "squat",
     "family": "dumbbell_split_squat", "equipment": "dumbbell", "load_type": "per_hand", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Split_Squat_with_Dumbbells",
     "aliases": ("db split squat", "stationary split squat")},
    # Its entry has the back foot raised and holds dumbbells.
    {"key": "barbell_split_squat", "name": "Barbell Split Squat", "kind": "lift", "category": "squat",
     "family": "dumbbell_split_squat", "equipment": "barbell", "load_type": "bar_total", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Split_Squat_with_Dumbbells", "aliases": ("bb split squat",)},
    # Its entry has the back foot raised and holds dumbbells.
    {"key": "bodyweight_split_squat", "name": "Bodyweight Split Squat", "kind": "lift", "category": "squat",
     "family": "dumbbell_split_squat", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Split_Squat_with_Dumbbells", "aliases": ("bw split squat",)},
    # Its entry has the back foot raised. Here both feet are on the floor.
    {"key": "smith_split_squat", "name": "Smith Split Squat", "kind": "lift", "category": "squat",
     "family": "dumbbell_split_squat", "equipment": "smith", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Smith_Single-Leg_Split_Squat", "aliases": ("smith machine split squat",)},
    # Live name. Its entry is the bodyweight lunge: added weight as plus. Reps a leg.
    {"key": "walking_lunge", "name": "Walking Lunge", "kind": "lift", "category": "squat", "family": "walking_lunge",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Bodyweight_Walking_Lunge", "aliases": ("bodyweight walking lunge",)},
    # Near entry: the bodyweight walking lunge. Reps a leg.
    {"key": "dumbbell_walking_lunge", "name": "Dumbbell Walking Lunge", "kind": "lift", "category": "squat",
     "family": "walking_lunge", "equipment": "dumbbell", "load_type": "per_hand", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Bodyweight_Walking_Lunge", "aliases": ("db walking lunge", "walking lunge with dumbbells")},
    # Reps a leg.
    {"key": "barbell_walking_lunge", "name": "Barbell Walking Lunge", "kind": "lift", "category": "squat",
     "family": "walking_lunge", "equipment": "barbell", "load_type": "bar_total", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Barbell_Walking_Lunge", "aliases": ("bb walking lunge",)},
    # Reps a leg.
    {"key": "dumbbell_lunge", "name": "Dumbbell Lunge", "kind": "lift", "category": "squat", "family": "dumbbell_lunge",
     "equipment": "dumbbell", "load_type": "per_hand", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Dumbbell_Lunges", "aliases": ("db lunge", "dumbbell forward lunge",
     "dumbbell static lunge")},
    # Reps a leg.
    {"key": "barbell_lunge", "name": "Barbell Lunge", "kind": "lift", "category": "squat", "family": "dumbbell_lunge",
     "equipment": "barbell", "load_type": "bar_total", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Barbell_Lunge",
     "aliases": ("barbell forward lunge", "barbell static lunge")},
    # Reps a leg.
    {"key": "dumbbell_reverse_lunge", "name": "Dumbbell Reverse Lunge", "kind": "lift", "category": "squat",
     "family": "dumbbell_reverse_lunge", "equipment": "dumbbell", "load_type": "per_hand", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Dumbbell_Rear_Lunge", "aliases": ("db reverse lunge", "dumbbell rear lunge",
     "step back lunge")},
    # Near entry: the dumbbell reverse lunge. Reps a leg.
    {"key": "barbell_reverse_lunge", "name": "Barbell Reverse Lunge", "kind": "lift", "category": "squat",
     "family": "dumbbell_reverse_lunge", "equipment": "barbell", "load_type": "bar_total", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Dumbbell_Rear_Lunge", "aliases": ("barbell rear lunge", "bb reverse lunge")},
    # Live name. Its entry holds a dumbbell in each hand: one hand's weight, 0 for none. Reps a leg.
    {"key": "step_up", "name": "Step-Up", "kind": "lift", "category": "squat", "family": "step_up",
     "equipment": "dumbbell", "load_type": "per_hand", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Dumbbell_Step_Ups",
     "aliases": ("dumbbell step-up", "db step up", "box step-up", "weighted step up")},
    # Reps a leg.
    {"key": "barbell_step_up", "name": "Barbell Step-Up", "kind": "lift", "category": "squat", "family": "step_up",
     "equipment": "barbell", "load_type": "bar_total", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Barbell_Step_Ups", "aliases": ("barbell box step up",
     "bb step up")},
    # Near entry: the kettlebell thruster; free-exercise-db has no barbell one.
    {"key": "thruster", "name": "Thruster", "kind": "lift", "category": "squat", "family": "thruster",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("quadriceps", "triceps"), "muscle_source": "fedb_near",
     "source_entry": "Kettlebell_Thruster", "aliases": ("barbell thruster", "bb thruster")},
    # Near entry: the kettlebell thruster.
    {"key": "dumbbell_thruster", "name": "Dumbbell Thruster", "kind": "lift", "category": "squat", "family": "thruster",
     "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("quadriceps", "triceps"), "muscle_source": "fedb_near",
     "source_entry": "Kettlebell_Thruster", "aliases": ("db thruster",)},
    {"key": "kettlebell_thruster", "name": "Kettlebell Thruster", "kind": "lift", "category": "squat",
     "family": "thruster", "equipment": "kettlebell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("quadriceps", "triceps"),
     "muscle_source": "fedb", "source_entry": "Kettlebell_Thruster",
     "aliases": ("kb thruster", "double kettlebell thruster")},
    {"key": "deadlift", "name": "Deadlift", "kind": "lift", "category": "hinge", "family": "deadlift",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lower back",), "secondary_muscles": ("calves", "forearms", "glutes", "hamstrings", "lats",
     "middle back", "quadriceps", "traps"), "muscle_source": "fedb", "source_entry": "Barbell_Deadlift",
     "aliases": ("barbell deadlift", "conventional deadlift", "bb deadlift", "dl")},
    {"key": "deficit_deadlift", "name": "Deficit Deadlift", "kind": "lift", "category": "hinge",
     "family": "deficit_deadlift", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lower back",),
     "secondary_muscles": ("forearms", "glutes", "hamstrings", "middle back", "quadriceps", "traps"),
     "muscle_source": "fedb", "source_entry": "Deficit_Deadlift",
     "aliases": ("deficit pull", "barbell deficit deadlift")},
    {"key": "trap_bar_deadlift", "name": "Trap Bar Deadlift", "kind": "lift", "category": "hinge", "family": "deadlift",
     "equipment": "trap_bar", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("glutes", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Trap_Bar_Deadlift", "aliases": ("hex bar deadlift", "trap bar dl", "hex bar dl")},
    # Near entry: the barbell deadlift.
    {"key": "dumbbell_deadlift", "name": "Dumbbell Deadlift", "kind": "lift", "category": "hinge", "family": "deadlift",
     "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lower back",), "secondary_muscles": ("calves", "forearms", "glutes", "hamstrings", "lats",
     "middle back", "quadriceps", "traps"), "muscle_source": "fedb_near", "source_entry": "Barbell_Deadlift",
     "aliases": ("db deadlift",)},
    # Near entry: the barbell deadlift. One kettlebell in both hands: its weight once.
    {"key": "kettlebell_deadlift", "name": "Kettlebell Deadlift", "kind": "lift", "category": "hinge",
     "family": "deadlift", "equipment": "kettlebell", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lower back",), "secondary_muscles": ("calves", "forearms",
     "glutes", "hamstrings", "lats", "middle back", "quadriceps", "traps"), "muscle_source": "fedb_near",
     "source_entry": "Barbell_Deadlift", "aliases": ("kb deadlift", "kettlebell sumo deadlift")},
    {"key": "sumo_deadlift", "name": "Sumo Deadlift", "kind": "lift", "category": "hinge", "family": "sumo_deadlift",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("adductors", "forearms", "glutes", "lower back",
     "middle back", "quadriceps", "traps"), "muscle_source": "fedb", "source_entry": "Sumo_Deadlift",
     "aliases": ("barbell sumo deadlift", "sumo dl", "sumo", "sumo pull")},
    {"key": "rack_pull", "name": "Rack Pull", "kind": "lift", "category": "hinge", "family": "rack_pull",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lower back",), "secondary_muscles": ("forearms", "glutes", "hamstrings", "traps"),
     "muscle_source": "fedb", "source_entry": "Rack_Pulls", "aliases": ("block pull", "rack deadlift")},
    {"key": "romanian_deadlift", "name": "Romanian Deadlift", "kind": "lift", "category": "hinge",
     "family": "romanian_deadlift", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",),
     "secondary_muscles": ("calves", "glutes", "lower back"), "muscle_source": "fedb",
     "source_entry": "Romanian_Deadlift", "aliases": ("barbell romanian deadlift", "barbell rdl", "bb rdl",
     "bb romanian deadlift")},
    # Live name. Its entry is the stiff-legged dumbbell deadlift.
    {"key": "dumbbell_romanian_deadlift", "name": "Dumbbell Romanian Deadlift", "kind": "lift", "category": "hinge",
     "family": "romanian_deadlift", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("glutes", "lower back"),
     "muscle_source": "fedb", "source_entry": "Stiff-Legged_Dumbbell_Deadlift", "aliases": ("dumbbell rdl", "db rdl",
     "dumbbell stiff leg deadlift", "db stiff leg deadlift", "db romanian deadlift")},
    # Near entry: the Smith stiff-legged deadlift.
    {"key": "smith_romanian_deadlift", "name": "Smith Romanian Deadlift", "kind": "lift", "category": "hinge",
     "family": "romanian_deadlift", "equipment": "smith", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("glutes", "lower back"),
     "muscle_source": "fedb_near", "source_entry": "Smith_Machine_Stiff-Legged_Deadlift", "aliases": ("smith rdl",
     "smith machine rdl", "smith machine romanian deadlift")},
    # Near entry: the barbell Romanian deadlift. One kettlebell in both hands: its weight once.
    {"key": "kettlebell_romanian_deadlift", "name": "Kettlebell Romanian Deadlift", "kind": "lift", "category": "hinge",
     "family": "romanian_deadlift", "equipment": "kettlebell", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",),
     "secondary_muscles": ("calves", "glutes", "lower back"), "muscle_source": "fedb_near",
     "source_entry": "Romanian_Deadlift", "aliases": ("kettlebell rdl", "kb rdl", "kb romanian deadlift")},
    {"key": "stiff_leg_deadlift", "name": "Stiff-Leg Deadlift", "kind": "lift", "category": "hinge",
     "family": "stiff_leg_deadlift", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("glutes", "lower back"),
     "muscle_source": "fedb", "source_entry": "Stiff-Legged_Barbell_Deadlift", "aliases": ("sldl",
     "stiff legged deadlift", "barbell stiff leg deadlift", "straight leg deadlift")},
    # Near entry: the one-legged kettlebell deadlift. One dumbbell, reps a leg.
    {"key": "single_leg_dumbbell_romanian_deadlift", "name": "Single-Leg Dumbbell Romanian Deadlift", "kind": "lift",
     "category": "hinge", "family": "single_leg_dumbbell_romanian_deadlift", "equipment": "dumbbell",
     "load_type": "single", "sides": "each", "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",),
     "secondary_muscles": ("glutes", "lower back"), "muscle_source": "fedb_near",
     "source_entry": "Kettlebell_One-Legged_Deadlift", "aliases": ("single leg rdl", "single leg dumbbell rdl",
     "one leg rdl", "single leg romanian deadlift", "single leg deadlift")},
    # Reps a leg.
    {"key": "single_leg_kettlebell_romanian_deadlift", "name": "Single-Leg Kettlebell Romanian Deadlift",
     "kind": "lift", "category": "hinge", "family": "single_leg_dumbbell_romanian_deadlift", "equipment": "kettlebell",
     "load_type": "single", "sides": "each", "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",),
     "secondary_muscles": ("glutes", "lower back"), "muscle_source": "fedb",
     "source_entry": "Kettlebell_One-Legged_Deadlift", "aliases": ("single leg kettlebell deadlift",
     "single leg kb rdl", "kettlebell single leg deadlift")},
    {"key": "good_morning", "name": "Good Morning", "kind": "lift", "category": "hinge", "family": "good_morning",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("abdominals", "glutes", "lower back"),
     "muscle_source": "fedb", "source_entry": "Good_Morning", "aliases": ("barbell good morning",)},
    {"key": "hip_thrust", "name": "Hip Thrust", "kind": "lift", "category": "hinge", "family": "hip_thrust",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("glutes",), "secondary_muscles": ("calves", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Barbell_Hip_Thrust", "aliases": ("barbell hip thrust", "bb hip thrust", "glute thrust",
     "hip thruster")},
    # Near entry: the barbell hip thrust.
    {"key": "smith_hip_thrust", "name": "Smith Hip Thrust", "kind": "lift", "category": "hinge", "family": "hip_thrust",
     "equipment": "smith", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("glutes",), "secondary_muscles": ("calves", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Barbell_Hip_Thrust", "aliases": ("smith machine hip thrust",)},
    # Near entry: the barbell hip thrust.
    {"key": "plate_loaded_hip_thrust", "name": "Plate-Loaded Hip Thrust", "kind": "lift", "category": "hinge",
     "family": "hip_thrust", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("glutes",), "secondary_muscles": ("calves", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Barbell_Hip_Thrust", "aliases": ("hip thrust machine",
     "machine hip thrust", "glute drive", "glute drive machine", "booty builder")},
    # Near entry: the barbell hip thrust. One dumbbell on the hips: its weight once.
    {"key": "dumbbell_hip_thrust", "name": "Dumbbell Hip Thrust", "kind": "lift", "category": "hinge",
     "family": "hip_thrust", "equipment": "dumbbell", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("glutes",), "secondary_muscles": ("calves", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Barbell_Hip_Thrust", "aliases": ("db hip thrust",)},
    # Live name. Its entry is the barbell glute bridge: bar and plates, 0 for none.
    {"key": "glute_bridge", "name": "Glute Bridge", "kind": "lift", "category": "hinge", "family": "glute_bridge",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("glutes",), "secondary_muscles": ("calves", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Barbell_Glute_Bridge", "aliases": ("barbell glute bridge", "hip bridge",
     "bodyweight glute bridge")},
    # Reps a leg.
    {"key": "single_leg_glute_bridge", "name": "Single-Leg Glute Bridge", "kind": "lift", "category": "hinge",
     "family": "single_leg_glute_bridge", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("glutes",), "secondary_muscles": ("hamstrings",),
     "muscle_source": "fedb", "source_entry": "Single_Leg_Glute_Bridge",
     "aliases": ("one leg glute bridge", "single leg hip bridge")},
    # Live name. Near entry: the one-arm swing, its contract entry. One kettlebell in both hands: its weight once.
    {"key": "kettlebell_swing", "name": "Kettlebell Swing", "kind": "lift", "category": "hinge",
     "family": "kettlebell_swing", "equipment": "kettlebell", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes",
     "lower back", "shoulders"), "muscle_source": "fedb_near", "source_entry": "One-Arm_Kettlebell_Swings",
     "aliases": ("kb swing", "russian kettlebell swing", "two hand kettlebell swing", "american kettlebell swing",
     "dumbbell swing", "russian swing", "swing")},
    # Its entry is the one-arm swing; it has no instructions to read. Reps an arm.
    {"key": "single_arm_kettlebell_swing", "name": "Single-Arm Kettlebell Swing", "kind": "lift", "category": "hinge",
     "family": "single_arm_kettlebell_swing", "equipment": "kettlebell", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes",
     "lower back", "shoulders"), "muscle_source": "fedb", "source_entry": "One-Arm_Kettlebell_Swings",
     "aliases": ("one arm kettlebell swing", "one arm kb swing", "one arm swing")},
    {"key": "cable_pull_through", "name": "Cable Pull-Through", "kind": "lift", "category": "hinge",
     "family": "cable_pull_through", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("glutes",), "secondary_muscles": ("hamstrings", "lower back"),
     "muscle_source": "fedb", "source_entry": "Pull_Through", "aliases": ("pull-through", "glute pull through",
     "rope pull through")},
    # On a hyperextension bench: added weight as plus, such as a plate held.
    {"key": "back_extension", "name": "Back Extension", "kind": "lift", "category": "hinge", "family": "back_extension",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lower back",), "secondary_muscles": ("glutes", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Hyperextensions_Back_Extensions", "aliases": ("hyperextension", "45 degree back extension",
     "roman chair back extension", "back hyperextension", "45 degree hyperextension",
     "back extension hyperextension", "hyper")},
    # Near entry: the bench back extension.
    {"key": "machine_back_extension", "name": "Machine Back Extension", "kind": "lift", "category": "hinge",
     "family": "machine_back_extension", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lower back",), "secondary_muscles": ("glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Hyperextensions_Back_Extensions",
     "aliases": ("back extension machine", "lower back machine", "seated back extension")},
    {"key": "reverse_hyperextension", "name": "Reverse Hyperextension", "kind": "lift", "category": "hinge",
     "family": "reverse_hyperextension", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes"),
     "muscle_source": "fedb", "source_entry": "Reverse_Hyperextension",
     "aliases": ("reverse hyper", "reverse hyper machine")},
    {"key": "power_clean", "name": "Power Clean", "kind": "lift", "category": "hinge", "family": "power_clean",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "forearms", "glutes", "lower back",
     "middle back", "quadriceps", "shoulders", "traps", "triceps"), "muscle_source": "fedb",
     "source_entry": "Power_Clean", "aliases": ("barbell power clean",)},
    {"key": "barbell_clean_pull", "name": "Barbell Clean Pull", "kind": "lift", "category": "hinge",
     "family": "barbell_clean_pull", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("forearms", "glutes", "hamstrings", "lower back", "traps"), "muscle_source": "fedb",
     "source_entry": "Clean_Pull", "aliases": ("clean pull",)},
    {"key": "tire_flip", "name": "Tire Flip", "kind": "lift", "category": "hinge", "family": "tire_flip",
     "equipment": "other", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "chest", "forearms", "glutes", "hamstrings", "lower back", "shoulders", "traps",
        "triceps"), "muscle_source": "fedb", "source_entry": "Tire_Flip", "aliases": ("tyre flip",)},
    {"key": "clean", "name": "Clean", "kind": "lift", "category": "hinge", "family": "clean", "equipment": "barbell",
     "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",),
     "secondary_muscles": ("calves", "forearms", "glutes", "lower back", "quadriceps", "shoulders", "traps"),
     "muscle_source": "fedb", "source_entry": "Clean", "aliases": ("squat clean", "full clean", "barbell clean")},
    {"key": "hang_clean", "name": "Hang Clean", "kind": "lift", "category": "hinge", "family": "hang_clean",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "forearms", "glutes", "hamstrings",
     "lower back", "shoulders", "traps"), "muscle_source": "fedb", "source_entry": "Hang_Clean",
     "aliases": ("barbell hang clean", "hang squat clean")},
    {"key": "clean_and_jerk", "name": "Clean and Jerk", "kind": "lift", "category": "hinge", "family": "clean_and_jerk",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("abdominals", "glutes", "hamstrings", "lower back",
     "quadriceps", "traps", "triceps"), "muscle_source": "fedb", "source_entry": "Clean_and_Jerk",
     "aliases": ("c and j",)},
    {"key": "snatch", "name": "Snatch", "kind": "lift", "category": "hinge", "family": "snatch", "equipment": "barbell",
     "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("biceps", "glutes", "hamstrings", "lower back", "shoulders", "traps", "triceps"),
     "muscle_source": "fedb", "source_entry": "Snatch", "aliases": ("squat snatch", "full snatch")},
    {"key": "power_snatch", "name": "Power Snatch", "kind": "lift", "category": "hinge", "family": "power_snatch",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes", "lower back", "quadriceps",
     "shoulders", "traps", "triceps"), "muscle_source": "fedb", "source_entry": "Power_Snatch", "aliases": ()},
    # One kettlebell, reps an arm.
    {"key": "kettlebell_clean", "name": "Kettlebell Clean", "kind": "lift", "category": "hinge",
     "family": "kettlebell_clean", "equipment": "kettlebell", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("glutes", "lower back",
     "shoulders", "traps"), "muscle_source": "fedb", "source_entry": "One-Arm_Kettlebell_Clean",
     "aliases": ("kb clean", "one arm kettlebell clean")},
    # One kettlebell, reps an arm.
    {"key": "kettlebell_snatch", "name": "Kettlebell Snatch", "kind": "lift", "category": "hinge",
     "family": "kettlebell_snatch", "equipment": "kettlebell", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("calves", "glutes",
     "hamstrings", "lower back", "traps", "triceps"), "muscle_source": "fedb",
     "source_entry": "One-Arm_Kettlebell_Snatch", "aliases": ("kb snatch", "one arm kettlebell snatch")},
    {"key": "kettlebell_sumo_high_pull", "name": "Kettlebell Sumo High Pull", "kind": "lift", "category": "hinge",
     "family": "kettlebell_sumo_high_pull", "equipment": "kettlebell", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("traps",), "secondary_muscles": ("adductors", "glutes",
     "hamstrings", "quadriceps", "shoulders"), "muscle_source": "fedb", "source_entry": "Kettlebell_Sumo_High_Pull",
     "aliases": ("kb high pull", "kettlebell high pull", "sumo high pull", "sdhp", "sumo deadlift high pull")},
    {"key": "overhead_press", "name": "Overhead Press", "kind": "lift", "category": "push", "family": "overhead_press",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",), "muscle_source": "fedb",
     "source_entry": "Standing_Military_Press", "aliases": ("ohp", "military press", "barbell overhead press",
     "standing press", "barbell shoulder press", "strict press", "standing barbell press", "bb overhead press",
     "bb shoulder press", "standing overhead press")},
    # Its entry sits on a bench. A Z press sits on the floor.
    {"key": "barbell_z_press", "name": "Barbell Z Press", "kind": "lift", "category": "push",
     "family": "barbell_z_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb_near", "source_entry": "Seated_Barbell_Military_Press",
     "aliases": ("z press", "bb z press")},
    {"key": "barbell_bradford_press", "name": "Barbell Bradford Press", "kind": "lift", "category": "push",
     "family": "barbell_bradford_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Bradford_Rocky_Presses",
     "aliases": ("bradford press", "rocky press", "bradford rocky press")},
    {"key": "dumbbell_cuban_press", "name": "Dumbbell Cuban Press", "kind": "lift", "category": "push",
     "family": "dumbbell_cuban_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("traps",),
     "muscle_source": "fedb", "source_entry": "Cuban_Press", "aliases": ("cuban press", "db cuban press",
     "cuban rotation press")},
    # Live name. Its entry is seated; standing takes the same lift.
    {"key": "dumbbell_shoulder_press", "name": "Dumbbell Shoulder Press", "kind": "lift", "category": "push",
     "family": "overhead_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Dumbbell_Shoulder_Press", "aliases": ("db shoulder press",
     "seated dumbbell press", "seated dumbbell shoulder press", "dumbbell overhead press", "standing dumbbell press",
     "db overhead press", "seated dumbbell overhead press", "standing dumbbell overhead press",
     "standing dumbbell shoulder press")},
    {"key": "smith_shoulder_press", "name": "Smith Shoulder Press", "kind": "lift", "category": "push",
     "family": "overhead_press", "equipment": "smith", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Smith_Machine_Overhead_Shoulder_Press",
     "aliases": ("smith machine shoulder press", "smith overhead press", "smith machine overhead press",
     "smith military press", "seated smith machine shoulder press")},
    {"key": "machine_shoulder_press", "name": "Machine Shoulder Press", "kind": "lift", "category": "push",
     "family": "overhead_press", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Machine_Shoulder_Military_Press", "aliases": ("shoulder press machine",
     "seated machine shoulder press", "machine overhead press")},
    {"key": "plate_loaded_shoulder_press", "name": "Plate-Loaded Shoulder Press", "kind": "lift", "category": "push",
     "family": "overhead_press", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Leverage_Shoulder_Press", "aliases": ("hammer strength shoulder press",
     "iso-lateral shoulder press",
     "leverage shoulder press",
     "plate loaded overhead press", "machine plates shoulder press")},
    {"key": "kettlebell_overhead_press", "name": "Kettlebell Overhead Press", "kind": "lift", "category": "push",
     "family": "overhead_press", "equipment": "kettlebell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Two-Arm_Kettlebell_Military_Press", "aliases": ("kettlebell press",
     "kb press", "double kettlebell press", "kettlebell shoulder press", "kb overhead press", "kb shoulder press")},
    {"key": "dumbbell_arnold_press", "name": "Dumbbell Arnold Press", "kind": "lift", "category": "push",
     "family": "dumbbell_arnold_press", "compare_with": "overhead_press", "equipment": "dumbbell",
     "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("shoulders",),
     "secondary_muscles": ("triceps",), "muscle_source": "fedb", "source_entry": "Arnold_Dumbbell_Press",
     "aliases": ("arnold press", "arnold dumbbell press", "arnold", "seated arnold press",
     "standing arnold press")},
    {"key": "push_press", "name": "Push Press", "kind": "lift", "category": "push", "family": "push_press",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("quadriceps", "triceps"), "muscle_source": "fedb",
     "source_entry": "Push_Press", "aliases": ("barbell push press",)},
    # Near entry: the power jerk, which most gyms call a push jerk.
    {"key": "push_jerk", "name": "Push Jerk", "kind": "lift", "category": "push", "family": "push_jerk",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("abdominals", "calves", "glutes", "hamstrings",
     "shoulders", "triceps"), "muscle_source": "fedb_near", "source_entry": "Power_Jerk", "aliases": ("power jerk",)},
    {"key": "split_jerk", "name": "Split Jerk", "kind": "lift", "category": "push", "family": "split_jerk",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("glutes", "hamstrings", "shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Split_Jerk", "aliases": ("barbell split jerk",)},
    # Near entry: the one-arm linear jammer, a landmine press. Reps an arm.
    {"key": "landmine_press", "name": "Landmine Press", "kind": "lift", "category": "push", "family": "landmine_press",
     "equipment": "landmine", "load_type": "single", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("chest", "triceps"), "muscle_source": "fedb_near",
     "source_entry": "Single-Arm_Linear_Jammer", "aliases": ("single arm landmine press", "one arm landmine press",
     "half kneeling landmine press")},
    {"key": "push_up", "name": "Push-Up", "kind": "lift", "category": "push", "family": "push_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"), "muscle_source": "fedb",
     "source_entry": "Pushups", "aliases": ("press-up", "weighted push-up", "standard push up")},
    {"key": "incline_push_up", "name": "Incline Push-Up", "kind": "lift", "category": "push",
     "family": "incline_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Incline_Push-Up",
     "aliases": ("hands elevated push-up", "incline press-up", "elevated push up")},
    {"key": "decline_push_up", "name": "Decline Push-Up", "kind": "lift", "category": "push",
     "family": "decline_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Decline_Push-Up",
     "aliases": ("feet elevated push-up", "decline press-up")},
    {"key": "close_grip_push_up", "name": "Close-Grip Push-Up", "kind": "lift", "category": "push",
     "family": "close_grip_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Push-Ups_-_Close_Triceps_Position", "aliases": ("diamond push-up",
     "triangle push-up", "narrow push-up", "triceps push-up")},
    # Its entry has the hands on the floor. Here they are raised.
    {"key": "deficit_push_up", "name": "Deficit Push-Up", "kind": "lift", "category": "push",
     "family": "deficit_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb_near", "source_entry": "Pushups", "aliases": ("push up on handles", "deep push up")},
    {"key": "handstand_push_up", "name": "Handstand Push-Up", "kind": "lift", "category": "push",
     "family": "handstand_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Handstand_Push-Ups", "aliases": ("hspu", "wall handstand push-up")},
    {"key": "dip", "name": "Dip", "kind": "lift", "category": "push", "family": "dip", "equipment": "bodyweight",
     "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("triceps",),
     "secondary_muscles": ("chest", "shoulders"), "muscle_source": "fedb", "source_entry": "Parallel_Bar_Dip",
     "aliases": ("parallel bar dip", "weighted dip", "chest dip", "triceps dip", "bar dip")},
    # Near entry: the parallel bar dip. The help on the stack, sent as minus.
    {"key": "assisted_dip", "name": "Assisted Dip", "kind": "lift", "category": "push", "family": "dip",
     "equipment": "machine", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"), "muscle_source": "fedb_near",
     "source_entry": "Parallel_Bar_Dip", "aliases": ("assisted dip machine", "machine assisted dip",
     "assisted triceps dip")},
    {"key": "bench_dip", "name": "Bench Dip", "kind": "lift", "category": "push", "family": "bench_dip",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Bench_Dips", "aliases": ("chair dip",)},
    {"key": "machine_dip", "name": "Machine Dip", "kind": "lift", "category": "push", "family": "machine_dip",
     "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Dip_Machine", "aliases": ("seated dip machine", "dip machine", "triceps dip machine")},
    {"key": "pull_up", "name": "Pull-Up", "kind": "lift", "category": "pull", "family": "pull_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "middle back"), "muscle_source": "fedb",
     "source_entry": "Pullups", "aliases": ("weighted pull-up", "wide grip pull-up", "overhand pull-up",
     "strict pull up")},
    # Near entry: the pull-up. The help on the stack, sent as minus.
    {"key": "assisted_pull_up", "name": "Assisted Pull-Up", "kind": "lift", "category": "pull", "family": "pull_up",
     "equipment": "machine", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "middle back"), "muscle_source": "fedb_near",
     "source_entry": "Pullups", "aliases": ("assisted pull-up machine", "machine assisted pull-up", "assisted chin-up",
     "gravitron", "machine pull-up")},
    # No weight: the band goes in the notes.
    {"key": "band_assisted_pull_up", "name": "Band-Assisted Pull-Up", "kind": "lift", "category": "pull",
     "family": "pull_up", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("lats",), "secondary_muscles": ("abdominals", "forearms", "middle back"),
     "muscle_source": "fedb", "source_entry": "Band_Assisted_Pull-Up", "aliases": ("banded pull-up",
     "resistance band pull-up", "band pull-up")},
    {"key": "chin_up", "name": "Chin-Up", "kind": "lift", "category": "pull", "family": "chin_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "forearms", "middle back"), "muscle_source": "fedb",
     "source_entry": "Chin-Up", "aliases": ("underhand pull-up", "weighted chin-up")},
    # Near entry: the V-bar pull-up.
    {"key": "neutral_grip_pull_up", "name": "Neutral-Grip Pull-Up", "kind": "lift", "category": "pull",
     "family": "neutral_grip_pull_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lats",),
     "secondary_muscles": ("biceps", "middle back", "shoulders"), "muscle_source": "fedb_near",
     "source_entry": "V-Bar_Pullup", "aliases": ("hammer grip pull-up", "parallel grip pull-up")},
    {"key": "muscle_up", "name": "Muscle-Up", "kind": "lift", "category": "pull", "family": "muscle_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lats",), "secondary_muscles": ("abdominals", "biceps", "forearms", "middle back", "shoulders",
     "traps", "triceps"), "muscle_source": "fedb", "source_entry": "Muscle_Up", "aliases": ("bar muscle-up",)},
    # No entry. A set is seconds. Forearms 1, lats 0.5: the owner's pick.
    {"key": "dead_hang", "name": "Dead Hang", "kind": "lift", "category": "pull", "family": "dead_hang",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "time"),
     "primary_muscles": ("forearms",), "secondary_muscles": ("lats",), "muscle_source": "ours", "source_entry": None,
     "aliases": ("bar hang", "hang from the bar", "hang")},
    # Live name. Its entry is the wide-grip pulldown on a cable stack.
    {"key": "lat_pulldown", "name": "Lat Pulldown", "kind": "lift", "category": "pull", "family": "lat_pulldown",
     "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "middle back", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Wide-Grip_Lat_Pulldown", "aliases": ("wide grip lat pulldown", "lat pull", "cable lat pulldown",
     "wide grip pulldown", "front lat pulldown", "lat machine", "lat pulldown machine")},
    # Near entry: the cable lat pulldown.
    {"key": "plate_loaded_lat_pulldown", "name": "Plate-Loaded Lat Pulldown", "kind": "lift", "category": "pull",
     "family": "lat_pulldown", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lats",),
     "secondary_muscles": ("biceps", "middle back", "shoulders"), "muscle_source": "fedb_near",
     "source_entry": "Wide-Grip_Lat_Pulldown", "aliases": ("hammer strength pulldown", "iso-lateral pulldown",
     "plate loaded pulldown")},
    {"key": "close_grip_lat_pulldown", "name": "Close-Grip Lat Pulldown", "kind": "lift", "category": "pull",
     "family": "close_grip_lat_pulldown", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lats",),
     "secondary_muscles": ("biceps", "middle back", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Close-Grip_Front_Lat_Pulldown", "aliases": ("close grip pulldown", "v-bar pulldown",
     "narrow grip pulldown",
     "neutral grip pulldown", "neutral grip lat pulldown")},
    {"key": "reverse_grip_lat_pulldown", "name": "Reverse-Grip Lat Pulldown", "kind": "lift", "category": "pull",
     "family": "reverse_grip_lat_pulldown", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lats",),
     "secondary_muscles": ("biceps", "middle back", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Underhand_Cable_Pulldowns", "aliases": ("underhand pulldown", "reverse grip pulldown",
     "supinated pulldown")},
    # Reps an arm.
    {"key": "single_arm_lat_pulldown", "name": "Single-Arm Lat Pulldown", "kind": "lift", "category": "pull",
     "family": "single_arm_lat_pulldown", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "middle back"),
     "muscle_source": "fedb", "source_entry": "One_Arm_Lat_Pulldown",
     "aliases": ("one arm lat pulldown", "single arm pulldown", "unilateral lat pulldown")},
    {"key": "straight_arm_pulldown", "name": "Straight-Arm Pulldown", "kind": "lift", "category": "pull",
     "family": "straight_arm_pulldown", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lats",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Straight-Arm_Pulldown", "aliases": ("straight arm lat pulldown", "lat prayer", "cable pullover",
     "rope straight arm pulldown", "lat pushdown", "stiff arm pulldown")},
    {"key": "barbell_row", "name": "Barbell Row", "kind": "lift", "category": "pull", "family": "barbell_row",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Bent_Over_Barbell_Row", "aliases": ("bent-over barbell row", "bb row", "pendlay row",
     "barbell bent over row", "bb bent over row")},
    {"key": "bent_over_dumbbell_row", "name": "Bent-Over Dumbbell Row", "kind": "lift", "category": "pull",
     "family": "barbell_row", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",),
     "secondary_muscles": ("biceps", "lats", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Bent_Over_Two-Dumbbell_Row", "aliases": ("two arm dumbbell row", "dumbbell bent over row",
     "db bent over row", "double dumbbell row")},
    {"key": "smith_row", "name": "Smith Row", "kind": "lift", "category": "pull", "family": "barbell_row",
     "equipment": "smith", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Smith_Machine_Bent_Over_Row", "aliases": ("smith machine row", "smith bent over row",
     "smith machine bent over row")},
    {"key": "reverse_grip_barbell_row", "name": "Reverse-Grip Barbell Row", "kind": "lift", "category": "pull",
     "family": "reverse_grip_barbell_row", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",),
     "secondary_muscles": ("biceps", "lats", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Reverse_Grip_Bent-Over_Rows", "aliases": ("underhand barbell row", "yates row",
     "reverse grip bent over row")},
    # Live name. Its entry is the one-arm row on a bench: one dumbbell, reps an arm.
    {"key": "dumbbell_row", "name": "Dumbbell Row", "kind": "lift", "category": "pull", "family": "dumbbell_row",
     "equipment": "dumbbell", "load_type": "single", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats", "shoulders"), "muscle_source": "fedb",
     "source_entry": "One-Arm_Dumbbell_Row", "aliases": ("one arm dumbbell row", "single arm dumbbell row", "db row",
     "bench dumbbell row",
     "kroc row", "bent over single arm dumbbell row", "db single arm row", "dumbbell single arm row")},
    # Reps an arm.
    {"key": "kettlebell_row", "name": "Kettlebell Row", "kind": "lift", "category": "pull", "family": "dumbbell_row",
     "equipment": "kettlebell", "load_type": "single", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats"), "muscle_source": "fedb",
     "source_entry": "One-Arm_Kettlebell_Row", "aliases": ("one arm kettlebell row", "kb row",
     "bent over kettlebell row", "kb single arm row", "kettlebell single arm row")},
    # Its entry holds both bells off the floor. Here one stays down. The weight is one bell's.
    {"key": "kettlebell_gorilla_row", "name": "Kettlebell Gorilla Row", "kind": "lift", "category": "pull",
     "family": "kettlebell_gorilla_row", "equipment": "kettlebell", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats"),
     "muscle_source": "fedb_near", "source_entry": "Alternating_Kettlebell_Row",
     "aliases": ("gorilla row", "kb gorilla row")},
    # Reps an arm.
    {"key": "single_arm_cable_row", "name": "Single-Arm Cable Row", "kind": "lift", "category": "pull",
     "family": "dumbbell_row", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",),
     "secondary_muscles": ("biceps", "lats", "traps"), "muscle_source": "fedb",
     "source_entry": "Seated_One-arm_Cable_Pulley_Rows", "aliases": ("one arm cable row",
     "seated one arm cable row", "cable single arm row")},
    {"key": "seated_cable_row", "name": "Seated Cable Row", "kind": "lift", "category": "pull",
     "family": "seated_cable_row", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",),
     "secondary_muscles": ("biceps", "lats", "shoulders"), "muscle_source": "fedb", "source_entry": "Seated_Cable_Rows",
     "aliases": ("cable row", "low row", "close grip cable row", "cable seated row", "close grip seated cable row",
     "close grip seated row", "seated pulley row", "v-bar cable row")},
    {"key": "chest_supported_dumbbell_row", "name": "Chest-Supported Dumbbell Row", "kind": "lift", "category": "pull",
     "family": "chest_supported_dumbbell_row", "compare_with": "barbell_row", "equipment": "dumbbell",
     "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("middle back",),
     "secondary_muscles": ("biceps", "forearms", "lats", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Dumbbell_Incline_Row", "aliases": ("incline dumbbell row", "chest supported db row",
     "seal row dumbbell", "dumbbell chest supported row", "db chest supported row", "incline bench dumbbell row",
     "prone dumbbell row")},
    # Near entry: the plate-loaded iso row. The selector row has none.
    {"key": "machine_row", "name": "Machine Row", "kind": "lift", "category": "pull",
     "family": "chest_supported_dumbbell_row", "compare_with": "barbell_row", "equipment": "machine",
     "load_type": "single", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("lats",),
     "secondary_muscles": ("biceps", "middle back"), "muscle_source": "fedb_near", "source_entry": "Leverage_Iso_Row",
     "aliases": ("seated row machine", "chest supported machine row", "machine chest supported row",
     "machine seated row", "selectorized row")},
    {"key": "plate_loaded_row", "name": "Plate-Loaded Row", "kind": "lift", "category": "pull",
     "family": "chest_supported_dumbbell_row", "compare_with": "barbell_row", "equipment": "plate_loaded",
     "load_type": "single", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("lats",),
     "secondary_muscles": ("biceps", "middle back"), "muscle_source": "fedb", "source_entry": "Leverage_Iso_Row",
     "aliases": ("hammer strength row", "iso-lateral row", "plate loaded seated row",
     "leverage iso row",
     "plate loaded chest supported row", "dy row")},
    {"key": "plate_loaded_high_row", "name": "Plate-Loaded High Row", "kind": "lift", "category": "pull",
     "family": "plate_loaded_high_row", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",), "secondary_muscles": ("lats",),
     "muscle_source": "fedb", "source_entry": "Leverage_High_Row", "aliases": ("hammer strength high row",
     "high row machine", "iso-lateral high row")},
    # A bar in a landmine: the plates as said.
    {"key": "t_bar_row", "name": "T-Bar Row", "kind": "lift", "category": "pull", "family": "t_bar_row",
     "equipment": "landmine", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats"), "muscle_source": "fedb",
     "source_entry": "T-Bar_Row_with_Handle", "aliases": ("landmine row", "t bar")},
    {"key": "chest_supported_t_bar_row", "name": "Chest-Supported T-Bar Row", "kind": "lift", "category": "pull",
     "family": "chest_supported_t_bar_row", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats"),
     "muscle_source": "fedb", "source_entry": "Lying_T-Bar_Row", "aliases": ("lying t-bar row", "t-bar row machine")},
    # Its entry stands astride the bar. A Meadows row stands beside its end.
    {"key": "landmine_meadows_row", "name": "Landmine Meadows Row", "kind": "lift", "category": "pull",
     "family": "landmine_meadows_row", "equipment": "landmine", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",),
     "secondary_muscles": ("biceps", "lats", "lower back", "traps"), "muscle_source": "fedb_near",
     "source_entry": "Bent_Over_One-Arm_Long_Bar_Row", "aliases": ("meadows row",)},
    # Its entry uses a cambered bar.
    {"key": "barbell_seal_row", "name": "Barbell Seal Row", "kind": "lift", "category": "pull",
     "family": "barbell_seal_row", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("middle back",),
     "secondary_muscles": ("biceps", "lats", "traps"), "muscle_source": "fedb_near",
     "source_entry": "Lying_Cambered_Barbell_Row", "aliases": ("seal row", "lying barbell row", "bench pull")},
    {"key": "inverted_row", "name": "Inverted Row", "kind": "lift", "category": "pull", "family": "inverted_row",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("middle back",), "secondary_muscles": ("lats",), "muscle_source": "fedb",
     "source_entry": "Inverted_Row", "aliases": ("bodyweight row", "australian pull-up", "body row")},
    # On straps or rings.
    {"key": "suspension_row", "name": "Suspension Row", "kind": "lift", "category": "pull", "family": "suspension_row",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats"), "muscle_source": "fedb",
     "source_entry": "Suspended_Row", "aliases": ("trx row", "ring row")},
    {"key": "face_pull", "name": "Face Pull", "kind": "lift", "category": "pull", "family": "face_pull",
     "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("middle back",), "muscle_source": "fedb",
     "source_entry": "Face_Pull", "aliases": ("cable face pull", "rope face pull")},
    {"key": "barbell_upright_row", "name": "Barbell Upright Row", "kind": "lift", "category": "pull",
     "family": "barbell_upright_row", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("traps",),
     "muscle_source": "fedb", "source_entry": "Upright_Barbell_Row", "aliases": ("bb upright row",)},
    {"key": "dumbbell_upright_row", "name": "Dumbbell Upright Row", "kind": "lift", "category": "pull",
     "family": "barbell_upright_row", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("traps",), "secondary_muscles": ("biceps", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Standing_Dumbbell_Upright_Row", "aliases": ("db upright row",)},
    {"key": "cable_upright_row", "name": "Cable Upright Row", "kind": "lift", "category": "pull",
     "family": "barbell_upright_row", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("traps",), "secondary_muscles": ("shoulders",),
     "muscle_source": "fedb", "source_entry": "Upright_Cable_Row", "aliases": ()},
    {"key": "smith_upright_row", "name": "Smith Upright Row", "kind": "lift", "category": "pull",
     "family": "barbell_upright_row", "equipment": "smith", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("traps",),
     "secondary_muscles": ("biceps", "middle back", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Smith_Machine_Upright_Row", "aliases": ("smith machine upright row",)},
    # Live name. One hand's weight, dumbbells or handles. A set is metres.
    {"key": "farmers_carry", "name": "Farmer's Carry", "kind": "lift", "category": "carry", "family": "farmers_carry",
     "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures": ("weight", "distance", "time"),
     "primary_muscles": ("forearms",), "secondary_muscles": ("abdominals", "glutes", "hamstrings", "lower back",
     "quadriceps", "traps"), "muscle_source": "fedb", "source_entry": "Farmers_Walk", "aliases": ("farmers walk",
     "dumbbell farmers carry", "farmers handles carry", "kettlebell farmers carry")},
    # Live name. Near entry: the farmer's walk, one side. Live today with no muscles.
    {"key": "suitcase_carry", "name": "Suitcase Carry", "kind": "lift", "category": "carry", "family": "suitcase_carry",
     "equipment": "dumbbell", "load_type": "single", "sides": "each", "measures": ("weight", "distance", "time"),
     "primary_muscles": ("forearms",), "secondary_muscles": ("abdominals", "glutes", "hamstrings", "lower back",
     "quadriceps", "traps"), "muscle_source": "fedb_near", "source_entry": "Farmers_Walk", "aliases": ("suitcase walk",
     "one arm farmers carry", "single arm farmers walk")},
    # The plates on the sled, as said. A set is metres.
    {"key": "sled_push", "name": "Sled Push", "kind": "lift", "category": "carry", "family": "sled_push",
     "equipment": "sled", "load_type": "single", "sides": "both", "measures": ("weight", "distance", "time"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "chest", "glutes", "hamstrings", "triceps"),
     "muscle_source": "fedb", "source_entry": "Sled_Push", "aliases": ("prowler push", "prowler")},
    # Near entry: the sled row on a rope. Pulled hand over hand to you, as in Hyrox. A set is metres.
    {"key": "sled_pull", "name": "Sled Pull", "kind": "lift", "category": "carry", "family": "sled_pull",
     "equipment": "sled", "load_type": "single", "sides": "both", "measures": ("weight", "distance", "time"),
     "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats"), "muscle_source": "fedb_near",
     "source_entry": "Sled_Row", "aliases": ("rope sled pull", "hand over hand sled pull", "sled rope pull",
     "hyrox sled pull")},
    # Walking backwards with straps or handles. A set is metres.
    {"key": "sled_drag", "name": "Sled Drag", "kind": "lift", "category": "carry", "family": "sled_drag",
     "equipment": "sled", "load_type": "single", "sides": "both", "measures": ("weight", "distance", "time"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "forearms", "glutes", "hamstrings",
     "lower back"), "muscle_source": "fedb", "source_entry": "Backward_Drag", "aliases": ("backward sled drag",
     "reverse sled drag", "sled walk back")},
    # Live name. A set is seconds; a plate on the back is added weight.
    {"key": "plank", "name": "Plank", "kind": "lift", "category": "core", "family": "plank", "equipment": "bodyweight",
     "load_type": "bodyweight", "sides": "both", "measures": ("weight", "time"), "primary_muscles": ("abdominals",),
     "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Plank", "aliases": ("front plank",
     "forearm plank", "weighted plank", "elbow plank")},
    # Live name. A set is seconds a side.
    {"key": "side_plank", "name": "Side Plank", "kind": "lift", "category": "core", "family": "side_plank",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight", "time"),
     "primary_muscles": ("abdominals",), "secondary_muscles": ("shoulders",), "muscle_source": "fedb",
     "source_entry": "Side_Bridge", "aliases": ("side bridge",)},
    # No entry fits. The top leg holds the body up, so the adductors come first.
    {"key": "copenhagen_plank", "name": "Copenhagen Plank", "kind": "lift", "category": "core",
     "family": "copenhagen_plank", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "time"), "primary_muscles": ("adductors",), "secondary_muscles": ("abdominals",),
     "muscle_source": "ours", "aliases": ("copenhagen", "copenhagen adduction", "copenhagen side plank")},
    # A hold on the back, near a plank's work.
    {"key": "hollow_hold", "name": "Hollow Hold", "kind": "lift", "category": "core", "family": "hollow_hold",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "time"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Plank", "aliases": ("hollow body hold", "hollow body")},
    # A leg raise that is held.
    {"key": "l_sit", "name": "L-Sit", "kind": "lift", "category": "core", "family": "l_sit",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "time"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Hanging_Leg_Raise", "aliases": ("l sit hold",)},
    {"key": "dead_bug", "name": "Dead Bug", "kind": "lift", "category": "core", "family": "dead_bug",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Dead_Bug",
     "aliases": ()},
    # Its entry lies on the front. Here the hands and knees are down.
    {"key": "bird_dog", "name": "Bird Dog", "kind": "lift", "category": "core", "family": "bird_dog",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("lower back",), "secondary_muscles": ("glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Superman", "aliases": ("bird dog hold",)},
    {"key": "superman", "name": "Superman", "kind": "lift", "category": "core", "family": "superman",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lower back",), "secondary_muscles": ("glutes", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Superman", "aliases": ("superman hold", "supermen")},
    # Live name. Near entry: the hanging leg raise, its contract entry.
    {"key": "hanging_knee_raise", "name": "Hanging Knee Raise", "kind": "lift", "category": "core",
     "family": "hanging_knee_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Hanging_Leg_Raise",
     "aliases": ("hanging knee tuck", "hanging knee up")},
    {"key": "hanging_leg_raise", "name": "Hanging Leg Raise", "kind": "lift", "category": "core",
     "family": "hanging_leg_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Hanging_Leg_Raise", "aliases": ("straight leg hanging raise",)},
    # A hanging leg raise taken up to the bar.
    {"key": "toes_to_bar", "name": "Toes-to-Bar", "kind": "lift", "category": "core", "family": "toes_to_bar",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Hanging_Leg_Raise", "aliases": ("ttb", "strict toes to bar", "t2b")},
    {"key": "captains_chair_knee_raise", "name": "Captain's Chair Knee Raise", "kind": "lift", "category": "core",
     "family": "captains_chair_knee_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Knee_Hip_Raise_On_Parallel_Bars", "aliases": ("captains chair",
     "vertical knee raise", "roman chair knee raise", "captain's chair leg raise", "parallel bar knee raise",
     "roman chair leg raise")},
    {"key": "lying_leg_raise", "name": "Lying Leg Raise", "kind": "lift", "category": "core",
     "family": "lying_leg_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Flat_Bench_Lying_Leg_Raise",
     "aliases": ("floor leg raise", "bench leg raise")},
    {"key": "crunch", "name": "Crunch", "kind": "lift", "category": "core", "family": "crunch",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Crunches",
     "aliases": ("floor crunch", "ab crunch")},
    {"key": "cable_crunch", "name": "Cable Crunch", "kind": "lift", "category": "core", "family": "crunch",
     "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Cable_Crunch", "aliases": ("kneeling cable crunch", "rope crunch", "kneeling rope crunch")},
    {"key": "machine_crunch", "name": "Machine Crunch", "kind": "lift", "category": "core", "family": "crunch",
     "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Ab_Crunch_Machine", "aliases": ("ab crunch machine", "ab machine", "crunch machine",
     "abdominal crunch machine")},
    {"key": "decline_crunch", "name": "Decline Crunch", "kind": "lift", "category": "core", "family": "decline_crunch",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Decline_Crunch", "aliases": ("decline bench crunch",)},
    {"key": "sit_up", "name": "Sit-Up", "kind": "lift", "category": "core", "family": "sit_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Sit-Up",
     "aliases": ("weighted sit-up",)},
    # Its entry lies flat.
    {"key": "decline_sit_up", "name": "Decline Sit-Up", "kind": "lift", "category": "core",
     "family": "decline_sit_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Sit-Up",
     "aliases": ("decline bench sit up", "weighted decline sit up")},
    {"key": "reverse_crunch", "name": "Reverse Crunch", "kind": "lift", "category": "core", "family": "reverse_crunch",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Reverse_Crunch", "aliases": ()},
    # Its entry is called Air Bike in free-exercise-db: the floor exercise, not the cardio machine.
    {"key": "bicycle_crunch", "name": "Bicycle Crunch", "kind": "lift", "category": "core", "family": "bicycle_crunch",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Air_Bike",
     "aliases": ("bicycle kicks", "bicycle")},
    # A crunch with one knee bent and the back held still.
    {"key": "mcgill_curl_up", "name": "McGill Curl-Up", "kind": "lift", "category": "core",
     "family": "mcgill_curl_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Crunches", "aliases": ("mcgill crunch", "mcgill sit up")},
    {"key": "mountain_climber", "name": "Mountain Climber", "kind": "lift", "category": "core",
     "family": "mountain_climber", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("chest", "hamstrings", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Mountain_Climbers", "aliases": ("running plank",)},
    # The kick done lying on the back. The entry named Flutter Kicks is done on the front and is for the glutes.
    {"key": "flutter_kick", "name": "Flutter Kick", "kind": "lift", "category": "core", "family": "flutter_kick",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Flat_Bench_Lying_Leg_Raise", "aliases": ("scissor kick",)},
    {"key": "v_up", "name": "V-Up", "kind": "lift", "category": "core", "family": "v_up", "equipment": "bodyweight",
     "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("abdominals",),
     "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Jackknife_Sit-Up",
     "aliases": ("jackknife sit-up", "v sit-up", "jackknife", "jack knives")},
    # A weight held is added weight.
    {"key": "russian_twist", "name": "Russian Twist", "kind": "lift", "category": "core", "family": "russian_twist",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": ("lower back",), "muscle_source": "fedb",
     "source_entry": "Russian_Twist", "aliases": ("seated twist", "weighted russian twist")},
    {"key": "ab_wheel_rollout", "name": "Ab Wheel Rollout", "kind": "lift", "category": "core",
     "family": "ab_wheel_rollout", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": ("shoulders",),
     "muscle_source": "fedb", "source_entry": "Ab_Roller", "aliases": ("ab wheel", "ab rollout", "ab roller",
     "wheel rollout", "kneeling ab wheel", "kneeling ab wheel rollout")},
    # Live name. Reps a side.
    {"key": "pallof_press", "name": "Pallof Press", "kind": "lift", "category": "core", "family": "pallof_press",
     "equipment": "cable", "load_type": "single", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": ("chest", "shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Pallof_Press", "aliases": ("cable pallof press", "anti-rotation press")},
    # Reps a side.
    {"key": "cable_woodchop", "name": "Cable Woodchop", "kind": "lift", "category": "core", "family": "cable_woodchop",
     "equipment": "cable", "load_type": "single", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": ("shoulders",), "muscle_source": "fedb",
     "source_entry": "Standing_Cable_Wood_Chop", "aliases": ("wood chop", "woodchopper", "high to low woodchop",
     "low to high woodchop")},
    # One dumbbell, reps a side.
    {"key": "dumbbell_side_bend", "name": "Dumbbell Side Bend", "kind": "lift", "category": "core",
     "family": "dumbbell_side_bend", "equipment": "dumbbell", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Dumbbell_Side_Bend", "aliases": ("side bend", "db side bend",
     "oblique side bend")},
    # Near entry: the seated barbell twist, the same turn of the trunk. Reps a side.
    {"key": "machine_torso_rotation", "name": "Machine Torso Rotation", "kind": "lift", "category": "core",
     "family": "machine_torso_rotation", "equipment": "machine", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Seated_Barbell_Twist", "aliases": ("rotary torso",
     "torso rotation machine", "oblique machine", "torso rotation")},
    # One ball: its weight.
    {"key": "medicine_ball_slam", "name": "Medicine Ball Slam", "kind": "lift", "category": "core",
     "family": "medicine_ball_slam", "equipment": "medicine_ball", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("lats",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Overhead_Slam", "aliases": ("ball slam", "slam ball", "med ball slam")},
    {"key": "dumbbell_fly", "name": "Dumbbell Fly", "kind": "lift", "category": "accessory", "family": "dumbbell_fly",
     "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("chest",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Dumbbell_Flyes",
     "aliases": ("dumbbell flye", "db fly", "flat dumbbell fly", "dumbbell chest fly", "db chest fly")},
    {"key": "pec_deck", "name": "Pec Deck", "kind": "lift", "category": "accessory", "family": "dumbbell_fly",
     "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("chest",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Butterfly",
     "aliases": ("pec fly", "pec deck fly", "butterfly machine", "machine fly", "chest fly machine", "pec dec",
     "machine chest fly", "butterfly", "butterfly pec deck", "pec machine", "pectoral fly machine")},
    # Two stacks: the weight is one stack's.
    {"key": "cable_crossover", "name": "Cable Crossover", "kind": "lift", "category": "accessory",
     "family": "dumbbell_fly", "equipment": "cable", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders",),
     "muscle_source": "fedb", "source_entry": "Cable_Crossover", "aliases": ("cable fly", "standing cable fly",
     "cable chest fly", "high to low cable fly", "cable cross", "high cable fly")},
    {"key": "incline_dumbbell_fly", "name": "Incline Dumbbell Fly", "kind": "lift", "category": "accessory",
     "family": "incline_dumbbell_fly", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders",),
     "muscle_source": "fedb", "source_entry": "Incline_Dumbbell_Flyes", "aliases": ("incline db fly",
     "incline dumbbell flye", "dumbbell incline fly", "db incline fly")},
    # Two stacks: the weight is one stack's.
    {"key": "incline_cable_fly", "name": "Incline Cable Fly", "kind": "lift", "category": "accessory",
     "family": "incline_dumbbell_fly", "equipment": "cable", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders",),
     "muscle_source": "fedb", "source_entry": "Incline_Cable_Flye", "aliases": ("incline cable flye",
     "incline bench cable fly", "cable incline fly")},
    # Two stacks: the weight is one stack's.
    {"key": "low_cable_crossover", "name": "Low Cable Crossover", "kind": "lift", "category": "accessory",
     "family": "low_cable_crossover", "equipment": "cable", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders",),
     "muscle_source": "fedb", "source_entry": "Low_Cable_Crossover", "aliases": ("low to high cable fly",
     "low cable fly", "upward cable fly")},
    # One dumbbell in both hands: its weight once.
    {"key": "dumbbell_pullover", "name": "Dumbbell Pullover", "kind": "lift", "category": "accessory",
     "family": "dumbbell_pullover", "equipment": "dumbbell", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",),
     "secondary_muscles": ("lats", "shoulders", "triceps"), "muscle_source": "fedb",
     "source_entry": "Bent-Arm_Dumbbell_Pullover", "aliases": ("db pullover", "pullover")},
    # Live name. Its entry uses a dumbbell in each hand: one hand's weight.
    {"key": "lateral_raise", "name": "Lateral Raise", "kind": "lift", "category": "accessory",
     "family": "lateral_raise", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Side_Lateral_Raise", "aliases": ("dumbbell lateral raise",
     "side lateral raise", "side raise", "db lateral raise", "laterals", "seated lateral raise", "side lateral")},
    # Its entry lifts the arms to the front and side. Here they go up in a Y.
    {"key": "dumbbell_y_raise", "name": "Dumbbell Y Raise", "kind": "lift", "category": "accessory",
     "family": "dumbbell_y_raise", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("biceps",),
     "muscle_source": "fedb_near", "source_entry": "Dumbbell_Raise",
     "aliases": ("y raise", "db y raise", "incline y raise")},
    # One handle, reps an arm.
    {"key": "cable_lateral_raise", "name": "Cable Lateral Raise", "kind": "lift", "category": "accessory",
     "family": "lateral_raise", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "Standing_Low-Pulley_Deltoid_Raise",
     "aliases": ("single arm cable lateral raise", "cable side raise", "one arm cable lateral raise",
     "behind the back cable lateral raise", "cable side lateral")},
    # Near entry: the dumbbell lateral raise.
    {"key": "machine_lateral_raise", "name": "Machine Lateral Raise", "kind": "lift", "category": "accessory",
     "family": "lateral_raise", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Side_Lateral_Raise",
     "aliases": ("lateral raise machine", "machine side raise")},
    {"key": "dumbbell_front_raise", "name": "Dumbbell Front Raise", "kind": "lift", "category": "accessory",
     "family": "dumbbell_front_raise", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Front_Dumbbell_Raise",
     "aliases": ("db front raise", "front dumbbell raise", "front delt raise")},
    # Its entry uses one handle in one hand: reps an arm.
    {"key": "cable_front_raise", "name": "Cable Front Raise", "kind": "lift", "category": "accessory",
     "family": "dumbbell_front_raise", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Front_Cable_Raise", "aliases": ()},
    # One plate in both hands: its weight.
    {"key": "plate_front_raise", "name": "Plate Front Raise", "kind": "lift", "category": "accessory",
     "family": "dumbbell_front_raise", "equipment": "plate", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Front_Plate_Raise", "aliases": ("plate raise", "front plate raise")},
    {"key": "dumbbell_rear_delt_fly", "name": "Dumbbell Rear Delt Fly", "kind": "lift", "category": "accessory",
     "family": "dumbbell_rear_delt_fly", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Seated_Bent-Over_Rear_Delt_Raise", "aliases": ("bent over reverse fly",
     "rear delt raise", "db rear delt fly", "reverse dumbbell fly", "dumbbell reverse fly", "db reverse fly",
     "bent over lateral raise", "bent over rear delt fly", "bent over rear delt raise")},
    {"key": "reverse_pec_deck", "name": "Reverse Pec Deck", "kind": "lift", "category": "accessory",
     "family": "dumbbell_rear_delt_fly", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Reverse_Machine_Flyes", "aliases": ("rear delt machine",
     "reverse machine fly", "rear delt pec deck", "reverse fly machine", "machine rear delt fly",
     "machine reverse fly", "rear delt reverse fly machine")},
    # Two stacks: the weight is one stack's.
    {"key": "cable_rear_delt_fly", "name": "Cable Rear Delt Fly", "kind": "lift", "category": "accessory",
     "family": "dumbbell_rear_delt_fly", "equipment": "cable", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Cable_Rear_Delt_Fly",
     "aliases": ("cable reverse fly", "cable rear delt raise")},
    # No weight.
    {"key": "band_pull_apart", "name": "Band Pull-Apart", "kind": "lift", "category": "accessory",
     "family": "band_pull_apart", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("middle back", "traps"), "muscle_source": "fedb",
     "source_entry": "Band_Pull_Apart", "aliases": ("pull-aparts",)},
    # Reps an arm.
    {"key": "cable_external_rotation", "name": "Cable External Rotation", "kind": "lift", "category": "accessory",
     "family": "cable_external_rotation", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "External_Rotation_with_Cable", "aliases": ("external rotation",
     "cable shoulder external rotation")},
    {"key": "barbell_shrug", "name": "Barbell Shrug", "kind": "lift", "category": "accessory",
     "family": "barbell_shrug", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("traps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Barbell_Shrug", "aliases": ("bb shrug",)},
    {"key": "dumbbell_shrug", "name": "Dumbbell Shrug", "kind": "lift", "category": "accessory",
     "family": "barbell_shrug", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("traps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Dumbbell_Shrug", "aliases": ("db shrug",)},
    # Near entry: the barbell shrug.
    {"key": "trap_bar_shrug", "name": "Trap Bar Shrug", "kind": "lift", "category": "accessory",
     "family": "barbell_shrug", "equipment": "trap_bar", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("traps",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Barbell_Shrug", "aliases": ("hex bar shrug",)},
    # Near entry: the Smith behind-the-back shrug.
    {"key": "smith_shrug", "name": "Smith Shrug", "kind": "lift", "category": "accessory", "family": "barbell_shrug",
     "equipment": "smith", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("traps",), "secondary_muscles": ("shoulders",), "muscle_source": "fedb_near",
     "source_entry": "Smith_Machine_Behind_the_Back_Shrug", "aliases": ("smith machine shrug",)},
    {"key": "cable_shrug", "name": "Cable Shrug", "kind": "lift", "category": "accessory", "family": "barbell_shrug",
     "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("traps",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Cable_Shrugs",
     "aliases": ()},
    # Live name. One hand's weight, reps an arm, together or alternating.
    {"key": "dumbbell_curl", "name": "Dumbbell Curl", "kind": "lift", "category": "accessory",
     "family": "dumbbell_curl", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "Dumbbell_Bicep_Curl", "aliases": ("dumbbell bicep curl", "db curl",
     "alternating dumbbell curl", "standing dumbbell curl", "seated dumbbell curl", "db bicep curl",
     "standing curl")},
    {"key": "barbell_curl", "name": "Barbell Curl", "kind": "lift", "category": "accessory", "family": "dumbbell_curl",
     "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",), "muscle_source": "fedb",
     "source_entry": "Barbell_Curl", "aliases": ("bb curl", "barbell bicep curl", "standing barbell curl",
     "straight bar curl", "bb bicep curl",
     "21s", "21s curl", "curl 21s")},
    {"key": "ez_bar_curl", "name": "EZ Bar Curl", "kind": "lift", "category": "accessory", "family": "dumbbell_curl",
     "equipment": "ez_bar", "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "EZ-Bar_Curl",
     "aliases": ("ez curl", "ez bar bicep curl", "cambered bar curl")},
    {"key": "cable_curl", "name": "Cable Curl", "kind": "lift", "category": "accessory", "family": "dumbbell_curl",
     "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Standing_Biceps_Cable_Curl", "aliases": ("cable bicep curl", "standing cable curl",
     "straight bar cable curl")},
    {"key": "barbell_reverse_curl", "name": "Barbell Reverse Curl", "kind": "lift", "category": "accessory",
     "family": "barbell_reverse_curl", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "Reverse_Barbell_Curl",
     "aliases": ("bb reverse curl", "reverse barbell curl", "reverse grip barbell curl")},
    # Its entry uses a straight bar.
    {"key": "ez_bar_reverse_curl", "name": "EZ Bar Reverse Curl", "kind": "lift", "category": "accessory",
     "family": "barbell_reverse_curl", "equipment": "ez_bar", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb_near", "source_entry": "Reverse_Barbell_Curl",
     "aliases": ("ez reverse curl", "reverse ez bar curl", "ez bar reverse grip curl")},
    {"key": "dumbbell_reverse_curl", "name": "Dumbbell Reverse Curl", "kind": "lift", "category": "accessory",
     "family": "barbell_reverse_curl", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "Standing_Dumbbell_Reverse_Curl",
     "aliases": ("db reverse curl", "reverse dumbbell curl", "reverse grip dumbbell curl")},
    {"key": "cable_reverse_curl", "name": "Cable Reverse Curl", "kind": "lift", "category": "accessory",
     "family": "barbell_reverse_curl", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "Reverse_Cable_Curl",
     "aliases": ("reverse cable curl", "reverse grip cable curl")},
    {"key": "dumbbell_zottman_curl", "name": "Dumbbell Zottman Curl", "kind": "lift", "category": "accessory",
     "family": "dumbbell_zottman_curl", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "Zottman_Curl", "aliases": ("zottman curl", "db zottman curl")},
    {"key": "ez_bar_spider_curl", "name": "EZ Bar Spider Curl", "kind": "lift", "category": "accessory",
     "family": "ez_bar_spider_curl", "equipment": "ez_bar", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Spider_Curl", "aliases": ("ez spider curl",)},
    # Its entry uses an EZ bar.
    {"key": "dumbbell_spider_curl", "name": "Dumbbell Spider Curl", "kind": "lift", "category": "accessory",
     "family": "ez_bar_spider_curl", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Spider_Curl", "aliases": ("db spider curl",)},
    # Its entry faces the cable. Here the cable is behind the body, one arm at a time.
    {"key": "bayesian_cable_curl", "name": "Bayesian Cable Curl", "kind": "lift", "category": "accessory",
     "family": "bayesian_cable_curl", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Standing_One-Arm_Cable_Curl",
     "aliases": ("bayesian curl", "behind the back cable curl", "behind the body cable curl")},
    {"key": "barbell_drag_curl", "name": "Barbell Drag Curl", "kind": "lift", "category": "accessory",
     "family": "barbell_drag_curl", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "Drag_Curl", "aliases": ("drag curl", "bb drag curl")},
    {"key": "machine_curl", "name": "Machine Curl", "kind": "lift", "category": "accessory", "family": "dumbbell_curl",
     "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Machine_Bicep_Curl", "aliases": ("bicep curl machine", "biceps machine",
     "machine bicep curl", "arm curl machine")},
    # Its entry, filed under barbell, uses an EZ bar.
    {"key": "ez_bar_preacher_curl", "name": "EZ Bar Preacher Curl", "kind": "lift", "category": "accessory",
     "family": "ez_bar_preacher_curl", "equipment": "ez_bar", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Preacher_Curl", "aliases": ("ez preacher curl", "preacher bench curl")},
    {"key": "dumbbell_preacher_curl", "name": "Dumbbell Preacher Curl", "kind": "lift", "category": "accessory",
     "family": "ez_bar_preacher_curl", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Two-Arm_Dumbbell_Preacher_Curl", "aliases": ("db preacher curl",
     "one arm dumbbell preacher curl", "single arm preacher curl")},
    {"key": "machine_preacher_curl", "name": "Machine Preacher Curl", "kind": "lift", "category": "accessory",
     "family": "ez_bar_preacher_curl", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Machine_Preacher_Curls", "aliases": ("preacher curl machine", "preacher machine")},
    {"key": "cable_preacher_curl", "name": "Cable Preacher Curl", "kind": "lift", "category": "accessory",
     "family": "ez_bar_preacher_curl", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "Cable_Preacher_Curl", "aliases": ()},
    {"key": "dumbbell_hammer_curl", "name": "Dumbbell Hammer Curl", "kind": "lift", "category": "accessory",
     "family": "dumbbell_hammer_curl", "compare_with": "dumbbell_curl", "equipment": "dumbbell",
     "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("biceps",),
     "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Hammer_Curls", "aliases": ("db hammer curl",
     "alternating hammer curl", "neutral grip curl",
     "cross body hammer curl", "cross-body curl", "pinwheel curl", "hammer", "seated hammer curl",
     "standing hammer curl")},
    {"key": "cable_hammer_curl", "name": "Cable Hammer Curl", "kind": "lift", "category": "accessory",
     "family": "dumbbell_hammer_curl", "compare_with": "dumbbell_curl", "equipment": "cable", "load_type": "single",
     "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Cable_Hammer_Curls_-_Rope_Attachment", "aliases": ("rope hammer curl",
     "cable rope curl", "rope curl")},
    {"key": "incline_dumbbell_curl", "name": "Incline Dumbbell Curl", "kind": "lift", "category": "accessory",
     "family": "incline_dumbbell_curl", "compare_with": "dumbbell_curl", "equipment": "dumbbell",
     "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("biceps",),
     "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Incline_Dumbbell_Curl",
     "aliases": ("incline curl", "incline db curl", "incline bench curl", "seated incline curl",
     "seated incline dumbbell curl")},
    # One dumbbell, reps an arm.
    {"key": "dumbbell_concentration_curl", "name": "Dumbbell Concentration Curl", "kind": "lift",
     "category": "accessory", "family": "dumbbell_concentration_curl", "equipment": "dumbbell", "load_type": "single",
     "sides": "each", "measures": ("weight", "reps"), "primary_muscles": ("biceps",),
     "secondary_muscles": ("forearms",), "muscle_source": "fedb", "source_entry": "Concentration_Curls",
     "aliases": ("concentration curl", "seated concentration curl")},
    # Live name. Its entry uses a bar on a cable stack.
    {"key": "triceps_pushdown", "name": "Triceps Pushdown", "kind": "lift", "category": "accessory",
     "family": "triceps_pushdown", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Triceps_Pushdown", "aliases": ("cable pushdown", "bar pushdown", "straight bar pushdown",
     "v-bar pushdown", "triceps pressdown", "cable triceps pushdown")},
    {"key": "rope_pushdown", "name": "Rope Pushdown", "kind": "lift", "category": "accessory",
     "family": "rope_pushdown", "equipment": "cable", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Triceps_Pushdown_-_Rope_Attachment", "aliases": ("rope triceps pushdown", "tricep rope pushdown",
     "rope pressdown")},
    {"key": "overhead_cable_triceps_extension", "name": "Overhead Cable Triceps Extension", "kind": "lift",
     "category": "accessory", "family": "overhead_cable_triceps_extension", "equipment": "cable", "load_type": "single",
     "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Cable_Rope_Overhead_Triceps_Extension",
     "aliases": ("cable overhead extension", "overhead rope extension", "cable overhead triceps extension",
     "overhead rope triceps extension", "rope overhead triceps extension")},
    # One dumbbell in both hands: its weight once.
    {"key": "overhead_dumbbell_triceps_extension", "name": "Overhead Dumbbell Triceps Extension", "kind": "lift",
     "category": "accessory", "family": "overhead_cable_triceps_extension", "equipment": "dumbbell",
     "load_type": "single", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("triceps",),
     "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Standing_Dumbbell_Triceps_Extension",
     "aliases": ("dumbbell overhead extension", "overhead dumbbell extension", "seated dumbbell triceps extension",
     "dumbbell overhead triceps extension", "db overhead triceps extension", "dumbbell french press",
     "seated dumbbell overhead triceps extension")},
    # Its entry takes a barbell or an EZ bar.
    {"key": "overhead_ez_bar_triceps_extension", "name": "Overhead EZ Bar Triceps Extension", "kind": "lift",
     "category": "accessory", "family": "overhead_cable_triceps_extension", "equipment": "ez_bar",
     "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("triceps",),
     "secondary_muscles": ("shoulders",), "muscle_source": "fedb",
     "source_entry": "Standing_Overhead_Barbell_Triceps_Extension", "aliases": ("french press",
     "ez bar overhead extension", "overhead ez bar extension", "standing french press",
     "ez bar overhead triceps extension")},
    {"key": "ez_bar_skull_crusher", "name": "EZ Bar Skull Crusher", "kind": "lift", "category": "accessory",
     "family": "ez_bar_skull_crusher", "equipment": "ez_bar", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("forearms",),
     "muscle_source": "fedb", "source_entry": "EZ-Bar_Skullcrusher", "aliases": ("ez skull crusher",
     "barbell skull crusher", "ez bar lying triceps extension", "nose breaker", "skull")},
    {"key": "dumbbell_skull_crusher", "name": "Dumbbell Skull Crusher", "kind": "lift", "category": "accessory",
     "family": "ez_bar_skull_crusher", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Lying_Dumbbell_Tricep_Extension", "aliases": ("db skull crusher",
     "lying dumbbell triceps extension", "dumbbell lying triceps extension", "db lying triceps extension")},
    # Its entry holds a dumbbell in each hand: one hand's weight. One arm at a time takes the same lift.
    {"key": "dumbbell_triceps_kickback", "name": "Dumbbell Triceps Kickback", "kind": "lift", "category": "accessory",
     "family": "dumbbell_triceps_kickback", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Tricep_Dumbbell_Kickback", "aliases": ("triceps kickback", "db kickback", "dumbbell kickback",
     "single arm kickback")},
    {"key": "machine_triceps_extension", "name": "Machine Triceps Extension", "kind": "lift", "category": "accessory",
     "family": "machine_triceps_extension", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Machine_Triceps_Extension", "aliases": ("triceps machine", "tricep extension machine")},
    {"key": "barbell_wrist_curl", "name": "Barbell Wrist Curl", "kind": "lift", "category": "accessory",
     "family": "barbell_wrist_curl", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("forearms",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Palms-Up_Barbell_Wrist_Curl_Over_A_Bench", "aliases": ("bb wrist curl",)},
    {"key": "dumbbell_wrist_curl", "name": "Dumbbell Wrist Curl", "kind": "lift", "category": "accessory",
     "family": "barbell_wrist_curl", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("forearms",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Palms-Up_Dumbbell_Wrist_Curl_Over_A_Bench", "aliases": ("db wrist curl",)},
    {"key": "barbell_reverse_wrist_curl", "name": "Barbell Reverse Wrist Curl", "kind": "lift",
     "category": "accessory", "family": "barbell_reverse_wrist_curl", "equipment": "barbell",
     "load_type": "bar_total", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("forearms",),
     "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Palms-Down_Wrist_Curl_Over_A_Bench",
     "aliases": ("bb reverse wrist curl", "reverse barbell wrist curl", "barbell wrist extension")},
    {"key": "dumbbell_reverse_wrist_curl", "name": "Dumbbell Reverse Wrist Curl", "kind": "lift",
     "category": "accessory", "family": "barbell_reverse_wrist_curl", "equipment": "dumbbell",
     "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("forearms",),
     "secondary_muscles": (), "muscle_source": "fedb", "source_entry": "Palms-Down_Dumbbell_Wrist_Curl_Over_A_Bench",
     "aliases": ("db reverse wrist curl", "reverse dumbbell wrist curl", "dumbbell wrist extension")},
    {"key": "wrist_roller", "name": "Wrist Roller", "kind": "lift", "category": "accessory", "family": "wrist_roller",
     "equipment": "other", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("forearms",), "secondary_muscles": ("shoulders",), "muscle_source": "fedb",
     "source_entry": "Wrist_Roller", "aliases": ("wrist roll", "wrist roller machine")},
    {"key": "leg_extension", "name": "Leg Extension", "kind": "lift", "category": "accessory",
     "family": "leg_extension", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Leg_Extensions", "aliases": ("leg extensions machine", "quad extension",
     "knee extension")},
    # Reps a leg.
    {"key": "single_leg_leg_extension", "name": "Single-Leg Leg Extension", "kind": "lift", "category": "accessory",
     "family": "single_leg_leg_extension", "equipment": "machine", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Single-Leg_Leg_Extension",
     "aliases": ("one leg leg extension", "single leg extension", "unilateral leg extension")},
    # Live name. Its entry is the lying leg curl: the seated and standing ones are their own lifts.
    {"key": "leg_curl", "name": "Leg Curl", "kind": "lift", "category": "accessory", "family": "leg_curl",
     "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Lying_Leg_Curls", "aliases": ("lying leg curl", "prone leg curl", "lying hamstring curl",
     "leg curl machine")},
    {"key": "seated_leg_curl", "name": "Seated Leg Curl", "kind": "lift", "category": "accessory",
     "family": "seated_leg_curl", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Seated_Leg_Curl", "aliases": ("seated hamstring curl",
     "seated leg curl machine")},
    # Reps a leg.
    {"key": "standing_leg_curl", "name": "Standing Leg Curl", "kind": "lift", "category": "accessory",
     "family": "standing_leg_curl", "equipment": "machine", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Standing_Leg_Curl", "aliases": ("standing hamstring curl",
     "single leg standing curl")},
    {"key": "nordic_hamstring_curl", "name": "Nordic Hamstring Curl", "kind": "lift", "category": "accessory",
     "family": "nordic_hamstring_curl", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes"),
     "muscle_source": "fedb", "source_entry": "Floor_Glute-Ham_Raise", "aliases": ("nordic curl", "nordics",
     "nordic hamstring", "natural glute ham raise")},
    # On a glute-ham bench (GHD).
    {"key": "glute_ham_raise", "name": "Glute-Ham Raise", "kind": "lift", "category": "hinge",
     "family": "glute_ham_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes"),
     "muscle_source": "fedb", "source_entry": "Glute_Ham_Raise", "aliases": ("ghr", "ghd raise", "ghd hamstring curl")},
    # Live name. Its entry is the standing calf raise machine.
    {"key": "calf_raise", "name": "Calf Raise", "kind": "lift", "category": "accessory", "family": "calf_raise",
     "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Standing_Calf_Raises", "aliases": ("standing calf raise", "standing calf raise machine",
     "calf raise machine", "machine calf raise", "standing calf")},
    # The front of the shin is no muscle of the 17: its entry files it under calves.
    {"key": "tibialis_raise", "name": "Tibialis Raise", "kind": "lift", "category": "accessory",
     "family": "tibialis_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Anterior_Tibialis-SMR",
     "aliases": ("tib raise", "tibialis anterior raise", "toe raise", "shin raise")},
    {"key": "smith_calf_raise", "name": "Smith Calf Raise", "kind": "lift", "category": "accessory",
     "family": "calf_raise", "equipment": "smith", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Smith_Machine_Calf_Raise", "aliases": ("smith machine calf raise",
     "smith standing calf raise")},
    {"key": "dumbbell_calf_raise", "name": "Dumbbell Calf Raise", "kind": "lift", "category": "accessory",
     "family": "calf_raise", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Standing_Dumbbell_Calf_Raise", "aliases": ("db calf raise", "standing dumbbell calf raise")},
    {"key": "seated_calf_raise", "name": "Seated Calf Raise", "kind": "lift", "category": "accessory",
     "family": "seated_calf_raise", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Seated_Calf_Raise", "aliases": ("seated calf raise machine", "seated calf machine",
     "seated calf")},
    {"key": "leg_press_calf_raise", "name": "Leg Press Calf Raise", "kind": "lift", "category": "accessory",
     "family": "leg_press_calf_raise", "equipment": "plate_loaded", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Calf_Press_On_The_Leg_Press_Machine", "aliases": ("leg press calf press",
     "calf press on leg press", "plate loaded calf press")},
    {"key": "machine_calf_press", "name": "Machine Calf Press", "kind": "lift", "category": "accessory",
     "family": "machine_calf_press", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Calf_Press", "aliases": ("calf press machine", "seated calf press", "calf extension machine")},
    {"key": "machine_hip_abduction", "name": "Machine Hip Abduction", "kind": "lift", "category": "accessory",
     "family": "machine_hip_abduction", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("abductors",), "secondary_muscles": ("glutes",),
     "muscle_source": "fedb", "source_entry": "Thigh_Abductor", "aliases": ("hip abductor", "abductor machine",
     "hip abduction machine", "outer thigh machine", "abduction machine", "abductor", "bad girl machine",
     "seated hip abduction")},
    # Near entry: the abductor machine. Reps a leg.
    {"key": "cable_hip_abduction", "name": "Cable Hip Abduction", "kind": "lift", "category": "accessory",
     "family": "machine_hip_abduction", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("abductors",), "secondary_muscles": ("glutes",),
     "muscle_source": "fedb_near", "source_entry": "Thigh_Abductor",
     "aliases": ("standing cable abduction", "cable abduction", "standing cable hip abduction")},
    # Near entry: the monster walk, which steps forward and back. No weight.
    {"key": "band_lateral_walk", "name": "Band Lateral Walk", "kind": "lift", "category": "accessory",
     "family": "band_lateral_walk", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("abductors",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Monster_Walk", "aliases": ("monster walk", "band walk", "banded lateral walk", "crab walk",
     "banded side walk", "band side step")},
    {"key": "machine_hip_adduction", "name": "Machine Hip Adduction", "kind": "lift", "category": "accessory",
     "family": "machine_hip_adduction", "equipment": "machine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("adductors",), "secondary_muscles": ("glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Thigh_Adductor", "aliases": ("hip adductor", "adductor machine",
     "hip adduction machine", "inner thigh machine", "adduction machine", "adductor", "good girl machine",
     "seated hip adduction")},
    # Near entry: the adductor machine. free-exercise-db's own cable adduction lists only quadriceps. Reps a leg.
    {"key": "cable_hip_adduction", "name": "Cable Hip Adduction", "kind": "lift", "category": "accessory",
     "family": "machine_hip_adduction", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("adductors",), "secondary_muscles": ("glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Thigh_Adductor",
     "aliases": ("standing cable adduction", "cable adduction")},
    # Reps a leg.
    {"key": "cable_glute_kickback", "name": "Cable Glute Kickback", "kind": "lift", "category": "accessory",
     "family": "cable_glute_kickback", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("glutes",), "secondary_muscles": ("hamstrings",),
     "muscle_source": "fedb", "source_entry": "One-Legged_Cable_Kickback",
     "aliases": ("cable kickback", "cable donkey kick")},
    # Near entry: the bodyweight kickback. Reps a leg.
    {"key": "machine_glute_kickback", "name": "Machine Glute Kickback", "kind": "lift", "category": "accessory",
     "family": "cable_glute_kickback", "equipment": "machine", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("glutes",), "secondary_muscles": ("hamstrings",),
     "muscle_source": "fedb_near", "source_entry": "Glute_Kickback", "aliases": ("glute kickback machine",
     "glute machine", "multi-hip kickback", "rear kick machine")},
    # One kettlebell, reps a side.
    {"key": "kettlebell_turkish_get_up", "name": "Kettlebell Turkish Get-Up", "kind": "lift", "category": "core",
     "family": "kettlebell_turkish_get_up", "equipment": "kettlebell", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("abdominals", "calves",
     "hamstrings", "quadriceps", "triceps"), "muscle_source": "fedb",
     "source_entry": "Kettlebell_Turkish_Get-Up_Squat_style", "aliases": ("turkish get-up", "tgu", "get-up")},
    # One kettlebell, reps a side.
    {"key": "kettlebell_windmill", "name": "Kettlebell Windmill", "kind": "lift", "category": "core",
     "family": "kettlebell_windmill", "equipment": "kettlebell", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": ("glutes", "hamstrings",
     "shoulders", "triceps"), "muscle_source": "fedb", "source_entry": "Kettlebell_Windmill",
     "aliases": ("kb windmill", "windmill")},
    {"key": "kettlebell_halo", "name": "Kettlebell Halo", "kind": "lift", "category": "accessory",
     "family": "kettlebell_halo", "equipment": "kettlebell", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("abdominals",
     "middle back", "traps", "triceps"), "muscle_source": "fedb", "source_entry": "Kettlebell_Halo",
     "aliases": ("kb halo", "halo")},
    # Near entry: the barbell walking lunge. The bag on the shoulders, its weight once.
    {"key": "sandbag_lunge", "name": "Sandbag Lunge", "kind": "lift", "category": "squat", "family": "walking_lunge",
     "equipment": "sandbag", "load_type": "single", "sides": "both", "measures": ("weight", "distance", "time"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Barbell_Walking_Lunge",
     "aliases": ("sandbag walking lunge", "hyrox lunges")},
    # Near entry: the thruster, a squat into a press; the ball is thrown to a target. One ball: its weight.
    {"key": "wall_ball", "name": "Wall Ball", "kind": "lift", "category": "squat", "family": "wall_ball",
     "equipment": "medicine_ball", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("quadriceps", "triceps"), "muscle_source": "fedb_near",
     "source_entry": "Kettlebell_Thruster", "aliases": ("wall ball shot",)},
    # Near entry: the standing long jump. The burpee's push-up is not in it.
    {"key": "burpee_broad_jump", "name": "Burpee Broad Jump", "kind": "lift", "category": "squat",
     "family": "burpee_broad_jump", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "distance", "time"), "primary_muscles": ("quadriceps",),
     "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Standing_Long_Jump", "aliases": ("burpee jump", "hyrox burpees")},
    # Reps; a weighted vest is added weight.
    {"key": "box_jump", "name": "Box Jump", "kind": "lift", "category": "squat", "family": "box_jump",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("abductors", "adductors", "calves", "glutes",
     "quadriceps"), "muscle_source": "fedb", "source_entry": "Front_Box_Jump", "aliases": ("front box jump",
     "plyo box jump", "plyometric box jump")},
    # Near entry: mountain climbers, a burpee's plank and leg drive; the push-up and the jump are not in it.
    #   free-exercise-db has no burpee. Approved by the owner, 2026-11-19.
    {"key": "burpee", "name": "Burpee", "kind": "lift", "category": "squat", "family": "burpee",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("chest", "hamstrings", "shoulders"),
     "muscle_source": "fedb_near", "source_entry": "Mountain_Climbers",
     "aliases": ("full burpee", "chest to floor burpee", "burpy", "berpee")},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_chest_press", "name": "Band Chest Press", "kind": "lift", "category": "push", "family":
     "bench_press", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"), "muscle_source": "fedb_near",
     "source_entry": "Standing_Cable_Chest_Press", "aliases": ("band bench", "band bench press",
     "standing band chest press")},
    {"key": "reverse_grip_barbell_bench_press", "name": "Reverse-Grip Barbell Bench Press", "kind": "lift",
     "category": "push", "family": "reverse_grip_barbell_bench_press", "equipment": "barbell", "load_type":
     "bar_total", "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("triceps",),
     "secondary_muscles": ("chest", "shoulders"), "muscle_source": "fedb", "source_entry":
     "Reverse_Triceps_Bench_Press", "aliases": ("reverse grip bench", "reverse grip bench press")},
    # Its entry uses a free bar.
    {"key": "smith_jm_press", "name": "Smith JM Press", "kind": "lift", "category": "push", "family":
     "barbell_jm_press", "equipment": "smith", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "shoulders"), "muscle_source":
     "fedb_near", "source_entry": "JM_Press", "aliases": ("smith machine jm press",)},
    # Its entry uses one bell. Here one is in each hand.
    {"key": "kettlebell_floor_press", "name": "Kettlebell Floor Press", "kind": "lift", "category": "push",
     "family": "barbell_floor_press", "equipment": "kettlebell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb_near", "source_entry": "One-Arm_Kettlebell_Floor_Press", "aliases":
     ("kb floor press",)},
    {"key": "barbell_board_press", "name": "Barbell Board Press", "kind": "lift", "category": "push", "family":
     "barbell_board_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "forearms", "lats",
     "shoulders"), "muscle_source": "fedb", "source_entry": "Board_Press", "aliases": ("2 board press",
     "3 board press", "bench press with boards", "board press")},
    {"key": "barbell_pin_press", "name": "Barbell Pin Press", "kind": "lift", "category": "push", "family":
     "barbell_pin_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("triceps",), "secondary_muscles": ("chest", "forearms", "lats", "middle back",
     "shoulders"), "muscle_source": "fedb", "source_entry": "Pin_Presses", "aliases": ("dead bench",
     "pin bench press", "pin press")},
    {"key": "barbell_guillotine_press", "name": "Barbell Guillotine Press", "kind": "lift", "category": "push",
     "family": "barbell_guillotine_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Neck_Press", "aliases": ("guillotine bench press",
     "guillotine press")},
    # Its entry uses a bar.
    {"key": "plate_ground_to_overhead", "name": "Plate Ground-to-Overhead", "kind": "lift", "category": "hinge",
     "family": "plate_ground_to_overhead", "equipment": "plate", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("abdominals",
     "calves", "glutes", "hamstrings", "lower back", "middle back", "quadriceps", "traps", "triceps"),
     "muscle_source": "fedb_near", "source_entry": "Clean_and_Press"},
    # Its entry uses a free bar.
    {"key": "smith_front_squat", "name": "Smith Front Squat", "kind": "lift", "category": "squat", "family":
     "front_squat", "equipment": "smith", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source":
     "fedb_near", "source_entry": "Front_Barbell_Squat", "aliases": ("smith machine front squat",)},
    {"key": "band_squat", "name": "Band Squat", "kind": "lift", "category": "squat", "family": "back_squat",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings", "lower back"), "muscle_source":
     "fedb", "source_entry": "Squats_-_With_Bands"},
    # Its entry uses a bar. Here a dumbbell is held at each shoulder.
    {"key": "dumbbell_front_squat", "name": "Dumbbell Front Squat", "kind": "lift", "category": "squat", "family":
     "front_squat", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Front_Barbell_Squat", "aliases": ("db front squat",)},
    {"key": "dumbbell_sumo_squat", "name": "Dumbbell Sumo Squat", "kind": "lift", "category": "squat", "family":
     "dumbbell_sumo_squat", "equipment": "dumbbell", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("abdominals", "calves", "glutes",
     "hamstrings"), "muscle_source": "fedb", "source_entry": "Plie_Dumbbell_Squat", "aliases": ("db sumo squat",
     "dumbbell plie squat", "plie squat")},
    # Its entry starts standing. A pin squat starts at the bottom, off the rack's pins.
    {"key": "barbell_pin_squat", "name": "Barbell Pin Squat", "kind": "lift", "category": "squat", "family":
     "barbell_pin_squat", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings",
     "lower back"), "muscle_source": "fedb_near", "source_entry": "Barbell_Full_Squat", "aliases":
     ("anderson squat", "pin squat")},
    {"key": "barbell_hack_squat", "name": "Barbell Hack Squat", "kind": "lift", "category": "squat", "family":
     "barbell_hack_squat", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "forearms",
     "hamstrings"), "muscle_source": "fedb", "source_entry": "Barbell_Hack_Squat"},
    # Its entry faces out. Here the person faces the pad.
    {"key": "machine_reverse_hack_squat", "name": "Machine Reverse Hack Squat", "kind": "lift", "category":
     "squat", "family": "machine_reverse_hack_squat", "equipment": "machine", "load_type": "single", "sides":
     "both", "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves",
     "glutes", "hamstrings"), "muscle_source": "fedb_near", "source_entry": "Hack_Squat", "aliases":
     ("reverse hack squat",)},
    # Its entry slides on a rail. A V-squat swings on an arm.
    {"key": "machine_v_squat", "name": "Machine V-Squat", "kind": "lift", "category": "squat", "family":
     "machine_v_squat", "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Hack_Squat", "aliases": ("hammer strength v squat",
     "v squat")},
    # Its entry holds a kettlebell. Here the end of a bar is held.
    {"key": "landmine_squat", "name": "Landmine Squat", "kind": "lift", "category": "squat", "family":
     "landmine_squat", "equipment": "landmine", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings",
     "shoulders"), "muscle_source": "fedb_near", "source_entry": "Goblet_Squat", "aliases":
     ("landmine front squat", "landmine goblet squat")},
    # Its entry holds a kettlebell. Here a cable's handle is held.
    {"key": "cable_squat", "name": "Cable Squat", "kind": "lift", "category": "squat", "family": "cable_squat",
     "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings", "shoulders"),
     "muscle_source": "fedb_near", "source_entry": "Goblet_Squat", "aliases": ("cable goblet squat",)},
    # Its entry has no straps to hold.
    {"key": "suspension_squat", "name": "Suspension Squat", "kind": "lift", "category": "squat", "family":
     "suspension_squat", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Bodyweight_Squat"},
    {"key": "jump_squat", "name": "Jump Squat", "kind": "lift", "category": "squat", "family": "jump_squat",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source":
     "fedb", "source_entry": "Freehand_Jump_Squat"},
    # Its entry carries a bar and bends less.
    {"key": "cossack_squat", "name": "Cossack Squat", "kind": "lift", "category": "squat", "family":
     "cossack_squat", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "hamstrings", "lower back"),
     "muscle_source": "fedb_near", "source_entry": "Barbell_Side_Split_Squat", "aliases": ("cossack",)},
    # Its entry holds the free leg in front. Here it is held behind.
    {"key": "shrimp_squat", "name": "Shrimp Squat", "kind": "lift", "category": "squat", "family": "shrimp_squat",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings", "shoulders"),
     "muscle_source": "fedb_near", "source_entry": "Kettlebell_Pistol_Squat"},
    # Its entry uses dumbbells. Here a band is the load.
    {"key": "band_split_squat", "name": "Band Split Squat", "kind": "lift", "category": "squat", "family":
     "dumbbell_split_squat", "equipment": "band", "load_type": "band", "sides": "each", "measures": ("reps",),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("glutes", "hamstrings"), "muscle_source":
     "fedb_near", "source_entry": "Split_Squat_with_Dumbbells"},
    # Its entry walks. Here the person stays in one place.
    {"key": "bodyweight_lunge", "name": "Bodyweight Lunge", "kind": "lift", "category": "squat", "family":
     "dumbbell_lunge", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures":
     ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes",
     "hamstrings"), "muscle_source": "fedb_near", "source_entry": "Bodyweight_Walking_Lunge"},
    # Its entry walks forward.
    {"key": "bodyweight_reverse_lunge", "name": "Bodyweight Reverse Lunge", "kind": "lift", "category": "squat",
     "family": "dumbbell_reverse_lunge", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes",
     "hamstrings"), "muscle_source": "fedb_near", "source_entry": "Bodyweight_Walking_Lunge"},
    # Its entry walks forward. Here the step is to the side.
    {"key": "bodyweight_lateral_lunge", "name": "Bodyweight Lateral Lunge", "kind": "lift", "category": "squat",
     "family": "dumbbell_lateral_lunge", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes",
     "hamstrings"), "muscle_source": "fedb_near", "source_entry": "Bodyweight_Walking_Lunge", "aliases":
     ("bodyweight side lunge",)},
    {"key": "jumping_lunge", "name": "Jumping Lunge", "kind": "lift", "category": "squat", "family":
     "jumping_lunge", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb", "source_entry": "Split_Jump", "aliases": ("split jump",)},
    # Its entry uses dumbbells. Reps a leg.
    {"key": "kettlebell_lunge", "name": "Kettlebell Lunge", "kind": "lift", "category": "squat", "family":
     "dumbbell_lunge", "equipment": "kettlebell", "load_type": "per_hand", "sides": "each", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Dumbbell_Lunges", "aliases": ("kb lunge",)},
    # Its entry uses a free bar. Reps a leg.
    {"key": "smith_lunge", "name": "Smith Lunge", "kind": "lift", "category": "squat", "family": "dumbbell_lunge",
     "equipment": "smith", "load_type": "single", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source":
     "fedb_near", "source_entry": "Barbell_Lunge", "aliases": ("smith machine lunge",)},
    # Its entry steps forward. Here the step is to the side.
    {"key": "dumbbell_lateral_lunge", "name": "Dumbbell Lateral Lunge", "kind": "lift", "category": "squat",
     "family": "dumbbell_lateral_lunge", "equipment": "dumbbell", "load_type": "per_hand", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes",
     "hamstrings"), "muscle_source": "fedb_near", "source_entry": "Dumbbell_Lunges", "aliases":
     ("db lateral lunge", "db side lunge", "dumbbell side lunge")},
    # Its entry steps forward. Here the back foot crosses behind.
    {"key": "dumbbell_curtsy_lunge", "name": "Dumbbell Curtsy Lunge", "kind": "lift", "category": "squat",
     "family": "dumbbell_curtsy_lunge", "equipment": "dumbbell", "load_type": "per_hand", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes",
     "hamstrings"), "muscle_source": "fedb_near", "source_entry": "Dumbbell_Lunges", "aliases": ("curtsy lunge",
     "curtsy squat", "db curtsy lunge")},
    # Its entry uses a free bar. Reps a leg.
    {"key": "smith_reverse_lunge", "name": "Smith Reverse Lunge", "kind": "lift", "category": "squat", "family":
     "dumbbell_reverse_lunge", "equipment": "smith", "load_type": "single", "sides": "each", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Dumbbell_Rear_Lunge", "aliases":
     ("smith machine reverse lunge",)},
    # Its entry holds dumbbells. Reps a leg.
    {"key": "bodyweight_step_up", "name": "Bodyweight Step-Up", "kind": "lift", "category": "squat", "family":
     "step_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Dumbbell_Step_Ups"},
    # Its entry is a burpee's, whose work it starts with. The dumbbells then go overhead.
    {"key": "dumbbell_devil_press", "name": "Dumbbell Devil Press", "kind": "lift", "category": "hinge", "family":
     "dumbbell_devil_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("chest", "hamstrings",
     "shoulders"), "muscle_source": "fedb_near", "source_entry": "Mountain_Climbers", "aliases": ("db devil press",
     "devil press")},
    # Its entry is a burpee's, whose work it starts with. A row, a clean and a press follow.
    {"key": "dumbbell_man_maker", "name": "Dumbbell Man Maker", "kind": "lift", "category": "hinge", "family":
     "dumbbell_man_maker", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("chest", "hamstrings",
     "shoulders"), "muscle_source": "fedb_near", "source_entry": "Mountain_Climbers", "aliases": ("db man maker",
     "man maker")},
    # Its entry uses a free bar.
    {"key": "smith_deadlift", "name": "Smith Deadlift", "kind": "lift", "category": "hinge", "family": "deadlift",
     "equipment": "smith", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lower back",), "secondary_muscles": ("calves", "forearms", "glutes", "hamstrings",
     "lats", "middle back", "quadriceps", "traps"), "muscle_source": "fedb_near", "source_entry":
     "Barbell_Deadlift", "aliases": ("smith machine deadlift",)},
    # Its entry adds bands to a bar. Here a band is the load.
    {"key": "band_deadlift", "name": "Band Deadlift", "kind": "lift", "category": "hinge", "family": "deadlift",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("lower back",), "secondary_muscles": ("forearms", "glutes", "hamstrings", "middle back", "quadriceps",
     "traps"), "muscle_source": "fedb_near", "source_entry": "Deadlift_with_Bands"},
    {"key": "snatch_grip_deadlift", "name": "Snatch-Grip Deadlift", "kind": "lift", "category": "hinge", "family":
     "snatch_grip_deadlift", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("forearms", "glutes",
     "lower back", "quadriceps", "traps"), "muscle_source": "fedb", "source_entry": "Snatch_Deadlift", "aliases":
     ("barbell snatch grip deadlift",)},
    {"key": "barbell_jefferson_deadlift", "name": "Barbell Jefferson Deadlift", "kind": "lift", "category":
     "hinge", "family": "barbell_jefferson_deadlift", "equipment": "barbell", "load_type": "bar_total", "sides":
     "both", "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves",
     "glutes", "hamstrings", "lower back", "traps"), "muscle_source": "fedb", "source_entry": "Jefferson_Squats",
     "aliases": ("jefferson deadlift", "jefferson lift", "jefferson squat")},
    # Its entry uses a bar. Here a band is the load.
    {"key": "band_romanian_deadlift", "name": "Band Romanian Deadlift", "kind": "lift", "category": "hinge",
     "family": "romanian_deadlift", "equipment": "band", "load_type": "band", "sides": "both", "measures":
     ("reps",), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes", "lower back"),
     "muscle_source": "fedb_near", "source_entry": "Romanian_Deadlift", "aliases": ("band rdl",)},
    # Its entry uses a straight bar.
    {"key": "trap_bar_romanian_deadlift", "name": "Trap Bar Romanian Deadlift", "kind": "lift", "category":
     "hinge", "family": "romanian_deadlift", "equipment": "trap_bar", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes",
     "lower back"), "muscle_source": "fedb_near", "source_entry": "Romanian_Deadlift", "aliases":
     ("trap bar rdl",)},
    # Its entry uses a bar held in both hands. Here one end is on the floor.
    {"key": "landmine_romanian_deadlift", "name": "Landmine Romanian Deadlift", "kind": "lift", "category":
     "hinge", "family": "romanian_deadlift", "equipment": "landmine", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes",
     "lower back"), "muscle_source": "fedb_near", "source_entry": "Romanian_Deadlift", "aliases":
     ("landmine rdl",)},
    # Its entry uses a bar.
    {"key": "cable_romanian_deadlift", "name": "Cable Romanian Deadlift", "kind": "lift", "category": "hinge",
     "family": "romanian_deadlift", "equipment": "cable", "load_type": "single", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes",
     "lower back"), "muscle_source": "fedb_near", "source_entry": "Romanian_Deadlift", "aliases": ("cable rdl",)},
    {"key": "band_good_morning", "name": "Band Good Morning", "kind": "lift", "category": "hinge", "family":
     "good_morning", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("glutes", "lower back"), "muscle_source": "fedb",
     "source_entry": "Band_Good_Morning"},
    # Its entry uses a free bar.
    {"key": "smith_good_morning", "name": "Smith Good Morning", "kind": "lift", "category": "hinge", "family":
     "good_morning", "equipment": "smith", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("abdominals", "glutes", "lower back"),
     "muscle_source": "fedb_near", "source_entry": "Good_Morning", "aliases": ("smith machine good morning",)},
    # Its entry carries a bar.
    {"key": "bodyweight_hip_thrust", "name": "Bodyweight Hip Thrust", "kind": "lift", "category": "hinge",
     "family": "hip_thrust", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("glutes",), "secondary_muscles": ("calves", "hamstrings"),
     "muscle_source": "fedb_near", "source_entry": "Barbell_Hip_Thrust"},
    # Its entry lies on the floor. Here the back is on a bench.
    {"key": "single_leg_hip_thrust", "name": "Single-Leg Hip Thrust", "kind": "lift", "category": "hinge",
     "family": "single_leg_hip_thrust", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("glutes",), "secondary_muscles": ("hamstrings",),
     "muscle_source": "fedb_near", "source_entry": "Single_Leg_Glute_Bridge"},
    # Its entry lies on the floor. Here the back is on a bench.
    {"key": "band_hip_thrust", "name": "Band Hip Thrust", "kind": "lift", "category": "hinge", "family":
     "hip_thrust", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("glutes",), "secondary_muscles": ("calves", "hamstrings"), "muscle_source": "fedb_near",
     "source_entry": "Hip_Lift_with_Band"},
    {"key": "band_glute_bridge", "name": "Band Glute Bridge", "kind": "lift", "category": "hinge", "family":
     "glute_bridge", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("glutes",), "secondary_muscles": ("calves", "hamstrings"), "muscle_source": "fedb",
     "source_entry": "Hip_Lift_with_Band"},
    # Its entry has the feet flat. Here the soles are together.
    {"key": "frog_pump", "name": "Frog Pump", "kind": "lift", "category": "hinge", "family": "frog_pump",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("glutes",), "secondary_muscles": ("hamstrings",), "muscle_source": "fedb_near",
     "source_entry": "Butt_Lift_Bridge"},
    {"key": "donkey_kick", "name": "Donkey Kick", "kind": "lift", "category": "accessory", "family": "donkey_kick",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("glutes",), "secondary_muscles": ("hamstrings",), "muscle_source": "fedb", "source_entry":
     "Glute_Kickback", "aliases": ("bodyweight glute kickback", "quadruped hip extension")},
    # Its entry uses a machine. Here one knee is lifted to the side, on hands and knees.
    {"key": "fire_hydrant", "name": "Fire Hydrant", "kind": "lift", "category": "accessory", "family":
     "fire_hydrant", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight",
     "reps"), "primary_muscles": ("abductors",), "secondary_muscles": ("glutes",), "muscle_source": "fedb_near",
     "source_entry": "Thigh_Abductor"},
    # Its entry uses a machine. Here one knee is lifted to the side against a band.
    {"key": "band_fire_hydrant", "name": "Band Fire Hydrant", "kind": "lift", "category": "accessory", "family":
     "fire_hydrant", "equipment": "band", "load_type": "band", "sides": "each", "measures": ("reps",),
     "primary_muscles": ("abductors",), "secondary_muscles": ("glutes",), "muscle_source": "fedb_near",
     "source_entry": "Thigh_Abductor"},
    # Its entry uses a machine. Here one knee is lifted, lying on the side.
    {"key": "clamshell", "name": "Clamshell", "kind": "lift", "category": "accessory", "family": "clamshell",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures": ("weight", "reps"),
     "primary_muscles": ("abductors",), "secondary_muscles": ("glutes",), "muscle_source": "fedb_near",
     "source_entry": "Thigh_Abductor", "aliases": ("clam",)},
    # Its entry uses a machine. Here one knee is lifted against a band, lying on the side.
    {"key": "band_clamshell", "name": "Band Clamshell", "kind": "lift", "category": "accessory", "family":
     "clamshell", "equipment": "band", "load_type": "band", "sides": "each", "measures": ("reps",),
     "primary_muscles": ("abductors",), "secondary_muscles": ("glutes",), "muscle_source": "fedb_near",
     "source_entry": "Thigh_Abductor", "aliases": ("band clam",)},
    # Its entry uses a machine. The entry named Side Leg Raises is for the inner thigh.
    {"key": "side_lying_leg_raise", "name": "Side-Lying Leg Raise", "kind": "lift", "category": "accessory",
     "family": "side_lying_leg_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("abductors",), "secondary_muscles": ("glutes",),
     "muscle_source": "fedb_near", "source_entry": "Thigh_Abductor", "aliases": ("side leg raise",
     "side lying hip abduction")},
    {"key": "band_pull_through", "name": "Band Pull-Through", "kind": "lift", "category": "hinge", "family":
     "cable_pull_through", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("glutes", "lower back"), "muscle_source": "fedb",
     "source_entry": "Band_Good_Morning_Pull_Through"},
    # Its entry stops at the hips. A high pull goes on to the chest.
    {"key": "barbell_high_pull", "name": "Barbell High Pull", "kind": "lift", "category": "hinge", "family":
     "barbell_high_pull", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("forearms", "glutes", "hamstrings",
     "lower back", "traps"), "muscle_source": "fedb_near", "source_entry": "Clean_Pull", "aliases":
     ("bb high pull", "clean high pull")},
    # Its entry uses a bar.
    {"key": "sandbag_clean", "name": "Sandbag Clean", "kind": "lift", "category": "hinge", "family":
     "sandbag_clean", "equipment": "sandbag", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "forearms", "glutes",
     "lower back", "quadriceps", "shoulders", "traps"), "muscle_source": "fedb_near", "source_entry": "Clean"},
    # Its entry lifts a stone to a platform.
    {"key": "sandbag_over_shoulder", "name": "Sandbag Over Shoulder", "kind": "lift", "category": "hinge",
     "family": "sandbag_over_shoulder", "equipment": "sandbag", "load_type": "single", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("lower back",), "secondary_muscles": ("abdominals", "adductors",
     "biceps", "calves", "forearms", "glutes", "hamstrings", "middle back", "quadriceps", "traps"),
     "muscle_source": "fedb_near", "source_entry": "Atlas_Stones"},
    {"key": "atlas_stone_lift", "name": "Atlas Stone Lift", "kind": "lift", "category": "hinge", "family":
     "atlas_stone_lift", "equipment": "other", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("lower back",), "secondary_muscles": ("abdominals", "adductors", "biceps",
     "calves", "forearms", "glutes", "hamstrings", "middle back", "quadriceps", "traps"), "muscle_source": "fedb",
     "source_entry": "Atlas_Stones", "aliases": ("atlas stone", "atlas stone load", "stone lift",
     "stone to shoulder")},
    {"key": "dumbbell_clean", "name": "Dumbbell Clean", "kind": "lift", "category": "hinge", "family": "clean",
     "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "forearms", "glutes", "lower back",
     "quadriceps", "shoulders", "traps"), "muscle_source": "fedb", "source_entry": "Dumbbell_Clean", "aliases":
     ("db clean", "db hang clean", "dumbbell hang clean", "dumbbell power clean")},
    # Its entry is caught in a full squat. Here it is caught high.
    {"key": "barbell_hang_power_clean", "name": "Barbell Hang Power Clean", "kind": "lift", "category": "hinge",
     "family": "barbell_hang_power_clean", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves",
     "forearms", "glutes", "hamstrings", "lower back", "shoulders", "traps"), "muscle_source": "fedb_near",
     "source_entry": "Hang_Clean", "aliases": ("hang power clean",)},
    {"key": "barbell_clean_and_press", "name": "Barbell Clean and Press", "kind": "lift", "category": "hinge",
     "family": "barbell_clean_and_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("abdominals",
     "calves", "glutes", "hamstrings", "lower back", "middle back", "quadriceps", "traps", "triceps"),
     "muscle_source": "fedb", "source_entry": "Clean_and_Press", "aliases": ("bb clean and press",)},
    # Its entry uses a bar.
    {"key": "dumbbell_clean_and_press", "name": "Dumbbell Clean and Press", "kind": "lift", "category": "hinge",
     "family": "barbell_clean_and_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("abdominals",
     "calves", "glutes", "hamstrings", "lower back", "middle back", "quadriceps", "traps", "triceps"),
     "muscle_source": "fedb_near", "source_entry": "Clean_and_Press", "aliases": ("db clean and press",)},
    {"key": "barbell_hang_snatch", "name": "Barbell Hang Snatch", "kind": "lift", "category": "hinge", "family":
     "barbell_hang_snatch", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("abdominals", "calves",
     "forearms", "glutes", "lower back", "quadriceps", "shoulders", "traps"), "muscle_source": "fedb",
     "source_entry": "Hang_Snatch", "aliases": ("hang snatch",)},
    {"key": "barbell_snatch_pull", "name": "Barbell Snatch Pull", "kind": "lift", "category": "hinge", "family":
     "barbell_snatch_pull", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes",
     "lower back", "quadriceps", "traps"), "muscle_source": "fedb", "source_entry": "Snatch_Pull", "aliases":
     ("snatch high pull", "snatch pull")},
    # Its entry uses a bar. Here one dumbbell goes up in one hand. Reps an arm.
    {"key": "dumbbell_snatch", "name": "Dumbbell Snatch", "kind": "lift", "category": "hinge", "family":
     "dumbbell_snatch", "equipment": "dumbbell", "load_type": "single", "sides": "each", "measures": ("weight",
     "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes", "lower back",
     "quadriceps", "shoulders", "traps", "triceps"), "muscle_source": "fedb_near", "source_entry": "Power_Snatch",
     "aliases": ("alternating dumbbell snatch", "db snatch", "dumbbell power snatch",
     "single arm dumbbell snatch")},
    # Its entry ends in a jerk. Here the bell is pressed. Reps an arm.
    {"key": "kettlebell_clean_and_press", "name": "Kettlebell Clean and Press", "kind": "lift", "category":
     "hinge", "family": "barbell_clean_and_press", "equipment": "kettlebell", "load_type": "single", "sides":
     "each", "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "One-Arm_Kettlebell_Clean_and_Jerk", "aliases":
     ("kb clean and press", "kettlebell clean and jerk", "single arm kettlebell clean and press")},
    {"key": "seated_barbell_overhead_press", "name": "Seated Barbell Overhead Press", "kind": "lift", "category":
     "push", "family": "seated_barbell_overhead_press", "equipment": "barbell", "load_type": "bar_total", "sides":
     "both", "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Seated_Barbell_Military_Press", "aliases": ("seated barbell press",
     "seated barbell shoulder press", "seated military press", "seated ohp")},
    {"key": "behind_the_neck_barbell_press", "name": "Behind-the-Neck Barbell Press", "kind": "lift", "category":
     "push", "family": "behind_the_neck_barbell_press", "equipment": "barbell", "load_type": "bar_total", "sides":
     "both", "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Standing_Barbell_Press_Behind_Neck", "aliases":
     ("behind the neck press", "behind the neck shoulder press", "btn press")},
    {"key": "single_arm_dumbbell_overhead_press", "name": "Single-Arm Dumbbell Overhead Press", "kind": "lift",
     "category": "push", "family": "overhead_press", "equipment": "dumbbell", "load_type": "single", "sides":
     "each", "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb", "source_entry": "Dumbbell_One-Arm_Shoulder_Press", "aliases":
     ("single arm dumbbell shoulder press",)},
    {"key": "cable_shoulder_press", "name": "Cable Shoulder Press", "kind": "lift", "category": "push", "family":
     "overhead_press", "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",), "muscle_source": "fedb",
     "source_entry": "Cable_Shoulder_Press", "aliases": ("cable overhead press",)},
    {"key": "band_overhead_press", "name": "Band Overhead Press", "kind": "lift", "category": "push", "family":
     "overhead_press", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",), "muscle_source": "fedb", "source_entry":
     "Shoulder_Press_-_With_Bands", "aliases": ("band shoulder press",)},
    {"key": "kettlebell_push_press", "name": "Kettlebell Push Press", "kind": "lift", "category": "push", "family":
     "push_press", "equipment": "kettlebell", "load_type": "single", "sides": "each", "measures": ("weight",
     "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("calves", "quadriceps", "triceps"),
     "muscle_source": "fedb", "source_entry": "One-Arm_Kettlebell_Push_Press", "aliases": ("kb push press",)},
    # Its entry holds the bell the usual way up. Here it is upside down. Reps an arm.
    {"key": "kettlebell_bottoms_up_press", "name": "Kettlebell Bottoms-Up Press", "kind": "lift", "category":
     "push", "family": "kettlebell_bottoms_up_press", "equipment": "kettlebell", "load_type": "single", "sides":
     "each", "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",),
     "muscle_source": "fedb_near", "source_entry": "One-Arm_Kettlebell_Military_Press_To_The_Side", "aliases":
     ("bottoms up press",)},
    # Its entry uses a bar.
    {"key": "dumbbell_push_press", "name": "Dumbbell Push Press", "kind": "lift", "category": "push", "family":
     "push_press", "equipment": "dumbbell", "load_type": "per_hand", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("quadriceps", "triceps"), "muscle_source":
     "fedb_near", "source_entry": "Push_Press", "aliases": ("db push press",)},
    {"key": "log_press", "name": "Log Press", "kind": "lift", "category": "push", "family": "log_press",
     "equipment": "other", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("abdominals", "chest", "glutes", "hamstrings",
     "lower back", "middle back", "quadriceps", "traps", "triceps"), "muscle_source": "fedb", "source_entry":
     "Log_Lift", "aliases": ("log clean and press", "strongman log press")},
    # Its entry uses a thinner bar.
    {"key": "barbell_axle_press", "name": "Barbell Axle Press", "kind": "lift", "category": "push", "family":
     "barbell_axle_press", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("abdominals", "calves", "glutes",
     "hamstrings", "lower back", "middle back", "quadriceps", "traps", "triceps"), "muscle_source": "fedb_near",
     "source_entry": "Clean_and_Press", "aliases": ("axle bar press", "axle clean and press", "axle press")},
    # Its entry has no band. Here a band over the back adds the load.
    {"key": "band_push_up", "name": "Band Push-Up", "kind": "lift", "category": "push", "family": "push_up",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("chest",), "secondary_muscles": ("shoulders", "triceps"), "muscle_source": "fedb_near", "source_entry":
     "Pushups", "aliases": ("push up against a band",)},
    {"key": "wide_grip_push_up", "name": "Wide-Grip Push-Up", "kind": "lift", "category": "push", "family":
     "wide_grip_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("abdominals", "shoulders",
     "triceps"), "muscle_source": "fedb", "source_entry": "Push-Up_Wide"},
    # Its entry is on the toes.
    {"key": "knee_push_up", "name": "Knee Push-Up", "kind": "lift", "category": "push", "family": "knee_push_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"), "muscle_source": "fedb_near",
     "source_entry": "Pushups", "aliases": ("kneeling push up",)},
    # Its entry is on the floor. Here the hands are on a wall.
    {"key": "wall_push_up", "name": "Wall Push-Up", "kind": "lift", "category": "push", "family": "wall_push_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"), "muscle_source": "fedb_near",
     "source_entry": "Pushups"},
    # Its entry uses one arm alone. Here the other arm is kept long.
    {"key": "archer_push_up", "name": "Archer Push-Up", "kind": "lift", "category": "push", "family":
     "archer_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures":
     ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb_near", "source_entry": "Single-Arm_Push-Up"},
    {"key": "one_arm_push_up", "name": "One-Arm Push-Up", "kind": "lift", "category": "push", "family":
     "one_arm_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each", "measures":
     ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Single-Arm_Push-Up", "aliases": ("one handed push up",)},
    {"key": "plyometric_push_up", "name": "Plyometric Push-Up", "kind": "lift", "category": "push", "family":
     "plyometric_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Plyo_Push-up", "aliases": ("clap push up", "plyo push up")},
    {"key": "suspension_push_up", "name": "Suspension Push-Up", "kind": "lift", "category": "push", "family":
     "suspension_push_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Suspended_Push-Up", "aliases": ("ring push up",
     "suspension chest press", "trx chest press")},
    # Its entry is upside down. Here the feet stay on the floor.
    {"key": "pike_push_up", "name": "Pike Push-Up", "kind": "lift", "category": "push", "family": "pike_push_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",), "muscle_source": "fedb_near",
     "source_entry": "Handstand_Push-Ups", "aliases": ("pike press",)},
    # Its entry is a push-up. Here it is held.
    {"key": "handstand_hold", "name": "Handstand Hold", "kind": "lift", "category": "push", "family":
     "handstand_hold", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "time"), "primary_muscles": ("shoulders",), "secondary_muscles": ("triceps",), "muscle_source":
     "fedb_near", "source_entry": "Handstand_Push-Ups", "aliases": ("handstand", "wall handstand")},
    {"key": "ring_dip", "name": "Ring Dip", "kind": "lift", "category": "push", "family": "ring_dip", "equipment":
     "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"), "primary_muscles":
     ("triceps",), "secondary_muscles": ("chest", "shoulders"), "muscle_source": "fedb", "source_entry":
     "Ring_Dips"},
    # Its entry has no help. Here a band gives some.
    {"key": "band_assisted_dip", "name": "Band-Assisted Dip", "kind": "lift", "category": "push", "family": "dip",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("triceps",), "secondary_muscles": ("chest", "shoulders"), "muscle_source": "fedb_near", "source_entry":
     "Parallel_Bar_Dip", "aliases": ("band dip", "banded dip")},
    # Its entry stops at the chin.
    {"key": "chest_to_bar_pull_up", "name": "Chest-to-Bar Pull-Up", "kind": "lift", "category": "pull", "family":
     "chest_to_bar_pull_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "middle back"),
     "muscle_source": "fedb_near", "source_entry": "Pullups", "aliases": ("c2b", "chest to bar", "ctb",
     "ctb pull up")},
    {"key": "scapular_pull_up", "name": "Scapular Pull-Up", "kind": "lift", "category": "pull", "family":
     "scapular_pull_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("traps",), "secondary_muscles": ("lats", "middle back"),
     "muscle_source": "fedb", "source_entry": "Scapular_Pull-Up", "aliases": ("scap pull up",)},
    {"key": "ring_muscle_up", "name": "Ring Muscle-Up", "kind": "lift", "category": "pull", "family":
     "ring_muscle_up", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("lats",), "secondary_muscles": ("abdominals", "biceps", "forearms",
     "middle back", "shoulders", "traps", "triceps"), "muscle_source": "fedb", "source_entry": "Muscle_Up"},
    {"key": "rope_climb", "name": "Rope Climb", "kind": "lift", "category": "pull", "family": "rope_climb",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "forearms", "middle back", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Rope_Climb"},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_lat_pulldown", "name": "Band Lat Pulldown", "kind": "lift", "category": "pull", "family":
     "lat_pulldown", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "middle back", "shoulders"), "muscle_source":
     "fedb_near", "source_entry": "Wide-Grip_Lat_Pulldown", "aliases": ("band pulldown",)},
    {"key": "behind_the_neck_cable_pulldown", "name": "Behind-the-Neck Cable Pulldown", "kind": "lift", "category":
     "pull", "family": "behind_the_neck_cable_pulldown", "equipment": "cable", "load_type": "single", "sides":
     "both", "measures": ("weight", "reps"), "primary_muscles": ("lats",), "secondary_muscles": ("biceps",
     "middle back", "shoulders"), "muscle_source": "fedb", "source_entry": "Wide-Grip_Pulldown_Behind_The_Neck",
     "aliases": ("behind the neck lat pulldown", "behind the neck pulldown")},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_straight_arm_pulldown", "name": "Band Straight-Arm Pulldown", "kind": "lift", "category": "pull",
     "family": "straight_arm_pulldown", "equipment": "band", "load_type": "band", "sides": "both", "measures":
     ("reps",), "primary_muscles": ("lats",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Straight-Arm_Pulldown", "aliases": ("band lat prayer",)},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_row", "name": "Band Row", "kind": "lift", "category": "pull", "family": "seated_cable_row",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("middle back",), "secondary_muscles": ("biceps", "lats", "shoulders"), "muscle_source": "fedb_near",
     "source_entry": "Seated_Cable_Rows", "aliases": ("band seated row", "bent over band row", "seated band row")},
    {"key": "dumbbell_renegade_row", "name": "Dumbbell Renegade Row", "kind": "lift", "category": "pull", "family":
     "dumbbell_renegade_row", "equipment": "dumbbell", "load_type": "per_hand", "sides": "each", "measures":
     ("weight", "reps"), "primary_muscles": ("middle back",), "secondary_muscles": ("abdominals", "biceps",
     "chest", "lats", "triceps"), "muscle_source": "fedb", "source_entry": "Alternating_Renegade_Row", "aliases":
     ("db renegade row", "plank row", "renegade row")},
    # Its entry uses a close grip.
    {"key": "wide_grip_cable_row", "name": "Wide-Grip Cable Row", "kind": "lift", "category": "pull", "family":
     "wide_grip_cable_row", "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("middle back",), "secondary_muscles": ("biceps", "lats", "shoulders"),
     "muscle_source": "fedb_near", "source_entry": "Seated_Cable_Rows", "aliases": ("wide grip seated cable row",
     "wide grip seated row")},
    # Its entry pulls from in front, not from below.
    {"key": "plate_loaded_low_row", "name": "Plate-Loaded Low Row", "kind": "lift", "category": "pull", "family":
     "plate_loaded_low_row", "equipment": "plate_loaded", "load_type": "single", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("lats",), "secondary_muscles": ("biceps", "middle back"),
     "muscle_source": "fedb_near", "source_entry": "Leverage_Iso_Row", "aliases": ("low row machine",)},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_face_pull", "name": "Band Face Pull", "kind": "lift", "category": "pull", "family": "face_pull",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("shoulders",), "secondary_muscles": ("middle back",), "muscle_source": "fedb_near", "source_entry":
     "Face_Pull"},
    # Its entry uses a cable. Here the body hangs back from the straps.
    {"key": "suspension_face_pull", "name": "Suspension Face Pull", "kind": "lift", "category": "pull", "family":
     "suspension_face_pull", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("middle back",), "muscle_source":
     "fedb_near", "source_entry": "Face_Pull", "aliases": ("ring face pull",)},
    # Its entry uses a straight bar.
    {"key": "ez_bar_upright_row", "name": "EZ Bar Upright Row", "kind": "lift", "category": "pull", "family":
     "barbell_upright_row", "equipment": "ez_bar", "load_type": "bar_total", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("traps",), "muscle_source":
     "fedb_near", "source_entry": "Upright_Barbell_Row"},
    {"key": "band_upright_row", "name": "Band Upright Row", "kind": "lift", "category": "pull", "family":
     "barbell_upright_row", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("traps",), "secondary_muscles": ("shoulders",), "muscle_source": "fedb", "source_entry":
     "Upright_Row_-_With_Bands"},
    # Its entry holds the weight at the sides. The weight here is all that is held.
    {"key": "overhead_carry", "name": "Overhead Carry", "kind": "lift", "category": "carry", "family":
     "overhead_carry", "equipment": "dumbbell", "load_type": "single", "sides": "both", "measures": ("weight",
     "distance", "time"), "primary_muscles": ("forearms",), "secondary_muscles": ("abdominals", "glutes",
     "hamstrings", "lower back", "quadriceps", "traps"), "muscle_source": "fedb_near", "source_entry":
     "Farmers_Walk", "aliases": ("dumbbell overhead carry", "overhead walk")},
    # Its entry uses a frame like it.
    {"key": "trap_bar_carry", "name": "Trap Bar Carry", "kind": "lift", "category": "carry", "family":
     "trap_bar_carry", "equipment": "trap_bar", "load_type": "bar_total", "sides": "both", "measures": ("weight",
     "distance", "time"), "primary_muscles": ("forearms",), "secondary_muscles": ("abdominals", "calves", "glutes",
     "hamstrings", "lower back", "quadriceps", "traps"), "muscle_source": "fedb_near", "source_entry":
     "Rickshaw_Carry", "aliases": ("trap bar farmers carry",)},
    # Its entry sets the bag down on a platform at the end.
    {"key": "sandbag_carry", "name": "Sandbag Carry", "kind": "lift", "category": "carry", "family":
     "sandbag_carry", "equipment": "sandbag", "load_type": "single", "sides": "both", "measures": ("weight",
     "distance", "time"), "primary_muscles": ("quadriceps",), "secondary_muscles": ("abdominals", "biceps",
     "calves", "forearms", "glutes", "hamstrings", "lower back", "middle back", "shoulders", "traps"),
     "muscle_source": "fedb_near", "source_entry": "Sandbag_Load", "aliases": ("bear hug carry",
     "sandbag bear hug carry")},
    {"key": "yoke_walk", "name": "Yoke Walk", "kind": "lift", "category": "carry", "family": "yoke_walk",
     "equipment": "other", "load_type": "single", "sides": "both", "measures": ("weight", "distance", "time"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("abdominals", "abductors", "adductors", "calves",
     "glutes", "hamstrings", "lower back"), "muscle_source": "fedb", "source_entry": "Yoke_Walk", "aliases":
     ("super yoke", "yoke carry")},
    # Its entry lies on the front. Here the body is held up, facing up.
    {"key": "reverse_plank", "name": "Reverse Plank", "kind": "lift", "category": "core", "family":
     "reverse_plank", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight",
     "time"), "primary_muscles": ("lower back",), "secondary_muscles": ("glutes", "hamstrings"), "muscle_source":
     "fedb_near", "source_entry": "Superman"},
    # Its entry is held still. Here one hand leaves the floor at a time.
    {"key": "plank_shoulder_tap", "name": "Plank Shoulder Tap", "kind": "lift", "category": "core", "family":
     "plank_shoulder_tap", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Plank", "aliases": ("plank tap", "shoulder tap")},
    # Its entry stops lower. Here the knees go up to the elbows.
    {"key": "knees_to_elbow", "name": "Knees-to-Elbow", "kind": "lift", "category": "core", "family":
     "knees_to_elbow", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Hanging_Leg_Raise", "aliases": ("k2e",)},
    # Its entry lifts the legs alone. Here the whole body is lifted from the shoulders.
    {"key": "dragon_flag", "name": "Dragon Flag", "kind": "lift", "category": "core", "family": "dragon_flag",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry":
     "Flat_Bench_Lying_Leg_Raise"},
    # Its entry lifts the legs. Here they are swung from side to side.
    {"key": "windshield_wiper", "name": "Windshield Wiper", "kind": "lift", "category": "core", "family":
     "windshield_wiper", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Hanging_Leg_Raise", "aliases": ("hanging windshield wiper", "windscreen wiper")},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_crunch", "name": "Band Crunch", "kind": "lift", "category": "core", "family": "crunch",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry": "Cable_Crunch",
     "aliases": ("kneeling band crunch",)},
    # Its entry lies on the floor.
    {"key": "ghd_sit_up", "name": "GHD Sit-Up", "kind": "lift", "category": "core", "family": "ghd_sit_up",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry":
     "Sit-Up", "aliases": ("glute ham developer sit up",)},
    {"key": "oblique_crunch", "name": "Oblique Crunch", "kind": "lift", "category": "core", "family":
     "oblique_crunch", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Oblique_Crunches", "aliases": ("side crunch",)},
    {"key": "heel_touch", "name": "Heel Touch", "kind": "lift", "category": "core", "family": "heel_touch",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry":
     "Alternate_Heel_Touchers", "aliases": ("alternating heel touch", "heel tap", "penguin crunch")},
    # Its entry bends the knees, with the feet on a ball.
    {"key": "suspension_pike", "name": "Suspension Pike", "kind": "lift", "category": "core", "family":
     "suspension_pike", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Exercise_Ball_Pull-In"},
    {"key": "barbell_ab_rollout", "name": "Barbell Ab Rollout", "kind": "lift", "category": "core", "family":
     "barbell_ab_rollout", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": ("lower back", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Barbell_Ab_Rollout_-_On_Knees", "aliases": ("barbell rollout",)},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_pallof_press", "name": "Band Pallof Press", "kind": "lift", "category": "core", "family":
     "pallof_press", "equipment": "band", "load_type": "band", "sides": "each", "measures": ("reps",),
     "primary_muscles": ("abdominals",), "secondary_muscles": ("chest", "shoulders", "triceps"), "muscle_source":
     "fedb_near", "source_entry": "Pallof_Press", "aliases": ("band anti-rotation press",)},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_woodchop", "name": "Band Woodchop", "kind": "lift", "category": "core", "family":
     "cable_woodchop", "equipment": "band", "load_type": "band", "sides": "each", "measures": ("reps",),
     "primary_muscles": ("abdominals",), "secondary_muscles": ("shoulders",), "muscle_source": "fedb_near",
     "source_entry": "Standing_Cable_Wood_Chop", "aliases": ("band woodchopper",)},
    {"key": "landmine_rotation", "name": "Landmine Rotation", "kind": "lift", "category": "core", "family":
     "landmine_rotation", "equipment": "landmine", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": ("glutes", "lower back", "shoulders"),
     "muscle_source": "fedb", "source_entry": "Landmine_180s", "aliases": ("landmine 180", "landmine rainbow",
     "landmine twist")},
    # Its entry uses a dumbbell.
    {"key": "cable_side_bend", "name": "Cable Side Bend", "kind": "lift", "category": "core", "family":
     "dumbbell_side_bend", "equipment": "cable", "load_type": "single", "sides": "each", "measures": ("weight",
     "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Dumbbell_Side_Bend"},
    {"key": "medicine_ball_chest_pass", "name": "Medicine Ball Chest Pass", "kind": "lift", "category": "push",
     "family": "medicine_ball_chest_pass", "equipment": "medicine_ball", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Medicine_Ball_Chest_Pass", "aliases": ("med ball chest throw",)},
    # Its entry hands the ball on. Here it is thrown.
    {"key": "medicine_ball_rotational_throw", "name": "Medicine Ball Rotational Throw", "kind": "lift", "category":
     "core", "family": "medicine_ball_rotational_throw", "equipment": "medicine_ball", "load_type": "single",
     "sides": "each", "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles":
     ("shoulders",), "muscle_source": "fedb_near", "source_entry": "Medicine_Ball_Full_Twist"},
    {"key": "band_chest_fly", "name": "Band Chest Fly", "kind": "lift", "category": "accessory", "family":
     "dumbbell_fly", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("chest",), "secondary_muscles": ("biceps", "shoulders"), "muscle_source": "fedb",
     "source_entry": "Cross_Over_-_With_Bands", "aliases": ("band crossover", "band fly")},
    # Its entry uses both arms. Reps an arm.
    {"key": "single_arm_cable_crossover", "name": "Single-Arm Cable Crossover", "kind": "lift", "category":
     "accessory", "family": "single_arm_cable_crossover", "equipment": "cable", "load_type": "single", "sides":
     "each", "measures": ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": ("shoulders",),
     "muscle_source": "fedb_near", "source_entry": "Cable_Crossover", "aliases": ("single arm cable chest fly",
     "single arm cable fly")},
    # Its entry uses dumbbells. Here the body leans into the straps.
    {"key": "suspension_fly", "name": "Suspension Fly", "kind": "lift", "category": "accessory", "family":
     "suspension_fly", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("chest",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Dumbbell_Flyes", "aliases": ("ring fly",)},
    {"key": "barbell_pullover", "name": "Barbell Pullover", "kind": "lift", "category": "accessory", "family":
     "barbell_pullover", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("lats",), "secondary_muscles": ("chest", "shoulders", "triceps"),
     "muscle_source": "fedb", "source_entry": "Bent-Arm_Barbell_Pullover", "aliases": ("bb pullover",)},
    # Its entry uses a cable, with the arms kept long as here.
    {"key": "machine_pullover", "name": "Machine Pullover", "kind": "lift", "category": "pull", "family":
     "machine_pullover", "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("lats",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry":
     "Straight-Arm_Pulldown"},
    # Its entry has no cable.
    {"key": "cable_y_raise", "name": "Cable Y Raise", "kind": "lift", "category": "accessory", "family":
     "dumbbell_y_raise", "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("biceps",), "muscle_source": "fedb_near",
     "source_entry": "Dumbbell_Raise"},
    # Its entry uses dumbbells. Here the body hangs back from the straps.
    {"key": "suspension_y_fly", "name": "Suspension Y Fly", "kind": "lift", "category": "accessory", "family":
     "suspension_y_fly", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": ("biceps",), "muscle_source":
     "fedb_near", "source_entry": "Dumbbell_Raise", "aliases": ("suspension y raise", "trx y", "trx y raise")},
    {"key": "band_lateral_raise", "name": "Band Lateral Raise", "kind": "lift", "category": "accessory", "family":
     "lateral_raise", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("shoulders",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry":
     "Lateral_Raise_-_With_Bands"},
    # Its entry goes on to overhead. Here the bar stops at the shoulders.
    {"key": "barbell_front_raise", "name": "Barbell Front Raise", "kind": "lift", "category": "accessory",
     "family": "dumbbell_front_raise", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (), "muscle_source":
     "fedb_near", "source_entry": "Standing_Front_Barbell_Raise_Over_Head", "aliases": ("bb front raise",)},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_front_raise", "name": "Band Front Raise", "kind": "lift", "category": "accessory", "family":
     "dumbbell_front_raise", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("shoulders",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry":
     "Front_Cable_Raise"},
    {"key": "band_rear_delt_fly", "name": "Band Rear Delt Fly", "kind": "lift", "category": "accessory", "family":
     "dumbbell_rear_delt_fly", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("shoulders",), "secondary_muscles": ("middle back", "triceps"), "muscle_source": "fedb",
     "source_entry": "Back_Flyes_-_With_Bands", "aliases": ("band rear delt raise", "band reverse fly")},
    {"key": "band_external_rotation", "name": "Band External Rotation", "kind": "lift", "category": "accessory",
     "family": "cable_external_rotation", "equipment": "band", "load_type": "band", "sides": "each", "measures":
     ("reps",), "primary_muscles": ("shoulders",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "External_Rotation_with_Band", "aliases": ("band shoulder external rotation",)},
    {"key": "band_internal_rotation", "name": "Band Internal Rotation", "kind": "lift", "category": "accessory",
     "family": "band_internal_rotation", "equipment": "band", "load_type": "band", "sides": "each", "measures":
     ("reps",), "primary_muscles": ("shoulders",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Internal_Rotation_with_Band", "aliases": ("band shoulder internal rotation",)},
    {"key": "dumbbell_external_rotation", "name": "Dumbbell External Rotation", "kind": "lift", "category":
     "accessory", "family": "cable_external_rotation", "equipment": "dumbbell", "load_type": "single", "sides":
     "each", "measures": ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "External_Rotation", "aliases": ("db external rotation",
     "side lying external rotation")},
    {"key": "cable_internal_rotation", "name": "Cable Internal Rotation", "kind": "lift", "category": "accessory",
     "family": "band_internal_rotation", "equipment": "cable", "load_type": "single", "sides": "each", "measures":
     ("weight", "reps"), "primary_muscles": ("shoulders",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Cable_Internal_Rotation", "aliases": ("cable shoulder internal rotation",
     "internal rotation")},
    {"key": "machine_shrug", "name": "Machine Shrug", "kind": "lift", "category": "accessory", "family":
     "barbell_shrug", "equipment": "machine", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("traps",), "secondary_muscles": ("forearms",), "muscle_source": "fedb",
     "source_entry": "Leverage_Shrug"},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_shrug", "name": "Band Shrug", "kind": "lift", "category": "accessory", "family": "barbell_shrug",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("traps",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry": "Cable_Shrugs"},
    # Its entry uses dumbbells.
    {"key": "kettlebell_curl", "name": "Kettlebell Curl", "kind": "lift", "category": "accessory", "family":
     "dumbbell_curl", "equipment": "kettlebell", "load_type": "per_hand", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",), "muscle_source": "fedb_near",
     "source_entry": "Dumbbell_Bicep_Curl", "aliases": ("kb bicep curl", "kb curl", "kettlebell bicep curl")},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_curl", "name": "Band Curl", "kind": "lift", "category": "accessory", "family": "dumbbell_curl",
     "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",), "primary_muscles":
     ("biceps",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry":
     "Standing_Biceps_Cable_Curl", "aliases": ("band bicep curl",)},
    {"key": "single_arm_cable_curl", "name": "Single-Arm Cable Curl", "kind": "lift", "category": "accessory",
     "family": "dumbbell_curl", "equipment": "cable", "load_type": "single", "sides": "each", "measures":
     ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Standing_One-Arm_Cable_Curl"},
    {"key": "overhead_cable_curl", "name": "Overhead Cable Curl", "kind": "lift", "category": "accessory",
     "family": "overhead_cable_curl", "equipment": "cable", "load_type": "single", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "High_Cable_Curls", "aliases": ("high cable curl",)},
    # Its entry uses dumbbells. Here the body hangs back from the straps.
    {"key": "suspension_curl", "name": "Suspension Curl", "kind": "lift", "category": "accessory", "family":
     "suspension_curl", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",), "muscle_source":
     "fedb_near", "source_entry": "Dumbbell_Bicep_Curl", "aliases": ("ring curl",)},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_reverse_curl", "name": "Band Reverse Curl", "kind": "lift", "category": "accessory", "family":
     "barbell_reverse_curl", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("biceps",), "secondary_muscles": ("forearms",), "muscle_source": "fedb_near",
     "source_entry": "Reverse_Cable_Curl"},
    # Its entry may use an EZ bar. A family of its own: a pair of dumbbells is checked against the family's bar lift, and
    # that stays EZ Bar Preacher Curl, the one people log.
    {"key": "barbell_preacher_curl", "name": "Barbell Preacher Curl", "kind": "lift", "category": "accessory",
     "family": "barbell_preacher_curl", "equipment": "barbell", "load_type": "bar_total", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source":
     "fedb_near", "source_entry": "Preacher_Curl", "aliases": ("bb preacher curl", "straight bar preacher curl")},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_hammer_curl", "name": "Band Hammer Curl", "kind": "lift", "category": "accessory", "family":
     "dumbbell_hammer_curl", "compare_with": "dumbbell_curl", "equipment": "band", "load_type": "band", "sides":
     "both", "measures": ("reps",), "primary_muscles": ("biceps",), "secondary_muscles": (), "muscle_source":
     "fedb_near", "source_entry": "Cable_Hammer_Curls_-_Rope_Attachment"},
    # Its entry uses a cable. Here a band is the load.
    {"key": "band_triceps_pushdown", "name": "Band Triceps Pushdown", "kind": "lift", "category": "accessory",
     "family": "triceps_pushdown", "equipment": "band", "load_type": "band", "sides": "both", "measures":
     ("reps",), "primary_muscles": ("triceps",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Triceps_Pushdown", "aliases": ("band pressdown", "band pushdown")},
    {"key": "reverse_grip_cable_pushdown", "name": "Reverse-Grip Cable Pushdown", "kind": "lift", "category":
     "accessory", "family": "reverse_grip_cable_pushdown", "equipment": "cable", "load_type": "single", "sides":
     "both", "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Reverse_Grip_Triceps_Pushdown", "aliases": ("reverse grip pushdown",
     "reverse grip triceps pushdown", "underhand triceps pushdown")},
    {"key": "single_arm_cable_pushdown", "name": "Single-Arm Cable Pushdown", "kind": "lift", "category":
     "accessory", "family": "single_arm_cable_pushdown", "equipment": "cable", "load_type": "single", "sides":
     "each", "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Cable_One_Arm_Tricep_Extension", "aliases":
     ("one arm triceps pushdown", "single arm pushdown", "single arm triceps pushdown")},
    {"key": "band_overhead_triceps_extension", "name": "Band Overhead Triceps Extension", "kind": "lift",
     "category": "accessory", "family": "overhead_cable_triceps_extension", "equipment": "band", "load_type":
     "band", "sides": "both", "measures": ("reps",), "primary_muscles": ("triceps",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Speed_Band_Overhead_Triceps", "aliases": ("band overhead extension",
     "band triceps extension")},
    # Its entry uses dumbbells. Here a band is the load.
    {"key": "band_triceps_kickback", "name": "Band Triceps Kickback", "kind": "lift", "category": "accessory",
     "family": "dumbbell_triceps_kickback", "equipment": "band", "load_type": "band", "sides": "both", "measures":
     ("reps",), "primary_muscles": ("triceps",), "secondary_muscles": (), "muscle_source": "fedb_near",
     "source_entry": "Tricep_Dumbbell_Kickback"},
    # Its entry uses dumbbells. Reps an arm.
    {"key": "cable_triceps_kickback", "name": "Cable Triceps Kickback", "kind": "lift", "category": "accessory",
     "family": "dumbbell_triceps_kickback", "equipment": "cable", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (), "muscle_source":
     "fedb_near", "source_entry": "Tricep_Dumbbell_Kickback"},
    # Its entry uses a cable. Here the body leans into the straps.
    {"key": "suspension_triceps_extension", "name": "Suspension Triceps Extension", "kind": "lift", "category":
     "accessory", "family": "suspension_triceps_extension", "equipment": "bodyweight", "load_type": "bodyweight",
     "sides": "both", "measures": ("weight", "reps"), "primary_muscles": ("triceps",), "secondary_muscles": (),
     "muscle_source": "fedb_near", "source_entry": "Triceps_Pushdown", "aliases": ("ring triceps extension",)},
    {"key": "cable_wrist_curl", "name": "Cable Wrist Curl", "kind": "lift", "category": "accessory", "family":
     "barbell_wrist_curl", "equipment": "cable", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("forearms",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry":
     "Cable_Wrist_Curl"},
    {"key": "plate_pinch_hold", "name": "Plate Pinch Hold", "kind": "lift", "category": "accessory", "family":
     "plate_pinch_hold", "equipment": "plate", "load_type": "single", "sides": "both", "measures": ("weight",
     "time"), "primary_muscles": ("forearms",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry":
     "Plate_Pinch", "aliases": ("pinch grip hold", "plate pinch")},
    {"key": "plate_neck_curl", "name": "Plate Neck Curl", "kind": "lift", "category": "accessory", "family":
     "plate_neck_curl", "equipment": "plate", "load_type": "single", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("neck",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry":
     "Lying_Face_Up_Plate_Neck_Resistance", "aliases": ("neck curl", "neck flexion")},
    {"key": "plate_neck_extension", "name": "Plate Neck Extension", "kind": "lift", "category": "accessory",
     "family": "plate_neck_extension", "equipment": "plate", "load_type": "single", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("neck",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Lying_Face_Down_Plate_Neck_Resistance", "aliases": ("neck extension", "neck harness")},
    # Its entry uses a machine. Here a band is the load.
    {"key": "band_leg_extension", "name": "Band Leg Extension", "kind": "lift", "category": "accessory", "family":
     "leg_extension", "equipment": "band", "load_type": "band", "sides": "each", "measures": ("reps",),
     "primary_muscles": ("quadriceps",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry":
     "Leg_Extensions", "aliases": ("band knee extension",)},
    # Its entry sits at a machine. Here the last part of straightening the knee, against a band.
    {"key": "band_terminal_knee_extension", "name": "Band Terminal Knee Extension", "kind": "lift", "category":
     "accessory", "family": "band_terminal_knee_extension", "equipment": "band", "load_type": "band", "sides":
     "each", "measures": ("reps",), "primary_muscles": ("quadriceps",), "secondary_muscles": (), "muscle_source":
     "fedb_near", "source_entry": "Leg_Extensions", "aliases": ("terminal knee extension",)},
    # Its entry uses a machine. Here a band is the load.
    {"key": "band_leg_curl", "name": "Band Leg Curl", "kind": "lift", "category": "accessory", "family":
     "leg_curl", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("hamstrings",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry":
     "Lying_Leg_Curls", "aliases": ("band hamstring curl",)},
    # Its entry uses a machine. Here a dumbbell is held between the feet.
    {"key": "dumbbell_leg_curl", "name": "Dumbbell Leg Curl", "kind": "lift", "category": "accessory", "family":
     "leg_curl", "equipment": "dumbbell", "load_type": "single", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("hamstrings",), "secondary_muscles": (), "muscle_source": "fedb_near", "source_entry":
     "Lying_Leg_Curls", "aliases": ("db hamstring curl", "db leg curl", "dumbbell hamstring curl")},
    # Its entry uses both legs. Reps a leg.
    {"key": "machine_single_leg_curl", "name": "Machine Single-Leg Curl", "kind": "lift", "category": "accessory",
     "family": "machine_single_leg_curl", "equipment": "machine", "load_type": "single", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": (), "muscle_source":
     "fedb_near", "source_entry": "Lying_Leg_Curls", "aliases": ("single leg curl", "single leg leg curl",
     "single leg lying leg curl")},
    # Its entry has the heels on a ball. Here they are in the straps.
    {"key": "suspension_leg_curl", "name": "Suspension Leg Curl", "kind": "lift", "category": "accessory",
     "family": "suspension_leg_curl", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes"),
     "muscle_source": "fedb_near", "source_entry": "Ball_Leg_Curl"},
    {"key": "stability_ball_leg_curl", "name": "Stability Ball Leg Curl", "kind": "lift", "category": "accessory",
     "family": "stability_ball_leg_curl", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("hamstrings",), "secondary_muscles": ("calves", "glutes"),
     "muscle_source": "fedb", "source_entry": "Ball_Leg_Curl", "aliases": ("exercise ball leg curl",
     "hamstring ball curl", "swiss ball hamstring curl", "swiss ball leg curl")},
    {"key": "barbell_calf_raise", "name": "Barbell Calf Raise", "kind": "lift", "category": "accessory", "family":
     "calf_raise", "equipment": "barbell", "load_type": "bar_total", "sides": "both", "measures": ("weight",
     "reps"), "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry":
     "Standing_Barbell_Calf_Raise", "aliases": ("bb calf raise", "standing barbell calf raise")},
    {"key": "bodyweight_calf_raise", "name": "Bodyweight Calf Raise", "kind": "lift", "category": "accessory",
     "family": "calf_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures":
     ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source": "fedb",
     "source_entry": "Calf_Raise_On_A_Dumbbell"},
    # Its entry uses both legs. Reps a leg.
    {"key": "single_leg_calf_raise", "name": "Single-Leg Calf Raise", "kind": "lift", "category": "accessory",
     "family": "single_leg_calf_raise", "equipment": "bodyweight", "load_type": "bodyweight", "sides": "each",
     "measures": ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (), "muscle_source":
     "fedb_near", "source_entry": "Calf_Raise_On_A_Dumbbell", "aliases": ("single leg standing calf raise",)},
    {"key": "machine_donkey_calf_raise", "name": "Machine Donkey Calf Raise", "kind": "lift", "category":
     "accessory", "family": "machine_donkey_calf_raise", "equipment": "machine", "load_type": "single", "sides":
     "both", "measures": ("weight", "reps"), "primary_muscles": ("calves",), "secondary_muscles": (),
     "muscle_source": "fedb", "source_entry": "Donkey_Calf_Raises", "aliases": ("donkey calf",
     "donkey calf raise")},
    # Its entry uses a machine. Here a band is the load.
    {"key": "band_hip_abduction", "name": "Band Hip Abduction", "kind": "lift", "category": "accessory", "family":
     "machine_hip_abduction", "equipment": "band", "load_type": "band", "sides": "both", "measures": ("reps",),
     "primary_muscles": ("abductors",), "secondary_muscles": ("glutes",), "muscle_source": "fedb_near",
     "source_entry": "Thigh_Abductor", "aliases": ("band abduction", "seated band abduction",
     "seated band hip abduction")},
    {"key": "band_hip_adduction", "name": "Band Hip Adduction", "kind": "lift", "category": "accessory", "family":
     "machine_hip_adduction", "equipment": "band", "load_type": "band", "sides": "each", "measures": ("reps",),
     "primary_muscles": ("adductors",), "secondary_muscles": (), "muscle_source": "fedb", "source_entry":
     "Band_Hip_Adductions", "aliases": ("band adduction",)},
    {"key": "band_glute_kickback", "name": "Band Glute Kickback", "kind": "lift", "category": "accessory",
     "family": "cable_glute_kickback", "equipment": "band", "load_type": "band", "sides": "each", "measures":
     ("reps",), "primary_muscles": ("glutes",), "secondary_muscles": ("hamstrings",), "muscle_source": "fedb",
     "source_entry": "Hip_Extension_with_Bands", "aliases": ("band donkey kick", "band kickback")},
    {"key": "kettlebell_figure_eight", "name": "Kettlebell Figure Eight", "kind": "lift", "category": "core",
     "family": "kettlebell_figure_eight", "equipment": "kettlebell", "load_type": "single", "sides": "both",
     "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles": ("hamstrings",
     "shoulders"), "muscle_source": "fedb", "source_entry": "Kettlebell_Figure_8", "aliases": ("figure 8",
     "figure 8s", "kettlebell figure 8")},
    # Its entry goes between the legs. Here the bell goes round the waist.
    {"key": "kettlebell_around_the_world", "name": "Kettlebell Around the World", "kind": "lift", "category":
     "core", "family": "kettlebell_around_the_world", "equipment": "kettlebell", "load_type": "single", "sides":
     "both", "measures": ("weight", "reps"), "primary_muscles": ("abdominals",), "secondary_muscles":
     ("hamstrings", "shoulders"), "muscle_source": "fedb_near", "source_entry": "Kettlebell_Figure_8"},
    {"key": "broad_jump", "name": "Broad Jump", "kind": "lift", "category": "squat", "family": "broad_jump",
     "equipment": "bodyweight", "load_type": "bodyweight", "sides": "both", "measures": ("weight", "reps"),
     "primary_muscles": ("quadriceps",), "secondary_muscles": ("calves", "glutes", "hamstrings"), "muscle_source":
     "fedb", "source_entry": "Standing_Long_Jump", "aliases": ("standing broad jump", "standing long jump")},
    # Compendium: Walking, treadmill, 3.0 to 3.4 mph (4.8 to 5.5 km/h), 0% grade
    {"key": "treadmill_walk", "name": "Treadmill Walk", "kind": "cardio", "category": "walk",
     "measures": ("time", "distance", "speed", "pace", "incline"),
     "aliases": ("treadmill walking", "walk on the treadmill"), "met": 3.8, "compendium_code": "17355",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Running, 6-6.3 mph (10 min/mile)
    # No motorised-treadmill running row: the plain running row, as live.
    {"key": "treadmill_run", "name": "Treadmill Run", "kind": "cardio", "category": "run",
     "measures": ("time", "distance", "speed", "pace", "incline"), "aliases": ("treadmill running", "treadmill jog",
     "run on the treadmill"), "met": 9.3, "compendium_code": "12050",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Walking, 2.8 to 3.4 mph, level, moderate pace, firm surface
    # Row text from app/exercises.py; that row was not read again here.
    {"key": "outdoor_walk", "name": "Outdoor Walk", "kind": "cardio", "category": "walk",
     "measures": ("time", "distance", "pace"), "aliases": ("outdoor walking", "walk outside"), "met": 3.8,
     "compendium_code": "17190",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Running, 6-6.3 mph (10 min/mile)
    {"key": "outdoor_run", "name": "Outdoor Run", "kind": "cardio", "category": "run",
     "measures": ("time", "distance", "pace"), "aliases": ("outdoor running", "run outside", "road run"), "met": 9.3,
     "compendium_code": "12050",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Bicycling, stationary, general
    # A spin bike ridden alone takes this row; a class is Spin Class.
    {"key": "stationary_bike", "name": "Stationary Bike", "kind": "cardio", "category": "cycle",
     "measures": ("time", "distance", "speed", "watts", "level"), "aliases": ("upright bike", "exercise bike",
     "stationary cycling", "indoor bike", "gym bike", "spin bike"), "met": 6.8, "compendium_code": "01200",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Bicycling, general
    {"key": "outdoor_cycling", "name": "Outdoor Cycling", "kind": "cardio", "category": "cycle",
     "measures": ("time", "distance", "speed"), "aliases": ("road cycling", "outdoor bike ride", "road bike"),
     "met": 7.0, "compendium_code": "01014",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Rowing, stationary ergometer, general, <100 watts,  moderate effort
    {"key": "rowing_machine", "name": "Rowing Machine", "kind": "cardio", "category": "row",
     "measures": ("time", "distance", "pace", "watts"), "aliases": ("rower", "rowing", "row erg", "concept2 rower",
     "indoor rowing"), "met": 5.0, "compendium_code": "02071",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "lats", "middle back", "lower back", "biceps", "forearms")},
    # Compendium: Elliptical trainer, moderate effort
    {"key": "elliptical", "name": "Elliptical", "kind": "cardio", "category": "machine",
     "measures": ("time", "distance", "level"), "aliases": ("elliptical trainer", "cross trainer"), "met": 5.0,
     "compendium_code": "02048",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Stair treadmill ergometer, general
    {"key": "stair_climber", "name": "Stair Climber", "kind": "cardio", "category": "machine",
     "measures": ("time", "floors", "level"), "aliases": ("stairmaster", "stepmill", "stair machine"), "met": 9.3,
     "compendium_code": "02065",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Rope jumping, moderate pace, general, 100 to 120 skips/min
    # Row text from app/exercises.py; that row was not read again here.
    {"key": "jump_rope", "name": "Jump Rope", "kind": "cardio", "category": "other", "measures": ("time", "rounds"),
     "aliases": ("skipping", "skipping rope", "jumping rope"), "met": 11.8, "compendium_code": "15551",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "shoulders", "forearms")},
    # Compendium: Swimming, leisurely, not lap swimming, general
    # Laps take this row too: the slow lap rows (18240, 18292) read 5.8, below it.
    {"key": "swimming", "name": "Swimming", "kind": "cardio", "category": "swim", "measures": ("time", "distance"),
     "aliases": ("leisure swim", "pool swim", "swimming laps", "lap swimming", "lap swim"), "met": 6.0,
     "compendium_code": "18310",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "shoulders", "lats", "middle back", "chest", "triceps")},
    # Compendium: Hiking, cross country
    # Row text from app/exercises.py; that row was not read again here.
    {"key": "hiking", "name": "Hiking", "kind": "cardio", "category": "walk", "measures": ("time", "distance"),
     "aliases": ("hike",), "met": 6.0, "compendium_code": "17080",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Circuit training, moderate effort
    {"key": "circuit_training", "name": "Circuit Training", "kind": "cardio", "category": "other",
     "measures": ("time", "rounds"), "aliases": ("circuit",), "met": 5.0, "compendium_code": "02035",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "shoulders", "chest", "triceps", "biceps", "lats",
      "middle back", "lower back", "abdominals")},
    # Compendium: Badminton, social singles and doubles, general
    # Row text from app/exercises.py; that row was not read again here.
    {"key": "badminton", "name": "Badminton", "kind": "cardio", "category": "other", "measures": ("time",),
     "aliases": (), "met": 5.5, "compendium_code": "15030",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "shoulders", "forearms")},
    # Compendium: Soccer, casual, general
    # Row text from app/exercises.py; that row was not read again here.
    {"key": "football", "name": "Football", "kind": "cardio", "category": "other", "measures": ("time",),
     "aliases": ("soccer",), "met": 7.0, "compendium_code": "15610",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "adductors")},
    # Compendium: Climbing hills, no load, 6 to 10% grade, moderate-to-brisk pace
    # No treadmill walking row with an uphill grade: the hill-walking row at 6 to 10%. Rows for 1 to 5% (17034, 5.3) and
    #   11 to 20% (17036, 8.8) exist, and 12-3-30 is 12%. Kept as marked, the owner's pick.
    {"key": "incline_treadmill_walk", "name": "Incline Treadmill Walk", "kind": "cardio", "category": "walk",
     "measures": ("time", "distance", "speed", "pace", "incline"), "aliases": ("incline walk", "incline walking",
     "treadmill incline walk", "12-3-30", "uphill treadmill walk"), "met": 7.0, "compendium_code": "17035",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Walking, Curved treadmill, 3.0 to 5.0 mph, brisk pace
    # The one curved walking row says brisk. The plain words come here, the lower of the two curved rows. Kept as
    #   marked, the owner's pick.
    {"key": "curved_treadmill_walk", "name": "Curved Treadmill Walk", "kind": "cardio", "category": "walk",
     "measures": ("time", "distance", "speed"), "aliases": ("curved treadmill", "curved treadmill walking",
     "non-motorised treadmill", "non-motorized treadmill", "assault runner"), "met": 8.3, "compendium_code": "17455",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Running curved treadmill, 5.0 to 5.9 mph
    {"key": "curved_treadmill_run", "name": "Curved Treadmill Run", "kind": "cardio", "category": "run",
     "measures": ("time", "distance", "speed"), "aliases": ("curved treadmill running",), "met": 11.0,
     "compendium_code": "12410",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Bicycling, stationary, general
    # No recumbent row: the stationary bike row.
    {"key": "recumbent_bike", "name": "Recumbent Bike", "kind": "cardio", "category": "cycle",
     "measures": ("time", "distance", "speed", "watts", "level"), "aliases": ("recumbent bicycle", "recumbent cycling",
     "recumbent"), "met": 6.8, "compendium_code": "01200",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Bicycling, stationary, RPM/Spin bike class
    {"key": "spin_class", "name": "Spin Class", "kind": "cardio", "category": "cycle",
     "measures": ("time", "distance", "watts", "level"), "aliases": ("spinning", "spin", "rpm class",
     "indoor cycling class", "cycle class"), "met": 9.0, "compendium_code": "01270",
     "works": ("quadriceps", "hamstrings", "glutes", "calves")},
    # Compendium: Bicycling, stationary, general
    # No arms-and-legs air bike row (02119 is arms only): the stationary bike row. Not free-exercise-db's Air_Bike,
    #   which is a floor crunch.
    {"key": "air_bike", "name": "Air Bike", "kind": "cardio", "category": "cycle",
     "measures": ("time", "distance", "watts"), "aliases": ("assault bike", "echo bike", "airdyne", "fan bike"),
     "met": 6.8, "compendium_code": "01200",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "shoulders", "chest", "triceps", "biceps", "middle back")},
    # Compendium: Ski ergometer, cross country, double poling, slow to moderate speed
    # The double-poling ergometer row, the ski erg's own motion; it reads slow to moderate speed. 02080, Ski machine,
    #   general, reads 6.8.
    {"key": "ski_erg", "name": "Ski Erg", "kind": "cardio", "category": "machine",
     "measures": ("time", "distance", "pace", "watts"), "aliases": ("ski ergometer", "ski machine", "concept2 skierg",
     "hyrox ski"), "met": 10.5, "compendium_code": "02082",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "lats", "triceps", "shoulders", "abdominals", "lower back")},
    # Compendium: Stair treadmill ergometer, general
    # No climbing-machine row: the stair treadmill row.
    {"key": "vertical_climber", "name": "Vertical Climber", "kind": "cardio", "category": "machine",
     "measures": ("time", "level"), "aliases": ("versaclimber", "climbing machine", "versa climber machine"),
     "met": 9.3, "compendium_code": "02065",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "lats", "shoulders", "biceps", "forearms")},
    # Compendium: Calisthenics (e.g., pushups, sit ups, pull-ups, jumping jacks, burpees, battling ropes), vigorous
    #   effort
    # The one row that names battling ropes is vigorous; the moderate row 02022 names no ropes. Kept as marked, the
    #   owner's pick.
    {"key": "battle_ropes", "name": "Battle Ropes", "kind": "cardio", "category": "other",
     "measures": ("time", "rounds"), "aliases": ("battling ropes",), "met": 7.5, "compendium_code": "02020",
     "works": ("shoulders", "biceps", "triceps", "forearms", "abdominals")},
    # Compendium: High intensity interval exercise,  moderate effort
    {"key": "hiit", "name": "HIIT", "kind": "cardio", "category": "other", "measures": ("time", "rounds"),
     "aliases": ("hiit workout", "interval training", "hiit class", "tabata"), "met": 7.0, "compendium_code": "02210",
     "works": ("quadriceps", "hamstrings", "glutes", "calves", "shoulders", "chest", "triceps", "biceps", "lats",
      "middle back", "lower back", "abdominals")},
]

# A plain word: the lift it means when nothing else is said (default), then every lift it can mean
# (candidates, the default first), by name.
WORDS: dict[str, dict] = {
    "bench": {"default": "Bench Press", "candidates": ("Bench Press", "Smith Bench Press")},
    "bench press": {"default": "Bench Press", "candidates": ("Bench Press", "Smith Bench Press")},
    "chest press": {"default": "Machine Chest Press", "candidates": ("Machine Chest Press",
         "Plate-Loaded Chest Press", "Cable Chest Press")},
    "incline bench": {"default": "Incline Bench Press", "candidates": ("Incline Bench Press",
         "Incline Smith Press")},
    "incline press": {"default": "Incline Bench Press", "candidates": ("Incline Bench Press",
         "Incline Smith Press")},
    "incline bench press": {"default": "Incline Bench Press", "candidates": ("Incline Bench Press",
         "Incline Smith Press")},
    "incline chest press": {"default": "Incline Machine Press", "candidates": ("Incline Machine Press",
         "Incline Plate-Loaded Press")},
    "decline bench": {"default": "Decline Bench Press", "candidates": ("Decline Bench Press",
         "Decline Smith Press")},
    "decline press": {"default": "Decline Bench Press", "candidates": ("Decline Bench Press",
         "Decline Smith Press")},
    "decline bench press": {"default": "Decline Bench Press", "candidates": ("Decline Bench Press",
         "Decline Smith Press")},
    "close grip bench press": {"default": "Close-Grip Bench Press", "candidates": ("Close-Grip Bench Press",
         "Close-Grip Smith Bench Press")},
    "floor press": {"default": "Barbell Floor Press", "candidates": ("Barbell Floor Press", "Dumbbell Floor Press",
         "Kettlebell Floor Press")},
    "squat": {"default": "Back Squat", "candidates": ("Back Squat", "Smith Squat")},
    "split squat": {"default": "Dumbbell Split Squat", "candidates": ("Dumbbell Split Squat",
         "Barbell Split Squat", "Bodyweight Split Squat", "Smith Split Squat")},
    "deadlift": {"default": "Deadlift", "candidates": ("Deadlift", "Trap Bar Deadlift")},
    "rdl": {"default": "Romanian Deadlift", "candidates": ("Romanian Deadlift", "Dumbbell Romanian Deadlift",
         "Smith Romanian Deadlift", "Kettlebell Romanian Deadlift")},
    "romanian deadlift": {"default": "Romanian Deadlift", "candidates": ("Romanian Deadlift",
         "Dumbbell Romanian Deadlift", "Smith Romanian Deadlift", "Kettlebell Romanian Deadlift")},
    "hip thrust": {"default": "Hip Thrust", "candidates": ("Hip Thrust", "Smith Hip Thrust",
         "Plate-Loaded Hip Thrust", "Dumbbell Hip Thrust", "Bodyweight Hip Thrust")},
    "overhead press": {"default": "Overhead Press", "candidates": ("Overhead Press", "Smith Shoulder Press")},
    "shoulder press": {"default": "Dumbbell Shoulder Press", "candidates": ("Dumbbell Shoulder Press",
         "Overhead Press", "Smith Shoulder Press", "Machine Shoulder Press", "Plate-Loaded Shoulder Press",
         "Kettlebell Overhead Press", "Cable Shoulder Press")},
    "leg press": {"default": "Leg Press", "candidates": ("Leg Press", "Machine Leg Press")},
    "walking lunge": {"default": "Walking Lunge", "candidates": ("Walking Lunge", "Dumbbell Walking Lunge",
         "Barbell Walking Lunge", "Sandbag Lunge")},
    "thruster": {"default": "Thruster", "candidates": ("Thruster", "Dumbbell Thruster", "Kettlebell Thruster")},
    "pulldown": {"default": "Lat Pulldown", "candidates": ("Lat Pulldown", "Plate-Loaded Lat Pulldown")},
    "lat pulldown": {"default": "Lat Pulldown", "candidates": ("Lat Pulldown", "Plate-Loaded Lat Pulldown")},
    "chest supported row": {"default": "Machine Row", "candidates": ("Machine Row", "Chest-Supported Dumbbell Row",
         "Plate-Loaded Row")},
    "upright row": {"default": "Barbell Upright Row", "candidates": ("Barbell Upright Row", "Dumbbell Upright Row",
         "Cable Upright Row", "Smith Upright Row", "EZ Bar Upright Row")},
    "fly": {"default": "Dumbbell Fly", "candidates": ("Dumbbell Fly", "Pec Deck", "Cable Crossover")},
    "chest fly": {"default": "Dumbbell Fly", "candidates": ("Dumbbell Fly", "Pec Deck", "Cable Crossover")},
    "incline fly": {"default": "Incline Dumbbell Fly", "candidates": ("Incline Dumbbell Fly",
         "Incline Cable Fly")},
    "lateral raise": {"default": "Lateral Raise", "candidates": ("Lateral Raise", "Cable Lateral Raise",
         "Machine Lateral Raise")},
    "front raise": {"default": "Dumbbell Front Raise", "candidates": ("Dumbbell Front Raise", "Cable Front Raise",
         "Plate Front Raise", "Barbell Front Raise")},
    "rear delt fly": {"default": "Dumbbell Rear Delt Fly", "candidates": ("Dumbbell Rear Delt Fly",
         "Reverse Pec Deck", "Cable Rear Delt Fly")},
    "reverse fly": {"default": "Dumbbell Rear Delt Fly", "candidates": ("Dumbbell Rear Delt Fly",
         "Reverse Pec Deck", "Cable Rear Delt Fly")},
    "shrug": {"default": "Barbell Shrug", "candidates": ("Barbell Shrug", "Dumbbell Shrug", "Trap Bar Shrug",
         "Smith Shrug", "Cable Shrug", "Machine Shrug")},
    "curl": {"default": "Dumbbell Curl", "candidates": ("Dumbbell Curl", "Barbell Curl", "EZ Bar Curl",
         "Cable Curl", "Machine Curl")},
    "bicep curl": {"default": "Dumbbell Curl", "candidates": ("Dumbbell Curl", "Barbell Curl", "EZ Bar Curl",
         "Cable Curl", "Machine Curl")},
    "preacher curl": {"default": "EZ Bar Preacher Curl", "candidates": ("EZ Bar Preacher Curl",
         "Dumbbell Preacher Curl", "Machine Preacher Curl", "Cable Preacher Curl", "Barbell Preacher Curl")},
    "reverse curl": {"default": "Barbell Reverse Curl", "candidates": ("Barbell Reverse Curl",
         "EZ Bar Reverse Curl", "Dumbbell Reverse Curl", "Cable Reverse Curl")},
    "spider curl": {"default": "EZ Bar Spider Curl", "candidates": ("EZ Bar Spider Curl", "Dumbbell Spider Curl")},
    "hammer curl": {"default": "Dumbbell Hammer Curl", "candidates": ("Dumbbell Hammer Curl",
         "Cable Hammer Curl")},
    "pushdown": {"default": "Triceps Pushdown", "candidates": ("Triceps Pushdown", "Rope Pushdown")},
    "skull crusher": {"default": "EZ Bar Skull Crusher", "candidates": ("EZ Bar Skull Crusher",
         "Dumbbell Skull Crusher")},
    "lying triceps extension": {"default": "EZ Bar Skull Crusher", "candidates": ("EZ Bar Skull Crusher",
         "Dumbbell Skull Crusher")},
    "overhead triceps extension": {"default": "Overhead Cable Triceps Extension", "candidates":
         ("Overhead Cable Triceps Extension", "Overhead Dumbbell Triceps Extension",
         "Overhead EZ Bar Triceps Extension")},
    "wrist curl": {"default": "Barbell Wrist Curl", "candidates": ("Barbell Wrist Curl", "Dumbbell Wrist Curl",
         "Cable Wrist Curl")},
    "reverse wrist curl": {"default": "Barbell Reverse Wrist Curl", "candidates": ("Barbell Reverse Wrist Curl",
         "Dumbbell Reverse Wrist Curl")},
    "leg curl": {"default": "Leg Curl", "candidates": ("Leg Curl", "Seated Leg Curl", "Standing Leg Curl")},
    "calf raise": {"default": "Calf Raise", "candidates": ("Calf Raise", "Smith Calf Raise", "Dumbbell Calf Raise",
         "Bodyweight Calf Raise", "Barbell Calf Raise")},
    "hip abduction": {"default": "Machine Hip Abduction", "candidates": ("Machine Hip Abduction",
         "Cable Hip Abduction")},
    "hip adduction": {"default": "Machine Hip Adduction", "candidates": ("Machine Hip Adduction",
         "Cable Hip Adduction")},
    "glute kickback": {"default": "Cable Glute Kickback", "candidates": ("Cable Glute Kickback",
         "Machine Glute Kickback")},
    "crunch": {"default": "Crunch", "candidates": ("Crunch", "Cable Crunch", "Machine Crunch")},
    "sled": {"default": "Sled Push", "candidates": ("Sled Push", "Sled Pull", "Sled Drag")},
    "pull-up": {"default": "Pull-Up", "candidates": ("Pull-Up", "Assisted Pull-Up", "Band-Assisted Pull-Up")},
    "dip": {"default": "Dip", "candidates": ("Dip", "Assisted Dip", "Ring Dip")},
    "row": {"default": "Barbell Row", "candidates": ("Barbell Row", "Dumbbell Row", "Seated Cable Row",
         "Machine Row", "Bent-Over Dumbbell Row")},
    "seated row": {"default": "Seated Cable Row", "candidates": ("Seated Cable Row", "Machine Row",
         "Plate-Loaded Row")},
    "bent over row": {"default": "Barbell Row", "candidates": ("Barbell Row", "Bent-Over Dumbbell Row",
         "Smith Row")},
    "lunge": {"default": "Walking Lunge", "candidates": ("Walking Lunge", "Dumbbell Lunge", "Barbell Lunge",
         "Dumbbell Walking Lunge", "Bodyweight Lunge", "Smith Lunge")},
    "reverse lunge": {"default": "Dumbbell Reverse Lunge", "candidates": ("Dumbbell Reverse Lunge",
         "Barbell Reverse Lunge", "Bodyweight Reverse Lunge", "Smith Reverse Lunge")},
    "hamstring curl": {"default": "Leg Curl", "candidates": ("Leg Curl", "Seated Leg Curl", "Standing Leg Curl")},
    "triceps extension": {"default": "Overhead Cable Triceps Extension", "candidates":
         ("Overhead Cable Triceps Extension", "Overhead Dumbbell Triceps Extension",
         "Overhead EZ Bar Triceps Extension", "Machine Triceps Extension")},
    "dumbbell press": {"default": "Dumbbell Bench Press", "candidates": ("Dumbbell Bench Press",
         "Dumbbell Shoulder Press")},
    "calf press": {"default": "Leg Press Calf Raise", "candidates": ("Leg Press Calf Raise",
         "Machine Calf Press")},
    "leg raise": {"default": "Lying Leg Raise", "candidates": ("Lying Leg Raise", "Hanging Leg Raise")},
    "knee raise": {"default": "Hanging Knee Raise", "candidates": ("Hanging Knee Raise",
         "Captain's Chair Knee Raise")},
    "lateral lunge": {"default": "Bodyweight Lateral Lunge", "candidates": ("Bodyweight Lateral Lunge",
         "Dumbbell Lateral Lunge")},
    "side lunge": {"default": "Bodyweight Lateral Lunge", "candidates": ("Bodyweight Lateral Lunge",
         "Dumbbell Lateral Lunge")},
    "clean and press": {"default": "Barbell Clean and Press", "candidates": ("Barbell Clean and Press",
         "Dumbbell Clean and Press", "Kettlebell Clean and Press")},
    "high pull": {"default": "Barbell High Pull", "candidates": ("Barbell High Pull",
         "Kettlebell Sumo High Pull")},
    "single arm row": {"default": "Dumbbell Row", "candidates": ("Dumbbell Row", "Single-Arm Cable Row")},
    "step up": {"default": "Step-Up", "candidates": ("Step-Up", "Barbell Step-Up", "Bodyweight Step-Up")},
}
