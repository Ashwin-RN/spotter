"""Move a whole database to the new stores, once and for all: python -m app.move check, then python -m app.move move
--writer NAME.

check reads only. It says yes or no to each condition of a move, gives the floor each kind of entry would get (the
highest id known to have been used for it, so an id is given once and an old one never reaches a new entry) and the next
step. Exit 0 when a move could run now, else 1.

move asks the same again, takes every lock in one transaction, asks once more under them, reads the floors there and
switches the six areas (fitness_store.areas), all or none. Before the commit it proves, on the same connection, that a
process with the settings it is about to name could start (weight_store.verify). A move this writer already made is
said, with any condition that does not hold now, and nothing changes. One by another writer, or part made, is refused:
this command never leaves that state, so a person looks first. There is no way back.

The database is the one app.config names. Stop every process of the site first: a session of anybody else's on this
database is a refusal (PostgreSQL). --not-ours leaves out one role a person names, such as the host's own monitor.
--app-role names the role the site signs in with, when it is not this command's own: missing_rights() asks PostgreSQL
what that role lacks, and /ready can ask the same. Nothing here grants a right, copies a row or sets a variable.
--new-after NUMBER says the database is a new one, beside the one the site had. A new database gives numbers from 1
again, and what the old one numbered is still about: a signed-in browser's cookie, a link, a chat. So every number this
one gives, an account's and an entry's, comes after NUMBER, a round one above any the old database gave: an old number
then finds nothing here, and a new one finds nothing there. On SQLite only the entries' numbers can be told where to
begin. It also refuses a database that holds an account, so a command that is left standing, such as a host's
pre-deploy command, never moves the database a site is pointed back to. Of a database that was moved before it asks
whether that move began after NUMBER too, and says no when it did not.

On SQLite an id whose row and kept versions are both gone leaves no trace, so a floor cannot know it.

The database and the schema are printed as the server names them, not as the address does. Never printed: any other
part of the address, a query's text, an error's text."""
import argparse
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from alembic.script import ScriptDirectory
from sqlalchemy import func, inspect, literal, select, text, union_all
from sqlalchemy.exc import DBAPIError

from app import calllog, db, import_store, weight_store  # import_store: the last tables Base.metadata lacks without it
from app.config import ROOT, load_settings
from app.fitness_store import areas
from app.models import Base, EntryVersion, User, WriteKey

DONE, REFUSED = 0, 1
MIGRATIONS = ROOT / "migrations"
WRITER_TABLE = weight_store.writer.name
AREAS = areas()
KINDS = {kind: old for area in AREAS for kind, old in area.old.items()}
RETIRED = tuple(table for area in AREAS for table in area.retired)
# Every lock of the move, in the one order it takes them.
LOCKED = (WRITER_TABLE, *RETIRED, EntryVersion.__tablename__, WriteKey.__tablename__)
SEQUENCES = tuple(weight_store.sequence(kind) for kind in weight_store.TABLES)
READ_ONLY = ("alembic_version", WRITER_TABLE)  # the site reads these and never writes them
# The tables that name an entry by its kind and id with no foreign key, old and new: found, not listed.
NAMING = [table for table in Base.metadata.sorted_tables if {"kind", "entry_id"} <= set(table.c.keys())]
WRITERS = tuple(dict.fromkeys(setting for _, _, setting in weight_store.DOMAINS))
# The conditions, in the order check gives them.
SCHEMA = "The schema is the code's own last migration, whole"
UNMOVED = "Nothing has switched yet"
ALONE = "Nobody else is connected"
OWNER = "This command's own role owns the old tables and the id sequences, and may add to the schema"
RIGHTS = "The role the site signs in with can do what the site needs"
ROOM = "Each new id will be one never given before"
NEW = "This is a new database, with no account in it"  # asked only with --new-after
BEGAN = "The numbers it gives began after the number sent"  # asked with --new-after of one that was moved before
COUNTERS = "This role owns every sequence, so each can begin after the number sent"  # the same
NEW_MOST = 1_000_000_000  # leaves as many numbers again to give
SQLITE = "nothing to ask on SQLite"


class NotNow(Exception):
    """A condition does not hold under the locks. Raised so the transaction ends with nothing kept."""

    def __init__(self, found):
        self.found = found


# ---------------------------------------------------------------- what is asked

class Missing(NamedTuple):
    """One thing a role lacks: what it is about (role, database, schema, table or sequence), its name and the right."""
    what: str
    name: str
    right: str


