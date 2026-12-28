"""Frozen tables and names of the notebook, used by 0040 and app/memory_store.py: a private note that says what it is about
and how long it holds, and the order a person puts their goals and notes in. With them, two things more that 0040 does: a
climb may have no tries, and a call's row names the app that made it. It imports nothing of the app.

What a note is about is a JSON list of names in about, each "<sort>:<name>": lift (a lift's key, or own:<id> for one of the
person's own), family, part (of the body), kit, figure, sort (of activity) and word, the person's own word. lasts says how
long it holds as it was said, and until is its last day when it was given one.

fold reads what a note held before 0040 into this form, and unfold reads this form back. Both go over the dict of a note's
fields, so a row and a kept version (memory_revision.snapshot, JSON) are read by the one rule: 0040 folds the rows on the way
up and unfolds both on the way down, and memory.py folds a version that was kept before. Never edit this file once 0040 has
run on the host."""
import json
from datetime import date, timedelta

import sqlalchemy as sa

from migrations.activity_v1 import owner
from migrations.memory_v1 import SOURCES, STATES

KINDS = ("limit", "aim", "trying", "fact")
LASTS = ("until changed", "until day", "passing")
PASSING_DAYS = 14  # how many days a passing note goes along, its own day the first, as LOOSE_DAYS had it before 0040
ORDERED = ("goal", "note")
APP_MOST = 40  # the characters of call_log.app
OLD_COLUMNS = ("exercise", "family", "body_region", "subject")
OLD_INDEXES = {"ix_memory_note_subject": ("user_id", "state", "subject"), "ix_memory_note_exercise": ("user_id", "exercise"),
               "ix_memory_note_family": ("user_id", "family")}

KIND_NOW = {"constraint": "limit", "intention": "aim", "preference": "fact", "fact": "fact"}
KIND_BEFORE = {"limit": "constraint", "aim": "intention", "fact": "fact"}  # trying had no word
# A subject of before by the name it is now. Food and training are figures, and the other four a word.
SUBJECT_NOW = {"food": "figure:food", "training": "figure:workouts", "aims": "word:aims", "body": "word:body",
               "life": "word:life", "gaps": "word:gaps"}
SUBJECT_BEFORE = {name: subject for subject, name in SUBJECT_NOW.items()}
GENERAL = "word:general"  # what a note that was on nothing is about
# The sorts of subject the older form had a place for, a word aside, which has a reason of its own.
SORTS_BEFORE = frozenset(("lift", "family", "part", "word"))
# The parts of the body the older form took. Those made since have no place in it.
PARTS_BEFORE = frozenset(("abdominals", "abductors", "adductors", "biceps", "calves", "chest", "forearms", "glutes",
                          "hamstrings", "lats", "lower back", "middle back", "neck", "quadriceps", "shoulders", "traps",
                          "triceps", "knee"))

