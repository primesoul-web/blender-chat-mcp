"""Bounded batch orchestration and tracking of native Blender undo steps."""
import json
import math
import re
import time

import bpy

from .tools import LONG_TOOLS, TOOLS, check_arguments, tool_is_visible, validate

DIRECT_EDITS = {"undo", "redo"}
REFERENCE = re.compile(r"\$(last|[1-9][0-9]?)\.([A-Za-z][A-Za-z_0-9]{0,63})")
LIMIT_BYTES = 30000
BATCH_SECONDS = 14.5


def serialized(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def load_json(source, limit=10000):
    """Parse bounded plain JSON, rejecting duplicate keys and nonfinite values."""
    def pairs(entries):
        result = {}
        for key, value in entries:
            if key in result:
                raise ValueError(f"Duplicate JSON field: {key}.")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError(f"Nonfinite number {value} is not allowed.")

    try:
        result = json.loads(source, parse_constant=invalid, object_pairs_hook=pairs)
    except (RecursionError, ValueError) as exc:
        raise ValueError(f"Invalid JSON: {exc}") from exc

    todo = [(result, 0)]
    count = 0
    while todo:
        value, level = todo.pop()
        count += 1
        if count > limit or level > 15:
            raise ValueError("JSON exceeds the allowed size or nesting depth.")
        if isinstance(value, dict):
            if any(len(k) > 500 or any(ord(c) < 32 for c in k) for k in value):
                raise ValueError("Invalid JSON key.")
            todo.extend((item, level + 1) for item in value.values())
        elif isinstance(value, list):
            todo.extend((item, level + 1) for item in value)
        elif isinstance(value, str) and len(value) > 20000:
            raise ValueError("A JSON string exceeds 20,000 characters.")
        elif type(value) in (int, float) and (abs(value) > 1e100 or not math.isfinite(value)):
            raise ValueError("A JSON number exceeds the allowed finite range.")
    return result


def bounded_page(items, args, key="items", default=25, total=None, budget=LIMIT_BYTES):
    offset, limit = args.get("offset", 0), args.get("limit", default)
    if total is None:
        total = len(items)
        items = items[offset:offset + limit]
    page, size = [], 0
    for item in items:
        item_size = len(serialized(item)) + 1
        if size + item_size > budget:
            if page:
                break
            item = {"warning": "This entry exceeds the response limit."}
            item_size = len(serialized(item)) + 1
        page.append(item)
        size += item_size
    end = offset + len(page)
    return {key: page, "total": total, "next_offset": end if end < total else None}


def _step_template(value, schema, index, path):
    if isinstance(value, str):
        match = REFERENCE.fullmatch(value)
        if match:
            ref = index - 1 if match[1] == "last" else int(match[1])
            if not 1 <= ref < index:
                raise ValueError(f"{path} must reference an earlier step.")
            return True
    kind = schema["type"]
    if kind == "object" and isinstance(value, dict):
        props = schema["properties"]
        if set(value) - props.keys() or set(schema["required"]) - value.keys():
            validate(value, schema, path)
        results = [_step_template(v, props[k], index, f"{path}.{k}") for k, v in value.items()]
        return any(results)
    if kind == "array" and isinstance(value, list) and schema["minItems"] <= len(value) <= schema["maxItems"]:
        results = [_step_template(v, schema["items"], index, f"{path}[{i}]") for i, v in enumerate(value)]
        return any(results)
    validate(value, schema, path)
    return False


def _contains_reference(value):
    if isinstance(value, str):
        return bool(REFERENCE.fullmatch(value))
    if isinstance(value, dict):
        return any(_contains_reference(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_reference(item) for item in value)
    return False


def _resolve(value, index, results):
    if isinstance(value, dict):
        return {key: _resolve(item, index, results) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve(item, index, results) for item in value]
    if isinstance(value, str):
        reference = REFERENCE.fullmatch(value)
        if reference:
            origin = index - 1 if reference[1] == "last" else int(reference[1])
            source = results.get(origin, {})
            if reference[2] not in source:
                raise ValueError(f"{value} is unavailable. Ensure the earlier step succeeded and returned that key.")
            return source[reference[2]]
    return value


def prepare_batch(context, args):
    from . import runtime
    from .scene import FILE_WRITE_TOOLS, authorize

    blocked = LONG_TOOLS | FILE_WRITE_TOOLS | DIRECT_EDITS | {"batch", "get_job_result"}
    plans = []
    for index, step in enumerate(args["steps"], 1):
        name = step["tool"]
        try:
            if name not in TOOLS or name in blocked:
                raise ValueError(f"{name} is unavailable inside batch.")
            if not tool_is_visible(name, runtime.profile):
                raise ValueError(f"{name} is not in the active Tool Set; ask the user to switch it in Blender.")
            arguments = load_json(step["arguments_json"], 25000)
            if not isinstance(arguments, dict):
                raise ValueError("arguments_json must decode to an object.")
            references = _step_template(arguments, TOOLS[name]["inputSchema"], index, "arguments")
            # These checks depend on presence or values, in addition to the flat schema.
            if not references:
                check_arguments(name, arguments)
            else:
                from .tools import check_combinations
                static_geometry = all(not _contains_reference(arguments.get(field)) for field in ("vertices", "faces"))
                check_combinations(name, arguments, check_geometry=static_geometry)
            authorize(context, name, arguments, runtime.allow_edits, runtime.allow_deletion,
                      runtime.allow_file_writes, preflight=True)
            plans.append((name, arguments))
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Batch preflight failed at step {index} ({name}): {exc}") from exc
    return plans


def batch(context, args):
    from . import runtime
    from .scene import perform
    plans = prepare_batch(context, args)
    if args.get("dry_run"):
        return {"status": "preflight_passed", "steps": len(plans), "failed_step": None}

    remaining = runtime.request_deadline - time.time() - 2 if runtime.request_deadline else BATCH_SECONDS
    deadline = time.monotonic() + min(BATCH_SECONDS, max(0, remaining))
    output, results = [], {}
    failed, resume = None, None
    for index, (name, template) in enumerate(plans, 1):
        if time.monotonic() >= deadline:
            resume = index
            break
        row = {"step": index, "tool": name}
        try:
            arguments = _resolve(template, index, results)
            result = perform(context, name, arguments, runtime.allow_edits,
                             runtime.allow_deletion, runtime.allow_file_writes)
            results[index] = result
            row.update(status="ok", result=result if len(serialized(result)) <= 950 else {
                "omitted": "Result exceeds the batch display limit.",
                **{key: result[key] for key in ("name", "type") if key in result},
            })
        except (ValueError, RuntimeError, TypeError, OSError, AttributeError, ReferenceError) as exc:
            failed = index if failed is None else failed
            row.update(status="error", error=str(exc)[:400])
            if args.get("on_error", "STOP") == "STOP":
                output.append(row)
                break
        output.append(row)
    status = "partial" if failed or resume else "complete"
    response = {"status": status, "steps": output, "failed_step": failed}
    if resume:
        response["resume_from"] = resume
    if status == "partial" and output:
        response["warning"] = "Completed edits remain in the scene. One undo reverts this batch."
    return response


class UndoJournal:
    """Track the bridge's part of Blender's native undo stack."""
    def __init__(self):
        self.clear()

    def clear(self):
        self.undo = []
        self.redo = []
        self.current = None
        self.operating = False
        self.checkpoint = None

    def needs_checkpoint(self, before):
        return (not self.undo or before != self.current) and self.checkpoint != before

    def record(self, name, before, after):
        # Keep a barrier if an edit by the user is between two bridge calls.
        barrier = bool(self.undo) and self.current != before
        self.undo.append({"tool": name, "before": before, "after": after, "barrier": barrier})
        self.undo = self.undo[-100:]
        self.redo.clear()
        self.current = after
        self.checkpoint = None

    def transfer(self, context, args, backward):
        from . import runtime
        from .awareness import clear_snapshots, scene_signature
        from .scripting import review

        source, target = (self.undo, self.redo) if backward else (self.redo, self.undo)
        tool = "undo" if backward else "redo"
        count = args.get("steps", 1)
        force = args.get("force", False)
        if len(source) < count:
            raise ValueError(f"Only {len(source)} Chat MCP {tool} step(s) are tracked.")
        if context.window is None or not context.preferences.edit.use_global_undo:
            raise ValueError("Enable Global Undo and open a Blender window to use Chat MCP history.")

        signature = scene_signature(context)
        if not force and (signature is None or signature != self.current):
            raise ValueError("The scene changed outside Chat MCP or could not be verified. Review Undo History before using force=true.")
        pending = source[-count:][::-1]
        crossings = pending[:-1] if backward else []
        if not force and any(entry["barrier"] for entry in crossings):
            raise ValueError("The request would cross an intervening edit outside Chat MCP. Use fewer steps or review force=true.")

        operation = bpy.ops.ed.undo if backward else bpy.ops.ed.redo
        if not operation.poll():
            raise ValueError(f"Blender cannot {tool} in the current context.")
        before = {obj.name for obj in context.scene.objects}
        review.cancel()
        runtime.finish_sequence("Blender undo history changed.")
        self.operating = True
        completed = []
        warning = None
        try:
            for entry in pending:
                if not operation.poll() or "FINISHED" not in operation():
                    warning = f"Blender stopped after {len(completed)} {tool} step(s)."
                    break
                source.pop()
                target.append(entry)
                completed.append(entry["tool"])
                current = scene_signature(context)
                self.current = current
                expected = entry["before" if backward else "after"]
                if current != expected and not force:
                    # Blender consumed a native step that the journal cannot identify.
                    self.undo.clear()
                    self.redo.clear()
                    warning = "Blender restored a different state than expected. Tracked history was cleared."
                    break
                if backward and entry["barrier"]:
                    # The next native step belongs to the artist.
                    self.undo.clear()
                    break
        finally:
            self.operating = False
            clear_snapshots()
        after = {obj.name for obj in context.scene.objects}
        return {"tools": completed, "appeared": sorted(after - before)[:100],
                "disappeared": sorted(before - after)[:100],
                "appeared_count": len(after - before), "disappeared_count": len(before - after),
                **({"warning": warning} if warning else {})}


JOURNAL = UndoJournal()


def undo(context, args):
    return JOURNAL.transfer(context, args, True)


def redo(context, args):
    return JOURNAL.transfer(context, args, False)


def undo_history(context, args):
    from .awareness import scene_signature
    undo_count, redo_count = len(JOURNAL.undo), len(JOURNAL.redo)
    entries = [{"direction": direction, "tool": entry["tool"], "manual_boundary": entry["barrier"]}
               for direction, group in (("undo", JOURNAL.undo), ("redo", JOURNAL.redo)) for entry in reversed(group)]
    current = scene_signature(context)
    return {**bounded_page(entries, args), "undo_count": undo_count, "redo_count": redo_count,
            "matches_scene": current is not None and JOURNAL.current == current}


OPERATIONS = {fn.__name__: fn for fn in (batch, undo, redo, undo_history)}
