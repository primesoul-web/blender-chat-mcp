"""Group placement in Z-up world space and camera composition using evaluated bounds."""
import math

from mathutils import Euler, Matrix, Vector

from .scene import get_editable_object, get_object
from .transactions import bounded_page

AXIS = {"X": 0, "Y": 1, "Z": 2}
RELATION = {"ON_TOP": (2, 1), "BELOW": (2, -1), "LEFT": (0, -1),
            "RIGHT": (0, 1), "FRONT": (1, -1), "BEHIND": (1, 1)}
EPSILON = 1e-5


def _objects(context, names, editable=False):
    resolve = get_editable_object if editable else get_object
    return [resolve(context.scene, name) for name in dict.fromkeys(names)]


def bounds_corners(obj, graph):
    evaluated = obj.evaluated_get(graph)
    corners = list(evaluated.bound_box)
    if all(tuple(v) == (-1, -1, -1) for v in corners):
        world = [evaluated.matrix_world.translation.copy()]
    else:
        world = [evaluated.matrix_world @ Vector(v) for v in corners]
    if any(not math.isfinite(value) for corner in world for value in corner):
        raise ValueError(f"{obj.name} has nonfinite evaluated bounds.")
    return world


def bounds(points):
    return (Vector(tuple(min(p[i] for p in points) for i in range(3))),
            Vector(tuple(max(p[i] for p in points) for i in range(3))))


def points_for(context, objects):
    context.view_layer.update()
    graph = context.evaluated_depsgraph_get()
    return [point for obj in objects for point in bounds_corners(obj, graph)]


def _roots(objects):
    chosen = set(objects)
    roots, skipped = [], []
    for obj in objects:
        parent = obj.parent
        while parent is not None and parent not in chosen:
            parent = parent.parent
        if parent is None:
            roots.append(obj)
        else:
            skipped.append(obj.name)
    return roots, skipped


def _apply(context, matrices, skipped=()):
    original = {obj: obj.matrix_world.copy() for obj in matrices}
    try:
        for obj, matrix in matrices.items():
            obj.matrix_world = matrix
        context.view_layer.update()
    except Exception:
        for obj, original_matrix in original.items():
            obj.matrix_world = original_matrix
        context.view_layer.update()
        raise
    warnings = [obj.name for obj, matrix in matrices.items()
                if any(abs(a - b) > 0.001 for ar, br in zip(obj.matrix_world, matrix) for a, b in zip(ar, br))]
    return {"objects": [{"name": obj.name, "before": [list(row) for row in original[obj]],
                         "after": [list(row) for row in obj.matrix_world]} for obj in matrices],
            "skipped": list(skipped),
            **({"warnings": ["Blender constraints or shear affected: " + ", ".join(warnings)]} if warnings else {})}


def _move(context, objects, delta, skipped=()):
    matrices = {}
    for obj in objects:
        matrix = obj.matrix_world.copy()
        matrix.translation += delta[obj]
        matrices[obj] = matrix
    return _apply(context, matrices, skipped)


def _anchor(lo, hi, mode):
    return lo if mode == "MIN" else hi if mode == "MAX" else (lo + hi) * .5


def place_relative(context, args):
    objects = _objects(context, args["names"], True)
    target = get_object(context.scene, args["target"])
    if target in objects:
        raise ValueError("The reference target cannot also be moved.")
    roots, skipped = _roots(objects)
    parent = target.parent
    while parent:
        if parent in roots:
            raise ValueError("The reference target is a descendant of an object being moved.")
        parent = parent.parent
    lo, hi = bounds(points_for(context, objects))
    target_lo, target_hi = bounds(points_for(context, [target]))
    axis, direction = RELATION[args["relation"]]
    shift = Vector((0, 0, 0))
    gap = args.get("gap", 0)
    shift[axis] = target_hi[axis] - lo[axis] + gap if direction > 0 else target_lo[axis] - hi[axis] - gap
    for index, key in enumerate(("align_x", "align_y", "align_z")):
        if index == axis:
            continue
        align = args.get(key, "CENTER")
        if align != "KEEP":
            shift[index] = (_anchor(target_lo[index], target_hi[index], align)
                            - _anchor(lo[index], hi[index], align))
    return {"target": target.name, "translation": list(shift),
            **_move(context, roots, {obj: shift for obj in roots}, skipped)}


def _axis_bounds(context, objects, axis):
    context.view_layer.update()
    graph = context.evaluated_depsgraph_get()
    projections = {}
    for obj in objects:
        coordinates = [point[axis] for point in bounds_corners(obj, graph)]
        projections[obj] = (min(coordinates), max(coordinates))
    return projections