# A family of one lift, whose key is that lift's.
_ALONE = (
    "goblet_squat box_squat overhead_squat single_leg_leg_press hack_squat pendulum_squat belt_squat "
    "bodyweight_squat wall_sit sumo_deadlift rack_pull stiff_leg_deadlift good_morning glute_bridge "
    "single_leg_glute_bridge kettlebell_swing single_arm_kettlebell_swing cable_pull_through back_extension "
    "machine_back_extension reverse_hyperextension power_clean clean hang_clean clean_and_jerk snatch "
    "power_snatch kettlebell_clean kettlebell_snatch kettlebell_sumo_high_pull dumbbell_arnold_press push_press "
    "push_jerk split_jerk landmine_press push_up incline_push_up decline_push_up close_grip_push_up "
    "handstand_push_up bench_dip machine_dip chin_up neutral_grip_pull_up muscle_up dead_hang "
    "close_grip_lat_pulldown reverse_grip_lat_pulldown single_arm_lat_pulldown straight_arm_pulldown "
    "reverse_grip_barbell_row seated_cable_row plate_loaded_high_row t_bar_row chest_supported_t_bar_row "
    "inverted_row suspension_row face_pull farmers_carry suitcase_carry sled_push sled_pull sled_drag plank "
    "side_plank dead_bug hanging_knee_raise hanging_leg_raise captains_chair_knee_raise lying_leg_raise "
    "decline_crunch sit_up reverse_crunch bicycle_crunch v_up russian_twist ab_wheel_rollout pallof_press "
    "cable_woodchop dumbbell_side_bend machine_torso_rotation medicine_ball_slam low_cable_crossover "
    "dumbbell_pullover band_pull_apart cable_external_rotation incline_dumbbell_curl dumbbell_concentration_curl "
    "triceps_pushdown rope_pushdown dumbbell_triceps_kickback machine_triceps_extension leg_extension "
    "single_leg_leg_extension leg_curl seated_leg_curl standing_leg_curl nordic_hamstring_curl glute_ham_raise "
    "seated_calf_raise leg_press_calf_raise machine_calf_press band_lateral_walk kettlebell_turkish_get_up "
    "kettlebell_windmill kettlebell_halo wall_ball burpee_broad_jump box_jump burpee "
)
# {a family: the keys of its lifts}, for a family of more.
_FAMILIES = {
    "bench_press": "bench_press dumbbell_bench_press smith_bench_press machine_chest_press "
                   "plate_loaded_chest_press cable_chest_press",
    "incline_bench_press": "incline_bench_press incline_dumbbell_press incline_smith_press "
                           "incline_machine_press incline_plate_loaded_press",
    "decline_bench_press": "decline_bench_press decline_dumbbell_press decline_smith_press "
                           "decline_plate_loaded_press",
    "close_grip_bench_press": "close_grip_bench_press close_grip_dumbbell_bench_press close_grip_smith_bench_press",
    "barbell_floor_press": "barbell_floor_press dumbbell_floor_press",
    "back_squat": "back_squat smith_squat dumbbell_squat",
    "front_squat": "front_squat kettlebell_front_squat",
    "leg_press": "leg_press machine_leg_press",
    "bulgarian_split_squat": "bulgarian_split_squat smith_bulgarian_split_squat barbell_bulgarian_split_squat",
    "walking_lunge": "walking_lunge dumbbell_walking_lunge barbell_walking_lunge sandbag_lunge",
    "dumbbell_lunge": "dumbbell_lunge barbell_lunge",
    "dumbbell_reverse_lunge": "dumbbell_reverse_lunge barbell_reverse_lunge",
    "step_up": "step_up barbell_step_up",
    "thruster": "thruster dumbbell_thruster kettlebell_thruster",
    "deadlift": "deadlift trap_bar_deadlift dumbbell_deadlift kettlebell_deadlift",
    "romanian_deadlift": "romanian_deadlift dumbbell_romanian_deadlift smith_romanian_deadlift "
                         "kettlebell_romanian_deadlift",
    "single_leg_dumbbell_romanian_deadlift": "single_leg_dumbbell_romanian_deadlift "
                                             "single_leg_kettlebell_romanian_deadlift",
    "hip_thrust": "hip_thrust smith_hip_thrust plate_loaded_hip_thrust dumbbell_hip_thrust",
    "overhead_press": "overhead_press dumbbell_shoulder_press smith_shoulder_press machine_shoulder_press "
                      "plate_loaded_shoulder_press kettlebell_overhead_press",
    "dip": "dip assisted_dip",
    "pull_up": "pull_up assisted_pull_up band_assisted_pull_up",
    "lat_pulldown": "lat_pulldown plate_loaded_lat_pulldown",
    "barbell_row": "barbell_row bent_over_dumbbell_row smith_row",
    "dumbbell_row": "dumbbell_row kettlebell_row single_arm_cable_row",
    "chest_supported_dumbbell_row": "chest_supported_dumbbell_row machine_row plate_loaded_row",
    "barbell_upright_row": "barbell_upright_row dumbbell_upright_row cable_upright_row smith_upright_row",
    "crunch": "crunch cable_crunch machine_crunch",
    "dumbbell_fly": "dumbbell_fly pec_deck cable_crossover",
    "incline_dumbbell_fly": "incline_dumbbell_fly incline_cable_fly",
    "lateral_raise": "lateral_raise cable_lateral_raise machine_lateral_raise",
    "dumbbell_front_raise": "dumbbell_front_raise cable_front_raise plate_front_raise",
    "dumbbell_rear_delt_fly": "dumbbell_rear_delt_fly reverse_pec_deck cable_rear_delt_fly",
    "barbell_shrug": "barbell_shrug dumbbell_shrug trap_bar_shrug smith_shrug cable_shrug",
    "dumbbell_curl": "dumbbell_curl barbell_curl ez_bar_curl cable_curl machine_curl",
    "ez_bar_preacher_curl": "ez_bar_preacher_curl dumbbell_preacher_curl machine_preacher_curl cable_preacher_curl",
    "dumbbell_hammer_curl": "dumbbell_hammer_curl cable_hammer_curl",
    "overhead_cable_triceps_extension": "overhead_cable_triceps_extension overhead_dumbbell_triceps_extension "
                                        "overhead_ez_bar_triceps_extension",
    "ez_bar_skull_crusher": "ez_bar_skull_crusher dumbbell_skull_crusher",
    "barbell_wrist_curl": "barbell_wrist_curl dumbbell_wrist_curl",
    "calf_raise": "calf_raise smith_calf_raise dumbbell_calf_raise",
    "machine_hip_abduction": "machine_hip_abduction cable_hip_abduction",
    "machine_hip_adduction": "machine_hip_adduction cable_hip_adduction",
    "cable_glute_kickback": "cable_glute_kickback machine_glute_kickback",
}
# The lifts added to the list on 2026-12-28 (exercise-list.md, the note of that day): names() reads a lift's family here.
_ALONE_LATER = (
    "barbell_jm_press dumbbell_tate_press spoto_bench_press larsen_bench_press plate_svend_press "
    "barbell_zercher_squat safety_bar_squat pistol_squat sissy_squat reverse_nordic_curl dumbbell_split_squat "
    "deficit_deadlift barbell_clean_pull tire_flip barbell_z_press barbell_bradford_press dumbbell_cuban_press "
    "deficit_push_up kettlebell_gorilla_row landmine_meadows_row barbell_seal_row copenhagen_plank hollow_hold "
    "l_sit bird_dog superman toes_to_bar decline_sit_up mcgill_curl_up mountain_climber flutter_kick "
    "dumbbell_y_raise barbell_reverse_curl dumbbell_zottman_curl ez_bar_spider_curl bayesian_cable_curl "
    "barbell_drag_curl barbell_reverse_wrist_curl wrist_roller tibialis_raise "
    "reverse_grip_barbell_bench_press barbell_board_press barbell_pin_press barbell_guillotine_press "
    "plate_ground_to_overhead dumbbell_sumo_squat barbell_pin_squat barbell_hack_squat machine_reverse_hack_squat "
    "machine_v_squat landmine_squat cable_squat suspension_squat jump_squat cossack_squat shrimp_squat jumping_lunge "
    "dumbbell_lateral_lunge dumbbell_curtsy_lunge dumbbell_devil_press dumbbell_man_maker snatch_grip_deadlift "
    "barbell_jefferson_deadlift single_leg_hip_thrust frog_pump donkey_kick fire_hydrant clamshell "
    "side_lying_leg_raise barbell_high_pull sandbag_clean sandbag_over_shoulder atlas_stone_lift "
    "barbell_hang_power_clean barbell_clean_and_press barbell_hang_snatch barbell_snatch_pull dumbbell_snatch "
    "seated_barbell_overhead_press behind_the_neck_barbell_press kettlebell_bottoms_up_press log_press "
    "barbell_axle_press wide_grip_push_up knee_push_up wall_push_up archer_push_up one_arm_push_up plyometric_push_up "
    "suspension_push_up pike_push_up handstand_hold ring_dip chest_to_bar_pull_up scapular_pull_up ring_muscle_up "
    "rope_climb behind_the_neck_cable_pulldown dumbbell_renegade_row wide_grip_cable_row plate_loaded_low_row "
    "suspension_face_pull overhead_carry trap_bar_carry sandbag_carry yoke_walk reverse_plank plank_shoulder_tap "
    "knees_to_elbow dragon_flag windshield_wiper ghd_sit_up oblique_crunch heel_touch suspension_pike "
    "barbell_ab_rollout landmine_rotation medicine_ball_chest_pass medicine_ball_rotational_throw "
    "single_arm_cable_crossover suspension_fly barbell_pullover machine_pullover suspension_y_fly "
    "band_internal_rotation overhead_cable_curl suspension_curl barbell_preacher_curl reverse_grip_cable_pushdown "
    "single_arm_cable_pushdown suspension_triceps_extension plate_pinch_hold plate_neck_curl plate_neck_extension "
    "band_terminal_knee_extension machine_single_leg_curl suspension_leg_curl stability_ball_leg_curl "
    "single_leg_calf_raise machine_donkey_calf_raise kettlebell_figure_eight kettlebell_around_the_world broad_jump ")
