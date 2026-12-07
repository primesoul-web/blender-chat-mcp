"""Run inside Blender with the original and hotfix ZIPs as arguments."""
import importlib
from math import isclose
import sys
from contextlib import contextmanager

import addon_utils
import bpy


class LegacyLayerAliases:
    """Route legacy layer names to an actual BMesh float layer on Blender 4.x."""

    def __init__(self, layers):
        self.layers = layers

    def __getattr__(self, name):
        return self.layers.float if name in {"crease", "bevel_weight"} else getattr(self.layers, name)


class EdgeSequence:
    def __init__(self, edges):
        self.edges = edges
        self.layers = LegacyLayerAliases(edges.layers)

    def __getitem__(self, index):
        return self.edges[index]

    def __len__(self):
        return len(self.edges)

    def __iter__(self):
        return iter(self.edges)

    def __getattr__(self, name):
        return getattr(self.edges, name)


class LegacyMesh:
    def __init__(self, bm):
        self.bm = bm
        self.edges = EdgeSequence(bm.edges)

    def __getattr__(self, name):
        return getattr(self.bm, name)


def install(archive, version):
    assert "FINISHED" in bpy.ops.preferences.addon_install(filepath=archive, overwrite=True)
    addon = addon_utils.enable("blender_chat_mcp", default_set=True)
    assert addon is not None
    assert addon.bl_info["version"] == version
    assert len(addon.TOOLS) == 114
    return addon


def check_mark(addon, mark, before_hotfix=False):
    details = importlib.import_module(f"{addon.__name__}.mesh_details")
    mesh = bpy.context.scene.objects["Cube"].data.copy()
    obj = bpy.data.objects.new(f"{mark} regression", mesh)
    bpy.context.collection.objects.link(obj)
    original_copy = details.mesh_copy
    layer_name = mark.lower()
    with original_copy(mesh) as bm:
        layer_alias = not hasattr(bm.edges.layers, layer_name)

    @contextmanager
    def legacy_copy(data):
        with original_copy(data) as bm:
            yield LegacyMesh(bm) if layer_alias else bm

    def values():
        with legacy_copy(mesh) as bm:
            bm.edges.ensure_lookup_table()
            layer = getattr(bm.edges.layers, layer_name).active
            return None if layer is None else [edge[layer] for edge in bm.edges]

    def mark_edges(**extra):
        return addon.perform(bpy.context, "mark_edges", {"name": obj.name, "mark": mark, **extra}, True, False)

    # Legacy MeshEdge crease and bevel weights round-trip through byte storage.
    tolerance = 1e-6 if layer_alias else 1 / 255
    def matches(actual, expected):
        return isclose(actual, expected, abs_tol=tolerance)

    details.mesh_copy = legacy_copy
    try:
        assert values() is None
        mark_edges(clear=True)
        assert values() is None
        if before_hotfix:
            try:
                mark_edges(selector="INDICES", indices=[1, 3], value=.5)
            except ReferenceError as exc:
                assert "BMEdge" in str(exc), exc
                assert values() is None
            else:
                raise AssertionError("Expected the original edge wrapper to be invalidated")
        else:
            result = mark_edges(selector="INDICES", indices=[1, 3], value=.5)
            assert result["before"]["marked"] == 0 and result["after"]["marked"] == 2
            assert all(matches(weight, .5 if index in {1, 3} else 0)
                       for index, weight in enumerate(values())), values()
            mark_edges(selector="INDICES", indices=[3], value=.75)
            assert matches(values()[1], .5) and matches(values()[3], .75)
            result = mark_edges(selector="INDICES", indices=[1], clear=True)
            assert result["before"]["marked"] == 1 and result["after"]["marked"] == 0
            assert matches(values()[1], 0) and matches(values()[3], .75)
    finally:
        details.mesh_copy = original_copy
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
    print(f"{mark}: {'original error reproduced' if before_hotfix else 'create, update and clear passed'}"
          f" on {'BMesh float layer alias' if layer_alias else 'native legacy layer'}.")


def reload_matches(addon):
    transactions = importlib.import_module(f"{addon.__name__}.transactions")
    vision = importlib.import_module(f"{addon.__name__}.vision")
    return vision.bounded_page is transactions.bounded_page


original_archive, hotfix_archive, *version_arg = sys.argv[sys.argv.index("--") + 1:]
version = tuple(map(int, version_arg[0].split("."))) if version_arg else (2, 2, 1)
original = install(original_archive, (2, 2, 0))
assert reload_matches(original)
addon_utils.disable(original.__name__, default_set=True)
importlib.reload(original)
assert not reload_matches(original), "Original reload unexpectedly refreshed the captured reference"
original = addon_utils.enable(original.__name__, default_set=True)
for mark in ("CREASE", "BEVEL_WEIGHT"):
    check_mark(original, mark, before_hotfix=True)
addon_utils.disable(original.__name__, default_set=True)

hotfix = install(hotfix_archive, version)
assert reload_matches(hotfix)
for mark in ("CREASE", "BEVEL_WEIGHT"):
    check_mark(hotfix, mark)
addon_utils.disable(hotfix.__name__, default_set=True)
importlib.reload(hotfix)
hotfix = addon_utils.enable(hotfix.__name__, default_set=True)
assert reload_matches(hotfix)
addon_utils.disable(hotfix.__name__, default_set=True)
print("In-place ZIP upgrade and dependent imports after re-enable passed.")
