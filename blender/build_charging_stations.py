"""Procedural Blender 5.3.1 builder & TF3 exporter for electric drone
battery-charging & hot-swap station visuals.

Upgrades all 3 drone station assets WITHOUT modifying existing .blend source files,
build_stations.py, export_to_tf3.py, vehicle assets, or any Lua script coordinates:
  1. drone_hub_station.mdl  (38m x 32m apron [-19,19] x [-16,16], main pad (-9, 1) 0.55x)
  2. drone_hub_hangar.mdl   (fast-charge spare battery wall banks beside hangar bay doors)
  3. drone_pad_module.mdl   (8m x 8m module [-4,4] x [-4,4], D pad y=+0.175, 0.50x/0.75x)
  4. drone_dropoff_pad.mdl  (8m x 8m drop-off [-4,4] x [-4,4], D pad y=+0.70, 0.667x/0.85x)
  5. drone_dropoff_maint.mdl (compact urban battery hot-swap kiosk + animated beacon/arm)

Usage (headless Blender 5.3.1):
  "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" --background ^
      --python blender/build_charging_stations.py -- --preview-dir <abs_dir>
  Add --export-tf3 to write .mdl/.msh/.msh.blob/.mtl/.dds/.ani into drone_logistics_1/content/stations/drone/models/
"""

from __future__ import annotations

import math
import os
import shutil
import sys
from typing import Dict, List, Optional, Sequence, Tuple

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import export_to_tf3 as tf3_exp

REPO_ROOT = os.path.dirname(SCRIPT_DIR)
EXPORTS_DIR = os.path.join(REPO_ROOT, "blender", "exports")
CONTENT_DIR = os.path.join(REPO_ROOT, "drone_logistics_1", "content")
MODELS_ROOT = os.path.join(CONTENT_DIR, "stations", "drone", "models")

# Exact verified TF3 animation contract from @fx-verifier (#33)
ANIM_CONFIG = {
    "enabled": True,
    "static_event_name": "forever",
    "ani_subdir": "ani/forever",
    "light_sources_supported": True,
}


# ---------------------------------------------------------------------------
# Color & material helpers (Blender 5.3 safe)
# ---------------------------------------------------------------------------
def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> Tuple[float, float, float, float]:
    h = hex_color.lstrip("#")
    return (
        srgb_to_linear(int(h[0:2], 16) / 255.0),
        srgb_to_linear(int(h[2:4], 16) / 255.0),
        srgb_to_linear(int(h[4:6], 16) / 255.0),
        alpha,
    )


def get_or_make_mat(
    name: str,
    hex_color: str,
    metallic: float = 0.0,
    roughness: float = 0.5,
    specular: float = 0.5,
    emission_hex: Optional[str] = None,
    emission_strength: float = 0.0,
    alpha: float = 1.0,
    transmission: float = 0.0,
    coat: float = 0.0,
) -> bpy.types.Material:
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    out = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out is None:
        out = nodes.new("ShaderNodeOutputMaterial")
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = hex_to_rgba(hex_color, alpha)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    if "Transmission Weight" in bsdf.inputs and transmission > 0.0:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    if "Coat Weight" in bsdf.inputs and coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
    if emission_hex is not None and emission_strength > 0.0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = hex_to_rgba(emission_hex, 1.0)
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def ensure_charging_materials() -> Dict[str, bpy.types.Material]:
    return {
        # Existing shared palette names reused when present
        "concrete_curb": get_or_make_mat("mat_concrete_curb", "#69727B", roughness=0.86, specular=0.25),
        "slate_frame": get_or_make_mat("mat_slate_frame", "#28313D", metallic=0.68, roughness=0.42, specular=0.55),
        "slate_panel": get_or_make_mat("mat_slate_panel", "#475569", metallic=0.42, roughness=0.48, specular=0.45),
        "metal_dark": get_or_make_mat("mat_metal_dark", "#1E293B", metallic=0.72, roughness=0.38, specular=0.55),
        "metal_light": get_or_make_mat("mat_metal_light", "#CBD5E1", metallic=0.35, roughness=0.38, specular=0.5),
        "metal_silver": get_or_make_mat("mat_metal_silver", "#94A3B8", metallic=0.85, roughness=0.28, specular=0.6),
        "amber_safety": get_or_make_mat("mat_amber_safety", "#F59E0B", metallic=0.1, roughness=0.45, coat=0.15),
        "amber_emissive": get_or_make_mat(
            "mat_amber_emissive", "#F59E0B", roughness=0.2, emission_hex="#F59E0B", emission_strength=5.5
        ),
        "cyan_paint": get_or_make_mat("mat_cyan_paint", "#38BDF8", metallic=0.25, roughness=0.28, coat=0.35),
        "cyan_emissive": get_or_make_mat(
            "mat_cyan_emissive", "#38BDF8", roughness=0.2, emission_hex="#38BDF8", emission_strength=6.5
        ),
        "cyan_soft_emissive": get_or_make_mat(
            "mat_cyan_soft_emissive", "#38BDF8", roughness=0.25, emission_hex="#38BDF8", emission_strength=3.2
        ),
        "green_emissive": get_or_make_mat(
            "mat_green_emissive", "#22C55E", roughness=0.2, emission_hex="#22C55E", emission_strength=5.5
        ),
        "tire_rubber": get_or_make_mat("mat_tire_rubber", "#181C22", roughness=0.92, specular=0.15),
        # New dedicated electric battery-charging & hot-swap materials
        "copper_coil": get_or_make_mat(
            "mat_copper_coil", "#D48442", metallic=0.92, roughness=0.26, specular=0.72, coat=0.25
        ),
        "gold_contact": get_or_make_mat(
            "mat_gold_contact", "#E9B44C", metallic=0.94, roughness=0.22, specular=0.78, coat=0.30
        ),
        "emerald_emissive": get_or_make_mat(
            "mat_emerald_emissive", "#10B981", roughness=0.18, emission_hex="#10B981", emission_strength=7.0
        ),
        "emerald_soft_emissive": get_or_make_mat(
            "mat_emerald_soft_emissive", "#34D399", roughness=0.22, emission_hex="#34D399", emission_strength=3.6
        ),
        "battery_pack_body": get_or_make_mat(
            "mat_battery_pack_body", "#1C2430", metallic=0.32, roughness=0.48, specular=0.45
        ),
        "cabinet_slate": get_or_make_mat(
            "mat_cabinet_slate", "#222C38", metallic=0.64, roughness=0.38, specular=0.58
        ),
        "bay_glass": get_or_make_mat(
            "mat_bay_glass", "#7DD3FC", roughness=0.05, specular=0.85, alpha=0.18, transmission=0.78, coat=0.55
        ),
        "coil_strip_standby": get_or_make_mat(
            "mat_coil_strip_standby", "#1A3A40", metallic=0.45, roughness=0.28, specular=0.68, coat=0.45
        ),
        "coil_strip_standby_cyan": get_or_make_mat(
            "mat_coil_strip_standby_cyan", "#1B3347", metallic=0.45, roughness=0.28, specular=0.68, coat=0.45
        ),
        "pad_ring_standby": get_or_make_mat(
            "mat_pad_ring_standby", "#2A5264", metallic=0.35, roughness=0.48, specular=0.45
        ),
        "charge_pulse_emerald": get_or_make_mat(
            "mat_charge_pulse_emerald", "#10B981", roughness=0.18, emission_hex="#10B981", emission_strength=6.5
        ),
        "charge_pulse_cyan": get_or_make_mat(
            "mat_charge_pulse_cyan", "#38BDF8", roughness=0.18, emission_hex="#38BDF8", emission_strength=6.5
        ),
        "conduit_cable": get_or_make_mat(
            "mat_conduit_cable", "#2B323C", metallic=0.18, roughness=0.72, specular=0.28
        ),
        "arm_aluminum": get_or_make_mat(
            "mat_arm_aluminum", "#C2CDD8", metallic=0.84, roughness=0.28, specular=0.65
        ),
    }