_FAMILIES_LATER = {
    "barbell_reverse_curl": "ez_bar_reverse_curl dumbbell_reverse_curl cable_reverse_curl band_reverse_curl",
    "barbell_reverse_wrist_curl": "dumbbell_reverse_wrist_curl",
    "dumbbell_split_squat": "barbell_split_squat bodyweight_split_squat smith_split_squat band_split_squat",
    "ez_bar_spider_curl": "dumbbell_spider_curl",
    "bench_press": "band_chest_press",
    "barbell_jm_press": "smith_jm_press",
    "barbell_floor_press": "kettlebell_floor_press",
    "front_squat": "smith_front_squat dumbbell_front_squat",
    "back_squat": "band_squat",
    "dumbbell_lunge": "bodyweight_lunge kettlebell_lunge smith_lunge",
    "dumbbell_reverse_lunge": "bodyweight_reverse_lunge smith_reverse_lunge",
    "dumbbell_lateral_lunge": "bodyweight_lateral_lunge",
    "step_up": "bodyweight_step_up",
    "deadlift": "smith_deadlift band_deadlift",
    "romanian_deadlift": "band_romanian_deadlift trap_bar_romanian_deadlift landmine_romanian_deadlift "
                         "cable_romanian_deadlift",
    "good_morning": "band_good_morning smith_good_morning",
    "hip_thrust": "bodyweight_hip_thrust band_hip_thrust",
    "glute_bridge": "band_glute_bridge",
    "fire_hydrant": "band_fire_hydrant",
    "clamshell": "band_clamshell",
    "cable_pull_through": "band_pull_through",
    "clean": "dumbbell_clean",
    "barbell_clean_and_press": "dumbbell_clean_and_press kettlebell_clean_and_press",
    "overhead_press": "single_arm_dumbbell_overhead_press cable_shoulder_press band_overhead_press",
    "push_press": "kettlebell_push_press dumbbell_push_press",
    "push_up": "band_push_up",
    "dip": "band_assisted_dip",
    "lat_pulldown": "band_lat_pulldown",
    "straight_arm_pulldown": "band_straight_arm_pulldown",
    "seated_cable_row": "band_row",
    "face_pull": "band_face_pull",
    "barbell_upright_row": "ez_bar_upright_row band_upright_row",
    "crunch": "band_crunch",
    "pallof_press": "band_pallof_press",
    "cable_woodchop": "band_woodchop",
    "dumbbell_side_bend": "cable_side_bend",
    "dumbbell_fly": "band_chest_fly",
    "dumbbell_y_raise": "cable_y_raise",
    "lateral_raise": "band_lateral_raise",
    "dumbbell_front_raise": "barbell_front_raise band_front_raise",
    "dumbbell_rear_delt_fly": "band_rear_delt_fly",
    "cable_external_rotation": "band_external_rotation dumbbell_external_rotation",
    "band_internal_rotation": "cable_internal_rotation",
    "barbell_shrug": "machine_shrug band_shrug",
    "dumbbell_curl": "kettlebell_curl band_curl single_arm_cable_curl",
    "dumbbell_hammer_curl": "band_hammer_curl",
    "triceps_pushdown": "band_triceps_pushdown",
    "overhead_cable_triceps_extension": "band_overhead_triceps_extension",
    "dumbbell_triceps_kickback": "band_triceps_kickback cable_triceps_kickback",
    "barbell_wrist_curl": "cable_wrist_curl",
    "leg_extension": "band_leg_extension",
    "leg_curl": "band_leg_curl dumbbell_leg_curl",
    "calf_raise": "barbell_calf_raise bodyweight_calf_raise",
    "machine_hip_abduction": "band_hip_abduction",
    "machine_hip_adduction": "band_hip_adduction",
    "cable_glute_kickback": "band_glute_kickback",
}
FAMILY = {**{key: key for key in (_ALONE + " " + _ALONE_LATER).split()},
          **{key: family for held in (_FAMILIES, _FAMILIES_LATER)
             for family, keys in held.items() for key in keys.split()}}  # {a lift's key: its family's}


