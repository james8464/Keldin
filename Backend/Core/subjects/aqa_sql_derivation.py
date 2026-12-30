"""Derive answers to AQA SQL tasks using only printed schema, rows and intent."""

import re
from typing import Any

from Backend.Core.subjects.sql_contracts import (
    SQLSelectIntent,
    SQLSourceContract,
    render_sql_schema,
)

PAPER2_SELECT_CREDIT = (
    "AO2: SESSION holds the activity name while BOOKING records the reservations, so neither table alone supplies both.",
    "AO2: BOOKING.SessionID refers to the key SESSION.SessionID, linking each booking to its own session.",
    "AO2: Count booking rows because a member can make several bookings and each contributes to the total.",
    "AO2: Group by Activity because different sessions can contribute to one activity total.",
    "AO3: Produce the grouped activity counts with a correct join, projection, aggregate and grouping.",
    "AO3: Implement both the minimum of five bookings per group and descending count order.",
)

AQA_SQL_SELECT_WORKLOAD = "aqa-sql-group-count-v1"
AQA_SQL_INSERT_WORKLOAD = "aqa-sql-insert-row-v1"


def derive_sql_statement(
    contract: SQLSourceContract, intent_id: str
) -> tuple[str, str, list[str]]:
    """Construct one bounded answer using only the public schema and intent."""
    intent = contract.intents[intent_id]
    if isinstance(intent, SQLSelectIntent):
        left, right = intent.source_tables
        join = contract.joins[0]
        fields = (
            f"{join.left_table}.{join.left_column}",
            f"{join.right_table}.{join.right_column}",
        )
        statement = (
            f"SELECT {intent.projection_field}, COUNT(*) "
            f"FROM {left} JOIN {right} ON {fields[0]} = {fields[1]} "
            f"GROUP BY {intent.group_field} HAVING COUNT(*) >= {intent.minimum_count} "
            "ORDER BY COUNT(*) DESC;"
        )
        steps = [
            f"SESSION names the activity and BOOKING stores reservations. Join on {fields[0]} = {fields[1]} so each booking uses its referenced session.",
            f"Group by {intent.group_field} to combine multiple sessions of one activity. Count rows because one member can book different sessions.",
            f"Keep groups with at least {intent.minimum_count} bookings after aggregation.",
            "Return each activity and its booking count, sorted by decreasing count.",
        ]
        return AQA_SQL_SELECT_WORKLOAD, statement, steps
    columns = ", ".join(intent.values)
    literals = []
    for literal in intent.values.values():
        if isinstance(literal.value, str):
            literals.append("'" + literal.value.replace("'", "''") + "'")
        else:
            literals.append(str(literal.value))
    statement = (
        f"INSERT INTO {intent.target_table} ({columns}) VALUES ({', '.join(literals)});"
    )
    return (
        AQA_SQL_INSERT_WORKLOAD,
        statement,
        [
            f"Identify {intent.target_table} and map the requested values to {columns}.",
            "Construct one row insertion using an integer identifier and quoted text values.",
        ],
    )


AQA_SQL_NULL_SCOPE = "aqa-sql-null-analysis-v1"
_NULL_TASK = "Identify the error in this SQL condition: Email = NULL."


def solve_sql_null_task(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "sql_normalisation"
        or item.get("subject") != "AQA Computer Science"
        or item.get("prompt") != _NULL_TASK
    ):
        return None
    source = item.get("stimulus") or {}
    contract = SQLSourceContract.model_validate(source.get("sql_contract"), strict=True)
    email_is_nullable = any(
        table.name == "MEMBER"
        and any(column.name == "Email" and column.nullable for column in table.columns)
        for table in contract.tables
    )
    if (
        not email_is_nullable
        or source.get("code") != render_sql_schema(contract)
        or item.get("response_slots")
    ):
        raise ValueError("the NULL analysis requires the printed nullable Email column")
    explanation = "Equality does not test for a missing SQL value. Use Email IS NULL to select null email values."
    return {
        "answer": explanation,
        "mark_points": [explanation],
        "steps": [
            "The equality comparison with NULL cannot identify a missing Email value."
        ],
        "verified_scope": AQA_SQL_NULL_SCOPE,
    }