# ---------------------------------------------------------------------------
# Minimal crisp MeshBuilder (same clean quad/bevel topology as build_stations.py)
# ---------------------------------------------------------------------------
class LocalMeshBuilder:
    def __init__(self, name: str, col: bpy.types.Collection, origin=(0.0, 0.0, 0.0), rot_z: float = 0.0):
        self.name = name
        self.col = col
        self.origin = tuple(float(v) for v in origin)
        self.rot_z = float(rot_z)
        self.bm = bmesh.new()
        self.mats: List[bpy.types.Material] = []
        self._mat_idx: Dict[str, int] = {}

    def mat_idx(self, mat: bpy.types.Material) -> int:
        if mat.name not in self._mat_idx:
            self._mat_idx[mat.name] = len(self.mats)
            self.mats.append(mat)
        return self._mat_idx[mat.name]

    def _tag(self, faces, mat: bpy.types.Material, smooth: bool = False):
        idx = self.mat_idx(mat)
        for f in faces:
            if f.is_valid:
                f.material_index = idx
                f.smooth = smooth

    def add_box(
        self,
        center: Sequence[float],
        size: Sequence[float],
        mat: bpy.types.Material,
        rot_euler: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        bevel: float = 0.0,
    ):
        sx, sy, sz = size
        xform = (
            Matrix.Translation(Vector(center))
            @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
            @ Matrix.Diagonal((sx, sy, sz, 1.0))
        )
        res = bmesh.ops.create_cube(self.bm, size=1.0, matrix=xform)
        verts = res["verts"]
        faces = list({f for v in verts for f in v.link_faces})
        self._tag(faces, mat, smooth=False)
        if bevel > 0.0:
            edges = list({e for v in verts for e in v.link_edges})
            bev = bmesh.ops.bevel(
                self.bm,
                geom=edges,
                offset=bevel,
                segments=1,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
            idx = self.mat_idx(mat)
            all_f = set(bev.get("faces", []))
            for v in bev.get("verts", []):
                if v.is_valid:
                    all_f.update(v.link_faces)
            for f in faces:
                if f.is_valid:
                    all_f.add(f)
            for f in all_f:
                if f.is_valid:
                    f.material_index = idx
                    f.smooth = False

    def add_box_bounds(self, x0, x1, y0, y1, z0, z1, mat, bevel: float = 0.0):
        self.add_box(
            ((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5),
            (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)),
            mat,
            bevel=bevel,
        )

    def add_cylinder(
        self,
        center: Sequence[float],
        r1: float,
        r2: float,
        depth: float,
        mat: bpy.types.Material,
        segments: int = 16,
        rot_euler: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        smooth: bool = True,
    ):
        xform = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
        res = bmesh.ops.create_cone(
            self.bm,
            cap_ends=True,
            cap_tris=False,
            segments=segments,
            radius1=r1,
            radius2=r2,
            depth=depth,
            matrix=xform,
        )
        faces = list({f for v in res["verts"] for f in v.link_faces})
        idx = self.mat_idx(mat)
        for f in faces:
            if not f.is_valid:
                continue
            f.material_index = idx
            f.smooth = smooth and (len(f.verts) == 4) and abs(f.normal.z) < 0.9

    def add_ring_arc(
        self,
        cx: float,
        cy: float,
        r_in: float,
        r_out: float,
        z0: float,
        z1: float,
        mat: bpy.types.Material,
        start_angle: float = 0.0,
        end_angle: float = math.tau,
        segments: int = 16,
        smooth: bool = False,
    ):
        full = abs((end_angle - start_angle) - math.tau) < 1e-4
        idx = self.mat_idx(mat)
        count = segments if full else segments + 1
        bi, bo, ti, to = [], [], [], []
        for i in range(count):
            ang = start_angle + (end_angle - start_angle) * (i / segments)
            ca, sa = math.cos(ang), math.sin(ang)
            bi.append(self.bm.verts.new((cx + r_in * ca, cy + r_in * sa, z0)))
            bo.append(self.bm.verts.new((cx + r_out * ca, cy + r_out * sa, z0)))
            ti.append(self.bm.verts.new((cx + r_in * ca, cy + r_in * sa, z1)))
            to.append(self.bm.verts.new((cx + r_out * ca, cy + r_out * sa, z1)))

        def mk(vs, sm):
            try:
                f = self.bm.faces.new(vs)
                f.material_index = idx
                f.smooth = sm
            except ValueError:
                pass

        for i in range(segments):
            j = (i + 1) % segments if full else i + 1
            mk((ti[i], to[i], to[j], ti[j]), False)
            mk((bi[j], bo[j], bo[i], bi[i]), False)
            mk((bo[i], bo[j], to[j], to[i]), smooth)
            mk((bi[j], bi[i], ti[i], ti[j]), smooth)
        if not full:
            mk((bi[0], bo[0], to[0], ti[0]), False)
            mk((bo[-1], bi[-1], ti[-1], to[-1]), False)

    def add_tube(self, p0, p1, radius: float, mat: bpy.types.Material, segments: int = 10):
        v0, v1 = Vector(p0), Vector(p1)
        vec = v1 - v0
        length = vec.length
        if length < 1e-5:
            return
        mid = (v0 + v1) * 0.5
        quat = Vector((0.0, 0.0, 1.0)).rotation_difference(vec.normalized())
        xform = Matrix.Translation(mid) @ quat.to_matrix().to_4x4()
        res = bmesh.ops.create_cone(
            self.bm,
            cap_ends=True,
            cap_tris=False,
            segments=segments,
            radius1=radius,
            radius2=radius,
            depth=length,
            matrix=xform,
        )
        self._tag(list({f for v in res["verts"] for f in v.link_faces}), mat, smooth=True)

    def finalize(self) -> bpy.types.Object:
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        mesh = bpy.data.meshes.new(self.name + "_mesh")
        self.bm.to_mesh(mesh)
        self.bm.free()
        for m in self.mats:
            mesh.materials.append(m)
        if not mesh.uv_layers:
            uv_layer = mesh.uv_layers.new(name="UVMap")
            for poly in mesh.polygons:
                n = poly.normal
                ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
                for li in poly.loop_indices:
                    co = mesh.vertices[mesh.loops[li].vertex_index].co
                    if az >= ax and az >= ay:
                        uv = (co.x * 0.25, co.y * 0.25)
                    elif ax >= ay:
                        uv = (co.y * 0.25, co.z * 0.25)
                    else:
                        uv = (co.x * 0.25, co.z * 0.25)
                    uv_layer.data[li].uv = uv
        obj = bpy.data.objects.new(self.name, mesh)
        obj.location = self.origin
        obj.rotation_euler = (0.0, 0.0, self.rot_z)
        self.col.objects.link(obj)
        return obj


# ---------------------------------------------------------------------------
# Hardware Sub-Assemblies (1:1 post-export TF3 meters)
# ---------------------------------------------------------------------------
def add_battery_pack_unit(
    mb: LocalMeshBuilder,
    mats: Dict[str, bpy.types.Material],
    cx: float,
    cy: float,
    cz: float,
    w: float,
    d: float,
    h: float,
    soc_level: int = 4,  # 1..4 segments lit
    front_sign_y: float = -1.0,
):
    """Compact swappable Li-ion battery pack with aluminum latches, amber handle & SoC LED bar."""
    mb.add_box((cx, cy, cz), (w, d, h), mats["battery_pack_body"], bevel=min(0.014, h * 0.12))
    # Aluminum side latch rails (clearly proud of pack side faces)
    for sx in (-1.0, 1.0):
        mb.add_box((cx + sx * (w * 0.48), cy, cz), (w * 0.09, d * 0.88, h * 0.78), mats["arm_aluminum"])
    # Amber quick-pull handle bar on front face
    fy = cy + front_sign_y * (d * 0.50 + 0.012)
    mb.add_box((cx - w * 0.20, fy, cz + h * 0.18), (w * 0.34, 0.020, h * 0.20), mats["amber_safety"])
    # 4-segment State-of-Charge LED bar (crisp dark divider gaps so all 4 LEDs read clearly!)
    seg_w = w * 0.068
    seg_gap = w * 0.030
    start_x = cx + w * 0.055
    bar_w = 4 * seg_w + 3 * seg_gap + 0.025
    mb.add_box((start_x + 1.5 * (seg_w + seg_gap), fy, cz - h * 0.06), (bar_w, 0.016, h * 0.44), mats["metal_dark"])
    for i in range(4):
        sx = start_x + i * (seg_w + seg_gap)
        if i < soc_level:
            if soc_level >= 4:
                smat = mats["emerald_emissive"]
            elif soc_level >= 2:
                smat = mats["cyan_emissive"]
            else:
                smat = mats["amber_emissive"]
        else:
            smat = mats["metal_dark"]
        mb.add_box((sx, fy + front_sign_y * 0.010, cz - h * 0.06), (seg_w, 0.012, h * 0.34), smat)


def build_inductive_pad_upgrade(
    name: str,
    col: bpy.types.Collection,
    mats: Dict[str, bpy.types.Material],
    cx: float,
    cy: float,
    z_apron: float,
    z_asphalt_top: float,
    white_out_r: float,
    cyan_in_r: float,
    pad_skirt_r: float,
    conduit_target_xy: Tuple[float, float],
    scale_factor: float = 1.0,
) -> bpy.types.Object:
    """Flush recessed copper inductive coil ring + emerald/cyan charge strips + 4 gold contact pads + conduit.

    Strictly fits inside the dark asphalt annulus between white dashed circle and outer cyan ring:
    NEVER blocks the 'D' marking and stays flush below the cyan ring & D stroke height!
    """
    mb = LocalMeshBuilder(name, col, origin=(0.0, 0.0, 0.0))

    annulus = cyan_in_r - white_out_r
    assert annulus >= 0.28, f"Annulus too narrow for coil ring: {annulus:.3f}m"

    coil_in_r = white_out_r + annulus * 0.13
    coil_out_r = white_out_r + annulus * 0.56
    strip_in_r = white_out_r + annulus * 0.67
    strip_out_r = white_out_r + annulus * 0.87

    z_base = z_asphalt_top - 0.002
    z_lip = z_asphalt_top + 0.010
    z_coil = z_asphalt_top + 0.012
    z_strip = z_asphalt_top + 0.012

    # 4 diagonal gold contact terminal dimensions (calculated before ring arcs so copper/divider
    # cleanly leave open bays for the terminals with ZERO vertical or XY overlap!).
    contact_r = 0.5 * (coil_in_r + coil_out_r)
    pad_len = 0.42 * scale_factor
    pad_wid = (coil_out_r - coil_in_r) * 1.04
    bezel_t = 0.022
    diag_half_gap = math.atan2(pad_len * 0.5 + bezel_t + 0.015, contact_r)

    # Non-overlapping concentric dark dielectric outer lip (8mm radial gap outside standby strips
    # to eliminate 48-seg vs 6-seg chord touching on dropoff/hub/pad_module)
    mb.add_ring_arc(cx, cy, strip_out_r + 0.008, strip_out_r + 0.028, z_base, z_lip, mats["metal_dark"], segments=48)

    # 8 curved brushed-copper inductive coil segments, inner/middle dielectric lip arcs, and
    # 8 standby diffuser strips — strictly non-overlapping in XY and clear of the 4 diagonal
    # gold contact bays.
    n_seg = 8
    cardinal_half_gap = 0.0425
    for i in range(n_seg):
        a_start_raw = i * (math.tau / n_seg)
        a_end_raw = (i + 1) * (math.tau / n_seg)
        # Odd boundaries are diagonals (45, 135, 225, 315 deg) where contact terminals sit
        g0 = diag_half_gap if (i % 2 == 1) else cardinal_half_gap
        g1 = diag_half_gap if ((i + 1) % 2 == 1) else cardinal_half_gap
        a0 = a_start_raw + g0
        a1 = a_end_raw - g1
        if a1 > a0 + 0.02:
            mb.add_ring_arc(cx, cy, coil_in_r - 0.027, coil_in_r - 0.005, z_base, z_lip, mats["metal_dark"], a0, a1, segments=6)
            mb.add_ring_arc(cx, cy, coil_in_r, coil_out_r, z_base, z_coil, mats["copper_coil"], a0, a1, segments=6)
            mb.add_ring_arc(cx, cy, coil_out_r + 0.005, strip_in_r - 0.005, z_base, z_lip, mats["metal_dark"], a0, a1, segments=6)
        # Standby diffuser strips sit radially outside the contact terminals (full 8-segment rhythm)
        sa0 = a_start_raw + cardinal_half_gap + 0.02
        sa1 = a_end_raw - cardinal_half_gap - 0.02
        smat = mats["coil_strip_standby"] if (i % 2 == 0) else mats["coil_strip_standby_cyan"]
        mb.add_ring_arc(cx, cy, strip_in_r, strip_out_r, z_base, z_strip, smat, sa0, sa1, segments=6)

    # 4 flush brushed-gold contact pads at diagonals (45, 135, 225, 315 deg)
    # Hollow 4-piece bezel frame around the gold plate + raised standby indicator dots on bezel ends
    # so NO horizontal faces overlap anywhere in the contact pad assembly!
    for deg in (45.0, 135.0, 225.0, 315.0):
        ang = math.radians(deg)
        dx, dy = math.cos(ang), math.sin(ang)
        tx, ty = -dy, dx
        px = cx + contact_r * dx
        py = cy + contact_r * dy
        # Hollow dark dielectric bezel frame (4 non-overlapping edge bars, z_base .. z_asphalt_top + 0.011)
        bz_c = 0.5 * (z_base + (z_asphalt_top + 0.011))
        bz_h = (z_asphalt_top + 0.011) - z_base
        for sr in (-1.0, 1.0):
            r_off = sr * (pad_wid * 0.5 + bezel_t * 0.5)
            mb.add_box(
                (px + dx * r_off, py + dy * r_off, bz_c),
                (bezel_t, pad_len + bezel_t * 2.0, bz_h),
                mats["metal_dark"],
                rot_euler=(0.0, 0.0, ang),
            )
        for st in (-1.0, 1.0):
            t_off = st * (pad_len * 0.5 + bezel_t * 0.5)
            mb.add_box(
                (px + tx * t_off, py + ty * t_off, bz_c),
                (pad_wid, bezel_t, bz_h),
                mats["metal_dark"],
                rot_euler=(0.0, 0.0, ang),
            )
        # Flush gold contact pad plate strictly inside hollow bezel (z_base .. z_asphalt_top + 0.014)
        gp_c = 0.5 * (z_base + (z_asphalt_top + 0.014))
        gp_h = (z_asphalt_top + 0.014) - z_base
        mb.add_box(
            (px, py, gp_c),
            (pad_wid, pad_len, gp_h),
            mats["gold_contact"],
            rot_euler=(0.0, 0.0, ang),
        )
        # Standby indicator bars seated cleanly on the bezel ends (no overlap with gold plate!)
        for st in (-1.0, 1.0):
            t_off = st * (pad_len * 0.5 + bezel_t * 0.5)
            mb.add_box(
                (px + tx * t_off, py + ty * t_off, z_asphalt_top + 0.015),
                (pad_wid * 0.34, bezel_t * 0.85, 0.008),
                mats["coil_strip_standby"],
                rot_euler=(0.0, 0.0, ang),
            )

    # Flush armored power-feed conduit trunk running from pad skirt edge straight to kiosk plinth
    tx_end, ty_end = conduit_target_xy
    vx, vy = tx_end - cx, ty_end - cy
    dist = math.hypot(vx, vy)
    if dist > pad_skirt_r + 0.15:
        ux, uy = vx / dist, vy / dist
        p0x, p0y = cx + ux * (pad_skirt_r - 0.06), cy + uy * (pad_skirt_r - 0.06)
        p1x, p1y = tx_end, ty_end
        seg_len = math.hypot(p1x - p0x, p1y - p0y)
        yaw = math.atan2(p1y - p0y, p1x - p0x)
        mid_x, mid_y = 0.5 * (p0x + p1x), 0.5 * (p0y + p1y)
        conduit_w = 0.16 * scale_factor
        conduit_h = 0.026
        mb.add_box((mid_x, mid_y, z_apron + conduit_h * 0.5), (seg_len, conduit_w, conduit_h), mats["conduit_cable"], rot_euler=(0, 0, yaw), bevel=0.006)
        # Unlit standby diffuser stripe down top of conduit (10mm proud of conduit top)
        mb.add_box((mid_x, mid_y, z_apron + conduit_h + 0.005), (seg_len * 0.96, conduit_w * 0.28, 0.010), mats["coil_strip_standby"], rot_euler=(0, 0, yaw))
        # Steel hold-down saddle clamps
        n_clamps = max(2, int(seg_len / 0.65) + 1)
        for k in range(n_clamps):
            t = k / max(1, n_clamps - 1)
            clx = p0x + (p1x - p0x) * t
            cly = p0y + (p1y - p0y) * t
            mb.add_box((clx, cly, z_apron + (conduit_h + 0.018) * 0.5), (0.06, conduit_w + 0.07, conduit_h + 0.018), mats["amber_safety"], rot_euler=(0, 0, yaw))
        # Pad-rim armored junction box (standby dark diffuser cap)
        mb.add_box((p0x + ux * 0.08, p0y + uy * 0.08, z_apron + 0.045), (0.24 * scale_factor, 0.26 * scale_factor, 0.09), mats["slate_frame"], rot_euler=(0, 0, yaw), bevel=0.01)
        mb.add_box((p0x + ux * 0.08, p0y + uy * 0.08, z_apron + 0.096), (0.12 * scale_factor, 0.14 * scale_factor, 0.014), mats["coil_strip_standby"], rot_euler=(0, 0, yaw))

    return mb.finalize()


def build_battery_swap_cabinet(
    name: str,
    col: bpy.types.Collection,
    mats: Dict[str, bpy.types.Material],
    cx: float,
    cy: float,
    z_base: float,
    yaw: float = 0.0,
    variant: str = "hub",  # "hub" | "module" | "dropoff"
) -> List[bpy.types.Object]:
    """Build industrial battery hot-swap cabinet + separate animatable beacon, swap arm, and SoC bar nodes.

    Local front faces -Y; yaw rotates the assembly cleanly around (cx, cy, z_base).
    All returned objects are positioned in world coordinates with their own local pivot for animation!
    """
    if variant == "hub":
        w_cab, d_cab, h_cab = 2.55, 0.96, 2.28
        bay_x, bay_w = -0.48, 1.24
        pack_h, pack_count = 0.27, 4
        with_rectifier = True
        with_tools = False
        plinth_pad = 0.12
    elif variant == "dropoff":
        w_cab, d_cab, h_cab = 1.48, 0.72, 1.98
        bay_x, bay_w = -0.24, 0.80
        pack_h, pack_count = 0.22, 4
        with_rectifier = False
        with_tools = True
        plinth_pad = 0.08
    else:  # "module"
        w_cab, d_cab, h_cab = 0.96, 0.56, 1.80
        bay_x, bay_w = 0.0, 0.74
        pack_h, pack_count = 0.21, 3
        with_rectifier = False
        with_tools = False
        plinth_pad = 0.05

    plinth_h = 0.10
    z_body = plinth_h
    objs: List[bpy.types.Object] = []

    ca, sa = math.cos(yaw), math.sin(yaw)

    def to_world(lx: float, ly: float, lz: float) -> Tuple[float, float, float]:
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca, z_base + lz)

    # 1. Main static cabinet housing + glazed battery bay + stacked Li-ion packs
    mb = LocalMeshBuilder(name, col, origin=(cx, cy, z_base), rot_z=yaw)
    mb.add_box((0.0, 0.0, plinth_h * 0.5), (w_cab + plinth_pad * 2, d_cab + plinth_pad * 2, plinth_h), mats["concrete_curb"], bevel=0.015)

    # Main dark slate body (leave shallow front recess for glazed battery bay)
    mb.add_box((0.0, 0.0, z_body + h_cab * 0.5), (w_cab, d_cab, h_cab), mats["cabinet_slate"], bevel=0.025)

    # Safety-amber lower kickplate wrapping front & sides (non-overlapping corners)
    mb.add_box((0.0, -d_cab * 0.5 - 0.010, z_body + 0.13), (w_cab + 0.04, 0.02, 0.20), mats["amber_safety"])
    mb.add_box((0.0,  d_cab * 0.5 + 0.010, z_body + 0.13), (w_cab + 0.04, 0.02, 0.20), mats["amber_safety"])
    for sx in (-1.0, 1.0):
        mb.add_box((sx * (w_cab * 0.5 + 0.010), 0.0, z_body + 0.13), (0.02, d_cab, 0.20), mats["amber_safety"])

    # Overhanging sloped weather canopy hood + wrap-around glowing cyan/emerald header strips
    mb.add_box((0.0, -0.04, z_body + h_cab + 0.06), (w_cab + 0.14, d_cab + 0.20, 0.11), mats["metal_dark"], rot_euler=(0.05, 0, 0), bevel=0.018)
    mb.add_box((0.0, -d_cab * 0.5 - 0.13, z_body + h_cab + 0.05), (w_cab + 0.08, 0.025, 0.045), mats["emerald_emissive"])
    mb.add_box((0.0,  d_cab * 0.5 + 0.065, z_body + h_cab + 0.065), (w_cab + 0.06, 0.025, 0.045), mats["cyan_emissive"])
    for sx in (-1.0, 1.0):
        mb.add_box((sx * (w_cab * 0.5 + 0.068), -0.03, z_body + h_cab + 0.055), (0.025, d_cab + 0.10, 0.045), mats["cyan_emissive"])

    # Glazed battery swap bay frame & stacked swappable battery packs
    bay_z0 = z_body + 0.34
    bay_h = pack_count * (pack_h + 0.09) + 0.12
    bay_zc = bay_z0 + bay_h * 0.5
    bay_y_front = -d_cab * 0.5

    # Dark interior backing plate & glowing emerald ceiling light inside bay (so packs pop behind glass!)
    mb.add_box((bay_x, bay_y_front - 0.01, bay_zc), (bay_w, 0.04, bay_h), mats["metal_dark"])
    mb.add_box((bay_x, bay_y_front - 0.05, bay_z0 + bay_h - 0.04), (bay_w * 0.88, 0.08, 0.025), mats["emerald_soft_emissive"])
    # Outer metallic perimeter frame mullions around bay window
    fw = 0.055
    mb.add_box((bay_x, bay_y_front - 0.130, bay_z0 - fw * 0.4), (bay_w + fw * 2, 0.18, fw), mats["slate_frame"])
    mb.add_box((bay_x, bay_y_front - 0.130, bay_z0 + bay_h + fw * 0.4), (bay_w + fw * 2, 0.18, fw), mats["slate_frame"])
    mb.add_box((bay_x - bay_w * 0.5 - fw * 0.4, bay_y_front - 0.130, bay_zc), (fw, 0.18, bay_h + fw), mats["slate_frame"])
    mb.add_box((bay_x + bay_w * 0.5 + fw * 0.4, bay_y_front - 0.130, bay_zc), (fw, 0.18, bay_h + fw), mats["slate_frame"])

    # Stacked battery packs seated on steel tray shelves (shelf lip extends 22.5mm proud of pack body;
    # zero coplanar overlap on front, back, or side faces!)
    soc_pattern = [4, 4, 3, 2] if pack_count == 4 else [4, 3, 2]
    for i in range(pack_count):
        pz = bay_z0 + 0.07 + pack_h * 0.5 + i * (pack_h + 0.09)
        mb.add_box((bay_x, bay_y_front - 0.095, pz - pack_h * 0.5 - 0.0145), (bay_w - 0.06, 0.135, 0.025), mats["metal_silver"])
        add_battery_pack_unit(
            mb,
            mats,
            bay_x,
            bay_y_front - 0.090,
            pz,
            w=bay_w - 0.16,
            d=0.10,
            h=pack_h,
            soc_level=soc_pattern[i],
            front_sign_y=-1.0,
        )

    # Tinted polycarbonate glazing door sheet with clean 23mm air gap in front of pack LEDs
    mb.add_box((bay_x, bay_y_front - 0.200, bay_zc), (bay_w, 0.018, bay_h), mats["bay_glass"])

    # Back-side wrap-around SoC status strips so station reads electric/charging from 360 degrees!
    for i, mkey in enumerate(("emerald_emissive", "emerald_emissive", "cyan_emissive")):
        bz = z_body + 0.90 + i * 0.24
        mb.add_box((0.0, d_cab * 0.5 + 0.015, bz), (w_cab * 0.58, 0.022, 0.09), mats[mkey])
    # Side cooling louver fins + vertical cyan accent bar
    for sx in (-1.0, 1.0):
        mb.add_box((sx * (w_cab * 0.5 + 0.014), 0.0, z_body + h_cab * 0.56), (0.02, 0.06, h_cab * 0.56), mats["emerald_soft_emissive"])
        for l_i in range(4):
            lz = z_body + 0.52 + l_i * 0.14
            mb.add_box((sx * (w_cab * 0.5 + 0.010), 0.14, lz), (0.024, d_cab * 0.36, 0.05), mats["metal_dark"])

    # Optional Hub fast-charge rectifier telemetry column (right side of bay)
    if with_rectifier:
        rx = 0.68
        # Telemetry screen frame & cyan screen
        mb.add_box((rx, bay_y_front - 0.025, z_body + 1.56), (0.72, 0.04, 0.50), mats["metal_dark"])
        mb.add_box((rx, bay_y_front - 0.055, z_body + 1.56), (0.60, 0.024, 0.38), mats["cyan_emissive"])
        # Three chunky vertical charge-bank status bars
        for i, mk in enumerate(("emerald_emissive", "cyan_emissive", "amber_emissive")):
            mb.add_box((rx - 0.20 + i * 0.20, bay_y_front - 0.032, z_body + 1.02), (0.11, 0.024, 0.32), mats[mk])
        # Ventilation grille slats at lower right
        for g in range(5):
            mb.add_box((rx, bay_y_front - 0.02, z_body + 0.38 + g * 0.075), (0.66, 0.02, 0.032), mats["metal_dark"])
        # Coiled amber power cable reel on right side
        mb.add_cylinder((w_cab * 0.5 + 0.06, -0.05, z_body + 0.92), 0.22, 0.22, 0.11, mats["amber_safety"], segments=16, rot_euler=(0, math.pi * 0.5, 0))
        mb.add_cylinder((w_cab * 0.5 + 0.07, -0.05, z_body + 0.92), 0.14, 0.14, 0.12, mats["metal_dark"], segments=16, rot_euler=(0, math.pi * 0.5, 0))
        # Subtle copper high-current busbar badge along top front
        mb.add_box((rx, bay_y_front - 0.02, z_body + 1.98), (0.68, 0.025, 0.08), mats["copper_coil"])

    # Optional Drop-off slim diagnostic tool drawer side-panel
    if with_tools:
        tx = 0.44
        for d_i in range(4):
            dz = z_body + 0.42 + d_i * 0.24
            mb.add_box((tx, bay_y_front - 0.025, dz), (0.40, 0.03, 0.17), mats["slate_panel"], bevel=0.008)
            mb.add_box((tx, bay_y_front - 0.045, dz + 0.03), (0.24, 0.02, 0.03), mats["amber_safety"])
        mb.add_box((tx, bay_y_front - 0.025, z_body + 1.48), (0.38, 0.03, 0.28), mats["metal_dark"])
        mb.add_box((tx, bay_y_front - 0.050, z_body + 1.48), (0.30, 0.022, 0.20), mats["cyan_emissive"])

    # Beacon mounting mast pole (static pedestal on cabinet roof)
    mast_x = bay_x if with_rectifier else 0.0
    mast_h = 0.42 if variant == "hub" else 0.34
    z_mast_top = z_body + h_cab + 0.11 + mast_h
    mb.add_cylinder((mast_x, 0.0, z_body + h_cab + 0.11 + mast_h * 0.5), 0.042, 0.036, mast_h, mats["metal_silver"], segments=12)
    mb.add_cylinder((mast_x, 0.0, z_mast_top + 0.02), 0.075, 0.070, 0.06, mats["metal_dark"], segments=12)

    # Shoulder mount plate for swap arm on cabinet left edge (-X side, facing pad cleanly)
    arm_lx = -w_cab * 0.5 - 0.04
    arm_ly = -d_cab * 0.18
    arm_lz = z_body + (1.18 if variant == "hub" else 1.02)
    mb.add_box((arm_lx + 0.02, arm_ly, arm_lz), (0.09, 0.18, 0.22), mats["slate_frame"], bevel=0.01)

    objs.append(mb.finalize())

    # 2. Separate animatable ROOFTOP CHARGING BEACON (rotates smoothly around local Z!)
    b_origin = to_world(mast_x, 0.0, z_mast_top + 0.05)
    mb_b = LocalMeshBuilder(f"{name}_beacon", col, origin=b_origin, rot_z=yaw)
    br = 0.11 if variant == "hub" else 0.085
    bh = 0.20 if variant == "hub" else 0.16
    mb_b.add_cylinder((0.0, 0.0, bh * 0.5), br, br * 0.85, bh, mats["charge_pulse_emerald"], segments=14)
    # Asymmetric rotating light-director hood bars so rotation reads crisply in TF3!
    mb_b.add_box((0.0, br * 0.92, bh * 0.55), (br * 1.45, 0.025, bh * 0.72), mats["metal_dark"])
    mb_b.add_box((0.0, -br * 0.92, bh * 0.55), (br * 0.55, 0.028, bh * 0.48), mats["charge_pulse_cyan"])
    mb_b.add_cylinder((0.0, 0.0, bh + 0.015), br * 0.9, br * 0.55, 0.04, mats["metal_dark"], segments=12)
    objs.append(mb_b.finalize())

    # 3. Separate animatable COMPACT BATTERY-SWAP ROBOTIC ARM (pivots around local Z!)
    arm_origin = to_world(arm_lx - 0.03, arm_ly, arm_lz)
    mb_a = LocalMeshBuilder(f"{name}_swap_arm", col, origin=arm_origin, rot_z=yaw)
    s_arm = 1.0 if variant == "hub" else (0.72 if variant == "dropoff" else 0.62)
    # Shoulder knuckle
    mb_a.add_cylinder((0.0, 0.0, 0.0), 0.065 * s_arm, 0.065 * s_arm, 0.14 * s_arm, mats["amber_safety"], segments=12)
    # Lower boom extending gently forward-outward (-X / -Y)
    p1 = (-0.28 * s_arm, -0.18 * s_arm, 0.24 * s_arm)
    mb_a.add_tube((0.0, 0.0, 0.0), p1, 0.038 * s_arm, mats["arm_aluminum"], segments=10)
    mb_a.add_cylinder(p1, 0.052 * s_arm, 0.052 * s_arm, 0.10 * s_arm, mats["slate_frame"], segments=10)
    # Forearm bent neatly inward/downward toward swap slot
    p2 = (-0.18 * s_arm, -0.48 * s_arm, 0.06 * s_arm)
    mb_a.add_tube(p1, p2, 0.030 * s_arm, mats["arm_aluminum"], segments=10)
    # Compact magnetic battery gripper claw + glowing emerald alignment LED
    # Jaws extend strictly forward of claw body (-0.09..-0.18 * s_arm) to eliminate side overlap.
    mb_a.add_box(p2, (0.14 * s_arm, 0.18 * s_arm, 0.07 * s_arm), mats["metal_dark"], bevel=0.008)
    for gx in (-0.048 * s_arm, 0.048 * s_arm):
        mb_a.add_box((p2[0] + gx, p2[1] - 0.135 * s_arm, p2[2]), (0.028 * s_arm, 0.09 * s_arm, 0.05 * s_arm), mats["amber_safety"])
    mb_a.add_box((p2[0], p2[1] - 0.04 * s_arm, p2[2] + 0.042 * s_arm), (0.08 * s_arm, 0.06 * s_arm, 0.018 * s_arm), mats["emerald_emissive"])
    objs.append(mb_a.finalize())

    # 4. Separate animatable CHARGE-PROGRESS INDICATOR BAR (mounted proud of frame mullion & glazing)
    bar_lx = bay_x - bay_w * 0.5 - 0.075
    bar_origin = to_world(bar_lx, bay_y_front - 0.225, bay_z0 + 0.16)
    mb_p = LocalMeshBuilder(f"{name}_soc_bar", col, origin=bar_origin, rot_z=yaw)
    mb_p.add_box((0.0, 0.0, 0.0), (0.048, 0.048, 0.22 * s_arm + 0.08), mats["charge_pulse_emerald"])
    objs.append(mb_p.finalize())

    return objs