@dataclass
class Condition:
    """One line of check: whether it holds, the condition in words, and the facts under it."""
    ok: bool
    says: str
    lines: list[str] = field(default_factory=list)


@dataclass
class Found:
    """What a look at the database gave. where: the database, as the server names it. rows: {kind: (generation,
    writer)} of fitness_writer. accounts: the lines about its accounts' numbers."""
    where: str
    conditions: list[Condition]
    rows: dict[str, tuple[int, str]]
    floors: dict[str, int]
    accounts: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return all(condition.ok for condition in self.conditions)

    @property
    def moved_to(self) -> str | None:
        """The one writer every kind has switched to, or None: nothing has switched, or not all of it to one."""
        held = set(self.rows.values())
        if set(self.rows) == set(KINDS) and len(held) == 1:
            generation, name = held.pop()
            return name if generation == 1 else None
        return None


def code_head() -> str | None:
    """The last migration in migrations/, or None when there is no single one to read."""
    try:
        return ScriptDirectory(str(MIGRATIONS)).get_current_head()
    except Exception:  # noqa: BLE001 - said as a condition that does not hold
        return None


def _where(c) -> str:
    """The database's kind and name, and on PostgreSQL its schema: what this connection is really on."""
    if c.dialect.name == "sqlite":
        return f"Database: SQLite, {Path(c.engine.url.database or 'in memory').name}"
    name, schema = c.execute(text("SELECT current_database(), current_schema()")).one()
    return f"Database: PostgreSQL, {name}, schema {schema or 'none'}"


def _schema(c, columns) -> Condition:
    """columns: {table: its columns' names}, all the database has."""
    code, stores = code_head(), weight_store.heads_for()
    at = list(c.scalars(text("SELECT version_num FROM alembic_version"))) if "alembic_version" in columns else []
    lines = [f"the database is at {', '.join(at) or 'none: no migration has run on it'}",
             f"the last in migrations/ is {code or 'not one that can be read'}",
             f"the new stores start at {', '.join(stores)}"]
    if code is None or at != [code] or (code,) != stores:
        return Condition(False, SCHEMA, lines)
    lost = [column for table in Base.metadata.sorted_tables for column in table.c
            if column.name not in columns.get(table.name, ())]
    apart = _apart(c)
    return Condition(not lost and not apart, SCHEMA, lines + [f"not in the database: {column.table.name}.{column.name}"
                                                              for column in lost] + apart)


def _apart(c) -> list[str]:
    """PostgreSQL: the tables found in another schema than the one this session makes a new one in. A search_path finds
    a table wherever it is on it; the first schema of it is the current one, whose sequences and functions the move asks
    about and where a later migration would put its tables."""
    if c.dialect.name != "postgresql":
        return []
    return [f"in schema {row.nspname}, and this session makes a new one in schema {row.ours}: {row.names}"
            for row in c.execute(text("""
                SELECT nspname, COALESCE(CAST(current_schema() AS text), 'none') AS ours,
                       string_agg(name, ', ' ORDER BY name) AS names
                  FROM unnest(CAST(:names AS text[])) AS asked(name)
                  JOIN pg_class ON pg_class.oid = to_regclass(quote_ident(name))
                  JOIN pg_namespace ON pg_namespace.oid = relnamespace
                 WHERE nspname IS DISTINCT FROM current_schema() GROUP BY nspname ORDER BY nspname"""),
                                 {"names": sorted(Base.metadata.tables)})]


def _nothing_switched(rows) -> Condition:
    lines = [f"{kind} has switched, to {rows[kind][1]}" for kind in sorted(rows)]
    left = [kind for kind in KINDS if kind not in rows]
    return Condition(not rows, UNMOVED, lines + ([f"not switched: {', '.join(left)}"] if rows and left else []))


def _age(seconds) -> str:
    if seconds is None:
        return "age hidden"
    minutes = max(0, int(seconds)) // 60
    return f"connected {minutes // 60} h {minutes % 60} min" if minutes else "connected under a minute"