def align_objects(context, args):
    objects = _objects(context, args["names"], True)
    axis, mode, ref = AXIS[args["axis"]], args["mode"], args.get("reference", "FIRST")
    roots, skipped = _roots(objects)
    projections = _axis_bounds(context, objects, axis)
    if ref == "VALUE":
        if "value" not in args:
            raise ValueError("VALUE reference requires value.")
        reference = args["value"]
    else:
        obj = context.view_layer.objects.active if ref == "ACTIVE" else objects[-1 if ref == "LAST" else 0]
        if obj is None:
            raise ValueError("The active view layer has no active object.")
        if obj not in projections:
            projections.update(_axis_bounds(context, [obj], axis))
        reference = _anchor(*projections[obj], mode)
    delta = {obj: Vector(tuple(reference - _anchor(*projections[obj], mode) if i == axis else 0
                               for i in range(3))) for obj in roots}
    return {"reference": reference, **_move(context, roots, delta, skipped)}


def distribute_objects(context, args):
    roots, skipped = _roots(_objects(context, args["names"], True))
    if len(roots) < 3:
        raise ValueError("Choose at least three independent objects to distribute.")
    axis = AXIS[args["axis"]]
    projections = _axis_bounds(context, roots, axis)
    roots.sort(key=lambda obj: (sum(projections[obj]) * .5, obj.name))
    left, right = projections[roots[0]], projections[roots[-1]]
    centers = args["mode"] == "EVEN_CENTER"
    delta, warning = {}, None
    if centers:
        position = sum(left) * .5
        gap = (sum(right) * .5 - position) / (len(roots) - 1)
    else:
        position = left[0]
        gap = ((right[1] - position) - sum(hi - lo for lo, hi in projections.values())) / (len(roots) - 1)
        if gap < 0:
            warning = "Objects exceed the endpoint span, so the equal gaps overlap."
    for obj in roots:
        lo, hi = projections[obj]
        displacement = position - ((lo + hi) * .5 if centers else lo)
        delta[obj] = Vector(tuple(displacement if i == axis else 0 for i in range(3)))
        position += gap if centers else hi - lo + gap
    result = {"spacing": gap, **_move(context, roots, delta, skipped)}
    if warning:
        result.setdefault("warnings", []).append(warning)
    return result


def transform_objects(context, args):
    if not {"translate", "rotate_degrees", "scale"}.intersection(args):
        raise ValueError("Provide translate, rotate_degrees or scale.")
    objects = _objects(context, args["names"], True)
    roots, skipped = _roots(objects)
    context.view_layer.update()
    kind = args.get("pivot", "GROUP_CENTER")
    if kind == "GROUP_CENTER":
        lo, hi = bounds(points_for(context, objects))
        pivot = (lo + hi) * .5
    elif kind == "POINT":
        if "point" not in args:
            raise ValueError("POINT pivot requires point.")
        pivot = Vector(args["point"])
    elif kind == "OBJECT":
        if "pivot_object" not in args:
            raise ValueError("OBJECT pivot requires pivot_object.")
        pivot = get_object(context.scene, args["pivot_object"]).matrix_world.translation.copy()
    else:
        pivot = Vector((0, 0, 0))
    translate = Vector(args.get("translate", (0, 0, 0)))
    rotate = Euler(tuple(math.radians(v) for v in args.get("rotate_degrees", (0, 0, 0))), "XYZ").to_matrix()
    scale = Matrix.Diagonal(Vector(args.get("scale", (1, 1, 1))))
    local = args.get("space") == "LOCAL"
    matrices = {}
    for obj in roots:
        axes = obj.matrix_world.to_quaternion().to_matrix() if local else Matrix.Identity(3)
        operation = (axes @ rotate @ scale @ axes.transposed()).to_4x4()
        matrices[obj] = Matrix.Translation(pivot + axes @ translate) @ operation @ Matrix.Translation(-pivot) @ obj.matrix_world
    return {"pivot": list(pivot), **_apply(context, matrices, skipped)}


def _camera(context, name, edit=False):
    camera = (get_editable_object if edit else get_object)(context.scene, name) if name else context.scene.camera
    if not camera or camera.type != "CAMERA":
        raise ValueError("Choose an existing camera or set an active scene camera.")
    if edit and (camera.library or camera.override_library):
        raise ValueError("Choose a local, editable camera.")
    if camera.data.type not in {"PERSP", "ORTHO"}:
        raise ValueError("Camera bounds require a perspective or orthographic camera.")
    return camera


def _gate(scene, camera, margin=0):
    corners = camera.data.view_frame(scene=scene)
    perspective = camera.data.type == "PERSP"
    x, y = ([point[i] / (-point.z if perspective else 1) for point in corners] for i in (0, 1))
    gate = []
    for coords in (x, y):
        a, b = min(coords), max(coords)
        pad = (b - a) * margin
        gate.append((a + pad, b - pad))
    return gate