def note_rules() -> dict:
    """{a CHECK's name: its condition} of memory_note that 0040 makes or changes."""
    def one_of(column, values):
        return f"{column} IN ({', '.join(repr(value) for value in values)})"
    return {"kind": one_of("kind", KINDS), "lasts": one_of("lasts", LASTS),
            "until": "(lasts = 'until day' AND until IS NOT NULL) OR (lasts <> 'until day' AND until IS NULL)"}


def tables(metadata, instant):
    """(memory_note as 0040 leaves it, person_order)."""
    note = sa.Table("memory_note", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False), owner(),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(12)),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("effective_on", sa.Date, nullable=False),  # the person's own day it became true
        sa.Column("for_date", sa.Date),  # an aim's day
        sa.Column("until", sa.Date),  # its last day, when it was given one
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("ended_on", sa.Date),
        sa.Column("superseded_by", sa.Integer),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("created_at", instant, nullable=False),
        sa.Column("updated_at", instant, nullable=False),
        sa.Column("deleted_at", instant),
        sa.Column("about", sa.Text, nullable=False),
        sa.Column("lasts", sa.String(16), nullable=False),
        sa.CheckConstraint("id > 0 AND revision > 0", name="identity"),
        sa.CheckConstraint("length(text) BETWEEN 1 AND 1024", name="text"),
        sa.CheckConstraint(f"state IN ({', '.join(repr(value) for value in STATES)})", name="state"),
        sa.CheckConstraint(f"source IN ({', '.join(repr(value) for value in SOURCES)})", name="source"),
        *(sa.CheckConstraint(condition, name=name) for name, condition in note_rules().items()),
        sa.UniqueConstraint("user_id", "id"))
    return note, order(metadata)