def sessions(c) -> list[tuple[str, str]]:
    """PostgreSQL: every other client session on this database, as (role, what is said of it). A session of a role
    this one may not see has its kind hidden with its age: it counts, as a session with a role and no kind can be a
    client's (the server's own workers have no role)."""
    rows = c.execute(text("""
        SELECT CAST(usename AS text) AS role, application_name,
               EXTRACT(EPOCH FROM clock_timestamp()-backend_start) AS age
          FROM pg_stat_activity
         WHERE datname = current_database() AND pid <> pg_backend_pid()
           AND (backend_type = 'client backend' OR (backend_type IS NULL AND usename IS NOT NULL))
         ORDER BY backend_start, pid"""))
    return [(row.role, f"role {row.role}, application {row.application_name or 'not named'}, {_age(row.age)}")
            for row in rows]


def _alone(c, not_ours) -> Condition:
    if c.dialect.name != "postgresql":
        return Condition(True, ALONE, [f"{SQLITE}: its own lock refuses a second writer"])
    found = sessions(c)
    ours = [line for role, line in found if role != not_ours]
    left_out = [line for role, line in found if role == not_ours]
    lines = ours + [f"left out, as you named the role: {line}" for line in left_out]
    lines.append("a pooler between the site and the database would hide the site's processes from this")
    return Condition(not ours, ALONE, lines)


def _counters(c) -> list[str]:
    """PostgreSQL: every sequence of the schema, as the database lists them: a later migration's is among them."""
    return list(c.scalars(text("SELECT sequencename FROM pg_sequences WHERE schemaname = current_schema() "
                               "ORDER BY sequencename")))


def _anothers(c, names) -> list[str]:
    """PostgreSQL: those of these tables and sequences that this connection's role has not the owner's rights on."""
    return list(c.scalars(text("""
        SELECT name FROM unnest(CAST(:names AS text[])) AS asked(name)
          LEFT JOIN pg_class ON pg_class.oid = to_regclass(quote_ident(name))
         WHERE pg_has_role(pg_class.relowner, 'USAGE') IS NOT TRUE"""), {"names": names}))


def _not_owned(c) -> list[str]:
    """PostgreSQL: what the move changes and this connection's role may not: the old tables and the id sequences it does
    not have the owner's rights on, and the schema when it may not add the triggers' functions to it."""
    may_add = c.scalar(text("SELECT has_schema_privilege(CAST(current_schema() AS text), 'CREATE')"))
    return _anothers(c, [*RETIRED, *SEQUENCES]) + ([] if may_add else ["CREATE on the schema"])


def _owner(c) -> Condition:
    if c.dialect.name != "postgresql":
        return Condition(True, OWNER, [SQLITE])
    lacking = _not_owned(c)
    return Condition(not lacking, OWNER, [f"not its own, or not allowed: {', '.join(lacking)}",
                                          "run it as the role that runs the migrations"] if lacking else [])


def wanted_rights(switched=None) -> list[tuple[str, str, str | None, str]]:
    """Everything the site's role needs, as (what, name, column, right), from the tables the code names. A row with a
    column asks for the sequence that column takes its numbers from. switched: the kinds that have switched, by default
    all, as after a move. A kind that has not still writes its old table and takes no id from its new sequence."""
    kinds = set(KINDS if switched is None else switched)
    retired = {table for area in AREAS if kinds & set(area.old) for table in area.retired}
    asked = [("database", "", None, "CONNECT"), ("schema", "", None, "USAGE")]
    asked += [("table", name, None, "SELECT") for name in READ_ONLY]
    asked += [("table", name, None, right) for name in RETIRED if name in retired for right in ("SELECT", "DELETE")]
    for table in Base.metadata.sorted_tables:
        if table.name in retired or table.name in READ_ONLY:
            continue
        asked += [("table", table.name, None, right) for right in ("SELECT", "INSERT", "UPDATE", "DELETE")]
        if table.autoincrement_column is not None:
            asked.append(("sequence", table.name, table.autoincrement_column.name, "USAGE"))
    return asked + [("sequence", weight_store.sequence(kind), None, "USAGE") for kind in weight_store.TABLES
                    if kind in kinds]


