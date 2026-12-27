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
ARTIFACT_DIR = Path(r"C:\Users\Pei Li\.gemini\antigravity\brain\2c218b25-fc45-4367-905a-d9b44576086e")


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
BAL_CAPACITY = 12         # 3 UI units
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
\t\t\t\t\t\t-- 0.50x ultra-compact visual scale; tx=-1.60 centers drone on D pad (measured from in-game screenshots)
\t\t\t\t\t\ttransf = {tf3.fmt_transf_col_major(-1.60, 0.0, 0.0, 0.50)},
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

    # 1. Export shared airframe meshes (body, rotors, lights, hidden landing gear micro-meshes)
    exported_mats = {}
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

    # 3. Render 5 crisp transparent-alpha icons & a 3x2 collage preview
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
    print(f"DONE! Total exported drone materials: {len(exported_mats)}")


if __name__ == "__main__":
    main()
