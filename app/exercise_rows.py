"""The exercise list's data: one line of text a movement, and the plain words. Data only: app/exercises.py reads each line
by its COLUMNS and builds every view from it, and nothing else reads it.

Generated on 2026-11-19 from the owner's reviewed sheet of that day (contract docs/contracts/exercise-list.md, R1
and R16a); from then on this file is the list's one home, edited as code. 2026-12-28, twice: the lifts people name that
it lacked. The order is the order a search shows them in, 10 at most: the lifts people log most come first, so a rarer
one added later goes after them, before the cardio. A row is its kind, then app/exercises.py's COLUMNS of that kind, a
"|" between them and a comma in a list; an empty one takes the default of its field in Movement. Muscles: the
free-exercise-db entry named in source_entry (yuhonas/free-exercise-db on GitHub, The Unlicense), its primary muscles at
1 and secondary at 0.5; muscle_source says whether the entry is the lift's own (fedb), another movement's near it
(fedb_near) or none (ours). A cardio row's MET and code are a row of the 2024 Adult Compendium of Physical Activities
(Herrmann SD et al., pacompendium.com, CC BY-NC-ND 4.0). Its works, the muscles it uses most, are Spotter's own words
with no source behind them: a limit on the knee reaches a run by them, and no set or figure is counted by them.

A comment above a row says why a pick was made: a near entry, a load, a name. Above a cardio row it first quotes
the Compendium row's description, after "Compendium:". A comment's later lines are indented two more spaces.
"""