def build_hangar_fast_charge_banks(
    col: bpy.types.Collection,
    mats: Dict[str, bpy.types.Material],
) -> List[bpy.types.Object]:
    """Mount spare battery fast-charge wall banks beside hangar bay doors (hub_hangar.mdl)."""
    objs: List[bpy.types.Object] = []
    z_apron = 0.08
    mb = LocalMeshBuilder("hub_hangar_charge_bank", col, origin=(0.0, 0.0, 0.0))

    # Helper for a flush -X wall bank (mounted against x=1.74 cladding, protruding to x=1.32, behind bollards x=1.12!)
    def add_west_wall_bank(yc: float, width: float):
        x_back = 1.74
        depth = 0.36
        xc = x_back - depth * 0.5
        z0 = z_apron + 0.20
        h = 2.45
        mb.add_box((xc, yc, z0 + h * 0.5), (depth, width, h), mats["cabinet_slate"], bevel=0.02)
        mb.add_box((x_back - depth - 0.01, yc, z0 + 0.14), (0.025, width + 0.02, 0.22), mats["amber_safety"])
        mb.add_box((x_back - depth - 0.02, yc, z0 + h - 0.10), (0.03, width * 0.90, 0.08), mats["cyan_emissive"])
        # 4 stacked spare battery packs facing -X (toward landing pad!)
        pack_h = 0.28
        for i, soc in enumerate((4, 4, 3, 2)):
            pz = z0 + 0.44 + i * 0.43
            mb.add_box((x_back - depth - 0.01, yc, pz), (0.08, width - 0.18, pack_h), mats["battery_pack_body"], bevel=0.01)
            mb.add_box((x_back - depth - 0.065, yc - width * 0.18, pz + 0.04), (0.03, width * 0.28, 0.06), mats["amber_safety"])
            for s in range(4):
                sy = yc + width * 0.05 + s * (width * 0.085)
                smat = mats["emerald_emissive"] if s < soc else mats["metal_dark"]
                if soc == 2 and s < soc:
                    smat = mats["cyan_emissive"]
                mb.add_box((x_back - depth - 0.065, sy, pz - 0.01), (0.03, width * 0.062, pack_h * 0.46), smat)
        # Vertical armored power conduit rising into roof fascia
        mb.add_box((x_back - 0.08, yc, z0 + h + 0.95), (0.10, 0.10, 1.90), mats["conduit_cable"])

    # South of Bay 1 door (door jamb ends at y=0.46, south corner column ends at y=-1.56)
    add_west_wall_bank(yc=-0.52, width=1.42)
    # North of Bay 2 door (door jamb ends at y=11.14, north corner column starts at y=13.36)
    add_west_wall_bank(yc=12.18, width=1.52)

    # Between Bay 1 & Bay 2 doors (y=5.80, gap between jambs is 0.76m) — slim copper/emerald charge bus panel
    mb.add_box((1.67, 5.80, z_apron + 2.45), (0.14, 0.56, 3.60), mats["cabinet_slate"], bevel=0.015)
    mb.add_box((1.59, 5.80, z_apron + 0.65), (0.03, 0.44, 0.20), mats["amber_safety"])
    mb.add_box((1.59, 5.80, z_apron + 4.10), (0.03, 0.46, 0.10), mats["copper_coil"])

    # South (-Y) hangar wall under canopy (x in [6.3, 9.5], between personnel door x=4.4 and cargo door x=12.4)
    yc_wall = -1.86
    mb.add_box((7.90, yc_wall - 0.19, z_apron + 1.38), (3.10, 0.36, 2.38), mats["cabinet_slate"], bevel=0.02)
    mb.add_box((7.90, yc_wall - 0.38, z_apron + 0.32), (3.12, 0.025, 0.20), mats["amber_safety"])
    mb.add_box((7.90, yc_wall - 0.39, z_apron + 2.46), (2.92, 0.03, 0.075), mats["emerald_emissive"])
    for col_x in (7.12, 8.68):
        for i, soc in enumerate((4, 4, 3, 2)):
            pz = z_apron + 0.66 + i * 0.41
            add_battery_pack_unit(mb, mats, col_x, yc_wall - 0.43, pz, w=1.22, d=0.10, h=0.25, soc_level=soc, front_sign_y=-1.0)
    mb.add_box((7.90, yc_wall - 0.545, z_apron + 1.44), (2.92, 0.018, 1.72), mats["bay_glass"])

    objs.append(mb.finalize())

    # Separate animatable vertical status strip array on the center pier between Bay 1 & Bay 2
    mb_s = LocalMeshBuilder("hub_hangar_status_bars", col, origin=(1.58, 5.80, z_apron + 2.45))
    for i in range(6):
        lz = -1.10 + i * 0.44
        smat = mats["charge_pulse_emerald"] if i < 4 else mats["charge_pulse_cyan"]
        mb_s.add_box((0.0, 0.0, lz), (0.035, 0.38, 0.16), smat)
    objs.append(mb_s.finalize())

    return objs


