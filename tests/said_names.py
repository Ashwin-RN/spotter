"""Names people say, type and dictate for their lifts, each with the lift it means. Data only: tests/test_said_names.py
reads it. Collected on 2026-12-28 from public pages on band, kettlebell, landmine, strongman, suspension and machine work,
from how export files write names, and from common gym speech. SAID holds {the listed lift: the names, ";" between them}.
A plain word stands under the lift it is taken as when nothing was logged before.
"""

SAID: dict[str, str] = {
    "Bench Press":
        "bench; benchpress; flat bench; BB bench; bench press (barbell); barbell bench presses; flat barbell bench press; "
        "bench pressed",
    "Dumbbell Bench Press":
        "db bench; dumbbell bench; dumbell bench press; bench press (dumbbell); flat dumbbell press; dumb bell bench "
        "press; DB flat bench; dumbbell chest press; dumbbells bench press",
    "Smith Bench Press":
        "smith machine bench press; smith bench; bench press (smith machine); smith machine bench; bench on smith machine",
    "Machine Chest Press":
        "machine chest press; chest press; chest press machine; seated chest press; chest press (machine); selectorized "
        "chest press; technogym chest press; cybex chest press; matrix chest press; life fitness chest press; chest press "
        "sat down machine",
    "Plate-Loaded Chest Press":
        "hammer strength chest press; hammer strength bench press; iso lateral bench press; iso-lateral chest press "
        "(machine); plate loaded chest press; hammer strength bench; ISO lateral chest press",
    "Cable Chest Press": "cable chest press; standing cable press; chest press (cable); cable chest press standing",
    "Band Chest Press":
        "band chest press; resistance band chest press; banded chest press; chest press (band); chest press tube standing",
    "Incline Bench Press": "incline bench; incline barbell press; incline bench press (barbell); BB incline bench",
    "Incline Dumbbell Press":
        "incline dumbbell press; incline DB press; dumbbell incline press; incline bench press (dumbbell); incline "
        "dumbbell bench; incline dumbells press; DB incline bench press; incline dumb bell press",
    "Incline Smith Press":
        "smith machine incline press; incline smith press; incline bench press (smith machine); incline smith machine "
        "press; incline smith machine bench press; smith incline bench; incline smith; incline on the smith",
    "Incline Machine Press":
        "incline chest press; incline machine press; incline chest press (machine); incline press machine; machine "
        "incline chest press",
    "Incline Plate-Loaded Press":
        "hammer strength incline press; hammer strength incline; plate loaded incline press; iso lateral incline press; "
        "hammer strength incline chest press",
    "Decline Bench Press": "decline bench; decline barbell bench; decline bench press (barbell)",
    "Decline Dumbbell Press": "decline dumbbell press; decline bench press (dumbbell)",
    "Decline Smith Press": "smith machine decline bench; decline bench press (smith machine)",
    "Decline Plate-Loaded Press": "hammer strength decline press; hammer strength decline; iso lateral decline",
    "Close-Grip Bench Press":
        "CGBP; close grip bench; close-grip barbell bench; bench press close grip; narrow grip bench",
    "Close-Grip Dumbbell Bench Press": "hex press; squeeze press; close grip dumbbell press",
    "Close-Grip Smith Bench Press": "smith machine close grip bench; close grip smith bench press",
    "Reverse-Grip Barbell Bench Press": "reverse grip bench press; reverse grip bench; underhand bench press",
    "Barbell JM Press": "JM press; J.M. press; jm press",
    "Smith JM Press": "smith machine JM press; smith jm press; JM press smith",
    "Dumbbell Tate Press": "tate press; tate presses",
    "Barbell Floor Press": "floor press; barbell floor press; floor press (barbell)",
    "Dumbbell Floor Press": "dumbbell floor press; db floor press; floor press dumbbells",
    "Kettlebell Floor Press": "kettlebell floor press; KB floor press",
    "Spoto Bench Press": "spoto press; spoto bench",
    "Barbell Board Press": "board press; 2 board press; bench press with boards",
    "Barbell Pin Press": "pin press; pin bench press; dead bench; pin press flat",
    "Barbell Guillotine Press": "guillotine press",
    "Larsen Bench Press": "larsen press; larson press; feet up bench",
    "Plate Svend Press": "svend press; plate squeeze press",
    "Plate Ground-to-Overhead": "plate ground to overhead; ground to overhead with plate",
    "Back Squat":
        "squat; squats; back squats; barbell squat; high bar squat; low bar squats; squat (barbell); BB back squat; "
        "barbell back squat; squatted; low-bar back squat; back squats low bar",
    "Smith Squat":
        "smith machine squat; smith squats; squat (smith machine); squats on the smith machine; smith machine back squat",
    "Smith Front Squat": "smith machine front squat; smith front squats",
    "Dumbbell Squat": "dumbbell squats; squat (dumbbell)",
    "Band Squat":
        "band squat; banded squats; resistance band squat; squat (band); mini band squat; loop band squat; booty band "
        "squats",
    "Front Squat": "front squats; barbell front squat; front squat (barbell); front squad",
    "Barbell Zercher Squat": "zercher squats; zurcher squat; zercher",
    "Safety Bar Squat": "SSB squat; safety bar squats; SSB; safety squat bar; ssb squats",
    "Kettlebell Front Squat":
        "kettlebell front squat; double kettlebell front squat; double KB front squats; double kb front squat",
    "Dumbbell Front Squat": "dumbbell front squat; db front squats",
    "Goblet Squat":
        "goblet squats; goblet squat (kettlebell); dumbbell goblet squat; goblin squat; KB goblet squats; gobble squat; "
        "goblet squad; goblet squat kettle bell",
    "Dumbbell Sumo Squat": "dumbbell sumo squat; plie squat",
    "Box Squat": "box squats; barbell box squat",
    "Barbell Pin Squat": "pin squat; anderson squat",
    "Overhead Squat": "overhead squats; OHS",
    "Leg Press":
        "leg press; leg presses; 45 degree leg press; legpress; sled leg press; plate loaded leg press; leg press 45",
    "Machine Leg Press":
        "seated leg press; horizontal leg press; machine leg press; leg press horizontal (machine); seated leg press "
        "machine",
    "Single-Leg Leg Press":
        "single leg press; one leg press; single leg leg press; one legged leg press; single leg press (machine)",
    "Hack Squat": "hack squat; hack squats; hack squat (machine); hack squat machine; hack; hax squat",
    "Barbell Hack Squat": "barbell hack squat; barbell hack squats",
    "Machine Reverse Hack Squat": "reverse hack squat; reverse hack squats",
    "Pendulum Squat": "pendulum squat; pendulum squat (machine); pendulum",
    "Machine V-Squat": "v squat; v-squat machine; hammer strength v squat; V squats",
    "Belt Squat": "belt squat; belt squats; belt squat (machine)",
    "Landmine Squat": "landmine squat; landmine squats; landmine goblet squat; landmine squat's",
    "Cable Squat": "cable squat; cable squats; cable goblet squat",
    "Bodyweight Squat": "bodyweight squats; air squats; body weight squat; squat (bodyweight); air squat",
    "Suspension Squat": "TRX squat; TRX squats; suspension squat",
    "Jump Squat": "jump squats; squat jumps; jump squat; jumping squats",
    "Pistol Squat": "pistol squats; pistols; single leg squats; pistol squat",
    "Cossack Squat": "cossack squats; cossacks; cossack squat; cosack squat",
    "Shrimp Squat": "shrimp squat",
    "Sissy Squat": "sissy squats; sissy squat (weighted); sissy squat",
    "Reverse Nordic Curl": "reverse nordics; reverse nordic curls; reverse nordic",
    "Wall Sit": "wall sit; wall sits; wall squat hold",
    "Bulgarian Split Squat":
        "bulgarian split squats; BSS; bulgarians; bulgarian split squat (dumbbell); RFESS; rear foot elevated split "
        "squats; bulgarian squats; bulgarian lunges; rear foot elevated split squats db",
    "Smith Bulgarian Split Squat":
        "smith machine bulgarian split squat; smith bulgarians; bulgarian split squat (smith machine)",
    "Barbell Bulgarian Split Squat": "barbell bulgarian split squat; barbell bulgarians; barbell RFESS",
    "Dumbbell Split Squat": "split squats; dumbbell split squat",
    "Barbell Split Squat": "barbell split squat; split squat (barbell)",
    "Smith Split Squat": "smith machine split squat; split squat (smith machine)",
    "Band Split Squat": "banded split squat; band split squats",
    "Walking Lunge": "walking lunges; lunges; lunge; walking lunge; bodyweight walking lunges",
    "Bodyweight Lunge": "bodyweight lunge; bodyweight lunges; lunge (bodyweight)",
    "Bodyweight Reverse Lunge": "bodyweight reverse lunge; bodyweight reverse lunges",
    "Bodyweight Lateral Lunge": "lateral lunges; side lunges; bodyweight lateral lunge",
    "Jumping Lunge": "jumping lunges; jump lunges; lunge jumps; split jumps",
    "Dumbbell Walking Lunge":
        "dumbbell walking lunges; DB walking lunge; walking lunge (dumbbell); walking lunges with dumbbells",
    "Barbell Walking Lunge": "barbell walking lunges",
    "Dumbbell Lunge": "dumbbell lunges; db lunges; lunge (dumbbell); forward lunges dumbbell",
    "Kettlebell Lunge": "kettlebell lunge; KB lunges",
    "Barbell Lunge": "barbell lunges; lunge (barbell)",
    "Smith Lunge": "smith machine lunge; smith machine lunges; lunge (smith machine)",
    "Dumbbell Reverse Lunge": "reverse lunges; dumbbell reverse lunges; step back lunges; reverse lunge (dumbbell)",
    "Dumbbell Lateral Lunge": "dumbbell lateral lunge; dumbbell side lunge",
    "Dumbbell Curtsy Lunge": "curtsy lunge; curtsey lunges; curtsy squat",
    "Barbell Reverse Lunge": "barbell reverse lunges; reverse lunge (barbell)",
    "Smith Reverse Lunge": "smith machine reverse lunge; smith reverse lunges",
    "Step-Up": "step ups; stepups; dumbbell step ups; box step ups; weighted step ups; step ups db",
    "Barbell Step-Up": "barbell step ups; barbell box step up",
    "Bodyweight Step-Up": "bodyweight step ups; step up (bodyweight)",
    "Thruster": "thrusters; barbell thruster; thruster (barbell)",
    "Dumbbell Thruster": "dumbbell thrusters; db thrusters",
    "Dumbbell Devil Press": "devil press; devils press; devil's presses",
    "Dumbbell Man Maker": "man makers; man maker; manmakers",
    "Kettlebell Thruster": "kettlebell thrusters; KB thruster",
    "Deadlift":
        "deadlift; dead lift; dead lifts; DL; conventional deadlift; deadlift (barbell); deads; barbell deadlifts; "
        "deadlifted; conventional dead lifts; conventional deads",
    "Deficit Deadlift": "deficit deadlifts; deficit pulls; deficit deadlift's",
    "Trap Bar Deadlift":
        "trap bar deadlift; hex bar deadlift; trap bar dead lift; deadlift (trap bar); trapbar deadlifts; hexbar "
        "deadlift; deadlift (hex bar); trap bar deads",
    "Smith Deadlift": "smith machine deadlift; deadlift (smith machine)",
    "Dumbbell Deadlift": "dumbbell deadlift; deadlift (dumbbell)",
    "Kettlebell Deadlift": "kettlebell deadlift; KB deadlift; kettlebell deadlifts; kb dead lift",
    "Band Deadlift": "band deadlift; resistance band deadlift; deadlift (band); band dead lift",
    "Sumo Deadlift": "sumo deadlift; sumo; sumo deads; sumo dead lift; sumo deadlift (barbell)",
    "Snatch-Grip Deadlift": "snatch grip deadlift; snatch grip dead lifts; snatch grip dead lift",
    "Barbell Jefferson Deadlift": "jefferson deadlift; jefferson squat; jefferson dead lift",
    "Rack Pull": "rack pulls; rackpull; block pulls",
    "Romanian Deadlift":
        "RDL; RDLs; are DL; romanian deadlifts; barbell RDL; romanian deadlift (barbell); romanian dead lift; R.D.L.; our "
        "DLs; rdl",
    "Dumbbell Romanian Deadlift":
        "dumbbell RDL; db RDLs; romanian deadlift (dumbbell); dumbbell romanian deadlifts; dumbbell stiff legged "
        "deadlift; stiff leg dead lifts db",
    "Smith Romanian Deadlift": "smith machine RDL; smith RDLs; romanian deadlift (smith machine)",
    "Kettlebell Romanian Deadlift": "kettlebell RDL; KB RDL",
    "Band Romanian Deadlift": "band rdl; banded RDLs; resistance band romanian deadlift; rdl's with the tube",
    "Stiff-Leg Deadlift":
        "SLDL; stiff leg deadlift; stiff legged deadlifts; straight leg deadlift; stiff-legged dead lift; straight legged "
        "deadlift",
    "Single-Leg Dumbbell Romanian Deadlift":
        "single leg RDL; single leg romanian deadlift; one legged RDL; single leg deadlifts; SL RDL; single leg dumbbell "
        "RDLs; single leg r d l dumbbell",
    "Trap Bar Romanian Deadlift": "trap bar RDL; hex bar RDL",
    "Landmine Romanian Deadlift": "landmine RDL; landmine romanian deadlift",
    "Cable Romanian Deadlift": "cable RDL; cable romanian deadlift",
    "Good Morning": "good mornings; barbell good morning; goodmornings; good morning (barbell)",
    "Band Good Morning": "band good morning; banded good mornings; good morning with band",
    "Smith Good Morning": "smith machine good morning; smith good mornings",
    "Hip Thrust": "hip thrusts; barbell hip thrust; hip thrust (barbell); hipthrust; hip thruster; hip thrusts barbell",
    "Bodyweight Hip Thrust": "bodyweight hip thrust; body weight hip thrusts",
    "Single-Leg Hip Thrust": "single leg hip thrust; single leg hip thrusts; one leg hip thrust",
    "Smith Hip Thrust": "smith machine hip thrust; hip thrust (smith machine); smith hip thrusts",
    "Plate-Loaded Hip Thrust":
        "hip thrust machine; hip thrust (machine); machine hip thrusts; glute drive; booty builder; glute drive nautilus",
    "Dumbbell Hip Thrust": "dumbbell hip thrust; hip thrust (dumbbell)",
    "Band Hip Thrust": "band hip thrust; banded hip thrusts; hip thrust with band",
    "Glute Bridge": "glute bridge; glute bridges; barbell glute bridge",
    "Band Glute Bridge":
        "banded glute bridge; band glute bridges; resistance band glute bridge; glute bridge with band",
    "Single-Leg Glute Bridge": "single leg glute bridge; one leg glute bridges",
    "Frog Pump": "frog pumps; frog pump",
    "Donkey Kick": "donkey kicks; donkey kick",
    "Fire Hydrant": "fire hydrants; fire hydrant",
    "Band Fire Hydrant": "banded fire hydrants; band fire hydrant; fire hydrants banded",
    "Clamshell": "clamshells; clam shells; clams",
    "Band Clamshell":
        "banded clamshells; band clam shell; clamshells with band; resistance band clamshell; banded clam shells",
    "Side-Lying Leg Raise": "side lying leg raises; side leg raises; side lying hip abduction; lying side leg raise",
    "Kettlebell Swing":
        "kettlebell swings; KB swings; kettle bell swing; kettlebell swing (kettlebell); swings; russian swings; two "
        "handed kettlebell swings; kettle bell swings",
    "Single-Arm Kettlebell Swing": "single arm kettlebell swing; one arm swings; one arm KB swings",
    "Cable Pull-Through":
        "cable pull through; pull throughs; cable pullthrough; rope pull through; cable pull throughs",
    "Band Pull-Through": "band pull through; banded pull throughs; pull throughs band",
    "Back Extension":
        "back extensions; hyperextensions; hyper extension; back extension; 45 degree hyperextension; back extension "
        "(hyperextension); weighted back extension; hypers",
    "Machine Back Extension":
        "back extension machine; back extension (machine); lower back machine; back extention machine",
    "Reverse Hyperextension": "reverse hyper; reverse hypers; reverse hyperextensions",
    "Power Clean": "power cleans; power clean (barbell)",
    "Barbell Clean Pull": "clean pulls; clean pull",
    "Barbell High Pull": "high pull; barbell high pull; clean high pull",
    "Tire Flip": "tire flips; tyre flips; tire flip",
    "Sandbag Clean": "sandbag clean; sandbag cleans",
    "Sandbag Over Shoulder": "sandbag over shoulder; sandbags over shoulder",
    "Atlas Stone Lift": "atlas stones; atlas stone; stone lift; stone to shoulder; atlas stone load",
    "Clean": "clean; squat clean; full cleans",
    "Dumbbell Clean": "dumbbell clean; dumbbell power clean; db hang clean",
    "Hang Clean": "hang cleans; hang clean (barbell); hang squat clean",
    "Barbell Hang Power Clean": "hang power clean; hang power cleans",
    "Clean and Jerk": "clean and jerk; clean & jerk; C&J; clean and jerks",
    "Barbell Clean and Press": "clean and press; clean & press; barbell clean and press",
    "Dumbbell Clean and Press": "dumbbell clean and press; db clean & press",
    "Snatch": "snatch; squat snatch; snatches; snatch (barbell)",
    "Power Snatch": "power snatch; power snatches",
    "Barbell Hang Snatch": "hang snatch; hang snatches",
    "Barbell Snatch Pull": "snatch pull; snatch pulls",
    "Dumbbell Snatch": "dumbbell snatch; single arm dumbbell snatch; db snatches; alternating dumbbell snatch",
    "Kettlebell Clean": "kettlebell clean; KB cleans",
    "Kettlebell Snatch": "kettlebell snatch; KB snatches; kettlebell snatches",
    "Kettlebell Clean and Press":
        "kettlebell clean and press; KB clean & press; kettlebell clean and presses; kb clean and press",
    "Kettlebell Sumo High Pull": "kettlebell high pull; sumo deadlift high pull; KB high pulls; SDHP",
    "Overhead Press":
        "OHP; overhead press; military press; strict press; standing overhead press; overhead press (barbell); standing "
        "military press; over head press; military press standing",
    "Seated Barbell Overhead Press":
        "seated barbell press; seated military press; seated overhead press (barbell); seated barbell shoulder press; "
        "seated OHP",
    "Behind-the-Neck Barbell Press":
        "behind the neck press; behind neck press; BTN press; behind the neck shoulder press; behind the neck press "
        "barbell",
    "Barbell Z Press": "z press; zpress; zed press",
    "Dumbbell Cuban Press": "cuban press; cuban rotation press",
    "Dumbbell Shoulder Press":
        "dumbbell shoulder press; db shoulder press; shoulder press; seated dumbbell shoulder press; seated db press; "
        "overhead press (dumbbell); shoulder press (dumbbell); dumbbell military press; dumbbell OHP; standing dumbbell "
        "shoulder press; dumbbell seated shoulder press; seated db ohp",
    "Single-Arm Dumbbell Overhead Press":
        "single arm dumbbell shoulder press; one arm dumbbell press overhead; single arm db overhead press",
    "Smith Shoulder Press":
        "smith machine shoulder press; smith overhead press; shoulder press (smith machine); overhead press (smith "
        "machine); seated smith machine shoulder press; smith shoulder press seated",
    "Machine Shoulder Press":
        "machine shoulder press; shoulder press machine; seated shoulder press (machine); shoulder press (machine); "
        "machine overhead press; technogym shoulder press",
    "Cable Shoulder Press": "cable shoulder press; cable overhead press",
    "Plate-Loaded Shoulder Press":
        "hammer strength shoulder press; plate loaded shoulder press; iso lateral shoulder press; shoulder press (machine "
        "plates)",
    "Kettlebell Overhead Press": "kettlebell press; KB press; kettlebell overhead press; kettlebell shoulder presses",
    "Band Overhead Press":
        "band overhead press; resistance band shoulder press; banded shoulder press; band OHP; OHP band",
    "Kettlebell Push Press": "kettlebell push press; KB push press",
    "Kettlebell Bottoms-Up Press": "bottoms up press; bottoms up kettlebell press; bottom up KB press",
    "Dumbbell Arnold Press":
        "arnold press; arnolds; arnold press (dumbbell); seated arnold press; Arnold's press; arnie press",
    "Push Press": "push press; barbell push press; push presses",
    "Dumbbell Push Press": "dumbbell push press; db push press",
    "Push Jerk": "push jerk; power jerk",
    "Split Jerk": "split jerk",
    "Log Press": "log press; log clean and press; strongman log press",
    "Barbell Axle Press": "axle press; axle bar press; axle clean and press",
    "Landmine Press":
        "landmine press; landmine presses; land mine press; single arm landmine press; half kneeling landmine press",
    "Push-Up":
        "push ups; pushups; press ups; pushup; push up; press-ups; weighted push ups; push up (bodyweight); pressups; "
        "push up (weighted); standard push ups",
    "Band Push-Up": "banded push ups; band push-up; resistance band push up; push up with band",
    "Incline Push-Up": "incline push ups; incline pushups; elevated push ups; incline press ups",
    "Decline Push-Up": "decline push ups; decline pushups; feet elevated push ups",
    "Close-Grip Push-Up":
        "diamond push ups; close grip push ups; diamond pushup; tricep push ups; narrow push ups; diamond press up's",
    "Wide-Grip Push-Up": "wide push ups; wide grip push up; wide pushups",
    "Knee Push-Up": "knee push ups; kneeling push up; push ups on knees; push ups on my knees",
    "Wall Push-Up": "wall push ups; wall pushup; wall press ups",
    "Archer Push-Up": "archer push ups; archer pushup",
    "One-Arm Push-Up": "one arm push up; single arm push ups; one handed push ups",
    "Plyometric Push-Up": "clap push ups; plyo push up; clapping pushups",
    "Suspension Push-Up": "TRX push up; TRX push ups; ring push ups; suspension push up; TRX chest press",
    "Deficit Push-Up": "deficit push ups; deep push ups",
    "Handstand Push-Up": "handstand push ups; HSPU; handstand pushups; wall handstand push ups",
    "Pike Push-Up": "pike push ups; pike pushup; pike press; pike pushups",
    "Handstand Hold": "handstand hold; handstand; wall handstand; handstand holds",
    "Dip":
        "dips; dip; tricep dips; chest dips; parallel bar dips; weighted dips; bodyweight dips; chest dip (weighted); "
        "triceps dip",
    "Ring Dip": "ring dips; ring dip; dips on rings",
    "Assisted Dip": "assisted dips; triceps dip (assisted); assisted dip machine; machine assisted dips",
    "Band-Assisted Dip": "banded dips; band assisted dips",
    "Bench Dip": "bench dips; chair dips; bench dip",
    "Machine Dip": "dip machine; seated dip machine; tricep dip machine; seated dips machine; machine dips",
    "Pull-Up":
        "pull ups; pullups; pull-ups; pullup; weighted pull ups; wide grip pull ups; pull up (weighted); body weight pull "
        "ups; strict pull ups; bodyweight pull-up; pool ups; pulls ups",
    "Assisted Pull-Up":
        "assisted pull ups; assisted pull up machine; pull up (assisted); assisted pullups; gravitron; assisted chin ups; "
        "assisted chins machine",
    "Band-Assisted Pull-Up":
        "banded pull ups; band assisted pullups; assisted pull up with band; pull up (band); band assisted pullup",
    "Chin-Up": "chin ups; chinups; chin-ups; weighted chin ups; chin up (weighted); chins; underhand pull ups",
    "Neutral-Grip Pull-Up": "neutral grip pull ups; hammer grip pullups; neutral pull ups",
    "Chest-to-Bar Pull-Up": "chest to bar; chest to bar pull ups; C2B; CTB pull ups",
    "Scapular Pull-Up": "scap pull ups; scapular pull ups; scapula pull up",
    "Muscle-Up": "muscle ups; muscle up; muscleups; bar muscle ups",
    "Ring Muscle-Up": "ring muscle ups; ring muscle up",
    "Rope Climb": "rope climb; rope climbs; climb the rope",
    "Dead Hang": "dead hang; dead hangs; hanging from bar; bar hangs; deadhang",
    "Lat Pulldown":
        "lat pulldown; lat pull down; lat pull downs; lap pull down; pulldowns; lat pulldown (cable); wide grip lat "
        "pulldown; lats pulldown; lat pull-down; latpulldown; wide grip pull downs; lat pulldown machine; lap pulldowns; "
        "lats pull down; front lat pulldown; lat pull downs wide",
    "Plate-Loaded Lat Pulldown":
        "hammer strength pulldown; hammer strength lat pulldown; plate loaded lat pulldown; iso lateral lat pulldown; iso "
        "lateral pull down",
    "Band Lat Pulldown": "band lat pulldown; banded lat pull downs; resistance band pulldown",
    "Close-Grip Lat Pulldown":
        "close grip lat pulldown; v bar pulldown; neutral grip lat pull down; narrow lat pulldown; close grip pull downs; "
        "lat pulldown close grip; neutral grip pull down",
    "Reverse-Grip Lat Pulldown": "reverse grip lat pulldown; underhand lat pulldown; supinated lat pulldown",
    "Behind-the-Neck Cable Pulldown": "behind the neck pulldown; behind the neck lat pulldown",
    "Single-Arm Lat Pulldown":
        "single arm lat pulldown; one arm lat pull down; single arm cable pulldown; unilateral lat pulldown",
    "Straight-Arm Pulldown":
        "straight arm pulldown; straight arm pull downs; lat prayers; straight arm lat pulldown (cable); cable pullover; "
        "stiff arm pulldown; lat pushdown",
    "Band Straight-Arm Pulldown": "band straight arm pulldown; banded straight arm pull downs",
    "Barbell Row":
        "barbell row; bent over row; bent-over rows; BB row; pendlay row; bent over row (barbell); barbell rows; bent "
        "over barbell row; pendley rows; pendley row",
    "Bent-Over Dumbbell Row": "bent over dumbbell row; bent over row (dumbbell); double dumbbell row; two arm db row",
    "Smith Row": "smith machine row; bent over row (smith machine); smith machine bent over rows; smyth machine rows",
    "Band Row":
        "band row; banded rows; resistance band row; seated band row; band bent over row; bent over row (band); bent over "
        "band roes",
    "Reverse-Grip Barbell Row": "reverse grip barbell row; yates row; underhand barbell rows; bent over rows underhand",
    "Dumbbell Row":
        "dumbbell row; db row; one arm dumbbell row; single arm row; bent over one arm row (dumbbell); single arm db row; "
        "one-arm rows; dumbbell rows; kroc rows; one arm dumbbell roe",
    "Dumbbell Renegade Row": "renegade row; renegade rows; plank row",
    "Kettlebell Row": "kettlebell row; KB rows; bent over kettlebell row",
    "Kettlebell Gorilla Row": "gorilla rows",
    "Single-Arm Cable Row": "single arm cable row; one arm cable rows; single arm seated cable row",
    "Seated Cable Row":
        "seated cable row; cable row; seated rows; seated cable rows; seated row (cable); low row; cable seated row; "
        "seated pulley row; close grip seated row; v-bar cable row",
    "Wide-Grip Cable Row": "wide grip cable row; wide grip seated row; wide grip seated cable row; wide cable row",
    "Chest-Supported Dumbbell Row":
        "chest supported dumbbell row; incline dumbbell row; chest supported db rows; incline bench dumbbell row; prone "
        "dumbbell row; chest supported db row",
    "Machine Row":
        "machine row; seated row machine; seated row (machine); chest supported row; machine rows; chest supported rows; "
        "chest supported machine row; selectorized row",
    "Plate-Loaded Row":
        "hammer strength row; iso lateral row; iso-lateral row (machine); plate loaded row; hammer strength seated row; "
        "DY row; dy row",
    "Plate-Loaded High Row": "hammer strength high row; iso lateral high row; high row machine; hs high row",
    "Plate-Loaded Low Row": "hammer strength low row; iso lateral low row; low row machine; iso-lateral low row",
    "T-Bar Row": "t bar row; t-bar rows; tbar row; tee bar row; T bar rows; landmine row; t bar; t bar row landmine",
    "Chest-Supported T-Bar Row":
        "chest supported t bar row; t bar row machine; lying t-bar row; chest supported t-bar rows",
    "Landmine Meadows Row": "meadows row; meadow rows; meadows rows",
    "Barbell Seal Row": "seal row; seal rows",
    "Inverted Row": "inverted rows; body weight rows; australian pull ups; inverted row; bodyweight rows",
    "Suspension Row": "TRX row; TRX rows; ring rows; suspension row; trx rows",
    "Face Pull": "face pulls; facepulls; cable face pull; face pull (cable); rope face pulls; phase pulls; face poles",
    "Band Face Pull": "band face pulls; banded face pull; resistance band face pull; face pull (band); face pulls tube",
    "Suspension Face Pull": "TRX face pull",
    "Barbell Upright Row": "upright row; upright rows; barbell upright row; up right row; up right rows barbell",
    "Dumbbell Upright Row": "dumbbell upright row; db upright rows",
    "EZ Bar Upright Row": "ez bar upright row; easy bar upright rows; upright row ez",
    "Cable Upright Row": "cable upright row; upright row (cable)",
    "Band Upright Row": "band upright row; resistance band upright rows",
    "Smith Upright Row": "smith machine upright row; upright row (smith machine)",
    "Farmer's Carry":
        "farmers carry; farmer carries; farmer's walk; farmers walks; farmer walk; dumbbell farmers walk; kettlebell "
        "farmers carry; farmer's carries; farmers carry dumbbells",
    "Suitcase Carry": "suitcase carry; suitcase carries; single arm farmers carry; suit case carry",
    "Dumbbell Overhead Carry": "overhead carry; overhead carries; overhead walk",
    "Trap Bar Carry": "trap bar carry; trap bar farmers carry; hex bar carry; trap bar farmers walk",
    "Sandbag Carry": "sandbag carry; sand bag carries; sandbag bear hug carry; bear hug carry",
    "Yoke Walk": "yoke walk; yoke carry; super yoke; yoke walks",
    "Sled Push": "sled push; prowler push; sled pushes; sled; prowler",
    "Sled Pull": "sled pull; sled pulls; rope sled pulls",
    "Sled Drag": "sled drag; backwards sled drag; sled drags; reverse sled drag; backward sled drags",
    "Plank": "plank; planks; front plank; forearm planks; plank hold; elbow planks",
    "Side Plank": "side planks; side plank hold; side plank",
    "Reverse Plank": "reverse plank; reverse planks",
    "Plank Shoulder Tap": "shoulder taps; plank shoulder taps; plank taps",
    "Copenhagen Plank": "copenhagen planks; copenhagens; copenhagen plank",
    "Hollow Hold": "hollow holds; hollow body holds; hollow hold; hollow body hold",
    "L-Sit": "L sit; l-sits; L sit hold; ell sit",
    "Dead Bug": "dead bugs; deadbugs; dead bug",
    "Bird Dog": "bird dogs; bird dog; birddogs",
    "Superman": "supermans; superman; supermen; superman holds",
    "Hanging Knee Raise": "hanging knee raises; hanging knee raise; hanging knee ups; hanging knee tucks",
    "Hanging Leg Raise": "hanging leg raises; hanging leg raise; hanging straight leg raises",
    "Toes-to-Bar": "toes to bar; T2B; toe to bar; toes-to-bars; TTB",
    "Knees-to-Elbow": "knees to elbows; K2E; knees to elbow",
    "Captain's Chair Knee Raise":
        "captains chair; knee raise parallel bars; captain's chair leg raises; roman chair leg raise; captains chair knee "
        "raise",
    "Lying Leg Raise": "leg raises; lying leg raises; leg raise; floor leg raises; laying leg raise",
    "Dragon Flag": "dragon flags; dragon flag",
    "Windshield Wiper": "windshield wipers; hanging windshield wipers; windscreen wipers",
    "Crunch": "crunches; crunch; ab crunches; abdominal crunches; crunch (weighted); crunch's",
    "Cable Crunch":
        "cable crunches; kneeling cable crunch; rope crunches; cable crunch (cable); kneeling rope crunch; cable crunch",
    "Band Crunch": "banded crunches kneeling",
    "Machine Crunch": "ab crunch machine; crunch (machine); machine crunches; ab machine; abdominal machine",
    "Decline Crunch": "decline crunches; decline crunch (weighted)",
    "Sit-Up": "sit ups; situps; sit-ups; weighted sit ups; sit up (weighted)",
    "GHD Sit-Up": "GHD sit ups; GHD situp; glute ham developer sit up; ghd sit ups",
    "Decline Sit-Up": "decline sit ups; decline situps; decline bench sit ups",
    "Reverse Crunch": "reverse crunches",
    "Bicycle Crunch": "bicycle crunches; bicycles; bicycle crunch",
    "Oblique Crunch": "oblique crunches; side crunches; side crunch",
    "Heel Touch": "heel touches; heel taps; alternating heel touches; penguin crunches",
    "McGill Curl-Up": "mcgill curl up; mcgill curl ups; mcgill situp",
    "Mountain Climber": "mountain climbers; mountain climber",
    "Flutter Kick": "flutter kicks; scissor kicks; flutter kick",
    "V-Up": "v ups; v-ups; vups; jackknife sit ups; jack knives",
    "Suspension Pike": "TRX pike; TRX pikes; suspension pike; t r x pikes",
    "Russian Twist": "russian twists; russian twist (weighted); weighted russian twists",
    "Ab Wheel Rollout":
        "ab wheel; ab rollouts; ab roller; ab wheel roll outs; abs wheel; ab wheel rollouts; kneeling ab wheel",
    "Barbell Ab Rollout": "barbell rollout; barbell ab rollouts",
    "Pallof Press":
        "pallof press; paloff press; pall of press; cable pallof press; anti rotation press; pallof presses; pallof press "
        "at the cable",
    "Band Pallof Press":
        "band pallof press; banded paloff press; pallof press with band; resistance band anti-rotation press; pallof "
        "press tube",
    "Cable Woodchop":
        "wood chops; cable wood chop; cable woodchoppers; woodchops; high to low woodchop; wood choppers; wood chop cable",
    "Band Woodchop": "band wood chop; banded woodchops; resistance band woodchopper",
    "Landmine Rotation":
        "landmine rotation; landmine twist; landmine 180s; landmine rotations; landmine rainbows; land mine rotations",
    "Dumbbell Side Bend": "side bends; dumbbell side bend; oblique side bends",
    "Cable Side Bend": "cable side bend; cable side bends",
    "Machine Torso Rotation": "torso rotation; rotary torso; torso rotation (machine); oblique machine",
    "Medicine Ball Slam": "med ball slams; ball slams; slam balls; medicine ball slam; medball slams",
    "Medicine Ball Chest Pass": "medicine ball chest pass; med ball chest throw; med ball chest pass",
    "Medicine Ball Rotational Throw":
        "med ball rotational throw; medicine ball rotational throws; rotational med ball throw",
    "Dumbbell Fly":
        "dumbbell flys; dumbbell flyes; chest fly (dumbbell); db flies; chest flys; flys; flat dumbbell flyes",
    "Pec Deck":
        "pec deck; pec dec; peck deck; machine flys; chest fly machine; chest fly (machine); pec fly; pec flys; butterfly "
        "(pec deck); butterfly machine; pectoral fly machine; peck fly",
    "Cable Crossover":
        "cable crossover; cable crossovers; cable flys; cable flyes; cable cross over; chest fly (cable); high cable fly; "
        "standing cable flys; cable crosses; cable chest flies",
    "Band Chest Fly": "band chest fly; resistance band flys; banded chest flyes; chest fly (band); band flys",
    "Incline Dumbbell Fly":
        "incline dumbbell flys; incline flyes; incline chest fly; incline db flyes; dumbbell flyes incline",
    "Incline Cable Fly": "incline cable fly; incline cable flyes",
    "Low Cable Crossover": "low to high cable fly; low cable crossover; low cable flys; low to high flys cable",
    "Single-Arm Cable Crossover": "single arm cable fly; one arm cable crossover; single arm cable chest fly",
    "Suspension Fly": "TRX fly; TRX chest fly; ring fly; suspension fly",
    "Dumbbell Pullover": "dumbbell pullover; pullovers; db pull over; pullover (dumbbell); pullovers with a dumbell",
    "Barbell Pullover": "barbell pullover; barbell pull over; pullover (barbell)",
    "Machine Pullover":
        "pullover machine; machine pullover; nautilus pullover; pullover (machine); pull over machine; nautilus pull over",
    "Lateral Raise":
        "lateral raises; lat raises; side raises; side laterals; lateral raise (dumbbell); db lateral raises; dumbbell "
        "side raise; side lateral raises; dumbbell lat raise",
    "Dumbbell Y Raise": "y raises; incline y raise; dumbbell y raise; Y raise incline",
    "Cable Y Raise": "cable y raise; cable y raises",
    "Suspension Y Fly": "TRX Y fly; TRX y raise",
    "Cable Lateral Raise":
        "cable lateral raises; cable side raises; lateral raise (cable); single arm cable lateral raise; cable lat raise; "
        "behind the back cable lateral raise; cable side laterals; lat raise behind the back cable",
    "Machine Lateral Raise":
        "machine lateral raise; lateral raise machine; lateral raise (machine); machine lateral raises; side raise "
        "machine; lat raise machine",
    "Band Lateral Raise":
        "band lateral raise; banded side raises; resistance band lateral raises; lateral raise (band); lateral raises "
        "tube",
    "Dumbbell Front Raise": "front raises; dumbbell front raise; front raise (dumbbell); front delt raise",
    "Barbell Front Raise": "barbell front raise; front raise (barbell)",
    "Cable Front Raise": "cable front raise; front raise (cable)",
    "Plate Front Raise": "plate front raise; plate raises; front plate raises",
    "Band Front Raise": "band front raise; resistance band front raises; front rays banded",
    "Dumbbell Rear Delt Fly":
        "rear delt fly; rear delt flys; reverse flyes; bent over reverse fly; bent over rear delt raise; reverse fly "
        "(dumbbell); bent over lateral raise; rear delts fly; bent over dumbbell reverse fly; db rear delt flys bent over",
    "Reverse Pec Deck":
        "reverse pec deck; rear delt machine; rear delt fly machine; reverse fly (machine); rear delt reverse fly "
        "(machine); reverse peck deck; machine rear delt fly; rear delt pec deck; machine reverse flyes; peck deck "
        "reverse",
    "Cable Rear Delt Fly":
        "cable rear delt fly; cable reverse flys; reverse fly (cable); rear delt cable fly; cable rear delt flyes",
    "Band Rear Delt Fly":
        "band reverse fly; banded rear delt fly; resistance band reverse flys; reverse flies with the loop",
    "Band Pull-Apart": "band pull aparts; pull aparts; resistance band pull apart; banded pull-aparts; pull apart",
    "Cable External Rotation": "cable external rotation; external rotations",
    "Band External Rotation":
        "band external rotation; banded external rotations; resistance band external rotation; external rotations band",
    "Band Internal Rotation": "band internal rotation; banded internal rotations",
    "Dumbbell External Rotation": "dumbbell external rotation; side lying external rotation",
    "Cable Internal Rotation": "cable internal rotation; internal rotations",
    "Barbell Shrug": "shrugs; barbell shrugs; shrug (barbell)",
    "Dumbbell Shrug": "dumbbell shrugs; db shrug; shrug (dumbbell); shrugs db",
    "Trap Bar Shrug": "trap bar shrugs; hex bar shrugs; hex bar shrug",
    "Smith Shrug": "smith machine shrugs; shrug (smith machine)",
    "Machine Shrug": "shrug machine; machine shrugs; shrug (machine)",
    "Cable Shrug": "cable shrugs",
    "Dumbbell Curl":
        "bicep curls; biceps curl; curls; dumbbell curls; db curls; bicep curl (dumbbell); bicep girls; dumbbell bicep "
        "curls; alternating dumbbell curl; seated dumbbell curls; alternating db curls; standing bicep curl; bi curls",
    "Barbell Curl":
        "barbell curls; BB curl; bicep curl (barbell); straight bar curls; barbell biceps curls; standing barbell curl",
    "EZ Bar Curl":
        "ez bar curl; easy bar curls; e-z bar curl; ez curls; ez bar bicep curl; bicep curl (ez bar); EZ-bar biceps "
        "curls; e z bar curl",
    "Kettlebell Curl": "kettlebell curl; KB curls",
    "Cable Curl":
        "cable curls; cable bicep curl; bicep curl (cable); cable biceps curls; standing cable curl; straight bar cable "
        "curl",
    "Band Curl":
        "band curls; banded bicep curls; resistance band curl; resistance band biceps curl; bicep curl (band); curls with "
        "resistance tube",
    "Single-Arm Cable Curl": "single arm cable curl; one arm cable curls; single arm cable bicep curl",
    "Overhead Cable Curl": "overhead cable curl; high cable curls; overhead cable curls",
    "Suspension Curl": "TRX bicep curl; TRX curls; suspension curl; ring curls",
    "Barbell Reverse Curl": "reverse curls; reverse barbell curl; reverse curl (barbell)",
    "EZ Bar Reverse Curl": "easy bar reverse curl; reverse ez bar curls; reverse ez bar curl",
    "Dumbbell Reverse Curl": "dumbbell reverse curl; db reverse curls; reverse dumbbell curls",
    "Cable Reverse Curl": "cable reverse curl; reverse cable curls",
    "Band Reverse Curl": "reverse curls band",
    "Dumbbell Zottman Curl": "zottman curls; zotman curl; zottman curl",
    "EZ Bar Spider Curl": "spider curls; ez bar spider curl",
    "Dumbbell Spider Curl": "dumbbell spider curl; spider curls with dumbbells; spider curls dumbbell",
    "Bayesian Cable Curl": "bayesian curls; bayesian cable curl; basian curl; behind back cable curl",
    "Barbell Drag Curl": "drag curls; barbell drag curl; drag curl",
    "Machine Curl":
        "machine bicep curl; bicep curl machine; bicep curl (machine); biceps curl machine; machine curls; arm curl "
        "machine; bicep curl machine cybex",
    "EZ Bar Preacher Curl":
        "preacher curls; ez bar preacher curl; easy bar preacher curl; preacher bench curl; preacher girls",
    "Barbell Preacher Curl": "barbell preacher curl; preacher curl (barbell); straight bar preacher curl",
    "Dumbbell Preacher Curl":
        "dumbbell preacher curl; preacher curl (dumbbell); single arm preacher curl; one arm preacher curls",
    "Machine Preacher Curl": "machine preacher curl; preacher curl machine; preacher curl (machine); preacher machine",
    "Cable Preacher Curl": "cable preacher curl",
    "Dumbbell Hammer Curl":
        "hammer curls; hammer curl (dumbbell); hammers; dumbbell hammer curls; cross body hammer curls; hammer girls; "
        "standing hammer curls; seated hammer curl; alternating dumbbell hammer curls",
    "Cable Hammer Curl":
        "rope hammer curls; cable hammer curl; hammer curl (cable); rope curls; cable rope hammer curl",
    "Band Hammer Curl": "band hammer curls; resistance band hammer curl; hammer curl banded",
    "Incline Dumbbell Curl":
        "incline curls; incline dumbbell curls; seated incline curl (dumbbell); incline bench curls; incline bicep curl; "
        "incline dumbbell bicep curl",
    "Dumbbell Concentration Curl":
        "concentration curls; seated concentration curl; dumbbell concentration curl; concentration curl's",
    "Triceps Pushdown":
        "tricep pushdown; triceps pushdown; push downs; tricep push downs; triceps pushdown (cable); tricep pressdown; "
        "cable tricep pushdown; cable push down; v bar pushdowns; tricep pushdown bar; try cep pushdown; straight bar "
        "tricep pushdown; v bar pressdown",
    "Band Triceps Pushdown":
        "band pushdown; banded tricep pushdowns; resistance band triceps pushdown; band tricep push downs; band "
        "pressdowns",
    "Rope Pushdown":
        "rope pushdown; tricep rope pushdown; triceps rope push downs; rope push down; triceps rope pushdown; cable rope "
        "pushdown; push downs rope",
    "Reverse-Grip Cable Pushdown": "reverse grip pushdown; reverse grip tricep pushdown; underhand tricep pushdown",
    "Single-Arm Cable Pushdown":
        "single arm tricep pushdown; one arm tricep pushdown; one arm cable pushdown; single arm triceps pushdown (cable)",
    "Overhead Cable Triceps Extension":
        "overhead tricep extension; overhead cable tricep extension; overhead rope extension; tricep extension; overhead "
        "triceps extension (cable); cable overhead tricep extensions; overhead rope tricep extension; rope overhead "
        "extension; triceps extensions; overhead rope extensions",
    "Band Overhead Triceps Extension":
        "band overhead tricep extension; resistance band overhead triceps extension; banded overhead extensions; overhead "
        "tri extension tube",
    "Overhead Dumbbell Triceps Extension":
        "dumbbell overhead tricep extension; overhead dumbbell tricep extension; dumbbell french press; db overhead "
        "extension",
    "Overhead EZ Bar Triceps Extension": "french press; ez bar overhead tricep extension; easy bar french press",
    "EZ Bar Skull Crusher":
        "skull crushers; skullcrushers; skull crusher's; ez bar skull crusher; skullcrusher (barbell); lying tricep "
        "extension; lying triceps extensions; scull crushers; nose breakers; skulls",
    "Dumbbell Skull Crusher":
        "dumbbell skull crusher; db skullcrushers; skullcrusher (dumbbell); lying dumbbell tricep extension",
    "Dumbbell Triceps Kickback":
        "tricep kickbacks; triceps kickback; db kickbacks; triceps kickback (dumbbell); dumbbell tricep kick back; kick "
        "backs tricep dumbbell",
    "Band Triceps Kickback": "band tricep kickback; resistance band triceps kickbacks",
    "Cable Triceps Kickback": "cable tricep kickback; cable triceps kickbacks; triceps kickback (cable)",
    "Machine Triceps Extension":
        "tricep extension machine; machine tricep extension; triceps extension (machine); machine tricep extensions",
    "Suspension Triceps Extension": "TRX tricep extension; TRX triceps extensions; suspension triceps extension",
    "Barbell Wrist Curl": "wrist curls; barbell wrist curl",
    "Dumbbell Wrist Curl": "dumbbell wrist curls; wrist curls dumbbell",
    "Cable Wrist Curl": "cable wrist curl; cable wrist curls",
    "Barbell Reverse Wrist Curl": "reverse wrist curls",
    "Wrist Roller": "wrist roller; wrist rollers",
    "Plate Pinch Hold": "plate pinch; plate pinches; pinch grip hold",
    "Plate Neck Curl": "neck curls; neck curl; neck flexion; plate neck curls",
    "Plate Neck Extension": "neck extension; neck extensions; neck harness",
    "Leg Extension":
        "leg extensions; leg extension; leg extension (machine); quad extensions; leg extension machine; leg ext; knee "
        "extensions",
    "Band Leg Extension": "band leg extension; banded leg extensions",
    "Band Terminal Knee Extension": "tke banded; terminal knee extentions loop band",
    "Single-Leg Leg Extension":
        "single leg extensions; one leg extension; single leg leg extension; unilateral leg extension",
    "Leg Curl":
        "leg curls; leg curl; lying leg curl; hamstring curls; lying leg curl (machine); ham curls; lying hamstring "
        "curls; prone leg curls; leg curl machine; hammy curls; leg girls; lying ham curl",
    "Seated Leg Curl":
        "seated leg curls; seated leg curl (machine); seated hamstring curl; seated ham curl; seated leg curl machine",
    "Standing Leg Curl": "standing leg curl; standing leg curls; standing hamstring curls",
    "Band Leg Curl": "band leg curl; banded hamstring curls; resistance band leg curl",
    "Dumbbell Leg Curl": "dumbbell leg curl; dumbbell hamstring curl",
    "Machine Single-Leg Curl": "single leg curl; single leg hamstring curl; one leg leg curl; single leg leg curls",
    "Nordic Hamstring Curl":
        "nordic curls; nordics; nordic hamstring curls; nordic ham curl; nordic hamstring curl (bodyweight)",
    "Suspension Leg Curl":
        "TRX hamstring curl; TRX leg curls; suspension hamstring curls; suspension trainer ham curls",
    "Glute-Ham Raise": "GHR; glute ham raise; GHD raise; glute ham raises; glued ham raise",
    "Calf Raise":
        "calf raises; standing calf raise; calf raise machine; standing calf raise (machine); calves raise; calve raises; "
        "half raises; standing calf",
    "Barbell Calf Raise": "barbell calf raise; barbell calf raises; standing barbell calf raise",
    "Bodyweight Calf Raise": "bodyweight calf raise; body weight calf raises",
    "Single-Leg Calf Raise":
        "single leg calf raise; one leg calf raises; single leg calf raises; single leg standing calf raise",
    "Tibialis Raise": "tib raises; tibialis raises; tibia raise; tibialis anterior raises",
    "Smith Calf Raise": "smith machine calf raises; standing calf raise (smith); smith calf raise; calf raise on smith",
    "Dumbbell Calf Raise": "dumbbell calf raises; standing calf raise (dumbbell)",
    "Seated Calf Raise":
        "seated calf raise; seated calf raises; seated calf raise (machine); seated calves; seated calve raise; calf "
        "raises seated",
    "Machine Donkey Calf Raise": "donkey calf raise; donkey calf raises; donkey calves; donkey calf machine",
    "Leg Press Calf Raise":
        "calf press; leg press calf raises; calf raise on leg press; calf press on leg press; calf raises on the leg "
        "press",
    "Machine Calf Press": "calf press machine; calf press (machine); seated calf press",
    "Machine Hip Abduction":
        "hip abduction; hip abduction (machine); abductor machine; hip abduction machine; hip abductor; seated "
        "hip abduction; abduction machine; outer thigh machine; bad girl machine",
    "Cable Hip Abduction":
        "cable hip abduction; standing cable hip abduction; cable abductions; cable hip abduction standing",
    "Band Hip Abduction":
        "banded hip abduction; band abductions; seated band abductions; resistance band hip abduction; seated abduction "
        "mini ban",
    "Band Lateral Walk":
        "banded lateral walks; monster walks; crab walks; band side steps; lateral band walk; mini band walk; mini band "
        "monster walks; monster walk's with the loop; crab walks mini band; side steps with booty band",
    "Machine Hip Adduction":
        "hip adduction; hip adduction (machine); adductor machine; hip adductor; adduction machine; inner "
        "thigh machine; seated hip adduction; good girl machine",
    "Cable Hip Adduction": "cable hip adduction; cable adductions",
    "Cable Glute Kickback":
        "cable kickbacks; cable glute kickback; glute kickbacks; cable glute kick backs; kickbacks cable ankle strap",
    "Machine Glute Kickback":
        "glute kickback machine; machine glute kickback; glute machine; glute kickback (machine); rear kick (machine); "
        "glute kick back machine",
    "Band Glute Kickback":
        "banded kickbacks; band glute kickback; resistance band kickback; booty band kickbacks; donkey kicks with a loop",
    "Kettlebell Turkish Get-Up":
        "turkish get up; TGU; turkish getups; turkish get-ups; get ups; kettlebell turkish get up; turkish getup; turkish "
        "get ups; tgu",
    "Kettlebell Windmill": "kettlebell windmill; windmills; windmills kb",
    "Kettlebell Halo": "kettlebell halo; halos; halo's",
    "Kettlebell Figure Eight": "kettlebell figure 8; figure 8s; kettlebell figure eight",
    "Kettlebell Around the World":
        "kettlebell around the world; kettlebell around the worlds; around the worlds kettlebell",
    "Sandbag Lunge": "sandbag lunges; sandbag walking lunges; sandbag lunge",
    "Wall Ball": "wall balls; wall ball shots; wallballs; wall ball",
    "Box Jump": "box jumps; box jump; jump box",
    "Burpee": "burpees; burpee; berpees; burpies",
}