def missing_rights(c, role=None, switched=None) -> list[Missing]:
    """What the role lacks of wanted_rights(switched), in one statement; [] when it lacks nothing, and on SQLite. role:
    the one the site signs in with, by default the connection's own. An object that is not there, or that this
    connection may not see, is missing too, and so is one that another role would not reach by its name, because a
    schema before it on that role's search_path ("$user" is the role's own) holds one of that name. PostgreSQL gives a
    sequence's next number for USAGE or for UPDATE, so either will do. A read: it grants nothing."""
    if c.dialect.name != "postgresql":
        return []
    asked = wanted_rights(switched)
    rows = c.execute(text("""
        WITH app AS (
            SELECT (SELECT oid FROM pg_roles
                     WHERE rolname = COALESCE(CAST(:role AS text), CAST(current_user AS text))) AS role,
                   (SELECT relnamespace FROM pg_class WHERE oid = to_regclass(quote_ident(:home))) AS home
        ), asked AS (
            SELECT place, what, name, source, needed,
                   CASE WHEN what IN ('table', 'sequence') THEN to_regclass(quote_ident(name)) END AS object
              FROM unnest(CAST(:whats AS text[]), CAST(:names AS text[]), CAST(:sources AS text[]),
                          CAST(:rights AS text[])) WITH ORDINALITY AS t(what, name, source, needed, place)
        ), named AS (
            SELECT place, what, name, source, needed, CAST(CASE
                     WHEN source IS NULL THEN object
                     WHEN object IS NOT NULL
                          THEN CAST(pg_get_serial_sequence(quote_ident(name), source) AS regclass)
                   END AS oid) AS object
              FROM asked
        )
        SELECT app.role IS NOT NULL AS known, what, COALESCE(NULLIF(name, ''), 'this one') AS name, source, needed,
               object IS NOT NULL AS there, CASE what
                 WHEN 'database' THEN has_database_privilege(app.role, CAST(current_database() AS text), needed)
                 WHEN 'schema' THEN has_schema_privilege(app.role, app.home, needed)
                 WHEN 'table' THEN has_table_privilege(app.role, object, needed)
                 ELSE has_sequence_privilege(app.role, object, needed || ', UPDATE') END AS held
          FROM named CROSS JOIN app ORDER BY place"""),
                     {"role": role, "home": WRITER_TABLE, "whats": [row[0] for row in asked],
                      "names": [row[1] for row in asked], "sources": [row[2] for row in asked],
                      "rights": [row[3] for row in asked]}).all()
    if not rows[0].known:
        return [Missing("role", role or "of this connection", "there is no such role")]
    # A column with no sequence behind it needs no right to one; its table's own rows say when the table is not there.
    lacking = [Missing(row.what, row.name if row.source is None else f"of {row.name}.{row.source}", row.needed)
               for row in rows if not row.held and (row.source is None or row.there)]
    return lacking + (_hidden(c, role, asked) if role is not None else [])


def _hidden(c, role, asked) -> list[Missing]:
    """PostgreSQL: what another role would not reach by its name: a schema it may use holds one of that name and comes
    before this session's on that role's search_path, or no schema on it holds one. One path may lead two roles to two
    tables: "$user" in it is each role's own schema. A schema it may not use at all is a missing right, said once."""
    names = {name: what for what, name, column, _ in asked if what in ("table", "sequence") and column is None}
    rows = c.execute(text("""
        SELECT name, first FROM unnest(CAST(:names AS text[])) WITH ORDINALITY AS t(name, place)
          JOIN pg_class AS ours ON ours.oid = to_regclass(quote_ident(name)) LEFT JOIN LATERAL (
            SELECT nspname AS first, held.oid AS found
              FROM pg_roles CROSS JOIN unnest(string_to_array(COALESCE((
                       SELECT substr(one, 13) FROM pg_db_role_setting AS kept, unnest(kept.setconfig) AS one
                        WHERE split_part(one, '=', 1) = 'search_path' AND kept.setrole IN (0, pg_roles.oid)
                          AND kept.setdatabase IN (0, (SELECT oid FROM pg_database WHERE datname = current_database()))
                        ORDER BY kept.setrole = 0, kept.setdatabase = 0 LIMIT 1), current_setting('search_path')), ','))
                       WITH ORDINALITY AS s(part, n)
              JOIN pg_namespace ON nspname = replace(btrim(part, ' "'), '$user', rolname)
              JOIN pg_class AS held ON relnamespace = pg_namespace.oid AND relname = name
             WHERE rolname = :role AND has_schema_privilege(pg_roles.oid, pg_namespace.oid, 'USAGE') ORDER BY n LIMIT 1
        ) AS seen ON true
         WHERE found IS DISTINCT FROM ours.oid
           AND has_schema_privilege(CAST(:role AS text), ours.relnamespace, 'USAGE') ORDER BY place"""),
                     {"role": role, "names": list(names)})
    return [Missing(names[row.name], row.name, "a schema of its search_path that holds it" if row.first is None else
                    f"its place, taken by one in schema {row.first}") for row in rows]