AQA_SQL_UPDATE_ROWS_SCOPE = "aqa-sql-filter-booking-update-v1"
AQA_SQL_DELETE_ROW_SCOPE = "aqa-sql-filter-booking-delete-v1"
AQA_SQL_WRITE_UPDATE_SCOPE = "aqa-sql-write-booking-update-v1"
AQA_SQL_ANALYSE_DELETE_SCOPE = "aqa-sql-analyse-booking-delete-v1"
AQA_DATABASE_BOOKING_ERD_SCOPE = "aqa-database-booking-erd-v1"
AQA_DATABASE_BOOKING_KEY_SCOPE = "aqa-database-booking-repeat-key-v1"
AQA_DATABASE_NORMALISATION_SCOPE = "aqa-database-normalisation-anomalies-v1"
AQA_DATABASE_REDUNDANT_ACTIVITY_SCOPE = "aqa-database-redundant-activity-v1"
AQA_DATABASE_WORKSHOP_DESIGN_SCOPE = "aqa-database-workshop-design-v1"
AQA_DATABASE_WORKSHOP_CREATE_SCOPE = "aqa-database-workshop-create-v1"
AQA_DATABASE_LOST_UPDATE_SCOPE = "aqa-database-lost-update-v1"
AQA_DATABASE_WRITTEN_SCOPES = (
    AQA_SQL_WRITE_UPDATE_SCOPE,
    AQA_SQL_ANALYSE_DELETE_SCOPE,
    AQA_DATABASE_BOOKING_ERD_SCOPE,
    AQA_DATABASE_BOOKING_KEY_SCOPE,
    AQA_DATABASE_NORMALISATION_SCOPE,
    AQA_DATABASE_REDUNDANT_ACTIVITY_SCOPE,
    AQA_DATABASE_WORKSHOP_DESIGN_SCOPE,
    AQA_DATABASE_WORKSHOP_CREATE_SCOPE,
    AQA_DATABASE_LOST_UPDATE_SCOPE,
)
AQA_SQL_BOOKING_SCOPES = (AQA_SQL_UPDATE_ROWS_SCOPE, AQA_SQL_DELETE_ROW_SCOPE)

_WRITE_UPDATE_TASK = (
    r"Write one UPDATE statement that marks member ([1-9][0-9]{0,8}) as having "
    r"attended session ([1-9][0-9]{0,8})\. Your statement must not change any other booking\."
)
_ANALYSE_DELETE_TASK = (
    r"Describe two errors in this DELETE statement intended to remove only unattended "
    r"bookings for session ([1-9][0-9]{0,8}):\n"
    r"DELETE FROM BOOKING, SESSION WHERE BOOKING.SessionID = \1 OR Attended = FALSE;"
)


def solve_booking_statement(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "sql_normalisation"
        or item.get("subject") != "AQA Computer Science"
    ):
        return None
    prompt = str(item.get("prompt"))
    update = re.fullmatch(_WRITE_UPDATE_TASK, prompt)
    delete = re.fullmatch(_ANALYSE_DELETE_TASK, prompt)
    if update is None and delete is None:
        return None
    source = item.get("stimulus") or {}
    contract = SQLSourceContract.model_validate(source.get("sql_contract"), strict=True)
    booking = next(
        (table for table in contract.tables if table.name == "BOOKING"), None
    )
    if (
        source.get("code") != render_sql_schema(contract)
        or booking is None
        or set(booking.primary_key) != {"MemberID", "SessionID"}
        or not any(column.name == "Attended" for column in booking.columns)
        or item.get("response_slots")
    ):
        raise ValueError(
            "the booking statement requires the printed composite booking key and attendance field"
        )
    if delete is not None:
        steps = [
            "DELETE must target BOOKING only, not two tables.",
            "Use AND, not OR, so both session and attendance restrictions apply.",
        ]
        return {
            "answer": " ".join(steps)
            + f" DELETE FROM BOOKING WHERE SessionID = {delete[1]} AND Attended = FALSE;",
            "mark_points": steps,
            "steps": steps,
            "verified_scope": AQA_SQL_ANALYSE_DELETE_SCOPE,
        }
    assert update is not None
    member, session = update.groups()
    return {
        "answer": f"UPDATE BOOKING SET Attended = TRUE WHERE MemberID = {member} AND SessionID = {session};",
        "mark_points": [
            "UPDATE BOOKING SET Attended = TRUE (or an equivalent valid Boolean value);",
            f"WHERE MemberID = {member} used;",
            f"AND SessionID = {session} used in the same WHERE condition;",
        ],
        "steps": [
            "Set Attended to true in BOOKING.",
            f"Require MemberID = {member} and SessionID = {session} together. The complete composite key can match at most one booking.",
        ],
        "verified_scope": AQA_SQL_WRITE_UPDATE_SCOPE,
    }