# ---------------------------------------------------------------------------
# Scene preparation (loads original .blend, applies exact exported scale)
# ---------------------------------------------------------------------------
def bake_scale_into_existing_object(obj: bpy.types.Object, sx: float, sy: float, sz: float, pivot=(0.0, 0.0, 0.0)):
    px, py, pz = pivot
    me = obj.data
    for v in me.vertices:
        v.co.x = px + (v.co.x - px) * sx
        v.co.y = py + (v.co.y - py) * sy
        v.co.z = pz + (v.co.z - pz) * sz
    me.update()


def replace_material_on_object(obj: bpy.types.Object, old_name: str, new_mat: bpy.types.Material):
    """Replace a material slot on an existing Blender object without touching source .blend files."""
    if obj is None or obj.type != "MESH":
        return
    for i, m in enumerate(obj.data.materials):
        if m is not None and m.name == old_name:
            obj.data.materials[i] = new_mat


def build_hub_scene():
    bpy.ops.wm.open_mainfile(filepath=os.path.join(EXPORTS_DIR, "drone_hub.blend"))
    pad_obj = bpy.data.objects.get("hub_landing_pad")
    if pad_obj is not None:
        bake_scale_into_existing_object(pad_obj, 0.55, 0.55, 1.0, (-9.0, 1.0, 0.0))

    col = bpy.data.collections.new("charging_upgrade")
    bpy.context.scene.collection.children.link(col)
    mats = ensure_charging_materials()
    replace_material_on_object(pad_obj, "mat_cyan_emissive", mats["pad_ring_standby"])

    # Exact post-scale hub main pad dimensions:
    # pre-scale pad_radius=5.2, white_out=3.588, cyan_in=4.78, skirt=5.42
    sc = 0.55
    pad_cx, pad_cy = -9.0, 1.0
    z_apron = 0.08
    z_asphalt_top = 0.225

    cab_x, cab_y = -11.3, 6.05
    cab_yaw = math.radians(-26.0)  # faces SE directly toward pad & hero camera!
    # Aim conduit cleanly at the front-right plinth edge beneath the rectifier column
    conduit_end = (-10.65, 5.42)

    pad_fx = build_inductive_pad_upgrade(
        "hub_pad_charging_coil",
        col,
        mats,
        cx=pad_cx,
        cy=pad_cy,
        z_apron=z_apron,
        z_asphalt_top=z_asphalt_top,
        white_out_r=3.588 * sc,   # 1.9734m
        cyan_in_r=4.78 * sc,      # 2.6290m
        pad_skirt_r=5.42 * sc,    # 2.9810m
        conduit_target_xy=conduit_end,
        scale_factor=1.0,
    )
    swap_objs = build_battery_swap_cabinet(
        "hub_battery_swap_station",
        col,
        mats,
        cx=cab_x,
        cy=cab_y,
        z_base=z_apron,
        yaw=cab_yaw,
        variant="hub",
    )
    hangar_objs = build_hangar_fast_charge_banks(col, mats)

    existing_station = ["hub_apron", "hub_landing_pad", "hub_cargo_staging", "hub_infrastructure"]
    existing_hangar = ["hub_hangar"]
    return {
        "station_objs": existing_station + [pad_fx.name] + [o.name for o in swap_objs],
        "hangar_objs": existing_hangar + [o.name for o in hangar_objs],
        "station_anim_nodes": [o.name for o in swap_objs if o.name != "hub_battery_swap_station"],
        "hangar_anim_nodes": [o.name for o in hangar_objs if o.name != "hub_hangar_charge_bank"],
    }