def shut_schema(c) -> str | None:
    """PostgreSQL: a schema that holds alembic_version and that this role may not use, so that nothing in it can be seen:
    to this role the database looks like one no migration has run on. None when there is none, and on SQLite."""
    if c.dialect.name != "postgresql":
        return None
    return c.scalar(text("SELECT nspname FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace WHERE "
                         "relname = 'alembic_version' AND NOT has_schema_privilege(pg_namespace.oid, 'USAGE') "
                         "ORDER BY nspname LIMIT 1"))


def _sign_in(c, role) -> list[str]:
    """PostgreSQL: what stops the role from signing in to the tables this session sees: it may not log in, or a
    search_path set for it is not this session's. The setting PostgreSQL would take: the role's in this database, the
    role's, the database's, then everybody's, which cannot be read while this session has one of its own ("not set")."""
    found = c.execute(text("""
        SELECT rolcanlogin AS may, current_setting('search_path') AS ours,
               COALESCE((SELECT substr(one, 13) FROM pg_db_role_setting AS kept, unnest(kept.setconfig) AS one
                 WHERE split_part(one, '=', 1) = 'search_path' AND kept.setrole IN (0, pg_roles.oid)
                   AND kept.setdatabase IN (0, (SELECT oid FROM pg_database WHERE datname = current_database()))
                 ORDER BY kept.setrole = 0, kept.setdatabase = 0 LIMIT 1),
                 (SELECT 'not set' FROM pg_settings WHERE name = 'search_path' AND source NOT IN
                         ('default', 'configuration file', 'command line', 'environment variable'))) AS theirs
          FROM pg_roles WHERE rolname = :role"""), {"role": role}).one_or_none()
    if found is None:  # missing_rights says so
        return []
    return ([] if found.may else ["it may not log in"]) + (
        [] if found.theirs in (None, found.ours) else
        [f"its search_path is {found.theirs}, and this session's is {found.ours}: it may see other tables"])


def _rights(c, app_role) -> Condition:
    if c.dialect.name != "postgresql":
        return Condition(True, RIGHTS, [SQLITE])
    by_object: dict[tuple[str, str], list[str]] = {}
    for what, name, right in missing_rights(c, app_role):
        by_object.setdefault((what, name), []).append(right)
    who = f"asked for role {app_role}" if app_role else "asked for this command's own role: --app-role names another"
    wrong = [f"missing on {what} {name}: {', '.join(rights)}" for (what, name), rights in by_object.items()]
    wrong += _sign_in(c, app_role) if app_role else []
    return Condition(not wrong, RIGHTS, [who, *wrong])


def _ids(c) -> tuple[dict[str, int], Condition]:
    """({kind: its floor}, whether each new id will be one never given before). A floor is the highest id known to have
    been used: the old table's rows and sequence, the new table's, and every row that names an entry by its kind
    (NAMING), a deleted one's too. An id is an old entry's or a new one's, so a new table with an id the old one may
    have given is a no, and so is an old table whose last id nothing can tell. What the old one gave is also what its
    entries' kept versions name (EntryVersion, the old stores' alone): on SQLite a deleted row leaves nothing else."""
    names = {name: kind for kind, old in KINDS.items() for name in (kind, old.__table__.name)}  # a row's kind is either
    named, kept = dict.fromkeys(KINDS, 0), dict.fromkeys(KINDS, 0)
    for table, name, top in c.execute(union_all(*(
            select(literal(table.name), table.c.kind, func.max(table.c.entry_id)).group_by(table.c.kind)
            for table in NAMING))):
        if name in names:
            named[names[name]] = max(named[names[name]], top)
            if table == EntryVersion.__tablename__:
                kept[names[name]] = max(kept[names[name]], top)
    server = c.dialect.name == "postgresql"  # SQLite has no sequences
    floors, lines = {}, []
    for kind, old in KINDS.items():
        table, new = old.__table__, Base.metadata.tables[weight_store.TABLES[kind]]
        gave = max(weight_store.given(c, old), kept[kind])
        low, high = c.execute(select(func.min(new.c.id), func.max(new.c.id))).one()
        floors[kind] = max(gave, high or 0, named[kind],
                           weight_store.reached(c, weight_store.sequence(kind)) if server else 0)
        if server and table.autoincrement_column is not None and not weight_store.own_sequence(c, table.name):
            lines.append(f"{kind}: {table.name} has no sequence of its own, so the last id it gave cannot be known")
        if low is not None and low <= gave:
            lines.append(f"{kind}: {new.name} already holds id {low}, and {table.name} gave ids up to {gave}")
        if floors[kind] >= weight_store.LIMIT:
            lines.append(f"used up: {kind}: {floors[kind]}")
    return floors, Condition(not lines, ROOM, lines)