_UPDATE_TASK = (
    r"Identify both bookings affected by UPDATE BOOKING SET Attended = TRUE WHERE "
    r"MemberID = ([1-9][0-9]{0,8})\. Give each \(MemberID, SessionID\) pair in "
    r"ascending SessionID order\."
)
_DELETE_TASK = (
    r"Identify the booking removed by DELETE FROM BOOKING WHERE SessionID = "
    r"([1-9][0-9]{0,8}) AND Attended = TRUE\. Give its \(MemberID, SessionID\) pair\."
)

_ERD_TASK = "Draw an entity-relationship diagram for MEMBER, BOOKING and SESSION. Show the minimum and maximum cardinalities at both ends of each relationship."
_BOOKING_KEY_TASK = (
    "Describe the limitation of using the composite primary key (MemberID, SessionID) "
    "when all booking attempts, including cancelled attempts, must be retained."
)
_NORMALISATION_TASK = (
    "Describe two problems that can occur when a database is not fully normalised."
)
_REDUNDANT_ACTIVITY_TASK = (
    "Describe one advantage and one disadvantage of an additional redundant Activity "
    "field in BOOKING when SESSION already stores the activity for each session."
)
AQA_BOOKING_STEM = (
    "The club lists new members and sessions before anyone books. The booking form "
    "requires a valid MemberID and SessionID in single-value fields. Sample pairs "
    "are (1001, 12), (1001, 17) and (1002, 12). Rebooking after cancellation is allowed."
)
_ERD_SCHEMA = (
    "MEMBER(MemberID, FullName)\nSESSION(SessionID, Activity)\n"
    "BOOKING(MemberID, SessionID, Attended)"
)


_BOOKING_ATTEMPTS = re.compile(
    r"Member ([1-9]\d{3}) has made ([2-6]) successive booking attempts for session ([1-9]\d)\. "
    r"Describe why the composite primary key \(MemberID, SessionID\) cannot store this history and how to fix it\."
)
_BOOKING_FIELDS = re.compile(
    r"MEMBER\(MemberID, FullName, (Email|Phone|Postcode)\)\nSESSION\(SessionID, (Venue|Duration|Activity)\)\n"
    r"BOOKING\(MemberID, SessionID, Attended\)"
)
_COPIED_FIELD = re.compile(
    r"Describe one advantage and one disadvantage of an additional redundant (\w+) field "
    r"in BOOKING when (MEMBER|SESSION) already stores this value\."
)