def build_pad_module_scene():
    bpy.ops.wm.open_mainfile(filepath=os.path.join(EXPORTS_DIR, "drone_pad_module.blend"))
    # Remove old tiny basic pedestal — replaced cleanly by upgraded Battery Hot-Swap Kiosk
    old_ped = bpy.data.objects.get("pad_mod_service_pedestal")
    if old_ped is not None:
        bpy.data.objects.remove(old_ped, do_unlink=True)

    for obj in list(bpy.data.objects):
        if obj.type == "MESH" and not obj.name.startswith("_render"):
            bake_scale_into_existing_object(obj, 0.50, 0.50, 0.75, (0.0, 0.0, 0.0))

    col = bpy.data.collections.new("charging_upgrade")
    bpy.context.scene.collection.children.link(col)
    mats = ensure_charging_materials()
    replace_material_on_object(bpy.data.objects.get("pad_mod_circle"), "mat_cyan_emissive", mats["pad_ring_standby"])

    # Exact post-scale pad module dimensions:
    # pre-scale cy=0.35, pad_radius=4.85, white_out=3.3465, cyan_in=4.43, skirt=5.07
    sc = 0.50
    pad_cx, pad_cy = 0.0, 0.175
    z_apron = 0.08 * 0.75             # 0.060
    z_asphalt_top = 0.225 * 0.75      # 0.16875

    # Keep kiosk & conduit strictly inside [-4, 4] x [-4, 4] and clear of bollards (2.325,-3.425) & (3.475,-2.325)
    cab_x, cab_y = 3.24, -3.14
    cab_yaw = math.radians(-42.0)  # angled facing SW/pad & hero camera, with 360-deg back LEDs!
    conduit_end = (2.82, -2.74)

    pad_fx = build_inductive_pad_upgrade(
        "pad_mod_charging_coil",
        col,
        mats,
        cx=pad_cx,
        cy=pad_cy,
        z_apron=z_apron,
        z_asphalt_top=z_asphalt_top,
        white_out_r=3.3465 * sc,   # 1.67325m
        cyan_in_r=4.43 * sc,       # 2.215m
        pad_skirt_r=5.07 * sc,     # 2.535m
        conduit_target_xy=conduit_end,
        scale_factor=0.86,
    )
    swap_objs = build_battery_swap_cabinet(
        "pad_mod_battery_kiosk",
        col,
        mats,
        cx=cab_x,
        cy=cab_y,
        z_base=z_apron,
        yaw=cab_yaw,
        variant="module",
    )

    existing = ["pad_mod_apron", "pad_mod_circle", "pad_mod_infrastructure"]
    return {
        "objs": existing + [pad_fx.name] + [o.name for o in swap_objs],
        "anim_nodes": [o.name for o in swap_objs if o.name != "pad_mod_battery_kiosk"],
    }