# Names that must be asked about: each says less than one lift, or a listed lift with a word of how it was done.
ASKED: tuple[str, ...] = (
    "paused bench", "pause squat", "tempo squats", "slow eccentric curls", "press", "raise", "extension", "bar",
    "cable", "machine", "kettlebell", "dumbbell", "carry", "heavy bench", "single arm", "abs", "band",
    "smith machine", "kickback", "rotation", "jerk", "incline bench row", "triceps extension (dumbbell)",
    "seated overhead tricep extension", "sumo squat", "sumo squats", "static lunges", "v bar row",
    "rope tricep extension", "tricep rope", "single arm cable tricep extension", "high row", "high rows",
    "roman chair", "plate press",
)

# Stretching and mobility work. It stays the person's own: a listed lift counts a set for its muscles, and a stretch is none.
OWN: tuple[str, ...] = (
    "couch stretch", "pigeon stretch", "pigeon pose", "hip flexor stretch", "hamstring stretch", "90/90 stretch",
    "child's pose", "cat cow", "cobra stretch", "downward dog", "doorway stretch", "world's greatest stretch",
    "thoracic rotations", "foam rolling", "wall slides", "wall angels", "ankle mobility", "band dislocates",
    "shoulder dislocates", "deep squat hold", "butterfly stretch", "frog stretch", "hip circles", "leg swings",
    "jefferson curl",
)