def _accounts(c, new_after) -> list[str]:
    """The last number an account was given, a deleted one's too on PostgreSQL, and a warning on a database that never had
    one and is not said to be new: an old cookie holds a number and nothing else."""
    last = c.scalar(select(func.max(User.id))) or 0
    if c.dialect.name == "postgresql":  # pg_sequences gives null, no error, to a role that may not read it
        last = max(last, c.scalar(text(
            "SELECT last_value FROM pg_sequences JOIN pg_namespace ON nspname = schemaname JOIN pg_class ON "
            "relnamespace = pg_namespace.oid AND relname = sequencename WHERE pg_class.oid = CAST(:name AS regclass)"),
            {"name": weight_store.own_sequence(c, User.__tablename__)}) or 0)
    lines = [f"The last account number it gave: {last}"]
    if not last and new_after is None:
        lines.append("No account was ever made in it. One that takes over from another database is moved with "
                     "--new-after NUMBER: without it, numbers begin at 1 again and an old cookie or link may name "
                     "somebody else's account or entry.")
    return lines


def _new(c, after) -> Condition:
    held = c.scalar(select(func.count()).select_from(User))
    return Condition(not held, NEW, [f"accounts in it: {held}"] if held else [f"each number it gives comes after {after}"])


def _began_after(c, after) -> Condition:
    """Whether the move this database had began its numbers after this one: the floor of every kind it moves, since one
    below it can give a number somebody else's old link names, and, where they can be told where to begin, its accounts.
    A store that switches later, or a later migration's sequence, has a start of its own."""
    lines, floor = [], weight_store.writer.c
    moved = [kind for area in AREAS for kind in area.old]
    if (c.scalar(select(func.min(floor.last_id)).where(floor.kind.in_(moved))) or 0) < after:
        lines.append(f"the entries' numbers do not begin after {after}")
    if c.dialect.name == "postgresql":
        least = c.scalar(select(func.min(User.id)))
        given = weight_store.reached(c, weight_store.own_sequence(c, User.__tablename__))
        if given < after or (least is not None and least <= after):
            lines.append(f"the accounts' numbers do not begin after {after}")
    return Condition(not lines, BEGAN, lines)


def _movable(c) -> Condition:
    if c.dialect.name != "postgresql":
        return Condition(True, COUNTERS, [f"{SQLITE}: only the entries' numbers begin there"])
    lacking = _anothers(c, _counters(c))
    return Condition(not lacking, COUNTERS, [f"not its own: {', '.join(lacking)}"] if lacking else [])


def _begin_after(c, after) -> None:
    """PostgreSQL: every sequence of the schema gives its next number after this one. In the move's own transaction, as
    the kinds' own floors are (weight_store.seed)."""
    if c.dialect.name == "postgresql":
        for counter in _counters(c):
            name = c.dialect.identifier_preparer.quote(counter)
            c.exec_driver_sql(f"ALTER SEQUENCE {name} RESTART WITH {max(after, weight_store.reached(c, name)) + 1}")


def look(c, *, app_role=None, not_ours=None, new_after=None) -> Found:
    """Every condition, on the connection given. Reads only. new_after: this is said to be a new database, so an account
    in it is a no, and its floors are at least that number. One that has switched holds people by then and is not moved
    again: there it asks whether its numbers began after new_after."""
    columns = {table: {column["name"] for column in found}
               for (_, table), found in inspect(c).get_multi_columns().items()}
    rows = {}
    if WRITER_TABLE in columns:
        rows = {row.kind: (row.generation, row.writer) for row in c.execute(select(weight_store.writer))}
    schema = _schema(c, columns)
    conditions, floors = [schema, _nothing_switched(rows), _alone(c, not_ours)], {}
    if new_after is not None and schema.ok:
        conditions += [_began_after(c, new_after)] if rows else [_new(c, new_after), _movable(c)]
    if not schema.ok:  # what follows reads tables that may not be there
        conditions += [Condition(False, says, ["not looked at before the schema is right"])
                       for says in (OWNER, RIGHTS, ROOM)]
        return Found(_where(c), conditions, rows, floors)
    owner = _owner(c)
    room = Condition(False, ROOM, ["not looked at before the owner is right"])
    if owner.ok:  # a role that is not the owner may not read an old sequence
        floors, room = _ids(c)
        floors = {kind: max(top, new_after or 0) for kind, top in floors.items()}
    return Found(_where(c), [*conditions, owner, _rights(c, app_role), room], rows, floors, _accounts(c, new_after))


