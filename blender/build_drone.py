"""
Procedural 3D asset generator for Delivery Drone Mk.I (Transport Fever 3 Mod).

Runs headless in Blender 5.3.1:
    "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background --python blender/build_drone.py

Outputs (under blender/exports/):
    - delivery_drone.blend
    - delivery_drone.fbx
    - delivery_drone.glb
    - delivery_drone_hero.png
    - delivery_drone_top.png
    - delivery_drone_side.png
    - delivery_drone_detail.png
    - textures/carbon_weave.png
    - textures/cargo_label.png

Coordinate convention (TF3 vehicle standard):
    +X = Forward (nose)
    +Y = Left (port, red nav light)
    -Y = Right (starboard, green nav light)
    +Z = Up
    Z = 0.000 = Ground contact plane (bottom of landing skids)
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector


# ---------------------------------------------------------------------------
# Paths & Configuration
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
EXPORT_DIR = SCRIPT_DIR / "exports"
TEX_DIR = EXPORT_DIR / "textures"

OUT_BLEND = EXPORT_DIR / "delivery_drone.blend"
OUT_FBX = EXPORT_DIR / "delivery_drone.fbx"
OUT_GLB = EXPORT_DIR / "delivery_drone.glb"

# Hexacopter geometric constants (meters)
R_MOTOR = 1.42          # Radial distance from drone center to motor shaft
R_BLADE = 0.50          # Rotor blade radius (diameter 1.00 m)
R_GUARD = 0.56          # Outer half-ring prop guard radius
# Angles in degrees around +Z (0 = +X nose, +90 = +Y left)
ROTOR_SPECS = [
    ("rotor_1",  34.0,  1,  18.0),   # Front-Left  (CCW)
    ("rotor_2",  90.0, -1, -24.0),   # Mid-Left    (CW)
    ("rotor_3", 146.0,  1,  42.0),   # Rear-Left   (CCW)
    ("rotor_4", 214.0, -1, -35.0),   # Rear-Right  (CW)
    ("rotor_5", 270.0,  1,  28.0),   # Mid-Right   (CCW)
    ("rotor_6", 326.0, -1, -15.0),   # Front-Right (CW)
]

ARM_ROOT_R = 0.34
ARM_ROOT_Z = 0.720
MOTOR_BASE_Z = 0.805     # Slight ~3.5 deg upward dihedral
ROTOR_HUB_Z = 0.935      # Rotor shaft center (local origin for each rotor_i)
GUARD_Z = 0.915          # Prop guard plane slightly below blade tips

SKID_Y = 0.56
SKID_Z = 0.026           # Skid tube centerline (radius = 0.026 -> bottom at 0.000)
SKID_RADIUS = 0.026

CARGO_W = 0.60           # Y width
CARGO_L = 0.86           # X length
CARGO_H = 0.36           # Z height
CARGO_BOTTOM_Z = 0.140   # Clear daylight gap above Z=0
CARGO_TOP_Z = CARGO_BOTTOM_Z + CARGO_H  # 0.500
CARGO_CENTER_Z = 0.5 * (CARGO_BOTTOM_Z + CARGO_TOP_Z)  # 0.320

RENDER_W = 1280
RENDER_H = 960


# ---------------------------------------------------------------------------
# Utilities (Blender 5.3 compatible — no deprecated use_nodes / node names)
# ---------------------------------------------------------------------------
def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_or_create_collection(name: str, parent=None):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def link_to_collection(obj, col) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def set_bsdf_input(bsdf, name: str, value) -> None:
    sock = bsdf.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def find_node_by_type(tree, node_type: str):
    for node in tree.nodes:
        if node.type == node_type:
            return node
    return None


def make_image_from_rgba(name: str, rgba: np.ndarray, filepath: Path, colorspace: str = "sRGB"):
    """Save a uint8 HxWx4 numpy array (top-down row order) as PNG and load as Blender Image."""
    h, w, _ = rgba.shape
    filepath.parent.mkdir(parents=True, exist_ok=True)
    # Blender image pixels are bottom-to-top flat float32 RGBA
    flipped = np.flipud(rgba).astype(np.float32) / 255.0
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True)
    img.colorspace_settings.name = colorspace
    img.pixels.foreach_set(flipped.ravel())
    img.filepath_raw = str(filepath)
    img.file_format = "PNG"
    img.save()
    img.pack()
    return img


def generate_textures() -> dict:
    """Procedurally generate crisp PNG textures for carbon weave and cargo shipping decal."""
    TEX_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Seamless 2x2 twill carbon-fiber weave (256x256)
    size = 256
    y, x = np.mgrid[0:size, 0:size]
    cell = 8  # pixels per strand
    cx = (x // cell) % 4
    cy = (y // cell) % 4
    lx = (x % cell) / float(cell)
    ly = (y % cell) / float(cell)
    # 2x2 twill pattern mask
    warp = ((cx + cy) % 4) < 2
    profile_x = np.sin(lx * math.pi)
    profile_y = np.sin(ly * math.pi)
    lum = np.where(warp, 0.08 + 0.10 * profile_y, 0.05 + 0.09 * profile_x)
    # Subtle micro-fiber sheen direction
    lum = np.where(warp, lum * (0.92 + 0.14 * np.sin(lx * math.pi)), lum * (0.92 + 0.14 * np.sin(ly * math.pi)))
    carbon = np.zeros((size, size, 4), dtype=np.uint8)
    carbon[..., 0] = np.clip(lum * 235, 0, 255).astype(np.uint8)
    carbon[..., 1] = np.clip(lum * 255, 0, 255).astype(np.uint8)
    carbon[..., 2] = np.clip(lum * 285, 0, 255).astype(np.uint8)
    carbon[..., 3] = 255
    img_carbon = make_image_from_rgba("carbon_weave", carbon, TEX_DIR / "carbon_weave.png", "sRGB")

    # 2. Cargo shipping label decal (512x256)
    w, h = 512, 256
    lbl = np.full((h, w, 4), [240, 234, 222, 255], dtype=np.uint8)

    def rect(x0, y0, x1, y1, color):
        lbl[max(0, y0):min(h, y1), max(0, x0):min(w, x1)] = color

    dark = [28, 34, 42, 255]
    orange = [217, 119, 36, 255]
    cyan = [56, 189, 248, 255]

    # Outer border & header band
    rect(8, 8, w - 8, h - 8, dark)
    rect(16, 16, w - 16, h - 16, [242, 236, 224, 255])
    rect(16, 16, w - 16, 72, dark)
    rect(16, 72, w - 16, 82, cyan)
    rect(340, 16, w - 16, 72, orange)

    # Simple 5x7 bitmap font for crisp decal text
    FONT = {
        "M": ["10001", "11011", "10101", "10001", "10001", "10001", "10001"],
        "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
        "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
        "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
        "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
        "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
        "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01110"],
        "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
        "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
        "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
        "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
        "0": ["01110", "10011", "10101", "10101", "11001", "10001", "01110"],
        "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
        "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
        "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
        "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
        ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
        "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
        " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
    }

    def draw_text(text: str, x0: int, y0: int, scale: int, color):
        cx_ = x0
        for ch in text:
            glyph = FONT.get(ch, FONT[" "])
            for ry, row in enumerate(glyph):
                for rx, val in enumerate(row):
                    if val == "1":
                        rect(cx_ + rx * scale, y0 + ry * scale, cx_ + (rx + 1) * scale, y0 + (ry + 1) * scale, color)
            cx_ += 6 * scale

    draw_text("TF3 CARGO", 32, 27, 5, [245, 248, 252, 255])
    draw_text("01", 392, 27, 5, [24, 24, 24, 255])
    draw_text("DRONE-MK.I", 32, 102, 4, dark)

    # Divider line
    rect(32, 146, w - 32, 150, [180, 174, 162, 255])

    # Crisp barcode bars (deterministic)
    bx = 34
    pattern = [4, 2, 2, 5, 3, 2, 6, 2, 3, 4, 2, 2, 5, 2, 3, 2, 6, 3, 2, 4, 2, 5, 2, 3, 4, 2, 6, 2, 3, 2, 5, 4]
    draw_bar = True
    for pw in pattern:
        if bx + pw > 315:
            break
        if draw_bar:
            rect(bx, 166, bx + pw * 2, 224, dark)
        bx += pw * 2
        draw_bar = not draw_bar

    # "This side up" double arrows icon on lower-right
    rect(348, 164, 476, 228, dark)
    rect(354, 170, 470, 222, [242, 236, 224, 255])
    for ax in (385, 439):
        # Arrow shaft
        rect(ax - 5, 190, ax + 5, 210, dark)
        # Arrow head triangle
        for row_i in range(14):
            rect(ax - row_i, 176 + row_i, ax + row_i, 178 + row_i, dark)
    rect(368, 213, 456, 218, dark)

    img_label = make_image_from_rgba("cargo_label", lbl, TEX_DIR / "cargo_label.png", "sRGB")

    return {"carbon": img_carbon, "cargo_label": img_label}


def build_materials(textures: dict) -> dict:
    mats = {}

    def new_pbr(
        name: str,
        base_color=(0.8, 0.8, 0.8, 1.0),
        metallic=0.0,
        roughness=0.5,
        coat=0.0,
        coat_rough=0.15,
        specular=0.5,
        emission=None,
        emission_strength=0.0,
        image=None,
        uv_scale=None,
    ):
        mat = bpy.data.materials.new(name=name)
        tree = mat.node_tree
        bsdf = find_node_by_type(tree, "BSDF_PRINCIPLED")
        set_bsdf_input(bsdf, "Base Color", base_color)
        set_bsdf_input(bsdf, "Metallic", metallic)
        set_bsdf_input(bsdf, "Roughness", roughness)
        set_bsdf_input(bsdf, "Specular IOR Level", specular)
        set_bsdf_input(bsdf, "Coat Weight", coat)
        set_bsdf_input(bsdf, "Coat Roughness", coat_rough)
        if emission is not None and emission_strength > 0.0:
            set_bsdf_input(bsdf, "Emission Color", emission)
            set_bsdf_input(bsdf, "Emission Strength", emission_strength)
        if image is not None:
            tex_node = tree.nodes.new(type="ShaderNodeTexImage")
            tex_node.image = image
            tex_node.location = (-360, 260)
            if uv_scale is not None:
                tc = tree.nodes.new(type="ShaderNodeTexCoord")
                tc.location = (-780, 260)
                mp = tree.nodes.new(type="ShaderNodeMapping")
                mp.location = (-580, 260)
                mp.inputs["Scale"].default_value = (uv_scale[0], uv_scale[1], 1.0)
                tree.links.new(tc.outputs["UV"], mp.inputs["Vector"])
                tree.links.new(mp.outputs["Vector"], tex_node.inputs["Vector"])
            tree.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
        mats[name] = mat
        return mat

    # Aerospace shell & accents (unified palette with @blender-stations)
    new_pbr("mat_shell_white", base_color=(0.79, 0.84, 0.88, 1.0), metallic=0.06, roughness=0.28, coat=0.45, coat_rough=0.14)
    new_pbr("mat_accent_cyan", base_color=(0.04, 0.50, 0.90, 1.0), metallic=0.18, roughness=0.24, coat=0.50, coat_rough=0.12)
    new_pbr("mat_chassis_slate", base_color=(0.055, 0.072, 0.095, 1.0), metallic=0.35, roughness=0.48)
    new_pbr("mat_carbon", base_color=(0.032, 0.038, 0.046, 1.0), metallic=0.12, roughness=0.34, coat=0.28, coat_rough=0.22,
            image=textures["carbon"], uv_scale=(4.0, 4.0))
    new_pbr("mat_aluminum", base_color=(0.66, 0.71, 0.76, 1.0), metallic=0.90, roughness=0.26)
    new_pbr("mat_dark_metal", base_color=(0.14, 0.16, 0.19, 1.0), metallic=0.82, roughness=0.34)
    new_pbr("mat_copper_coil", base_color=(0.62, 0.28, 0.10, 1.0), metallic=0.92, roughness=0.30)
    new_pbr("mat_rubber", base_color=(0.018, 0.020, 0.024, 1.0), metallic=0.0, roughness=0.86, specular=0.25)
    new_pbr("mat_blade_carbon", base_color=(0.036, 0.044, 0.056, 1.0), metallic=0.18, roughness=0.30, coat=0.30)
    new_pbr("mat_safety_amber", base_color=(0.92, 0.36, 0.02, 1.0), metallic=0.04, roughness=0.28, coat=0.30)
    new_pbr("mat_glass_lens", base_color=(0.01, 0.025, 0.055, 1.0), metallic=0.25, roughness=0.04, coat=1.0, coat_rough=0.03)

    # Cargo box materials
    new_pbr("mat_cargo_box", base_color=(0.68, 0.25, 0.045, 1.0), metallic=0.0, roughness=0.58, specular=0.35)
    new_pbr("mat_cargo_kraft", base_color=(0.50, 0.31, 0.16, 1.0), metallic=0.0, roughness=0.72, specular=0.25)
    new_pbr("mat_cargo_strap", base_color=(0.035, 0.040, 0.048, 1.0), metallic=0.0, roughness=0.78)
    new_pbr("mat_cargo_label", base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.0, roughness=0.65, image=textures["cargo_label"])

    # Emissive navigation & status lights (tuned for AgX so colors stay saturated, not blown-out white)
    new_pbr("mat_emit_red", base_color=(0.95, 0.04, 0.03, 1.0), roughness=0.14,
            emission=(1.0, 0.03, 0.02, 1.0), emission_strength=6.5)
    new_pbr("mat_emit_green", base_color=(0.04, 0.92, 0.18, 1.0), roughness=0.14,
            emission=(0.03, 1.0, 0.16, 1.0), emission_strength=5.8)
    new_pbr("mat_emit_white", base_color=(1.0, 1.0, 1.0, 1.0), roughness=0.12,
            emission=(0.94, 0.97, 1.0, 1.0), emission_strength=10.0)
    new_pbr("mat_emit_cyan", base_color=(0.04, 0.62, 1.0, 1.0), roughness=0.16,
            emission=(0.03, 0.58, 1.0, 1.0), emission_strength=2.8)

    return mats


# ---------------------------------------------------------------------------
# BMesh Geometry Builder Helper
# ---------------------------------------------------------------------------
class PartBuilder:
    """Accumulates geometry with per-face material indices into a single clean mesh."""

    def __init__(self, mat_list: list):
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")
        self.mat_list = list(mat_list)
        self.mat_index = {m.name: i for i, m in enumerate(mat_list)}

    def _mi(self, mat_name: str) -> int:
        return self.mat_index[mat_name]

    def _assign_faces(self, faces, mat_name: str, smooth: bool = False, auto_box_uv: bool = True, uv_scale: float = 1.0):
        mi = self._mi(mat_name)
        for f in faces:
            if not f.is_valid:
                continue
            f.material_index = mi
            f.smooth = smooth
            if auto_box_uv:
                n = f.normal
                ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
                for loop in f.loops:
                    co = loop.vert.co
                    if az >= ax and az >= ay:
                        loop[self.uv_layer].uv = (co.x * uv_scale, co.y * uv_scale)
                    elif ax >= ay:
                        loop[self.uv_layer].uv = (co.y * uv_scale, co.z * uv_scale)
                    else:
                        loop[self.uv_layer].uv = (co.x * uv_scale, co.z * uv_scale)

    def add_box(self, size, center=(0, 0, 0), rot=(0, 0, 0), mat_name="mat_chassis_slate",
                bevel: float = 0.0, segments: int = 1, smooth: bool = False, uv_scale: float = 1.0):
        sx, sy, sz = size
        m = Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4() @ Matrix.Diagonal((sx, sy, sz, 1.0))
        ret = bmesh.ops.create_cube(self.bm, size=1.0, matrix=m)
        verts = ret["verts"]
        vset = set(verts)
        edges = [e for e in self.bm.edges if e.verts[0] in vset and e.verts[1] in vset]
        faces = [f for f in self.bm.faces if all(v in vset for v in f.verts)]
        if bevel > 0.0:
            bev = bmesh.ops.bevel(
                self.bm, geom=edges, offset=bevel, offset_type="OFFSET",
                segments=segments, profile=0.5, affect="EDGES", clamp_overlap=True
            )
            all_verts = vset | {v for v in bev["verts"]}
            faces = [f for f in self.bm.faces if all(v in all_verts for v in f.verts)]
        self._assign_faces(faces, mat_name, smooth=smooth, uv_scale=uv_scale)
        return faces

    def add_cylinder_between(self, p0, p1, r0: float, r1: float | None = None, segs: int = 12,
                             mat_name="mat_carbon", cap: bool = True, smooth: bool = True, uv_scale: float = 2.0):
        if r1 is None:
            r1 = r0
        v0 = Vector(p0)
        v1 = Vector(p1)
        vec = v1 - v0
        length = vec.length
        if length < 1e-6:
            return []
        mid = (v0 + v1) * 0.5
        quat = Vector((0, 0, 1)).rotation_difference(vec.normalized())
        mat = Matrix.Translation(mid) @ quat.to_matrix().to_4x4()
        ret = bmesh.ops.create_cone(
            self.bm, cap_ends=cap, cap_tris=False, segments=segs,
            radius1=r0, radius2=r1, depth=length, matrix=mat
        )
        vset = set(ret["verts"])
        faces = [f for f in self.bm.faces if all(v in vset for v in f.verts)]
        self._assign_faces(faces, mat_name, smooth=smooth, uv_scale=uv_scale)
        return faces

    def add_cylinder(self, center, radius: float, depth: float, r_top: float | None = None,
                     segs: int = 16, rot=(0, 0, 0), mat_name="mat_aluminum", cap: bool = True, smooth: bool = True):
        if r_top is None:
            r_top = radius
        m = Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
        ret = bmesh.ops.create_cone(
            self.bm, cap_ends=cap, cap_tris=False, segments=segs,
            radius1=radius, radius2=r_top, depth=depth, matrix=m
        )
        vset = set(ret["verts"])
        faces = [f for f in self.bm.faces if all(v in vset for v in f.verts)]
        self._assign_faces(faces, mat_name, smooth=smooth)
        return faces

    def add_uv_sphere(self, center, radius: float, segs: int = 12, rings: int = 8, scale=(1, 1, 1),
                      mat_name="mat_emit_white", smooth: bool = True):
        m = Matrix.Translation(Vector(center)) @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0))
        ret = bmesh.ops.create_uvsphere(self.bm, u_segments=segs, v_segments=rings, radius=radius, matrix=m)
        vset = set(ret["verts"])
        faces = [f for f in self.bm.faces if all(v in vset for v in f.verts)]
        self._assign_faces(faces, mat_name, smooth=smooth)
        return faces

    def add_loft(self, rings_xyz: list[list[tuple[float, float, float]]], mat_name: str,
                 cap_start: bool = True, cap_end: bool = True, smooth: bool = False,
                 ring_mats: list[str] | None = None, uv_scale: float = 1.0):
        """Loft closed vertex rings into a manifold shell."""
        n = len(rings_xyz[0])
        bm_rings = []
        for ring in rings_xyz:
            bm_rings.append([self.bm.verts.new(Vector(p)) for p in ring])
        created = []
        for ri in range(len(bm_rings) - 1):
            r_a = bm_rings[ri]
            r_b = bm_rings[ri + 1]
            use_mat = ring_mats[ri] if ring_mats else mat_name
            for i in range(n):
                j = (i + 1) % n
                f = self.bm.faces.new((r_a[i], r_a[j], r_b[j], r_b[i]))
                self._assign_faces([f], use_mat, smooth=smooth, uv_scale=uv_scale)
                created.append(f)
        if cap_start:
            f = self.bm.faces.new(list(reversed(bm_rings[0])))
            self._assign_faces([f], mat_name, smooth=False, uv_scale=uv_scale)
            created.append(f)
        if cap_end:
            f = self.bm.faces.new(bm_rings[-1])
            self._assign_faces([f], mat_name, smooth=False, uv_scale=uv_scale)
            created.append(f)
        return created

    def add_arc_tube(self, center: tuple[float, float, float], radius: float,
                     angle_start_deg: float, angle_end_deg: float, steps: int,
                     prof_w: float, prof_h: float, mat_name: str = "mat_carbon",
                     smooth: bool = True, cap_ends: bool = True):
        """Build a sleek 6-point chamfered arc (leaner tris & smooth shading without stripe banding)."""
        cx, cy, cz = center
        hw = prof_w * 0.5
        hh = prof_h * 0.5
        ch = min(hw, hh) * 0.35
        prof = [
            (-hw + ch, -hh),
            ( hw - ch, -hh),
            ( hw,       0.0),
            ( hw - ch,  hh),
            (-hw + ch,  hh),
            (-hw,       0.0),
        ]
        rings = []
        for s in range(steps + 1):
            t = s / float(steps)
            ang = math.radians(angle_start_deg + (angle_end_deg - angle_start_deg) * t)
            ca, sa = math.cos(ang), math.sin(ang)
            taper = 0.78 if (s == 0 or s == steps) else 1.0
            ring = []
            for dr, dz in prof:
                rr = radius + dr * taper
                ring.append((cx + rr * ca, cy + rr * sa, cz + dz * taper))
            rings.append(ring)
        return self.add_loft(rings, mat_name=mat_name, cap_start=cap_ends, cap_end=cap_ends, smooth=smooth, uv_scale=0.35)

    def add_decal_quad(self, p0, p1, p2, p3, mat_name: str):
        """Create a quad face with explicit [0,1] UVs (p0=BL, p1=BR, p2=TR, p3=TL)."""
        v0 = self.bm.verts.new(Vector(p0))
        v1 = self.bm.verts.new(Vector(p1))
        v2 = self.bm.verts.new(Vector(p2))
        v3 = self.bm.verts.new(Vector(p3))
        f = self.bm.faces.new((v0, v1, v2, v3))
        f.material_index = self._mi(mat_name)
        f.smooth = False
        uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        for loop, uv in zip(f.loops, uvs):
            loop[self.uv_layer].uv = uv
        return f

    def to_object(self, name: str, col, origin=(0, 0, 0)):
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        mesh = bpy.data.meshes.new(name)
        self.bm.to_mesh(mesh)
        self.bm.free()
        for mat in self.mat_list:
            mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        obj.location = Vector(origin)
        link_to_collection(obj, col)
        return obj


# ---------------------------------------------------------------------------
# Sub-Assembly Builders
# ---------------------------------------------------------------------------
def fuselage_ring(x: float, half_w: float, z_bot: float, z_top: float, bevel_ratio: float = 0.24):
    """8-point symmetric aerospace fuselage cross-section (CCW viewed from +X)."""
    h = z_top - z_bot
    zm = z_bot + h * 0.44
    z_upper_ch = z_top - h * bevel_ratio
    z_lower_ch = z_bot + h * (bevel_ratio * 0.9)
    y_ch = half_w * 0.72
    return [
        (x, -y_ch, z_bot),
        (x,  y_ch, z_bot),
        (x,  half_w, z_lower_ch),
        (x,  half_w * 0.98, zm + h * 0.14),
        (x,  y_ch * 1.04, z_upper_ch),
        (x,  half_w * 0.56, z_top),
        (x, -half_w * 0.56, z_top),
        (x, -y_ch * 1.04, z_upper_ch),
        (x, -half_w * 0.98, zm + h * 0.14),
        (x, -half_w, z_lower_ch),
    ]


def interp_fuselage(x: float, sections: list[tuple[float, float, float, float]]):
    """Piecewise-linearly interpolate (half_w, z_bot, z_top) at longitudinal coordinate x."""
    if x <= sections[0][0]:
        return sections[0][1], sections[0][2], sections[0][3]
    if x >= sections[-1][0]:
        return sections[-1][1], sections[-1][2], sections[-1][3]
    for i in range(len(sections) - 1):
        x0, hw0, zb0, zt0 = sections[i]
        x1, hw1, zb1, zt1 = sections[i + 1]
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            return (
                hw0 + (hw1 - hw0) * t,
                zb0 + (zb1 - zb0) * t,
                zt0 + (zt1 - zt0) * t,
            )
    return sections[-1][1], sections[-1][2], sections[-1][3]


def fuselage_surface_y(x: float, z: float, sections, bevel_ratio: float = 0.24) -> float:
    """Return exact |y| of the fuselage loft outer surface at (x, z) on the +Y half."""
    hw, zb, zt = interp_fuselage(x, sections)
    ring = fuselage_ring(x, hw, zb, zt, bevel_ratio)
    # +Y half ascending in z: v1(bot) -> v2 -> v3 -> v4 -> v5(top)
    chain = [ring[1], ring[2], ring[3], ring[4], ring[5]]
    for i in range(len(chain) - 1):
        _, y0, z0 = chain[i]
        _, y1, z1 = chain[i + 1]
        if z0 <= z <= z1 and abs(z1 - z0) > 1e-6:
            t = (z - z0) / (z1 - z0)
            return y0 + (y1 - y0) * t
    return chain[2][1]


def fuselage_surface_z(x: float, abs_y: float, sections, bevel_ratio: float = 0.24) -> float:
    """Return exact upper shell z of the fuselage loft at (x, |y|)."""
    hw, zb, zt = interp_fuselage(x, sections)
    ring = fuselage_ring(x, hw, zb, zt, bevel_ratio)
    # Top deck flat region: 0 <= |y| <= ring[5][1]
    if abs_y <= ring[5][1]:
        return ring[5][2]
    # Sloped upper shoulder: v5 -> v4 -> v3
    for a, b in ((ring[5], ring[4]), (ring[4], ring[3])):
        _, y0, z0 = a
        _, y1, z1 = b
        if y0 <= abs_y <= y1 and abs(y1 - y0) > 1e-6:
            t = (abs_y - y0) / (y1 - y0)
            return z0 + (z1 - z0) * t
    return ring[3][2]


def add_conformal_strip(pb: PartBuilder, xs: list[float], p_fn, n_fn,
                        half_w: float, embed: float, proud: float, mat_name: str):
    """Loft a razor-flush trim strip directly along a piecewise-linear fuselage surface."""
    rings = []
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
        ring = [
            tuple(p - b * half_w - n * embed),
            tuple(p + b * half_w - n * embed),
            tuple(p + b * half_w + n * proud),
            tuple(p - b * half_w + n * proud),
        ]
        rings.append(ring)
    return pb.add_loft(rings, mat_name=mat_name, cap_start=True, cap_end=True, smooth=False)


def build_body(mats_dict: dict, col) -> bpy.types.Object:
    mat_order = [
        mats_dict["mat_shell_white"],
        mats_dict["mat_accent_cyan"],
        mats_dict["mat_chassis_slate"],
        mats_dict["mat_carbon"],
        mats_dict["mat_aluminum"],
        mats_dict["mat_dark_metal"],
        mats_dict["mat_copper_coil"],
        mats_dict["mat_rubber"],
        mats_dict["mat_safety_amber"],
        mats_dict["mat_glass_lens"],
        mats_dict["mat_emit_cyan"],
    ]
    pb = PartBuilder(mat_order)

    # --- 1. Main Aerodynamic Fuselage Shell (length 2.16m: X=-1.04..+1.12) ---
    sections = [
        # (x, half_w, z_bot, z_top)
        (-1.04, 0.15, 0.65, 0.80),
        (-0.86, 0.30, 0.60, 0.85),
        (-0.56, 0.43, 0.565, 0.885),
        (-0.10, 0.46, 0.56, 0.895),
        ( 0.42, 0.45, 0.56, 0.885),
        ( 0.78, 0.37, 0.585, 0.855),
        ( 1.02, 0.25, 0.625, 0.805),
        ( 1.12, 0.16, 0.655, 0.765),
    ]
    rings = [fuselage_ring(x, hw, zb, zt) for x, hw, zb, zt in sections]
    # Paint rear & belly slate accents cleanly via per-face normal/height
    faces_shell = pb.add_loft(rings, mat_name="mat_shell_white", smooth=False, uv_scale=0.8)
    for f in faces_shell:
        c = f.calc_center_median()
        n = f.normal
        # Dark belly chassis
        if n.z < -0.35 or c.z < 0.625:
            f.material_index = pb._mi("mat_chassis_slate")
        # Rear dark avionics tail section
        elif c.x < -0.82:
            f.material_index = pb._mi("mat_chassis_slate")
        # Cyan livery side band along the middle flanks
        elif abs(n.y) > 0.35 and -0.68 < c.x < 0.88 and 0.67 < c.z < 0.775:
            f.material_index = pb._mi("mat_accent_cyan")
        # Cyan dorsal nose shoulder accent
        elif n.z > 0.55 and 0.52 < c.x < 0.90 and abs(c.y) < 0.24:
            f.material_index = pb._mi("mat_accent_cyan")

    # Exact outward face normal helpers on upper shoulder (v5->v4) and side flank
    def shoulder_point_and_normal(x: float, side: float, t_frac: float = 0.48):
        hw, zb, zt = interp_fuselage(x, sections)
        ring = fuselage_ring(x, hw, zb, zt)
        v5 = Vector(ring[5])  # top deck edge (+Y)
        v4 = Vector(ring[4])  # shoulder corner (+Y)
        p = v5.lerp(v4, t_frac)
        p.y *= side
        edge = v4 - v5
        n = Vector((0.0, -edge.z * side, edge.y))
        return p, n.normalized()

    def flank_point_and_normal(x: float, side: float, z_val: float):
        y_s = fuselage_surface_y(x, z_val, sections)
        dy_dx = (fuselage_surface_y(min(1.0, x + 0.02), z_val, sections) -
                 fuselage_surface_y(max(-1.0, x - 0.02), z_val, sections)) / 0.04
        dy_dz = (fuselage_surface_y(x, z_val + 0.015, sections) -
                 fuselage_surface_y(x, z_val - 0.015, sections)) / 0.03
        n = Vector((-dy_dx, side, -dy_dz * 0.65)).normalized()
        return Vector((x, side * y_s, z_val)), n

    # 1. Conformal cyan diagonal nose chevron stripes (100% flush along sloped fore-deck)
    nose_xs = [0.46, 0.78, 0.90]
    for side in (-1.0, 1.0):
        def nose_p(x, s=side):
            t = (x - 0.46) / (0.90 - 0.46)
            ay = 0.19 - 0.08 * t
            return (x, s * ay, fuselage_surface_z(x, ay, sections))
        def nose_n(x):
            z0 = fuselage_surface_z(max(0.42, x - 0.02), 0.15, sections)
            z1 = fuselage_surface_z(min(1.00, x + 0.02), 0.15, sections)
            return (-(z1 - z0) / 0.04, 0.0, 1.0)
        add_conformal_strip(pb, nose_xs, nose_p, nose_n, half_w=0.026, embed=0.010, proud=0.006, mat_name="mat_accent_cyan")

    # 2. Conformal cyan upper-shoulder livery pinstripe beside battery bay (exact loft face v5->v4!)
    shoulder_xs = [-0.50, -0.10, 0.36]
    for side in (-1.0, 1.0):
        add_conformal_strip(
            pb, shoulder_xs,
            p_fn=lambda x, s=side: shoulder_point_and_normal(x, s, 0.48)[0],
            n_fn=lambda x, s=side: shoulder_point_and_normal(x, s, 0.48)[1],
            half_w=0.018, embed=0.010, proud=0.006, mat_name="mat_accent_cyan",
        )

    # 3. Conformal dark cooling intake louvers (rear flanks — exact surf_y at every vx!)
    for side in (-1.0, 1.0):
        for vx in (-0.64, -0.54, -0.44):
            p_louver, n_louver = flank_point_and_normal(vx, side, 0.715)
            quat = Vector((0.0, 1.0, 0.0)).rotation_difference(n_louver * side)
            # Embedded inward by 0.005m so inner face is deeply seated inside shell
            embed_center = p_louver - n_louver * 0.005
            rot_eul = quat.to_euler("XYZ")
            pb.add_box(
                (0.052, 0.032, 0.095),
                center=tuple(embed_center),
                rot=(rot_eul.x, 0.16, rot_eul.z),
                mat_name="mat_dark_metal",
            )

    # 4. Conformal cyan side LED status accent bar (vertical mid-flank z=0.715, x=-0.30..+0.20)
    led_xs = [-0.30, -0.10, 0.20]
    for side in (-1.0, 1.0):
        add_conformal_strip(
            pb, led_xs,
            p_fn=lambda x, s=side: flank_point_and_normal(x, s, 0.715)[0],
            n_fn=lambda x, s=side: flank_point_and_normal(x, s, 0.715)[1],
            half_w=0.009, embed=0.010, proud=0.006, mat_name="mat_emit_cyan",
        )

    # Diagnostic printout confirming exact surface contact on all 4 repaired items
    print("[SURFACE CHECK] Nose chevron z(0.90)=", round(fuselage_surface_z(0.90, 0.11, sections), 4),
          "| Shoulder(-0.10)=", tuple(round(v, 4) for v in shoulder_point_and_normal(-0.10, 1.0, 0.48)[0]),
          "| Louver(-0.64) surf_y=", round(fuselage_surface_y(-0.64, 0.715, sections), 4),
          "| LED(-0.10) surf_y=", round(fuselage_surface_y(-0.10, 0.715, sections), 4))

    # --- 2. Top Quick-Swap Battery Pack & Anodized Heatsink ---
    # Lower recessed tray
    pb.add_box((0.94, 0.52, 0.045), center=(-0.06, 0.0, 0.895), mat_name="mat_chassis_slate", bevel=0.008)
    # Main battery enclosure
    pb.add_box((0.82, 0.44, 0.095), center=(-0.06, 0.0, 0.942), mat_name="mat_dark_metal", bevel=0.014, segments=1)
    # Top white-grey aero cover plate
    pb.add_box((0.68, 0.34, 0.024), center=(-0.04, 0.0, 0.996), mat_name="mat_shell_white", bevel=0.006)
    # Center cyan stripe on battery cover
    pb.add_box((0.58, 0.09, 0.008), center=(-0.04, 0.0, 1.010), mat_name="mat_accent_cyan")
    # Side cooling heatsink fins (7 per side)
    for fi in range(7):
        fx = -0.34 + fi * 0.095
        for side in (-1.0, 1.0):
            pb.add_box((0.026, 0.055, 0.058), center=(fx, side * 0.228, 0.945), mat_name="mat_aluminum")
    # Twin safety-amber quick-release battery latches
    for side in (-1.0, 1.0):
        pb.add_box((0.09, 0.045, 0.032), center=(-0.45, side * 0.14, 0.955), mat_name="mat_safety_amber")
    # Rear battery charge LED bar
    pb.add_box((0.022, 0.20, 0.016), center=(-0.472, 0.0, 0.962), mat_name="mat_emit_cyan")

    # --- 3. Front Stereo Optical Vision Bar & Chin LiDAR Module ---
    # Recessed dark visor housing embedded at nose (sleek tapered bezel)
    pb.add_box((0.14, 0.35, 0.11), center=(1.065, 0.0, 0.715), mat_name="mat_chassis_slate", bevel=0.014, segments=1)
    pb.add_box((0.08, 0.31, 0.088), center=(1.105, 0.0, 0.715), mat_name="mat_carbon", bevel=0.008, segments=1)
    # Twin forward stereo obstacle-avoidance lenses
    for ly in (-0.092, 0.092):
        pb.add_cylinder((1.145, ly, 0.715), radius=0.031, depth=0.024, rot=(0, math.pi * 0.5, 0),
                        segs=12, mat_name="mat_aluminum")
        pb.add_cylinder((1.155, ly, 0.715), radius=0.024, depth=0.014, rot=(0, math.pi * 0.5, 0),
                        segs=12, mat_name="mat_glass_lens")
    # Center cyan status indicator dot on nose bar
    pb.add_box((0.018, 0.05, 0.012), center=(1.149, 0.0, 0.715), mat_name="mat_emit_cyan")

    # Compact downward-angled chin LiDAR puck (X=0.82, clear above cargo box front X=0.43!)
    pb.add_box((0.18, 0.16, 0.055), center=(0.82, 0.0, 0.575), mat_name="mat_chassis_slate", bevel=0.008)
    pb.add_cylinder((0.835, 0.0, 0.532), radius=0.056, depth=0.044, segs=12, mat_name="mat_dark_metal")
    pb.add_cylinder((0.835, 0.0, 0.525), radius=0.052, depth=0.024, segs=12, mat_name="mat_glass_lens")
    pb.add_cylinder((0.835, 0.0, 0.506), radius=0.046, depth=0.010, segs=12, mat_name="mat_aluminum")

    # --- 4. Dorsal GPS / RTK Puck & Beacon Mast (keeps max height ~1.10m) ---
    pb.add_cylinder((-0.66, 0.0, 0.945), radius=0.022, depth=0.14, segs=8, mat_name="mat_carbon")
    pb.add_cylinder((-0.66, 0.0, 1.015), radius=0.072, depth=0.032, r_top=0.064, segs=12, mat_name="mat_shell_white")
    pb.add_cylinder((-0.66, 0.0, 1.035), radius=0.032, depth=0.018, segs=10, mat_name="mat_chassis_slate")
    # Rear antenna stub for telemetry
    pb.add_cylinder_between((-0.82, 0.10, 0.84), (-0.90, 0.10, 1.01), r0=0.010, r1=0.006, segs=6, mat_name="mat_carbon")
    pb.add_cylinder_between((-0.82, -0.10, 0.84), (-0.90, -0.10, 1.01), r0=0.010, r1=0.006, segs=6, mat_name="mat_carbon")

    # --- 5. Belly Cargo Release Cradle (stays visible when cargo_box_01 hides!) ---
    # Main belly mounting plate at Z=0.530..0.562
    pb.add_box((0.92, 0.58, 0.032), center=(0.0, 0.0, 0.546), mat_name="mat_chassis_slate", bevel=0.006)
    # 4 corner guide rails & mechanical clamp arms engaging top of cargo box (Z=0.500)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            pb.add_box((0.11, 0.055, 0.044), center=(sx * 0.36, sy * 0.23, 0.518), mat_name="mat_dark_metal")
            # Aluminum latch pin bracket
            pb.add_box((0.05, 0.036, 0.052), center=(sx * 0.24, sy * 0.305, 0.508), mat_name="mat_aluminum")
    # Side retention rails
    for sy in (-1.0, 1.0):
        pb.add_box((0.78, 0.028, 0.022), center=(0.0, sy * 0.285, 0.520), mat_name="mat_aluminum")

    # --- 6. Landing Skids & Angled Carbon Struts (Ground contact EXACT Z=0.000) ---
    for side in (-1.0, 1.0):
        sy = side * SKID_Y
        # Main flat horizontal carbon skid tube (bottom = SKID_Z - SKID_RADIUS = 0.000)
        pb.add_cylinder_between((-0.66, sy, SKID_Z), (0.68, sy, SKID_Z),
                                r0=SKID_RADIUS, r1=SKID_RADIUS, segs=10, mat_name="mat_carbon")
        # Upturned aerodynamic front ski tip
        pb.add_cylinder_between((0.68, sy, SKID_Z), (0.85, sy, SKID_Z + 0.070),
                                r0=SKID_RADIUS, r1=0.020, segs=10, mat_name="mat_carbon")
        pb.add_uv_sphere((0.85, sy, SKID_Z + 0.070), radius=0.020, segs=8, rings=5, mat_name="mat_rubber")
        # Upturned rear ski tip
        pb.add_cylinder_between((-0.66, sy, SKID_Z), (-0.80, sy, SKID_Z + 0.058),
                                r0=SKID_RADIUS, r1=0.020, segs=10, mat_name="mat_carbon")
        pb.add_uv_sphere((-0.80, sy, SKID_Z + 0.058), radius=0.020, segs=8, rings=5, mat_name="mat_rubber")

        # Rubber non-slip ground contact pads (bottom strictly at Z=0.000!)
        for px in (-0.46, 0.46):
            pad_h = 0.060
            pad_w = 0.064
            pad_l = 0.22
            # Placed so min_z = 0.000 exactly
            pb.add_box((pad_l, pad_w, pad_h), center=(px, sy, pad_h * 0.5),
                       mat_name="mat_rubber", bevel=0.006, segments=1)
            # Aluminum T-joint clamp collar atop the pad
            pb.add_box((0.085, 0.068, 0.052), center=(px, sy, 0.056),
                       mat_name="mat_aluminum")

        # Twin angled carbon legs connecting fuselage brackets to skid collars
        for top_x, bot_x in ((-0.40, -0.46), (0.40, 0.46)):
            p_top = (top_x, side * 0.34, 0.585)
            p_bot = (bot_x, sy, 0.056)
            pb.add_cylinder_between(p_top, p_bot, r0=0.022, r1=0.020, segs=8, mat_name="mat_carbon")
            # Upper reinforced leg socket on fuselage belly edge
            pb.add_box((0.09, 0.08, 0.06), center=(top_x, side * 0.35, 0.59),
                       mat_name="mat_aluminum")
        # Subtle horizontal side tie-bar high near belly (well clear of cargo box)
        pb.add_cylinder_between((-0.40, side * 0.35, 0.575), (0.40, side * 0.35, 0.575),
                                r0=0.013, r1=0.013, segs=6, mat_name="mat_dark_metal")

    # --- 7. Six Carbon-Fiber Arms, Motor Mounts & Outer Half-Ring Prop Guards ---
    for name, deg, spin_dir, _ in ROTOR_SPECS:
        ang = math.radians(deg)
        ca, sa = math.cos(ang), math.sin(ang)

        p_root = (ARM_ROOT_R * ca, ARM_ROOT_R * sa, ARM_ROOT_Z)
        p_motor = (R_MOTOR * ca, R_MOTOR * sa, MOTOR_BASE_Z)
        mx, my, mz = p_motor

        # Reinforced arm root clamp housing protruding cleanly from fuselage
        p_clamp_end = ((ARM_ROOT_R + 0.16) * ca, (ARM_ROOT_R + 0.16) * sa, ARM_ROOT_Z + 0.012)
        pb.add_cylinder_between(p_root, p_clamp_end, r0=0.052, r1=0.044, segs=8, mat_name="mat_chassis_slate")
        # Aluminum folding knuckle ring
        p_knuckle = ((ARM_ROOT_R + 0.18) * ca, (ARM_ROOT_R + 0.18) * sa, ARM_ROOT_Z + 0.014)
        pb.add_cylinder_between(p_clamp_end, p_knuckle, r0=0.046, r1=0.046, segs=10, mat_name="mat_aluminum")

        # Main carbon tubular arm
        pb.add_cylinder_between(p_clamp_end, p_motor, r0=0.036, r1=0.030, segs=10, mat_name="mat_carbon")
        # Cyan livery collar band near mid-arm
        p_b0 = (0.86 * ca, 0.86 * sa, ARM_ROOT_Z + (MOTOR_BASE_Z - ARM_ROOT_Z) * ((0.86 - ARM_ROOT_R) / (R_MOTOR - ARM_ROOT_R)))
        p_b1 = (0.98 * ca, 0.98 * sa, ARM_ROOT_Z + (MOTOR_BASE_Z - ARM_ROOT_Z) * ((0.98 - ARM_ROOT_R) / (R_MOTOR - ARM_ROOT_R)))
        pb.add_cylinder_between(p_b0, p_b1, r0=0.0345, r1=0.0335, segs=10, mat_name="mat_accent_cyan")

        # Under-arm stiffening strut brace (industrial look)
        p_u0 = ((ARM_ROOT_R + 0.08) * ca, (ARM_ROOT_R + 0.08) * sa, ARM_ROOT_Z - 0.075)
        p_u1 = (0.76 * ca, 0.76 * sa, ARM_ROOT_Z + (MOTOR_BASE_Z - ARM_ROOT_Z) * ((0.76 - ARM_ROOT_R) / (R_MOTOR - ARM_ROOT_R)) - 0.018)
        pb.add_cylinder_between(p_u0, p_u1, r0=0.014, r1=0.012, segs=6, mat_name="mat_dark_metal")

        # Motor mount base collar
        pb.add_cylinder((mx, my, mz), radius=0.082, depth=0.042, r_top=0.086, segs=10, mat_name="mat_chassis_slate")
        # Lower stator mounting plate
        pb.add_cylinder((mx, my, mz + 0.028), radius=0.086, depth=0.016, segs=10, mat_name="mat_aluminum")
        # Recessed copper stator coil core (clearly visible in detail shot!)
        pb.add_cylinder((mx, my, mz + 0.056), radius=0.064, depth=0.042, segs=10, mat_name="mat_copper_coil")
        # Aluminum cooling ring fins around motor bell
        for hz in (mz + 0.046, mz + 0.066):
            pb.add_cylinder((mx, my, hz), radius=0.077, depth=0.008, segs=10, mat_name="mat_aluminum")
        # Upper brushless motor bell housing (sits just under rotor spinner)
        pb.add_cylinder((mx, my, mz + 0.086), radius=0.075, depth=0.028, r_top=0.068, segs=10, mat_name="mat_dark_metal")
        # Small cyan accent ring on motor outer lip
        pb.add_cylinder((mx, my, mz + 0.076), radius=0.078, depth=0.007, segs=10, mat_name="mat_accent_cyan")

        # Sleek Outer Half-Ring Prop Guard (spans ±105° around outward arm direction)
        guard_start = deg - 105.0
        guard_end = deg + 105.0
        pb.add_arc_tube(
            center=(mx, my, GUARD_Z),
            radius=R_GUARD,
            angle_start_deg=guard_start,
            angle_end_deg=guard_end,
            steps=10,
            prof_w=0.024,
            prof_h=0.032,
            mat_name="mat_chassis_slate",
            smooth=True,
        )
        # Safety-amber outer leading arc trim for high visibility
        pb.add_arc_tube(
            center=(mx, my, GUARD_Z),
            radius=R_GUARD + 0.013,
            angle_start_deg=deg - 28.0,
            angle_end_deg=deg + 28.0,
            steps=4,
            prof_w=0.010,
            prof_h=0.018,
            mat_name="mat_safety_amber",
            smooth=True,
        )

        # Two angled carbon stay struts connecting motor mount base up to prop guard (well below blades!)
        for offset_deg in (-72.0, 72.0):
            sa_rad = math.radians(deg + offset_deg)
            p_s0 = (mx + 0.074 * math.cos(sa_rad), my + 0.074 * math.sin(sa_rad), mz + 0.002)
            p_s1 = (mx + (R_GUARD - 0.010) * math.cos(sa_rad), my + (R_GUARD - 0.010) * math.sin(sa_rad), GUARD_Z - 0.006)
            pb.add_cylinder_between(p_s0, p_s1, r0=0.012, r1=0.010, segs=6, mat_name="mat_dark_metal")

    # Small dark mounting pods for nav/beacon/strobe lights (keeps light nodes seated nicely)
    # Port (-L) & Starboard (-R) wingtip pods on outer edge of mid-left/mid-right guards
    pb.add_box((0.085, 0.048, 0.044), center=(0.0,  R_MOTOR + R_GUARD + 0.016, GUARD_Z), mat_name="mat_chassis_slate", bevel=0.008)
    pb.add_box((0.085, 0.048, 0.044), center=(0.0, -(R_MOTOR + R_GUARD + 0.016), GUARD_Z), mat_name="mat_chassis_slate", bevel=0.008)
    # Top beacon collar on GPS mast
    pb.add_cylinder((-0.66, 0.0, 1.048), radius=0.036, depth=0.020, segs=12, mat_name="mat_dark_metal")
    # Rear strobe bezel on tailcone
    pb.add_box((0.042, 0.068, 0.052), center=(-1.045, 0.0, 0.725), mat_name="mat_dark_metal", bevel=0.008)

    return pb.to_object("body", col, origin=(0, 0, 0))


def build_rotor(name: str, deg: float, spin_dir: int, init_yaw_deg: float, mats_dict: dict, col) -> bpy.types.Object:
    """Build an independent rotor blade assembly whose local origin is EXACTLY at the motor shaft center."""
    ang = math.radians(deg)
    mx = R_MOTOR * math.cos(ang)
    my = R_MOTOR * math.sin(ang)

    mat_order = [
        mats_dict["mat_blade_carbon"],
        mats_dict["mat_aluminum"],
        mats_dict["mat_dark_metal"],
        mats_dict["mat_safety_amber"],
    ]
    pb = PartBuilder(mat_order)

    # Central hub spinner & clamping plate (relative to Z = ROTOR_HUB_Z = 0.935)
    pb.add_cylinder((0, 0, -0.022), radius=0.058, depth=0.026, r_top=0.054, segs=14, mat_name="mat_dark_metal")
    pb.add_cylinder((0, 0, 0.004), radius=0.052, depth=0.026, r_top=0.036, segs=14, mat_name="mat_aluminum")
    pb.add_cylinder((0, 0, 0.022), radius=0.022, depth=0.014, r_top=0.008, segs=10, mat_name="mat_dark_metal")

    # 2 sculpted tapered, pitched airfoil blades
    stations = [
        # (r, chord, thickness, pitch_deg, z_offset)
        (0.050, 0.042, 0.014, 15.0, 0.000),
        (0.110, 0.068, 0.013, 12.0, 0.002),
        (0.240, 0.088, 0.010,  9.0, 0.004),
        (0.390, 0.072, 0.007,  6.5, 0.006),
        (0.455, 0.058, 0.0055, 5.5, 0.008),
        (R_BLADE, 0.036, 0.004, 4.5, 0.010),
    ]
    for side in (0, 1):
        base_yaw = side * math.pi
        rings = []
        for r, chord, thick, pitch_deg, z_off in stations:
            hc = chord * 0.5
            ht = thick * 0.5
            pr = math.radians(pitch_deg * spin_dir)
            cp, sp = math.cos(pr), math.sin(pr)
            # 4-point diamond airfoil cross-section (leading edge sharper, trailing thin)
            prof_yz = [
                ( hc,  0.0),
                ( 0.15 * hc,  ht),
                (-hc,  0.0),
                ( 0.15 * hc, -ht * 0.55),
            ]
            ring = []
            for py, pz in prof_yz:
                ry = py * cp - pz * sp
                rz = py * sp + pz * cp + z_off
                # Rotate by side yaw
                vx = r * math.cos(base_yaw) - ry * math.sin(base_yaw)
                vy = r * math.sin(base_yaw) + ry * math.cos(base_yaw)
                ring.append((vx, vy, rz))
            rings.append(ring)
        # Outer segment painted high-visibility safety amber!
        ring_mats = [
            "mat_blade_carbon",
            "mat_blade_carbon",
            "mat_blade_carbon",
            "mat_blade_carbon",
            "mat_safety_amber",
        ]
        pb.add_loft(rings, mat_name="mat_blade_carbon", cap_start=True, cap_end=True, smooth=False, ring_mats=ring_mats)

    obj = pb.to_object(name, col, origin=(mx, my, ROTOR_HUB_Z))
    obj.rotation_euler = Euler((0.0, 0.0, math.radians(init_yaw_deg)), "XYZ")
    return obj


def build_cargo_box(mats_dict: dict, col) -> bpy.types.Object:
    """Build independent bottom cargo crate suspended between fuselage cradle and landing skids."""
    mat_order = [
        mats_dict["mat_cargo_box"],
        mats_dict["mat_cargo_kraft"],
        mats_dict["mat_cargo_strap"],
        mats_dict["mat_chassis_slate"],
        mats_dict["mat_aluminum"],
        mats_dict["mat_cargo_label"],
    ]
    pb = PartBuilder(mat_order)

    # All coordinates relative to cargo box geometric center (0, 0, CARGO_CENTER_Z = 0.320)
    # Main beveled industrial orange logistics crate
    pb.add_box((CARGO_L, CARGO_W, CARGO_H), center=(0, 0, 0), mat_name="mat_cargo_box", bevel=0.012, segments=1)

    # Kraft recessed side panels for rich two-tone industrial texture
    for sy in (-1.0, 1.0):
        pb.add_box((CARGO_L - 0.14, 0.012, CARGO_H - 0.11), center=(0, sy * (CARGO_W * 0.5 - 0.002), 0),
                   mat_name="mat_cargo_kraft")
    for sx in (-1.0, 1.0):
        pb.add_box((0.012, CARGO_W - 0.14, CARGO_H - 0.11), center=(sx * (CARGO_L * 0.5 - 0.002), 0, 0),
                   mat_name="mat_cargo_kraft")

    # 8 reinforced dark-slate corner bumpers
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                pb.add_box(
                    (0.088, 0.088, 0.072),
                    center=(sx * (CARGO_L * 0.5 - 0.030), sy * (CARGO_W * 0.5 - 0.030), sz * (CARGO_H * 0.5 - 0.024)),
                    mat_name="mat_chassis_slate",
                )

    # Twin heavy black nylon strapping bands wrapping around X = ±0.24
    for bx in (-0.24, 0.24):
        pb.add_box((0.034, CARGO_W + 0.018, CARGO_H + 0.016), center=(bx, 0, 0), mat_name="mat_cargo_strap")
        # Top metal buckle lugs engaging fuselage cradle at Z=0.500 (local z = +0.180)
        for sy in (-1.0, 1.0):
            pb.add_box((0.056, 0.044, 0.032), center=(bx, sy * (CARGO_W * 0.5 - 0.010), CARGO_H * 0.5 + 0.004),
                       mat_name="mat_aluminum")

    # Crisp shipping decal label on BOTH long flanks (+Y and -Y)
    lw, lh = 0.26, 0.13
    ly_off = CARGO_W * 0.5 + 0.0085
    # -Y face (facing hero/side cameras!)
    pb.add_decal_quad(
        (-lw * 0.5, -ly_off, -lh * 0.5),
        ( lw * 0.5, -ly_off, -lh * 0.5),
        ( lw * 0.5, -ly_off,  lh * 0.5),
        (-lw * 0.5, -ly_off,  lh * 0.5),
        mat_name="mat_cargo_label",
    )
    # +Y face
    pb.add_decal_quad(
        ( lw * 0.5,  ly_off, -lh * 0.5),
        (-lw * 0.5,  ly_off, -lh * 0.5),
        (-lw * 0.5,  ly_off,  lh * 0.5),
        ( lw * 0.5,  ly_off,  lh * 0.5),
        mat_name="mat_cargo_label",
    )

    return pb.to_object("cargo_box_01", col, origin=(0.0, 0.0, CARGO_CENTER_Z))


def build_light_node(name: str, pos, radius: float, scale, mat, col) -> bpy.types.Object:
    pb = PartBuilder([mat])
    pb.add_uv_sphere((0, 0, 0), radius=radius, segs=10, rings=6, scale=scale, mat_name=mat.name, smooth=True)
    return pb.to_object(name, col, origin=pos)


# ---------------------------------------------------------------------------
# Studio Lighting, Seamless Backdrop & Cameras (excluded from FBX/GLB export)
# ---------------------------------------------------------------------------
def build_studio(studio_col) -> dict:
    # World: dark cool charcoal gradient backdrop
    world = bpy.data.worlds.new("StudioWorld")
    bpy.context.scene.world = world
    wt = world.node_tree
    bg = find_node_by_type(wt, "BACKGROUND")
    tc = wt.nodes.new(type="ShaderNodeTexCoord")
    sep = wt.nodes.new(type="ShaderNodeSeparateXYZ")
    ramp = wt.nodes.new(type="ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.018, 0.024, 0.032, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.068, 0.088, 0.118, 1.0)
    wt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    wt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    wt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.55

    # Studio floor at EXACT Z = 0.000
    floor_mat = bpy.data.materials.new("mat_studio_floor")
    bsdf = find_node_by_type(floor_mat.node_tree, "BSDF_PRINCIPLED")
    set_bsdf_input(bsdf, "Base Color", (0.055, 0.066, 0.082, 1.0))
    set_bsdf_input(bsdf, "Roughness", 0.46)
    set_bsdf_input(bsdf, "Metallic", 0.15)
    set_bsdf_input(bsdf, "Specular IOR Level", 0.45)

    bpy.ops.mesh.primitive_circle_add(vertices=64, radius=24.0, fill_type="NGON", location=(0, 0, 0.0))
    floor = bpy.context.active_object
    floor.name = "studio_floor"
    floor.data.materials.append(floor_mat)
    link_to_collection(floor, studio_col)

    # Subtle matte reference grid lines at Z=0.001 + crisp Z=0 datum rail for side-view inspection
    grid_mat = bpy.data.materials.new("mat_studio_grid")
    g_bsdf = find_node_by_type(grid_mat.node_tree, "BSDF_PRINCIPLED")
    set_bsdf_input(g_bsdf, "Base Color", (0.20, 0.28, 0.36, 1.0))
    set_bsdf_input(g_bsdf, "Roughness", 0.55)
    bm = bmesh.new()
    for gi in range(-6, 7):
        off = gi * 0.5
        hw = 0.005 if gi % 2 == 0 else 0.0025
        for horiz in (True, False):
            if horiz:
                v = [(-3.5, off - hw, 0.0008), (3.5, off - hw, 0.0008), (3.5, off + hw, 0.0008), (-3.5, off + hw, 0.0008)]
            else:
                v = [(off - hw, -3.5, 0.0008), (off + hw, -3.5, 0.0008), (off + hw, 3.5, 0.0008), (off - hw, 3.5, 0.0008)]
            bm.faces.new([bm.verts.new(p) for p in v])
    gmesh = bpy.data.meshes.new("studio_grid")
    bm.to_mesh(gmesh)
    bm.free()
    gmesh.materials.append(grid_mat)
    grid_obj = bpy.data.objects.new("studio_grid", gmesh)
    link_to_collection(grid_obj, studio_col)

    # Crisp subtle ground-level Z=0 datum bar visible in orthographic side view
    datum_mat = bpy.data.materials.new("mat_ground_datum")
    d_bsdf = find_node_by_type(datum_mat.node_tree, "BSDF_PRINCIPLED")
    set_bsdf_input(d_bsdf, "Base Color", (0.20, 0.42, 0.56, 1.0))
    set_bsdf_input(d_bsdf, "Emission Color", (0.18, 0.52, 0.72, 1.0))
    set_bsdf_input(d_bsdf, "Emission Strength", 1.2)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 2.35, 0.0))
    datum = bpy.context.active_object
    datum.name = "studio_datum_line"
    datum.scale = (4.6, 0.012, 0.008)
    datum.data.materials.append(datum_mat)
    link_to_collection(datum, studio_col)
    # Only show side-view Z=0 reference bar in side view? Actually subtle enough to look crisp, or hide from hero/top:
    side_backdrop_mat = bpy.data.materials.new("mat_side_backdrop_ground")
    sb_bsdf = find_node_by_type(side_backdrop_mat.node_tree, "BSDF_PRINCIPLED")
    set_bsdf_input(sb_bsdf, "Base Color", (0.06, 0.08, 0.11, 1.0))
    set_bsdf_input(sb_bsdf, "Roughness", 0.9)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 2.40, -0.60), rotation=(math.pi * 0.5, 0.0, 0.0))
    side_band = bpy.context.active_object
    side_band.name = "studio_side_ground_band"
    side_band.scale = (8.0, 1.2, 1.0)
    side_band.data.materials.append(side_backdrop_mat)
    link_to_collection(side_band, studio_col)

    # Three-point lighting + cool rim separation
    def add_area_light(name, loc, target, energy, color, size_x, size_y=None):
        ld = bpy.data.lights.new(name=name, type="AREA")
        ld.energy = energy
        ld.color = color
        ld.shape = "RECTANGLE" if size_y is not None else "SQUARE"
        ld.size = size_x
        if size_y is not None:
            ld.size_y = size_y
        obj = bpy.data.objects.new(name, ld)
        obj.location = Vector(loc)
        direction = Vector(target) - obj.location
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        link_to_collection(obj, studio_col)
        return obj

    add_area_light("key_light",  ( 4.0, -3.8, 3.6), (0.0, 0.0, 0.55), 520.0, (1.00, 0.96, 0.90), 2.8, 2.2)
    add_area_light("fill_light", ( 2.8,  4.4, 2.2), (0.0, 0.0, 0.50), 210.0, (0.78, 0.88, 1.00), 3.6, 2.6)
    add_area_light("rim_light",  (-4.2,  1.2, 2.6), (0.0, 0.0, 0.65), 380.0, (0.72, 0.90, 1.00), 3.8, 1.4)
    add_area_light("top_soft",   ( 0.2, -0.4, 5.2), (0.0, 0.0, 0.65), 140.0, (0.94, 0.96, 1.00), 3.2, 3.2)

    # Cameras
    def make_cam(name, loc, target, lens=42.0, ortho=False, ortho_scale=4.5, up="Y"):
        cd = bpy.data.cameras.new(name)
        if ortho:
            cd.type = "ORTHO"
            cd.ortho_scale = ortho_scale
        else:
            cd.type = "PERSP"
            cd.lens = lens
        cd.clip_start = 0.05
        cd.clip_end = 100.0
        obj = bpy.data.objects.new(name, cd)
        obj.location = Vector(loc)
        direction = Vector(target) - obj.location
        obj.rotation_euler = direction.to_track_quat("-Z", up).to_euler()
        link_to_collection(obj, studio_col)
        return obj

    cams = {
        "hero": make_cam(
            "cam_hero",
            loc=(3.88, -3.65, 2.22),
            target=(0.02, 0.0, 0.56),
            lens=40.0,
        ),
        "top": make_cam(
            "cam_top",
            loc=(0.0, 0.0, 6.4),
            target=(0.0, 0.0, 0.5),
            ortho=True,
            ortho_scale=5.85,
            up="Y",
        ),
        "side": make_cam(
            "cam_side",
            loc=(0.0, -5.8, 0.50),
            target=(0.0, 0.0, 0.50),
            ortho=True,
            ortho_scale=4.25,
            up="Z",
        ),
        "detail": make_cam(
            "cam_detail",
            loc=(2.05, -1.78, 0.72),
            target=(0.45, -0.35, 0.50),
            lens=46.0,
        ),
    }
    # Ensure top view has nose (+X) pointing right and +Y pointing up on image
    cams["top"].rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    # Ensure side view looks cleanly along +Y with +Z up and +X right
    cams["side"].rotation_euler = Euler((math.pi * 0.5, 0.0, 0.0), "XYZ")

    return cams


def configure_render(samples: int = 40) -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    try:
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scene.render.resolution_x = RENDER_W
    scene.render.resolution_y = RENDER_H
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    # AgX color management
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.look = "None"
        except Exception:
            pass
    scene.view_settings.exposure = 0.35


# ---------------------------------------------------------------------------
# Stats, Grounding Verification & Export
# ---------------------------------------------------------------------------
def compute_world_bbox(objs):
    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    for obj in objs:
        if obj.type != "MESH":
            continue
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            min_v.x = min(min_v.x, wc.x)
            min_v.y = min(min_v.y, wc.y)
            min_v.z = min(min_v.z, wc.z)
            max_v.x = max(max_v.x, wc.x)
            max_v.y = max(max_v.y, wc.y)
            max_v.z = max(max_v.z, wc.z)
    return min_v, max_v


def count_tris(objs):
    total_tris = 0
    per_obj = []
    deps = bpy.context.evaluated_depsgraph_get()
    for obj in objs:
        if obj.type != "MESH":
            continue
        eval_obj = obj.evaluated_get(deps)
        mesh = eval_obj.to_mesh()
        mesh.calc_loop_triangles()
        tris = len(mesh.loop_triangles)
        total_tris += tris
        per_obj.append((obj.name, tris, len(mesh.vertices)))
        eval_obj.to_mesh_clear()
    return total_tris, per_obj


def select_only(objs) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        obj.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]


def main() -> None:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    clear_scene()

    drone_col = get_or_create_collection("Drone")
    studio_col = get_or_create_collection("Studio")

    textures = generate_textures()
    mats = build_materials(textures)

    # Root empty at (0, 0, 0) — ground plane Z=0, +X nose
    root = bpy.data.objects.new("drone_root", None)
    root.empty_display_type = "ARROWS"
    root.empty_display_size = 0.45
    root.location = Vector((0.0, 0.0, 0.0))
    link_to_collection(root, drone_col)

    drone_parts = []

    body = build_body(mats, drone_col)
    body.parent = root
    drone_parts.append(body)

    cargo = build_cargo_box(mats, drone_col)
    cargo.parent = root
    drone_parts.append(cargo)

    for rname, deg, spin_dir, yaw_deg in ROTOR_SPECS:
        rotor = build_rotor(rname, deg, spin_dir, yaw_deg, mats, drone_col)
        rotor.parent = root
        drone_parts.append(rotor)

    # Navigation / anti-collision lights
    pos_l = build_light_node(
        "positionlight_l", (0.0, R_MOTOR + R_GUARD + 0.036, GUARD_Z),
        radius=0.022, scale=(1.15, 0.85, 0.80), mat=mats["mat_emit_red"], col=drone_col,
    )
    pos_l.parent = root
    drone_parts.append(pos_l)

    pos_r = build_light_node(
        "positionlight_r", (0.0, -(R_MOTOR + R_GUARD + 0.036), GUARD_Z),
        radius=0.022, scale=(1.15, 0.85, 0.80), mat=mats["mat_emit_green"], col=drone_col,
    )
    pos_r.parent = root
    drone_parts.append(pos_r)

    beacon = build_light_node(
        "beaconlight", (-0.66, 0.0, 1.072),
        radius=0.026, scale=(1.0, 1.0, 0.92), mat=mats["mat_emit_red"], col=drone_col,
    )
    beacon.parent = root
    drone_parts.append(beacon)

    strobe = build_light_node(
        "strobelight", (-1.068, 0.0, 0.725),
        radius=0.022, scale=(0.85, 1.15, 0.85), mat=mats["mat_emit_white"], col=drone_col,
    )
    strobe.parent = root
    drone_parts.append(strobe)

    # Force matrix update before bbox measurement
    bpy.context.view_layer.update()

    # Verify strict grounding (min Z == 0.000)
    bmin, bmax = compute_world_bbox(drone_parts)
    if abs(bmin.z) > 1e-4:
        shift_z = -bmin.z
        for p in drone_parts:
            p.location.z += shift_z
        bpy.context.view_layer.update()
        bmin, bmax = compute_world_bbox(drone_parts)
        print(f"[GROUNDING] Adjusted drone children by delta_z={shift_z:+.5f} m")

    # Studio & Cameras
    cams = build_studio(studio_col)
    configure_render(samples=48)
    bpy.context.scene.camera = cams["hero"]

    # Pack images & save .blend (remove any automatic .blend1 backup)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))
    blend1 = EXPORT_DIR / "delivery_drone.blend1"
    if blend1.exists():
        blend1.unlink()

    # Print statistics
    total_tris, per_obj = count_tris(drone_parts)
    dims = bmax - bmin
    print("=" * 64)
    print("DELIVERY DRONE MK.I — ASSET REPORT")
    print("=" * 64)
    print(f"Dimensions (L x W x H): {dims.x:.3f} m x {dims.y:.3f} m x {dims.z:.3f} m")
    print(f"BBox Min: ({bmin.x:.4f}, {bmin.y:.4f}, {bmin.z:.4f})")
    print(f"BBox Max: ({bmax.x:.4f}, {bmax.y:.4f}, {bmax.z:.4f})")
    print(f"Total Triangles: {total_tris}")
    print("Node Hierarchy (under drone_root):")
    for name, tris, verts in per_obj:
        obj = bpy.data.objects[name]
        loc = obj.location
        print(f"  - {name:16s} | tris={tris:5d} | verts={verts:5d} | origin=({loc.x:+.3f}, {loc.y:+.3f}, {loc.z:+.3f})")
    print("=" * 64)

    # Export FBX (ONLY Drone hierarchy — no studio floor/lights/cameras)
    export_objs = [root] + drone_parts
    select_only(export_objs)
    bpy.ops.export_scene.fbx(
        filepath=str(OUT_FBX),
        use_selection=True,
        object_types={"EMPTY", "MESH"},
        global_scale=1.0,
        apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_ALL",
        axis_forward="-Z",
        axis_up="Y",
        use_space_transform=True,
        bake_space_transform=False,
        mesh_smooth_type="FACE",
        use_mesh_modifiers=True,
        use_triangles=False,
        path_mode="COPY",
        embed_textures=True,
    )

    # Export GLB (ONLY Drone hierarchy)
    select_only(export_objs)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT_GLB),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
    )

    # Render 4 studio preview shots
    scene = bpy.context.scene
    render_jobs = [
        ("hero",   EXPORT_DIR / "delivery_drone_hero.png",   48),
        ("top",    EXPORT_DIR / "delivery_drone_top.png",    32),
        ("side",   EXPORT_DIR / "delivery_drone_side.png",   32),
        ("detail", EXPORT_DIR / "delivery_drone_detail.png", 48),
    ]
    for key, out_path, spp in render_jobs:
        # Show the vertical side-view Z=0 reference wall/line strictly in the orthographic side view
        for helper_name in ("studio_datum_line", "studio_side_ground_band"):
            hobj = bpy.data.objects.get(helper_name)
            if hobj is not None:
                hobj.hide_render = (key != "side")
        scene.camera = cams[key]
        scene.cycles.samples = spp
        scene.render.filepath = str(out_path)
        bpy.ops.render.render(write_still=True)
        print(f"[RENDER] Saved {out_path}")

    print("[DONE] All exports and renders completed successfully.")


if __name__ == "__main__":
    main()
