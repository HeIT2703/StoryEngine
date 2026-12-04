"""Build chapter indexes from authored beats and validate before selecting a plan."""

from copy import deepcopy

from .canon import arc_plan, foundation
from .editorial import load_checked, save_checked
from .micro_schemas import reference_decision_schema
from .schemas import validate
from .util import EngineError, digest, dumps

REFERENCE_ROLE = "plan_reference_patch_v2"
REFERENCE_ATTEMPTS = 2


def complete_indexes(chapters, locations, characters):
    chapters = deepcopy(chapters)
    added, missing = [], []
    for chapter in chapters:
        for number, beat in enumerate(chapter["beats"], 1):
            refs = [("location_ids", "location_id", beat["location_id"], locations)]
            refs.extend(("character_ids", f"character_ids[{i}]", cid, characters)
                        for i, cid in enumerate(beat["character_ids"]))
            for field, source, identifier, known in refs:
                entry = {"chapter": chapter["chapter"], "beat": number, "field": f"beats[{number - 1}].{source}",
                         "chapter_field": field, "id": identifier}
                if identifier not in known:
                    missing.append({**entry, "message": "ID is not registered in the plan"})
                elif identifier not in chapter[field]:
                    chapter[field].append(identifier)
                    added.append(entry)
    return chapters, added, missing


def catalogs(blueprint):
    initial = blueprint["initial_state"]
    result = {name: {r["id"]: r for r in rows} for name, rows in (
        ("character", blueprint["characters"]), ("location", blueprint["locations"]),
        ("fact", initial["facts"]), ("item", initial["items"]), ("thread", blueprint.get("threads", [])),
    )}
    result["holder"] = {**result["character"], **result["location"]}
    for shared in result["character"].keys() & result["location"].keys():
        del result["holder"][shared]
    result["holder"]["unowned"] = {"id": "unowned", "meaning": "The source establishes the item has no holder."}
    return result


def reference_report(blueprint):
    registry = catalogs(blueprint)
    issues, subjects = [], {}

    def check(path, value, kind, subject, row, *, may_remove=False):
        if value in registry[kind]:
            return
        subjects.setdefault(subject, row)
        issues.append({
            "path": path, "expected_id": value, "catalog": kind, "source": subject,
            "may_remove": may_remove, "message": f"{path}: {value!r} is not a registered {kind} ID",
        })

    def refs(path, values, kind, subject, row, *, may_remove=False):
        for i, value in enumerate(values):
            check(f"{path}/{i}", value, kind, subject, row, may_remove=may_remove)

    initial = blueprint["initial_state"]
    for i, row in enumerate(initial["characters"]):
        path, name = f"/initial_state/characters/{i}", f"status:{i}"
        check(path + "/character_id", row["character_id"], "character", name, row)
        check(path + "/location_id", row["location_id"], "location", name, row)
    for i, row in enumerate(initial["items"]):
        check(f"/initial_state/items/{i}/owner_id", row["owner_id"], "holder", f"item:{row['id']}", row)
    for i, row in enumerate(initial["knowledge"]):
        path, name = f"/initial_state/knowledge/{i}", f"knowledge:{row['character_id']}"
        check(path + "/character_id", row["character_id"], "character", name, row)
        refs(path + "/fact_ids", row["fact_ids"], "fact", name, row, may_remove=True)
    refs("/initial_state/audience_known", initial["audience_known"], "fact", "audience:initial",
         initial["audience_known"], may_remove=True)
    for i, chapter in enumerate(blueprint.get("chapters", [])):
        path, name = f"/chapters/{i}", f"chapter:{chapter['chapter']}"
        for kind in ("character", "location", "thread"):
            field = f"{kind}_ids"
            refs(f"{path}/{field}", chapter[field], kind, name, chapter)
        for j, beat in enumerate(chapter["beats"]):
            prefix = f"{path}/beats/{j}"
            check(prefix + "/location_id", beat["location_id"], "location", name, chapter)
            refs(prefix + "/character_ids", beat["character_ids"], "character", name, chapter)
    return issues, subjects


def inspect_world(world, config):
    errors, _ = reference_report(world)
    try:
        validate("world_and_cast", world)
        state = foundation({**world, "threads": [], "chapters": []}, {**config, "total_chapters": 0})
    except EngineError as exc:
        if exc.code not in {"CANON", "MODEL_SCHEMA"}:
            raise
        state = None
        errors.append({"message": str(exc)})
    return world, state, [], errors