ROWS: list[str] = [
    "lift | bench_press | Bench Press | push | bench_press | barbell | bar_total | both | weight, reps | chest | shoulders, triceps | fedb | Barbell_Bench_Press_-_Medium_Grip |  | barbell bench press, flat bench press, flat bench, bb bench, barbell bench, bb bench press, barbell chest press, bb chest press",
    "lift | dumbbell_bench_press | Dumbbell Bench Press | push | bench_press | dumbbell | per_hand | both | weight, reps | chest | shoulders, triceps | fedb | Dumbbell_Bench_Press |  | db bench press, db bench, flat dumbbell press, dumbbell chest press, flat db press, dumbbell bench, db chest press",
    "lift | smith_bench_press | Smith Bench Press | push | bench_press | smith | single | both | weight, reps | chest | shoulders, triceps | fedb | Smith_Machine_Bench_Press |  | smith machine bench press, smith machine bench, smith bench, smith chest press",
    "lift | machine_chest_press | Machine Chest Press | push | bench_press | machine | single | both | weight, reps | chest | shoulders, triceps | fedb | Machine_Bench_Press |  | chest press machine, seated chest press, machine bench press, selectorised chest press, machine bench",
    # Plates as said: 40 a side and 80 are two ways of one load, so say which.
    "lift | plate_loaded_chest_press | Plate-Loaded Chest Press | push | bench_press | plate_loaded | single | both | weight, reps | chest | shoulders, triceps | fedb | Leverage_Chest_Press |  | hammer strength chest press, iso-lateral chest press, leverage chest press, plate loaded bench, plate loaded bench press",
    # Standing between two stacks: the weight is one stack's.
    "lift | cable_chest_press | Cable Chest Press | push | bench_press | cable | per_hand | both | weight, reps | chest | shoulders, triceps | fedb | Standing_Cable_Chest_Press |  | standing cable chest press, cable press standing",
    "lift | incline_bench_press | Incline Bench Press | push | incline_bench_press | barbell | bar_total | both | weight, reps | chest | shoulders, triceps | fedb | Barbell_Incline_Bench_Press_-_Medium_Grip |  | incline barbell bench press, barbell incline bench press, incline barbell press, barbell incline press, barbell incline bench, bb incline bench, bb incline press, bb incline bench press, barbell incline chest press, bb incline chest press",
    "lift | incline_dumbbell_press | Incline Dumbbell Press | push | incline_bench_press | dumbbell | per_hand | both | weight, reps | chest | shoulders, triceps | fedb | Incline_Dumbbell_Press |  | db incline, db incline press, incline db press, dumbbell incline press, incline dumbbell bench press, dumbbell incline chest press, incline dumbbell chest press, dumbbell incline bench, db incline bench, dumbbell incline bench press, db incline bench press, db incline chest press",
    "lift | incline_smith_press | Incline Smith Press | push | incline_bench_press | smith | single | both | weight, reps | chest | shoulders, triceps | fedb | Smith_Machine_Incline_Bench_Press |  | smith incline press, smith machine incline press, smith machine incline bench press, incline smith bench press, smith incline bench, smith incline bench press, smith incline chest press, incline smith, smith incline",
    # Near entry: the plate-loaded incline press; the selector machine has none.
    "lift | incline_machine_press | Incline Machine Press | push | incline_bench_press | machine | single | both | weight, reps | chest | shoulders, triceps | fedb_near | Leverage_Incline_Chest_Press |  | incline chest press machine, machine incline press, machine incline bench, machine incline bench press, machine incline chest press",
    "lift | incline_plate_loaded_press | Incline Plate-Loaded Press | push | incline_bench_press | plate_loaded | single | both | weight, reps | chest | shoulders, triceps | fedb | Leverage_Incline_Chest_Press |  | hammer strength incline press, incline plate-loaded chest press, incline leverage chest press, plate loaded incline bench, plate loaded incline press, plate loaded incline bench press, plate loaded incline chest press, hammer strength incline",
    "lift | decline_bench_press | Decline Bench Press | push | decline_bench_press | barbell | bar_total | both | weight, reps | chest | shoulders, triceps | fedb | Decline_Barbell_Bench_Press |  | decline barbell bench press, barbell decline bench press, decline barbell press, barbell decline bench, bb decline bench, barbell decline press, bb decline press, bb decline bench press",
    "lift | decline_dumbbell_press | Decline Dumbbell Press | push | decline_bench_press | dumbbell | per_hand | both | weight, reps | chest | shoulders, triceps | fedb | Decline_Dumbbell_Bench_Press |  | decline db press, dumbbell decline press, decline dumbbell bench press, dumbbell decline bench, db decline bench, db decline press, dumbbell decline bench press, db decline bench press",
    "lift | decline_smith_press | Decline Smith Press | push | decline_bench_press | smith | single | both | weight, reps | chest | shoulders, triceps | fedb | Smith_Machine_Decline_Press |  | smith decline press, smith machine decline press, decline smith bench press, smith decline bench, smith decline bench press",
    "lift | decline_plate_loaded_press | Decline Plate-Loaded Press | push | decline_bench_press | plate_loaded | single | both | weight, reps | chest | shoulders, triceps | fedb | Leverage_Decline_Chest_Press |  | hammer strength decline press, decline leverage chest press, plate loaded decline bench, plate loaded decline press, plate loaded decline bench press, hammer strength decline",
    "lift | close_grip_bench_press | Close-Grip Bench Press | push | close_grip_bench_press | barbell | bar_total | both | weight, reps | triceps | chest, shoulders | fedb | Close-Grip_Barbell_Bench_Press |  | close grip bench, cgbp, narrow grip bench press, close-grip barbell bench press, barbell close grip bench press, bb close grip bench press",
    # Near entry: its entry presses one dumbbell in both hands, lying across the bench. This row is two dumbbells
    #   pressed together on the bench: one hand's weight.
    "lift | close_grip_dumbbell_bench_press | Close-Grip Dumbbell Bench Press | push | close_grip_bench_press | dumbbell | per_hand | both | weight, reps | triceps | chest, shoulders | fedb_near | Close-Grip_Dumbbell_Press |  | close grip dumbbell press, close grip db press, squeeze press, dumbbell squeeze press, crush press, dumbbell close grip bench press, db close grip bench press, hex press, dumbbell hex press",
    "lift | close_grip_smith_bench_press | Close-Grip Smith Bench Press | push | close_grip_bench_press | smith | single | both | weight, reps | triceps | chest, shoulders | fedb | Smith_Machine_Close-Grip_Bench_Press |  | smith close grip bench press, smith machine close grip bench press, smith close grip bench",
    "lift | barbell_jm_press | Barbell JM Press | push | barbell_jm_press | barbell | bar_total | both | weight, reps | triceps | chest, shoulders | fedb | JM_Press |  | jm press, bb jm press",
    "lift | dumbbell_tate_press | Dumbbell Tate Press | push | dumbbell_tate_press | dumbbell | per_hand | both | weight, reps | triceps | chest, shoulders | fedb | Tate_Press |  | tate press, db tate press, elbows out triceps press",
    "lift | barbell_floor_press | Barbell Floor Press | push | barbell_floor_press | barbell | bar_total | both | weight, reps | triceps | chest, shoulders | fedb | Floor_Press |  | bb floor press",
    "lift | dumbbell_floor_press | Dumbbell Floor Press | push | barbell_floor_press | dumbbell | per_hand | both | weight, reps | triceps | chest, shoulders | fedb | Dumbbell_Floor_Press |  | db floor press",
    # Its entry touches the chest. A Spoto press stops just above it.
    "lift | spoto_bench_press | Spoto Bench Press | push | spoto_bench_press | barbell | bar_total | both | weight, reps | chest | shoulders, triceps | fedb_near | Barbell_Bench_Press_-_Medium_Grip |  | spoto press, spoto bench",
    # Its entry keeps the feet on the floor. A Larsen press holds them off it.
    "lift | larsen_bench_press | Larsen Bench Press | push | larsen_bench_press | barbell | bar_total | both | weight, reps | chest | shoulders, triceps | fedb_near | Barbell_Bench_Press_-_Medium_Grip |  | larsen press, feet up bench press, feet up bench",
    "lift | plate_svend_press | Plate Svend Press | push | plate_svend_press | plate | single | both | weight, reps | chest | forearms, shoulders, triceps | fedb | Svend_Press |  | svend press, plate squeeze press",
    "lift | back_squat | Back Squat | squat | back_squat | barbell | bar_total | both | weight, reps | quadriceps | calves, glutes, hamstrings, lower back | fedb | Barbell_Full_Squat |  | barbell squat, barbell back squat, high bar squat, low bar squat, bb squat, high bar back squat, low bar back squat",
    "lift | smith_squat | Smith Squat | squat | back_squat | smith | single | both | weight, reps | quadriceps | calves, glutes, hamstrings, lower back | fedb | Smith_Machine_Squat |  | smith machine squat, smith back squat",
    "lift | dumbbell_squat | Dumbbell Squat | squat | back_squat | dumbbell | per_hand | both | weight, reps | quadriceps | calves, glutes, hamstrings, lower back | fedb | Dumbbell_Squat |  | db squat",
    "lift | front_squat | Front Squat | squat | front_squat | barbell | bar_total | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Front_Barbell_Squat |  | barbell front squat, front barbell squat",
    "lift | barbell_zercher_squat | Barbell Zercher Squat | squat | barbell_zercher_squat | barbell | bar_total | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Zercher_Squats |  | zercher squat, bb zercher squat, zercher",
    # Its entry uses a straight bar.
    "lift | safety_bar_squat | Safety Bar Squat | squat | safety_bar_squat | barbell | bar_total | both | weight, reps | quadriceps | calves, glutes, hamstrings, lower back | fedb_near | Barbell_Full_Squat |  | ssb squat, safety squat bar squat, safety squat, yoke bar squat, ssb",
    "lift | kettlebell_front_squat | Kettlebell Front Squat | squat | front_squat | kettlebell | per_hand | both | weight, reps | quadriceps | calves, glutes | fedb | Front_Squats_With_Two_Kettlebells |  | double kettlebell front squat, kb front squat",
    # Live name. One weight held at the chest, kettlebell (its entry) or dumbbell: its weight once.
    "lift | goblet_squat | Goblet Squat | squat | goblet_squat | kettlebell | single | both | weight, reps | quadriceps | calves, glutes, hamstrings, shoulders | fedb | Goblet_Squat |  | dumbbell goblet squat, kettlebell goblet squat, kb goblet squat, db goblet squat",
    "lift | box_squat | Box Squat | squat | box_squat | barbell | bar_total | both | weight, reps | quadriceps | adductors, calves, glutes, hamstrings, lower back | fedb | Box_Squat |  | barbell box squat",
    "lift | overhead_squat | Overhead Squat | squat | overhead_squat | barbell | bar_total | both | weight, reps | quadriceps | abdominals, calves, glutes, hamstrings, lower back, shoulders, triceps | fedb | Overhead_Squat |  | ohs",
    # Live name. The plate-loaded 45 degree press: the plates as said.
    "lift | leg_press | Leg Press | squat | leg_press | plate_loaded | single | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Leg_Press |  | 45 degree leg press, plate loaded leg press, sled leg press, incline leg press",
    # Near entry: the plate-loaded leg press. The selector seated press has none.
    "lift | machine_leg_press | Machine Leg Press | squat | leg_press | machine | single | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Leg_Press |  | selectorised leg press, horizontal leg press, seated leg press, seated leg press machine",
    # Near entry: the two-leg press. Reps a leg.
    "lift | single_leg_leg_press | Single-Leg Leg Press | squat | single_leg_leg_press | plate_loaded | single | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Leg_Press |  | one leg leg press, single leg press, unilateral leg press",
    "lift | hack_squat | Hack Squat | squat | hack_squat | plate_loaded | single | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Hack_Squat |  | hack squat machine, machine hack squat, hack",
    # Near entry: the hack squat machine.
    "lift | pendulum_squat | Pendulum Squat | squat | pendulum_squat | plate_loaded | single | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Hack_Squat |  | pendulum squat machine, pendulum",
    # Near entry: the hack squat machine, a squat with no bar on the back.
    "lift | belt_squat | Belt Squat | squat | belt_squat | plate_loaded | single | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Hack_Squat |  | belt squat machine, hip belt squat",
    "lift | bodyweight_squat | Bodyweight Squat | squat | bodyweight_squat | bodyweight | bodyweight | both | weight, reps | quadriceps | glutes, hamstrings | fedb | Bodyweight_Squat |  | air squat, free squat",
    # Its entry holds a kettlebell.
    "lift | pistol_squat | Pistol Squat | squat | pistol_squat | bodyweight | bodyweight | each | weight, reps | quadriceps | calves, glutes, hamstrings, shoulders | fedb_near | Kettlebell_Pistol_Squat |  | single leg squat, one leg squat, pistol",
    # Its entry holds a plate. The weight here is what is added.
    "lift | sissy_squat | Sissy Squat | squat | sissy_squat | bodyweight | bodyweight | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Weighted_Sissy_Squat |  | weighted sissy squat, bodyweight sissy squat",
    # A knee extension with no machine. No entry of its own.
    "lift | reverse_nordic_curl | Reverse Nordic Curl | squat | reverse_nordic_curl | bodyweight | bodyweight | both | weight, reps | quadriceps |  | fedb_near | Leg_Extensions |  | reverse nordic",
    # Near entry: the bodyweight squat, held. A set is seconds.
    "lift | wall_sit | Wall Sit | squat | wall_sit | bodyweight | bodyweight | both | weight, time | quadriceps | glutes, hamstrings | fedb_near | Bodyweight_Squat |  | wall squat",
    # Live name. Its entry holds a dumbbell in each hand, rear foot raised: one hand's weight, reps a leg.
    "lift | bulgarian_split_squat | Bulgarian Split Squat | squat | bulgarian_split_squat | dumbbell | per_hand | each | weight, reps | quadriceps | glutes, hamstrings | fedb | Split_Squat_with_Dumbbells |  | bss, dumbbell bulgarian split squat, rear foot elevated split squat, db bulgarian split squat, bulgarian, bulgarian lunge, bulgarian squat",
    "lift | smith_bulgarian_split_squat | Smith Bulgarian Split Squat | squat | bulgarian_split_squat | smith | single | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Smith_Single-Leg_Split_Squat |  | smith machine bulgarian split squat, smith bulgarian",
    # Its entry rests the back foot on a bench. Reps a leg.
    "lift | barbell_bulgarian_split_squat | Barbell Bulgarian Split Squat | squat | bulgarian_split_squat | barbell | bar_total | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | One_Leg_Barbell_Squat |  | barbell rear foot elevated split squat, barbell bulgarian",
    # Its entry has the back foot raised. Here both feet are on the floor.
    "lift | dumbbell_split_squat | Dumbbell Split Squat | squat | dumbbell_split_squat | dumbbell | per_hand | each | weight, reps | quadriceps | glutes, hamstrings | fedb_near | Split_Squat_with_Dumbbells |  | db split squat, stationary split squat",
    # Its entry has the back foot raised and holds dumbbells.
    "lift | barbell_split_squat | Barbell Split Squat | squat | dumbbell_split_squat | barbell | bar_total | each | weight, reps | quadriceps | glutes, hamstrings | fedb_near | Split_Squat_with_Dumbbells |  | bb split squat",
    # Its entry has the back foot raised and holds dumbbells.
    "lift | bodyweight_split_squat | Bodyweight Split Squat | squat | dumbbell_split_squat | bodyweight | bodyweight | each | weight, reps | quadriceps | glutes, hamstrings | fedb_near | Split_Squat_with_Dumbbells |  | bw split squat",
    # Its entry has the back foot raised. Here both feet are on the floor.
    "lift | smith_split_squat | Smith Split Squat | squat | dumbbell_split_squat | smith | single | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Smith_Single-Leg_Split_Squat |  | smith machine split squat",
    # Live name. Its entry is the bodyweight lunge: added weight as plus. Reps a leg.
    "lift | walking_lunge | Walking Lunge | squat | walking_lunge | bodyweight | bodyweight | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Bodyweight_Walking_Lunge |  | bodyweight walking lunge",
    # Near entry: the bodyweight walking lunge. Reps a leg.
    "lift | dumbbell_walking_lunge | Dumbbell Walking Lunge | squat | walking_lunge | dumbbell | per_hand | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Bodyweight_Walking_Lunge |  | db walking lunge, walking lunge with dumbbells",
    # Reps a leg.
    "lift | barbell_walking_lunge | Barbell Walking Lunge | squat | walking_lunge | barbell | bar_total | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Barbell_Walking_Lunge |  | bb walking lunge",
    # Reps a leg.
    "lift | dumbbell_lunge | Dumbbell Lunge | squat | dumbbell_lunge | dumbbell | per_hand | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Dumbbell_Lunges |  | db lunge, dumbbell forward lunge, dumbbell static lunge",
    # Reps a leg.
    "lift | barbell_lunge | Barbell Lunge | squat | dumbbell_lunge | barbell | bar_total | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Barbell_Lunge |  | barbell forward lunge, barbell static lunge",
    # Reps a leg.
    "lift | dumbbell_reverse_lunge | Dumbbell Reverse Lunge | squat | dumbbell_reverse_lunge | dumbbell | per_hand | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Dumbbell_Rear_Lunge |  | db reverse lunge, dumbbell rear lunge, step back lunge",
    # Near entry: the dumbbell reverse lunge. Reps a leg.
    "lift | barbell_reverse_lunge | Barbell Reverse Lunge | squat | dumbbell_reverse_lunge | barbell | bar_total | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Dumbbell_Rear_Lunge |  | barbell rear lunge, bb reverse lunge",
    # Live name. Its entry holds a dumbbell in each hand: one hand's weight, 0 for none. Reps a leg.
    "lift | step_up | Step-Up | squat | step_up | dumbbell | per_hand | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Dumbbell_Step_Ups |  | dumbbell step-up, db step up, box step-up, weighted step up",
    # Reps a leg.
    "lift | barbell_step_up | Barbell Step-Up | squat | step_up | barbell | bar_total | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Barbell_Step_Ups |  | barbell box step up, bb step up",
    # Near entry: the kettlebell thruster; free-exercise-db has no barbell one.
    "lift | thruster | Thruster | squat | thruster | barbell | bar_total | both | weight, reps | shoulders | quadriceps, triceps | fedb_near | Kettlebell_Thruster |  | barbell thruster, bb thruster",
    # Near entry: the kettlebell thruster.
    "lift | dumbbell_thruster | Dumbbell Thruster | squat | thruster | dumbbell | per_hand | both | weight, reps | shoulders | quadriceps, triceps | fedb_near | Kettlebell_Thruster |  | db thruster",
    "lift | kettlebell_thruster | Kettlebell Thruster | squat | thruster | kettlebell | per_hand | both | weight, reps | shoulders | quadriceps, triceps | fedb | Kettlebell_Thruster |  | kb thruster, double kettlebell thruster",
    "lift | deadlift | Deadlift | hinge | deadlift | barbell | bar_total | both | weight, reps | lower back | calves, forearms, glutes, hamstrings, lats, middle back, quadriceps, traps | fedb | Barbell_Deadlift |  | barbell deadlift, conventional deadlift, bb deadlift, dl",
    "lift | deficit_deadlift | Deficit Deadlift | hinge | deficit_deadlift | barbell | bar_total | both | weight, reps | lower back | forearms, glutes, hamstrings, middle back, quadriceps, traps | fedb | Deficit_Deadlift |  | deficit pull, barbell deficit deadlift",
    "lift | trap_bar_deadlift | Trap Bar Deadlift | hinge | deadlift | trap_bar | bar_total | both | weight, reps | quadriceps | glutes, hamstrings | fedb | Trap_Bar_Deadlift |  | hex bar deadlift, trap bar dl, hex bar dl",
    # Near entry: the barbell deadlift.
    "lift | dumbbell_deadlift | Dumbbell Deadlift | hinge | deadlift | dumbbell | per_hand | both | weight, reps | lower back | calves, forearms, glutes, hamstrings, lats, middle back, quadriceps, traps | fedb_near | Barbell_Deadlift |  | db deadlift",
    # Near entry: the barbell deadlift. One kettlebell in both hands: its weight once.
    "lift | kettlebell_deadlift | Kettlebell Deadlift | hinge | deadlift | kettlebell | single | both | weight, reps | lower back | calves, forearms, glutes, hamstrings, lats, middle back, quadriceps, traps | fedb_near | Barbell_Deadlift |  | kb deadlift, kettlebell sumo deadlift",
    "lift | sumo_deadlift | Sumo Deadlift | hinge | sumo_deadlift | barbell | bar_total | both | weight, reps | hamstrings | adductors, forearms, glutes, lower back, middle back, quadriceps, traps | fedb | Sumo_Deadlift |  | barbell sumo deadlift, sumo dl, sumo, sumo pull",
    "lift | rack_pull | Rack Pull | hinge | rack_pull | barbell | bar_total | both | weight, reps | lower back | forearms, glutes, hamstrings, traps | fedb | Rack_Pulls |  | block pull, rack deadlift",
    "lift | romanian_deadlift | Romanian Deadlift | hinge | romanian_deadlift | barbell | bar_total | both | weight, reps | hamstrings | calves, glutes, lower back | fedb | Romanian_Deadlift |  | barbell romanian deadlift, barbell rdl, bb rdl, bb romanian deadlift",
    # Live name. Its entry is the stiff-legged dumbbell deadlift.
    "lift | dumbbell_romanian_deadlift | Dumbbell Romanian Deadlift | hinge | romanian_deadlift | dumbbell | per_hand | both | weight, reps | hamstrings | glutes, lower back | fedb | Stiff-Legged_Dumbbell_Deadlift |  | dumbbell rdl, db rdl, dumbbell stiff leg deadlift, db stiff leg deadlift, db romanian deadlift",
    # Near entry: the Smith stiff-legged deadlift.
    "lift | smith_romanian_deadlift | Smith Romanian Deadlift | hinge | romanian_deadlift | smith | single | both | weight, reps | hamstrings | glutes, lower back | fedb_near | Smith_Machine_Stiff-Legged_Deadlift |  | smith rdl, smith machine rdl, smith machine romanian deadlift",
    # Near entry: the barbell Romanian deadlift. One kettlebell in both hands: its weight once.
    "lift | kettlebell_romanian_deadlift | Kettlebell Romanian Deadlift | hinge | romanian_deadlift | kettlebell | single | both | weight, reps | hamstrings | calves, glutes, lower back | fedb_near | Romanian_Deadlift |  | kettlebell rdl, kb rdl, kb romanian deadlift",
    "lift | stiff_leg_deadlift | Stiff-Leg Deadlift | hinge | stiff_leg_deadlift | barbell | bar_total | both | weight, reps | hamstrings | glutes, lower back | fedb | Stiff-Legged_Barbell_Deadlift |  | sldl, stiff legged deadlift, barbell stiff leg deadlift, straight leg deadlift",
    # Near entry: the one-legged kettlebell deadlift. One dumbbell, reps a leg.
    "lift | single_leg_dumbbell_romanian_deadlift | Single-Leg Dumbbell Romanian Deadlift | hinge | single_leg_dumbbell_romanian_deadlift | dumbbell | single | each | weight, reps | hamstrings | glutes, lower back | fedb_near | Kettlebell_One-Legged_Deadlift |  | single leg rdl, single leg dumbbell rdl, one leg rdl, single leg romanian deadlift, single leg deadlift",
    # Reps a leg.
    "lift | single_leg_kettlebell_romanian_deadlift | Single-Leg Kettlebell Romanian Deadlift | hinge | single_leg_dumbbell_romanian_deadlift | kettlebell | single | each | weight, reps | hamstrings | glutes, lower back | fedb | Kettlebell_One-Legged_Deadlift |  | single leg kettlebell deadlift, single leg kb rdl, kettlebell single leg deadlift",
    "lift | good_morning | Good Morning | hinge | good_morning | barbell | bar_total | both | weight, reps | hamstrings | abdominals, glutes, lower back | fedb | Good_Morning |  | barbell good morning",
    "lift | hip_thrust | Hip Thrust | hinge | hip_thrust | barbell | bar_total | both | weight, reps | glutes | calves, hamstrings | fedb | Barbell_Hip_Thrust |  | barbell hip thrust, bb hip thrust, glute thrust, hip thruster",
    # Near entry: the barbell hip thrust.
    "lift | smith_hip_thrust | Smith Hip Thrust | hinge | hip_thrust | smith | single | both | weight, reps | glutes | calves, hamstrings | fedb_near | Barbell_Hip_Thrust |  | smith machine hip thrust",
    # Near entry: the barbell hip thrust.
    "lift | plate_loaded_hip_thrust | Plate-Loaded Hip Thrust | hinge | hip_thrust | plate_loaded | single | both | weight, reps | glutes | calves, hamstrings | fedb_near | Barbell_Hip_Thrust |  | hip thrust machine, machine hip thrust, glute drive, glute drive machine, booty builder",
    # Near entry: the barbell hip thrust. One dumbbell on the hips: its weight once.
    "lift | dumbbell_hip_thrust | Dumbbell Hip Thrust | hinge | hip_thrust | dumbbell | single | both | weight, reps | glutes | calves, hamstrings | fedb_near | Barbell_Hip_Thrust |  | db hip thrust",
    # Live name. Its entry is the barbell glute bridge: bar and plates, 0 for none.
    "lift | glute_bridge | Glute Bridge | hinge | glute_bridge | barbell | bar_total | both | weight, reps | glutes | calves, hamstrings | fedb | Barbell_Glute_Bridge |  | barbell glute bridge, hip bridge, bodyweight glute bridge",
    # Reps a leg.
    "lift | single_leg_glute_bridge | Single-Leg Glute Bridge | hinge | single_leg_glute_bridge | bodyweight | bodyweight | each | weight, reps | glutes | hamstrings | fedb | Single_Leg_Glute_Bridge |  | one leg glute bridge, single leg hip bridge",
    # Live name. Near entry: the one-arm swing, its contract entry. One kettlebell in both hands: its weight once.
    "lift | kettlebell_swing | Kettlebell Swing | hinge | kettlebell_swing | kettlebell | single | both | weight, reps | hamstrings | calves, glutes, lower back, shoulders | fedb_near | One-Arm_Kettlebell_Swings |  | kb swing, russian kettlebell swing, two hand kettlebell swing, american kettlebell swing, dumbbell swing, russian swing, swing",
    # Its entry is the one-arm swing; it has no instructions to read. Reps an arm.
    "lift | single_arm_kettlebell_swing | Single-Arm Kettlebell Swing | hinge | single_arm_kettlebell_swing | kettlebell | single | each | weight, reps | hamstrings | calves, glutes, lower back, shoulders | fedb | One-Arm_Kettlebell_Swings |  | one arm kettlebell swing, one arm kb swing, one arm swing",
    "lift | cable_pull_through | Cable Pull-Through | hinge | cable_pull_through | cable | single | both | weight, reps | glutes | hamstrings, lower back | fedb | Pull_Through |  | pull-through, glute pull through, rope pull through",
    # On a hyperextension bench: added weight as plus, such as a plate held.
    "lift | back_extension | Back Extension | hinge | back_extension | bodyweight | bodyweight | both | weight, reps | lower back | glutes, hamstrings | fedb | Hyperextensions_Back_Extensions |  | hyperextension, 45 degree back extension, roman chair back extension, back hyperextension, 45 degree hyperextension, back extension hyperextension, hyper",
    # Near entry: the bench back extension.
    "lift | machine_back_extension | Machine Back Extension | hinge | machine_back_extension | machine | single | both | weight, reps | lower back | glutes, hamstrings | fedb_near | Hyperextensions_Back_Extensions |  | back extension machine, lower back machine, seated back extension",
    "lift | reverse_hyperextension | Reverse Hyperextension | hinge | reverse_hyperextension | plate_loaded | single | both | weight, reps | hamstrings | calves, glutes | fedb | Reverse_Hyperextension |  | reverse hyper, reverse hyper machine",
    "lift | power_clean | Power Clean | hinge | power_clean | barbell | bar_total | both | weight, reps | hamstrings | calves, forearms, glutes, lower back, middle back, quadriceps, shoulders, traps, triceps | fedb | Power_Clean |  | barbell power clean",
    "lift | barbell_clean_pull | Barbell Clean Pull | hinge | barbell_clean_pull | barbell | bar_total | both | weight, reps | quadriceps | forearms, glutes, hamstrings, lower back, traps | fedb | Clean_Pull |  | clean pull",
    "lift | tire_flip | Tire Flip | hinge | tire_flip | other | single | both | weight, reps | quadriceps | calves, chest, forearms, glutes, hamstrings, lower back, shoulders, traps, triceps | fedb | Tire_Flip |  | tyre flip",
    "lift | clean | Clean | hinge | clean | barbell | bar_total | both | weight, reps | hamstrings | calves, forearms, glutes, lower back, quadriceps, shoulders, traps | fedb | Clean |  | squat clean, full clean, barbell clean",
    "lift | hang_clean | Hang Clean | hinge | hang_clean | barbell | bar_total | both | weight, reps | quadriceps | calves, forearms, glutes, hamstrings, lower back, shoulders, traps | fedb | Hang_Clean |  | barbell hang clean, hang squat clean",
    "lift | clean_and_jerk | Clean and Jerk | hinge | clean_and_jerk | barbell | bar_total | both | weight, reps | shoulders | abdominals, glutes, hamstrings, lower back, quadriceps, traps, triceps | fedb | Clean_and_Jerk |  | c and j",
    "lift | snatch | Snatch | hinge | snatch | barbell | bar_total | both | weight, reps | quadriceps | biceps, glutes, hamstrings, lower back, shoulders, traps, triceps | fedb | Snatch |  | squat snatch, full snatch",
    "lift | power_snatch | Power Snatch | hinge | power_snatch | barbell | bar_total | both | weight, reps | hamstrings | calves, glutes, lower back, quadriceps, shoulders, traps, triceps | fedb | Power_Snatch |  | ",
    # One kettlebell, reps an arm.
    "lift | kettlebell_clean | Kettlebell Clean | hinge | kettlebell_clean | kettlebell | single | each | weight, reps | hamstrings | glutes, lower back, shoulders, traps | fedb | One-Arm_Kettlebell_Clean |  | kb clean, one arm kettlebell clean",
    # One kettlebell, reps an arm.
    "lift | kettlebell_snatch | Kettlebell Snatch | hinge | kettlebell_snatch | kettlebell | single | each | weight, reps | shoulders | calves, glutes, hamstrings, lower back, traps, triceps | fedb | One-Arm_Kettlebell_Snatch |  | kb snatch, one arm kettlebell snatch",
    "lift | kettlebell_sumo_high_pull | Kettlebell Sumo High Pull | hinge | kettlebell_sumo_high_pull | kettlebell | single | both | weight, reps | traps | adductors, glutes, hamstrings, quadriceps, shoulders | fedb | Kettlebell_Sumo_High_Pull |  | kb high pull, kettlebell high pull, sumo high pull, sdhp, sumo deadlift high pull",
    "lift | overhead_press | Overhead Press | push | overhead_press | barbell | bar_total | both | weight, reps | shoulders | triceps | fedb | Standing_Military_Press |  | ohp, military press, barbell overhead press, standing press, barbell shoulder press, strict press, standing barbell press, bb overhead press, bb shoulder press, standing overhead press",
    # Its entry sits on a bench. A Z press sits on the floor.
    "lift | barbell_z_press | Barbell Z Press | push | barbell_z_press | barbell | bar_total | both | weight, reps | shoulders | triceps | fedb_near | Seated_Barbell_Military_Press |  | z press, bb z press",
    "lift | barbell_bradford_press | Barbell Bradford Press | push | barbell_bradford_press | barbell | bar_total | both | weight, reps | shoulders | triceps | fedb | Bradford_Rocky_Presses |  | bradford press, rocky press, bradford rocky press",
    "lift | dumbbell_cuban_press | Dumbbell Cuban Press | push | dumbbell_cuban_press | dumbbell | per_hand | both | weight, reps | shoulders | traps | fedb | Cuban_Press |  | cuban press, db cuban press, cuban rotation press",
    # Live name. Its entry is seated; standing takes the same lift.
    "lift | dumbbell_shoulder_press | Dumbbell Shoulder Press | push | overhead_press | dumbbell | per_hand | both | weight, reps | shoulders | triceps | fedb | Dumbbell_Shoulder_Press |  | db shoulder press, seated dumbbell press, seated dumbbell shoulder press, dumbbell overhead press, standing dumbbell press, db overhead press, seated dumbbell overhead press, standing dumbbell overhead press, standing dumbbell shoulder press",
    "lift | smith_shoulder_press | Smith Shoulder Press | push | overhead_press | smith | single | both | weight, reps | shoulders | triceps | fedb | Smith_Machine_Overhead_Shoulder_Press |  | smith machine shoulder press, smith overhead press, smith machine overhead press, smith military press, seated smith machine shoulder press",
    "lift | machine_shoulder_press | Machine Shoulder Press | push | overhead_press | machine | single | both | weight, reps | shoulders | triceps | fedb | Machine_Shoulder_Military_Press |  | shoulder press machine, seated machine shoulder press, machine overhead press",
    "lift | plate_loaded_shoulder_press | Plate-Loaded Shoulder Press | push | overhead_press | plate_loaded | single | both | weight, reps | shoulders | triceps | fedb | Leverage_Shoulder_Press |  | hammer strength shoulder press, iso-lateral shoulder press, leverage shoulder press, plate loaded overhead press, machine plates shoulder press",
    "lift | kettlebell_overhead_press | Kettlebell Overhead Press | push | overhead_press | kettlebell | per_hand | both | weight, reps | shoulders | triceps | fedb | Two-Arm_Kettlebell_Military_Press |  | kettlebell press, kb press, double kettlebell press, kettlebell shoulder press, kb overhead press, kb shoulder press",
    "lift | dumbbell_arnold_press | Dumbbell Arnold Press | push | dumbbell_arnold_press | dumbbell | per_hand | both | weight, reps | shoulders | triceps | fedb | Arnold_Dumbbell_Press | overhead_press | arnold press, arnold dumbbell press, arnold, seated arnold press, standing arnold press",
    "lift | push_press | Push Press | push | push_press | barbell | bar_total | both | weight, reps | shoulders | quadriceps, triceps | fedb | Push_Press |  | barbell push press",
    # Near entry: the power jerk, which most gyms call a push jerk.
    "lift | push_jerk | Push Jerk | push | push_jerk | barbell | bar_total | both | weight, reps | quadriceps | abdominals, calves, glutes, hamstrings, shoulders, triceps | fedb_near | Power_Jerk |  | power jerk",
    "lift | split_jerk | Split Jerk | push | split_jerk | barbell | bar_total | both | weight, reps | quadriceps | glutes, hamstrings, shoulders, triceps | fedb | Split_Jerk |  | barbell split jerk",
    # Near entry: the one-arm linear jammer, a landmine press. Reps an arm.
    "lift | landmine_press | Landmine Press | push | landmine_press | landmine | single | each | weight, reps | shoulders | chest, triceps | fedb_near | Single-Arm_Linear_Jammer |  | single arm landmine press, one arm landmine press, half kneeling landmine press",
    "lift | push_up | Push-Up | push | push_up | bodyweight | bodyweight | both | weight, reps | chest | shoulders, triceps | fedb | Pushups |  | press-up, weighted push-up, standard push up",
    "lift | incline_push_up | Incline Push-Up | push | incline_push_up | bodyweight | bodyweight | both | weight, reps | chest | shoulders, triceps | fedb | Incline_Push-Up |  | hands elevated push-up, incline press-up, elevated push up",
    "lift | decline_push_up | Decline Push-Up | push | decline_push_up | bodyweight | bodyweight | both | weight, reps | chest | shoulders, triceps | fedb | Decline_Push-Up |  | feet elevated push-up, decline press-up",
    "lift | close_grip_push_up | Close-Grip Push-Up | push | close_grip_push_up | bodyweight | bodyweight | both | weight, reps | triceps | chest, shoulders | fedb | Push-Ups_-_Close_Triceps_Position |  | diamond push-up, triangle push-up, narrow push-up, triceps push-up",
    # Its entry has the hands on the floor. Here they are raised.
    "lift | deficit_push_up | Deficit Push-Up | push | deficit_push_up | bodyweight | bodyweight | both | weight, reps | chest | shoulders, triceps | fedb_near | Pushups |  | push up on handles, deep push up",
    "lift | handstand_push_up | Handstand Push-Up | push | handstand_push_up | bodyweight | bodyweight | both | weight, reps | shoulders | triceps | fedb | Handstand_Push-Ups |  | hspu, wall handstand push-up",
    "lift | dip | Dip | push | dip | bodyweight | bodyweight | both | weight, reps | triceps | chest, shoulders | fedb | Parallel_Bar_Dip |  | parallel bar dip, weighted dip, chest dip, triceps dip, bar dip",
    # Near entry: the parallel bar dip. The help on the stack, sent as minus.
    "lift | assisted_dip | Assisted Dip | push | dip | machine | bodyweight | both | weight, reps | triceps | chest, shoulders | fedb_near | Parallel_Bar_Dip |  | assisted dip machine, machine assisted dip, assisted triceps dip",
    "lift | bench_dip | Bench Dip | push | bench_dip | bodyweight | bodyweight | both | weight, reps | triceps | chest, shoulders | fedb | Bench_Dips |  | chair dip",
    "lift | machine_dip | Machine Dip | push | machine_dip | machine | single | both | weight, reps | triceps | chest, shoulders | fedb | Dip_Machine |  | seated dip machine, dip machine, triceps dip machine",
    "lift | pull_up | Pull-Up | pull | pull_up | bodyweight | bodyweight | both | weight, reps | lats | biceps, middle back | fedb | Pullups |  | weighted pull-up, wide grip pull-up, overhand pull-up, strict pull up",
    # Near entry: the pull-up. The help on the stack, sent as minus.
    "lift | assisted_pull_up | Assisted Pull-Up | pull | pull_up | machine | bodyweight | both | weight, reps | lats | biceps, middle back | fedb_near | Pullups |  | assisted pull-up machine, machine assisted pull-up, assisted chin-up, gravitron, machine pull-up",
    # No weight: the band goes in the notes.
    "lift | band_assisted_pull_up | Band-Assisted Pull-Up | pull | pull_up | band | band | both | reps | lats | abdominals, forearms, middle back | fedb | Band_Assisted_Pull-Up |  | banded pull-up, resistance band pull-up, band pull-up",
    "lift | chin_up | Chin-Up | pull | chin_up | bodyweight | bodyweight | both | weight, reps | lats | biceps, forearms, middle back | fedb | Chin-Up |  | underhand pull-up, weighted chin-up",
    # Near entry: the V-bar pull-up.
    "lift | neutral_grip_pull_up | Neutral-Grip Pull-Up | pull | neutral_grip_pull_up | bodyweight | bodyweight | both | weight, reps | lats | biceps, middle back, shoulders | fedb_near | V-Bar_Pullup |  | hammer grip pull-up, parallel grip pull-up",
    "lift | muscle_up | Muscle-Up | pull | muscle_up | bodyweight | bodyweight | both | weight, reps | lats | abdominals, biceps, forearms, middle back, shoulders, traps, triceps | fedb | Muscle_Up |  | bar muscle-up",
    # No entry. A set is seconds. Forearms 1, lats 0.5: the owner's pick.
    "lift | dead_hang | Dead Hang | pull | dead_hang | bodyweight | bodyweight | both | weight, time | forearms | lats | ours |  |  | bar hang, hang from the bar, hang",
    # Live name. Its entry is the wide-grip pulldown on a cable stack.
    "lift | lat_pulldown | Lat Pulldown | pull | lat_pulldown | cable | single | both | weight, reps | lats | biceps, middle back, shoulders | fedb | Wide-Grip_Lat_Pulldown |  | wide grip lat pulldown, lat pull, cable lat pulldown, wide grip pulldown, front lat pulldown, lat machine, lat pulldown machine",
    # Near entry: the cable lat pulldown.
    "lift | plate_loaded_lat_pulldown | Plate-Loaded Lat Pulldown | pull | lat_pulldown | plate_loaded | single | both | weight, reps | lats | biceps, middle back, shoulders | fedb_near | Wide-Grip_Lat_Pulldown |  | hammer strength pulldown, iso-lateral pulldown, plate loaded pulldown",
    "lift | close_grip_lat_pulldown | Close-Grip Lat Pulldown | pull | close_grip_lat_pulldown | cable | single | both | weight, reps | lats | biceps, middle back, shoulders | fedb | Close-Grip_Front_Lat_Pulldown |  | close grip pulldown, v-bar pulldown, narrow grip pulldown, neutral grip pulldown, neutral grip lat pulldown",
    "lift | reverse_grip_lat_pulldown | Reverse-Grip Lat Pulldown | pull | reverse_grip_lat_pulldown | cable | single | both | weight, reps | lats | biceps, middle back, shoulders | fedb | Underhand_Cable_Pulldowns |  | underhand pulldown, reverse grip pulldown, supinated pulldown",
    # Reps an arm.
    "lift | single_arm_lat_pulldown | Single-Arm Lat Pulldown | pull | single_arm_lat_pulldown | cable | single | each | weight, reps | lats | biceps, middle back | fedb | One_Arm_Lat_Pulldown |  | one arm lat pulldown, single arm pulldown, unilateral lat pulldown",
    "lift | straight_arm_pulldown | Straight-Arm Pulldown | pull | straight_arm_pulldown | cable | single | both | weight, reps | lats |  | fedb | Straight-Arm_Pulldown |  | straight arm lat pulldown, lat prayer, cable pullover, rope straight arm pulldown, lat pushdown, stiff arm pulldown",
    "lift | barbell_row | Barbell Row | pull | barbell_row | barbell | bar_total | both | weight, reps | middle back | biceps, lats, shoulders | fedb | Bent_Over_Barbell_Row |  | bent-over barbell row, bb row, pendlay row, barbell bent over row, bb bent over row",
    "lift | bent_over_dumbbell_row | Bent-Over Dumbbell Row | pull | barbell_row | dumbbell | per_hand | both | weight, reps | middle back | biceps, lats, shoulders | fedb | Bent_Over_Two-Dumbbell_Row |  | two arm dumbbell row, dumbbell bent over row, db bent over row, double dumbbell row",
    "lift | smith_row | Smith Row | pull | barbell_row | smith | single | both | weight, reps | middle back | biceps, lats, shoulders | fedb | Smith_Machine_Bent_Over_Row |  | smith machine row, smith bent over row, smith machine bent over row",
    "lift | reverse_grip_barbell_row | Reverse-Grip Barbell Row | pull | reverse_grip_barbell_row | barbell | bar_total | both | weight, reps | middle back | biceps, lats, shoulders | fedb | Reverse_Grip_Bent-Over_Rows |  | underhand barbell row, yates row, reverse grip bent over row",
    # Live name. Its entry is the one-arm row on a bench: one dumbbell, reps an arm.
    "lift | dumbbell_row | Dumbbell Row | pull | dumbbell_row | dumbbell | single | each | weight, reps | middle back | biceps, lats, shoulders | fedb | One-Arm_Dumbbell_Row |  | one arm dumbbell row, single arm dumbbell row, db row, bench dumbbell row, kroc row, bent over single arm dumbbell row, db single arm row, dumbbell single arm row",
    # Reps an arm.
    "lift | kettlebell_row | Kettlebell Row | pull | dumbbell_row | kettlebell | single | each | weight, reps | middle back | biceps, lats | fedb | One-Arm_Kettlebell_Row |  | one arm kettlebell row, kb row, bent over kettlebell row, kb single arm row, kettlebell single arm row",
    # Its entry holds both bells off the floor. Here one stays down. The weight is one bell's.
    "lift | kettlebell_gorilla_row | Kettlebell Gorilla Row | pull | kettlebell_gorilla_row | kettlebell | single | each | weight, reps | middle back | biceps, lats | fedb_near | Alternating_Kettlebell_Row |  | gorilla row, kb gorilla row",
    # Reps an arm.
    "lift | single_arm_cable_row | Single-Arm Cable Row | pull | dumbbell_row | cable | single | each | weight, reps | middle back | biceps, lats, traps | fedb | Seated_One-arm_Cable_Pulley_Rows |  | one arm cable row, seated one arm cable row, cable single arm row",
    "lift | seated_cable_row | Seated Cable Row | pull | seated_cable_row | cable | single | both | weight, reps | middle back | biceps, lats, shoulders | fedb | Seated_Cable_Rows |  | cable row, low row, close grip cable row, cable seated row, close grip seated cable row, close grip seated row, seated pulley row, v-bar cable row",
    "lift | chest_supported_dumbbell_row | Chest-Supported Dumbbell Row | pull | chest_supported_dumbbell_row | dumbbell | per_hand | both | weight, reps | middle back | biceps, forearms, lats, shoulders | fedb | Dumbbell_Incline_Row | barbell_row | incline dumbbell row, chest supported db row, seal row dumbbell, dumbbell chest supported row, db chest supported row, incline bench dumbbell row, prone dumbbell row",
    # Near entry: the plate-loaded iso row. The selector row has none.
    "lift | machine_row | Machine Row | pull | chest_supported_dumbbell_row | machine | single | both | weight, reps | lats | biceps, middle back | fedb_near | Leverage_Iso_Row | barbell_row | seated row machine, chest supported machine row, machine chest supported row, machine seated row, selectorized row",
    "lift | plate_loaded_row | Plate-Loaded Row | pull | chest_supported_dumbbell_row | plate_loaded | single | both | weight, reps | lats | biceps, middle back | fedb | Leverage_Iso_Row | barbell_row | hammer strength row, iso-lateral row, plate loaded seated row, leverage iso row, plate loaded chest supported row, dy row",
    "lift | plate_loaded_high_row | Plate-Loaded High Row | pull | plate_loaded_high_row | plate_loaded | single | both | weight, reps | middle back | lats | fedb | Leverage_High_Row |  | hammer strength high row, high row machine, iso-lateral high row",
    # A bar in a landmine: the plates as said.
    "lift | t_bar_row | T-Bar Row | pull | t_bar_row | landmine | single | both | weight, reps | middle back | biceps, lats | fedb | T-Bar_Row_with_Handle |  | landmine row, t bar",
    "lift | chest_supported_t_bar_row | Chest-Supported T-Bar Row | pull | chest_supported_t_bar_row | plate_loaded | single | both | weight, reps | middle back | biceps, lats | fedb | Lying_T-Bar_Row |  | lying t-bar row, t-bar row machine",
    # Its entry stands astride the bar. A Meadows row stands beside its end.
    "lift | landmine_meadows_row | Landmine Meadows Row | pull | landmine_meadows_row | landmine | single | each | weight, reps | middle back | biceps, lats, lower back, traps | fedb_near | Bent_Over_One-Arm_Long_Bar_Row |  | meadows row",
    # Its entry uses a cambered bar.
    "lift | barbell_seal_row | Barbell Seal Row | pull | barbell_seal_row | barbell | bar_total | both | weight, reps | middle back | biceps, lats, traps | fedb_near | Lying_Cambered_Barbell_Row |  | seal row, lying barbell row, bench pull",
    "lift | inverted_row | Inverted Row | pull | inverted_row | bodyweight | bodyweight | both | weight, reps | middle back | lats | fedb | Inverted_Row |  | bodyweight row, australian pull-up, body row",
    # On straps or rings.
    "lift | suspension_row | Suspension Row | pull | suspension_row | bodyweight | bodyweight | both | weight, reps | middle back | biceps, lats | fedb | Suspended_Row |  | trx row, ring row",
    "lift | face_pull | Face Pull | pull | face_pull | cable | single | both | weight, reps | shoulders | middle back | fedb | Face_Pull |  | cable face pull, rope face pull",
    "lift | barbell_upright_row | Barbell Upright Row | pull | barbell_upright_row | barbell | bar_total | both | weight, reps | shoulders | traps | fedb | Upright_Barbell_Row |  | bb upright row",
    "lift | dumbbell_upright_row | Dumbbell Upright Row | pull | barbell_upright_row | dumbbell | per_hand | both | weight, reps | traps | biceps, shoulders | fedb | Standing_Dumbbell_Upright_Row |  | db upright row",
    "lift | cable_upright_row | Cable Upright Row | pull | barbell_upright_row | cable | single | both | weight, reps | traps | shoulders | fedb | Upright_Cable_Row |  | ",
    "lift | smith_upright_row | Smith Upright Row | pull | barbell_upright_row | smith | single | both | weight, reps | traps | biceps, middle back, shoulders | fedb | Smith_Machine_Upright_Row |  | smith machine upright row",
    # Live name. One hand's weight, dumbbells or handles. A set is metres.
    "lift | farmers_carry | Farmer's Carry | carry | farmers_carry | dumbbell | per_hand | both | weight, distance, time | forearms | abdominals, glutes, hamstrings, lower back, quadriceps, traps | fedb | Farmers_Walk |  | farmers walk, dumbbell farmers carry, farmers handles carry, kettlebell farmers carry",
    # Live name. Near entry: the farmer's walk, one side. Live today with no muscles.
    "lift | suitcase_carry | Suitcase Carry | carry | suitcase_carry | dumbbell | single | each | weight, distance, time | forearms | abdominals, glutes, hamstrings, lower back, quadriceps, traps | fedb_near | Farmers_Walk |  | suitcase walk, one arm farmers carry, single arm farmers walk",
    # The plates on the sled, as said. A set is metres.
    "lift | sled_push | Sled Push | carry | sled_push | sled | single | both | weight, distance, time | quadriceps | calves, chest, glutes, hamstrings, triceps | fedb | Sled_Push |  | prowler push, prowler",
    # Near entry: the sled row on a rope. Pulled hand over hand to you, as in Hyrox. A set is metres.
    "lift | sled_pull | Sled Pull | carry | sled_pull | sled | single | both | weight, distance, time | middle back | biceps, lats | fedb_near | Sled_Row |  | rope sled pull, hand over hand sled pull, sled rope pull, hyrox sled pull",
    # Walking backwards with straps or handles. A set is metres.
    "lift | sled_drag | Sled Drag | carry | sled_drag | sled | single | both | weight, distance, time | quadriceps | calves, forearms, glutes, hamstrings, lower back | fedb | Backward_Drag |  | backward sled drag, reverse sled drag, sled walk back",
    # Live name. A set is seconds; a plate on the back is added weight.
    "lift | plank | Plank | core | plank | bodyweight | bodyweight | both | weight, time | abdominals |  | fedb | Plank |  | front plank, forearm plank, weighted plank, elbow plank",
    # Live name. A set is seconds a side.
    "lift | side_plank | Side Plank | core | side_plank | bodyweight | bodyweight | each | weight, time | abdominals | shoulders | fedb | Side_Bridge |  | side bridge",
    # No entry fits. The top leg holds the body up, so the adductors come first.
    "lift | copenhagen_plank | Copenhagen Plank | core | copenhagen_plank | bodyweight | bodyweight | each | weight, time | adductors | abdominals | ours |  |  | copenhagen, copenhagen adduction, copenhagen side plank",
    # A hold on the back, near a plank's work.
    "lift | hollow_hold | Hollow Hold | core | hollow_hold | bodyweight | bodyweight | both | weight, time | abdominals |  | fedb_near | Plank |  | hollow body hold, hollow body",
    # A leg raise that is held.
    "lift | l_sit | L-Sit | core | l_sit | bodyweight | bodyweight | both | weight, time | abdominals |  | fedb_near | Hanging_Leg_Raise |  | l sit hold",
    "lift | dead_bug | Dead Bug | core | dead_bug | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Dead_Bug |  | ",
    # Its entry lies on the front. Here the hands and knees are down.
    "lift | bird_dog | Bird Dog | core | bird_dog | bodyweight | bodyweight | each | weight, reps | lower back | glutes, hamstrings | fedb_near | Superman |  | bird dog hold",
    "lift | superman | Superman | core | superman | bodyweight | bodyweight | both | weight, reps | lower back | glutes, hamstrings | fedb | Superman |  | superman hold, supermen",
    # Live name. Near entry: the hanging leg raise, its contract entry.
    "lift | hanging_knee_raise | Hanging Knee Raise | core | hanging_knee_raise | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Hanging_Leg_Raise |  | hanging knee tuck, hanging knee up",
    "lift | hanging_leg_raise | Hanging Leg Raise | core | hanging_leg_raise | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Hanging_Leg_Raise |  | straight leg hanging raise",
    # A hanging leg raise taken up to the bar.
    "lift | toes_to_bar | Toes-to-Bar | core | toes_to_bar | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Hanging_Leg_Raise |  | ttb, strict toes to bar, t2b",
    "lift | captains_chair_knee_raise | Captain's Chair Knee Raise | core | captains_chair_knee_raise | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Knee_Hip_Raise_On_Parallel_Bars |  | captains chair, vertical knee raise, roman chair knee raise, captain's chair leg raise, parallel bar knee raise, roman chair leg raise",
    "lift | lying_leg_raise | Lying Leg Raise | core | lying_leg_raise | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Flat_Bench_Lying_Leg_Raise |  | floor leg raise, bench leg raise",
    "lift | crunch | Crunch | core | crunch | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Crunches |  | floor crunch, ab crunch",
    "lift | cable_crunch | Cable Crunch | core | crunch | cable | single | both | weight, reps | abdominals |  | fedb | Cable_Crunch |  | kneeling cable crunch, rope crunch, kneeling rope crunch",
    "lift | machine_crunch | Machine Crunch | core | crunch | machine | single | both | weight, reps | abdominals |  | fedb | Ab_Crunch_Machine |  | ab crunch machine, ab machine, crunch machine, abdominal crunch machine",
    "lift | decline_crunch | Decline Crunch | core | decline_crunch | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Decline_Crunch |  | decline bench crunch",
    "lift | sit_up | Sit-Up | core | sit_up | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Sit-Up |  | weighted sit-up",
    # Its entry lies flat.
    "lift | decline_sit_up | Decline Sit-Up | core | decline_sit_up | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Sit-Up |  | decline bench sit up, weighted decline sit up",
    "lift | reverse_crunch | Reverse Crunch | core | reverse_crunch | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Reverse_Crunch |  | ",
    # Its entry is called Air Bike in free-exercise-db: the floor exercise, not the cardio machine.
    "lift | bicycle_crunch | Bicycle Crunch | core | bicycle_crunch | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Air_Bike |  | bicycle kicks, bicycle",
    # A crunch with one knee bent and the back held still.
    "lift | mcgill_curl_up | McGill Curl-Up | core | mcgill_curl_up | bodyweight | bodyweight | each | weight, reps | abdominals |  | fedb_near | Crunches |  | mcgill crunch, mcgill sit up",
    "lift | mountain_climber | Mountain Climber | core | mountain_climber | bodyweight | bodyweight | both | weight, reps | quadriceps | chest, hamstrings, shoulders | fedb | Mountain_Climbers |  | running plank",
    # The kick done lying on the back. The entry named Flutter Kicks is done on the front and is for the glutes.
    "lift | flutter_kick | Flutter Kick | core | flutter_kick | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Flat_Bench_Lying_Leg_Raise |  | scissor kick",
    "lift | v_up | V-Up | core | v_up | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Jackknife_Sit-Up |  | jackknife sit-up, v sit-up, jackknife, jack knives",
    # A weight held is added weight.
    "lift | russian_twist | Russian Twist | core | russian_twist | bodyweight | bodyweight | both | weight, reps | abdominals | lower back | fedb | Russian_Twist |  | seated twist, weighted russian twist",
    "lift | ab_wheel_rollout | Ab Wheel Rollout | core | ab_wheel_rollout | bodyweight | bodyweight | both | weight, reps | abdominals | shoulders | fedb | Ab_Roller |  | ab wheel, ab rollout, ab roller, wheel rollout, kneeling ab wheel, kneeling ab wheel rollout",
    # Live name. Reps a side.
    "lift | pallof_press | Pallof Press | core | pallof_press | cable | single | each | weight, reps | abdominals | chest, shoulders, triceps | fedb | Pallof_Press |  | cable pallof press, anti-rotation press",
    # Reps a side.
    "lift | cable_woodchop | Cable Woodchop | core | cable_woodchop | cable | single | each | weight, reps | abdominals | shoulders | fedb | Standing_Cable_Wood_Chop |  | wood chop, woodchopper, high to low woodchop, low to high woodchop",
    # One dumbbell, reps a side.
    "lift | dumbbell_side_bend | Dumbbell Side Bend | core | dumbbell_side_bend | dumbbell | single | each | weight, reps | abdominals |  | fedb | Dumbbell_Side_Bend |  | side bend, db side bend, oblique side bend",
    # Near entry: the seated barbell twist, the same turn of the trunk. Reps a side.
    "lift | machine_torso_rotation | Machine Torso Rotation | core | machine_torso_rotation | machine | single | each | weight, reps | abdominals |  | fedb_near | Seated_Barbell_Twist |  | rotary torso, torso rotation machine, oblique machine, torso rotation",
    # One ball: its weight.
    "lift | medicine_ball_slam | Medicine Ball Slam | core | medicine_ball_slam | medicine_ball | single | both | weight, reps | lats |  | fedb | Overhead_Slam |  | ball slam, slam ball, med ball slam",
    "lift | dumbbell_fly | Dumbbell Fly | accessory | dumbbell_fly | dumbbell | per_hand | both | weight, reps | chest |  | fedb | Dumbbell_Flyes |  | dumbbell flye, db fly, flat dumbbell fly, dumbbell chest fly, db chest fly",
    "lift | pec_deck | Pec Deck | accessory | dumbbell_fly | machine | single | both | weight, reps | chest |  | fedb | Butterfly |  | pec fly, pec deck fly, butterfly machine, machine fly, chest fly machine, pec dec, machine chest fly, butterfly, butterfly pec deck, pec machine, pectoral fly machine",
    # Two stacks: the weight is one stack's.
    "lift | cable_crossover | Cable Crossover | accessory | dumbbell_fly | cable | per_hand | both | weight, reps | chest | shoulders | fedb | Cable_Crossover |  | cable fly, standing cable fly, cable chest fly, high to low cable fly, cable cross, high cable fly",
    "lift | incline_dumbbell_fly | Incline Dumbbell Fly | accessory | incline_dumbbell_fly | dumbbell | per_hand | both | weight, reps | chest | shoulders | fedb | Incline_Dumbbell_Flyes |  | incline db fly, incline dumbbell flye, dumbbell incline fly, db incline fly",
    # Two stacks: the weight is one stack's.
    "lift | incline_cable_fly | Incline Cable Fly | accessory | incline_dumbbell_fly | cable | per_hand | both | weight, reps | chest | shoulders | fedb | Incline_Cable_Flye |  | incline cable flye, incline bench cable fly, cable incline fly",
    # Two stacks: the weight is one stack's.
    "lift | low_cable_crossover | Low Cable Crossover | accessory | low_cable_crossover | cable | per_hand | both | weight, reps | chest | shoulders | fedb | Low_Cable_Crossover |  | low to high cable fly, low cable fly, upward cable fly",
    # One dumbbell in both hands: its weight once.
    "lift | dumbbell_pullover | Dumbbell Pullover | accessory | dumbbell_pullover | dumbbell | single | both | weight, reps | chest | lats, shoulders, triceps | fedb | Bent-Arm_Dumbbell_Pullover |  | db pullover, pullover",
    # Live name. Its entry uses a dumbbell in each hand: one hand's weight.
    "lift | lateral_raise | Lateral Raise | accessory | lateral_raise | dumbbell | per_hand | both | weight, reps | shoulders |  | fedb | Side_Lateral_Raise |  | dumbbell lateral raise, side lateral raise, side raise, db lateral raise, laterals, seated lateral raise, side lateral",
    # Its entry lifts the arms to the front and side. Here they go up in a Y.
    "lift | dumbbell_y_raise | Dumbbell Y Raise | accessory | dumbbell_y_raise | dumbbell | per_hand | both | weight, reps | shoulders | biceps | fedb_near | Dumbbell_Raise |  | y raise, db y raise, incline y raise",
    # One handle, reps an arm.
    "lift | cable_lateral_raise | Cable Lateral Raise | accessory | lateral_raise | cable | single | each | weight, reps | shoulders | forearms | fedb | Standing_Low-Pulley_Deltoid_Raise |  | single arm cable lateral raise, cable side raise, one arm cable lateral raise, behind the back cable lateral raise, cable side lateral",
    # Near entry: the dumbbell lateral raise.
    "lift | machine_lateral_raise | Machine Lateral Raise | accessory | lateral_raise | machine | single | both | weight, reps | shoulders |  | fedb_near | Side_Lateral_Raise |  | lateral raise machine, machine side raise",
    "lift | dumbbell_front_raise | Dumbbell Front Raise | accessory | dumbbell_front_raise | dumbbell | per_hand | both | weight, reps | shoulders |  | fedb | Front_Dumbbell_Raise |  | db front raise, front dumbbell raise, front delt raise",
    # Its entry uses one handle in one hand: reps an arm.
    "lift | cable_front_raise | Cable Front Raise | accessory | dumbbell_front_raise | cable | single | each | weight, reps | shoulders |  | fedb | Front_Cable_Raise |  | ",
    # One plate in both hands: its weight.
    "lift | plate_front_raise | Plate Front Raise | accessory | dumbbell_front_raise | plate | single | both | weight, reps | shoulders |  | fedb | Front_Plate_Raise |  | plate raise, front plate raise",
    "lift | dumbbell_rear_delt_fly | Dumbbell Rear Delt Fly | accessory | dumbbell_rear_delt_fly | dumbbell | per_hand | both | weight, reps | shoulders |  | fedb | Seated_Bent-Over_Rear_Delt_Raise |  | bent over reverse fly, rear delt raise, db rear delt fly, reverse dumbbell fly, dumbbell reverse fly, db reverse fly, bent over lateral raise, bent over rear delt fly, bent over rear delt raise",
    "lift | reverse_pec_deck | Reverse Pec Deck | accessory | dumbbell_rear_delt_fly | machine | single | both | weight, reps | shoulders |  | fedb | Reverse_Machine_Flyes |  | rear delt machine, reverse machine fly, rear delt pec deck, reverse fly machine, machine rear delt fly, machine reverse fly, rear delt reverse fly machine",
    # Two stacks: the weight is one stack's.
    "lift | cable_rear_delt_fly | Cable Rear Delt Fly | accessory | dumbbell_rear_delt_fly | cable | per_hand | both | weight, reps | shoulders |  | fedb | Cable_Rear_Delt_Fly |  | cable reverse fly, cable rear delt raise",
    # No weight.
    "lift | band_pull_apart | Band Pull-Apart | accessory | band_pull_apart | band | band | both | reps | shoulders | middle back, traps | fedb | Band_Pull_Apart |  | pull-aparts",
    # Reps an arm.
    "lift | cable_external_rotation | Cable External Rotation | accessory | cable_external_rotation | cable | single | each | weight, reps | shoulders |  | fedb | External_Rotation_with_Cable |  | external rotation, cable shoulder external rotation",
    "lift | barbell_shrug | Barbell Shrug | accessory | barbell_shrug | barbell | bar_total | both | weight, reps | traps |  | fedb | Barbell_Shrug |  | bb shrug",
    "lift | dumbbell_shrug | Dumbbell Shrug | accessory | barbell_shrug | dumbbell | per_hand | both | weight, reps | traps |  | fedb | Dumbbell_Shrug |  | db shrug",
    # Near entry: the barbell shrug.
    "lift | trap_bar_shrug | Trap Bar Shrug | accessory | barbell_shrug | trap_bar | bar_total | both | weight, reps | traps |  | fedb_near | Barbell_Shrug |  | hex bar shrug",
    # Near entry: the Smith behind-the-back shrug.
    "lift | smith_shrug | Smith Shrug | accessory | barbell_shrug | smith | single | both | weight, reps | traps | shoulders | fedb_near | Smith_Machine_Behind_the_Back_Shrug |  | smith machine shrug",
    "lift | cable_shrug | Cable Shrug | accessory | barbell_shrug | cable | single | both | weight, reps | traps |  | fedb | Cable_Shrugs |  | ",
    # Live name. One hand's weight, reps an arm, together or alternating.
    "lift | dumbbell_curl | Dumbbell Curl | accessory | dumbbell_curl | dumbbell | per_hand | both | weight, reps | biceps | forearms | fedb | Dumbbell_Bicep_Curl |  | dumbbell bicep curl, db curl, alternating dumbbell curl, standing dumbbell curl, seated dumbbell curl, db bicep curl, standing curl",
    "lift | barbell_curl | Barbell Curl | accessory | dumbbell_curl | barbell | bar_total | both | weight, reps | biceps | forearms | fedb | Barbell_Curl |  | bb curl, barbell bicep curl, standing barbell curl, straight bar curl, bb bicep curl, 21s, 21s curl, curl 21s",
    "lift | ez_bar_curl | EZ Bar Curl | accessory | dumbbell_curl | ez_bar | bar_total | both | weight, reps | biceps |  | fedb | EZ-Bar_Curl |  | ez curl, ez bar bicep curl, cambered bar curl",
    "lift | cable_curl | Cable Curl | accessory | dumbbell_curl | cable | single | both | weight, reps | biceps |  | fedb | Standing_Biceps_Cable_Curl |  | cable bicep curl, standing cable curl, straight bar cable curl",
    "lift | barbell_reverse_curl | Barbell Reverse Curl | accessory | barbell_reverse_curl | barbell | bar_total | both | weight, reps | biceps | forearms | fedb | Reverse_Barbell_Curl |  | bb reverse curl, reverse barbell curl, reverse grip barbell curl",
    # Its entry uses a straight bar.
    "lift | ez_bar_reverse_curl | EZ Bar Reverse Curl | accessory | barbell_reverse_curl | ez_bar | bar_total | both | weight, reps | biceps | forearms | fedb_near | Reverse_Barbell_Curl |  | ez reverse curl, reverse ez bar curl, ez bar reverse grip curl",
    "lift | dumbbell_reverse_curl | Dumbbell Reverse Curl | accessory | barbell_reverse_curl | dumbbell | per_hand | both | weight, reps | biceps | forearms | fedb | Standing_Dumbbell_Reverse_Curl |  | db reverse curl, reverse dumbbell curl, reverse grip dumbbell curl",
    "lift | cable_reverse_curl | Cable Reverse Curl | accessory | barbell_reverse_curl | cable | single | both | weight, reps | biceps | forearms | fedb | Reverse_Cable_Curl |  | reverse cable curl, reverse grip cable curl",
    "lift | dumbbell_zottman_curl | Dumbbell Zottman Curl | accessory | dumbbell_zottman_curl | dumbbell | per_hand | both | weight, reps | biceps | forearms | fedb | Zottman_Curl |  | zottman curl, db zottman curl",
    "lift | ez_bar_spider_curl | EZ Bar Spider Curl | accessory | ez_bar_spider_curl | ez_bar | bar_total | both | weight, reps | biceps |  | fedb | Spider_Curl |  | ez spider curl",
    # Its entry uses an EZ bar.
    "lift | dumbbell_spider_curl | Dumbbell Spider Curl | accessory | ez_bar_spider_curl | dumbbell | per_hand | both | weight, reps | biceps |  | fedb_near | Spider_Curl |  | db spider curl",
    # Its entry faces the cable. Here the cable is behind the body, one arm at a time.
    "lift | bayesian_cable_curl | Bayesian Cable Curl | accessory | bayesian_cable_curl | cable | single | each | weight, reps | biceps |  | fedb_near | Standing_One-Arm_Cable_Curl |  | bayesian curl, behind the back cable curl, behind the body cable curl",
    "lift | barbell_drag_curl | Barbell Drag Curl | accessory | barbell_drag_curl | barbell | bar_total | both | weight, reps | biceps | forearms | fedb | Drag_Curl |  | drag curl, bb drag curl",
    "lift | machine_curl | Machine Curl | accessory | dumbbell_curl | machine | single | both | weight, reps | biceps |  | fedb | Machine_Bicep_Curl |  | bicep curl machine, biceps machine, machine bicep curl, arm curl machine",
    # Its entry, filed under barbell, uses an EZ bar.
    "lift | ez_bar_preacher_curl | EZ Bar Preacher Curl | accessory | ez_bar_preacher_curl | ez_bar | bar_total | both | weight, reps | biceps |  | fedb | Preacher_Curl |  | ez preacher curl, preacher bench curl",
    "lift | dumbbell_preacher_curl | Dumbbell Preacher Curl | accessory | ez_bar_preacher_curl | dumbbell | per_hand | both | weight, reps | biceps |  | fedb | Two-Arm_Dumbbell_Preacher_Curl |  | db preacher curl, one arm dumbbell preacher curl, single arm preacher curl",
    "lift | machine_preacher_curl | Machine Preacher Curl | accessory | ez_bar_preacher_curl | machine | single | both | weight, reps | biceps |  | fedb | Machine_Preacher_Curls |  | preacher curl machine, preacher machine",
    "lift | cable_preacher_curl | Cable Preacher Curl | accessory | ez_bar_preacher_curl | cable | single | both | weight, reps | biceps | forearms | fedb | Cable_Preacher_Curl |  | ",
    "lift | dumbbell_hammer_curl | Dumbbell Hammer Curl | accessory | dumbbell_hammer_curl | dumbbell | per_hand | both | weight, reps | biceps |  | fedb | Hammer_Curls | dumbbell_curl | db hammer curl, alternating hammer curl, neutral grip curl, cross body hammer curl, cross-body curl, pinwheel curl, hammer, seated hammer curl, standing hammer curl",
    "lift | cable_hammer_curl | Cable Hammer Curl | accessory | dumbbell_hammer_curl | cable | single | both | weight, reps | biceps |  | fedb | Cable_Hammer_Curls_-_Rope_Attachment | dumbbell_curl | rope hammer curl, cable rope curl, rope curl",
    "lift | incline_dumbbell_curl | Incline Dumbbell Curl | accessory | incline_dumbbell_curl | dumbbell | per_hand | both | weight, reps | biceps |  | fedb | Incline_Dumbbell_Curl | dumbbell_curl | incline curl, incline db curl, incline bench curl, seated incline curl, seated incline dumbbell curl",
    # One dumbbell, reps an arm.
    "lift | dumbbell_concentration_curl | Dumbbell Concentration Curl | accessory | dumbbell_concentration_curl | dumbbell | single | each | weight, reps | biceps | forearms | fedb | Concentration_Curls |  | concentration curl, seated concentration curl",
    # Live name. Its entry uses a bar on a cable stack.
    "lift | triceps_pushdown | Triceps Pushdown | accessory | triceps_pushdown | cable | single | both | weight, reps | triceps |  | fedb | Triceps_Pushdown |  | cable pushdown, bar pushdown, straight bar pushdown, v-bar pushdown, triceps pressdown, cable triceps pushdown",
    "lift | rope_pushdown | Rope Pushdown | accessory | rope_pushdown | cable | single | both | weight, reps | triceps |  | fedb | Triceps_Pushdown_-_Rope_Attachment |  | rope triceps pushdown, tricep rope pushdown, rope pressdown",
    "lift | overhead_cable_triceps_extension | Overhead Cable Triceps Extension | accessory | overhead_cable_triceps_extension | cable | single | both | weight, reps | triceps |  | fedb | Cable_Rope_Overhead_Triceps_Extension |  | cable overhead extension, overhead rope extension, cable overhead triceps extension, overhead rope triceps extension, rope overhead triceps extension",
    # One dumbbell in both hands: its weight once.
    "lift | overhead_dumbbell_triceps_extension | Overhead Dumbbell Triceps Extension | accessory | overhead_cable_triceps_extension | dumbbell | single | both | weight, reps | triceps |  | fedb | Standing_Dumbbell_Triceps_Extension |  | dumbbell overhead extension, overhead dumbbell extension, seated dumbbell triceps extension, dumbbell overhead triceps extension, db overhead triceps extension, dumbbell french press, seated dumbbell overhead triceps extension",
    # Its entry takes a barbell or an EZ bar.
    "lift | overhead_ez_bar_triceps_extension | Overhead EZ Bar Triceps Extension | accessory | overhead_cable_triceps_extension | ez_bar | bar_total | both | weight, reps | triceps | shoulders | fedb | Standing_Overhead_Barbell_Triceps_Extension |  | french press, ez bar overhead extension, overhead ez bar extension, standing french press, ez bar overhead triceps extension",
    "lift | ez_bar_skull_crusher | EZ Bar Skull Crusher | accessory | ez_bar_skull_crusher | ez_bar | bar_total | both | weight, reps | triceps | forearms | fedb | EZ-Bar_Skullcrusher |  | ez skull crusher, barbell skull crusher, ez bar lying triceps extension, nose breaker, skull",
    "lift | dumbbell_skull_crusher | Dumbbell Skull Crusher | accessory | ez_bar_skull_crusher | dumbbell | per_hand | both | weight, reps | triceps | chest, shoulders | fedb | Lying_Dumbbell_Tricep_Extension |  | db skull crusher, lying dumbbell triceps extension, dumbbell lying triceps extension, db lying triceps extension",
    # Its entry holds a dumbbell in each hand: one hand's weight. One arm at a time takes the same lift.
    "lift | dumbbell_triceps_kickback | Dumbbell Triceps Kickback | accessory | dumbbell_triceps_kickback | dumbbell | per_hand | both | weight, reps | triceps |  | fedb | Tricep_Dumbbell_Kickback |  | triceps kickback, db kickback, dumbbell kickback, single arm kickback",
    "lift | machine_triceps_extension | Machine Triceps Extension | accessory | machine_triceps_extension | machine | single | both | weight, reps | triceps |  | fedb | Machine_Triceps_Extension |  | triceps machine, tricep extension machine",
    "lift | barbell_wrist_curl | Barbell Wrist Curl | accessory | barbell_wrist_curl | barbell | bar_total | both | weight, reps | forearms |  | fedb | Palms-Up_Barbell_Wrist_Curl_Over_A_Bench |  | bb wrist curl",
    "lift | dumbbell_wrist_curl | Dumbbell Wrist Curl | accessory | barbell_wrist_curl | dumbbell | per_hand | both | weight, reps | forearms |  | fedb | Palms-Up_Dumbbell_Wrist_Curl_Over_A_Bench |  | db wrist curl",
    "lift | barbell_reverse_wrist_curl | Barbell Reverse Wrist Curl | accessory | barbell_reverse_wrist_curl | barbell | bar_total | both | weight, reps | forearms |  | fedb | Palms-Down_Wrist_Curl_Over_A_Bench |  | bb reverse wrist curl, reverse barbell wrist curl, barbell wrist extension",
    "lift | dumbbell_reverse_wrist_curl | Dumbbell Reverse Wrist Curl | accessory | barbell_reverse_wrist_curl | dumbbell | per_hand | both | weight, reps | forearms |  | fedb | Palms-Down_Dumbbell_Wrist_Curl_Over_A_Bench |  | db reverse wrist curl, reverse dumbbell wrist curl, dumbbell wrist extension",
    "lift | wrist_roller | Wrist Roller | accessory | wrist_roller | other | single | both | weight, reps | forearms | shoulders | fedb | Wrist_Roller |  | wrist roll, wrist roller machine",
    "lift | leg_extension | Leg Extension | accessory | leg_extension | machine | single | both | weight, reps | quadriceps |  | fedb | Leg_Extensions |  | leg extensions machine, quad extension, knee extension",
    # Reps a leg.
    "lift | single_leg_leg_extension | Single-Leg Leg Extension | accessory | single_leg_leg_extension | machine | single | each | weight, reps | quadriceps |  | fedb | Single-Leg_Leg_Extension |  | one leg leg extension, single leg extension, unilateral leg extension",
    # Live name. Its entry is the lying leg curl: the seated and standing ones are their own lifts.
    "lift | leg_curl | Leg Curl | accessory | leg_curl | machine | single | both | weight, reps | hamstrings |  | fedb | Lying_Leg_Curls |  | lying leg curl, prone leg curl, lying hamstring curl, leg curl machine",
    "lift | seated_leg_curl | Seated Leg Curl | accessory | seated_leg_curl | machine | single | both | weight, reps | hamstrings |  | fedb | Seated_Leg_Curl |  | seated hamstring curl, seated leg curl machine",
    # Reps a leg.
    "lift | standing_leg_curl | Standing Leg Curl | accessory | standing_leg_curl | machine | single | each | weight, reps | hamstrings |  | fedb | Standing_Leg_Curl |  | standing hamstring curl, single leg standing curl",
    "lift | nordic_hamstring_curl | Nordic Hamstring Curl | accessory | nordic_hamstring_curl | bodyweight | bodyweight | both | weight, reps | hamstrings | calves, glutes | fedb | Floor_Glute-Ham_Raise |  | nordic curl, nordics, nordic hamstring, natural glute ham raise",
    # On a glute-ham bench (GHD).
    "lift | glute_ham_raise | Glute-Ham Raise | hinge | glute_ham_raise | bodyweight | bodyweight | both | weight, reps | hamstrings | calves, glutes | fedb | Glute_Ham_Raise |  | ghr, ghd raise, ghd hamstring curl",
    # Live name. Its entry is the standing calf raise machine.
    "lift | calf_raise | Calf Raise | accessory | calf_raise | machine | single | both | weight, reps | calves |  | fedb | Standing_Calf_Raises |  | standing calf raise, standing calf raise machine, calf raise machine, machine calf raise, standing calf",
    # The front of the shin is no muscle of the 17: its entry files it under calves.
    "lift | tibialis_raise | Tibialis Raise | accessory | tibialis_raise | bodyweight | bodyweight | both | weight, reps | calves |  | fedb_near | Anterior_Tibialis-SMR |  | tib raise, tibialis anterior raise, toe raise, shin raise",
    "lift | smith_calf_raise | Smith Calf Raise | accessory | calf_raise | smith | single | both | weight, reps | calves |  | fedb | Smith_Machine_Calf_Raise |  | smith machine calf raise, smith standing calf raise",
    "lift | dumbbell_calf_raise | Dumbbell Calf Raise | accessory | calf_raise | dumbbell | per_hand | both | weight, reps | calves |  | fedb | Standing_Dumbbell_Calf_Raise |  | db calf raise, standing dumbbell calf raise",
    "lift | seated_calf_raise | Seated Calf Raise | accessory | seated_calf_raise | plate_loaded | single | both | weight, reps | calves |  | fedb | Seated_Calf_Raise |  | seated calf raise machine, seated calf machine, seated calf",
    "lift | leg_press_calf_raise | Leg Press Calf Raise | accessory | leg_press_calf_raise | plate_loaded | single | both | weight, reps | calves |  | fedb | Calf_Press_On_The_Leg_Press_Machine |  | leg press calf press, calf press on leg press, plate loaded calf press",
    "lift | machine_calf_press | Machine Calf Press | accessory | machine_calf_press | machine | single | both | weight, reps | calves |  | fedb | Calf_Press |  | calf press machine, seated calf press, calf extension machine",
    "lift | machine_hip_abduction | Machine Hip Abduction | accessory | machine_hip_abduction | machine | single | both | weight, reps | abductors | glutes | fedb | Thigh_Abductor |  | hip abductor, abductor machine, hip abduction machine, outer thigh machine, abduction machine, bad girl machine, seated hip abduction",
    # Near entry: the abductor machine. Reps a leg.
    "lift | cable_hip_abduction | Cable Hip Abduction | accessory | machine_hip_abduction | cable | single | each | weight, reps | abductors | glutes | fedb_near | Thigh_Abductor |  | standing cable abduction, cable abduction, standing cable hip abduction",
    # Near entry: the monster walk, which steps forward and back. No weight.
    "lift | band_lateral_walk | Band Lateral Walk | accessory | band_lateral_walk | band | band | both | reps | abductors |  | fedb_near | Monster_Walk |  | monster walk, band walk, banded lateral walk, crab walk, banded side walk, band side step",
    "lift | machine_hip_adduction | Machine Hip Adduction | accessory | machine_hip_adduction | machine | single | both | weight, reps | adductors | glutes, hamstrings | fedb | Thigh_Adductor |  | hip adductor, adductor machine, hip adduction machine, inner thigh machine, adduction machine, good girl machine, seated hip adduction",
    # Near entry: the adductor machine. free-exercise-db's own cable adduction lists only quadriceps. Reps a leg.
    "lift | cable_hip_adduction | Cable Hip Adduction | accessory | machine_hip_adduction | cable | single | each | weight, reps | adductors | glutes, hamstrings | fedb_near | Thigh_Adductor |  | standing cable adduction, cable adduction",
    # Reps a leg.
    "lift | cable_glute_kickback | Cable Glute Kickback | accessory | cable_glute_kickback | cable | single | each | weight, reps | glutes | hamstrings | fedb | One-Legged_Cable_Kickback |  | cable kickback, cable donkey kick",
    # Near entry: the bodyweight kickback. Reps a leg.
    "lift | machine_glute_kickback | Machine Glute Kickback | accessory | cable_glute_kickback | machine | single | each | weight, reps | glutes | hamstrings | fedb_near | Glute_Kickback |  | glute kickback machine, glute machine, multi-hip kickback, rear kick machine",
    # One kettlebell, reps a side.
    "lift | kettlebell_turkish_get_up | Kettlebell Turkish Get-Up | core | kettlebell_turkish_get_up | kettlebell | single | each | weight, reps | shoulders | abdominals, calves, hamstrings, quadriceps, triceps | fedb | Kettlebell_Turkish_Get-Up_Squat_style |  | turkish get-up, tgu, get-up",
    # One kettlebell, reps a side.
    "lift | kettlebell_windmill | Kettlebell Windmill | core | kettlebell_windmill | kettlebell | single | each | weight, reps | abdominals | glutes, hamstrings, shoulders, triceps | fedb | Kettlebell_Windmill |  | kb windmill, windmill",
    "lift | kettlebell_halo | Kettlebell Halo | accessory | kettlebell_halo | kettlebell | single | both | weight, reps | shoulders | abdominals, middle back, traps, triceps | fedb | Kettlebell_Halo |  | kb halo, halo",
    # Near entry: the barbell walking lunge. The bag on the shoulders, its weight once.
    "lift | sandbag_lunge | Sandbag Lunge | squat | walking_lunge | sandbag | single | both | weight, distance, time | quadriceps | calves, glutes, hamstrings | fedb_near | Barbell_Walking_Lunge |  | sandbag walking lunge, hyrox lunges",
    # Near entry: the thruster, a squat into a press; the ball is thrown to a target. One ball: its weight.
    "lift | wall_ball | Wall Ball | squat | wall_ball | medicine_ball | single | both | weight, reps | shoulders | quadriceps, triceps | fedb_near | Kettlebell_Thruster |  | wall ball shot",
    # Near entry: the standing long jump. The burpee's push-up is not in it.
    "lift | burpee_broad_jump | Burpee Broad Jump | squat | burpee_broad_jump | bodyweight | bodyweight | both | weight, distance, time | quadriceps | calves, glutes, hamstrings | fedb_near | Standing_Long_Jump |  | burpee jump, hyrox burpees",
    # Reps; a weighted vest is added weight.
    "lift | box_jump | Box Jump | squat | box_jump | bodyweight | bodyweight | both | weight, reps | hamstrings | abductors, adductors, calves, glutes, quadriceps | fedb | Front_Box_Jump |  | front box jump, plyo box jump, plyometric box jump",
    # Near entry: mountain climbers, a burpee's plank and leg drive; the push-up and the jump are not in it.
    #   free-exercise-db has no burpee. Approved by the owner, 2026-11-19.
    "lift | burpee | Burpee | squat | burpee | bodyweight | bodyweight | both | weight, reps | quadriceps | chest, hamstrings, shoulders | fedb_near | Mountain_Climbers |  | full burpee, chest to floor burpee, burpy, berpee",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_chest_press | Band Chest Press | push | bench_press | band | band | both | reps | chest | shoulders, triceps | fedb_near | Standing_Cable_Chest_Press |  | band bench, band bench press, standing band chest press",
    "lift | reverse_grip_barbell_bench_press | Reverse-Grip Barbell Bench Press | push | reverse_grip_barbell_bench_press | barbell | bar_total | both | weight, reps | triceps | chest, shoulders | fedb | Reverse_Triceps_Bench_Press |  | reverse grip bench, reverse grip bench press",
    # Its entry uses a free bar.
    "lift | smith_jm_press | Smith JM Press | push | barbell_jm_press | smith | single | both | weight, reps | triceps | chest, shoulders | fedb_near | JM_Press |  | smith machine jm press",
    # Its entry uses one bell. Here one is in each hand.
    "lift | kettlebell_floor_press | Kettlebell Floor Press | push | barbell_floor_press | kettlebell | per_hand | both | weight, reps | chest | triceps | fedb_near | One-Arm_Kettlebell_Floor_Press |  | kb floor press",
    "lift | barbell_board_press | Barbell Board Press | push | barbell_board_press | barbell | bar_total | both | weight, reps | triceps | chest, forearms, lats, shoulders | fedb | Board_Press |  | 2 board press, 3 board press, bench press with boards, board press",
    "lift | barbell_pin_press | Barbell Pin Press | push | barbell_pin_press | barbell | bar_total | both | weight, reps | triceps | chest, forearms, lats, middle back, shoulders | fedb | Pin_Presses |  | dead bench, pin bench press, pin press",
    "lift | barbell_guillotine_press | Barbell Guillotine Press | push | barbell_guillotine_press | barbell | bar_total | both | weight, reps | chest | shoulders, triceps | fedb | Neck_Press |  | guillotine bench press, guillotine press",
    # Its entry uses a bar.
    "lift | plate_ground_to_overhead | Plate Ground-to-Overhead | hinge | plate_ground_to_overhead | plate | single | both | weight, reps | shoulders | abdominals, calves, glutes, hamstrings, lower back, middle back, quadriceps, traps, triceps | fedb_near | Clean_and_Press |  | ",
    # Its entry uses a free bar.
    "lift | smith_front_squat | Smith Front Squat | squat | front_squat | smith | single | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Front_Barbell_Squat |  | smith machine front squat",
    "lift | band_squat | Band Squat | squat | back_squat | band | band | both | reps | quadriceps | calves, glutes, hamstrings, lower back | fedb | Squats_-_With_Bands |  | ",
    # Its entry uses a bar. Here a dumbbell is held at each shoulder.
    "lift | dumbbell_front_squat | Dumbbell Front Squat | squat | front_squat | dumbbell | per_hand | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Front_Barbell_Squat |  | db front squat",
    "lift | dumbbell_sumo_squat | Dumbbell Sumo Squat | squat | dumbbell_sumo_squat | dumbbell | single | both | weight, reps | quadriceps | abdominals, calves, glutes, hamstrings | fedb | Plie_Dumbbell_Squat |  | db sumo squat, dumbbell plie squat, plie squat",
    # Its entry starts standing. A pin squat starts at the bottom, off the rack's pins.
    "lift | barbell_pin_squat | Barbell Pin Squat | squat | barbell_pin_squat | barbell | bar_total | both | weight, reps | quadriceps | calves, glutes, hamstrings, lower back | fedb_near | Barbell_Full_Squat |  | anderson squat, pin squat",
    "lift | barbell_hack_squat | Barbell Hack Squat | squat | barbell_hack_squat | barbell | bar_total | both | weight, reps | quadriceps | calves, forearms, hamstrings | fedb | Barbell_Hack_Squat |  | ",
    # Its entry faces out. Here the person faces the pad.
    "lift | machine_reverse_hack_squat | Machine Reverse Hack Squat | squat | machine_reverse_hack_squat | machine | single | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Hack_Squat |  | reverse hack squat",
    # Its entry slides on a rail. A V-squat swings on an arm.
    "lift | machine_v_squat | Machine V-Squat | squat | machine_v_squat | machine | single | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Hack_Squat |  | hammer strength v squat, v squat",
    # Its entry holds a kettlebell. Here the end of a bar is held.
    "lift | landmine_squat | Landmine Squat | squat | landmine_squat | landmine | single | both | weight, reps | quadriceps | calves, glutes, hamstrings, shoulders | fedb_near | Goblet_Squat |  | landmine front squat, landmine goblet squat",
    # Its entry holds a kettlebell. Here a cable's handle is held.
    "lift | cable_squat | Cable Squat | squat | cable_squat | cable | single | both | weight, reps | quadriceps | calves, glutes, hamstrings, shoulders | fedb_near | Goblet_Squat |  | cable goblet squat",
    # Its entry has no straps to hold.
    "lift | suspension_squat | Suspension Squat | squat | suspension_squat | bodyweight | bodyweight | both | weight, reps | quadriceps | glutes, hamstrings | fedb_near | Bodyweight_Squat |  | ",
    "lift | jump_squat | Jump Squat | squat | jump_squat | bodyweight | bodyweight | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Freehand_Jump_Squat |  | ",
    # Its entry carries a bar and bends less.
    "lift | cossack_squat | Cossack Squat | squat | cossack_squat | bodyweight | bodyweight | each | weight, reps | quadriceps | calves, hamstrings, lower back | fedb_near | Barbell_Side_Split_Squat |  | cossack",
    # Its entry holds the free leg in front. Here it is held behind.
    "lift | shrimp_squat | Shrimp Squat | squat | shrimp_squat | bodyweight | bodyweight | each | weight, reps | quadriceps | calves, glutes, hamstrings, shoulders | fedb_near | Kettlebell_Pistol_Squat |  | ",
    # Its entry uses dumbbells. Here a band is the load.
    "lift | band_split_squat | Band Split Squat | squat | dumbbell_split_squat | band | band | each | reps | quadriceps | glutes, hamstrings | fedb_near | Split_Squat_with_Dumbbells |  | ",
    # Its entry walks. Here the person stays in one place.
    "lift | bodyweight_lunge | Bodyweight Lunge | squat | dumbbell_lunge | bodyweight | bodyweight | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Bodyweight_Walking_Lunge |  | ",
    # Its entry walks forward.
    "lift | bodyweight_reverse_lunge | Bodyweight Reverse Lunge | squat | dumbbell_reverse_lunge | bodyweight | bodyweight | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Bodyweight_Walking_Lunge |  | ",
    # Its entry walks forward. Here the step is to the side.
    "lift | bodyweight_lateral_lunge | Bodyweight Lateral Lunge | squat | dumbbell_lateral_lunge | bodyweight | bodyweight | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Bodyweight_Walking_Lunge |  | bodyweight side lunge",
    "lift | jumping_lunge | Jumping Lunge | squat | jumping_lunge | bodyweight | bodyweight | both | weight, reps | quadriceps | calves, glutes, hamstrings | fedb | Split_Jump |  | split jump",
    # Its entry uses dumbbells. Reps a leg.
    "lift | kettlebell_lunge | Kettlebell Lunge | squat | dumbbell_lunge | kettlebell | per_hand | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Dumbbell_Lunges |  | kb lunge",
    # Its entry uses a free bar. Reps a leg.
    "lift | smith_lunge | Smith Lunge | squat | dumbbell_lunge | smith | single | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Barbell_Lunge |  | smith machine lunge",
    # Its entry steps forward. Here the step is to the side.
    "lift | dumbbell_lateral_lunge | Dumbbell Lateral Lunge | squat | dumbbell_lateral_lunge | dumbbell | per_hand | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Dumbbell_Lunges |  | db lateral lunge, db side lunge, dumbbell side lunge",
    # Its entry steps forward. Here the back foot crosses behind.
    "lift | dumbbell_curtsy_lunge | Dumbbell Curtsy Lunge | squat | dumbbell_curtsy_lunge | dumbbell | per_hand | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Dumbbell_Lunges |  | curtsy lunge, curtsy squat, db curtsy lunge",
    # Its entry uses a free bar. Reps a leg.
    "lift | smith_reverse_lunge | Smith Reverse Lunge | squat | dumbbell_reverse_lunge | smith | single | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Dumbbell_Rear_Lunge |  | smith machine reverse lunge",
    # Its entry holds dumbbells. Reps a leg.
    "lift | bodyweight_step_up | Bodyweight Step-Up | squat | step_up | bodyweight | bodyweight | each | weight, reps | quadriceps | calves, glutes, hamstrings | fedb_near | Dumbbell_Step_Ups |  | ",
    # Its entry is a burpee's, whose work it starts with. The dumbbells then go overhead.
    "lift | dumbbell_devil_press | Dumbbell Devil Press | hinge | dumbbell_devil_press | dumbbell | per_hand | both | weight, reps | quadriceps | chest, hamstrings, shoulders | fedb_near | Mountain_Climbers |  | db devil press, devil press",
    # Its entry is a burpee's, whose work it starts with. A row, a clean and a press follow.
    "lift | dumbbell_man_maker | Dumbbell Man Maker | hinge | dumbbell_man_maker | dumbbell | per_hand | both | weight, reps | quadriceps | chest, hamstrings, shoulders | fedb_near | Mountain_Climbers |  | db man maker, man maker",
    # Its entry uses a free bar.
    "lift | smith_deadlift | Smith Deadlift | hinge | deadlift | smith | single | both | weight, reps | lower back | calves, forearms, glutes, hamstrings, lats, middle back, quadriceps, traps | fedb_near | Barbell_Deadlift |  | smith machine deadlift",
    # Its entry adds bands to a bar. Here a band is the load.
    "lift | band_deadlift | Band Deadlift | hinge | deadlift | band | band | both | reps | lower back | forearms, glutes, hamstrings, middle back, quadriceps, traps | fedb_near | Deadlift_with_Bands |  | ",
    "lift | snatch_grip_deadlift | Snatch-Grip Deadlift | hinge | snatch_grip_deadlift | barbell | bar_total | both | weight, reps | hamstrings | forearms, glutes, lower back, quadriceps, traps | fedb | Snatch_Deadlift |  | barbell snatch grip deadlift",
    "lift | barbell_jefferson_deadlift | Barbell Jefferson Deadlift | hinge | barbell_jefferson_deadlift | barbell | bar_total | both | weight, reps | quadriceps | calves, glutes, hamstrings, lower back, traps | fedb | Jefferson_Squats |  | jefferson deadlift, jefferson lift, jefferson squat",
    # Its entry uses a bar. Here a band is the load.
    "lift | band_romanian_deadlift | Band Romanian Deadlift | hinge | romanian_deadlift | band | band | both | reps | hamstrings | calves, glutes, lower back | fedb_near | Romanian_Deadlift |  | band rdl",
    # Its entry uses a straight bar.
    "lift | trap_bar_romanian_deadlift | Trap Bar Romanian Deadlift | hinge | romanian_deadlift | trap_bar | bar_total | both | weight, reps | hamstrings | calves, glutes, lower back | fedb_near | Romanian_Deadlift |  | trap bar rdl",
    # Its entry uses a bar held in both hands. Here one end is on the floor.
    "lift | landmine_romanian_deadlift | Landmine Romanian Deadlift | hinge | romanian_deadlift | landmine | single | both | weight, reps | hamstrings | calves, glutes, lower back | fedb_near | Romanian_Deadlift |  | landmine rdl",
    # Its entry uses a bar.
    "lift | cable_romanian_deadlift | Cable Romanian Deadlift | hinge | romanian_deadlift | cable | single | both | weight, reps | hamstrings | calves, glutes, lower back | fedb_near | Romanian_Deadlift |  | cable rdl",
    "lift | band_good_morning | Band Good Morning | hinge | good_morning | band | band | both | reps | hamstrings | glutes, lower back | fedb | Band_Good_Morning |  | ",
    # Its entry uses a free bar.
    "lift | smith_good_morning | Smith Good Morning | hinge | good_morning | smith | single | both | weight, reps | hamstrings | abdominals, glutes, lower back | fedb_near | Good_Morning |  | smith machine good morning",
    # Its entry carries a bar.
    "lift | bodyweight_hip_thrust | Bodyweight Hip Thrust | hinge | hip_thrust | bodyweight | bodyweight | both | weight, reps | glutes | calves, hamstrings | fedb_near | Barbell_Hip_Thrust |  | ",
    # Its entry lies on the floor. Here the back is on a bench.
    "lift | single_leg_hip_thrust | Single-Leg Hip Thrust | hinge | single_leg_hip_thrust | bodyweight | bodyweight | each | weight, reps | glutes | hamstrings | fedb_near | Single_Leg_Glute_Bridge |  | ",
    # Its entry lies on the floor. Here the back is on a bench.
    "lift | band_hip_thrust | Band Hip Thrust | hinge | hip_thrust | band | band | both | reps | glutes | calves, hamstrings | fedb_near | Hip_Lift_with_Band |  | ",
    "lift | band_glute_bridge | Band Glute Bridge | hinge | glute_bridge | band | band | both | reps | glutes | calves, hamstrings | fedb | Hip_Lift_with_Band |  | ",
    # Its entry has the feet flat. Here the soles are together.
    "lift | frog_pump | Frog Pump | hinge | frog_pump | bodyweight | bodyweight | both | weight, reps | glutes | hamstrings | fedb_near | Butt_Lift_Bridge |  | ",
    "lift | donkey_kick | Donkey Kick | accessory | donkey_kick | bodyweight | bodyweight | each | weight, reps | glutes | hamstrings | fedb | Glute_Kickback |  | bodyweight glute kickback, quadruped hip extension",
    # Its entry uses a machine. Here one knee is lifted to the side, on hands and knees.
    "lift | fire_hydrant | Fire Hydrant | accessory | fire_hydrant | bodyweight | bodyweight | each | weight, reps | abductors | glutes | fedb_near | Thigh_Abductor |  | ",
    # Its entry uses a machine. Here one knee is lifted to the side against a band.
    "lift | band_fire_hydrant | Band Fire Hydrant | accessory | fire_hydrant | band | band | each | reps | abductors | glutes | fedb_near | Thigh_Abductor |  | ",
    # Its entry uses a machine. Here one knee is lifted, lying on the side.
    "lift | clamshell | Clamshell | accessory | clamshell | bodyweight | bodyweight | each | weight, reps | abductors | glutes | fedb_near | Thigh_Abductor |  | clam",
    # Its entry uses a machine. Here one knee is lifted against a band, lying on the side.
    "lift | band_clamshell | Band Clamshell | accessory | clamshell | band | band | each | reps | abductors | glutes | fedb_near | Thigh_Abductor |  | band clam",
    # Its entry uses a machine. The entry named Side Leg Raises is for the inner thigh.
    "lift | side_lying_leg_raise | Side-Lying Leg Raise | accessory | side_lying_leg_raise | bodyweight | bodyweight | each | weight, reps | abductors | glutes | fedb_near | Thigh_Abductor |  | side leg raise, side lying hip abduction",
    "lift | band_pull_through | Band Pull-Through | hinge | cable_pull_through | band | band | both | reps | hamstrings | glutes, lower back | fedb | Band_Good_Morning_Pull_Through |  | ",
    # Its entry stops at the hips. A high pull goes on to the chest.
    "lift | barbell_high_pull | Barbell High Pull | hinge | barbell_high_pull | barbell | bar_total | both | weight, reps | quadriceps | forearms, glutes, hamstrings, lower back, traps | fedb_near | Clean_Pull |  | bb high pull, clean high pull",
    # Its entry uses a bar.
    "lift | sandbag_clean | Sandbag Clean | hinge | sandbag_clean | sandbag | single | both | weight, reps | hamstrings | calves, forearms, glutes, lower back, quadriceps, shoulders, traps | fedb_near | Clean |  | ",
    # Its entry lifts a stone to a platform.
    "lift | sandbag_over_shoulder | Sandbag Over Shoulder | hinge | sandbag_over_shoulder | sandbag | single | both | weight, reps | lower back | abdominals, adductors, biceps, calves, forearms, glutes, hamstrings, middle back, quadriceps, traps | fedb_near | Atlas_Stones |  | ",
    "lift | atlas_stone_lift | Atlas Stone Lift | hinge | atlas_stone_lift | other | single | both | weight, reps | lower back | abdominals, adductors, biceps, calves, forearms, glutes, hamstrings, middle back, quadriceps, traps | fedb | Atlas_Stones |  | atlas stone, atlas stone load, stone lift, stone to shoulder",
    "lift | dumbbell_clean | Dumbbell Clean | hinge | clean | dumbbell | per_hand | both | weight, reps | hamstrings | calves, forearms, glutes, lower back, quadriceps, shoulders, traps | fedb | Dumbbell_Clean |  | db clean, db hang clean, dumbbell hang clean, dumbbell power clean",
    # Its entry is caught in a full squat. Here it is caught high.
    "lift | barbell_hang_power_clean | Barbell Hang Power Clean | hinge | barbell_hang_power_clean | barbell | bar_total | both | weight, reps | quadriceps | calves, forearms, glutes, hamstrings, lower back, shoulders, traps | fedb_near | Hang_Clean |  | hang power clean",
    "lift | barbell_clean_and_press | Barbell Clean and Press | hinge | barbell_clean_and_press | barbell | bar_total | both | weight, reps | shoulders | abdominals, calves, glutes, hamstrings, lower back, middle back, quadriceps, traps, triceps | fedb | Clean_and_Press |  | bb clean and press",
    # Its entry uses a bar.
    "lift | dumbbell_clean_and_press | Dumbbell Clean and Press | hinge | barbell_clean_and_press | dumbbell | per_hand | both | weight, reps | shoulders | abdominals, calves, glutes, hamstrings, lower back, middle back, quadriceps, traps, triceps | fedb_near | Clean_and_Press |  | db clean and press",
    "lift | barbell_hang_snatch | Barbell Hang Snatch | hinge | barbell_hang_snatch | barbell | bar_total | both | weight, reps | hamstrings | abdominals, calves, forearms, glutes, lower back, quadriceps, shoulders, traps | fedb | Hang_Snatch |  | hang snatch",
    "lift | barbell_snatch_pull | Barbell Snatch Pull | hinge | barbell_snatch_pull | barbell | bar_total | both | weight, reps | hamstrings | calves, glutes, lower back, quadriceps, traps | fedb | Snatch_Pull |  | snatch high pull, snatch pull",
    # Its entry uses a bar. Here one dumbbell goes up in one hand. Reps an arm.
    "lift | dumbbell_snatch | Dumbbell Snatch | hinge | dumbbell_snatch | dumbbell | single | each | weight, reps | hamstrings | calves, glutes, lower back, quadriceps, shoulders, traps, triceps | fedb_near | Power_Snatch |  | alternating dumbbell snatch, db snatch, dumbbell power snatch, single arm dumbbell snatch",
    # Its entry ends in a jerk. Here the bell is pressed. Reps an arm.
    "lift | kettlebell_clean_and_press | Kettlebell Clean and Press | hinge | barbell_clean_and_press | kettlebell | single | each | weight, reps | shoulders |  | fedb_near | One-Arm_Kettlebell_Clean_and_Jerk |  | kb clean and press, kettlebell clean and jerk, single arm kettlebell clean and press",
    "lift | seated_barbell_overhead_press | Seated Barbell Overhead Press | push | seated_barbell_overhead_press | barbell | bar_total | both | weight, reps | shoulders | triceps | fedb | Seated_Barbell_Military_Press |  | seated barbell press, seated barbell shoulder press, seated military press, seated ohp",
    "lift | behind_the_neck_barbell_press | Behind-the-Neck Barbell Press | push | behind_the_neck_barbell_press | barbell | bar_total | both | weight, reps | shoulders | triceps | fedb | Standing_Barbell_Press_Behind_Neck |  | behind the neck press, behind the neck shoulder press, btn press",
    "lift | single_arm_dumbbell_overhead_press | Single-Arm Dumbbell Overhead Press | push | overhead_press | dumbbell | single | each | weight, reps | shoulders | triceps | fedb | Dumbbell_One-Arm_Shoulder_Press |  | single arm dumbbell shoulder press",
    "lift | cable_shoulder_press | Cable Shoulder Press | push | overhead_press | cable | single | both | weight, reps | shoulders | triceps | fedb | Cable_Shoulder_Press |  | cable overhead press",
    "lift | band_overhead_press | Band Overhead Press | push | overhead_press | band | band | both | reps | shoulders | triceps | fedb | Shoulder_Press_-_With_Bands |  | band shoulder press",
    "lift | kettlebell_push_press | Kettlebell Push Press | push | push_press | kettlebell | single | each | weight, reps | shoulders | calves, quadriceps, triceps | fedb | One-Arm_Kettlebell_Push_Press |  | kb push press",
    # Its entry holds the bell the usual way up. Here it is upside down. Reps an arm.
    "lift | kettlebell_bottoms_up_press | Kettlebell Bottoms-Up Press | push | kettlebell_bottoms_up_press | kettlebell | single | each | weight, reps | shoulders | triceps | fedb_near | One-Arm_Kettlebell_Military_Press_To_The_Side |  | bottoms up press",
    # Its entry uses a bar.
    "lift | dumbbell_push_press | Dumbbell Push Press | push | push_press | dumbbell | per_hand | both | weight, reps | shoulders | quadriceps, triceps | fedb_near | Push_Press |  | db push press",
    "lift | log_press | Log Press | push | log_press | other | single | both | weight, reps | shoulders | abdominals, chest, glutes, hamstrings, lower back, middle back, quadriceps, traps, triceps | fedb | Log_Lift |  | log clean and press, strongman log press",
    # Its entry uses a thinner bar.
    "lift | barbell_axle_press | Barbell Axle Press | push | barbell_axle_press | barbell | bar_total | both | weight, reps | shoulders | abdominals, calves, glutes, hamstrings, lower back, middle back, quadriceps, traps, triceps | fedb_near | Clean_and_Press |  | axle bar press, axle clean and press, axle press",
    # Its entry has no band. Here a band over the back adds the load.
    "lift | band_push_up | Band Push-Up | push | push_up | band | band | both | reps | chest | shoulders, triceps | fedb_near | Pushups |  | push up against a band",
    "lift | wide_grip_push_up | Wide-Grip Push-Up | push | wide_grip_push_up | bodyweight | bodyweight | both | weight, reps | chest | abdominals, shoulders, triceps | fedb | Push-Up_Wide |  | ",
    # Its entry is on the toes.
    "lift | knee_push_up | Knee Push-Up | push | knee_push_up | bodyweight | bodyweight | both | weight, reps | chest | shoulders, triceps | fedb_near | Pushups |  | kneeling push up",
    # Its entry is on the floor. Here the hands are on a wall.
    "lift | wall_push_up | Wall Push-Up | push | wall_push_up | bodyweight | bodyweight | both | weight, reps | chest | shoulders, triceps | fedb_near | Pushups |  | ",
    # Its entry uses one arm alone. Here the other arm is kept long.
    "lift | archer_push_up | Archer Push-Up | push | archer_push_up | bodyweight | bodyweight | each | weight, reps | chest | shoulders, triceps | fedb_near | Single-Arm_Push-Up |  | ",
    "lift | one_arm_push_up | One-Arm Push-Up | push | one_arm_push_up | bodyweight | bodyweight | each | weight, reps | chest | shoulders, triceps | fedb | Single-Arm_Push-Up |  | one handed push up",
    "lift | plyometric_push_up | Plyometric Push-Up | push | plyometric_push_up | bodyweight | bodyweight | both | weight, reps | chest | shoulders, triceps | fedb | Plyo_Push-up |  | clap push up, plyo push up",
    "lift | suspension_push_up | Suspension Push-Up | push | suspension_push_up | bodyweight | bodyweight | both | weight, reps | chest | shoulders, triceps | fedb | Suspended_Push-Up |  | ring push up, suspension chest press, trx chest press",
    # Its entry is upside down. Here the feet stay on the floor.
    "lift | pike_push_up | Pike Push-Up | push | pike_push_up | bodyweight | bodyweight | both | weight, reps | shoulders | triceps | fedb_near | Handstand_Push-Ups |  | pike press",
    # Its entry is a push-up. Here it is held.
    "lift | handstand_hold | Handstand Hold | push | handstand_hold | bodyweight | bodyweight | both | weight, time | shoulders | triceps | fedb_near | Handstand_Push-Ups |  | handstand, wall handstand",
    "lift | ring_dip | Ring Dip | push | ring_dip | bodyweight | bodyweight | both | weight, reps | triceps | chest, shoulders | fedb | Ring_Dips |  | ",
    # Its entry has no help. Here a band gives some.
    "lift | band_assisted_dip | Band-Assisted Dip | push | dip | band | band | both | reps | triceps | chest, shoulders | fedb_near | Parallel_Bar_Dip |  | band dip, banded dip",
    # Its entry stops at the chin.
    "lift | chest_to_bar_pull_up | Chest-to-Bar Pull-Up | pull | chest_to_bar_pull_up | bodyweight | bodyweight | both | weight, reps | lats | biceps, middle back | fedb_near | Pullups |  | c2b, chest to bar, ctb, ctb pull up",
    "lift | scapular_pull_up | Scapular Pull-Up | pull | scapular_pull_up | bodyweight | bodyweight | both | weight, reps | traps | lats, middle back | fedb | Scapular_Pull-Up |  | scap pull up",
    "lift | ring_muscle_up | Ring Muscle-Up | pull | ring_muscle_up | bodyweight | bodyweight | both | weight, reps | lats | abdominals, biceps, forearms, middle back, shoulders, traps, triceps | fedb | Muscle_Up |  | ",
    "lift | rope_climb | Rope Climb | pull | rope_climb | bodyweight | bodyweight | both | weight, reps | lats | biceps, forearms, middle back, shoulders | fedb | Rope_Climb |  | ",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_lat_pulldown | Band Lat Pulldown | pull | lat_pulldown | band | band | both | reps | lats | biceps, middle back, shoulders | fedb_near | Wide-Grip_Lat_Pulldown |  | band pulldown",
    "lift | behind_the_neck_cable_pulldown | Behind-the-Neck Cable Pulldown | pull | behind_the_neck_cable_pulldown | cable | single | both | weight, reps | lats | biceps, middle back, shoulders | fedb | Wide-Grip_Pulldown_Behind_The_Neck |  | behind the neck lat pulldown, behind the neck pulldown",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_straight_arm_pulldown | Band Straight-Arm Pulldown | pull | straight_arm_pulldown | band | band | both | reps | lats |  | fedb_near | Straight-Arm_Pulldown |  | band lat prayer",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_row | Band Row | pull | seated_cable_row | band | band | both | reps | middle back | biceps, lats, shoulders | fedb_near | Seated_Cable_Rows |  | band seated row, bent over band row, seated band row",
    "lift | dumbbell_renegade_row | Dumbbell Renegade Row | pull | dumbbell_renegade_row | dumbbell | per_hand | each | weight, reps | middle back | abdominals, biceps, chest, lats, triceps | fedb | Alternating_Renegade_Row |  | db renegade row, plank row, renegade row",
    # Its entry uses a close grip.
    "lift | wide_grip_cable_row | Wide-Grip Cable Row | pull | wide_grip_cable_row | cable | single | both | weight, reps | middle back | biceps, lats, shoulders | fedb_near | Seated_Cable_Rows |  | wide grip seated cable row, wide grip seated row",
    # Its entry pulls from in front, not from below.
    "lift | plate_loaded_low_row | Plate-Loaded Low Row | pull | plate_loaded_low_row | plate_loaded | single | both | weight, reps | lats | biceps, middle back | fedb_near | Leverage_Iso_Row |  | low row machine",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_face_pull | Band Face Pull | pull | face_pull | band | band | both | reps | shoulders | middle back | fedb_near | Face_Pull |  | ",
    # Its entry uses a cable. Here the body hangs back from the straps.
    "lift | suspension_face_pull | Suspension Face Pull | pull | suspension_face_pull | bodyweight | bodyweight | both | weight, reps | shoulders | middle back | fedb_near | Face_Pull |  | ring face pull",
    # Its entry uses a straight bar.
    "lift | ez_bar_upright_row | EZ Bar Upright Row | pull | barbell_upright_row | ez_bar | bar_total | both | weight, reps | shoulders | traps | fedb_near | Upright_Barbell_Row |  | ",
    "lift | band_upright_row | Band Upright Row | pull | barbell_upright_row | band | band | both | reps | traps | shoulders | fedb | Upright_Row_-_With_Bands |  | ",
    # Its entry holds the weight at the sides. The weight here is all that is held.
    "lift | dumbbell_overhead_carry | Dumbbell Overhead Carry | carry | dumbbell_overhead_carry | dumbbell | single | both | weight, distance, time | forearms | abdominals, glutes, hamstrings, lower back, quadriceps, traps | fedb_near | Farmers_Walk |  | overhead carry, overhead walk",
    # Its entry uses a frame like it.
    "lift | trap_bar_carry | Trap Bar Carry | carry | trap_bar_carry | trap_bar | bar_total | both | weight, distance, time | forearms | abdominals, calves, glutes, hamstrings, lower back, quadriceps, traps | fedb_near | Rickshaw_Carry |  | trap bar farmers carry",
    # Its entry sets the bag down on a platform at the end.
    "lift | sandbag_carry | Sandbag Carry | carry | sandbag_carry | sandbag | single | both | weight, distance, time | quadriceps | abdominals, biceps, calves, forearms, glutes, hamstrings, lower back, middle back, shoulders, traps | fedb_near | Sandbag_Load |  | bear hug carry, sandbag bear hug carry",
    "lift | yoke_walk | Yoke Walk | carry | yoke_walk | other | single | both | weight, distance, time | quadriceps | abdominals, abductors, adductors, calves, glutes, hamstrings, lower back | fedb | Yoke_Walk |  | super yoke, yoke carry",
    # Its entry lies on the front. Here the body is held up, facing up.
    "lift | reverse_plank | Reverse Plank | core | reverse_plank | bodyweight | bodyweight | both | weight, time | lower back | glutes, hamstrings | fedb_near | Superman |  | ",
    # Its entry is held still. Here one hand leaves the floor at a time.
    "lift | plank_shoulder_tap | Plank Shoulder Tap | core | plank_shoulder_tap | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Plank |  | plank tap, shoulder tap",
    # Its entry stops lower. Here the knees go up to the elbows.
    "lift | knees_to_elbow | Knees-to-Elbow | core | knees_to_elbow | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Hanging_Leg_Raise |  | k2e",
    # Its entry lifts the legs alone. Here the whole body is lifted from the shoulders.
    "lift | dragon_flag | Dragon Flag | core | dragon_flag | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Flat_Bench_Lying_Leg_Raise |  | ",
    # Its entry lifts the legs. Here they are swung from side to side.
    "lift | windshield_wiper | Windshield Wiper | core | windshield_wiper | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Hanging_Leg_Raise |  | hanging windshield wiper, windscreen wiper",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_crunch | Band Crunch | core | crunch | band | band | both | reps | abdominals |  | fedb_near | Cable_Crunch |  | kneeling band crunch",
    # Its entry lies on the floor.
    "lift | ghd_sit_up | GHD Sit-Up | core | ghd_sit_up | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Sit-Up |  | glute ham developer sit up",
    "lift | oblique_crunch | Oblique Crunch | core | oblique_crunch | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Oblique_Crunches |  | side crunch",
    "lift | heel_touch | Heel Touch | core | heel_touch | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb | Alternate_Heel_Touchers |  | alternating heel touch, heel tap, penguin crunch",
    # Its entry bends the knees, with the feet on a ball.
    "lift | suspension_pike | Suspension Pike | core | suspension_pike | bodyweight | bodyweight | both | weight, reps | abdominals |  | fedb_near | Exercise_Ball_Pull-In |  | ",
    "lift | barbell_ab_rollout | Barbell Ab Rollout | core | barbell_ab_rollout | barbell | bar_total | both | weight, reps | abdominals | lower back, shoulders | fedb | Barbell_Ab_Rollout_-_On_Knees |  | barbell rollout",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_pallof_press | Band Pallof Press | core | pallof_press | band | band | each | reps | abdominals | chest, shoulders, triceps | fedb_near | Pallof_Press |  | band anti-rotation press",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_woodchop | Band Woodchop | core | cable_woodchop | band | band | each | reps | abdominals | shoulders | fedb_near | Standing_Cable_Wood_Chop |  | band woodchopper",
    "lift | landmine_rotation | Landmine Rotation | core | landmine_rotation | landmine | single | both | weight, reps | abdominals | glutes, lower back, shoulders | fedb | Landmine_180s |  | landmine 180, landmine rainbow, landmine twist",
    # Its entry uses a dumbbell.
    "lift | cable_side_bend | Cable Side Bend | core | dumbbell_side_bend | cable | single | each | weight, reps | abdominals |  | fedb_near | Dumbbell_Side_Bend |  | ",
    "lift | medicine_ball_chest_pass | Medicine Ball Chest Pass | push | medicine_ball_chest_pass | medicine_ball | single | both | weight, reps | chest | shoulders, triceps | fedb | Medicine_Ball_Chest_Pass |  | med ball chest throw",
    # Its entry hands the ball on. Here it is thrown.
    "lift | medicine_ball_rotational_throw | Medicine Ball Rotational Throw | core | medicine_ball_rotational_throw | medicine_ball | single | each | weight, reps | abdominals | shoulders | fedb_near | Medicine_Ball_Full_Twist |  | ",
    "lift | band_chest_fly | Band Chest Fly | accessory | dumbbell_fly | band | band | both | reps | chest | biceps, shoulders | fedb | Cross_Over_-_With_Bands |  | band crossover, band fly",
    # Its entry uses both arms. Reps an arm.
    "lift | single_arm_cable_crossover | Single-Arm Cable Crossover | accessory | single_arm_cable_crossover | cable | single | each | weight, reps | chest | shoulders | fedb_near | Cable_Crossover |  | single arm cable chest fly, single arm cable fly",
    # Its entry uses dumbbells. Here the body leans into the straps.
    "lift | suspension_fly | Suspension Fly | accessory | suspension_fly | bodyweight | bodyweight | both | weight, reps | chest |  | fedb_near | Dumbbell_Flyes |  | ring fly",
    "lift | barbell_pullover | Barbell Pullover | accessory | barbell_pullover | barbell | bar_total | both | weight, reps | lats | chest, shoulders, triceps | fedb | Bent-Arm_Barbell_Pullover |  | bb pullover",
    # Its entry uses a cable, with the arms kept long as here.
    "lift | machine_pullover | Machine Pullover | pull | machine_pullover | machine | single | both | weight, reps | lats |  | fedb_near | Straight-Arm_Pulldown |  | ",
    # Its entry has no cable.
    "lift | cable_y_raise | Cable Y Raise | accessory | dumbbell_y_raise | cable | single | both | weight, reps | shoulders | biceps | fedb_near | Dumbbell_Raise |  | ",
    # Its entry uses dumbbells. Here the body hangs back from the straps.
    "lift | suspension_y_fly | Suspension Y Fly | accessory | suspension_y_fly | bodyweight | bodyweight | both | weight, reps | shoulders | biceps | fedb_near | Dumbbell_Raise |  | suspension y raise, trx y, trx y raise",
    "lift | band_lateral_raise | Band Lateral Raise | accessory | lateral_raise | band | band | both | reps | shoulders |  | fedb | Lateral_Raise_-_With_Bands |  | ",
    # Its entry goes on to overhead. Here the bar stops at the shoulders.
    "lift | barbell_front_raise | Barbell Front Raise | accessory | dumbbell_front_raise | barbell | bar_total | both | weight, reps | shoulders |  | fedb_near | Standing_Front_Barbell_Raise_Over_Head |  | bb front raise",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_front_raise | Band Front Raise | accessory | dumbbell_front_raise | band | band | both | reps | shoulders |  | fedb_near | Front_Cable_Raise |  | ",
    "lift | band_rear_delt_fly | Band Rear Delt Fly | accessory | dumbbell_rear_delt_fly | band | band | both | reps | shoulders | middle back, triceps | fedb | Back_Flyes_-_With_Bands |  | band rear delt raise, band reverse fly",
    "lift | band_external_rotation | Band External Rotation | accessory | cable_external_rotation | band | band | each | reps | shoulders |  | fedb | External_Rotation_with_Band |  | band shoulder external rotation",
    "lift | band_internal_rotation | Band Internal Rotation | accessory | band_internal_rotation | band | band | each | reps | shoulders |  | fedb | Internal_Rotation_with_Band |  | band shoulder internal rotation",
    "lift | dumbbell_external_rotation | Dumbbell External Rotation | accessory | cable_external_rotation | dumbbell | single | each | weight, reps | shoulders |  | fedb | External_Rotation |  | db external rotation, side lying external rotation",
    "lift | cable_internal_rotation | Cable Internal Rotation | accessory | band_internal_rotation | cable | single | each | weight, reps | shoulders |  | fedb | Cable_Internal_Rotation |  | cable shoulder internal rotation, internal rotation",
    "lift | machine_shrug | Machine Shrug | accessory | barbell_shrug | machine | single | both | weight, reps | traps | forearms | fedb | Leverage_Shrug |  | ",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_shrug | Band Shrug | accessory | barbell_shrug | band | band | both | reps | traps |  | fedb_near | Cable_Shrugs |  | ",
    # Its entry uses dumbbells.
    "lift | kettlebell_curl | Kettlebell Curl | accessory | dumbbell_curl | kettlebell | per_hand | both | weight, reps | biceps | forearms | fedb_near | Dumbbell_Bicep_Curl |  | kb bicep curl, kb curl, kettlebell bicep curl",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_curl | Band Curl | accessory | dumbbell_curl | band | band | both | reps | biceps |  | fedb_near | Standing_Biceps_Cable_Curl |  | band bicep curl",
    "lift | single_arm_cable_curl | Single-Arm Cable Curl | accessory | dumbbell_curl | cable | single | each | weight, reps | biceps |  | fedb | Standing_One-Arm_Cable_Curl |  | ",
    "lift | overhead_cable_curl | Overhead Cable Curl | accessory | overhead_cable_curl | cable | single | both | weight, reps | biceps |  | fedb | High_Cable_Curls |  | high cable curl",
    # Its entry uses dumbbells. Here the body hangs back from the straps.
    "lift | suspension_curl | Suspension Curl | accessory | suspension_curl | bodyweight | bodyweight | both | weight, reps | biceps | forearms | fedb_near | Dumbbell_Bicep_Curl |  | ring curl",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_reverse_curl | Band Reverse Curl | accessory | barbell_reverse_curl | band | band | both | reps | biceps | forearms | fedb_near | Reverse_Cable_Curl |  | ",
    # Its entry may use an EZ bar. A family of its own: a pair of dumbbells is checked against the family's bar lift, and
    # that stays EZ Bar Preacher Curl, the one people log.
    "lift | barbell_preacher_curl | Barbell Preacher Curl | accessory | barbell_preacher_curl | barbell | bar_total | both | weight, reps | biceps |  | fedb_near | Preacher_Curl |  | bb preacher curl, straight bar preacher curl",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_hammer_curl | Band Hammer Curl | accessory | dumbbell_hammer_curl | band | band | both | reps | biceps |  | fedb_near | Cable_Hammer_Curls_-_Rope_Attachment | dumbbell_curl | ",
    # Its entry uses a cable. Here a band is the load.
    "lift | band_triceps_pushdown | Band Triceps Pushdown | accessory | triceps_pushdown | band | band | both | reps | triceps |  | fedb_near | Triceps_Pushdown |  | band pressdown, band pushdown",
    "lift | reverse_grip_cable_pushdown | Reverse-Grip Cable Pushdown | accessory | reverse_grip_cable_pushdown | cable | single | both | weight, reps | triceps |  | fedb | Reverse_Grip_Triceps_Pushdown |  | reverse grip pushdown, reverse grip triceps pushdown, underhand triceps pushdown",
    "lift | single_arm_cable_pushdown | Single-Arm Cable Pushdown | accessory | single_arm_cable_pushdown | cable | single | each | weight, reps | triceps |  | fedb | Cable_One_Arm_Tricep_Extension |  | one arm triceps pushdown, single arm pushdown, single arm triceps pushdown",
    "lift | band_overhead_triceps_extension | Band Overhead Triceps Extension | accessory | overhead_cable_triceps_extension | band | band | both | reps | triceps |  | fedb | Speed_Band_Overhead_Triceps |  | band overhead extension, band triceps extension",
    # Its entry uses dumbbells. Here a band is the load.
    "lift | band_triceps_kickback | Band Triceps Kickback | accessory | dumbbell_triceps_kickback | band | band | both | reps | triceps |  | fedb_near | Tricep_Dumbbell_Kickback |  | ",
    # Its entry uses dumbbells. Reps an arm.
    "lift | cable_triceps_kickback | Cable Triceps Kickback | accessory | dumbbell_triceps_kickback | cable | single | each | weight, reps | triceps |  | fedb_near | Tricep_Dumbbell_Kickback |  | ",
    # Its entry uses a cable. Here the body leans into the straps.
    "lift | suspension_triceps_extension | Suspension Triceps Extension | accessory | suspension_triceps_extension | bodyweight | bodyweight | both | weight, reps | triceps |  | fedb_near | Triceps_Pushdown |  | ring triceps extension",
    "lift | cable_wrist_curl | Cable Wrist Curl | accessory | barbell_wrist_curl | cable | single | both | weight, reps | forearms |  | fedb | Cable_Wrist_Curl |  | ",
    "lift | plate_pinch_hold | Plate Pinch Hold | accessory | plate_pinch_hold | plate | single | both | weight, time | forearms |  | fedb | Plate_Pinch |  | pinch grip hold, plate pinch",
    "lift | plate_neck_curl | Plate Neck Curl | accessory | plate_neck_curl | plate | single | both | weight, reps | neck |  | fedb | Lying_Face_Up_Plate_Neck_Resistance |  | neck curl, neck flexion",
    "lift | plate_neck_extension | Plate Neck Extension | accessory | plate_neck_extension | plate | single | both | weight, reps | neck |  | fedb | Lying_Face_Down_Plate_Neck_Resistance |  | neck extension, neck harness",
    # Its entry uses a machine. Here a band is the load.
    "lift | band_leg_extension | Band Leg Extension | accessory | leg_extension | band | band | each | reps | quadriceps |  | fedb_near | Leg_Extensions |  | band knee extension",
    # Its entry sits at a machine. Here the last part of straightening the knee, against a band.
    "lift | band_terminal_knee_extension | Band Terminal Knee Extension | accessory | band_terminal_knee_extension | band | band | each | reps | quadriceps |  | fedb_near | Leg_Extensions |  | terminal knee extension",
    # Its entry uses a machine. Here a band is the load.
    "lift | band_leg_curl | Band Leg Curl | accessory | leg_curl | band | band | both | reps | hamstrings |  | fedb_near | Lying_Leg_Curls |  | band hamstring curl",
    # Its entry uses a machine. Here a dumbbell is held between the feet.
    "lift | dumbbell_leg_curl | Dumbbell Leg Curl | accessory | leg_curl | dumbbell | single | both | weight, reps | hamstrings |  | fedb_near | Lying_Leg_Curls |  | db hamstring curl, db leg curl, dumbbell hamstring curl",
    # Its entry uses both legs. Reps a leg.
    "lift | machine_single_leg_curl | Machine Single-Leg Curl | accessory | machine_single_leg_curl | machine | single | each | weight, reps | hamstrings |  | fedb_near | Lying_Leg_Curls |  | single leg curl, single leg leg curl, single leg lying leg curl",
    # Its entry has the heels on a ball. Here they are in the straps.
    "lift | suspension_leg_curl | Suspension Leg Curl | accessory | suspension_leg_curl | bodyweight | bodyweight | both | weight, reps | hamstrings | calves, glutes | fedb_near | Ball_Leg_Curl |  | ",
    "lift | stability_ball_leg_curl | Stability Ball Leg Curl | accessory | stability_ball_leg_curl | bodyweight | bodyweight | both | weight, reps | hamstrings | calves, glutes | fedb | Ball_Leg_Curl |  | exercise ball leg curl, hamstring ball curl, swiss ball hamstring curl, swiss ball leg curl",
    "lift | barbell_calf_raise | Barbell Calf Raise | accessory | calf_raise | barbell | bar_total | both | weight, reps | calves |  | fedb | Standing_Barbell_Calf_Raise |  | bb calf raise, standing barbell calf raise",
    "lift | bodyweight_calf_raise | Bodyweight Calf Raise | accessory | calf_raise | bodyweight | bodyweight | both | weight, reps | calves |  | fedb | Calf_Raise_On_A_Dumbbell |  | ",
    # Its entry uses both legs. Reps a leg.
    "lift | single_leg_calf_raise | Single-Leg Calf Raise | accessory | single_leg_calf_raise | bodyweight | bodyweight | each | weight, reps | calves |  | fedb_near | Calf_Raise_On_A_Dumbbell |  | single leg standing calf raise",
    "lift | machine_donkey_calf_raise | Machine Donkey Calf Raise | accessory | machine_donkey_calf_raise | machine | single | both | weight, reps | calves |  | fedb | Donkey_Calf_Raises |  | donkey calf, donkey calf raise",
    # Its entry uses a machine. Here a band is the load.
    "lift | band_hip_abduction | Band Hip Abduction | accessory | machine_hip_abduction | band | band | both | reps | abductors | glutes | fedb_near | Thigh_Abductor |  | band abduction, seated band abduction, seated band hip abduction",
    "lift | band_hip_adduction | Band Hip Adduction | accessory | machine_hip_adduction | band | band | each | reps | adductors |  | fedb | Band_Hip_Adductions |  | band adduction",
    "lift | band_glute_kickback | Band Glute Kickback | accessory | cable_glute_kickback | band | band | each | reps | glutes | hamstrings | fedb | Hip_Extension_with_Bands |  | band donkey kick, band kickback",
    "lift | kettlebell_figure_eight | Kettlebell Figure Eight | core | kettlebell_figure_eight | kettlebell | single | both | weight, reps | abdominals | hamstrings, shoulders | fedb | Kettlebell_Figure_8 |  | figure 8, figure 8s, kettlebell figure 8",
    # Its entry goes between the legs. Here the bell goes round the waist.
    "lift | kettlebell_around_the_world | Kettlebell Around the World | core | kettlebell_around_the_world | kettlebell | single | both | weight, reps | abdominals | hamstrings, shoulders | fedb_near | Kettlebell_Figure_8 |  | ",
    # Compendium: Walking, treadmill, 3.0 to 3.4 mph (4.8 to 5.5 km/h), 0% grade
    "cardio | treadmill_walk | Treadmill Walk | walk | time, distance, speed, pace, incline | 3.8 | 17355 | quadriceps, hamstrings, glutes, calves | treadmill walking, walk on the treadmill",
    # Compendium: Running, 6-6.3 mph (10 min/mile)
    # No motorised-treadmill running row: the plain running row, as live.
    "cardio | treadmill_run | Treadmill Run | run | time, distance, speed, pace, incline | 9.3 | 12050 | quadriceps, hamstrings, glutes, calves | treadmill running, treadmill jog, run on the treadmill",
    # Compendium: Walking, 2.8 to 3.4 mph, level, moderate pace, firm surface
    # Row text from app/exercises.py; that row was not read again here.
    "cardio | outdoor_walk | Outdoor Walk | walk | time, distance, pace | 3.8 | 17190 | quadriceps, hamstrings, glutes, calves | outdoor walking, walk outside",
    # Compendium: Running, 6-6.3 mph (10 min/mile)
    "cardio | outdoor_run | Outdoor Run | run | time, distance, pace | 9.3 | 12050 | quadriceps, hamstrings, glutes, calves | outdoor running, run outside, road run",
    # Compendium: Bicycling, stationary, general
    # A spin bike ridden alone takes this row; a class is Spin Class.
    "cardio | stationary_bike | Stationary Bike | cycle | time, distance, speed, watts, level | 6.8 | 01200 | quadriceps, hamstrings, glutes, calves | upright bike, exercise bike, stationary cycling, indoor bike, gym bike, spin bike",
    # Compendium: Bicycling, general
    "cardio | outdoor_cycling | Outdoor Cycling | cycle | time, distance, speed | 7.0 | 01014 | quadriceps, hamstrings, glutes, calves | road cycling, outdoor bike ride, road bike",
    # Compendium: Rowing, stationary ergometer, general, <100 watts,  moderate effort
    "cardio | rowing_machine | Rowing Machine | row | time, distance, pace, watts | 5.0 | 02071 | quadriceps, hamstrings, glutes, calves, lats, middle back, lower back, biceps, forearms | rower, rowing, row erg, concept2 rower, indoor rowing",
    # Compendium: Elliptical trainer, moderate effort
    "cardio | elliptical | Elliptical | machine | time, distance, level | 5.0 | 02048 | quadriceps, hamstrings, glutes, calves | elliptical trainer, cross trainer",
    # Compendium: Stair treadmill ergometer, general
    "cardio | stair_climber | Stair Climber | machine | time, floors, level | 9.3 | 02065 | quadriceps, hamstrings, glutes, calves | stairmaster, stepmill, stair machine",
    # Compendium: Rope jumping, moderate pace, general, 100 to 120 skips/min
    # Row text from app/exercises.py; that row was not read again here.
    "cardio | jump_rope | Jump Rope | other | time, rounds | 11.8 | 15551 | quadriceps, hamstrings, glutes, calves, shoulders, forearms | skipping, skipping rope, jumping rope",
    # Compendium: Swimming, leisurely, not lap swimming, general
    # Laps take this row too: the slow lap rows (18240, 18292) read 5.8, below it.
    "cardio | swimming | Swimming | swim | time, distance | 6.0 | 18310 | quadriceps, hamstrings, glutes, calves, shoulders, lats, middle back, chest, triceps | leisure swim, pool swim, swimming laps, lap swimming, lap swim",
    # Compendium: Hiking, cross country
    # Row text from app/exercises.py; that row was not read again here.
    "cardio | hiking | Hiking | walk | time, distance | 6.0 | 17080 | quadriceps, hamstrings, glutes, calves | hike",
    # Compendium: Circuit training, moderate effort
    "cardio | circuit_training | Circuit Training | other | time, rounds | 5.0 | 02035 | quadriceps, hamstrings, glutes, calves, shoulders, chest, triceps, biceps, lats, middle back, lower back, abdominals | circuit",
    # Compendium: Badminton, social singles and doubles, general
    # Row text from app/exercises.py; that row was not read again here.
    "cardio | badminton | Badminton | other | time | 5.5 | 15030 | quadriceps, hamstrings, glutes, calves, shoulders, forearms | ",
    # Compendium: Soccer, casual, general
    # Row text from app/exercises.py; that row was not read again here.
    "cardio | football | Football | other | time | 7.0 | 15610 | quadriceps, hamstrings, glutes, calves, adductors | soccer",
    # Compendium: Climbing hills, no load, 6 to 10% grade, moderate-to-brisk pace
    # No treadmill walking row with an uphill grade: the hill-walking row at 6 to 10%. Rows for 1 to 5% (17034, 5.3) and
    #   11 to 20% (17036, 8.8) exist, and 12-3-30 is 12%. Kept as marked, the owner's pick.
    "cardio | incline_treadmill_walk | Incline Treadmill Walk | walk | time, distance, speed, pace, incline | 7.0 | 17035 | quadriceps, hamstrings, glutes, calves | incline walk, incline walking, treadmill incline walk, 12-3-30, uphill treadmill walk",
    # Compendium: Walking, Curved treadmill, 3.0 to 5.0 mph, brisk pace
    # The one curved walking row says brisk. The plain words come here, the lower of the two curved rows. Kept as
    #   marked, the owner's pick.
    "cardio | curved_treadmill_walk | Curved Treadmill Walk | walk | time, distance, speed | 8.3 | 17455 | quadriceps, hamstrings, glutes, calves | curved treadmill, curved treadmill walking, non-motorised treadmill, non-motorized treadmill, assault runner",
    # Compendium: Running curved treadmill, 5.0 to 5.9 mph
    "cardio | curved_treadmill_run | Curved Treadmill Run | run | time, distance, speed | 11.0 | 12410 | quadriceps, hamstrings, glutes, calves | curved treadmill running",
    # Compendium: Bicycling, stationary, general
    # No recumbent row: the stationary bike row.
    "cardio | recumbent_bike | Recumbent Bike | cycle | time, distance, speed, watts, level | 6.8 | 01200 | quadriceps, hamstrings, glutes, calves | recumbent bicycle, recumbent cycling, recumbent",
    # Compendium: Bicycling, stationary, RPM/Spin bike class
    "cardio | spin_class | Spin Class | cycle | time, distance, watts, level | 9.0 | 01270 | quadriceps, hamstrings, glutes, calves | spinning, spin, rpm class, indoor cycling class, cycle class",
    # Compendium: Bicycling, stationary, general
    # No arms-and-legs air bike row (02119 is arms only): the stationary bike row. Not free-exercise-db's Air_Bike,
    #   which is a floor crunch.
    "cardio | air_bike | Air Bike | cycle | time, distance, watts | 6.8 | 01200 | quadriceps, hamstrings, glutes, calves, shoulders, chest, triceps, biceps, middle back | assault bike, echo bike, airdyne, fan bike",
    # Compendium: Ski ergometer, cross country, double poling, slow to moderate speed
    # The double-poling ergometer row, the ski erg's own motion; it reads slow to moderate speed. 02080, Ski machine,
    #   general, reads 6.8.
    "cardio | ski_erg | Ski Erg | machine | time, distance, pace, watts | 10.5 | 02082 | quadriceps, hamstrings, glutes, calves, lats, triceps, shoulders, abdominals, lower back | ski ergometer, ski machine, concept2 skierg, hyrox ski",
    # Compendium: Stair treadmill ergometer, general
    # No climbing-machine row: the stair treadmill row.
    "cardio | vertical_climber | Vertical Climber | machine | time, level | 9.3 | 02065 | quadriceps, hamstrings, glutes, calves, lats, shoulders, biceps, forearms | versaclimber, climbing machine, versa climber machine",
    # Compendium: Calisthenics (e.g., pushups, sit ups, pull-ups, jumping jacks, burpees, battling ropes), vigorous
    #   effort
    # The one row that names battling ropes is vigorous; the moderate row 02022 names no ropes. Kept as marked, the
    #   owner's pick.
    "cardio | battle_ropes | Battle Ropes | other | time, rounds | 7.5 | 02020 | shoulders, biceps, triceps, forearms, abdominals | battling ropes",
    # Compendium: High intensity interval exercise,  moderate effort
    "cardio | hiit | HIIT | other | time, rounds | 7.0 | 02210 | quadriceps, hamstrings, glutes, calves, shoulders, chest, triceps, biceps, lats, middle back, lower back, abdominals | hiit workout, interval training, hiit class, tabata",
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

# A word of a name as it is heard when it is spoken: {the word: what is written down}. exercises.HEARD_AS holds it with the rest.
HEARD_AS = {"ez": "easy"}