# Lifts the list does not hold, and words that are near to one it does. None may reach a listed lift: a set kept under the
# wrong lift is worse than one kept under the person's own name for it, or asked about.
UNLISTED: tuple[str, ...] = (
    "seated good morning", "standing ab wheel", "kang squat", "jefferson curl", "kelso shrug", "sots press",
    "rolling triceps extension", "poliquin raise", "viking press", "helms row", "batwing row", "powell raise",
    "lu raise", "w raise", "prone trap raise", "scott press", "steinborn squat", "zercher deadlift",
    "zercher good morning", "zercher carry", "hack lift", "suitcase deadlift", "reeves deadlift", "dimel deadlift",
    "king deadlift", "airplane squat", "dragon squat", "hindu push up", "hindu squat", "dive bomber push up",
    "spiderman push up", "pseudo planche push up", "planche", "front lever", "back lever", "tuck planche",
    "iron cross", "skin the cat", "typewriter pull up", "commando pull up", "towel pull up", "l sit pull up",
    "around the world pull up", "pelican curl", "human flag", "bear crawl", "crab walk machine", "inchworm",
    "walkout", "lizard crawl", "duck walk", "sled row", "sled sprint", "tire drag", "keg toss", "keg carry",
    "frame carry", "husafell carry", "conans wheel", "circus dumbbell press", "axle deadlift", "hercules hold",
    "car deadlift", "truck pull", "arm over arm pull", "fingerboard hang", "one arm dead hang",
    "captains of crush", "gripper", "hand gripper", "reverse grip hang", "finger curl", "finger extension",
    "thick bar hold", "barbell hold", "dumbbell hold", "plate hold", "waiter carry", "waiter curl",
    "bottoms up carry", "rack carry", "front rack carry", "kettlebell juggling", "kettlebell high windmill",
    "kettlebell bent press", "bent press", "two hands anyhow", "get up sit up", "hip airplane",
    "monster glute walk", "standing hip flexion", "cable hip flexion", "hip flexor raise", "psoas march",
    "glute march", "march in place", "high knees", "butt kicks", "skater jump", "depth jump", "tuck jump",
    "pogo jump", "hurdle hop", "single leg box jump", "lateral bound", "medicine ball sit up",
    "medicine ball push up", "med ball lunge", "turkish sit up", "stir the pot", "body saw", "plank jack",
    "plank row iso", "plank up down", "bear plank", "rkc plank", "hollow rock", "arch rock", "tuck hold",
    "sprinter sit up", "cable knee raise", "cable leg raise", "cable reverse crunch", "decline leg raise",
    "garhammer raise", "leg raise with hip lift", "seated knee tuck", "seated leg tuck", "dumbbell woodchop",
    "dumbbell pullover press", "dumbbell squeeze fly", "dumbbell scaption", "dumbbell w press",
    "dumbbell high pull", "dumbbell good morning", "dumbbell hack squat", "dumbbell overhead squat",
    "dumbbell step over", "dumbbell box jump", "barbell hack deadlift", "barbell squat jump", "barbell twist",
    "barbell side bend", "barbell glute kickback", "barbell floor wiper", "barbell rollover", "bar roll",
    "smith hack squat", "smith drag curl", "smith hip abduction", "smith pull up", "smith sit up",
    "machine hip flexion", "machine bicep extension", "standing calf stretch", "neck bridge", "neck side flexion",
    "chin tuck", "scapular push up", "scapular retraction", "prone y t w", "ytw", "prone cobra", "quadruped row",
    "cable pull apart", "cable deadlift", "cable lunge", "cable step up", "cable bench row", "cable internal chop",
    "cable hip thrust", "cable leg curl", "cable leg extension", "landmine lunge", "landmine deadlift",
    "landmine hack squat", "landmine thruster", "landmine clean", "trap bar squat jump", "trap bar jump",
    "trap bar row", "trap bar press", "trap bar lunge", "ez bar deadlift", "ez bar row", "ez bar shoulder press",
    "ez bar front raise", "sandbag to shoulder", "sandbag shouldering", "sandbag squat", "sandbag row", "sandbag press", "sandbag toss", "battle rope slam",
    "rope slam", "wall ball sit up", "wall walk", "box pistol", "box push up", "bosu squat", "bosu push up",
    "chair squat", "chair pose", "bench hop", "bench jump", "band good girl", "band jack", "band squat walk",
    "band thruster", "band pull up negative hold", "band deadbug", "band ankle dorsiflexion", "ankle inversion",
    "band kneeling hip flexion", "band standing hip flexion", "band sword draw", "band w raise", "knee hug",
    "toe raise walk", "seated tib curl", "heel walk", "toe walk", "donkey raise", "leg swing", "arm circle",
    "arm bar", "hip bridge march", "reverse sled lunge", "prowler row", "squat hold", "lunge hold", "lunge twist",
    "lunge and curl", "squat and press", "squat to press", "curl and press", "curl to press", "deadlift to row",
    "deadlift high row", "row and rotate", "clean and squat", "power clean and thruster", "snatch balance",
    "tall snatch", "tall clean", "muscle clean", "muscle snatch", "drop snatch", "hang high pull walk",
    "clean grip rdl shrug", "sissy squat machine curl", "leg press abduction", "leg press toe curl",
    "front squat hold", "overhead shrug", "overhead lunge", "front rack lunge", "plate twist", "plate halo",
    "plate curl", "plate row", "plate squat", "plate overhead lunge", "bulgarian bag spin", "mace swing",
    "mace 360", "club swing", "indian club mill", "reverse grip curl machine press",
    "triceps dip machine kickback", "face plank", "chest pull", "chest dip machine fly", "glute pull",
    "quad press", "calf curl", "ham raise", "hamstring press", "back curl", "back press", "leg row",
    "shoulder curl", "wrist press", "neck press", "neck row", "lat curl", "lat press", "ab press", "ab pull",
    "tricep fly", "tricep row", "tricep raise", "bicep raise", "bicep row", "bicep press", "bicep fly",
    # how far, a number of the person's own
    "broad jump", "broad jumps", "standing long jump", "standing broad jump",
)