def inspect(blueprint, config):
    locations = {row["id"] for row in blueprint["locations"]}
    characters = {row["id"] for row in blueprint["characters"]}
    chapters, added, _ = complete_indexes(blueprint["chapters"], locations, characters)
    candidate = {**blueprint, "chapters": chapters}
    errors, _ = reference_report(candidate)
    try:
        validate("chapter_roadmap", {"chapters": chapters, "threads": blueprint["threads"]})
        state = foundation(candidate, config)
    except EngineError as exc:
        if exc.code not in {"CANON", "MODEL_SCHEMA"}:
            raise
        state = None
        errors.append({"message": str(exc)})
    return candidate, state, added, errors


def inspect_arc(before, value, first, last):
    chapters, added, errors = complete_indexes(value["chapters"], before["world"]["locations"], before["characters"])
    if errors:
        raise EngineError("MODEL_SCHEMA", dumps(errors).strip())
    arc = {"chapters": chapters}
    validate("micro_arc", arc)
    try:
        return arc_plan(before, arc, first, last), added
    except EngineError as exc:
        if exc.code != "CANON":
            raise
        raise EngineError("MODEL_SCHEMA", str(exc)) from exc


def repair_context(candidate):
    issues, subjects = reference_report(candidate)
    registry = catalogs(candidate)
    sources = dict(subjects)
    for issue in issues:
        kind = issue["catalog"]
        wrong = issue["expected_id"]
        related = {issue["source"]}
        for other, rows in registry.items():
            if wrong in rows and other != kind:
                name = f"{other}:{wrong}"
                sources[name] = rows[wrong]
                related.add(name)
        if issue["may_remove"]:
            subject = subjects[issue["source"]]
            known = subject["fact_ids"] if isinstance(subject, dict) else subject
            related.update(f"fact:{ref}" for ref in known if ref in registry["fact"])
        issue["related_sources"] = sorted(related)
    options = {}
    for kind in sorted({issue["catalog"] for issue in issues}):
        rows = registry[kind]
        # An invalid holder ID establishes no ownerless state. Only offer actual
        # registered holders; a reviewer can leave an ambiguous item unresolved.
        ids = sorted(key for key in rows if kind != "holder" or key != "unowned")
        options[kind] = {}
        for index, key in enumerate(ids, 1):
            source = f"{kind}:{key}"
            sources[source] = rows[key]
            options[kind][f"C{index:02}"] = {"id": key, "source": source}
    evidence_ids = {name: f"E{i:02}" for i, name in enumerate(sorted(sources), 1)}
    evidence = {evidence_ids[name]: {"source": name, "record": row} for name, row in sources.items()}
    cases = {}
    for index, issue in enumerate(issues, 1):
        cases[f"R{index:02}"] = {
            **issue, "related_sources": [evidence_ids[name] for name in issue["related_sources"]],
            "source": evidence_ids[issue["source"]],
        }
    for choices in options.values():
        for choice in choices.values():
            choice["source"] = evidence_ids[choice["source"]]
    return {"reference_issues": cases, "choices": options, "evidence": evidence}


def decision_packet(context, confirmed):
    cases = {key: issue for key, issue in context["reference_issues"].items() if key not in confirmed}
    choices = {kind: context["choices"][kind] for kind in sorted({issue["catalog"] for issue in cases.values()})}
    evidence_ids = {key for issue in cases.values() for key in issue["related_sources"]}
    evidence_ids.update(choice["source"] for group in choices.values() for choice in group.values())
    return {
        "reference_issues": cases, "choices": choices,
        "evidence": {key: context["evidence"][key] for key in sorted(evidence_ids)},
    }


def resolve_decisions(response, packet):
    validate(REFERENCE_ROLE, response, schema=reference_decision_schema(packet))
    changes, errors = {}, []
    for key, decision in response["decisions"].items():
        issue = packet["reference_issues"][key]
        choice, citation = decision["choice"], decision["evidence"]
        replacement = packet["choices"][issue["catalog"]].get(choice)
        allowed = set(issue["related_sources"])
        if replacement:
            allowed.add(replacement["source"])
        if choice == "unresolved" or citation not in allowed:
            detail = ("reviewer found insufficient evidence" if choice == "unresolved"
                      else "choose evidence for this issue or for the selected replacement")
            errors.append({"issue": key, "message": f"{issue['path']}: {detail}"})
            continue
        changes[key] = {
            "path": issue["path"], "expected_id": issue["expected_id"],
            "action": "replace" if replacement else "remove",
            "replacement_id": replacement["id"] if replacement else None,
            "evidence": packet["evidence"][citation], "reason": decision["reason"],
        }
    return changes, errors