def order(metadata):
    """person_order: the place a person gives one of their goals or notes, one row a person and thing."""
    return sa.Table("person_order", metadata,
        sa.Column("id", sa.Integer, primary_key=True), owner(),
        sa.Column("place", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(4), nullable=False),
        sa.Column("ref_id", sa.Integer, nullable=False),
        sa.CheckConstraint(f"kind IN ({', '.join(repr(value) for value in ORDERED)})", name="kind"),
        sa.CheckConstraint("place > 0", name="place"),
        sa.Index("uq_person_order_thing", "user_id", "kind", "ref_id", unique=True))


def loosen(climb) -> None:
    """The mapped activity_climb, whose attempts may be null."""
    climb.c.attempts.nullable = True


# ---------------------------------------------------------------- a note's fields, before and now

def names(about: str) -> list[str]:
    """The names of an about column."""
    return json.loads(about)


def written(found) -> str:
    """Names as the about column holds them: each once, in the order said, with no space between."""
    return json.dumps(list(dict.fromkeys(found)), ensure_ascii=False, separators=(",", ":"))


def fold(held: dict) -> dict:
    """A note's fields in this form, whichever form they are in: those kept since 0040 as they are."""
    if "about" in held:
        return held
    exercise, family, region, subject = (held.get(name) for name in OLD_COLUMNS)
    found = [f"lift:{exercise}"] if exercise else []
    if family and family != FAMILY.get(exercise):  # a lift's own family is known by the lift
        found.append(f"family:{family}")
    found += [f"part:{region}"] if region else []
    found += [SUBJECT_NOW[subject]] if subject else []
    until = held.get("until")
    return {**{name: value for name, value in held.items() if name not in OLD_COLUMNS},
            "kind": KIND_NOW.get(held.get("kind")), "about": written(found or [GENERAL]),
            "lasts": "until day" if until else "until changed" if found else "passing"}