def _limits(points, distance, gate, perspective):
    result = []
    for axis, (lo, hi) in enumerate(gate):
        values = [(p[axis] - hi * (distance - p.z if perspective else 1),
                   p[axis] - lo * (distance - p.z if perspective else 1)) for p in points]
        result.append((max(a for a, _ in values), min(b for _, b in values)))
    return result


def _window_fits(window):
    return all(lo <= hi + 1e-7 for lo, hi in window)


def _clip_range(data, points):
    return max(p.z for p in points) + data.clip_start * 1.01, min(p.z for p in points) + data.clip_end * .999


def _maximize_zoom(points, gate, perspective, initial, hard_min, hard_max):
    low, high = hard_min, hard_max
    for p in points:
        for axis, (left, right) in enumerate(gate):
            coordinate = p[axis] / (-p.z if perspective else 1)
            if abs(coordinate) < 1e-10:
                if not left <= 0 <= right:
                    return None
                continue
            a, b = initial * left / coordinate, initial * right / coordinate
            low, high = max(low, min(a, b)), min(high, max(a, b))
    if low > high:
        return None
    return max(low, high * .99999)


def camera_frame_objects(context, args):
    camera = _camera(context, args.get("camera"), True)
    objects = _objects(context, args["names"])
    if camera in objects:
        raise ValueError("The camera cannot frame itself.")
    for obj in objects:
        parent = obj.parent
        while parent:
            if parent == camera:
                raise ValueError("Framing a descendant of the camera would also move the target.")
            parent = parent.parent
    world = points_for(context, objects)
    low, high = bounds(world)
    center = (low + high) * .5
    original = camera.matrix_world.copy()
    rotation = original.to_quaternion()
    local = rotation.inverted()
    data = camera.data
    perspective = data.type == "PERSP"
    key = "lens" if perspective else "ortho_scale"
    old_setting = getattr(data, key)
    margin = args.get("margin", .08)
    mode = args.get("adjust", "MOVE")
    gate = _gate(context.scene, camera, margin)
    requested = old_setting
    matrix = original.copy()
    if mode == "LENS":
        points = [local @ (point - original.translation) for point in world]
        if any(not data.clip_start < -p.z < data.clip_end for p in points):
            raise ValueError("Some bounds are behind the camera or outside its clipping range. Use MOVE.")
        prop = data.bl_rna.properties[key]
        if perspective:
            requested = _maximize_zoom(points, gate, True, old_setting, prop.hard_min, min(10000, prop.hard_max))
        else:
            zoom = _maximize_zoom(points, gate, False, 1 / old_setting,
                                  1 / min(100000, prop.hard_max), 1 / max(.0001, prop.hard_min))
            requested = 1 / zoom if zoom else None
        if requested is None:
            raise ValueError("The lens cannot fit these bounds from the current camera position. Use MOVE.")
    else:
        points = [local @ (point - center) for point in world]
        near, far = _clip_range(data, points)
        if near >= far:
            raise ValueError("Object bounds exceed the camera clipping range.")
        if perspective:
            if not _window_fits(_limits(points, far, gate, True)):
                raise ValueError("The camera clipping range or lens prevents a fit.")
            for _ in range(38):
                sample = (near + far) * .5
                if _window_fits(_limits(points, sample, gate, True)):
                    far = sample
                else:
                    near = sample
            distance = far + max(1e-5, far * 1e-5)
        else:
            distance = min(far, max(near, (local @ (original.translation - center)).z))
            needed = max((max(p[i] for p in points) - min(p[i] for p in points)) / (b - a)
                         for i, (a, b) in enumerate(gate))
            factor = max(1e-4, needed * 1.00002) if needed else 1
            requested = max(.0001, old_setting * factor)
            gate = [(a * requested / old_setting, b * requested / old_setting) for a, b in gate]
        location = [sum(interval) * .5 for interval in _limits(points, distance, gate, perspective)]
        matrix.translation = center + rotation @ Vector((*location, distance))
    if requested != old_setting and (data.library or data.override_library or data.users > 1):
        raise ValueError("Lens changes require a local camera datablock used by one object.")
    try:
        if requested != old_setting:
            setattr(data, key, requested)
        if mode == "MOVE":
            camera.matrix_world = matrix
        context.view_layer.update()
        graph = context.evaluated_depsgraph_get()
        evaluated = camera.evaluated_get(graph)
        camera_rotation = evaluated.matrix_world.to_quaternion().inverted()
        actual_points = [camera_rotation @ (point - evaluated.matrix_world.translation) for point in world]
        valid_gate = _gate(context.scene, evaluated, margin)
        for p in actual_points:
            depth = -p.z
            scale = depth if perspective else 1
            if not (data.clip_start - EPSILON <= depth <= data.clip_end + EPSILON
                    and all(a - EPSILON <= p[i] / scale <= b + EPSILON for i, (a, b) in enumerate(valid_gate))):
                raise ValueError("Blender could not fit the bounds; check camera constraints and clipping.")
    except Exception:
        if requested != old_setting:
            setattr(data, key, old_setting)
        if mode == "MOVE":
            camera.matrix_world = original
        context.view_layer.update()
        raise
    return {"name": camera.name, "adjust": mode, key: {"before": old_setting, "after": getattr(data, key)},
            "location": {"before": list(original.translation), "after": list(camera.matrix_world.translation)},
            "margin": margin, "objects": [obj.name for obj in objects]}