@contextmanager
def _reading(engine):
    """A connection that sees one moment of the database and, on PostgreSQL, cannot write. Nothing is committed."""
    with engine.connect() as c:
        if c.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN")
        else:
            c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            c.exec_driver_sql("SET LOCAL statement_timeout = 0")
        try:
            yield c
        finally:
            c.rollback()


# ---------------------------------------------------------------- what is said

def variables(writer) -> dict[str, str]:
    """The seven variables a site on the new stores is started with."""
    return {"SPOTTER_REBUILD": "1", **{f"SPOTTER_{setting.upper()}": writer for setting in WRITERS}}


def name_problem(writer) -> str | None:
    """Why the name cannot be a writer's, or None. The settings must read it back from the variables as it was given."""
    if (not writer or writer == "legacy" or len(writer) > 64 or not (writer.isascii() and writer.isprintable())
            or load_settings(variables(writer)).weight_writer != writer):
        return "A writer's name is 1 to 64 plain characters, with no space at either end, and not the word legacy."
    return None


def _floors(found) -> list[str]:
    return ["Floors, the highest id each kind is known to have used:", *(f"     {kind} {top}" for kind, top in
                                                                found.floors.items())]


def _again(app_role, not_ours, new_after=None) -> str:
    """The flags of this call, for the command the next step names."""
    return "".join(f" {flag} {value}" for flag, value in (
        ("--app-role", app_role), ("--not-ours", not_ours), ("--new-after", new_after)) if value)


def _said(conditions) -> list[str]:
    """A line for each condition with yes or no, and its facts under it."""
    return [line for condition in conditions for line in (f"{'yes' if condition.ok else 'no':<4} {condition.says}.",
                                                          *(f"       {fact}" for fact in condition.lines))]


def report(found) -> list[str]:
    """The database, the conditions, and the numbers it gave when nothing has switched."""
    numbers = [*_floors(found), *found.accounts] if found.floors and not found.rows else []
    return [found.where, *_said(found.conditions), *numbers]


def _start_with(writer) -> list[str]:
    return ["Set these 7 variables on the site:",
            *(f"     {name}={value}" for name, value in variables(writer).items())]


def _next(found, flags) -> str:
    if _began_before(found):
        return ("Next: stop here. This database was moved without that number, or is not the new one: old numbers may "
                "name something in it. A move onto a new database starts from an empty one.")
    if found.moved_to is not None:
        return f"Next: nothing to move. Every kind has switched already, to {found.moved_to}."
    if found.rows:
        return ("Next: stop here. Only some kinds have switched, or not all to one writer. This command never leaves "
                "that state and does not finish it: a person looks first.")
    if found.ready:
        return f"Next: python -m app.move move --writer NAME{flags}"
    return "Next: put right each condition that says no, then run check again."


# ---------------------------------------------------------------- the two actions

def check(engine, *, app_role=None, not_ours=None, new_after=None) -> tuple[int, list[str]]:
    """(exit status, the lines to print). Changes nothing."""
    with _reading(engine) as c:
        found = look(c, app_role=app_role, not_ours=not_ours, new_after=new_after)
    return (DONE if found.ready else REFUSED,
            [*report(found), _next(found, _again(app_role, not_ours, new_after))])


def _began_before(found) -> bool:
    return any(condition.says == BEGAN and not condition.ok for condition in found.conditions)


def _cannot(found, writer, flags) -> tuple[int, list[str]]:
    """The answer when a look says no move can run: already made by this writer, or a refusal."""
    if found.moved_to == writer and not _began_before(found):
        wrong = [condition for condition in found.conditions if not condition.ok and condition.says != UNMOVED]
        return DONE, ["The move was already made, by this writer. Nothing changed.", found.where,
                      *(["This does not hold now:", *_said(wrong)] if wrong else []), *_start_with(writer)]
    return REFUSED, [*report(found), _next(found, flags), "Nothing was moved."]


