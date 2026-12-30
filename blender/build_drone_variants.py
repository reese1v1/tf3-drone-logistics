"""Build, preview, render icons, and export all 5 cargo-class variants of Delivery Drone Mk.I.

Variants (matching TF3 native cargoClasses in base/content/cargos/classes.zip):
  1. delivery_drone.mdl          UNIVERSAL  Open modular sling frame     (parent group header, save-compatible!)
  2. delivery_drone_goods.mdl    GOODS      Enclosed aero parcel pod
  3. delivery_drone_bulk.mdl     BULK       Open trapezoidal hopper bin  (LEVEL cargoBay)
  4. delivery_drone_liquid.mdl   LIQUID     Pressurized cylindrical tank (no cargoBay, like vanilla tanker)
  5. delivery_drone_flatbed.mdl  FLATBED    Low utility flatbed + stakes

Balance Direction B applied identically across all 5 variants while keeping the
Stage 1 verified kaman_k_max airVehicle physics envelope UNTOUCHED:
  topSpeed = 30.5556 (110 km/h), capacity = 12 (UI 3), loadSpeed = 8,
  price = 60000, runningCosts = 12000, noise = 6, pollution = 0, lifespan = 18250.

Run headless in Blender 5.3.1:
  "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" --background --python blender/build_drone_variants.py
"""

from __future__ import annotations

import math
import os
import shutil
import struct
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import export_to_tf3 as tf3  # reuse verified DDS/MTL/MSH/ANI exporters

REPO_ROOT = SCRIPT_DIR.parent
EXPORTS_DIR = SCRIPT_DIR / "exports"
CONTENT_DIR = REPO_ROOT / "drone_logistics_1" / "content"
DRONE_OUT_DIR = CONTENT_DIR / "vehicle" / "drone"
ICON_DIR = DRONE_OUT_DIR / "icons"
ARTIFACT_DIR = Path(r"C:\Users\Pei Li\.gemini\antigravity\brain\a3938b39-272e-4925-b86a-0ce3efa35b18")


# ---------------------------------------------------------------------------
# Color-coded variant specs (Balance Direction B + TF3 native cargo classes)
# ---------------------------------------------------------------------------
VARIANTS = [
    {
        "stem": "delivery_drone",
        "pod_name": "pod_universal",
        "cargo_class": "UNIVERSAL",
        "load_speed": 4,
        "name_key": "DRONE_VEHICLE_NAME",
        "desc_key": "DRONE_VEHICLE_DESCRIPTION",
        "is_parent": True,
        "accent_rgb": (0.20, 0.72, 0.96),   # Cyan-Blue
        "load_indicator": {
            "bbMin": (-0.42, -0.28, 0.17),
            "bbMax": (0.42, 0.28, 0.49),
            "cargoFormats": ["SMALL"],
            "gridSize": [],
            "sizePolicy": "BEST_FIT",
            "type": "DISCRETE",
        },
    },
    {
        "stem": "delivery_drone_goods",
        "pod_name": "pod_goods",
        "cargo_class": "GOODS",
        "load_speed": 8,
        "name_key": "DRONE_VEHICLE_GOODS_NAME",
        "desc_key": "DRONE_VEHICLE_GOODS_DESCRIPTION",
        "is_parent": False,
        "accent_rgb": (0.92, 0.44, 0.10),   # Parcel Orange
        "load_indicator": {
            # Inside enclosed pod with slight peek via recessed window frame
            "bbMin": (-0.36, -0.24, 0.19),
            "bbMax": (0.36, 0.24, 0.44),
            "cargoFormats": ["SMALL"],
            "gridSize": [],
            "sizePolicy": "BEST_FIT",
            "type": "DISCRETE",
        },
    },
    {
        "stem": "delivery_drone_bulk",
        "pod_name": "pod_bulk",
        "cargo_class": "BULK",
        "load_speed": 8,
        "name_key": "DRONE_VEHICLE_BULK_NAME",
        "desc_key": "DRONE_VEHICLE_BULK_DESCRIPTION",
        "is_parent": False,
        "accent_rgb": (0.96, 0.74, 0.08),   # Bulk Amber-Yellow (matches TF3 BULK class color)
        "load_indicator": {
            "bbMin": (-0.34, -0.24, 0.21),
            "bbMax": (0.34, 0.24, 0.47),
            "cargoFormats": ["RECT_6x2_2"],
            "gridSize": [],
            "sizePolicy": "STRETCH",
            "type": "LEVEL",
        },
    },
    {
        "stem": "delivery_drone_liquid",
        "pod_name": "pod_liquid",
        "cargo_class": "LIQUID",
        "load_speed": 8,
        "name_key": "DRONE_VEHICLE_LIQUID_NAME",
        "desc_key": "DRONE_VEHICLE_LIQUID_DESCRIPTION",
        "is_parent": False,
        "accent_rgb": (0.08, 0.78, 0.72),   # Cryo Teal
        "load_indicator": None,  # matches vanilla TF3 tank trucks (no cargoBay mesh)
    },
    {
        "stem": "delivery_drone_flatbed",
        "pod_name": "pod_flatbed",
        "cargo_class": "FLATBED",
        "load_speed": 8,
        "name_key": "DRONE_VEHICLE_FLATBED_NAME",
        "desc_key": "DRONE_VEHICLE_FLATBED_DESCRIPTION",
        "is_parent": False,
        "accent_rgb": (0.05, 0.56, 0.30),   # Flatbed Forest Green (matches TF3 FLATBED class color)
        "load_indicator": {
            "bbMin": (-0.42, -0.28, 0.19),
            "bbMax": (0.42, 0.28, 0.50),
            "cargoFormats": ["SMALL"],
            "gridSize": [],
            "sizePolicy": "BEST_FIT",
            "type": "DISCRETE",
        },
    },
]

# Balance Direction B+ constants (150 km/h, faster thrust spool-up, Universal 4 vs Specialized 8 loadSpeed)
BAL_TOP_SPEED = 41.6667   # 150 km/h
BAL_CAPACITY = 24         # 6 UI units
BAL_MAX_THRUST = 300000   # Matches max vanilla heli thrust on 2300 kg frame (T/W = 130.4)
BAL_TIME_TO_FULL = 0.25   # Near-instant electric multi-rotor throttle spool-up
BAL_PRICE = 60000
BAL_RUNNING_COSTS = 12000
BAL_NOISE = 6
BAL_POLLUTION = 0
BAL_LIFESPAN = 18250      # ~50 years


# ---------------------------------------------------------------------------
# Blender 5.3 Material Helpers
# ---------------------------------------------------------------------------
def get_or_make_pbr(name: str, rgb: tuple[float, float, float], metallic: float = 0.0, roughness: float = 0.4, alpha: float = 1.0):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    return mat