def _project(points, camera, gate):
    near, far = camera.data.clip_start, camera.data.clip_end
    depths = [-p.z for p in points]
    if max(depths) <= 0:
        return "BEHIND", None, 0
    if max(depths) < near or min(depths) > far:
        return "OUTSIDE", None, 0
    clipped = [p for p in points if near <= -p.z <= far]
    if len(points) == 8:
        # Blender's bound_box has an unexposed ordering. Clip its convex hull using all vertex pairs.
        for i, a in enumerate(points):
            for b in points[i + 1:]:
                for plane in (-near, -far):
                    if min(a.z, b.z) < plane < max(a.z, b.z):
                        clipped.append(a.lerp(b, (plane - a.z) / (b.z - a.z)))
    if not clipped:
        return "OUTSIDE", None, 0
    perspective = camera.data.type == "PERSP"
    screen = [[(p[i] / (-p.z if perspective else 1) - lo) / (hi - lo)
               for i, (lo, hi) in enumerate(gate)] for p in clipped]
    lo = [min(p[i] for p in screen) for i in range(2)]
    hi = [max(p[i] for p in screen) for i in range(2)]
    if any(a > 1 or b < 0 for a, b in zip(lo, hi)):
        status = "OUTSIDE"
    elif (min(lo) >= -EPSILON and max(hi) <= 1 + EPSILON
          and min(depths) >= near - EPSILON and max(depths) <= far + EPSILON):
        status = "FULL"
    else:
        status = "PARTIAL"
    coverage = math.prod(max(0, min(b, 1) - max(a, 0)) for a, b in zip(lo, hi))
    box = [round(max(-1e6, min(1e6, v)), 6) for v in (*lo, *hi)]
    return status, box, round(coverage, 7)


def objects_in_camera_view(context, args):
    camera = _camera(context, args.get("camera"))
    objects = (_objects(context, args["names"]) if "names" in args else
               sorted((obj for obj in context.scene.objects if obj != camera), key=lambda obj: obj.name))
    offset, limit = args.get("offset", 0), args.get("limit", 50)
    chosen = objects[offset:offset + limit]
    graph = context.evaluated_depsgraph_get()
    evaluated = camera.evaluated_get(graph)
    camera_matrix = evaluated.matrix_world
    rotation = camera_matrix.to_quaternion()
    inverse = rotation.inverted()
    origin = camera_matrix.translation
    gate = _gate(context.scene, evaluated)
    rows = []
    for obj in chosen:
        world = bounds_corners(obj, graph)
        local = [inverse @ (point - origin) for point in world]
        status, box, coverage = _project(local, evaluated, gate)
        row = {"name": obj.name, "status": status, "box": box, "coverage": coverage}
        if args.get("check_occlusion") and status in {"FULL", "PARTIAL"}:
            low, high = bounds(world)
            center = (low + high) * .5
            local_center = inverse @ (center - origin)
            if evaluated.data.type == "ORTHO":
                start = origin + rotation @ Vector((local_center.x, local_center.y, -evaluated.data.clip_start))
            else:
                start = origin + (center - origin) * (evaluated.data.clip_start / max(1e-7, -local_center.z))
            if -local_center.z > evaluated.data.clip_start and (center - start).length > 1e-7:
                ray = center - start
                found, _, _, _, hit, _ = context.scene.ray_cast(graph, start, ray.normalized(), distance=ray.length)
                row["occluder"] = hit.name if found and hit and hit.original != obj else None
            else:
                row["occluder"] = None
        rows.append(row)
    return {"camera": camera.name, **bounded_page(rows, args, "objects", 50, total=len(objects))}


OPERATIONS = {fn.__name__: fn for fn in (place_relative, align_objects, distribute_objects,
                                       transform_objects, camera_frame_objects, objects_in_camera_view)}