def move(engine, *, writer, app_role=None, not_ours=None, new_after=None) -> tuple[int, list[str]]:
    """All six areas to this writer in one transaction, or none. (exit status, the lines to print)."""
    problem = name_problem(writer)
    if problem:
        return REFUSED, [problem, "Nothing was moved."]
    flags = _again(app_role, not_ours, new_after)
    with _reading(engine) as c:  # first without a lock, so a call that cannot run holds up nobody
        found = look(c, app_role=app_role, not_ours=not_ours, new_after=new_after)
    if not found.ready:
        return _cannot(found, writer, flags)
    try:
        # A new database's accounts are locked first, as every write of the site locks its account before the stores.
        with weight_store.exclusive(engine, LOCKED if new_after is None else (User.__tablename__, *LOCKED)) as c:
            found = look(c, app_role=app_role, not_ours=not_ours, new_after=new_after)
            if not found.ready:
                raise NotNow(found)
            for area in AREAS:
                weight_store.switch(c, area, writer, {kind: found.floors[kind] for kind in area.old})
            if new_after is not None:
                _begin_after(c, new_after)
            weight_store.verify(c, load_settings(variables(writer)))  # the site's own check at its start
    except NotNow as stopped:
        return _cannot(stopped.found, writer, flags)
    return DONE, [*report(found), "Moved. All 6 areas are on the new stores.", *_start_with(writer),
                  "Then start the site now.",
                  "There is no way back: the old tables take no more entries, and no command undoes this."]


# ---------------------------------------------------------------- the command line

def _number(sent) -> int:
    if not sent.isascii() or not sent.isdigit() or not 1 <= int(sent) <= NEW_MOST:
        raise argparse.ArgumentTypeError(f"a whole number from 1 to {NEW_MOST}")
    return int(sent)


def _arguments(argv):
    parser = argparse.ArgumentParser(prog="python -m app.move", description="Move this database to the new stores.")
    actions = parser.add_subparsers(dest="action", required=True)
    for action, says in (("check", "say whether a move could run now; changes nothing"),
                         ("move", "move all 6 areas, or none; there is no way back")):
        sub = actions.add_parser(action, help=says, description=says)
        if action == "move":
            sub.add_argument("--writer", required=True, metavar="NAME", help="the name the site's settings will give")
        sub.add_argument("--app-role", metavar="NAME", help="PostgreSQL: the role the site signs in with")
        sub.add_argument("--not-ours", metavar="ROLE", help="PostgreSQL: a role whose sessions are not the site's")
        sub.add_argument("--new-after", type=_number, metavar="NUMBER", help="a new database beside an old one: no when it "
                         "holds an account, and every number it gives comes after this one")
    return parser.parse_args(argv)


def _say(lines, file) -> None:
    for line in lines:  # plain characters only, so no console can stop it after the commit
        print(line.encode("ascii", "backslashreplace").decode("ascii"), file=file)


def main(argv=None) -> int:
    given = vars(_arguments(argv))
    action = {"check": check, "move": move}[given.pop("action")]
    try:
        engine = db.get_engine()
        file = engine.url.database if engine.dialect.name == "sqlite" else None
        if file and file != ":memory:" and not Path(file).exists():  # connecting would make an empty one
            _say(["FAILED: there is no such database file. Is DATABASE_URL set?"], sys.stderr)
            return REFUSED
        status, lines = action(engine, **given)
    except db.DatabaseNotConfigured as problem:  # a fixed sentence of Spotter's own
        _say([f"FAILED: {problem}"], sys.stderr)
        return REFUSED
    except weight_store.WrongWriter as problem:  # the same: raised inside the transaction, so nothing is kept
        _say([f"FAILED: {problem} Nothing was moved."], sys.stderr)
        return REFUSED
    except Exception as exc:  # noqa: BLE001 - by its type and frames, never its text, which can hold the address
        said = type(exc.orig).__name__ if isinstance(exc, DBAPIError) and exc.orig is not None else "a fault"
        _say([f"FAILED: {said}.", *calllog.crash_text(exc).splitlines(),
              "A move is kept whole or not at all: python -m app.move check says which."], sys.stderr)
        return REFUSED
    finally:
        db.dispose()
    _say(lines, sys.stdout)
    return status


if __name__ == "__main__":
    sys.exit(main())