def solve_booking_relationships(item: dict[str, Any]) -> dict[str, Any] | None:
    prompt = item.get("prompt")
    if (
        item.get("kind") != "erd_keys"
        or item.get("subject") != "AQA Computer Science"
        or item.get("response_slots")
    ):
        return None
    if prompt == _NORMALISATION_TASK:
        steps = [
            "An update anomaly leaves different versions of the same repeated fact when only some copies change.",
            "A deletion anomaly loses an unrelated fact when its last combined row is deleted.",
        ]
        return {
            "answer": " ".join(steps),
            "mark_points": [
                "One mark per distinct problem, up to two. Update anomaly: editing only some copies leaves inconsistent facts.",
                "Also credit separately: insertion requires an unrelated fact, deletion loses an unrelated fact, or redundant copies waste storage. Accept other valid problems.",
            ],
            "steps": steps,
            "verified_scope": AQA_DATABASE_NORMALISATION_SCOPE,
        }
    source = item.get("stimulus") or {}
    code = source.get("code")
    fields = _BOOKING_FIELDS.fullmatch(str(code))
    if item.get("context") != AQA_BOOKING_STEM or (code != _ERD_SCHEMA and not fields):
        return None
    if attempt := _BOOKING_ATTEMPTS.fullmatch(str(prompt)):
        member, count, session = attempt.groups()
        points = [
            f"All {count} attempts have key ({member}, {session}), so only one can be stored.",
            "Give each attempt its own BookingID or include an attempt number in the composite key.",
        ]
        return {
            "answer": " ".join(points),
            "mark_points": points,
            "steps": [
                f"Neither the member nor the session changes across the {count} attempts, so the pair is not unique.",
                "An attempt identifier distinguishes the separate bookings.",
            ],
            "verified_scope": AQA_DATABASE_BOOKING_KEY_SCOPE,
        }
    if fields and (copy := _COPIED_FIELD.fullmatch(str(prompt))):
        field, parent = copy.groups()
        if field != fields[1 if parent == "MEMBER" else 2]:
            return None
        points = [
            f"Queries can obtain {field} from BOOKING without joining {parent}. Accept other valid advantages, including retaining the value at booking time if the copy is kept unchanged.",
            f"A change to {field} in {parent} must reach all corresponding bookings or their values may disagree. Accept other valid disadvantages such as extra storage per booking or additional writes to update copies.",
        ]
        return {
            "answer": " ".join(points),
            "mark_points": points,
            "steps": [
                f"Read {field} directly on a booking instead of following the foreign key.",
                f"Each {parent} row can have multiple bookings, so changing the original {field} can leave multiple stale copies.",
            ],
            "verified_scope": AQA_DATABASE_REDUNDANT_ACTIVITY_SCOPE,
        }
    if prompt != _ERD_TASK and (
        code != _ERD_SCHEMA
        or prompt not in (_BOOKING_KEY_TASK, _REDUNDANT_ACTIVITY_TASK)
    ):
        return None
    if prompt == _REDUNDANT_ACTIVITY_TASK:
        steps = [
            "Copying Activity into BOOKING lets a booking query read the activity without joining SESSION.",
            "One activity change must reach all copies for the same session; missed copies would disagree with SESSION.",
        ]
        return {
            "answer": " ".join(steps),
            "mark_points": [
                "Queries about bookings can obtain the activity without joining SESSION.",
                "Changing an activity requires consistent updates to every redundant copy, otherwise conflicting values arise.",
            ],
            "steps": steps,
            "verified_scope": AQA_DATABASE_REDUNDANT_ACTIVITY_SCOPE,
        }
    if prompt == _BOOKING_KEY_TASK:
        steps = [
            "Cancellation and rebooking leave MemberID and SessionID unchanged, so both attempts have the same composite key.",
            "A unique key cannot store both attempts under that pair; identify each attempt separately.",
        ]
        return {
            "answer": " ".join(steps),
            "mark_points": [
                "A second booking by the same member for the same session repeats the key.",
                "It cannot be stored separately; a BookingID or attempt identifier is needed.",
            ],
            "steps": steps,
            "verified_scope": AQA_DATABASE_BOOKING_KEY_SCOPE,
        }
    return {
        "answer": "MEMBER 1..1 — 0..* BOOKING 0..* — 1..1 SESSION",
        "mark_points": [
            "Draw a link in the ERD with MEMBER 1..1 and BOOKING 0..*. Require the connecting line and both ends. Accept equivalent diagram notation.",
            "Draw a link in the ERD with SESSION 1..1 and BOOKING 0..*. Require the connecting line and both ends. Accept equivalent diagram notation.",
        ],
        "steps": [
            "A member can exist before booking and accumulate a history, so zero to many bookings are possible. Each booking identifies one member.",
            "A session starts with no entries and can fill up, so zero to many bookings are possible. Each booking identifies one session.",
        ],
        "verified_scope": AQA_DATABASE_BOOKING_ERD_SCOPE,
    }


AQA_DATABASE_DESIGN_STEM = (
    "A provider keeps one spreadsheet row per workshop on a booking. Its columns are "
    "booking date, places reserved, ClientID, WorkshopID, name and email, Title and RegistrationID. "
    "A RegistrationID identifies a booking made on one date by one client for one or several workshops. "
    "Clients can book again under the same ClientID. The number of places may vary by "
    "registration/workshop pair. WorkshopID is a unique integer and Title is text."
)
_WORKSHOP_DESIGN_TASK = (
    "Develop a fully normalised relational design by giving the three additional relations "
    "needed besides WORKSHOP(WorkshopID, Title). List their attributes, identify primary keys, "
    "and identify foreign keys."
)
_WORKSHOP_CREATE_TASK = (
    r"Write a CREATE TABLE statement for WORKSHOP using the two workshop attributes described above\. "
    r"Choose its primary key, allow text up to ([1-9][0-9]{0,3}) characters and add an integer Capacity\."
)
_LOST_UPDATE_TASK = (
    "Describe how simultaneous updates to the same database record can cause a lost update "
    "when concurrent access is unmanaged."
)