def add_box(bm: bmesh.types.BMesh, mat_idx: int, cx, cy, cz, sx, sy, sz, bevel_w: float = 0.0):
    mat = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((sx, sy, sz, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    for f in faces:
        f.material_index = mat_idx
        f.smooth = False
    if bevel_w > 0.0:
        edges = list({e for f in faces for e in f.edges})
        b_ret = bmesh.ops.bevel(
            bm, geom=edges, offset=bevel_w, segments=2,
            affect="EDGES", clamp_overlap=True, profile=0.5,
        )
        for f in b_ret.get("faces", []):
            f.material_index = mat_idx
            f.smooth = False


def add_prism_frustum(bm: bmesh.types.BMesh, mat_idx: int, bx0, bx1, by0, by1, bz, tx0, tx1, ty0, ty1, tz, wall=None):
    """Add solid frustum or hollow open-top hopper when wall > 0."""
    if wall is None:
        v = [
            bm.verts.new((bx0, by0, bz)),
            bm.verts.new((bx1, by0, bz)),
            bm.verts.new((bx1, by1, bz)),
            bm.verts.new((bx0, by1, bz)),
            bm.verts.new((tx0, ty0, tz)),
            bm.verts.new((tx1, ty0, tz)),
            bm.verts.new((tx1, ty1, tz)),
            bm.verts.new((tx0, ty1, tz)),
        ]
        quads = [
            (0, 3, 2, 1),  # bottom
            (4, 5, 6, 7),  # top
            (0, 1, 5, 4),  # -Y
            (1, 2, 6, 5),  # +X
            (2, 3, 7, 6),  # +Y
            (3, 0, 4, 7),  # -X
        ]
        for q in quads:
            f = bm.faces.new([v[i] for i in q])
            f.material_index = mat_idx
            f.smooth = False
    else:
        # Hollow open-top hopper with outer & inner walls + bottom floor
        w = wall
        ibz = bz + w
        ob = [
            bm.verts.new((bx0, by0, bz)), bm.verts.new((bx1, by0, bz)),
            bm.verts.new((bx1, by1, bz)), bm.verts.new((bx0, by1, bz)),
        ]
        ot = [
            bm.verts.new((tx0, ty0, tz)), bm.verts.new((tx1, ty0, tz)),
            bm.verts.new((tx1, ty1, tz)), bm.verts.new((tx0, ty1, tz)),
        ]
        ib = [
            bm.verts.new((bx0 + w, by0 + w, ibz)), bm.verts.new((bx1 - w, by0 + w, ibz)),
            bm.verts.new((bx1 - w, by1 - w, ibz)), bm.verts.new((bx0 + w, by1 - w, ibz)),
        ]
        it = [
            bm.verts.new((tx0 + w, ty0 + w, tz)), bm.verts.new((tx1 - w, ty0 + w, tz)),
            bm.verts.new((tx1 - w, ty1 - w, tz)), bm.verts.new((tx0 + w, ty1 - w, tz)),
        ]
        # Outer bottom & inner floor
        f_ob = bm.faces.new([ob[0], ob[3], ob[2], ob[1]])
        f_ib = bm.faces.new([ib[0], ib[1], ib[2], ib[3]])
        f_ob.material_index = mat_idx
        f_ib.material_index = mat_idx
        for i in range(4):
            j = (i + 1) % 4
            for quad in [
                (ob[i], ob[j], ot[j], ot[i]),  # outer wall
                (ib[j], ib[i], it[i], it[j]),  # inner wall
                (ot[i], ot[j], it[j], it[i]),  # top rim
            ]:
                f = bm.faces.new(quad)
                f.material_index = mat_idx
                f.smooth = False


def add_cylinder_x(bm: bmesh.types.BMesh, mat_idx: int, cx, cy, cz, radius, length, segs=28, cap_dome=False):
    """Horizontal cylinder aligned along +X, optionally with smooth hemispherical end caps."""
    x_half = length * 0.5
    rings = []
    if cap_dome:
        dome_steps = 5
        # -X dome
        for s in range(dome_steps):
            ang = math.pi * 0.5 * (1.0 - s / float(dome_steps))  # pi/2 -> >0
            r = max(0.008, radius * math.cos(ang))
            x = cx - x_half - radius * math.sin(ang) * 0.72
            rings.append((x, r))
        # cylindrical body
        rings.append((cx - x_half, radius))
        rings.append((cx + x_half, radius))
        # +X dome
        for s in range(1, dome_steps + 1):
            ang = math.pi * 0.5 * (s / float(dome_steps))
            r = max(0.008, radius * math.cos(ang))
            x = cx + x_half + radius * math.sin(ang) * 0.72
            rings.append((x, r))
    else:
        rings = [(cx - x_half, radius), (cx + x_half, radius)]

    vert_rings = []
    for x, r in rings:
        vr = []
        for k in range(segs):
            th = 2.0 * math.pi * k / segs
            vr.append(bm.verts.new((x, cy + r * math.cos(th), cz + r * math.sin(th))))
        vert_rings.append(vr)

    for ri in range(len(vert_rings) - 1):
        r0, r1 = vert_rings[ri], vert_rings[ri + 1]
        for k in range(segs):
            kn = (k + 1) % segs
            f = bm.faces.new([r0[k], r1[k], r1[kn], r0[kn]])
            f.material_index = mat_idx
            f.smooth = True

    f_l = bm.faces.new(list(reversed(vert_rings[0])))
    f_r = bm.faces.new(vert_rings[-1])
    f_l.material_index = mat_idx
    f_r.material_index = mat_idx
    f_l.smooth = False
    f_r.smooth = False


def add_cylinder_z(bm: bmesh.types.BMesh, mat_idx: int, cx, cy, z0, z1, radius, segs=16):
    r0, r1 = [], []
    for k in range(segs):
        th = 2.0 * math.pi * k / segs
        r0.append(bm.verts.new((cx + radius * math.cos(th), cy + radius * math.sin(th), z0)))
        r1.append(bm.verts.new((cx + radius * math.cos(th), cy + radius * math.sin(th), z1)))
    for k in range(segs):
        kn = (k + 1) % segs
        f = bm.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
        f.material_index = mat_idx
        f.smooth = True
    f_b = bm.faces.new(list(reversed(r0)))
    f_t = bm.faces.new(r1)
    f_b.material_index = mat_idx
    f_t.material_index = mat_idx


def finalize_pod_object(name: str, bm: bmesh.types.BMesh, mats: list, parent_obj):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x + 0.5, co.y + 0.5)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y + 0.5, co.z)
            else:
                loop[uv_layer].uv = (co.x + 0.5, co.z)

    mesh = bpy.data.meshes.new(name + "_mesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent_obj
    obj.location = (0.0, 0.0, 0.0)
    return obj


# ---------------------------------------------------------------------------
# 5 Distinct Under-Belly Cargo Pod Builders (Z in [0.11, 0.53], Y in [-0.35, 0.35])
# ---------------------------------------------------------------------------
def build_pod_universal(parent_obj):
    """Open modular sling frame with cyan quick-release magnetic latches."""
    m_slate = bpy.data.materials.get("mat_chassis_slate") or get_or_make_pbr("mat_chassis_slate", (0.14, 0.16, 0.19), 0.35, 0.45)
    m_alu = bpy.data.materials.get("mat_aluminum") or get_or_make_pbr("mat_aluminum", (0.68, 0.71, 0.74), 0.85, 0.28)
    m_cyan = get_or_make_pbr("mat_pod_universal_cyan", (0.06, 0.56, 0.90), 0.2, 0.30)
    bm = bmesh.new()

    # Upper mounting collar (anchors into drone belly z=0.52)
    add_box(bm, 0,  0.00,  0.295, 0.505, 0.88, 0.045, 0.045, 0.006)
    add_box(bm, 0,  0.00, -0.295, 0.505, 0.88, 0.045, 0.045, 0.006)
    add_box(bm, 0,  0.42,  0.000, 0.505, 0.045, 0.62, 0.045, 0.006)
    add_box(bm, 0, -0.42,  0.000, 0.505, 0.045, 0.62, 0.045, 0.006)
    # 4 corner vertical cage struts + cyan latch collars
    for sx in (-0.42, 0.42):
        for sy in (-0.295, 0.295):
            add_box(bm, 1, sx, sy, 0.32, 0.036, 0.036, 0.36, 0.005)
            add_box(bm, 2, sx, sy, 0.46, 0.056, 0.056, 0.045, 0.005)
            add_box(bm, 2, sx, sy, 0.17, 0.056, 0.056, 0.040, 0.005)
    # Bottom open cradle rails & floor crossbars (leaves center clear for dynamic cargo)
    add_box(bm, 0,  0.00,  0.295, 0.145, 0.88, 0.040, 0.036, 0.005)
    add_box(bm, 0,  0.00, -0.295, 0.145, 0.88, 0.040, 0.036, 0.005)
    for cx in (-0.42, -0.14, 0.14, 0.42):
        add_box(bm, 1, cx, 0.0, 0.142, 0.034, 0.61, 0.026, 0.004)
    # Thin bottom center strap
    add_box(bm, 2, 0.0, 0.0, 0.132, 0.80, 0.06, 0.012, 0.002)

    return finalize_pod_object("pod_universal", bm, [m_slate, m_alu, m_cyan], parent_obj)


def build_pod_goods(parent_obj):
    """Enclosed aerodynamic white/orange/navy parcel pod with rear door & inspection strip."""
    m_white = bpy.data.materials.get("mat_shell_white") or get_or_make_pbr("mat_shell_white", (0.85, 0.87, 0.90), 0.1, 0.28)
    m_orange = get_or_make_pbr("mat_pod_goods_orange", (0.90, 0.30, 0.05), 0.08, 0.30)
    m_navy = get_or_make_pbr("mat_pod_goods_navy", (0.015, 0.12, 0.26), 0.15, 0.38)
    m_dark = bpy.data.materials.get("mat_dark_metal") or get_or_make_pbr("mat_dark_metal", (0.09, 0.10, 0.12), 0.75, 0.35)
    bm = bmesh.new()

    # Main enclosed white composite cargo box
    add_box(bm, 0, 0.0, 0.0, 0.325, 0.86, 0.62, 0.38, 0.032)
    # Navy lower bumper skirt
    add_box(bm, 2, 0.0, 0.0, 0.175, 0.885, 0.645, 0.085, 0.015)
    # Vibrant orange upper side stripe + front badge
    add_box(bm, 1, 0.0, 0.312, 0.385, 0.76, 0.022, 0.058, 0.005)
    add_box(bm, 1, 0.0, -0.312, 0.385, 0.76, 0.022, 0.058, 0.005)
    add_box(bm, 1, 0.432, 0.0, 0.385, 0.024, 0.48, 0.068, 0.005)
    # Subtle rear roll-up door ribs + dark latches
    for dz in (0.24, 0.31, 0.38, 0.45):
        add_box(bm, 3, -0.434, 0.0, dz, 0.016, 0.50, 0.014, 0.002)
    for sy in (-0.18, 0.18):
        add_box(bm, 3, -0.440, sy, 0.21, 0.024, 0.036, 0.068, 0.003)
    # Top twin mounting rails anchoring into fuselage belly
    for sy in (-0.22, 0.22):
        add_box(bm, 3, 0.0, sy, 0.515, 0.74, 0.055, 0.042, 0.005)

    return finalize_pod_object("pod_goods", bm, [m_white, m_orange, m_navy, m_dark], parent_obj)


def build_pod_bulk(parent_obj):
    """Open trapezoidal slate/amber hopper bin with stiffener ribs & bottom discharge gate."""
    m_slate = bpy.data.materials.get("mat_chassis_slate") or get_or_make_pbr("mat_chassis_slate", (0.14, 0.16, 0.19), 0.45, 0.52)
    m_amber = get_or_make_pbr("mat_pod_bulk_amber", (0.96, 0.62, 0.02), 0.15, 0.36)
    m_dark = bpy.data.materials.get("mat_dark_metal") or get_or_make_pbr("mat_dark_metal", (0.09, 0.10, 0.12), 0.80, 0.40)
    bm = bmesh.new()

    # Hollow open-top trapezoidal hopper body (bottom narrower, top flared wide)
    add_prism_frustum(
        bm, 0,
        bx0=-0.30, bx1=0.30, by0=-0.20, by1=0.20, bz=0.175,
        tx0=-0.43, tx1=0.43, ty0=-0.32, ty1=0.32, tz=0.465,
        wall=0.034,
    )
    # Bold safety-amber upper collar lip (immediately readable from aerial view!)
    add_box(bm, 1,  0.00,  0.325, 0.472, 0.90, 0.056, 0.042, 0.006)
    add_box(bm, 1,  0.00, -0.325, 0.472, 0.90, 0.056, 0.042, 0.006)
    add_box(bm, 1,  0.435, 0.000, 0.472, 0.056, 0.69, 0.042, 0.006)
    add_box(bm, 1, -0.435, 0.000, 0.472, 0.056, 0.69, 0.042, 0.006)
    # External vertical stiffener ribs on both sides
    for rx in (-0.20, 0.0, 0.20):
        for side in (-1.0, 1.0):
            add_box(bm, 2, rx, side * 0.275, 0.33, 0.030, 0.048, 0.26, 0.004)
    # Bottom clamshell discharge chute
    add_box(bm, 2, 0.0, 0.0, 0.145, 0.46, 0.30, 0.055, 0.008)
    # 4 hanger struts into drone belly
    for sx in (-0.36, 0.36):
        for sy in (-0.26, 0.26):
            add_box(bm, 2, sx, sy, 0.505, 0.048, 0.048, 0.062, 0.004)

    return finalize_pod_object("pod_bulk", bm, [m_slate, m_amber, m_dark], parent_obj)


def build_pod_liquid(parent_obj):
    """Pressurized horizontal cylindrical stainless/teal tank pod with domes, straps & valve."""
    m_tank = get_or_make_pbr("mat_pod_liquid_steel", (0.76, 0.80, 0.83), 0.88, 0.22)
    m_teal = get_or_make_pbr("mat_pod_liquid_teal", (0.04, 0.64, 0.58), 0.22, 0.28)
    m_dark = bpy.data.materials.get("mat_dark_metal") or get_or_make_pbr("mat_dark_metal", (0.09, 0.10, 0.12), 0.78, 0.38)
    m_red = get_or_make_pbr("mat_pod_liquid_valve", (0.85, 0.14, 0.10), 0.25, 0.34)
    bm = bmesh.new()

    # Main stainless cylindrical tank with hemispherical domes
    add_cylinder_x(bm, 0, cx=0.0, cy=0.0, cz=0.315, radius=0.195, length=0.60, segs=28, cap_dome=True)
    # Bright teal accent sleeve bands around the tank (unmistakable silhouette!)
    add_cylinder_x(bm, 1, cx=-0.16, cy=0.0, cz=0.315, radius=0.200, length=0.12, segs=28, cap_dome=False)
    add_cylinder_x(bm, 1, cx= 0.16, cy=0.0, cz=0.315, radius=0.200, length=0.12, segs=28, cap_dome=False)
    # Two heavy dark-metal saddle straps + upper cradle mounting rails
    for sx in (-0.23, 0.23):
        add_cylinder_x(bm, 2, cx=sx, cy=0.0, cz=0.315, radius=0.212, length=0.042, segs=24, cap_dome=False)
        add_box(bm, 2, sx, 0.0, 0.505, 0.065, 0.44, 0.048, 0.005)
    # Longitudinal belly frame connecting saddles + underside discharge pipe/valve
    add_box(bm, 2, 0.0, 0.0, 0.518, 0.62, 0.14, 0.032, 0.004)
    add_cylinder_z(bm, 2, cx=0.0, cy=0.0, z0=0.10, z1=0.15, radius=0.048, segs=16)
    add_cylinder_z(bm, 3, cx=0.0, cy=0.0, z0=0.095, z1=0.115, radius=0.058, segs=16)
    # Front/rear pressure gauges / manifold caps
    add_cylinder_x(bm, 3, cx=0.44, cy=0.0, cz=0.315, radius=0.052, length=0.045, segs=16, cap_dome=False)
    add_cylinder_x(bm, 2, cx=-0.44, cy=0.0, cz=0.315, radius=0.058, length=0.048, segs=16, cap_dome=False)

    return finalize_pod_object("pod_liquid", bm, [m_tank, m_teal, m_dark, m_red], parent_obj)


def build_pod_flatbed(parent_obj):
    """Low carbon/forest-green utility flatbed cradle with corner stakes & aluminum skid rails."""
    m_deck = bpy.data.materials.get("mat_carbon") or get_or_make_pbr("mat_carbon", (0.10, 0.11, 0.13), 0.30, 0.42)
    m_green = get_or_make_pbr("mat_pod_flatbed_green", (0.02, 0.38, 0.17), 0.18, 0.36)
    m_alu = bpy.data.materials.get("mat_aluminum") or get_or_make_pbr("mat_aluminum", (0.68, 0.71, 0.74), 0.85, 0.28)
    m_amber = get_or_make_pbr("mat_pod_flatbed_tip", (0.96, 0.52, 0.04), 0.15, 0.35)
    bm = bmesh.new()

    # Low wide reinforced flatbed deck
    add_box(bm, 0, 0.0, 0.0, 0.155, 0.92, 0.66, 0.046, 0.008)
    # Forest-green perimeter side bumpers / edge rails
    add_box(bm, 1,  0.00,  0.325, 0.175, 0.94, 0.036, 0.068, 0.006)
    add_box(bm, 1,  0.00, -0.325, 0.175, 0.94, 0.036, 0.068, 0.006)
    add_box(bm, 1,  0.455, 0.000, 0.175, 0.036, 0.68, 0.068, 0.006)
    add_box(bm, 1, -0.455, 0.000, 0.175, 0.036, 0.68, 0.068, 0.006)
    # 3 brushed aluminum longitudinal deck skid strips
    for sy in (-0.20, 0.0, 0.20):
        add_box(bm, 2, 0.0, sy, 0.181, 0.86, 0.038, 0.012, 0.002)
    # 6 corner & mid stake posts extending up to drone belly rails + amber clamp collars
    for sx in (-0.43, 0.0, 0.43):
        for sy in (-0.315, 0.315):
            if sx == 0.0:
                # mid stake half-height (keeps deck feeling open & rugged!)
                add_box(bm, 1, sx, sy, 0.285, 0.032, 0.032, 0.22, 0.004)
                add_box(bm, 3, sx, sy, 0.398, 0.040, 0.040, 0.026, 0.003)
            else:
                # corner hanger posts anchor cleanly to z=0.52 belly
                add_box(bm, 2, sx, sy, 0.355, 0.034, 0.034, 0.36, 0.004)
                add_box(bm, 3, sx, sy, 0.315, 0.046, 0.046, 0.034, 0.004)
    # Low front bulkhead headboard
    add_box(bm, 1, 0.445, 0.0, 0.31, 0.026, 0.62, 0.028, 0.003)
    add_box(bm, 1, 0.445, 0.0, 0.42, 0.026, 0.62, 0.028, 0.003)

    return finalize_pod_object("pod_flatbed", bm, [m_deck, m_green, m_alu, m_amber], parent_obj)


POD_BUILDERS = {
    "pod_universal": build_pod_universal,
    "pod_goods": build_pod_goods,
    "pod_bulk": build_pod_bulk,
    "pod_liquid": build_pod_liquid,
    "pod_flatbed": build_pod_flatbed,
}


# ---------------------------------------------------------------------------
# Fuselage loft math (matches build_drone.py exactly for razor-flush strips)
# ---------------------------------------------------------------------------
_FUSELAGE_SECTIONS = [
    (-1.04, 0.15, 0.65, 0.80),
    (-0.86, 0.30, 0.60, 0.85),
    (-0.56, 0.43, 0.565, 0.885),
    (-0.10, 0.46, 0.56, 0.895),
    ( 0.42, 0.45, 0.56, 0.885),
    ( 0.78, 0.37, 0.585, 0.855),
    ( 1.02, 0.25, 0.625, 0.805),
    ( 1.12, 0.16, 0.655, 0.765),
]


def _interp_fuselage(x: float):
    s = _FUSELAGE_SECTIONS
    if x <= s[0][0]:
        return s[0][1], s[0][2], s[0][3]
    if x >= s[-1][0]:
        return s[-1][1], s[-1][2], s[-1][3]
    for i in range(len(s) - 1):
        x0, w0, b0, t0 = s[i]
        x1, w1, b1, t1 = s[i + 1]
        if x0 <= x <= x1:
            u = (x - x0) / max(1e-6, x1 - x0)
            return w0 + (w1 - w0) * u, b0 + (b1 - b0) * u, t0 + (t1 - t0) * u
    return s[-1][1], s[-1][2], s[-1][3]


def _fuselage_ring(x: float, half_w: float, z_bot: float, z_top: float, bevel_ratio: float = 0.24):
    h = z_top - z_bot
    by = half_w * bevel_ratio
    bz = h * bevel_ratio
    ym = half_w
    z1 = z_bot + bz
    z2 = z_top - bz
    y_flat = ym - by
    return [
        (x, -y_flat, z_bot), (x,  y_flat, z_bot),
        (x,  ym,     z1),    (x,  ym,     z2),
        (x,  y_flat, z_top), (x, -y_flat, z_top),
        (x, -ym,     z2),    (x, -ym,     z1),
    ]


def _shoulder_point_and_normal(x: float, side: float, t_frac: float = 0.50):
    hw, zb, zt = _interp_fuselage(x)
    # Match build_drone.py ring order (v4 = +Y top-flat corner, v3 = +Y upper shoulder)
    ring = _fuselage_ring(x, hw, zb, zt)
    v_top = Vector((x, abs(ring[4][1]), ring[4][2]))
    v_sh = Vector((x, abs(ring[3][1]), ring[3][2]))
    p = v_top.lerp(v_sh, t_frac)
    p.y *= side
    edge = v_sh - v_top
    n = Vector((0.0, abs(edge.z) * side, abs(edge.y))).normalized()
    return p, n


def add_conformal_uv_strip(bm: bmesh.types.BMesh, uv_layer, mat_idx: int,
                           xs: list[float], p_fn, n_fn,
                           half_w: float, embed: float, proud: float):
    """Loft a beveled/box-section strip conforming to fuselage cheek with U in [0,1] along xs."""
    x_min, x_max = xs[0], xs[-1]
    x_span = max(1e-5, x_max - x_min)
    rings = []
    us = []
    for x in xs:
        p = Vector(p_fn(x))
        n = Vector(n_fn(x)).normalized()
        if x < xs[-1]:
            dx = min(0.02, xs[-1] - x)
            t = (Vector(p_fn(x + dx)) - p).normalized()
        else:
            dx = min(0.02, x - xs[0])
            t = (p - Vector(p_fn(x - dx))).normalized()
        b = n.cross(t).normalized()
        r = [
            bm.verts.new(p - b * half_w - n * embed),
            bm.verts.new(p + b * half_w - n * embed),
            bm.verts.new(p + b * half_w + n * proud),
            bm.verts.new(p - b * half_w + n * proud),
        ]
        rings.append(r)
        us.append((x - x_min) / x_span)

    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        u0, u1 = us[ri], us[ri + 1]
        for k in range(4):
            kn = (k + 1) % 4
            f = bm.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
            f.material_index = mat_idx
            f.smooth = False
            v_lo = 0.0 if k in (0, 3) else 1.0
            v_hi = 1.0 if kn in (1, 2) else 0.0
            f.loops[0][uv_layer].uv = (u0, v_lo)
            f.loops[1][uv_layer].uv = (u0, v_hi)
            f.loops[2][uv_layer].uv = (u1, v_hi)
            f.loops[3][uv_layer].uv = (u1, v_lo)
    # Caps
    f0 = bm.faces.new(list(reversed(rings[0])))
    f1 = bm.faces.new(rings[-1])
    for fc in (f0, f1):
        fc.material_index = mat_idx
        fc.smooth = False
        for lp in fc.loops:
            lp[uv_layer].uv = (0.5, 0.5)


def make_emissive_mat(name: str, rgb: tuple[float, float, float], strength: float = 8.0):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    bsdf.inputs["Roughness"].default_value = 0.14
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    if "Emission Strength" in bsdf.inputs:
        bsdf.inputs["Emission Strength"].default_value = strength
    return mat


def _get_battery_materials():
    """Materials shared by top-spine Li-ion battery module, SoC LEDs, cheek strips & copper pads."""
    m_bat_carbon = get_or_make_pbr("mat_bat_carbon_matte", (0.042, 0.048, 0.058), metallic=0.20, roughness=0.46)
    m_bat_slate = bpy.data.materials.get("mat_chassis_slate") or get_or_make_pbr("mat_chassis_slate", (0.055, 0.072, 0.095), 0.35, 0.48)
    m_alu = bpy.data.materials.get("mat_aluminum") or get_or_make_pbr("mat_aluminum", (0.68, 0.72, 0.76), 0.88, 0.25)
    m_dark = bpy.data.materials.get("mat_dark_metal") or get_or_make_pbr("mat_dark_metal", (0.12, 0.14, 0.17), 0.80, 0.34)
    m_amber = bpy.data.materials.get("mat_safety_amber") or get_or_make_pbr("mat_safety_amber", (0.94, 0.34, 0.02), 0.05, 0.28)
    m_copper = bpy.data.materials.get("mat_copper_coil") or get_or_make_pbr("mat_copper_coil", (0.72, 0.34, 0.12), 0.94, 0.26)
    # Vivid emerald-green SoC LED segments (reads unmistakably electric from aerial view!)
    m_soc_emerald = make_emissive_mat("mat_emit_soc_emerald", (0.04, 0.96, 0.42), strength=7.5)
    # Smooth flowing cyan-emerald cheek & skid-indicator accent strip (GPU UV-scroll pulse in TF3)
    m_charge_strip = make_emissive_mat("mat_emit_charge_strip", (0.04, 0.88, 0.74), strength=6.5)
    # Landed-only (props_off) under-skid inductive charging halo ring (GPU UV-scroll pulse in TF3)
    m_charge_ring = make_emissive_mat("mat_emit_charge_ring", (0.03, 0.92, 0.62), strength=7.2)
    return {
        "carbon": m_bat_carbon,
        "slate": m_bat_slate,
        "alu": m_alu,
        "dark": m_dark,
        "amber": m_amber,
        "copper": m_copper,
        "soc_emerald": m_soc_emerald,
        "charge_strip": m_charge_strip,
        "charge_ring": m_charge_ring,
    }


SOC_BAR_XS = [-0.155, -0.025, 0.105, 0.235]
SOC_BAR_Z = 1.096


def build_battery_pack_module(parent_obj, bmats: dict):
    """Compact industrial quick-swap Li-ion battery cartridge atop rear/mid spine + cheek bezels.

    Seats cleanly over existing battery bay (x=-0.530..+0.420, y=-0.260..+0.260, z=0.881..1.014).
    Maintains generous clearance from rear beacon/GPS mast (x=-0.588) and all 6 rotors (inner sweep r=0.920).
    """
    mats = [bmats["carbon"], bmats["slate"], bmats["alu"], bmats["dark"], bmats["amber"], bmats["copper"]]
    bm = bmesh.new()

    # 1. Lower dark-slate clamping tray collar (anchors cleanly to fuselage deck z=0.885..0.935)
    add_box(bm, 1, -0.055, 0.0, 0.912, 0.94, 0.56, 0.056, 0.010)

    # 2. Main dark matte carbon Li-ion battery cartridge (bold silhouette readable from aerial view)
    #    x=-0.515..+0.405, y=-0.270..+0.270, z=0.930..1.084
    add_box(bm, 0, -0.055, 0.0, 1.007, 0.92, 0.54, 0.154, 0.022)
    # Slightly raised protective side shoulders flanking the recessed top LED bay
    for sy in (-0.215, 0.215):
        add_box(bm, 0, 0.040, sy, 1.082, 0.58, 0.088, 0.022, 0.008)

    # 3. Reinforced dark-metal ribbed bumper bands (wraps front & rear ends)
    add_box(bm, 3, -0.495, 0.0, 1.005, 0.052, 0.556, 0.130, 0.010)
    add_box(bm, 3,  0.382, 0.0, 1.005, 0.052, 0.556, 0.130, 0.010)

    # 4. Bold safety-amber/orange front-edge badge & voltage-class stripe
    add_box(bm, 4,  0.410, 0.0, 1.010, 0.020, 0.34, 0.036, 0.004)
    # Thin rear amber warning stripe facing aft
    add_box(bm, 4, -0.522, 0.0, 0.995, 0.016, 0.30, 0.024, 0.003)

    # 5. Twin brushed-aluminum quick-release latch clips per side (with dark hinge + amber pull tab)
    for lx in (-0.310, 0.210):
        for side in (-1.0, 1.0):
            # Dark latch pocket housing on side wall
            add_box(bm, 3, lx, side * 0.270, 1.002, 0.098, 0.026, 0.116, 0.004)
            # Brushed aluminum spring-latch lever
            add_box(bm, 2, lx, side * 0.285, 1.004, 0.068, 0.024, 0.098, 0.005)
            # Lower amber release pull-tab
            add_box(bm, 4, lx, side * 0.291, 0.954, 0.056, 0.020, 0.022, 0.003)
            # Upper aluminum hinge pin boss
            add_box(bm, 2, lx, side * 0.288, 1.050, 0.084, 0.018, 0.016, 0.003)

    # 6. Side anodized aluminum cooling heatsink fins (between front & rear latches)
    for fi in range(5):
        fx = -0.175 + fi * 0.062
        for side in (-1.0, 1.0):
            add_box(bm, 2, fx, side * 0.278, 1.004, 0.022, 0.024, 0.088, 0.003)

    # 7. Copper fast-swap docking contact terminal strip recessed on rear-lower lip
    for cy in (-0.09, -0.03, 0.03, 0.09):
        add_box(bm, 5, -0.520, cy, 0.946, 0.018, 0.036, 0.028, 0.002)

    # 8. Recessed orange/amber grab handle bay across rear-top deck (x=-0.46..-0.29)
    add_box(bm, 3, -0.375, 0.0, 1.078, 0.165, 0.34, 0.022, 0.005)
    # Twin sturdy vertical aluminum stanchions
    for sy in (-0.130, 0.130):
        add_box(bm, 2, -0.375, sy, 1.100, 0.052, 0.034, 0.046, 0.005)
    # Bold industrial safety-orange/amber top grab bar (unmistakable hot-swap handle!)
    add_box(bm, 4, -0.375, 0.0, 1.124, 0.050, 0.30, 0.030, 0.008)

    # 9. Dark recessed 4-segment SoC LED gauge bezel on top-center deck (x=-0.24..+0.32)
    add_box(bm, 3, 0.040, 0.0, 1.088, 0.56, 0.36, 0.018, 0.005)
    # 5 dark divider ribs creating 4 clean isolated sockets (keeps segments crisp from afar!)
    for rx in (-0.220, -0.090, 0.040, 0.170, 0.300):
        add_box(bm, 1, rx, 0.0, 1.097, 0.030, 0.32, 0.018, 0.003)
    # Front/back bezel lips framing the LED segments
    for sy in (-0.166, 0.166):
        add_box(bm, 1, 0.040, sy, 1.097, 0.55, 0.028, 0.018, 0.003)

    # Build base UV projection for battery pack
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x + 0.5, co.y + 0.5)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y + 0.5, co.z)
            else:
                loop[uv_layer].uv = (co.x + 0.5, co.z)

    # 10. Conformal dark bezel strips along BOTH upper fuselage cheeks (houses glowing charge strips)
    cheek_xs = [-0.46, -0.26, -0.06, 0.14, 0.34]
    for side in (-1.0, 1.0):
        add_conformal_uv_strip(
            bm, uv_layer, mat_idx=1,
            xs=cheek_xs,
            p_fn=lambda x, s=side: _shoulder_point_and_normal(x, s, 0.54)[0],
            n_fn=lambda x, s=side: _shoulder_point_and_normal(x, s, 0.54)[1],
            half_w=0.026, embed=0.010, proud=0.008,
        )

    mesh = bpy.data.meshes.new("battery_pack_mesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in mats:
        mesh.materials.append(m)
    obj = bpy.data.objects.new("battery_pack", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent_obj
    obj.location = (0.0, 0.0, 0.0)
    return obj


def build_soc_led_segment(idx: int, cx: float, parent_obj, bmats: dict):
    """Single glowing emerald SoC LED bar centered at its own local origin so .ani scale 0->1 collapses cleanly."""
    bm = bmesh.new()
    add_box(bm, 0, 0.0, 0.0, 0.0, 0.092, 0.296, 0.016, 0.004)
    obj = finalize_pod_object(f"battery_soc_{idx}", bm, [bmats["soc_emerald"]], parent_obj)
    obj.location = (cx, 0.0, SOC_BAR_Z)
    return obj


def build_side_charge_strips(parent_obj, bmats: dict):
    """Slim recessed glowing emerald-cyan strips along upper fuselage cheeks + skid tip status pips.

    U runs 0..1 along fuselage X so TF3 tex_animation (uvSpeed.x = 0.45) produces a smooth
    flowing charging-energy pulse along both cheeks with zero CPU cost.
    """
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    cheek_xs = [-0.44, -0.25, -0.06, 0.13, 0.32]
    for side in (-1.0, 1.0):
        add_conformal_uv_strip(
            bm, uv_layer, mat_idx=0,
            xs=cheek_xs,
            p_fn=lambda x, s=side: _shoulder_point_and_normal(x, s, 0.54)[0],
            n_fn=lambda x, s=side: _shoulder_point_and_normal(x, s, 0.54)[1],
            half_w=0.014, embed=0.002, proud=0.014,
        )

    # Small glowing charge-status pips on outward face of all 4 inductive skid pad saddles
    for sx, u_val in ((-0.620, 0.15), (0.630, 0.85)):
        for side in (-1.0, 1.0):
            ret = bmesh.ops.create_cube(
                bm, size=1.0,
                matrix=Matrix.Translation((sx, side * 0.606, 0.032)) @ Matrix.Diagonal((0.056, 0.012, 0.014, 1.0)),
            )
            for f in {fc for v in ret["verts"] for fc in v.link_faces}:
                f.material_index = 0
                f.smooth = False
                for lp in f.loops:
                    lp[uv_layer].uv = (u_val, 0.5)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("charge_strips_side_mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(bmats["charge_strip"])
    obj = bpy.data.objects.new("charge_strips_side", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent_obj
    obj.location = (0.0, 0.0, 0.0)
    return obj


def build_inductive_skid_pads(parent_obj, bmats: dict):
    """4 brushed-copper inductive receiver contact pads seated flush at Z=0.000 under landing skid ends.

    Placed at x=-0.620 ([-0.670..-0.570]) and x=+0.630 ([+0.580..+0.680]), cleanly clear of
    existing rubber contact pads (x=±[0.350..0.570]) and matching horizontal skid tubes ([-0.66..+0.68]).
    """
    bm = bmesh.new()
    for sx in (-0.620, 0.630):
        for side in (-1.0, 1.0):
            sy = side * 0.560
            # Flat brushed-copper inductive contact plate flush on ground plane Z=0.000..0.020
            add_box(bm, 0, sx, sy, 0.010, 0.096, 0.080, 0.020, 0.004)
            # Slightly wider outer copper chamfer lip at bottom
            add_box(bm, 0, sx, sy, 0.005, 0.104, 0.088, 0.010, 0.002)
            # Dark-slate insulating clamp saddle wrapping around carbon skid tube
            add_box(bm, 1, sx, sy, 0.032, 0.102, 0.088, 0.028, 0.005)
            # Brushed-aluminum fastening bolts on top collar
            for bx in (sx - 0.032, sx + 0.032):
                add_box(bm, 2, bx, sy, 0.049, 0.016, 0.058, 0.010, 0.002)
    return finalize_pod_object("inductive_skid_pads", bm, [bmats["copper"], bmats["slate"], bmats["alu"]], parent_obj)


def build_charge_ring_pad(parent_obj, bmats: dict):
    """Flat under-skid inductive charging halo (child of drone_root, scale=0.50 -> world r=1.02..1.37m).

    Stays strictly inside dropoff_pad white_out_r=1.449m world (r_out=2.74 local = 1.37m world)
    and hovers at local z=0.022..0.042 (0.011..0.021m world above skid bottom z=0.000) to eliminate
    z-fighting on ALL 3 pads. Controlled exclusively via TF3 props_off (ON when landed/charging)
    and props_on (scale=0 OFF in flight).
    """
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    def add_flat_ring(r_in: float, r_out: float, z0: float, z1: float, segs: int = 48, u_repeats: float = 4.0):
        # 4 vertex rings around cross-section: inner-bot, outer-bot, outer-top, inner-top
        v_ib, v_ob, v_ot, v_it = [], [], [], []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            ca, sa = math.cos(ang), math.sin(ang)
            v_ib.append(bm.verts.new((r_in * ca, r_in * sa, z0)))
            v_ob.append(bm.verts.new((r_out * ca, r_out * sa, z0)))
            v_ot.append(bm.verts.new((r_out * ca, r_out * sa, z1)))
            v_it.append(bm.verts.new((r_in * ca, r_in * sa, z1)))
        for i in range(segs):
            j = (i + 1) % segs
            u0 = u_repeats * i / segs
            u1 = u_repeats * (i + 1) / segs
            # Top face (visible from aerial & 3/4 views)
            f_top = bm.faces.new([v_it[i], v_ot[i], v_ot[j], v_it[j]])
            # Outer bevel wall
            f_out = bm.faces.new([v_ob[i], v_ob[j], v_ot[j], v_ot[i]])
            # Inner wall
            f_in = bm.faces.new([v_it[i], v_it[j], v_ib[j], v_ib[i]])
            # Bottom face
            f_bot = bm.faces.new([v_ib[i], v_ib[j], v_ob[j], v_ob[i]])
            for fc, v_lo, v_hi in ((f_top, 0.0, 1.0), (f_out, 0.0, 1.0), (f_in, 0.0, 1.0), (f_bot, 0.0, 1.0)):
                fc.material_index = 0
                fc.smooth = False
            f_top.loops[0][uv_layer].uv = (u0, 0.0)
            f_top.loops[1][uv_layer].uv = (u0, 1.0)
            f_top.loops[2][uv_layer].uv = (u1, 1.0)
            f_top.loops[3][uv_layer].uv = (u1, 0.0)
            for fc in (f_out, f_in, f_bot):
                fc.loops[0][uv_layer].uv = (u0, 0.0)
                fc.loops[1][uv_layer].uv = (u1, 0.0)
                fc.loops[2][uv_layer].uv = (u1, 1.0)
                fc.loops[3][uv_layer].uv = (u0, 1.0)

    # Outer main charging halo (sleek 0.09m world ring; world r = 1.24..1.33m, well inside dropoff white_out_r=1.449m)
    # Local z=0.500..0.540 -> world z=0.250..0.270m (clears hub white_mark 0.240m, module 0.180m, dropoff 0.153m!)
    add_flat_ring(2.48, 2.66, 0.500, 0.540, segs=64, u_repeats=4.0)
    # Inner slim stabilizer hairline (world r = 1.11..1.145m; cleanly outside rotor guards r=0.99m!)
    add_flat_ring(2.22, 2.29, 0.500, 0.536, segs=64, u_repeats=4.0)

    # 4 sleek radial energy-feed strips pointing inward at the 4 skid corners (stopping at r=1.80 local = 0.90m world, clear of body/skids/pods!)
    pad_targets = [(-0.620, 0.560), (-0.620, -0.560), (0.630, 0.560), (0.630, -0.560)]
    for px, py in pad_targets:
        d = Vector((px, py, 0.0)).normalized()
        p_out = d * 2.50
        p_in = d * 1.80
        n_side = Vector((-d.y, d.x, 0.0))
        hw = 0.028
        z0, z1 = 0.500, 0.536
        # Bottom and top corners at outer (u=0) and inner (u=1.5) ends
        b0 = bm.verts.new((p_out.x - n_side.x * hw, p_out.y - n_side.y * hw, z0))
        b1 = bm.verts.new((p_out.x + n_side.x * hw, p_out.y + n_side.y * hw, z0))
        b2 = bm.verts.new((p_in.x + n_side.x * hw,  p_in.y + n_side.y * hw,  z0))
        b3 = bm.verts.new((p_in.x - n_side.x * hw,  p_in.y - n_side.y * hw,  z0))
        t0 = bm.verts.new((p_out.x - n_side.x * hw, p_out.y - n_side.y * hw, z1))
        t1 = bm.verts.new((p_out.x + n_side.x * hw, p_out.y + n_side.y * hw, z1))
        t2 = bm.verts.new((p_in.x + n_side.x * hw,  p_in.y + n_side.y * hw,  z1))
        t3 = bm.verts.new((p_in.x - n_side.x * hw,  p_in.y - n_side.y * hw,  z1))
        faces = [
            ([t0, t1, t2, t3], [(0.0, 0.0), (0.0, 1.0), (1.5, 1.0), (1.5, 0.0)]),  # top
            ([b3, b2, b1, b0], [(1.5, 0.0), (1.5, 1.0), (0.0, 1.0), (0.0, 0.0)]),  # bot
            ([b0, b1, t1, t0], [(0.0, 0.0), (0.0, 1.0), (0.0, 1.0), (0.0, 0.0)]),
            ([b1, b2, t2, t1], [(0.0, 0.0), (1.5, 0.0), (1.5, 1.0), (0.0, 1.0)]),
            ([b2, b3, t3, t2], [(1.5, 0.0), (1.5, 1.0), (1.5, 1.0), (1.5, 0.0)]),
            ([b3, b0, t0, t3], [(1.5, 0.0), (0.0, 0.0), (0.0, 1.0), (1.5, 1.0)]),
        ]
        for vs, uvs in faces:
            fc = bm.faces.new(vs)
            fc.material_index = 0
            fc.smooth = False
            for lp, uv in zip(fc.loops, uvs):
                lp[uv_layer].uv = uv

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("charge_ring_pad_mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(bmats["charge_ring"])
    obj = bpy.data.objects.new("charge_ring_pad", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent_obj
    obj.location = (0.0, 0.0, 0.0)
    return obj


# ---------------------------------------------------------------------------
# TF3 Animated Emissive Material & SoC Charging Animation Exporters
# ---------------------------------------------------------------------------
def write_animated_emissive_mtl(mat_dir: Path, mat_name: str, base_rgb: tuple[float, float, float],
                                emissive_scale: float, uv_speed_x: float = 0.0,
                                pulse_width: int = 64, pulse_min: float = 0.38):
    """Write TF3-verified 24/7 EMISSIVE .mtl with optional GPU UV-scroll pulse (no CPU cost)."""
    tex_dir = mat_dir / "tex"
    tex_dir.mkdir(parents=True, exist_ok=True)
    tex_fn = f"{mat_name}_emi.dds"

    lin = np.array(base_rgb, dtype=np.float32)
    if uv_speed_x != 0.0:
        # Smooth periodic brightness crest along U so uvSpeed.x creates a flowing charge pulse
        xs = np.linspace(0.0, 2.0 * math.pi, pulse_width, endpoint=False)
        wave = pulse_min + (1.0 - pulse_min) * (0.5 + 0.5 * np.cos(xs)) ** 1.6
        # Shape slightly into linear RGB then convert to sRGB for DXT1
        rgb_lin = np.clip(wave[None, :, None] * lin[None, None, :], 0.0, 1.0)
        rgb_lin = np.repeat(rgb_lin, 4, axis=0)
        rgb_srgb = np.clip(np.round(tf3.linear_to_srgb(rgb_lin) * 255.0), 0, 255).astype(np.uint8)
    else:
        srgb = np.clip(np.round(tf3.linear_to_srgb(lin) * 255.0), 0, 255).astype(np.uint8)
        rgb_srgb = np.broadcast_to(srgb[None, None, :], (4, 4, 3)).copy()

    tf3.write_dds(str(tex_dir / tex_fn), rgb_srgb, is_dxt5=False)

    tex_anim_lua = ""
    if uv_speed_x != 0.0:
        tex_anim_lua = f"""\t\ttex_animation = {{
\t\t\tfragmentProperties = {{
\t\t\t\t{{
\t\t\t\t\tuvSpeed = {{ {uv_speed_x:.3f}, 0, }},
\t\t\t\t}},
\t\t\t}},
\t\t}},
"""

    content = f"""function data()
return {{
\t__version = "",
\torder = 0,
\tparams = {{
\t\temissive_scale = {{
\t\t\tfragmentProperties = {{
\t\t\t\t{{
\t\t\t\t\temissiveScale = {{ {emissive_scale:.3f}, {emissive_scale:.3f}, {emissive_scale:.3f}, }},
\t\t\t\t\tfromTime = 0,
\t\t\t\t\ttoTime = 24,
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t\tlight_receiver = {{
\t\t\tfragmentProperties = {{
\t\t\t\t{{
\t\t\t\t\tisLegacyMaterial = false,
\t\t\t\t\tlightMask = 2,
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t\tmap_emissive = {{
\t\t\tfragmentSamplers = {{
\t\t\t\temissiveTex = {{
\t\t\t\t\tfileName = "tex/{tex_fn}",
\t\t\t\t\ttype = "TWOD",
\t\t\t\t\twrapS = "REPEAT",
\t\t\t\t\twrapT = "REPEAT",
\t\t\t\t}},
\t\t\t}},
\t\t}},
{tex_anim_lua}\t}},
\ttype = "EMISSIVE",
}}
end
"""
    mtl_fn = f"{mat_name}.mtl"
    (mat_dir / mtl_fn).write_text(content, encoding="utf-8", newline="\n")
    return mtl_fn


def write_soc_animations(ani_dir: Path):
    """Write TF3-verified .ani files for 4-segment SoC bar (props_on steady, props_off charge chase)."""
    ani_dir.mkdir(parents=True, exist_ok=True)
    id_m = "{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, },"
    z_m = "{ 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, },"

    def write_ani(fn: str, times: list[int], mats: list[str]):
        txt = (
            "function data()\nreturn {\n"
            f"\ttimes = {{ {', '.join(str(t) for t in times)}, }},\n"
            "\ttransfs = {\n"
            + "\n".join(f"\t\t{m}" for m in mats)
            + "\n\t},\n}\nend\n"
        )
        (ani_dir / fn).write_text(txt, encoding="utf-8", newline="\n")

    # Flight state (props_on): all 4 emerald SoC bars glow steady
    write_ani("soc_steady.ani", [0], [id_m])

    # Docked / charging state (props_off): 2000ms sequential fast-charge bar fill (1->2->3->4->hold->repeat)
    # Bar 1 stays lit 100% of the cycle so the battery pack never looks dark & anchors the cyan-emerald point light.
    write_ani("soc_charge_1.ani", [0, 2000], [id_m, id_m])
    write_ani("soc_charge_2.ani", [0, 299, 300, 1799, 1800, 2000], [z_m, z_m, id_m, id_m, z_m, z_m])
    write_ani("soc_charge_3.ani", [0, 649, 650, 1799, 1800, 2000], [z_m, z_m, id_m, id_m, z_m, z_m])
    write_ani("soc_charge_4.ani", [0, 999, 1000, 1799, 1800, 2000], [z_m, z_m, id_m, id_m, z_m, z_m])

    # Landed/loading inductive charging halo (open_* -> scale 0->1, close_* -> scale 1->0; node.transf stays identity!)
    write_ani("ring_on_dock.ani", [0, 200], [z_m, id_m])
    write_ani("ring_off_depart.ani", [0, 200], [id_m, z_m])


# ---------------------------------------------------------------------------
# Pure-Python TGA writer & RGBA image helpers (no PIL dependency inside Blender)
# ---------------------------------------------------------------------------
def write_tga_bgra(path: Path, rgba_u8: np.ndarray):
    """Write top-down (H, W, 4) uint8 RGBA array as uncompressed 32-bit BGRA TGA (bottom-left origin)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w, _ = rgba_u8.shape
    flipped = rgba_u8[::-1]  # bottom-to-top
    bgra = flipped[..., [2, 1, 0, 3]].copy()
    header = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 8)
    with open(path, "wb") as f:
        f.write(header)
        f.write(bgra.tobytes())


def resize_rgba_bilinear(src: np.ndarray, tw: int, th: int) -> np.ndarray:
    h, w, c = src.shape
    if h == th and w == tw:
        return src
    ys = np.linspace(0, h - 1, th)
    xs = np.linspace(0, w - 1, tw)
    y0 = np.floor(ys).astype(int)
    x0 = np.floor(xs).astype(int)
    y1 = np.minimum(y0 + 1, h - 1)
    x1 = np.minimum(x0 + 1, w - 1)
    wy = (ys - y0)[:, None, None]
    wx = (xs - x0)[None, :, None]
    f = src.astype(np.float32)
    out = (
        f[y0[:, None], x0[None, :]] * (1 - wy) * (1 - wx)
        + f[y0[:, None], x1[None, :]] * (1 - wy) * wx
        + f[y1[:, None], x0[None, :]] * wy * (1 - wx)
        + f[y1[:, None], x1[None, :]] * wy * wx
    )
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def save_variant_icons(stem: str, rendered_rgba: np.ndarray, accent_rgb: tuple[float, float, float]):
    """Write TF3's 5 expected vehicle icons with subtle color-coded badge pill in store view."""
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    store_img = resize_rgba_bilinear(rendered_rgba, 640, 360)
    # Add crisp color-coded accent bar along bottom-left of store card icon (subtle, clean)
    ar, ag, ab = [int(round(v * 255)) for v in accent_rgb]
    store_img[342:352, 24:110, 0] = ar
    store_img[342:352, 24:110, 1] = ag
    store_img[342:352, 24:110, 2] = ab
    store_img[342:352, 24:110, 3] = 255

    small_img = resize_rgba_bilinear(rendered_rgba, 252, 160)
    icon20_img = resize_rgba_bilinear(rendered_rgba, 64, 40)

    # Empty/neutral cblend mask (matches TF3 when no tint mask is used; alpha=0 keeps full original colors)
    cblend_small = np.zeros_like(small_img)
    cblend_20 = np.zeros_like(icon20_img)

    write_tga_bgra(ICON_DIR / f"{stem}_store.tga", store_img)
    write_tga_bgra(ICON_DIR / f"{stem}_icon_small@2x.tga", small_img)
    write_tga_bgra(ICON_DIR / f"{stem}_icon_small_cblend@2x.tga", cblend_small)
    write_tga_bgra(ICON_DIR / f"{stem}_icon20@2x.tga", icon20_img)
    write_tga_bgra(ICON_DIR / f"{stem}_icon20_cblend@2x.tga", cblend_20)


# ---------------------------------------------------------------------------
# Fast EEVEE studio icon & preview rendering
# ---------------------------------------------------------------------------
def setup_icon_render_scene():
    scene = bpy.context.scene
    # Hide any pre-existing studio floor/backdrop meshes so icons have crisp transparent background
    for obj in bpy.data.objects:
        if obj.name.startswith("studio_") or obj.name.startswith("_render") or obj.name == "cargo_box_01":
            obj.hide_render = True
            obj.hide_viewport = True

    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 640
    scene.render.resolution_y = 360
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.0

    # Clean 3-point lighting
    for o in list(bpy.data.objects):
        if o.type in ("LIGHT", "CAMERA"):
            bpy.data.objects.remove(o, do_unlink=True)

    # Front-3/4 camera angled slightly low so the full hex-rotor AND under-belly cargo pod are framed cleanly
    cam_data = bpy.data.cameras.new("icon_cam")
    cam_data.lens = 42.0
    cam_obj = bpy.data.objects.new("icon_cam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_loc = Vector((4.25, -4.55, 0.96))
    target = Vector((0.0, 0.0, 0.46))
    direction = target - cam_loc
    cam_obj.location = cam_loc
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    def add_light(name, ltype, loc, energy, size=2.0, color=(1.0, 1.0, 1.0)):
        ld = bpy.data.lights.new(name, type=ltype)
        ld.energy = energy
        ld.color = color
        if hasattr(ld, "size"):
            ld.size = size
        lo = bpy.data.objects.new(name, ld)
        scene.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((0, 0, 0.45)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    add_light("key", "AREA", (4.2, -4.6, 4.2), 340.0, 4.0, (1.0, 0.98, 0.94))
    add_light("fill", "AREA", (-4.2, -3.0, 1.6), 180.0, 4.5, (0.82, 0.90, 1.0))
    add_light("under_fill", "AREA", (1.8, -2.4, -0.7), 90.0, 3.0, (0.95, 0.97, 1.0))
    add_light("rim", "AREA", (-2.0, 4.2, 2.8), 240.0, 3.5, (0.88, 0.94, 1.0))

    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    bg = next((n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg:
        bg.inputs["Color"].default_value = (0.18, 0.20, 0.24, 1.0)
        bg.inputs["Strength"].default_value = 0.85


def render_current_to_rgba(tmp_png: Path) -> np.ndarray:
    scene = bpy.context.scene
    scene.render.filepath = str(tmp_png)
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(str(tmp_png), check_existing=False)
    w, h = img.size[0], img.size[1]
    raw = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1]  # flip to top-down
    bpy.data.images.remove(img)
    return np.clip(np.round(raw * 255.0), 0, 255).astype(np.uint8)


def save_collage_png(tiles: list[tuple[str, np.ndarray, tuple[float, float, float]]], out_path: Path):
    """Composite 5 variant renders into a clean 3x2 dark-slate preview PNG for quick inspection."""
    tw, th = 640, 360
    cols, rows = 3, 2
    canvas = np.full((rows * th, cols * tw, 4), [34, 38, 46, 255], dtype=np.uint8)
    # Subtle lighter slate floor gradient on each tile
    for idx, (_label, rgba, accent) in enumerate(tiles):
        r = idx // cols
        c = idx % cols
        y0, x0 = r * th, c * tw
        tile_bg = np.full((th, tw, 4), [42, 47, 56, 255], dtype=np.uint8)
        tile_bg[th - 80 :, :] = [52, 58, 69, 255]
        # Accent bar along bottom edge
        ar, ag, ab = [int(round(v * 255)) for v in accent]
        tile_bg[th - 10 :, :, :3] = [ar, ag, ab]
        # Alpha-composite rendered drone onto tile_bg
        a = rgba[..., 3:4].astype(np.float32) / 255.0
        comp = rgba[..., :3].astype(np.float32) * a + tile_bg[..., :3].astype(np.float32) * (1.0 - a)
        tile_bg[..., :3] = np.clip(np.round(comp), 0, 255).astype(np.uint8)
        canvas[y0 : y0 + th, x0 : x0 + tw] = tile_bg

    # Save via Blender image API (pure RGBA PNG)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = bpy.data.images.new("collage", width=cols * tw, height=rows * th, alpha=True)
    img.pixels.foreach_set((canvas[::-1].astype(np.float32) / 255.0).ravel())
    img.filepath_raw = str(out_path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


# ---------------------------------------------------------------------------
# MDL Writer (shares airframe meshes/mats/anims, mounts each variant's pod mesh)
# ---------------------------------------------------------------------------
def build_mdl_text(spec: dict, shared_children_lua: list[str], pod_child_lua: str) -> str:
    all_children = list(shared_children_lua) + [pod_child_lua]
    li = spec["load_indicator"]
    if li is None:
        load_indicator_lua = """\t\tloadIndicator = {
\t\t\tconfigs = { },
\t\t\tslots = { },
\t\t},"""
        li_ref = ""
    else:
        bm0 = li["bbMin"]
        bm1 = li["bbMax"]
        cf = ", ".join(f'"{x}"' for x in li["cargoFormats"])
        gs = ", ".join(str(x) for x in li["gridSize"])
        load_indicator_lua = f"""\t\tloadIndicator = {{
\t\t\tconfigs = {{
\t\t\t\tbay_0 = {{
\t\t\t\t\tcargoBay = {{
\t\t\t\t\t\tbbMax = {{ {bm1[0]}, {bm1[1]}, {bm1[2]}, }},
\t\t\t\t\t\tbbMin = {{ {bm0[0]}, {bm0[1]}, {bm0[2]}, }},
\t\t\t\t\t\tcapacity = {BAL_CAPACITY},
\t\t\t\t\t\tcargoFormats = {{ {cf}, }},
\t\t\t\t\t\tchildId = "drone_root",
\t\t\t\t\t\tgridSize = {{ {gs} }},
\t\t\t\t\t\tsizePolicy = "{li['sizePolicy']}",
\t\t\t\t\t\ttype = "{li['type']}",
\t\t\t\t\t}},
\t\t\t\t}},
\t\t\t}},
\t\t\tslots = {{ }},
\t\t}},"""
        li_ref = "bay_0"

    return f"""function data()
return {{
\tboundingInfo = {{
\t\tbbMax = {{ 22.2899, 11.4715, 6.1, }},
\t\tbbMin = {{ -12.179, -11.4715, -16.8281, }},
\t}},
\tcollider = {{
\t\tparams = {{
\t\t\thalfExtents = {{ 7.82716, 7.5997, 2.7442, }},
\t\t}},
\t\ttransf = {{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -2.20968, -0.0377715, 2.7306, 1, }},
\t\ttype = "BOX",
\t}},
\tlods = {{
\t\t{{
\t\t\tnode = {{
\t\t\t\tname = "RootNode",
\t\t\t\ttransf = {tf3.fmt_transf_col_major()},
\t\t\t\tchildren = {{
\t\t\t\t\t{{
\t\t\t\t\t\tname = "drone_root",
\t\t\t\t\t\t-- 0.50x ultra-compact visual scale; TF3 parks RootNode at padLane end cy+1.50m, so tx=-1.50 centers drone+ring on cy
\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(-1.50, 0.0, 0.0, 0.50)},
\t\t\t\t\t\tchildren = {{
{chr(10).join(all_children)}
\t\t\t\t\t\t}},
\t\t\t\t\t}},
\t\t\t\t}},
\t\t\t}},
\t\t\tvisibleFrom = 0,
\t\t\tvisibleTo = 3500,
\t\t}},
\t}},
\tmetadata = {{
\t\tairVehicle = {{
\t\t\taxles = {{
\t\t\t\t{{ position = {{ -2.18327, 0.625283, }}, radius = 0.625283, }},
\t\t\t\t{{ position = {{ -2.18327, 0.62661, }}, radius = 0.625283, }},
\t\t\t}},
\t\t\tconfig = {{
\t\t\t\taxleRadii = {{ 0.625283, 0.625283, }},
\t\t\t\taxles = {{ "w2_rgt", "w2_lft", }},
\t\t\t\tfakeBogies = {{ {{ }}, }},
\t\t\t\tsteeringParts = {{ }},
\t\t\t\twheelRadii = {{ 0.4, 0.4, }},
\t\t\t\twheels = {{ "w1", }},
\t\t\t}},
\t\t\thasFlaps = true,
\t\t\tisHelicopter = true,
\t\t\tmaxThrust = {BAL_MAX_THRUST},
\t\t\ttimeToFullThrust = {BAL_TIME_TO_FULL},
\t\t\ttopSpeed = {BAL_TOP_SPEED},
\t\t\tweightEmpty = 2300,
\t\t\twheels = {{
\t\t\t\t{{ position = {{ 11.259, 0.4, }}, radius = 0.4, }},
\t\t\t\t{{ position = {{ 11.259, 0.4, }}, radius = 0.4, }},
\t\t\t}},
\t\t\twingArea = 3.409,
\t\t}},
\t\tavailability = {{
\t\t\tyearFrom = 1950,
\t\t\tyearTo = 0,
\t\t}},
\t\tcost = {{
\t\t\tprice = {BAL_PRICE},
\t\t}},
\t\tdescription = {{
\t\t\tdescription = _("{spec['desc_key']}"),
\t\t\tname = _("{spec['name_key']}"),
\t\t}},
\t\temissions = {{
\t\t\tnoise = {{ score = {BAL_NOISE}, }},
\t\t\tpollution = {{ score = {BAL_POLLUTION}, }},
\t\t}},
\t\textent = {{
\t\t\tbbMax = {{ 5.61749, 7.56193, 5.47479, }},
\t\t\tbbMin = {{ -10.0368, -7.63748, -0.0136, }},
\t\t}},
\t\tlightSourceList = {{
\t\t\tlights = {{
\t\t\t\t{{
\t\t\t\t\tcolor = {{ 0.886275, 0.0139023, 0.0139023, }},
\t\t\t\t\tfadeOutStart = 400,
\t\t\t\t\tinvertMask = true,
\t\t\t\t\tlightId = "",
\t\t\t\t\tmask = 32,
\t\t\t\t\tmeshId = "beaconlight",
\t\t\t\t\tmode = "LIGHT",
\t\t\t\t\tradius = 2,
\t\t\t\t\tstrength = 3,
\t\t\t\t\ttransf = {{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0.05, 1, }},
\t\t\t\t\ttype = "POINT",
\t\t\t\t\tvisibleFrom = -1,
\t\t\t\t\tvisibleTo = 600,
\t\t\t\t}},
\t\t\t\t{{
\t\t\t\t\tcolor = {{ 0.05, 0.90, 0.65, }},
\t\t\t\t\tfadeOutStart = 350,
\t\t\t\t\tinvertMask = true,
\t\t\t\t\tlightId = "",
\t\t\t\t\tmask = 32,
\t\t\t\t\tmeshId = "battery_soc_1",
\t\t\t\t\tmode = "LIGHT",
\t\t\t\t\tradius = 1.8,
\t\t\t\t\tstrength = 1.4,
\t\t\t\t\ttransf = {{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.195, 0, 0.09, 1, }},
\t\t\t\t\ttype = "POINT",
\t\t\t\t\tvisibleFrom = -1,
\t\t\t\t\tvisibleTo = 500,
\t\t\t\t}},
\t\t\t\t{{
\t\t\t\t\tcolor = {{ 0.05, 0.92, 0.68, }},
\t\t\t\t\tfadeOutStart = 400,
\t\t\t\t\tinvertMask = true,
\t\t\t\t\tlightId = "",
\t\t\t\t\tmask = 32,
\t\t\t\t\tmeshId = "charge_ring_pad",
\t\t\t\t\tmode = "LIGHT",
\t\t\t\t\tradius = 3.0,
\t\t\t\t\tstrength = 1.8,
\t\t\t\t\ttransf = {{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0.35, 1, }},
\t\t\t\t\ttype = "POINT",
\t\t\t\t\tvisibleFrom = -1,
\t\t\t\t\tvisibleTo = 600,
\t\t\t\t}},
\t\t\t}},
\t\t}},
{load_indicator_lua}
\t\tmaintenance = {{
\t\t\tlifespan = {BAL_LIFESPAN},
\t\t\trunningCosts = {BAL_RUNNING_COSTS},
\t\t}},
\t\tseatProvider = {{
\t\t\tcrewModels = {{ }},
\t\t\tdrivingLicense = "HELICOPTER",
\t\t\tseats = {{ }},
\t\t}},
\t\tsoundConfig = {{
\t\t\tsoundSet = {{
\t\t\t\tname = "::/vehicle/helicopter/shared/sound/helicopter_light.snd",
\t\t\t}},
\t\t}},
\t\ttransformatorConfig = {{
\t\t\tskipFromLod = 3,
\t\t\ttransformator = {{
\t\t\t\tname = "::/vehicle/shared/default_air.trf",
\t\t\t}},
\t\t}},
\t\ttransportVehicle = {{
\t\t\tcarrier = "AIR",
\t\t\tcomfortFactor = 0,
\t\t\tcompartments = {{
\t\t\t\t{{
\t\t\t\t\tloadConfigs = {{
\t\t\t\t\t\t{{
\t\t\t\t\t\t\tcargoEntry = {{
\t\t\t\t\t\t\t\tcapacity = {BAL_CAPACITY},
\t\t\t\t\t\t\t\tcargoTypeSet = {{
\t\t\t\t\t\t\t\t\tcargoClassesExcluded = {{ }},
\t\t\t\t\t\t\t\t\tcargoClassesIncluded = {{ "{spec['cargo_class']}", }},
\t\t\t\t\t\t\t\t\tcargoTypesExcluded = {{ }},
\t\t\t\t\t\t\t\t\tcargoTypesIncluded = {{ }},
\t\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\t\tloadIndicator = "{li_ref}",
\t\t\t\t\t\t\t\tseats = {{ }},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\ttoHide = {{ }},
\t\t\t\t\t\t}},
\t\t\t\t\t}},
\t\t\t\t}},
\t\t\t}},
\t\t\tengineTransportModes = {{ "HELICOPTER", }},
\t\t\tfilterTags = {{ "drone", }},
\t\t\tgroupFileName = "",
\t\t\tloadSpeed = {spec['load_speed']},
\t\t\ttransportModes = {{ "HELICOPTER", }},
\t\t}},
\t}},
\tversion = 2,
}}
end
"""


def main():
    bpy.ops.wm.open_mainfile(filepath=str(EXPORTS_DIR / "delivery_drone.blend"))
    drone_root = bpy.data.objects["drone_root"]

    # Clean output msh/mat/ani/icons for drone (keep clean 1:1 assets!)
    msh_dir = DRONE_OUT_DIR / "msh"
    mat_dir = DRONE_OUT_DIR / "mat"
    ani_dir = DRONE_OUT_DIR / "ani"
    for d in (msh_dir, mat_dir, ani_dir, ICON_DIR):
        if d.is_dir():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)
    # Remove any stale delivery_drone*.mdl
    for old in DRONE_OUT_DIR.glob("delivery_drone*.mdl"):
        old.unlink()

    tf3.write_rotor_animations(str(ani_dir))
    write_soc_animations(ani_dir)

    # 0. Build top-spine quick-swap battery pack, 4-segment SoC bar, cheek charge strips & copper skid pads
    bmats = _get_battery_materials()
    build_battery_pack_module(drone_root, bmats)
    for soc_idx, soc_x in enumerate(SOC_BAR_XS, start=1):
        build_soc_led_segment(soc_idx, soc_x, drone_root, bmats)
    build_side_charge_strips(drone_root, bmats)
    build_inductive_skid_pads(drone_root, bmats)
    charge_ring_obj = build_charge_ring_pad(drone_root, bmats)

    # 1. Export shared airframe meshes (body, rotors, lights, battery upgrade, hidden landing gear micro-meshes)
    exported_mats = {}
    # Pre-register TF3-native 24/7 animated EMISSIVE materials (GPU UV-scroll pulse, zero CPU cost!)
    exported_mats["mat_emit_soc_emerald"] = write_animated_emissive_mtl(
        mat_dir, "mat_emit_soc_emerald", (0.04, 0.96, 0.42), emissive_scale=14.0, uv_speed_x=0.0
    )
    exported_mats["mat_emit_charge_strip"] = write_animated_emissive_mtl(
        mat_dir, "mat_emit_charge_strip", (0.04, 0.88, 0.74), emissive_scale=12.0,
        uv_speed_x=0.45, pulse_width=64, pulse_min=0.35,
    )
    exported_mats["mat_emit_charge_ring"] = write_animated_emissive_mtl(
        mat_dir, "mat_emit_charge_ring", (0.03, 0.90, 0.56), emissive_scale=22.0,
        uv_speed_x=0.55, pulse_width=64, pulse_min=0.22,
    )
    shared_children_lua = []
    shared_tris = 0

    rubber_mat = bpy.data.materials.get("mat_rubber")
    if rubber_mat is not None:
        rs = tf3.safe_name(rubber_mat.name)
        exported_mats[rs] = tf3.write_mtl_and_textures(rubber_mat, str(mat_dir))
        gear_mtl = f"mat/{exported_mats[rs]}"
    else:
        gear_mtl = "mat/mat_rubber.mtl"

    gear_nodes = [
        ("w1",     ( 0.46,  0.00, 0.03), 0.004),
        ("w2_rgt", (-0.46, -0.56, 0.03), 0.010),
        ("w2_lft", (-0.46,  0.56, 0.03), 0.010),
    ]
    for gear_name, pos, half_sz in gear_nodes:
        gear_msh = tf3.write_micro_box_msh(str(msh_dir), gear_name, half_sz)
        shared_tris += 12
        shared_children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tmaterials = {{ "{gear_mtl}", }},
\t\t\t\t\t\t\tmesh = "msh/{gear_msh}",
\t\t\t\t\t\t\tname = "{gear_name}",
\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(pos[0], pos[1], pos[2])},
\t\t\t\t\t\t}},""")

    for obj in sorted(list(bpy.data.objects), key=lambda x: x.name):
        if obj.type != "MESH" or obj.parent is None or obj.parent.name != "drone_root":
            continue
        if obj.name == "cargo_box_01":
            continue
        msh_fn, used_mtls, tris = tf3.export_mesh_object(obj, str(msh_dir), obj.name, str(mat_dir), "mat/", exported_mats)
        shared_tris += tris
        loc = obj.location
        rot_z = obj.rotation_euler.z
        if obj.name.startswith("rotor_"):
            idx = int(obj.name.split("_")[1])
            spin_ani = "ani/rotor_spin_cw.ani" if (idx % 2 == 1) else "ani/rotor_spin_ccw.ani"
            shared_children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tname = "{obj.name}_mount",
\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t\tchildren = {{
\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\tanimations = {{
\t\t\t\t\t\t\t\t\t\tprops_off = {{ params = {{ id = "ani/rotor_idle.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t\t\t\tprops_on = {{ params = {{ id = "{spin_ani}", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\t\t\tmaterials = {tf3.fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major()},
\t\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t}},""")
        elif obj.name == "beaconlight":
            shared_children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tanimations = {{
\t\t\t\t\t\t\t\tbeacon_lights = {{ params = {{ id = "::/vehicle/shared/ani/beacon_lights.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\tmaterials = {tf3.fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t}},""")
        elif obj.name == "strobelight":
            shared_children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tanimations = {{
\t\t\t\t\t\t\t\tstrobe_lights = {{ params = {{ id = "::/vehicle/shared/ani/strobe_lights.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\tmaterials = {tf3.fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t}},""")
        elif obj.name.startswith("battery_soc_"):
            soc_idx = int(obj.name.split("_")[-1])
            shared_children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tanimations = {{
\t\t\t\t\t\t\t\tprops_off = {{ params = {{ id = "ani/soc_charge_{soc_idx}.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t\tprops_on = {{ params = {{ id = "ani/soc_steady.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\tmaterials = {tf3.fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t}},""")
        elif obj.name == "charge_ring_pad":
            shared_children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tanimations = {{
\t\t\t\t\t\t\t\tclose_all_doors = {{ params = {{ id = "ani/ring_off_depart.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t\tclose_doors_cargo = {{ params = {{ id = "ani/ring_off_depart.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t\topen_all_doors = {{ params = {{ id = "ani/ring_on_dock.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t\topen_doors_cargo = {{ params = {{ id = "ani/ring_on_dock.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\tmaterials = {tf3.fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t}},""")
        else:
            shared_children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tmaterials = {tf3.fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t}},""")

    # 2. Build all 5 cargo pod meshes, export each pod + .mdl, and save .blend with all pods
    pod_objects = {}
    for spec in VARIANTS:
        pname = spec["pod_name"]
        pod_obj = POD_BUILDERS[pname](drone_root)
        pod_obj.hide_render = True
        pod_obj.hide_viewport = True
        pod_objects[pname] = pod_obj

        msh_fn, used_mtls, tris = tf3.export_mesh_object(pod_obj, str(msh_dir), pname, str(mat_dir), "mat/", exported_mats)
        pod_child_lua = f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tmaterials = {tf3.fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{pname}",
\t\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major()},
\t\t\t\t\t\t}},"""
        mdl_path = DRONE_OUT_DIR / f"{spec['stem']}.mdl"
        mdl_path.write_text(build_mdl_text(spec, shared_children_lua, pod_child_lua), encoding="utf-8", newline="\n")
        print(f"[OK] {spec['stem']}.mdl ({spec['cargo_class']}, pod={tris} tris, total={shared_tris + tris} tris)")

    # Save variants .blend for future iteration
    bpy.ops.wm.save_as_mainfile(filepath=str(EXPORTS_DIR / "delivery_drone_variants.blend"))

    # 3. Render 5 crisp transparent-alpha icons & a 3x2 collage preview (charging ring OFF for store UI!)
    charge_ring_obj.hide_render = True
    charge_ring_obj.hide_viewport = True
    setup_icon_render_scene()
    tmp_png = EXPORTS_DIR / "_tmp_variant_icon.png"
    collage_tiles = []
    for spec in VARIANTS:
        pname = spec["pod_name"]
        for k, po in pod_objects.items():
            vis = (k == pname)
            po.hide_render = not vis
            po.hide_viewport = not vis
        rgba = render_current_to_rgba(tmp_png)
        save_variant_icons(spec["stem"], rgba, spec["accent_rgb"])
        collage_tiles.append((spec["cargo_class"], rgba, spec["accent_rgb"]))
        print(f"[ICON] Rendered 5 TGAs for {spec['stem']}")

    if tmp_png.exists():
        tmp_png.unlink()

    preview_path = EXPORTS_DIR / "drone_variants_preview.png"
    save_collage_png(collage_tiles, preview_path)
    if ARTIFACT_DIR.is_dir():
        shutil.copy2(preview_path, ARTIFACT_DIR / "drone_variants_preview.png")
    print(f"[PREVIEW] Saved {preview_path}")

    # 4. Render 3-panel battery FX verification sheet (closeup 3/4, top-down aerial, low skid pads)
    for k, po in pod_objects.items():
        po.hide_render = (k != "pod_universal")
        po.hide_viewport = (k != "pod_universal")
    scene = bpy.context.scene
    cam_obj = scene.camera
    cam_data = cam_obj.data
    shots = [
        ("closeup", Vector((1.55, -1.55, 1.72)), Vector((-0.05, 0.0, 0.98)), 48.0),
        ("top",     Vector((0.0,  -0.02, 5.20)), Vector((0.0,  0.0, 0.85)), 40.0),
        ("skid",    Vector((2.05, -2.05, 0.42)), Vector((0.10, -0.25, 0.25)), 44.0),
    ]
    shot_imgs = []
    tmp_shot = EXPORTS_DIR / "_tmp_fx_shot.png"
    for sname, cloc, ctgt, lens in shots:
        cam_obj.location = cloc
        cam_obj.rotation_euler = (ctgt - cloc).to_track_quat("-Z", "Y").to_euler()
        cam_data.lens = lens
        rgba = render_current_to_rgba(tmp_shot)
        shot_imgs.append(rgba)
    if tmp_shot.exists():
        tmp_shot.unlink()

    tw, th = 640, 360
    sheet = np.full((th, tw * 3, 4), [34, 38, 46, 255], dtype=np.uint8)
    for i, rgba in enumerate(shot_imgs):
        bg_tile = np.full((th, tw, 4), [42, 47, 56, 255], dtype=np.uint8)
        bg_tile[th - 80 :, :] = [52, 58, 69, 255]
        bg_tile[th - 8 :, :, :3] = [12, 224, 178]
        a = rgba[..., 3:4].astype(np.float32) / 255.0
        comp = rgba[..., :3].astype(np.float32) * a + bg_tile[..., :3].astype(np.float32) * (1.0 - a)
        bg_tile[..., :3] = np.clip(np.round(comp), 0, 255).astype(np.uint8)
        sheet[:, i * tw : (i + 1) * tw] = bg_tile
    fx_path = EXPORTS_DIR / "drone_battery_fx_preview.png"
    img = bpy.data.images.new("fx_sheet", width=tw * 3, height=th, alpha=True)
    img.pixels.foreach_set((sheet[::-1].astype(np.float32) / 255.0).ravel())
    img.filepath_raw = str(fx_path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(fx_path, ARTIFACT_DIR / "drone_battery_fx_preview.png")
    print(f"[PREVIEW] Saved {fx_path} & copied to artifact dir")

    # 5. Render landed-only charging ring comparison (IN-FLIGHT OFF vs LANDED 3/4 ON vs TOP-DOWN ON)
    ring_shots = [
        ("flight_off", Vector((5.80, -5.80, 3.25)), Vector((0.0, 0.0, 0.35)), 34.0, False),
        ("landed_on",  Vector((5.80, -5.80, 3.25)), Vector((0.0, 0.0, 0.35)), 34.0, True),
        ("top_on",     Vector((0.0,  -0.02, 10.60)), Vector((0.0, 0.0, 0.25)), 34.0, True),
    ]
    r_imgs = []
    tmp_r = EXPORTS_DIR / "_tmp_ring_shot.png"
    for rname, cloc, ctgt, lens, show_ring in ring_shots:
        charge_ring_obj.hide_render = not show_ring
        charge_ring_obj.hide_viewport = not show_ring
        cam_obj.location = cloc
        cam_obj.rotation_euler = (ctgt - cloc).to_track_quat("-Z", "Y").to_euler()
        cam_data.lens = lens
        r_imgs.append(render_current_to_rgba(tmp_r))
    if tmp_r.exists():
        tmp_r.unlink()
    charge_ring_obj.hide_render = False
    charge_ring_obj.hide_viewport = False

    rsheet = np.full((th, tw * 3, 4), [34, 38, 46, 255], dtype=np.uint8)
    for i, rgba in enumerate(r_imgs):
        bg_tile = np.full((th, tw, 4), [42, 47, 56, 255], dtype=np.uint8)
        bg_tile[th - 80 :, :] = [52, 58, 69, 255]
        bg_tile[th - 8 :, :, :3] = [12, 224, 178] if i > 0 else [120, 130, 145]
        a = rgba[..., 3:4].astype(np.float32) / 255.0
        comp = rgba[..., :3].astype(np.float32) * a + bg_tile[..., :3].astype(np.float32) * (1.0 - a)
        bg_tile[..., :3] = np.clip(np.round(comp), 0, 255).astype(np.uint8)
        rsheet[:, i * tw : (i + 1) * tw] = bg_tile
    ring_path = EXPORTS_DIR / "drone_charge_ring_preview.png"
    rimg = bpy.data.images.new("ring_sheet", width=tw * 3, height=th, alpha=True)
    rimg.pixels.foreach_set((rsheet[::-1].astype(np.float32) / 255.0).ravel())
    rimg.filepath_raw = str(ring_path)
    rimg.file_format = "PNG"
    rimg.save()
    bpy.data.images.remove(rimg)
    shutil.copy2(ring_path, ARTIFACT_DIR / "drone_charge_ring_preview.png")
    print(f"[PREVIEW] Saved {ring_path} & copied to artifact dir")
    print(f"DONE! Shared tris={shared_tris}, total exported drone materials: {len(exported_mats)}")


if __name__ == "__main__":
    main()