def build_dropoff_scene():
    bpy.ops.wm.open_mainfile(filepath=os.path.join(EXPORTS_DIR, "drone_dropoff.blend"))
    old_kiosk = bpy.data.objects.get("dropoff_maintenance_kiosk")
    if old_kiosk is not None:
        bpy.data.objects.remove(old_kiosk, do_unlink=True)

    sx = 8.0 / 12.0
    sy = 8.0 / 12.0
    sz = 0.85
    for obj in list(bpy.data.objects):
        if obj.type == "MESH" and not obj.name.startswith("_render"):
            bake_scale_into_existing_object(obj, sx, sy, sz, (0.0, 0.0, 0.0))

    col = bpy.data.collections.new("charging_upgrade")
    bpy.context.scene.collection.children.link(col)
    mats = ensure_charging_materials()
    replace_material_on_object(bpy.data.objects.get("dropoff_landing_pad"), "mat_cyan_emissive", mats["pad_ring_standby"])

    # Exact post-scale drop-off pad dimensions:
    # pre-scale cy=1.05, pad_radius=3.15, white_out=2.1735, cyan_in=2.73, skirt=3.37
    pad_cx, pad_cy = 0.0, 1.05 * sy    # 0.700
    z_apron = 0.06 * sz                # 0.051
    z_asphalt_top = 0.165 * sz         # 0.14025

    cab_x, cab_y = 3.26, 0.30
    cab_yaw = math.radians(-90.0)  # local -Y faces -X inward toward landing pad!

    pad_fx = build_inductive_pad_upgrade(
        "dropoff_pad_charging_coil",
        col,
        mats,
        cx=pad_cx,
        cy=pad_cy,
        z_apron=z_apron,
        z_asphalt_top=z_asphalt_top,
        white_out_r=2.1735 * sx,   # 1.449m
        cyan_in_r=2.73 * sx,       # 1.820m
        pad_skirt_r=3.37 * sx,     # 2.2467m
        conduit_target_xy=(cab_x, cab_y),
        scale_factor=0.76,
    )
    swap_objs = build_battery_swap_cabinet(
        "dropoff_battery_kiosk",
        col,
        mats,
        cx=cab_x,
        cy=cab_y,
        z_base=z_apron,
        yaw=cab_yaw,
        variant="dropoff",
    )

    existing_pad = ["dropoff_apron", "dropoff_landing_pad", "dropoff_parcel_locker", "dropoff_infrastructure"]
    return {
        "pad_objs": existing_pad + [pad_fx.name],
        "maint_objs": [o.name for o in swap_objs],
        "maint_anim_nodes": [o.name for o in swap_objs if o.name != "dropoff_battery_kiosk"],
    }