_CLIENT_DESIGN = re.compile(
    r"Develop a fully normalised design with three additional relations besides WORKSHOP\(WorkshopID, Title\)\. "
    r"Include one (Phone|Postcode|Organisation) per client\. List attributes, primary keys and foreign keys\."
)
_CONCURRENT_BOOKINGS = re.compile(
    r"Two concurrent users, A and B, both read ([2-9]\d) places remaining\. A books ([1-9]) and B books ([1-9])\. "
    r"A saves the new count first, then B saves theirs\. Describe the lost update, giving the final and correct counts\."
)
_LEGACY_CONCURRENT_BOOKINGS = re.compile(
    r"Two concurrent users both read ([2-9]\d) places remaining\. One books ([1-9]) and the other books ([1-9])\. "
    r"Each saves a new count, in that order\. Describe the lost update, giving the final and correct counts\."
)


def solve_workshop_database(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "database_extended"
        or item.get("subject") != "AQA Computer Science"
        or item.get("stimulus")
        or item.get("response_slots")
    ):
        return None
    prompt = item.get("prompt")
    client = _CLIENT_DESIGN.fullmatch(str(prompt))
    if (prompt == _WORKSHOP_DESIGN_TASK or client) and item.get(
        "context"
    ) == AQA_DATABASE_DESIGN_STEM:
        # The given unique identifiers determine the entity rows. Places depends
        # on the registration/workshop pair, so it belongs on the linking row.
        points = [
            f"CLIENT(ClientID, Name, Email{', ' + client[1] if client else ''}), primary key ClientID.",
            "REGISTRATION(RegistrationID, ClientID, BookingDate), primary key RegistrationID.",
            "REGISTRATION_LINE(RegistrationID, WorkshopID, Places).",
            "The line relation has composite primary key (RegistrationID, WorkshopID).",
            "REGISTRATION.ClientID references CLIENT. The two REGISTRATION_LINE keys reference REGISTRATION and WORKSHOP respectively.",
        ]
        return {
            "answer": " ".join(points),
            "mark_points": points,
            "steps": [
                "Use ClientID to identify the client facts and RegistrationID to identify the registration facts. A registration's ClientID references CLIENT.",
                "Attach Places to the registration/workshop combination. Use both identifiers as the line key and foreign keys to the parent relations.",
            ],
            "verified_scope": AQA_DATABASE_WORKSHOP_DESIGN_SCOPE,
        }
    if create := re.fullmatch(_WORKSHOP_CREATE_TASK, str(prompt)):
        if item.get("context") != AQA_DATABASE_DESIGN_STEM:
            raise ValueError("Missing workshop attributes for the CREATE TABLE task")
        length = create[1]
        return {
            "answer": f"CREATE TABLE WORKSHOP (WorkshopID INTEGER PRIMARY KEY, Title VARCHAR({length}), Capacity INTEGER);",
            "mark_points": [
                "WorkshopID INTEGER PRIMARY KEY.",
                f"Title VARCHAR({length}) and Capacity INTEGER.",
                "CREATE TABLE WORKSHOP (...) with correct separators and complete syntax.",
            ],
            "steps": [
                "Declare one integer primary key and one integer capacity column.",
                f"Use a variable-length character column limited to {length} characters and put all three definitions inside CREATE TABLE WORKSHOP.",
            ],
            "verified_scope": AQA_DATABASE_WORKSHOP_CREATE_SCOPE,
        }
    if bookings := _CONCURRENT_BOOKINGS.fullmatch(
        str(prompt)
    ) or _LEGACY_CONCURRENT_BOOKINGS.fullmatch(str(prompt)):
        start, first, last = map(int, bookings.groups())
        final = start - last
        points = [
            f"The second write overwrites the first, leaving {final} places because both users read {start}.",
            f"The first booking is lost from the count. The correct number remaining is {final - first}.",
        ]
        return {
            "answer": " ".join(points),
            "mark_points": points,
            "steps": [
                f"The first user writes {start} - {first} = {start - first}. The second user overwrites this with {start} - {last} = {final}.",
                f"Serial updates would deduct both bookings, leaving {start - first - last} places.",
            ],
            "verified_scope": AQA_DATABASE_LOST_UPDATE_SCOPE,
        }
    if prompt == _LOST_UPDATE_TASK:
        steps = [
            "Two users read the same original value and compute different updates.",
            "The later write overwrites the earlier write, losing one user's change.",
        ]
        return {
            "answer": " ".join(steps),
            "mark_points": steps,
            "steps": steps,
            "verified_scope": AQA_DATABASE_LOST_UPDATE_SCOPE,
        }
    return None