def unfold(held: dict) -> dict | None:
    """A note's fields as they were held before 0040, or None for one that form cannot hold (barred says why)."""
    if "about" not in held:
        return held
    if barred(held):
        return None
    about = names(held["about"])
    of = dict(name.split(":", 1) for name in about if name not in SUBJECT_BEFORE)
    subject = next((SUBJECT_BEFORE[name] for name in about if name in SUBJECT_BEFORE), None)
    out = {name: value for name, value in held.items() if name not in ("about", "lasts")}
    if held["lasts"] == "passing" and about != [GENERAL]:  # one on something had a last day, or none
        out["until"] = (date.fromisoformat(held["effective_on"]) + timedelta(days=PASSING_DAYS - 1)).isoformat()
    return {**out, "kind": KIND_BEFORE.get(held["kind"]), "exercise": of.get("lift"),
            "family": FAMILY.get(of.get("lift")) or of.get("family"), "body_region": of.get("part"),
            "subject": subject}


OWN_WORD, MANY, NO_PLACE, TRYING, LASTING = (
    "about a word of the person's own", "about more than one thing of a sort", "about something with no field before 0040",
    "of kind trying", "about nothing in particular, with no end")


def barred(held: dict) -> tuple:
    """Why the form of before 0040 cannot hold a note, () when it can. No word of the note's is in it."""
    if "about" not in held:
        return ()
    about = names(held["about"])
    rest = [name for name in about if name not in SUBJECT_BEFORE]
    sorts = [name.partition(":")[0] for name in rest]
    lifts = [name.partition(":")[2] for name in rest if name.startswith("lift:")]
    # A lift and the family it is of are one thing: they had a column each.
    of_lifts = {name.partition(":")[2] for name in rest if name.startswith("family:")} - {FAMILY.get(key) for key in lifts}
    out = []
    if "word" in sorts and about != [GENERAL]:
        out.append(OWN_WORD)
    if len(lifts) + len(of_lifts) > 1 or sorts.count("part") > 1 or len(about) - len(rest) > 1:
        out.append(MANY)
    if set(sorts) - SORTS_BEFORE or any(
            name.startswith("part:") and name.partition(":")[2] not in PARTS_BEFORE for name in rest):
        out.append(NO_PLACE)
    if held["kind"] == "trying":
        out.append(TRYING)
    if about == [GENERAL] and held["lasts"] == "until changed":
        out.append(LASTING)
    return tuple(out)