def apply_reference_changes(candidate, changes):

    def path_key(op):
        parent, _, field = op["path"].rpartition("/")
        return parent, int(field) if field.isdigit() else -1

    result = deepcopy(candidate)
    for op in sorted(changes, key=path_key, reverse=True):
        *parents, field = op["path"][1:].split("/")
        container = result
        for part in parents:
            container = container[int(part) if isinstance(container, list) else part]
        key = int(field) if isinstance(container, list) else field
        if container[key] != op["expected_id"]:
            raise EngineError("CORRUPT", f"Source changed at confirmed plan reference {op['path']}")
        if op["action"] == "remove":
            del container[key]
        else:
            container[key] = op["replacement_id"]
    return result


def repair_data(engine, root, candidate, config, inspect_candidate, saved_call):
    context = repair_context(candidate)
    if not context["reference_issues"]:
        return None, [], inspect_candidate(candidate, config)[3], []
    source_hash = digest(dumps(candidate))
    journal_path = root / "reference_repairs" / f"{source_hash}.json"
    journal = load_checked(journal_path)
    if journal is None:
        journal = {"cycles": []}
    cycle = journal["cycles"][-1] if journal["cycles"] else None
    attempts = cycle["attempts"] if cycle else []
    if attempts and attempts[-1]["accepted"]:
        repaired, state, added, errors = inspect_candidate(attempts[-1]["accepted"], config)
        return repaired if state is not None and not errors else None, added, errors, attempts
    same_contract = cycle is not None and cycle.get("role") == REFERENCE_ROLE
    if not same_contract or (len(attempts) >= REFERENCE_ATTEMPTS and engine.epoch > cycle["epoch"]):
        cycle = {"role": REFERENCE_ROLE, "epoch": engine.epoch, "attempts": [],
                 "confirmed": cycle.get("confirmed", {}) if same_contract else {}}
        journal["cycles"].append(cycle)
        save_checked(journal_path, journal)
    attempts, confirmed = cycle["attempts"], cycle["confirmed"]
    for number in range(len(attempts) + 1, REFERENCE_ATTEMPTS + 1):
        packet = decision_packet(context, confirmed)
        engine.progress(f"[plan] repairing reported references {number}/{REFERENCE_ATTEMPTS} "
                        f"({len(packet['reference_issues'])} pending)")
        request = {**packet, "source_sha256": source_hash, "repair_epoch": cycle["epoch"], "attempt": number,
                   "previous_rejection": attempts[-1]["errors"] if attempts else []}
        metadata, normalized, added = None, None, []
        changes = {}
        try:
            patch, metadata = saved_call(engine, REFERENCE_ROLE, request, root)
            changes, errors = resolve_decisions(patch, packet)
            confirmed.update(changes)
            if not errors:
                fixed = apply_reference_changes(candidate, confirmed.values())
                checked, state, added, errors = inspect_candidate(fixed, config)
                if state is not None and not errors:
                    normalized = checked
                else:
                    # A combined plan can still be structurally invalid. Keep
                    # the attempted decisions in the receipt for reconsideration.
                    confirmed.clear()
        except EngineError as exc:
            if exc.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT", "MODEL_OUTPUT_LIMIT"}:
                raise
            errors = [{"code": exc.code, "message": str(exc)}]
        attempts.append({"number": number, "call": metadata, "errors": errors, "accepted": normalized,
                         "index_additions": added, "validated_decisions": changes})
        save_checked(journal_path, journal)
        if normalized is not None:
            return normalized, added, [], attempts
    return None, [], attempts[-1]["errors"], attempts


def read_cached(root, role, context):
    key = digest(dumps({"role": role, "context": context}))
    saved = load_checked(root / "calls" / f"{key}.json")
    return validate(role, saved["value"]) if saved is not None else None


def legacy_last_good(root, base, context, config, spent, apply_patch):
    """Walk only cached legacy calls. Never regenerate an older plan on migration."""
    latest = None
    raw = base
    for index in range(spent + 1):
        candidate, state, _, errors = inspect(raw, config)
        if state is not None and not errors:
            latest = candidate
        if index == spent:
            break
        review = read_cached(root, "plan_review", {"shared_prefix": context, "blueprint": raw})
        if review is None:
            break
        old_errors = []
        try:
            foundation(raw, config)
        except EngineError as exc:
            if exc.code != "CANON":
                raise
            old_errors = [str(exc)]
        patch = read_cached(root, "plan_patch", {"shared_prefix": context, "blueprint": raw, "review": review,
                                                  "state_data_errors": old_errors, "repair_round": index + 1})
        if patch is None:
            break
        raw = apply_patch(raw, patch)
    return latest


def record_candidate(root, receipt):
    key = digest(dumps(receipt))
    path = root / "validation" / f"{key}.json"
    save_checked(path, receipt)
    return path