def solve_booking_rows(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "sql_normalisation"
        or item.get("subject") != "AQA Computer Science"
    ):
        return None
    prompt = str(item.get("prompt"))
    update = re.fullmatch(_UPDATE_TASK, prompt)
    delete = re.fullmatch(_DELETE_TASK, prompt)
    if update is None and delete is None:
        return None
    stimulus = item.get("stimulus") or {}
    contract = SQLSourceContract.model_validate(
        stimulus.get("sql_contract"), strict=True
    )
    if stimulus.get("code") != render_sql_schema(contract) or not str(
        item.get("context")
    ).endswith("Each SQL statement runs independently on the original supplied rows."):
        raise ValueError("the SQL analysis requires its original printed booking rows")
    sample = next(
        (sample for sample in contract.sample_tables if sample.table == "BOOKING"), None
    )
    if sample is None or sample.columns != ["MemberID", "SessionID", "Attended"]:
        raise ValueError("the printed booking rows lack the required fields")
    if any(
        type(member) is not int
        or type(session) is not int
        or type(attended) is not bool
        for member, session, attended in sample.rows
    ):
        raise ValueError("the printed booking rows have invalid field types")
    if len({(member, session) for member, session, _ in sample.rows}) != len(
        sample.rows
    ):
        raise ValueError("the printed booking rows contain duplicate keys")
    if update is not None:
        scope = AQA_SQL_UPDATE_ROWS_SCOPE
        slots = ["first-booking", "second-booking"]
        number = int(update[1])
        matched = sorted(
            (member, session) for member, session, _ in sample.rows if member == number
        )
        steps = [
            f"Match each BOOKING row whose MemberID is {number} against the WHERE clause.",
            "Return the matching composite keys in ascending SessionID order.",
        ]
    else:
        scope = AQA_SQL_DELETE_ROW_SCOPE
        slots = ["removed-booking"]
        assert delete is not None
        number = int(delete[1])
        matched = [
            (int(member), int(session))
            for member, session, attended in sample.rows
            if session == number and attended is True
        ]
        steps = [
            f"Select the row satisfying both SessionID = {number} and Attended = TRUE, and report its composite key."
        ]
    if item.get("response_slots") != slots or len(matched) != len(slots):
        raise ValueError(
            "the printed booking rows disagree with the requested key slots"
        )
    answer = {
        slot: f"({member}, {session})"
        for slot, (member, session) in zip(slots, matched, strict=True)
    }
    return {
        "answer": answer,
        "mark_points": answer,
        "steps": steps,
        "verified_scope": scope,
    }


def booking_credit_matches(
    scope: str, answers: dict[str, str], points: list[str], closed: Any
) -> bool:
    if scope == AQA_SQL_UPDATE_ROWS_SCOPE:
        labels = {
            "first-booking": "First affected booking",
            "second-booking": "Second affected booking",
        }
    else:
        labels = {"removed-booking": "Removed booking"}
    if (
        set(answers) != set(labels)
        or not isinstance(closed, dict)
        or set(closed) != set(answers)
        or points != [f"{label}: {answers[slot]}." for slot, label in labels.items()]
    ):
        return False
    for slot, answer in answers.items():
        alternatives = closed[slot]
        if not isinstance(alternatives, list) or not alternatives:
            return False
        permitted = {
            answer,
            answer.replace(" ", ""),
            answer[1:-1],
            answer[1:-1].replace(" ", ""),
        }
        if any(
            not isinstance(value, str) or value not in permitted
            for value in alternatives
        ):
            return False
    return True