# ---------------------------------------------------------------------------
# Studio daylight preview rendering (crisp EEVEE AgX, zero scene pollution)
# ---------------------------------------------------------------------------
def setup_studio_render(scene: bpy.types.Scene, radius: float, width=1280, height=720) -> List[bpy.types.Object]:
    created: List[bpy.types.Object] = []
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.0

    world = bpy.data.worlds.new("_render_world")
    scene.world = world
    nt = world.node_tree
    bg = next((n for n in nt.nodes if n.type == "BACKGROUND"), None)
    if bg is not None:
        bg.inputs["Color"].default_value = (0.14, 0.19, 0.27, 1.0)
        bg.inputs["Strength"].default_value = 0.9

    # Crisp late-afternoon sun key + cool sky fill
    sun_d = bpy.data.lights.new("_render_sun", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.96, 0.90)
    sun = bpy.data.objects.new("_render_sun", sun_d)
    sun.rotation_euler = (math.radians(48), math.radians(12), math.radians(-38))
    scene.collection.objects.link(sun)
    created.append(sun)

    fill_d = bpy.data.lights.new("_render_fill", type="AREA")
    fill_d.energy = max(250.0, radius * radius * 2.2)
    fill_d.size = radius * 1.4
    fill_d.color = (0.72, 0.86, 1.0)
    fill = bpy.data.objects.new("_render_fill", fill_d)
    fill.location = (-radius * 1.1, radius * 1.1, radius * 0.9)
    direction = Vector((0, 0, 0)) - fill.location
    fill.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(fill)
    created.append(fill)

    # Subtle matte dark ground plane at Z=-0.004
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=radius * 5.0)
    me = bpy.data.meshes.new("_render_floor_mesh")
    bm.to_mesh(me)
    bm.free()
    fmat = bpy.data.materials.new("_render_floor_mat")
    bsdf = next(n for n in fmat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (0.07, 0.09, 0.12, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.90
    me.materials.append(fmat)
    floor = bpy.data.objects.new("_render_floor", me)
    floor.location = (0, 0, -0.004)
    scene.collection.objects.link(floor)
    created.append(floor)
    return created


def render_view(scene: bpy.types.Scene, path: str, cam_pos, target, lens: float = 38.0):
    cam_d = bpy.data.cameras.new("_render_cam")
    cam_d.lens = lens
    cam_d.clip_end = 500.0
    cam = bpy.data.objects.new("_render_cam", cam_d)
    cam.location = Vector(cam_pos)
    direction = Vector(target) - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)
    bpy.data.cameras.remove(cam_d, do_unlink=True)


def print_bounds_summary(label: str, obj_names: List[str]):
    bpy.context.view_layer.update()
    mn = [1e9, 1e9, 1e9]
    mx = [-1e9, -1e9, -1e9]
    tris = 0
    for nm in obj_names:
        o = bpy.data.objects.get(nm)
        if o is None or o.type != "MESH":
            continue
        tris += sum(max(0, len(p.vertices) - 2) for p in o.data.polygons)
        for c in o.bound_box:
            wc = o.matrix_world @ Vector(c)
            for i in range(3):
                mn[i] = min(mn[i], wc[i])
                mx[i] = max(mx[i], wc[i])
    print(f"[BOUNDS] {label}: tris={tris} min={[round(v,3) for v in mn]} max={[round(v,3) for v in mx]}")


# ---------------------------------------------------------------------------
# TF3 Export (writes .msh, .msh.blob, .mtl, .dds, .ani, .mdl)
# ---------------------------------------------------------------------------
def write_pulse_emissive_mtls(mat_dir: str):
    """Write TF3-verified GPU UV-scrolling EMISSIVE materials per @fx-verifier #33."""
    import numpy as np
    tex_dir = os.path.join(mat_dir, "tex")
    os.makedirs(tex_dir, exist_ok=True)

    specs = [
        # (mat_name, base_rgb_srgb, peak_rgb_srgb, emissive_scale, uv_speed_x)
        ("mat_charge_pulse_emerald", (10, 95, 68), (52, 255, 180), 16.0, 0.45),
        ("mat_charge_pulse_cyan",    (14, 92, 130), (96, 226, 255), 16.0, -0.38),
    ]
    w, h = 64, 4
    us = np.linspace(0.0, math.tau, w, endpoint=False)
    wave = 0.5 - 0.5 * np.cos(us)  # smooth 0..1..0 pulse across U
    wave = np.power(wave, 1.4)[None, :, None]  # crisp bright pulse band

    for sname, c0, c1, scale, uv_sx in specs:
        tex_fn = f"{sname}_emi.dds"
        c0_a = np.array(c0, dtype=np.float32)[None, None, :]
        c1_a = np.array(c1, dtype=np.float32)[None, None, :]
        rgb = np.clip(np.round(c0_a + (c1_a - c0_a) * wave), 0, 255).astype(np.uint8)
        rgb = np.broadcast_to(rgb, (h, w, 3)).copy()
        tf3_exp.write_dds(os.path.join(tex_dir, tex_fn), rgb, is_dxt5=False)

        mtl_txt = f"""function data()
return {{
\t__version = "",
\torder = 0,
\tparams = {{
\t\temissive_scale = {{
\t\t\tfragmentProperties = {{
\t\t\t\t{{
\t\t\t\t\temissiveScale = {{ {scale:.3f}, {scale:.3f}, {scale:.3f}, }},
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
\t\ttex_animation = {{
\t\t\tfragmentProperties = {{
\t\t\t\t{{
\t\t\t\t\tuvSpeed = {{ {uv_sx:.3f}, 0, }},
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t}},
\ttype = "EMISSIVE",
}}
end
"""
        with open(os.path.join(mat_dir, f"{sname}.mtl"), "w", encoding="utf-8", newline="\n") as f:
            f.write(mtl_txt)
    return {s[0]: f"{s[0]}.mtl" for s in specs}


def write_station_animations(ani_dir: str):
    """Export TF3-verified looping 'forever' animations under ani/forever/ per @fx-verifier #33."""
    forever_dir = os.path.join(ani_dir, "forever")
    os.makedirs(forever_dir, exist_ok=True)
    # 1. Slow steady beacon rotation (360 deg per 3200 ms)
    steps = 36
    dur_rot = 3200.0
    times = [round(i * dur_rot / steps) for i in range(steps + 1)]
    transfs = []
    for i in range(steps + 1):
        ang = math.tau * i / steps
        c, s = math.cos(ang), math.sin(ang)
        transfs.append(f"\t\t{{ {c:.6f}, {s:.6f}, 0, 0, {-s:.6f}, {c:.6f}, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, }},")
    with open(os.path.join(forever_dir, "charge_beacon_spin.ani"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"function data()\nreturn {{\n\ttimes = {{ {', '.join(str(t) for t in times)}, }},\n\ttransfs = {{\n{chr(10).join(transfs)}\n\t}},\n}}\nend\n")

    # 2. Gentle swap-arm sweep (+-18 deg yaw oscillation per 4000 ms)
    steps_a = 24
    dur_a = 4000.0
    t_a = [round(i * dur_a / steps_a) for i in range(steps_a + 1)]
    tr_a = []
    for i in range(steps_a + 1):
        ang = math.radians(18.0) * math.sin(math.tau * i / steps_a)
        c, s = math.cos(ang), math.sin(ang)
        tr_a.append(f"\t\t{{ {c:.6f}, {s:.6f}, 0, 0, {-s:.6f}, {c:.6f}, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, }},")
    with open(os.path.join(forever_dir, "swap_arm_idle.ani"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"function data()\nreturn {{\n\ttimes = {{ {', '.join(str(t) for t in t_a)}, }},\n\ttransfs = {{\n{chr(10).join(tr_a)}\n\t}},\n}}\nend\n")

    # 3. Gentle vertical charge-progress bar rise/settle (scaled per cabinet bay height!)
    for fname, travel in (
        ("soc_bar_pulse_hub.ani", 1.12),
        ("soc_bar_pulse_mod.ani", 0.62),
        ("soc_bar_pulse_dropoff.ani", 0.90),
    ):
        steps_p = 24
        dur_p = 2600.0
        t_p = [round(i * dur_p / steps_p) for i in range(steps_p + 1)]
        tr_p = []
        for i in range(steps_p + 1):
            u = 0.5 - 0.5 * math.cos(math.tau * i / steps_p)
            tz = u * travel
            tr_p.append(f"\t\t{{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, {tz:.6f}, 1, }},")
        with open(os.path.join(forever_dir, fname), "w", encoding="utf-8", newline="\n") as f:
            f.write(f"function data()\nreturn {{\n\ttimes = {{ {', '.join(str(t) for t in t_p)}, }},\n\ttransfs = {{\n{chr(10).join(tr_p)}\n\t}},\n}}\nend\n")

    # 4. Hangar status strip subtle horizontal width pulse (0.86..1.08 over 2800 ms)
    steps_s = 24
    dur_s = 2800.0
    t_s = [round(i * dur_s / steps_s) for i in range(steps_s + 1)]
    tr_s = []
    for i in range(steps_s + 1):
        u = 0.5 - 0.5 * math.cos(math.tau * i / steps_s)
        sy = 0.86 + 0.22 * u
        tr_s.append(f"\t\t{{ 1, 0, 0, 0, 0, {sy:.6f}, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, }},")
    with open(os.path.join(forever_dir, "status_bar_pulse.ani"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"function data()\nreturn {{\n\ttimes = {{ {', '.join(str(t) for t in t_s)}, }},\n\ttransfs = {{\n{chr(10).join(tr_s)}\n\t}},\n}}\nend\n")


def export_mdl_from_objects(
    mdl_name: str,
    obj_names: List[str],
    models_root: str,
    exported_mats: Dict[str, str],
    anim_map: Optional[Dict[str, str]] = None,
    lights: Optional[List[Dict]] = None,
):
    msh_dir = os.path.join(models_root, "msh")
    mat_dir = os.path.join(models_root, "mat")
    children_lua = []
    mn = [1e9, 1e9, 1e9]
    mx = [-1e9, -1e9, -1e9]
    total_tris = 0

    for nm in sorted(obj_names):
        obj = bpy.data.objects.get(nm)
        if obj is None or obj.type != "MESH":
            continue
        msh_fn, used_mtls, tris = tf3_exp.export_mesh_object(obj, msh_dir, nm, mat_dir, "mat/", exported_mats)
        total_tris += tris
        loc = obj.location
        rot_z = obj.rotation_euler.z

        anim_block = ""
        if ANIM_CONFIG["enabled"] and anim_map and nm in anim_map and ANIM_CONFIG["static_event_name"]:
            ev = ANIM_CONFIG["static_event_name"]
            ani_sub = ANIM_CONFIG["ani_subdir"]
            ani_file = anim_map[nm]
            anim_block = (
                f"\n\t\t\t\t\t\tanimations = {{\n"
                f"\t\t\t\t\t\t\t{ev} = {{ params = {{ id = \"{ani_sub}/{ani_file}\", }}, type = \"FILE_REF\", }},\n"
                f"\t\t\t\t\t\t}},"
            )

        children_lua.append(f"""\t\t\t\t\t{{
\t\t\t\t\t\tmaterials = {tf3_exp.fmt_lua_list(used_mtls)},
\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\tname = "{nm}",
\t\t\t\t\t\ttransf = {tf3_exp.fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},{anim_block}
\t\t\t\t\t}},""")
        for c in obj.bound_box:
            wc = obj.matrix_world @ Vector(c)
            for i in range(3):
                mn[i] = min(mn[i], wc[i])
                mx[i] = max(mx[i], wc[i])

    he = [(mx[i] - mn[i]) * 0.5 for i in range(3)]
    ctr = [(mx[i] + mn[i]) * 0.5 for i in range(3)]

    metadata_lua = "{ }"
    if ANIM_CONFIG["light_sources_supported"] and lights:
        entries = []
        for lt in lights:
            c = lt["color"]
            p = lt["pos"]
            entries.append(f"""\t\t\t\t{{
\t\t\t\t\tcolor = {{ {c[0]:.4f}, {c[1]:.4f}, {c[2]:.4f}, }},
\t\t\t\t\tfadeOutStart = {lt.get("fadeOutStart", 400)},
\t\t\t\t\tfromTime = {lt.get("fromTime", 0)},
\t\t\t\t\tinvertMask = true,
\t\t\t\t\tlightId = "",
\t\t\t\t\tmask = {lt.get("mask", 0)},
\t\t\t\t\tmeshId = "{lt.get("meshId", "")}",
\t\t\t\t\tmode = "LIGHT",
\t\t\t\t\tradius = {lt.get("radius", 5.0)},
\t\t\t\t\tstrength = {lt.get("strength", 1.8)},
\t\t\t\t\ttoTime = {lt.get("toTime", 24)},
\t\t\t\t\ttransf = {{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, {p[0]:.4f}, {p[1]:.4f}, {p[2]:.4f}, 1, }},
\t\t\t\t\ttype = "POINT",
\t\t\t\t\tvisibleFrom = -1,
\t\t\t\t\tvisibleTo = 600,
\t\t\t\t}},""")
        metadata_lua = f"""{{
\t\tlightSourceList = {{
\t\t\tlights = {{
{chr(10).join(entries)}
\t\t\t}},
\t\t}},
\t}}"""

    mdl_txt = f"""function data()
return {{
\tboundingInfo = {{
\t\tbbMax = {{ {mx[0]:.4f}, {mx[1]:.4f}, {mx[2]:.4f}, }},
\t\tbbMin = {{ {mn[0]:.4f}, {mn[1]:.4f}, {mn[2]:.4f}, }},
\t}},
\tcollider = {{
\t\tparams = {{
\t\t\thalfExtents = {{ {max(0.1, he[0]):.4f}, {max(0.1, he[1]):.4f}, {max(0.1, he[2]):.4f}, }},
\t\t}},
\t\ttransf = {tf3_exp.fmt_transf_col_major(ctr[0], ctr[1], ctr[2])},
\t\ttype = "BOX",
\t}},
\tlods = {{
\t\t{{
\t\t\tnode = {{
\t\t\t\tname = "RootNode",
\t\t\t\ttransf = {tf3_exp.fmt_transf_col_major()},
\t\t\t\tchildren = {{
{chr(10).join(children_lua)}
\t\t\t\t}},
\t\t\t}},
\t\t\tvisibleFrom = 0,
\t\t\tvisibleTo = 3500,
\t\t}},
\t}},
\tmetadata = {metadata_lua},
\tversion = 2,
}}
end
"""
    with open(os.path.join(models_root, f"{mdl_name}.mdl"), "w", encoding="utf-8", newline="\n") as f:
        f.write(mdl_txt)
    print(f"[EXPORT] {mdl_name}.mdl ({total_tris} tris, min={[round(v,3) for v in mn]}, max={[round(v,3) for v in mx]})")


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    preview_dir = None
    do_export = "--export-tf3" in argv
    if "--preview-dir" in argv:
        idx = argv.index("--preview-dir")
        if idx + 1 < len(argv):
            preview_dir = argv[idx + 1]
    return preview_dir, do_export


def main():
    preview_dir, do_export = parse_args()
    if preview_dir:
        os.makedirs(preview_dir, exist_ok=True)

    exported_mats: Dict[str, str] = {}
    if do_export:
        if os.path.isdir(MODELS_ROOT):
            shutil.rmtree(MODELS_ROOT)
        os.makedirs(MODELS_ROOT, exist_ok=True)
        # Pre-seed animated UV-scrolling emissive materials so export_mesh_object reuses them!
        pulse_mats = write_pulse_emissive_mtls(os.path.join(MODELS_ROOT, "mat"))
        exported_mats.update(pulse_mats)
        if ANIM_CONFIG["enabled"]:
            write_station_animations(os.path.join(MODELS_ROOT, "ani"))

    # 1. Drone Logistics Hub
    hub = build_hub_scene()
    print_bounds_summary("drone_hub_station", hub["station_objs"])
    print_bounds_summary("drone_hub_hangar", hub["hangar_objs"])
    if do_export:
        export_mdl_from_objects(
            "drone_hub_station",
            hub["station_objs"],
            MODELS_ROOT,
            exported_mats,
            anim_map={
                "hub_battery_swap_station_beacon": "charge_beacon_spin.ani",
                "hub_battery_swap_station_swap_arm": "swap_arm_idle.ani",
                "hub_battery_swap_station_soc_bar": "soc_bar_pulse_hub.ani",
            },
            lights=[
                {"color": (0.12, 0.88, 0.82), "pos": (-11.0, 5.1, 2.2), "radius": 5.5, "strength": 1.9},
            ],
        )
        export_mdl_from_objects(
            "drone_hub_hangar",
            hub["hangar_objs"],
            MODELS_ROOT,
            exported_mats,
            anim_map={
                "hub_hangar_status_bars": "status_bar_pulse.ani",
            },
            lights=[
                {"color": (0.08, 0.92, 0.70), "pos": (0.7, 5.8, 2.8), "radius": 6.0, "strength": 1.8},
                {"color": (0.10, 0.88, 0.72), "pos": (7.9, -2.7, 2.1), "radius": 5.0, "strength": 1.5},
            ],
        )
    if preview_dir:
        setup_studio_render(bpy.context.scene, radius=24.0, width=1280, height=720)
        render_view(bpy.context.scene, os.path.join(preview_dir, "charging_hub_hero.png"), (-19.5, -26.5, 17.5), (-2.5, 2.5, 1.6), lens=38.0)
        render_view(bpy.context.scene, os.path.join(preview_dir, "charging_hub_closeup.png"), (-14.2, -1.8, 3.8), (-10.2, 4.4, 1.0), lens=40.0)
        render_view(bpy.context.scene, os.path.join(preview_dir, "charging_hub_hangar_bank.png"), (-4.2, -3.5, 4.2), (2.2, 4.5, 1.7), lens=36.0)

    # 2. Expansion Pad Module (8m x 8m)
    mod = build_pad_module_scene()
    print_bounds_summary("drone_pad_module", mod["objs"])
    if do_export:
        export_mdl_from_objects(
            "drone_pad_module",
            mod["objs"],
            MODELS_ROOT,
            exported_mats,
            anim_map={
                "pad_mod_battery_kiosk_beacon": "charge_beacon_spin.ani",
                "pad_mod_battery_kiosk_swap_arm": "swap_arm_idle.ani",
                "pad_mod_battery_kiosk_soc_bar": "soc_bar_pulse_mod.ani",
            },
            lights=[
                {"color": (0.12, 0.88, 0.82), "pos": (2.8, -2.6, 1.9), "radius": 4.0, "strength": 1.5},
            ],
        )
    if preview_dir:
        setup_studio_render(bpy.context.scene, radius=8.0, width=1280, height=720)
        render_view(bpy.context.scene, os.path.join(preview_dir, "charging_pad_module_hero.png"), (-7.2, -7.8, 6.2), (0.5, -0.3, 0.5), lens=38.0)
        render_view(bpy.context.scene, os.path.join(preview_dir, "charging_pad_module_closeup.png"), (1.2, -6.2, 2.3), (3.1, -2.9, 1.0), lens=42.0)

    # 3. Urban Drop-off Point (8m x 8m)
    doff = build_dropoff_scene()
    print_bounds_summary("drone_dropoff_pad", doff["pad_objs"])
    print_bounds_summary("drone_dropoff_maint", doff["maint_objs"])
    if do_export:
        export_mdl_from_objects(
            "drone_dropoff_pad",
            doff["pad_objs"],
            MODELS_ROOT,
            exported_mats,
        )
        export_mdl_from_objects(
            "drone_dropoff_maint",
            doff["maint_objs"],
            MODELS_ROOT,
            exported_mats,
            anim_map={
                "dropoff_battery_kiosk_beacon": "charge_beacon_spin.ani",
                "dropoff_battery_kiosk_swap_arm": "swap_arm_idle.ani",
                "dropoff_battery_kiosk_soc_bar": "soc_bar_pulse_dropoff.ani",
            },
            lights=[
                {"color": (0.12, 0.88, 0.82), "pos": (2.6, 0.30, 1.9), "radius": 4.0, "strength": 1.6},
            ],
        )
    if preview_dir:
        setup_studio_render(bpy.context.scene, radius=8.0, width=1280, height=720)
        render_view(bpy.context.scene, os.path.join(preview_dir, "charging_dropoff_hero.png"), (-7.4, -7.6, 5.8), (0.4, 0.0, 0.6), lens=38.0)
        render_view(bpy.context.scene, os.path.join(preview_dir, "charging_dropoff_closeup.png"), (0.4, -2.2, 2.3), (3.2, 0.3, 1.0), lens=42.0)

    print(f"DONE! (export={do_export}, shared mats={len(exported_mats)}, anim_enabled={ANIM_CONFIG['enabled']})")


if __name__ == "__main__":
    main()
