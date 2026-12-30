"""Procedural Blender 5.3+ builder for Transport Fever 3 drone station assets.

Assets generated (exported as .blend, .fbx, .glb + studio daylight PNG previews):
  1. drone_hub        (38m x 32m core industrial logistics hub, -Y road side)
  2. drone_dropoff    (12m x 12m compact urban unload + maintenance pad, -Y road side)
  3. drone_pad_module (16m x 16m expandable landing pad module, -Y connector side)

Run headless:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background --python blender/build_stations.py
"""

from __future__ import annotations

import json
import math
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple

import bpy
import bmesh
from mathutils import Euler, Matrix, Vector

# ---------------------------------------------------------------------------
# Paths & global settings
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
EXPORT_DIR = os.path.join(SCRIPT_DIR, "exports")
os.makedirs(EXPORT_DIR, exist_ok=True)

# Unified modern industrial color palette (sRGB hex converted to linear internally)
PALETTE = {
    "concrete_light": "#B8BEC4",
    "concrete_dark": "#8E969E",
    "concrete_curb": "#69727B",
    "asphalt_pad": "#383F47",
    "asphalt_dark": "#262C33",
    "slate_frame": "#28313D",
    "slate_panel": "#475569",
    "metal_light": "#CBD5E1",
    "metal_silver": "#94A3B8",
    "metal_dark": "#1E293B",
    "cyan_accent": "#38BDF8",
    "cyan_dark": "#0284C7",
    "amber_safety": "#F59E0B",
    "amber_dark": "#B45309",
    "red_beacon": "#EF4444",
    "green_status": "#22C55E",
    "white_mark": "#F1F5F9",
    "wood_pallet": "#B98B56",
    "crate_warm": "#C89B62",
    "crate_orange": "#D97736",
    "crate_blue": "#3B6E8C",
    "glass_tint": "#7DD3FC",
    "solar_panel": "#1B2E4B",
    "tire_rubber": "#181C22",
    "joint_groove": "#555E68",
}


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> Tuple[float, float, float, float]:
    h = hex_color.lstrip("#")
    r = srgb_to_linear(int(h[0:2], 16) / 255.0)
    g = srgb_to_linear(int(h[2:4], 16) / 255.0)
    b = srgb_to_linear(int(h[4:6], 16) / 255.0)
    return (r, g, b, alpha)


# ---------------------------------------------------------------------------
# Blender 5.3-safe scene & material utilities
# ---------------------------------------------------------------------------
def reset_scene() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    return scene


def get_or_create_collection(name: str, parent: Optional[bpy.types.Collection] = None) -> bpy.types.Collection:
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    target = parent if parent is not None else bpy.context.scene.collection
    target.children.link(col)
    return col


def link_to_collection(obj: bpy.types.Object, col: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def make_empty(name: str, location=(0.0, 0.0, 0.0), parent=None, col=None) -> bpy.types.Object:
    emp = bpy.data.objects.new(name, None)
    emp.empty_display_type = "PLAIN_AXES"
    emp.empty_display_size = 0.5
    emp.location = location
    if col is not None:
        col.objects.link(emp)
    else:
        bpy.context.scene.collection.objects.link(emp)
    if parent is not None:
        emp.parent = parent
    return emp


def _make_bsdf_material(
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
    coat_roughness: float = 0.15,
    noise_scale: float = 0.0,
    noise_var: float = 0.0,
) -> bpy.types.Material:
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree  # Blender 5.x creates node_tree automatically; avoid deprecated use_nodes
    nodes = nt.nodes
    links = nt.links
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    out = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out is None:
        out = nodes.new("ShaderNodeOutputMaterial")
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    rgba = hex_to_rgba(hex_color, alpha)
    bsdf.inputs["Base Color"].default_value = rgba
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
    if "Coat Roughness" in bsdf.inputs and coat > 0.0:
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if emission_hex is not None and emission_strength > 0.0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = hex_to_rgba(emission_hex, 1.0)
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emission_strength

    # Optional subtle procedural surface variation (for Cycles/EEVEE preview richness)
    if noise_scale > 0.0 and noise_var > 0.0 and transmission == 0.0 and emission_strength == 0.0:
        tex_coord = nodes.new("ShaderNodeTexCoord")
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.65
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = noise_var
        mix.inputs["A"].default_value = rgba
        links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])
        links.new(noise.outputs["Color"], mix.inputs["B"])
        links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

        # Keep roughness gently varied around target value
        map_r = nodes.new("ShaderNodeMapRange")
        map_r.inputs["From Min"].default_value = 0.2
        map_r.inputs["From Max"].default_value = 0.8
        map_r.inputs["To Min"].default_value = max(0.05, roughness - 0.08)
        map_r.inputs["To Max"].default_value = min(0.98, roughness + 0.08)
        links.new(noise.outputs["Fac"], map_r.inputs["Value"])
        links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

    if alpha < 1.0 or transmission > 0.0:
        if hasattr(mat, "blend_method"):
            try:
                mat.blend_method = "BLEND"
            except Exception:
                pass
    return mat


def create_materials() -> Dict[str, bpy.types.Material]:
    return {
        "concrete_light": _make_bsdf_material(
            "mat_concrete_light", PALETTE["concrete_light"], roughness=0.88, specular=0.25, noise_scale=1.8, noise_var=0.14
        ),
        "concrete_dark": _make_bsdf_material(
            "mat_concrete_dark", PALETTE["concrete_dark"], roughness=0.90, specular=0.22, noise_scale=2.2, noise_var=0.15
        ),
        "concrete_curb": _make_bsdf_material(
            "mat_concrete_curb", PALETTE["concrete_curb"], roughness=0.86, specular=0.25
        ),
        "asphalt_pad": _make_bsdf_material(
            "mat_asphalt_pad", PALETTE["asphalt_pad"], roughness=0.82, specular=0.30, noise_scale=4.0, noise_var=0.12
        ),
        "asphalt_dark": _make_bsdf_material(
            "mat_asphalt_dark", PALETTE["asphalt_dark"], roughness=0.85, specular=0.28
        ),
        "joint_groove": _make_bsdf_material(
            "mat_joint_groove", PALETTE["joint_groove"], roughness=0.95, specular=0.1
        ),
        "slate_frame": _make_bsdf_material(
            "mat_slate_frame", PALETTE["slate_frame"], metallic=0.68, roughness=0.42, specular=0.55
        ),
        "slate_panel": _make_bsdf_material(
            "mat_slate_panel", PALETTE["slate_panel"], metallic=0.42, roughness=0.48, specular=0.45
        ),
        "metal_light": _make_bsdf_material(
            "mat_metal_light", PALETTE["metal_light"], metallic=0.35, roughness=0.38, specular=0.5, coat=0.15
        ),
        "metal_silver": _make_bsdf_material(
            "mat_metal_silver", PALETTE["metal_silver"], metallic=0.85, roughness=0.28, specular=0.6
        ),
        "metal_dark": _make_bsdf_material(
            "mat_metal_dark", PALETTE["metal_dark"], metallic=0.72, roughness=0.38, specular=0.55
        ),
        "cyan_paint": _make_bsdf_material(
            "mat_cyan_paint", PALETTE["cyan_accent"], metallic=0.25, roughness=0.28, coat=0.35
        ),
        "cyan_emissive": _make_bsdf_material(
            "mat_cyan_emissive",
            PALETTE["cyan_accent"],
            roughness=0.2,
            emission_hex=PALETTE["cyan_accent"],
            emission_strength=6.5,
        ),
        "cyan_soft_emissive": _make_bsdf_material(
            "mat_cyan_soft_emissive",
            PALETTE["cyan_accent"],
            roughness=0.25,
            emission_hex=PALETTE["cyan_accent"],
            emission_strength=3.2,
        ),
        "amber_safety": _make_bsdf_material(
            "mat_amber_safety", PALETTE["amber_safety"], metallic=0.1, roughness=0.45, coat=0.15
        ),
        "amber_paint_flat": _make_bsdf_material(
            "mat_amber_paint_flat", PALETTE["amber_safety"], metallic=0.0, roughness=0.72, specular=0.25
        ),
        "amber_emissive": _make_bsdf_material(
            "mat_amber_emissive",
            PALETTE["amber_safety"],
            roughness=0.2,
            emission_hex=PALETTE["amber_safety"],
            emission_strength=5.5,
        ),
        "red_emissive": _make_bsdf_material(
            "mat_red_emissive",
            PALETTE["red_beacon"],
            roughness=0.2,
            emission_hex=PALETTE["red_beacon"],
            emission_strength=7.0,
        ),
        "green_emissive": _make_bsdf_material(
            "mat_green_emissive",
            PALETTE["green_status"],
            roughness=0.2,
            emission_hex=PALETTE["green_status"],
            emission_strength=4.5,
        ),
        "lamp_white": _make_bsdf_material(
            "mat_lamp_white",
            "#FFFFFF",
            roughness=0.15,
            emission_hex="#E0F2FE",
            emission_strength=7.5,
        ),
        "white_mark": _make_bsdf_material(
            "mat_white_mark", PALETTE["white_mark"], metallic=0.0, roughness=0.72, specular=0.22
        ),
        "wood_pallet": _make_bsdf_material(
            "mat_wood_pallet", PALETTE["wood_pallet"], roughness=0.84, specular=0.18, noise_scale=8.0, noise_var=0.18
        ),
        "crate_warm": _make_bsdf_material(
            "mat_crate_warm", PALETTE["crate_warm"], roughness=0.78, specular=0.2, noise_scale=6.0, noise_var=0.15
        ),
        "crate_orange": _make_bsdf_material(
            "mat_crate_orange", PALETTE["crate_orange"], roughness=0.58, specular=0.32
        ),
        "crate_blue": _make_bsdf_material(
            "mat_crate_blue", PALETTE["crate_blue"], metallic=0.22, roughness=0.45, specular=0.4
        ),
        "glass_canopy": _make_bsdf_material(
            "mat_glass_canopy",
            PALETTE["glass_tint"],
            roughness=0.08,
            specular=0.85,
            alpha=0.38,
            transmission=0.65,
            coat=0.5,
            coat_roughness=0.05,
        ),
        "glass_window": _make_bsdf_material(
            "mat_glass_window",
            "#5AA6CF",
            metallic=0.15,
            roughness=0.10,
            specular=0.9,
            emission_hex="#3B6E8C",
            emission_strength=0.45,
            coat=0.6,
        ),
        "solar_panel": _make_bsdf_material(
            "mat_solar_panel", PALETTE["solar_panel"], metallic=0.65, roughness=0.18, specular=0.8, coat=0.7
        ),
        "tire_rubber": _make_bsdf_material(
            "mat_tire_rubber", PALETTE["tire_rubber"], roughness=0.92, specular=0.15
        ),
        "windsock_orange": _make_bsdf_material(
            "mat_windsock_orange", "#F97316", roughness=0.65, specular=0.25
        ),
        "windsock_white": _make_bsdf_material(
            "mat_windsock_white", "#F8FAFC", roughness=0.65, specular=0.25
        ),
    }


# ---------------------------------------------------------------------------
# Mesh construction helpers (bmesh-based, crisp normals & UV-ready)
# ---------------------------------------------------------------------------
class MeshBuilder:
    """Builds a clean multi-material mesh from geometry primitives."""

    def __init__(self, name: str, col: bpy.types.Collection, parent: Optional[bpy.types.Object] = None):
        self.name = name
        self.col = col
        self.parent = parent
        self.bm = bmesh.new()
        self.mats: List[bpy.types.Material] = []
        self._mat_index: Dict[str, int] = {}

    def mat_idx(self, mat: bpy.types.Material) -> int:
        if mat.name not in self._mat_index:
            self._mat_index[mat.name] = len(self.mats)
            self.mats.append(mat)
        return self._mat_index[mat.name]

    def _tag_faces(self, faces, mat: bpy.types.Material, smooth: bool = False) -> None:
        idx = self.mat_idx(mat)
        for f in faces:
            f.material_index = idx
            f.smooth = smooth

    def add_box(
        self,
        center: Sequence[float],
        size: Sequence[float],
        mat: bpy.types.Material,
        rot_euler: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        bevel: float = 0.0,
        bevel_segments: int = 1,
    ) -> None:
        sx, sy, sz = size
        xform = (
            Matrix.Translation(Vector(center))
            @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
            @ Matrix.Diagonal((sx, sy, sz, 1.0))
        )
        res = bmesh.ops.create_cube(self.bm, size=1.0, matrix=xform)
        verts = res["verts"]
        faces = list({f for v in verts for f in v.link_faces})
        # Tag original faces FIRST so beveled faces inherit the intended material index
        self._tag_faces(faces, mat, smooth=False)
        if bevel > 0.0:
            edges = list({e for v in verts for e in v.link_edges})
            bev = bmesh.ops.bevel(
                self.bm,
                geom=edges,
                offset=bevel,
                segments=bevel_segments,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
            # Re-collect ALL faces touching the new bevel verts + newly created bevel faces
            idx = self.mat_idx(mat)
            all_faces = set(bev.get("faces", []))
            for v in bev.get("verts", []):
                if v.is_valid:
                    all_faces.update(v.link_faces)
            for f in faces:
                if f.is_valid:
                    all_faces.add(f)
            for f in all_faces:
                if f.is_valid:
                    f.material_index = idx
                    f.smooth = bevel_segments > 1

    def add_box_bounds(
        self,
        x0: float,
        x1: float,
        y0: float,
        y1: float,
        z0: float,
        z1: float,
        mat: bpy.types.Material,
        bevel: float = 0.0,
    ) -> None:
        self.add_box(
            ((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5),
            (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)),
            mat,
            bevel=bevel,
        )

    def add_cylinder(
        self,
        center: Sequence[float],
        radius1: float,
        radius2: float,
        depth: float,
        mat: bpy.types.Material,
        segments: int = 24,
        rot_euler: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        smooth: bool = True,
        bevel_top: float = 0.0,
    ) -> None:
        xform = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
        res = bmesh.ops.create_cone(
            self.bm,
            cap_ends=True,
            cap_tris=False,
            segments=segments,
            radius1=radius1,
            radius2=radius2,
            depth=depth,
            matrix=xform,
        )
        verts = res["verts"]
        faces = list({f for v in verts for f in v.link_faces})
        if bevel_top > 0.0:
            # Find rim edges of the top cap
            top_z = center[2] + depth * 0.5 - 1e-4
            top_edges = [
                e for e in {e for v in verts for e in v.link_edges}
                if e.verts[0].co.z > top_z and e.verts[1].co.z > top_z
            ]
            if top_edges:
                bev = bmesh.ops.bevel(
                    self.bm,
                    geom=top_edges,
                    offset=bevel_top,
                    segments=2,
                    profile=0.5,
                    affect="EDGES",
                    clamp_overlap=True,
                )
                faces = list(set(faces) | set(bev.get("faces", [])))
        idx = self.mat_idx(mat)
        for f in faces:
            if not f.is_valid:
                continue
            f.material_index = idx
            # Keep flat caps flat even when side walls are smooth
            if smooth and abs(f.normal.z) < 0.92 and abs(f.normal.z) < 0.98:
                f.smooth = True
            else:
                f.smooth = smooth and (len(f.verts) == 4)

    def add_ring(
        self,
        center: Sequence[float],
        inner_r: float,
        outer_r: float,
        z0: float,
        z1: float,
        mat: bpy.types.Material,
        segments: int = 48,
        start_angle: float = 0.0,
        end_angle: float = math.tau,
        smooth: bool = True,
    ) -> None:
        """Creates a clean quad-topology flat or cylindrical ring arc centered on XY."""
        cx, cy = center[0], center[1]
        full = abs((end_angle - start_angle) - math.tau) < 1e-4
        steps = segments
        idx = self.mat_idx(mat)

        bot_in, bot_out, top_in, top_out = [], [], [], []
        count = steps if full else steps + 1
        for i in range(count):
            t = i / steps
            ang = start_angle + t * (end_angle - start_angle)
            ca, sa = math.cos(ang), math.sin(ang)
            bot_in.append(self.bm.verts.new((cx + inner_r * ca, cy + inner_r * sa, z0)))
            bot_out.append(self.bm.verts.new((cx + outer_r * ca, cy + outer_r * sa, z0)))
            top_in.append(self.bm.verts.new((cx + inner_r * ca, cy + inner_r * sa, z1)))
            top_out.append(self.bm.verts.new((cx + outer_r * ca, cy + outer_r * sa, z1)))

        def mk_face(vs, sm):
            try:
                f = self.bm.faces.new(vs)
                f.material_index = idx
                f.smooth = sm
            except ValueError:
                pass

        for i in range(steps):
            j = (i + 1) % steps if full else i + 1
            # Top (+Z)
            mk_face((top_in[i], top_out[i], top_out[j], top_in[j]), False)
            # Bottom (-Z)
            mk_face((bot_in[j], bot_out[j], bot_out[i], bot_in[i]), False)
            # Outer wall
            mk_face((bot_out[i], bot_out[j], top_out[j], top_out[i]), smooth)
            # Inner wall
            mk_face((bot_in[j], bot_in[i], top_in[i], top_in[j]), smooth)

        if not full:
            # Start cap & end cap
            mk_face((bot_in[0], bot_out[0], top_out[0], top_in[0]), False)
            mk_face((bot_out[-1], bot_in[-1], top_in[-1], top_out[-1]), False)

    def add_quad_prism(
        self,
        pts_xy: Sequence[Tuple[float, float]],
        z0: float,
        z1: float,
        mat: bpy.types.Material,
    ) -> None:
        """Extrudes a convex 4-point (or n-point) XY loop between z0 and z1."""
        idx = self.mat_idx(mat)
        bot = [self.bm.verts.new((x, y, z0)) for x, y in pts_xy]
        top = [self.bm.verts.new((x, y, z1)) for x, y in pts_xy]
        try:
            ft = self.bm.faces.new(top)
            ft.material_index = idx
            ft.smooth = False
        except ValueError:
            pass
        try:
            fb = self.bm.faces.new(list(reversed(bot)))
            fb.material_index = idx
            fb.smooth = False
        except ValueError:
            pass
        n = len(pts_xy)
        for i in range(n):
            j = (i + 1) % n
            try:
                fs = self.bm.faces.new((bot[i], bot[j], top[j], top[i]))
                fs.material_index = idx
                fs.smooth = False
            except ValueError:
                pass

    def add_tube(
        self,
        p0: Sequence[float],
        p1: Sequence[float],
        radius: float,
        mat: bpy.types.Material,
        segments: int = 12,
    ) -> None:
        v0 = Vector(p0)
        v1 = Vector(p1)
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
        faces = list({f for v in res["verts"] for f in v.link_faces})
        self._tag_faces(faces, mat, smooth=True)

    def add_letter_d(
        self,
        center: Sequence[float],
        height: float,
        stroke: float,
        z0: float,
        z1: float,
        mat: bpy.types.Material,
        arc_segments: int = 24,
    ) -> None:
        """Builds a crisp upright capital 'D' in XY plane (+Y up, stem on -X, bowl on +X)."""
        cx, cy = center[0], center[1]
        half_h = height * 0.5
        outer_r = half_h
        inner_r = max(0.05, outer_r - stroke)
        # Straight section width (left stem edge to arc center)
        straight_len = height * 0.28
        x_stem = cx - straight_len * 0.68
        arc_cx = x_stem + straight_len

        # 1. Left vertical stem
        self.add_box_bounds(x_stem, x_stem + stroke, cy - half_h, cy + half_h, z0, z1, mat)
        # 2. Top horizontal connector bar
        self.add_box_bounds(x_stem + stroke, arc_cx, cy + half_h - stroke, cy + half_h, z0, z1, mat)
        # 3. Bottom horizontal connector bar
        self.add_box_bounds(x_stem + stroke, arc_cx, cy - half_h, cy - half_h + stroke, z0, z1, mat)
        # 4. Right semicircular bowl (exact clean quad ring arc from -90 deg to +90 deg)
        self.add_ring(
            (arc_cx, cy),
            inner_r=inner_r,
            outer_r=outer_r,
            z0=z0,
            z1=z1,
            mat=mat,
            segments=arc_segments,
            start_angle=-math.pi * 0.5,
            end_angle=math.pi * 0.5,
            smooth=False,
        )

    def finalize(self) -> bpy.types.Object:
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        mesh = bpy.data.meshes.new(self.name + "_mesh")
        self.bm.to_mesh(mesh)
        self.bm.free()
        for m in self.mats:
            mesh.materials.append(m)

        # Basic cubic projection UV layer so FBX/GLB exporters & TF3 always have UVs
        if not mesh.uv_layers:
            uv_layer = mesh.uv_layers.new(name="UVMap")
            for poly in mesh.polygons:
                n = poly.normal
                ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
                for li in poly.loop_indices:
                    co = mesh.vertices[mesh.loops[li].vertex_index].co
                    if az >= ax and az >= ay:
                        uv = (co.x * 0.125, co.y * 0.125)
                    elif ax >= ay:
                        uv = (co.y * 0.125, co.z * 0.125)
                    else:
                        uv = (co.x * 0.125, co.z * 0.125)
                    uv_layer.data[li].uv = uv

        obj = bpy.data.objects.new(self.name, mesh)
        self.col.objects.link(obj)
        if self.parent is not None:
            obj.parent = self.parent
        return obj


# ---------------------------------------------------------------------------
# Reusable industrial sub-assemblies
# ---------------------------------------------------------------------------
def add_safety_box(
    mb: MeshBuilder,
    cx: float,
    cy: float,
    w: float,
    d: float,
    z0: float,
    z1: float,
    line_w: float,
    mat_amber: bpy.types.Material,
    mat_dark: Optional[bpy.types.Material] = None,
    corner_ticks: bool = True,
) -> None:
    hw, hd = w * 0.5, d * 0.5
    if not (corner_ticks and mat_dark is not None):
        # 4 perimeter amber frame lines (no corner hazard ticks)
        mb.add_box_bounds(cx - hw, cx + hw, cy - hd, cy - hd + line_w, z0, z1, mat_amber)
        mb.add_box_bounds(cx - hw, cx + hw, cy + hd - line_w, cy + hd, z0, z1, mat_amber)
        mb.add_box_bounds(cx - hw, cx - hw + line_w, cy - hd + line_w, cy + hd - line_w, z0, z1, mat_amber)
        mb.add_box_bounds(cx + hw - line_w, cx + hw, cy - hd + line_w, cy + hd - line_w, z0, z1, mat_amber)
        return

    # Split each perimeter bar cleanly around the dark corner ticks so amber and dark
    # share ZERO overlapping XY area (eliminating sub-millimeter z-fighting).
    seg_len = min(w, d) * 0.08
    half_tick = seg_len * 0.14

    def emit_segmented_span(lo: float, hi: float, center_val: float, half_extent: float):
        ticks: List[Tuple[float, float]] = []
        for s in (-1, 1):
            for k in range(3):
                off = (0.35 + k * 0.9) * seg_len * 0.55
                mid = center_val + s * (half_extent - line_w * 1.2 - off)
                t0 = max(lo, mid - half_tick)
                t1 = min(hi, mid + half_tick)
                if t1 - t0 > 1e-4:
                    ticks.append((t0, t1))
        ticks.sort()
        cursor = lo
        for t0, t1 in ticks:
            if t0 > cursor + 1e-4:
                yield cursor, t0, mat_amber
            yield t0, t1, mat_dark
            cursor = max(cursor, t1)
        if hi > cursor + 1e-4:
            yield cursor, hi, mat_amber

    # South & North horizontal bars (full X width)
    for y0, y1 in ((cy - hd, cy - hd + line_w), (cy + hd - line_w, cy + hd)):
        for x0, x1, mat in emit_segmented_span(cx - hw, cx + hw, cx, hw):
            mb.add_box_bounds(x0, x1, y0, y1, z0, z1, mat)
    # West & East vertical bars (tucked strictly between South & North bars)
    for x0, x1 in ((cx - hw, cx - hw + line_w), (cx + hw - line_w, cx + hw)):
        for y0, y1, mat in emit_segmented_span(cy - hd + line_w, cy + hd - line_w, cy, hd):
            mb.add_box_bounds(x0, x1, y0, y1, z0, z1, mat)


def add_landing_pad(
    mb: MeshBuilder,
    mats: Dict[str, bpy.types.Material],
    cx: float,
    cy: float,
    z_apron: float,
    pad_radius: float,
    pad_height: float,
    safety_box_size: float,
    light_count: int = 12,
    letter_scale: float = 0.78,
) -> None:
    """Shared industrial landing pad: amber exclusion box + raised disc + cyan LED ring + crisp D."""
    z_top = z_apron + pad_height

    # Outer amber exclusion frame flush on apron
    line_w = max(0.22, safety_box_size * 0.025)
    add_safety_box(
        mb,
        cx,
        cy,
        safety_box_size,
        safety_box_size,
        z_apron,
        z_apron + 0.020,
        line_w=line_w,
        mat_amber=mats["amber_paint_flat"],
        mat_dark=mats["asphalt_dark"],
        corner_ticks=True,
    )

    # Outer dark chamfered base skirt
    mb.add_cylinder(
        (cx, cy, z_apron + pad_height * 0.5),
        radius1=pad_radius + 0.22,
        radius2=pad_radius,
        depth=pad_height,
        mat=mats["slate_frame"],
        segments=48,
        smooth=True,
    )
    # Dark asphalt deck inset slightly above skirt
    mb.add_cylinder(
        (cx, cy, z_top - 0.015),
        radius1=pad_radius - 0.14,
        radius2=pad_radius - 0.14,
        depth=0.04,
        mat=mats["asphalt_pad"],
        segments=48,
        smooth=False,
    )
    # Glowing cyan ring band just inside outer rim
    mb.add_ring(
        (cx, cy),
        inner_r=pad_radius - 0.42,
        outer_r=pad_radius - 0.24,
        z0=z_top,
        z1=z_top + 0.028,
        mat=mats["cyan_emissive"],
        segments=48,
    )
    # Inner white dashed/segmented aiming circle
    seg_n = 12
    for i in range(seg_n):
        a0 = i * (math.tau / seg_n) + 0.05
        a1 = (i + 1) * (math.tau / seg_n) - 0.14
        mb.add_ring(
            (cx, cy),
            inner_r=pad_radius * 0.62,
            outer_r=pad_radius * 0.69,
            z0=z_top,
            z1=z_top + 0.024,
            mat=mats["white_mark"],
            segments=6,
            start_angle=a0,
            end_angle=a1,
            smooth=False,
        )

    # Bold high-contrast 'D' marking (upright when viewed from top +Y up)
    d_height = pad_radius * letter_scale * 1.18
    d_stroke = d_height * 0.19
    mb.add_letter_d(
        (cx - pad_radius * 0.02, cy),
        height=d_height,
        stroke=d_stroke,
        z0=z_top,
        z1=z_top + 0.028,
        mat=mats["white_mark"],
        arc_segments=24,
    )
    # Cyan accent underline bar inside pad facing -Y (clear gap below 'D')
    mb.add_box((cx, cy - pad_radius * 0.56, z_top + 0.013), (pad_radius * 0.44, max(0.11, pad_radius * 0.028), 0.026), mats["cyan_paint"])

    # Perimeter recessed LED puck housings evenly spaced around outer skirt rim
    puck_r = pad_radius - 0.08
    for i in range(light_count):
        ang = i * (math.tau / light_count)
        px = cx + puck_r * math.cos(ang)
        py = cy + puck_r * math.sin(ang)
        # Housing
        mb.add_cylinder((px, py, z_top + 0.035), 0.16, 0.13, 0.07, mats["metal_dark"], segments=12, smooth=True)
        # Glowing cap
        mb.add_cylinder((px, py, z_top + 0.072), 0.10, 0.09, 0.025, mats["cyan_emissive"], segments=12, smooth=True)

    # 4 cardinal amber touchdown alignment ticks outside the raised pad
    for sx, sy, rot in ((0, -1, 0), (0, 1, 0), (-1, 0, math.pi * 0.5), (1, 0, math.pi * 0.5)):
        tx = cx + sx * (pad_radius + 0.55)
        ty = cy + sy * (pad_radius + 0.55)
        mb.add_box((tx, ty, z_apron + 0.010), (0.85, 0.22, 0.020), mats["amber_paint_flat"], rot_euler=(0, 0, rot))


def add_light_pole(
    mb: MeshBuilder,
    mats: Dict[str, bpy.types.Material],
    x: float,
    y: float,
    z_base: float,
    height: float,
    yaw: float,
    dual_head: bool = True,
    beacon_mat: Optional[bpy.types.Material] = None,
) -> None:
    """Modern industrial LED floodlight pole with concrete plinth and cantilevered head."""
    # Concrete base plinth
    mb.add_cylinder((x, y, z_base + 0.22), 0.30, 0.25, 0.44, mats["concrete_curb"], segments=8, smooth=False)
    # Amber collar stripe
    mb.add_cylinder((x, y, z_base + 0.50), 0.22, 0.20, 0.14, mats["amber_safety"], segments=8, smooth=False)
    # Tapered dark slate pole shaft
    pole_h = height - 0.56
    mb.add_cylinder((x, y, z_base + 0.56 + pole_h * 0.5), 0.13, 0.08, pole_h, mats["slate_frame"], segments=12, smooth=True)

    # Arm direction rotated by yaw (0 -> arm points +X)
    dx, dy = math.cos(yaw), math.sin(yaw)
    arm_len = 1.25 if dual_head else 0.78
    arm_z = z_base + height - 0.08
    mb.add_box(
        (x + dx * arm_len * 0.45, y + dy * arm_len * 0.45, arm_z),
        (arm_len, 0.11, 0.11),
        mats["slate_frame"],
        rot_euler=(0.0, 0.0, yaw),
    )
    # Luminaire head(s)
    offsets = (-0.28, 0.28) if dual_head else (0.0,)
    px, py = -dy, dx
    for off in offsets:
        hx = x + dx * (arm_len * 0.85) + px * off
        hy = y + dy * (arm_len * 0.85) + py * off
        mb.add_box((hx, hy, arm_z - 0.06), (0.58, 0.36, 0.12), mats["metal_dark"], rot_euler=(0.0, 0.15, yaw), bevel=0.02)
        mb.add_box((hx, hy, arm_z - 0.125), (0.48, 0.28, 0.02), mats["lamp_white"], rot_euler=(0.0, 0.15, yaw))

    if beacon_mat is not None:
        mb.add_cylinder((x, y, z_base + height + 0.08), 0.08, 0.08, 0.12, mats["metal_dark"], segments=12)
        mb.add_cylinder((x, y, z_base + height + 0.20), 0.075, 0.055, 0.14, beacon_mat, segments=12)


def add_bollard(
    mb: MeshBuilder,
    mats: Dict[str, bpy.types.Material],
    x: float,
    y: float,
    z_base: float,
    height: float = 0.88,
) -> None:
    mb.add_cylinder((x, y, z_base + 0.03), 0.13, 0.13, 0.06, mats["metal_dark"], segments=12, smooth=False)
    mb.add_cylinder((x, y, z_base + height * 0.5), 0.085, 0.085, height, mats["slate_frame"], segments=12, smooth=True)
    mb.add_cylinder((x, y, z_base + height - 0.16), 0.100, 0.100, 0.14, mats["amber_safety"], segments=12, smooth=True)
    mb.add_cylinder((x, y, z_base + height + 0.015), 0.100, 0.055, 0.05, mats["metal_dark"], segments=12, smooth=True)


def add_guardrail_run(
    mb: MeshBuilder,
    mats: Dict[str, bpy.types.Material],
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    z_base: float,
    spacing: float = 2.4,
) -> None:
    v0 = Vector((p0[0], p0[1], z_base))
    v1 = Vector((p1[0], p1[1], z_base))
    d = v1 - v0
    length = d.length
    if length < 0.4:
        return
    yaw = math.atan2(d.y, d.x)
    count = max(2, int(round(length / spacing)) + 1)
    for i in range(count):
        t = i / (count - 1)
        px = p0[0] + (p1[0] - p0[0]) * t
        py = p0[1] + (p1[1] - p0[1]) * t
        mb.add_box((px, py, z_base + 0.46), (0.12, 0.12, 0.92), mats["slate_frame"])
        mb.add_box((px, py, z_base + 0.04), (0.24, 0.24, 0.08), mats["metal_dark"])
    mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
    mb.add_box((mid[0], mid[1], z_base + 0.78), (length + 0.08, 0.08, 0.14), mats["amber_safety"], rot_euler=(0, 0, yaw))
    mb.add_box((mid[0], mid[1], z_base + 0.42), (length + 0.08, 0.07, 0.11), mats["slate_panel"], rot_euler=(0, 0, yaw))


def add_pallet_and_crate(
    mb: MeshBuilder,
    mats: Dict[str, bpy.types.Material],
    cx: float,
    cy: float,
    z_base: float,
    crate_w: float = 1.05,
    crate_d: float = 0.85,
    crate_h: float = 0.78,
    crate_mat_key: str = "crate_warm",
    yaw: float = 0.0,
    with_pallet: bool = True,
    stack_count: int = 1,
) -> None:
    ca, sa = math.cos(yaw), math.sin(yaw)

    def local(lx, ly, lz):
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca, lz)

    z = z_base
    if with_pallet:
        pw, pd = crate_w + 0.12, crate_d + 0.12
        # 3 runner blocks
        for ly in (-pd * 0.38, 0.0, pd * 0.38):
            mb.add_box(local(0.0, ly, z + 0.055), (pw, 0.10, 0.11), mats["wood_pallet"], rot_euler=(0, 0, yaw))
        # Top deck slats
        for lx in (-pw * 0.38, -pw * 0.13, pw * 0.13, pw * 0.38):
            mb.add_box(local(lx, 0.0, z + 0.125), (pw * 0.21, pd, 0.03), mats["wood_pallet"], rot_euler=(0, 0, yaw))
        z += 0.14

    cmat = mats[crate_mat_key]
    for k in range(stack_count):
        ch = crate_h if k == 0 else crate_h * 0.82
        cw = crate_w if k == 0 else crate_w * 0.90
        cd = crate_d if k == 0 else crate_d * 0.90
        mb.add_box(local(0.0, 0.0, z + ch * 0.5), (cw, cd, ch), cmat, rot_euler=(0, 0, yaw), bevel=0.025)
        # Strapping bands (clearly proud of crate faces across all Z/XY scales)
        for ly in (-cd * 0.28, cd * 0.28):
            mb.add_box(local(0.0, ly, z + ch * 0.5), (cw + 0.04, 0.04, ch + 0.03), mats["metal_dark"], rot_euler=(0, 0, yaw))
        # Shipping label accent
        mb.add_box(local(cw * 0.5 + 0.012, cd * 0.18, z + ch * 0.65), (0.024, 0.18, 0.14), mats["white_mark"], rot_euler=(0, 0, yaw))
        z += ch


def add_charging_pedestal(
    mb: MeshBuilder,
    mats: Dict[str, bpy.types.Material],
    cx: float,
    cy: float,
    z_base: float,
    yaw: float = 0.0,
    with_tool_chest: bool = False,
) -> None:
    """Compact battery quick-swap / charging & maintenance diagnostics pedestal."""
    ca, sa = math.cos(yaw), math.sin(yaw)

    def local(lx, ly, lz):
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca, lz)

    # Raised concrete mounting plinth
    mb.add_box(local(0.0, 0.0, z_base + 0.06), (1.35 if with_tool_chest else 1.05, 0.92, 0.12), mats["concrete_curb"], rot_euler=(0, 0, yaw), bevel=0.02)
    z = z_base + 0.12

    # Main vertical charging cabinet
    mb.add_box(local(-0.18 if with_tool_chest else 0.0, 0.0, z + 0.92), (0.68, 0.56, 1.84), mats["slate_frame"], rot_euler=(0, 0, yaw), bevel=0.03)
    # Top rain hood
    mb.add_box(local(-0.18 if with_tool_chest else 0.0, -0.05, z + 1.88), (0.82, 0.72, 0.10), mats["metal_dark"], rot_euler=(0.06, 0, yaw), bevel=0.02)
    # Front cyan status screen & charge bars
    x_cab = -0.18 if with_tool_chest else 0.0
    mb.add_box(local(x_cab, -0.29, z + 1.38), (0.48, 0.03, 0.36), mats["metal_dark"], rot_euler=(0, 0, yaw))
    mb.add_box(local(x_cab, -0.315, z + 1.38), (0.40, 0.03, 0.28), mats["cyan_soft_emissive"], rot_euler=(0, 0, yaw))
    # 3 vertical charge indicators
    for i, mkey in enumerate(("green_emissive", "cyan_emissive", "amber_emissive")):
        mb.add_box(local(x_cab - 0.12 + i * 0.12, -0.295, z + 1.02), (0.06, 0.02, 0.18), mats[mkey], rot_euler=(0, 0, yaw))
    # Amber maintenance safety stripe on cabinet base
    mb.add_box(local(x_cab, -0.29, z + 0.28), (0.62, 0.025, 0.16), mats["amber_safety"], rot_euler=(0, 0, yaw))
    # Coiled power cable reel on side
    mb.add_cylinder(local(x_cab + 0.38, 0.0, z + 0.72), 0.19, 0.19, 0.10, mats["amber_safety"], segments=16, rot_euler=(0, math.pi * 0.5, yaw), smooth=True)
    mb.add_cylinder(local(x_cab + 0.38, 0.0, z + 0.72), 0.13, 0.13, 0.12, mats["metal_dark"], segments=16, rot_euler=(0, math.pi * 0.5, yaw), smooth=True)

    # Status mast LED on top
    mb.add_cylinder(local(x_cab, 0.0, z + 2.15), 0.04, 0.04, 0.44, mats["metal_silver"], segments=10)
    mb.add_cylinder(local(x_cab, 0.0, z + 2.40), 0.075, 0.06, 0.13, mats["cyan_emissive"], segments=12)

    if with_tool_chest:
        # Adjacent rolling maintenance tool chest
        tx = 0.44
        mb.add_box(local(tx, 0.0, z + 0.48), (0.48, 0.42, 0.84), mats["slate_panel"], rot_euler=(0, 0, yaw), bevel=0.02)
        # 4 drawers with amber handles
        for d in range(4):
            dz = z + 0.19 + d * 0.19
            mb.add_box(local(tx, -0.215, dz), (0.40, 0.02, 0.13), mats["metal_dark"], rot_euler=(0, 0, yaw))
            mb.add_box(local(tx, -0.240, dz + 0.03), (0.26, 0.025, 0.025), mats["amber_safety"], rot_euler=(0, 0, yaw))
        # Castors
        for lx in (tx - 0.16, tx + 0.16):
            for ly in (-0.14, 0.14):
                mb.add_cylinder(local(lx, ly, z + 0.04), 0.04, 0.04, 0.04, mats["tire_rubber"], segments=10, rot_euler=(0, math.pi * 0.5, yaw))


def add_forklift(
    mb: MeshBuilder,
    mats: Dict[str, bpy.types.Material],
    cx: float,
    cy: float,
    z_base: float,
    yaw: float = 0.0,
) -> None:
    """Compact electric industrial forklift silhouette carrying a pallet crate."""
    ca, sa = math.cos(yaw), math.sin(yaw)

    def local(lx, ly, lz):
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca, lz)

    # 4 rubber wheels resting accurately on z_base
    for lx, r in ((-0.78, 0.24), (0.58, 0.30)):
        for ly in (-0.50, 0.50):
            mb.add_cylinder(local(lx, ly, z_base + r), r, r, 0.20, mats["tire_rubber"], segments=16, rot_euler=(math.pi * 0.5, 0, yaw), smooth=True)
            mb.add_cylinder(local(lx, ly, z_base + r), r * 0.52, r * 0.52, 0.22, mats["metal_silver"], segments=12, rot_euler=(math.pi * 0.5, 0, yaw), smooth=True)

    # Main amber chassis & dark counterweight rear
    mb.add_box(local(-0.18, 0.0, z_base + 0.56), (1.72, 1.04, 0.58), mats["amber_safety"], rot_euler=(0, 0, yaw), bevel=0.04)
    mb.add_box(local(-0.88, 0.0, z_base + 0.68), (0.52, 1.08, 0.72), mats["slate_frame"], rot_euler=(0, 0, yaw), bevel=0.05)
    # Operator seat
    mb.add_box(local(-0.26, 0.0, z_base + 0.96), (0.38, 0.42, 0.14), mats["metal_dark"], rot_euler=(0, 0, yaw))
    mb.add_box(local(-0.42, 0.0, z_base + 1.18), (0.10, 0.40, 0.38), mats["metal_dark"], rot_euler=(0, 0, yaw))
    # Overhead safety cage (4 pillars + roof bars)
    for lx, ly in ((-0.62, -0.44), (-0.62, 0.44), (0.34, -0.44), (0.34, 0.44)):
        mb.add_box(local(lx, ly, z_base + 1.48), (0.07, 0.07, 1.24), mats["metal_dark"], rot_euler=(0, 0, yaw))
    mb.add_box(local(-0.14, 0.0, z_base + 2.10), (1.12, 0.96, 0.07), mats["slate_frame"], rot_euler=(0, 0, yaw))
    # Amber rooftop beacon
    mb.add_cylinder(local(-0.56, 0.0, z_base + 2.22), 0.075, 0.055, 0.16, mats["amber_emissive"], segments=12)

    # Vertical twin mast
    for ly in (-0.34, 0.34):
        mb.add_box(local(0.78, ly, z_base + 1.38), (0.12, 0.10, 2.38), mats["metal_dark"], rot_euler=(0, 0, yaw))
    mb.add_box(local(0.78, 0.0, z_base + 2.48), (0.11, 0.78, 0.10), mats["metal_dark"], rot_euler=(0, 0, yaw))
    # Backrest & forks
    mb.add_box(local(0.88, 0.0, z_base + 0.56), (0.06, 0.88, 0.68), mats["slate_frame"], rot_euler=(0, 0, yaw))
    for ly in (-0.26, 0.26):
        mb.add_box(local(1.42, ly, z_base + 0.16), (1.06, 0.12, 0.05), mats["metal_silver"], rot_euler=(0, 0, yaw))

    # Carried crate on the forks
    p_pos = local(1.45, 0.0, z_base + 0.19)
    add_pallet_and_crate(mb, mats, p_pos[0], p_pos[1], p_pos[2], 0.92, 0.84, 0.66, "crate_warm", yaw=yaw, with_pallet=True)


# ---------------------------------------------------------------------------
# ASSET 1: drone_hub (38m x 32m, -Y road side)
# ---------------------------------------------------------------------------
def build_drone_hub(mats: Dict[str, bpy.types.Material]) -> Tuple[bpy.types.Object, Dict]:
    col = get_or_create_collection("drone_hub")
    root = make_empty("drone_hub_root", col=col)
    z_apron = 0.08

    # 1. Concrete apron, expansion joints, road curb & guardrails
    # Frame concrete slab strictly inside curbs & shoulder asphalt so ZERO outer vertical faces overlap.
    apron = MeshBuilder("hub_apron", col, root)
    curb_w = 0.35
    apron.add_box_bounds(-19.0 + curb_w, 19.0 - curb_w, -13.9, 16.0 - curb_w, 0.0, z_apron, mats["concrete_light"])
    # Dark outer curb border (non-overlapping corners, Z=0.0 bottom flush)
    apron.add_box_bounds(-19.0 + curb_w, 19.0 - curb_w, 16.0 - curb_w, 16.0, 0.0, z_apron + 0.07, mats["concrete_curb"])
    apron.add_box_bounds(-19.0, -19.0 + curb_w, -16.0, 16.0, 0.0, z_apron + 0.07, mats["concrete_curb"])
    apron.add_box_bounds(19.0 - curb_w, 19.0, -16.0, 16.0, 0.0, z_apron + 0.07, mats["concrete_curb"])
    # Subtle expansion joint strips across concrete deck (inset 1cm inside slab edges to avoid curb end-cap overlap)
    for jx in range(-15, 19, 4):
        apron.add_box_bounds(float(jx) - 0.02, float(jx) + 0.02, -13.9 + 0.01, 16.0 - curb_w - 0.01, z_apron - 0.002, z_apron + 0.010, mats["joint_groove"])
    for jy in range(-12, 16, 4):
        apron.add_box_bounds(-19.0 + curb_w + 0.01, 19.0 - curb_w - 0.01, float(jy) - 0.02, float(jy) + 0.02, z_apron - 0.002, z_apron + 0.010, mats["joint_groove"])

    # Roadway shoulder asphalt strip along -Y edge (full height from Z=0.0 to avoid vertical seam overlap)
    apron.add_box_bounds(-19.0 + curb_w, 19.0 - curb_w, -16.0, -13.9, 0.0, z_apron + 0.015, mats["asphalt_pad"])
    # White roadside edge stripe & dashed driveway entry markings (clearly raised above asphalt)
    apron.add_box_bounds(-18.2, 18.2, -14.08, -13.92, z_apron + 0.010, z_apron + 0.028, mats["white_mark"])
    for sx in range(-6, 8, 2):
        apron.add_box((float(sx), -14.95, z_apron + 0.019), (0.95, 0.24, 0.018), mats["amber_paint_flat"])

    # Apron guardrails around perimeter gaps
    add_guardrail_run(apron, mats, (-18.4, 15.2), (-1.0, 15.2), z_apron + 0.06)
    add_guardrail_run(apron, mats, (-18.4, 15.2), (-18.4, -13.4), z_apron + 0.06)
    add_guardrail_run(apron, mats, (-18.4, -13.4), (-11.0, -13.4), z_apron + 0.06)
    add_guardrail_run(apron, mats, (18.4, 15.2), (18.4, -13.4), z_apron + 0.06)
    add_guardrail_run(apron, mats, (11.5, -13.4), (18.4, -13.4), z_apron + 0.06)

    # Taxiway guiding line from landing pad (-3.5, +1.0) into hangar doors (+1.6, +1.0) with splits to both bays
    # (non-overlapping T-junctions, cleanly raised above apron)
    apron.add_box_bounds(-3.3, -0.3, 0.88, 1.12, z_apron, z_apron + 0.020, mats["amber_paint_flat"])
    apron.add_box_bounds(-0.3, 0.1, 0.88, 8.72, z_apron, z_apron + 0.020, mats["amber_paint_flat"])
    apron.add_box_bounds(0.1, 1.9, 2.88, 3.12, z_apron, z_apron + 0.020, mats["amber_paint_flat"])
    apron.add_box_bounds(0.1, 1.9, 8.48, 8.72, z_apron, z_apron + 0.020, mats["amber_paint_flat"])
    for cy_led in (1.0, 3.0, 5.8, 8.6):
        apron.add_box((-0.6, cy_led, z_apron + 0.022), (0.28, 0.28, 0.032), mats["cyan_emissive"])
    apron.finalize()

    # 2. Primary Landing Pad (West half, centered at (-9.0, +1.0))
    pad = MeshBuilder("hub_landing_pad", col, root)
    add_landing_pad(
        pad,
        mats,
        cx=-9.0,
        cy=1.0,
        z_apron=z_apron,
        pad_radius=5.2,
        pad_height=0.14,
        safety_box_size=13.8,
        light_count=12,
        letter_scale=0.80,
    )
    pad.finalize()

    # 3. Steel-Frame Hangar / Maintenance Bay (X:[1.8..17.2], Y:[-1.8..13.6], height 7.4m)
    hangar = MeshBuilder("hub_hangar", col, root)
    hx0, hx1, hy0, hy1 = 1.8, 17.2, -1.8, 13.6
    hw, hd = hx1 - hx0, hy1 - hy0
    hcx, hcy = (hx0 + hx1) * 0.5, (hy0 + hy1) * 0.5
    hz_wall = z_apron + 6.8

    # Foundation plinth
    hangar.add_box_bounds(hx0 - 0.12, hx1 + 0.12, hy0 - 0.12, hy1 + 0.12, z_apron, z_apron + 0.28, mats["concrete_curb"])
    # Main hangar shell volume
    hangar.add_box_bounds(hx0, hx1, hy0, hy1, z_apron + 0.28, hz_wall, mats["slate_panel"])
    # Lower architectural light-gray cladding wainscot skirt
    hangar.add_box_bounds(hx0 - 0.06, hx1 + 0.06, hy0 - 0.06, hy1 + 0.06, z_apron + 0.28, z_apron + 1.45, mats["metal_light"])
    # Corrugated vertical ribs on +X, +Y, -Y walls
    for ry in [hy0 + 0.8 + i * 1.4 for i in range(11)]:
        hangar.add_box((hx1 + 0.06, ry, z_apron + 4.1), (0.09, 0.16, 5.2), mats["slate_frame"])
    for rx in [hx0 + 1.0 + i * 1.5 for i in range(10)]:
        hangar.add_box((rx, hy1 + 0.06, z_apron + 4.1), (0.16, 0.09, 5.2), mats["slate_frame"])
        hangar.add_box((rx, hy0 - 0.06, z_apron + 4.1), (0.16, 0.09, 5.2), mats["slate_frame"])
    # Corner structural steel H-columns
    for cx_p in (hx0, hx1):
        for cy_p in (hy0, hy1):
            hangar.add_box((cx_p, cy_p, z_apron + 3.45), (0.48, 0.48, 6.9), mats["slate_frame"], bevel=0.03)

    # Double Roller Shutter Doors on -X wall (facing landing pad!)
    for dy_c in (3.0, 8.6):
        dw, dh = 4.6, 4.15
        # Perimeter frame jambs + lintel (back embedded 2cm into shell, front proud of slats)
        hangar.add_box((hx0 - 0.11, dy_c - dw * 0.5 - 0.12, z_apron + dh * 0.5 + 0.06), (0.26, 0.24, dh + 0.14), mats["metal_dark"])
        hangar.add_box((hx0 - 0.11, dy_c + dw * 0.5 + 0.12, z_apron + dh * 0.5 + 0.06), (0.26, 0.24, dh + 0.14), mats["metal_dark"])
        hangar.add_box((hx0 - 0.11, dy_c, z_apron + dh + 0.14), (0.26, dw + 0.48, 0.22), mats["metal_dark"])
        # Dark recessed backplane behind slats (starts cleanly above 0.28m plinth to avoid coplanar overlap)
        hangar.add_box((hx0 - 0.10, dy_c, z_apron + 0.5 * (0.28 + dh + 0.075)), (0.04, dw + 0.04, dh + 0.075 - 0.28), mats["asphalt_dark"])
        # Horizontal slatted roller door segments (2cm proud of backplane)
        slat_n = 11
        slat_h = dh / slat_n
        for s in range(slat_n):
            sz = z_apron + 0.10 + s * slat_h + slat_h * 0.5
            mat_s = mats["metal_light"] if s % 2 == 0 else mats["metal_silver"]
            hangar.add_box((hx0 - 0.165, dy_c, sz), (0.05, dw, slat_h * 0.80), mat_s)
        # Bottom amber safety bumper bar
        hangar.add_box((hx0 - 0.21, dy_c, z_apron + 0.22), (0.10, dw + 0.10, 0.24), mats["amber_safety"])
        # Door header cyan LED strip & bay hood (back embedded into shell, clear of bollards)
        hangar.add_box((hx0 - 0.155, dy_c, z_apron + dh + 0.36), (0.35, dw + 0.56, 0.16), mats["slate_frame"])
        hangar.add_box((hx0 - 0.345, dy_c, z_apron + dh + 0.36), (0.03, dw * 0.72, 0.07), mats["cyan_emissive"])
        # Side bollards protecting jambs
        add_bollard(hangar, mats, hx0 - 0.55, dy_c - dw * 0.54, z_apron, height=0.95)
        add_bollard(hangar, mats, hx0 - 0.55, dy_c + dw * 0.54, z_apron, height=0.95)

    # Secondary Cargo Bay Roller Door on -Y wall (linking to covered staging canopy)
    hangar.add_box((12.4 - 2.02, hy0 - 0.11, z_apron + 1.82), (0.22, 0.26, 3.65), mats["metal_dark"])
    hangar.add_box((12.4 + 2.02, hy0 - 0.11, z_apron + 1.82), (0.22, 0.26, 3.65), mats["metal_dark"])
    hangar.add_box((12.4, hy0 - 0.11, z_apron + 3.66), (4.26, 0.26, 0.20), mats["metal_dark"])
    # Backplane 2cm proud of wainscot (y=hy0-0.06) and starting cleanly above 0.28m plinth
    hangar.add_box((12.4, hy0 - 0.10, z_apron + 1.93), (3.88, 0.04, 3.30), mats["asphalt_dark"])
    for s in range(9):
        sz = z_apron + 0.12 + s * 0.38 + 0.19
        hangar.add_box((12.4, hy0 - 0.165, sz), (3.82, 0.05, 0.30), mats["metal_light"] if s % 2 == 0 else mats["metal_silver"])
    hangar.add_box((12.4, hy0 - 0.21, z_apron + 0.22), (3.90, 0.10, 0.22), mats["amber_safety"])
    hangar.add_box((12.4, hy0 - 0.18, z_apron + 3.83), (4.30, 0.28, 0.12), mats["cyan_emissive"])

    # Personnel glazed entry door near SW corner of hangar (4-bar hollow frame with recessed glass)
    pdx = 4.4
    hangar.add_box((pdx - 0.64, hy0 - 0.11, z_apron + 1.25), (0.16, 0.22, 2.45), mats["metal_dark"])
    hangar.add_box((pdx + 0.64, hy0 - 0.11, z_apron + 1.25), (0.16, 0.22, 2.45), mats["metal_dark"])
    hangar.add_box((pdx, hy0 - 0.11, z_apron + 2.40), (1.12, 0.22, 0.16), mats["metal_dark"])
    hangar.add_box((pdx, hy0 - 0.11, z_apron + 0.12), (1.12, 0.22, 0.20), mats["metal_dark"])
    # Glass cleanly recessed 3cm behind outer frame face (hy0-0.22) and well proud of wainscot (hy0-0.06)
    hangar.add_box((pdx, hy0 - 0.175, z_apron + 1.27), (1.12, 0.03, 2.10), mats["glass_window"])
    hangar.add_box((4.4, hy0 - 0.55, z_apron + 2.68), (2.2, 0.96, 0.12), mats["slate_frame"], bevel=0.02)
    hangar.add_box((4.4, hy0 - 1.00, z_apron + 2.63), (2.0, 0.04, 0.04), mats["cyan_emissive"])

    # Clerestory ribbon windows along +Y and +X walls (glass 2.5cm proud of backing frame)
    hangar.add_box((hcx, hy1 + 0.08, z_apron + 5.15), (12.6, 0.12, 1.15), mats["metal_dark"])
    hangar.add_box((hcx, hy1 + 0.14, z_apron + 5.15), (12.2, 0.05, 0.92), mats["glass_window"])
    for mx in [hcx - 4.0, hcx - 2.0, hcx, hcx + 2.0, hcx + 4.0]:
        hangar.add_box((mx, hy1 + 0.16, z_apron + 5.15), (0.12, 0.08, 1.05), mats["slate_frame"])
    hangar.add_box((hx1 + 0.08, hcy, z_apron + 5.15), (0.12, 12.6, 1.15), mats["metal_dark"])
    hangar.add_box((hx1 + 0.14, hcy, z_apron + 5.15), (0.05, 12.2, 0.92), mats["glass_window"])

    # Cantilevered Architectural Brand Fascia + Cyan LED Accent Strips around Roofline
    hz_roof = hz_wall + 0.35
    hangar.add_box_bounds(hx0 - 0.45, hx1 + 0.45, hy0 - 0.45, hy1 + 0.45, hz_wall - 0.15, hz_roof + 0.28, mats["slate_frame"], bevel=0.04)
    # Continuous glowing cyan brand strip on -X (pad side) and -Y (road side) + accents on +X/+Y
    hangar.add_box_bounds(hx0 - 0.49, hx0 - 0.43, hy0 - 0.35, hy1 + 0.35, hz_wall + 0.14, hz_wall + 0.34, mats["cyan_emissive"])
    hangar.add_box_bounds(hx0 - 0.35, hx1 + 0.35, hy0 - 0.49, hy0 - 0.43, hz_wall + 0.14, hz_wall + 0.34, mats["cyan_emissive"])
    hangar.add_box_bounds(hx1 + 0.43, hx1 + 0.49, hy0 - 0.35, hy1 + 0.35, hz_wall + 0.14, hz_wall + 0.34, mats["cyan_soft_emissive"])
    hangar.add_box_bounds(hx0 - 0.35, hx1 + 0.35, hy1 + 0.43, hy1 + 0.49, hz_wall + 0.14, hz_wall + 0.34, mats["cyan_soft_emissive"])

    # Raised Drone-Wing Brand Fascia Sign above -X parapet facing pad & hero camera
    hangar.add_box_bounds(hx0 - 0.56, hx0 - 0.08, 3.0, 8.6, hz_roof + 0.28, hz_roof + 1.38, mats["slate_frame"], bevel=0.04)
    hangar.add_box_bounds(hx0 - 0.60, hx0 - 0.54, 3.18, 8.42, hz_roof + 1.18, hz_roof + 1.30, mats["cyan_emissive"])
    # Geometric white emblem (stylized D + wing chevrons) on fascia (cleanly embedded & proud)
    hangar.add_box_bounds(hx0 - 0.60, hx0 - 0.54, 5.1, 6.5, hz_roof + 0.445, hz_roof + 0.995, mats["cyan_paint"])
    hangar.add_box_bounds(hx0 - 0.625, hx0 - 0.58, 5.41, 6.19, hz_roof + 0.61, hz_roof + 0.83, mats["white_mark"])
    hangar.add_box((hx0 - 0.585, 4.1, hz_roof + 0.72), (0.07, 1.1, 0.14), mats["white_mark"], rot_euler=(0.25, 0, 0))
    hangar.add_box((hx0 - 0.585, 7.5, hz_roof + 0.72), (0.07, 1.1, 0.14), mats["white_mark"], rot_euler=(-0.25, 0, 0))

    # Flat Standing-Seam Roof Deck + Parapet Lip
    hangar.add_box_bounds(hx0 + 0.15, hx1 - 0.15, hy0 + 0.15, hy1 - 0.15, hz_wall, hz_roof + 0.05, mats["asphalt_dark"])
    # 3 Rooftop Skylight Glazing Bays
    for sx in (5.6, 9.5, 13.4):
        hangar.add_box((sx, 9.6, hz_roof + 0.28), (2.2, 4.6, 0.36), mats["slate_frame"], bevel=0.03)
        hangar.add_box((sx, 9.6, hz_roof + 0.48), (1.92, 4.25, 0.12), mats["glass_canopy"])
        for my in (8.2, 9.6, 11.0):
            hangar.add_box((sx, my, hz_roof + 0.51), (1.96, 0.08, 0.14), mats["metal_dark"])
    # 2 Rooftop HVAC Units with fan rings & ductwork
    for ux in (6.4, 11.8):
        hangar.add_box((ux, 2.2, hz_roof + 0.62), (2.8, 2.2, 1.15), mats["metal_silver"], bevel=0.04)
        hangar.add_box((ux, 2.2, hz_roof + 1.24), (2.9, 2.3, 0.12), mats["slate_frame"])
        for fy in (1.65, 2.75):
            hangar.add_cylinder((ux + 0.35, fy, hz_roof + 1.32), 0.42, 0.42, 0.10, mats["metal_dark"], segments=16)
            hangar.add_cylinder((ux + 0.35, fy, hz_roof + 1.35), 0.30, 0.30, 0.08, mats["slate_frame"], segments=16)
        hangar.add_box((ux - 1.1, 2.2, hz_roof + 0.52), (0.65, 1.2, 0.72), mats["metal_dark"])
    # Solar PV Array along South Roof Edge
    for px in (4.8, 8.0, 11.2, 14.4):
        hangar.add_box((px, 5.4, hz_roof + 0.48), (2.6, 1.65, 0.08), mats["solar_panel"], rot_euler=(0.30, 0, 0), bevel=0.015)
        hangar.add_box((px - 0.9, 5.4, hz_roof + 0.25), (0.08, 0.08, 0.42), mats["metal_silver"])
        hangar.add_box((px + 0.9, 5.4, hz_roof + 0.25), (0.08, 0.08, 0.42), mats["metal_silver"])
    hangar.finalize()

    # 4. Covered Cargo Sorting & Staging Area (X:[1.8..16.8], Y:[-12.6..-2.2])
    cargo = MeshBuilder("hub_cargo_staging", col, root)
    cx0, cx1, cy0, cy1 = 1.8, 16.6, -12.6, -2.0
    cz_canopy = z_apron + 4.35
    # Hatched amber floor staging box
    add_safety_box(cargo, 7.6, -7.2, 8.4, 7.8, z_apron, z_apron + 0.020, line_w=0.18, mat_amber=mats["amber_paint_flat"], mat_dark=mats["asphalt_dark"], corner_ticks=False)
    # Steel canopy columns along south/outer perimeter
    for col_x in (2.4, 7.2, 12.0, 16.2):
        cargo.add_box((col_x, cy0 + 0.4, z_apron + 2.18), (0.28, 0.28, 4.35), mats["slate_frame"], bevel=0.02)
        cargo.add_box((col_x, cy0 + 0.4, z_apron + 0.16), (0.48, 0.48, 0.32), mats["concrete_curb"])
        cargo.add_box((col_x, cy0 + 0.4, z_apron + 0.65), (0.31, 0.31, 0.28), mats["amber_safety"])
        # Knee brace
        cargo.add_tube((col_x, cy0 + 0.4, z_apron + 3.25), (col_x, cy0 + 1.45, cz_canopy - 0.1), 0.075, mats["slate_frame"], segments=8)
    for col_x in (2.4, 16.2):
        cargo.add_box((col_x, cy1 - 0.3, z_apron + 2.18), (0.26, 0.26, 4.35), mats["slate_frame"])
    # Canopy roof deck + dark slate fascia + cyan under-edge strip
    cargo.add_box_bounds(cx0 - 0.2, cx1 + 0.2, cy0 - 0.2, cy1 + 0.1, cz_canopy, cz_canopy + 0.28, mats["slate_frame"], bevel=0.03)
    cargo.add_box_bounds(cx0, cx1, cy0, cy1, cz_canopy + 0.26, cz_canopy + 0.34, mats["metal_light"])
    cargo.add_box_bounds(cx0 - 0.23, cx1 + 0.23, cy0 - 0.23, cy0 - 0.17, cz_canopy + 0.08, cz_canopy + 0.20, mats["cyan_emissive"])
    cargo.add_box_bounds(cx0 - 0.23, cx0 - 0.17, cy0 - 0.20, cy1, cz_canopy + 0.08, cz_canopy + 0.20, mats["cyan_emissive"])
    # Underside clearance warning strip
    cargo.add_box_bounds(cx0 + 0.6, cx1 - 0.6, cy0 - 0.21, cy0 - 0.18, cz_canopy - 0.02, cz_canopy + 0.07, mats["amber_safety"])

    # Heavy Industrial Pallet Racking along east side of canopy (X:[13.4..15.6], Y:[-11.0..-3.2])
    rx0, rx1 = 13.7, 15.6
    ry_posts = (-10.8, -8.2, -5.6, -3.0)
    for ry in ry_posts:
        for rx in (rx0, rx1):
            cargo.add_box((rx, ry, z_apron + 1.85), (0.12, 0.12, 3.7), mats["crate_orange"])
        # Horizontal tie bars
        for tz in (1.25, 2.50):
            cargo.add_box(((rx0 + rx1) * 0.5, ry, z_apron + tz), (rx1 - rx0, 0.08, 0.08), mats["crate_orange"])
    for tz in (1.25, 2.50):
        for rx in (rx0, rx1):
            cargo.add_box((rx, -6.9, z_apron + tz), (0.09, 7.9, 0.13), mats["amber_safety"])
    # Crates neatly stored on rack shelves + ground pallets
    crate_cycle = ["crate_warm", "crate_blue", "crate_warm", "crate_orange", "crate_blue", "crate_warm"]
    ci = 0
    for bay_y in (-9.5, -6.9, -4.3):
        add_pallet_and_crate(cargo, mats, 14.65, bay_y, z_apron, 1.35, 1.15, 0.82, crate_cycle[ci % len(crate_cycle)], yaw=0.0, stack_count=1)
        ci += 1
        add_pallet_and_crate(cargo, mats, 14.65, bay_y, z_apron + 1.32, 1.28, 1.10, 0.78, crate_cycle[ci % len(crate_cycle)], yaw=0.0, stack_count=1)
        ci += 1
        add_pallet_and_crate(cargo, mats, 14.65, bay_y, z_apron + 2.57, 1.22, 1.05, 0.72, crate_cycle[ci % len(crate_cycle)], yaw=0.0, stack_count=1)
        ci += 1

    # Ground staging cargo stacks (near SW of canopy, clearly visible in hero view!)
    add_pallet_and_crate(cargo, mats, 4.6, -9.2, z_apron, 1.22, 1.05, 0.86, "crate_warm", yaw=0.05, stack_count=2)
    add_pallet_and_crate(cargo, mats, 6.2, -9.4, z_apron, 1.15, 0.96, 0.78, "crate_blue", yaw=-0.04, stack_count=1)
    add_pallet_and_crate(cargo, mats, 4.8, -6.8, z_apron, 1.18, 1.02, 0.82, "crate_orange", yaw=0.02, stack_count=1)
    add_pallet_and_crate(cargo, mats, 6.4, -6.5, z_apron, 1.10, 0.95, 0.74, "crate_warm", yaw=0.0, stack_count=2)

    # Compact Electric Forklift parked beside staging pallets facing +X
    add_forklift(cargo, mats, 9.5, -7.8, z_apron, yaw=math.radians(15))
    # Exterior battery diagnostic station tucked near hangar SW corner
    add_charging_pedestal(cargo, mats, 0.95, -5.8, z_apron, yaw=math.radians(-90), with_tool_chest=True)
    cargo.finalize()

    # 5. Perimeter Lighting Poles, Communications Mast & Windsock Tower
    infra = MeshBuilder("hub_infrastructure", col, root)
    add_light_pole(infra, mats, -17.4, -12.2, z_apron, height=8.2, yaw=math.radians(45), dual_head=True)
    add_light_pole(infra, mats, -17.4, 13.8, z_apron, height=8.2, yaw=math.radians(-45), dual_head=True)
    add_light_pole(infra, mats, 17.8, 14.8, z_apron, height=8.2, yaw=math.radians(-135), dual_head=True)
    add_light_pole(infra, mats, 17.8, -12.2, z_apron, height=7.2, yaw=math.radians(135), dual_head=True)

    # Communications Mast + Weather Windsock in NW corner (-16.0, +11.6)
    mx, my = -16.2, 11.4
    infra.add_box((mx, my, z_apron + 0.25), (1.35, 1.35, 0.50), mats["concrete_curb"], bevel=0.03)
    # Tapered 4-leg lattice tower
    leg_b, leg_t, tw_h = 0.45, 0.14, 9.8
    for sx in (-1, 1):
        for sy in (-1, 1):
            infra.add_tube((mx + sx * leg_b, my + sy * leg_b, z_apron + 0.5), (mx + sx * leg_t, my + sy * leg_t, z_apron + tw_h), 0.05, mats["slate_frame"], segments=8)
    for tier in range(5):
        t0 = tier / 5.0
        t1 = (tier + 1) / 5.0
        zt0 = z_apron + 0.5 + t0 * (tw_h - 0.5)
        zt1 = z_apron + 0.5 + t1 * (tw_h - 0.5)
        w0 = leg_b + (leg_t - leg_b) * t0
        w1 = leg_b + (leg_t - leg_b) * t1
        infra.add_box((mx, my, zt1), (w1 * 2.1, w1 * 2.1, 0.06), mats["slate_frame"])
        # Cross bracing on front/back faces
        infra.add_tube((mx - w0, my - w0, zt0), (mx + w1, my - w1, zt1), 0.025, mats["metal_silver"], segments=6)
        infra.add_tube((mx + w0, my + w0, zt0), (mx - w1, my + w1, zt1), 0.025, mats["metal_silver"], segments=6)
    # Top antenna spire + red aviation beacon
    infra.add_cylinder((mx, my, z_apron + tw_h + 0.9), 0.04, 0.02, 1.8, mats["metal_silver"], segments=10)
    infra.add_cylinder((mx, my, z_apron + tw_h + 1.85), 0.11, 0.09, 0.22, mats["red_emissive"], segments=12)
    # Microwave dish pointing +X/+Y
    infra.add_cylinder((mx + 0.34, my - 0.10, z_apron + 7.2), 0.42, 0.08, 0.16, mats["white_mark"], segments=16, rot_euler=(0, math.pi * 0.46, 0.3))
    # Articulated striped Windsock pointing +X/+Y
    ws_z = z_apron + 5.8
    infra.add_tube((mx, my, ws_z), (mx + 1.35, my + 0.25, ws_z), 0.03, mats["metal_silver"], segments=8)
    for k in range(5):
        r0 = 0.28 - k * 0.036
        r1 = 0.28 - (k + 1) * 0.036
        s_mat = mats["windsock_orange"] if k % 2 == 0 else mats["windsock_white"]
        infra.add_cylinder(
            (mx + 1.55 + k * 0.40, my + 0.29 + k * 0.075, ws_z - k * 0.035),
            r0,
            r1,
            0.40,
            s_mat,
            segments=14,
            rot_euler=(0, math.pi * 0.54, math.radians(10)),
            smooth=True,
        )

    # Roadside entry security bollards & small control kiosk
    for bx in (-10.4, -8.2, 8.2, 10.6):
        add_bollard(infra, mats, bx, -13.35, z_apron + 0.015, height=0.88)
    infra.add_box((-10.8, -12.1, z_apron + 0.72), (0.62, 0.52, 1.42), mats["slate_frame"], bevel=0.03)
    infra.add_box((-10.8, -12.37, z_apron + 1.05), (0.42, 0.03, 0.28), mats["cyan_soft_emissive"])
    infra.add_box((-10.8, -12.37, z_apron + 0.32), (0.56, 0.025, 0.16), mats["amber_safety"])
    infra.finalize()

    meta = collect_asset_stats(root)
    return root, meta


# ---------------------------------------------------------------------------
# ASSET 2: drone_dropoff (12m x 12m, -Y road side)
# ---------------------------------------------------------------------------
def build_drone_dropoff(mats: Dict[str, bpy.types.Material]) -> Tuple[bpy.types.Object, Dict]:
    col = get_or_create_collection("drone_dropoff")
    root = make_empty("drone_dropoff_root", col=col)
    z_apron = 0.06

    # 1. Exact 12m x 12m concrete slab (X:[-6..6], Y:[-6..6], bottom flush Z=0.0)
    # Concrete slab sits strictly inside curbs & shoulder asphalt (zero outer coplanar overlap).
    apron = MeshBuilder("dropoff_apron", col, root)
    curb_w = 0.28
    apron.add_box_bounds(-6.0 + curb_w, 6.0 - curb_w, -5.05, 6.0 - curb_w, 0.0, z_apron, mats["concrete_light"])
    # Dark curb trim on back & side edges (non-overlapping corners)
    apron.add_box_bounds(-6.0 + curb_w, 6.0 - curb_w, 6.0 - curb_w, 6.0, 0.0, z_apron + 0.06, mats["concrete_curb"])
    apron.add_box_bounds(-6.0, -6.0 + curb_w, -6.0, 6.0, 0.0, z_apron + 0.06, mats["concrete_curb"])
    apron.add_box_bounds(6.0 - curb_w, 6.0, -6.0, 6.0, 0.0, z_apron + 0.06, mats["concrete_curb"])
    # Joint seams (inset 1cm inside slab edges to avoid curb/shoulder end-cap overlap)
    for j in (-3.0, 0.0, 3.0):
        apron.add_box_bounds(j - 0.015, j + 0.015, -5.05 + 0.01, 6.0 - curb_w - 0.01, z_apron - 0.002, z_apron + 0.012, mats["joint_groove"])
        apron.add_box_bounds(-6.0 + curb_w + 0.01, 6.0 - curb_w - 0.01, j - 0.015, j + 0.015, z_apron - 0.002, z_apron + 0.012, mats["joint_groove"])
    # Roadside asphalt apron band & amber stop line at -Y
    apron.add_box_bounds(-6.0 + curb_w, 6.0 - curb_w, -6.0, -5.05, 0.0, z_apron + 0.012, mats["asphalt_pad"])
    apron.add_box_bounds(-5.4, 5.4, -5.20, -5.06, z_apron + 0.008, z_apron + 0.026, mats["amber_paint_flat"])
    apron.finalize()

    # 2. Compact Circular Smart Landing Pad (centered slightly north at (0.0, +1.05))
    pad = MeshBuilder("dropoff_landing_pad", col, root)
    add_landing_pad(
        pad,
        mats,
        cx=0.0,
        cy=1.05,
        z_apron=z_apron,
        pad_radius=3.15,
        pad_height=0.10,
        safety_box_size=7.65,
        light_count=8,
        letter_scale=0.80,
    )
    pad.finalize()

    # 3. Roadside Automated Smart Parcel Locker + Translucent Canopy + 2 Buffer Crates
    locker = MeshBuilder("dropoff_parcel_locker", col, root)
    lx0, lx1 = -4.35, -0.35
    ly_center = -4.30
    # Concrete base plinth
    locker.add_box_bounds(lx0 - 0.12, lx1 + 0.12, ly_center - 0.50, ly_center + 0.50, z_apron, z_apron + 0.12, mats["concrete_curb"])
    z_l = z_apron + 0.12
    # Main dark slate locker bank
    locker.add_box_bounds(lx0, lx1, ly_center - 0.38, ly_center + 0.38, z_l, z_l + 1.92, mats["slate_frame"], bevel=0.03)
    # Locker compartment door panels facing -Y (street side!)
    cols_x = [-3.95, -3.28, -2.62, -1.35, -0.78]
    for cx_d in cols_x:
        for rz, rh in ((0.42, 0.56), (1.02, 0.52), (1.56, 0.44)):
            locker.add_box((cx_d, ly_center - 0.39, z_l + rz), (0.50, 0.03, rh), mats["metal_light"], bevel=0.01)
            locker.add_box((cx_d + 0.18, ly_center - 0.420, z_l + rz), (0.04, 0.03, 0.10), mats["metal_dark"])
    # Central smart touchscreen kiosk facing -Y
    kx = -1.98
    locker.add_box((kx, ly_center - 0.40, z_l + 1.18), (0.56, 0.04, 0.68), mats["metal_dark"])
    locker.add_box((kx, ly_center - 0.435, z_l + 1.24), (0.44, 0.03, 0.36), mats["cyan_emissive"])
    locker.add_box((kx, ly_center - 0.435, z_l + 0.96), (0.36, 0.03, 0.08), mats["green_emissive"])
    # Side amber identification band & glowing top header
    locker.add_box_bounds(lx0 - 0.02, lx1 + 0.02, ly_center - 0.41, ly_center + 0.41, z_l + 1.84, z_l + 1.98, mats["slate_frame"])
    locker.add_box_bounds(lx0 + 0.08, lx1 - 0.08, ly_center - 0.44, ly_center - 0.38, z_l + 1.88, z_l + 1.95, mats["cyan_emissive"])

    # Cantilevered Translucent Polycarbonate Rain Canopy over the street side of the locker
    for sx in (lx0 + 0.15, lx1 - 0.15):
        locker.add_box((sx, ly_center - 0.45, z_l + 2.08), (0.09, 0.95, 0.10), mats["slate_frame"])
        locker.add_tube((sx, ly_center - 0.38, z_l + 1.78), (sx, ly_center - 0.92, z_l + 2.12), 0.035, mats["slate_frame"], segments=8)
    locker.add_box((0.5 * (lx0 + lx1), ly_center - 0.56, z_l + 2.16), (4.35, 1.48, 0.06), mats["glass_canopy"], rot_euler=(-0.08, 0, 0))
    locker.add_box((0.5 * (lx0 + lx1), ly_center - 1.28, z_l + 2.11), (4.38, 0.08, 0.09), mats["slate_frame"])
    locker.add_box((0.5 * (lx0 + lx1), ly_center - 1.29, z_l + 2.07), (4.10, 0.03, 0.03), mats["cyan_soft_emissive"])

    # Two neatly staged parcel buffer crates beside locker (+X/-Y roadside corner)
    add_pallet_and_crate(locker, mats, 2.75, -4.15, z_apron, 0.96, 0.84, 0.72, "crate_warm", yaw=0.04, with_pallet=True)
    add_pallet_and_crate(locker, mats, 4.15, -4.12, z_apron, 0.94, 0.82, 0.66, "crate_blue", yaw=-0.03, with_pallet=True)
    locker.finalize()

    # 4. Maintenance Diagnostic Toolbox & Battery Quick-Swap Station (+X edge, facing -X inward toward pad)
    maint = MeshBuilder("dropoff_maintenance_kiosk", col, root)
    add_charging_pedestal(maint, mats, 4.90, 0.25, z_apron, yaw=math.radians(-90), with_tool_chest=True)
    maint.finalize()

    # 5. Corner Status Warning Light Poles & Roadside Bollards
    infra = MeshBuilder("dropoff_infrastructure", col, root)
    add_light_pole(infra, mats, -5.20, 5.20, z_apron, height=4.4, yaw=math.radians(-45), dual_head=False, beacon_mat=mats["amber_emissive"])
    add_light_pole(infra, mats, 5.20, 5.20, z_apron, height=4.4, yaw=math.radians(-135), dual_head=False, beacon_mat=mats["cyan_emissive"])
    for bx in (-5.15, -4.65, 0.25, 1.95, 5.15):
        add_bollard(infra, mats, bx, -4.95, z_apron + 0.008, height=0.80)
    infra.finalize()

    meta = collect_asset_stats(root)
    return root, meta


# ---------------------------------------------------------------------------
# ASSET 3: drone_pad_module (16m x 16m expandable landing pad)
# ---------------------------------------------------------------------------
def build_drone_pad_module(mats: Dict[str, bpy.types.Material]) -> Tuple[bpy.types.Object, Dict]:
    col = get_or_create_collection("drone_pad_module")
    root = make_empty("drone_pad_module_root", col=col)
    z_apron = 0.08

    # 1. Exact 16m x 16m concrete modular slab (bottom flush Z=0.0)
    # Concrete slab sits strictly inside curbs; curbs are split around connector brackets
    # so ZERO outer vertical faces overlap while keeping exact [-8, +8] footprint.
    apron = MeshBuilder("pad_mod_apron", col, root)
    curb_w = 0.24
    apron.add_box_bounds(-8.0 + curb_w, 8.0 - curb_w, -8.0 + curb_w, 8.0 - curb_w, 0.0, z_apron, mats["concrete_light"])
    # South & North curb segments (between bracket slots at x=-4.0 and x=+4.0)
    for y0, y1 in ((-8.0, -8.0 + curb_w), (8.0 - curb_w, 8.0)):
        for x0, x1 in ((-8.0 + curb_w, -4.42), (-3.58, 3.58), (4.42, 8.0 - curb_w)):
            apron.add_box_bounds(x0, x1, y0, y1, 0.0, z_apron + 0.05, mats["concrete_curb"])
    # West & East curb segments (between bracket slots at y=-4.0 and y=+4.0)
    for x0, x1 in ((-8.0, -8.0 + curb_w), (8.0 - curb_w, 8.0)):
        for y0, y1 in ((-8.0, -4.42), (-3.58, 3.58), (4.42, 8.0)):
            apron.add_box_bounds(x0, x1, y0, y1, 0.0, z_apron + 0.05, mats["concrete_curb"])
    # Joint seams (inset 1cm inside slab edges to avoid curb end-cap overlap)
    for j in (-4.0, 0.0, 4.0):
        apron.add_box_bounds(j - 0.0175, j + 0.0175, -8.0 + curb_w + 0.01, 8.0 - curb_w - 0.01, z_apron - 0.002, z_apron + 0.013, mats["joint_groove"])
        apron.add_box_bounds(-8.0 + curb_w + 0.01, 8.0 - curb_w - 0.01, j - 0.0175, j + 0.0175, z_apron - 0.002, z_apron + 0.013, mats["joint_groove"])
    # Steel alignment connector brackets cleanly seated in curb gaps within [-8, +8] and bottom Z=0.0
    for pos in (-4.0, 4.0):
        apron.add_box_bounds(pos - 0.42, pos + 0.42, -8.0, -7.74, 0.0, z_apron + 0.065, mats["slate_frame"])
        apron.add_box_bounds(pos - 0.42, pos + 0.42, 7.74, 8.0, 0.0, z_apron + 0.065, mats["slate_frame"])
        apron.add_box_bounds(-8.0, -7.74, pos - 0.42, pos + 0.42, 0.0, z_apron + 0.065, mats["slate_frame"])
        apron.add_box_bounds(7.74, 8.0, pos - 0.42, pos + 0.42, 0.0, z_apron + 0.065, mats["slate_frame"])
    # Dashed taxiway stub along -Y indicating hub connection side
    for ty in (-7.4, -6.5):
        apron.add_box((0.0, ty, z_apron + 0.010), (0.22, 0.52, 0.020), mats["amber_paint_flat"])
    apron.add_box((0.0, -5.85, z_apron + 0.015), (0.26, 0.26, 0.030), mats["cyan_emissive"])
    apron.finalize()

    # 2. Central Circular Landing Pad (exact unified style with drone_hub)
    pad = MeshBuilder("pad_mod_circle", col, root)
    add_landing_pad(
        pad,
        mats,
        cx=0.0,
        cy=0.35,
        z_apron=z_apron,
        pad_radius=4.85,
        pad_height=0.14,
        safety_box_size=12.4,
        light_count=12,
        letter_scale=0.80,
    )
    pad.finalize()

    # 3. Compact Charging / Maintenance Junction Pedestal (SE corner, angled inward toward pad & hero cam)
    ped = MeshBuilder("pad_mod_service_pedestal", col, root)
    add_charging_pedestal(ped, mats, 6.25, -6.25, z_apron, yaw=math.radians(-42), with_tool_chest=False)
    ped.finalize()

    # 4. Corner Modular Light Poles & Bollards
    infra = MeshBuilder("pad_mod_infrastructure", col, root)
    add_light_pole(infra, mats, -6.85, 6.85, z_apron, height=6.4, yaw=math.radians(-45), dual_head=True, beacon_mat=mats["cyan_emissive"])
    add_light_pole(infra, mats, 6.85, 6.85, z_apron, height=6.4, yaw=math.radians(-135), dual_head=True, beacon_mat=mats["cyan_emissive"])
    for bx, by in ((-6.85, -6.85), (4.65, -6.85), (6.95, -4.65), (-6.85, -4.65)):
        add_bollard(infra, mats, bx, by, z_apron + 0.008, height=0.85)
    infra.finalize()

    meta = collect_asset_stats(root)
    return root, meta


# ---------------------------------------------------------------------------
# Stats, Export & Studio Daylight Rendering
# ---------------------------------------------------------------------------
def collect_asset_stats(root: bpy.types.Object) -> Dict:
    meshes = [o for o in root.children_recursive if o.type == "MESH"]
    total_verts = 0
    total_tris = 0
    min_pt = Vector((1e9, 1e9, 1e9))
    max_pt = Vector((-1e9, -1e9, -1e9))
    nodes = [root.name]
    bpy.context.view_layer.update()

    for obj in meshes:
        nodes.append(obj.name)
        total_verts += len(obj.data.vertices)
        total_tris += sum(max(0, len(p.vertices) - 2) for p in obj.data.polygons)
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            min_pt.x = min(min_pt.x, wc.x)
            min_pt.y = min(min_pt.y, wc.y)
            min_pt.z = min(min_pt.z, wc.z)
            max_pt.x = max(max_pt.x, wc.x)
            max_pt.y = max(max_pt.y, wc.y)
            max_pt.z = max(max_pt.z, wc.z)

    return {
        "root": root.name,
        "nodes": nodes,
        "mesh_count": len(meshes),
        "vertices": total_verts,
        "triangles": total_tris,
        "bbox_min": [round(min_pt.x, 3), round(min_pt.y, 3), round(min_pt.z, 3)],
        "bbox_max": [round(max_pt.x, 3), round(max_pt.y, 3), round(max_pt.z, 3)],
        "size_xyz": [
            round(max_pt.x - min_pt.x, 3),
            round(max_pt.y - min_pt.y, 3),
            round(max_pt.z - min_pt.z, 3),
        ],
    }


def export_asset_files(base_name: str) -> None:
    blend_path = os.path.join(EXPORT_DIR, f"{base_name}.blend")
    fbx_path = os.path.join(EXPORT_DIR, f"{base_name}.fbx")
    glb_path = os.path.join(EXPORT_DIR, f"{base_name}.glb")

    bpy.ops.wm.save_as_mainfile(filepath=blend_path)

    # Export clean FBX (meshes & empty root hierarchy only, zero cameras/lights)
    bpy.ops.export_scene.fbx(
        filepath=fbx_path,
        use_selection=False,
        object_types={"EMPTY", "MESH"},
        axis_forward="-Z",
        axis_up="Y",
        apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_ALL",
        bake_space_transform=False,
        use_mesh_modifiers=True,
        mesh_smooth_type="FACE",
        path_mode="COPY",
        embed_textures=True,
    )

    # Export glTF Binary (.glb)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in bpy.context.scene.objects:
        if obj.type in {"EMPTY", "MESH"} and not obj.name.startswith("_render_"):
            obj.select_set(True)
    bpy.ops.export_scene.gltf(
        filepath=glb_path,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_materials="EXPORT",
    )
    bpy.ops.object.select_all(action="DESELECT")


def setup_studio_lighting(scene: bpy.types.Scene, radius: float) -> List[bpy.types.Object]:
    """Bright crisp industrial late-afternoon daylight + soft sky world + subtle ground shadow catcher."""
    created: List[bpy.types.Object] = []

    scene.render.engine = "BLENDER_EEVEE"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.look = "None"
        except Exception:
            pass
    scene.view_settings.exposure = 0.0

    # Clean sky-blue horizon world shader
    world = bpy.data.worlds.new("_render_world")
    scene.world = world
    nt = world.node_tree
    nodes = nt.nodes
    links = nt.links
    bg = next((n for n in nodes if n.type == "BACKGROUND"), None)
    out = next((n for n in nodes if n.type == "OUTPUT_WORLD"), None)
    if bg and out:
        tex_coord = nodes.new("ShaderNodeTexCoord")
        sep = nodes.new("ShaderNodeSeparateXYZ")
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = hex_to_rgba("#CBD5E1", 1.0)
        ramp.color_ramp.elements[1].position = 0.45
        ramp.color_ramp.elements[1].color = hex_to_rgba("#6488B0", 1.0)
        links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
        links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.95

    # Matte neutral surrounding ground plane slightly below Z=0 (eliminates Z-fighting)
    bpy.ops.mesh.primitive_plane_add(size=radius * 18.0, location=(0.0, 0.0, -0.015))
    ground = bpy.context.active_object
    ground.name = "_render_ground"
    gmat = _make_bsdf_material("_render_ground_mat", "#4B5563", roughness=0.95, specular=0.12)
    ground.data.materials.append(gmat)
    created.append(ground)

    # Warm crisp Sun Key Light from SW-upper (highlights -X hangar doors, -Y road facade & D pad)
    sun_data = bpy.data.lights.new("_render_sun_key", type="SUN")
    sun_data.energy = 3.4
    sun_data.color = (1.0, 0.95, 0.88)
    sun_data.angle = math.radians(2.2)
    sun = bpy.data.objects.new("_render_sun_key", sun_data)
    sun.rotation_euler = Euler((math.radians(52), math.radians(8), math.radians(-38)), "XYZ")
    scene.collection.objects.link(sun)
    created.append(sun)

    # Cool Sky Fill Area Light from NE
    fill_data = bpy.data.lights.new("_render_area_fill", type="AREA")
    fill_data.energy = radius * radius * 28.0
    fill_data.color = (0.76, 0.88, 1.0)
    fill_data.size = radius * 1.4
    fill = bpy.data.objects.new("_render_area_fill", fill_data)
    fill.location = (radius * 1.3, radius * 1.1, radius * 0.95)
    direction = Vector((0.0, 0.0, 2.0)) - fill.location
    fill.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(fill)
    created.append(fill)

    # Subtle cyan-tinted Rim Light from NW behind hangar/pad
    rim_data = bpy.data.lights.new("_render_area_rim", type="AREA")
    rim_data.energy = radius * radius * 16.0
    rim_data.color = (0.72, 0.90, 1.0)
    rim_data.size = radius * 1.1
    rim = bpy.data.objects.new("_render_area_rim", rim_data)
    rim.location = (-radius * 1.2, radius * 1.2, radius * 0.65)
    direction = Vector((0.0, 0.0, 2.5)) - rim.location
    rim.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(rim)
    created.append(rim)

    return created


def render_camera(
    scene: bpy.types.Scene,
    filepath: str,
    location: Sequence[float],
    target: Sequence[float],
    res_x: int = 1280,
    res_y: int = 800,
    ortho: bool = False,
    ortho_scale: float = 40.0,
    lens: float = 36.0,
    up_axis_north: bool = False,
) -> None:
    cam_data = bpy.data.cameras.new("_render_cam")
    if ortho:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho_scale
    else:
        cam_data.type = "PERSP"
        cam_data.lens = lens
    cam_data.clip_end = 500.0
    cam = bpy.data.objects.new("_render_cam", cam_data)
    cam.location = Vector(location)
    direction = Vector(target) - cam.location
    if up_axis_north:
        cam.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    else:
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam

    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = filepath
    bpy.ops.render.render(write_still=True)

    bpy.data.objects.remove(cam, do_unlink=True)
    bpy.data.cameras.remove(cam_data, do_unlink=True)


def run_asset_pipeline(
    base_name: str,
    builder_fn,
    studio_radius: float,
    hero_cam: Tuple[Sequence[float], Sequence[float], float],
    top_cam: Optional[Tuple[float, float, float]] = None,
) -> Dict:
    scene = reset_scene()
    mats = create_materials()
    _root, stats = builder_fn(mats)

    # Export clean geometry BEFORE adding lighting/backdrop helpers
    export_asset_files(base_name)

    # Set up studio daylight rig & render previews
    setup_studio_lighting(scene, studio_radius)
    loc, tgt, lens = hero_cam
    render_camera(scene, os.path.join(EXPORT_DIR, f"{base_name}_hero.png"), loc, tgt, 1280, 800, ortho=False, lens=lens)

    if top_cam is not None:
        cx, cy, ortho_scale = top_cam
        render_camera(
            scene,
            os.path.join(EXPORT_DIR, f"{base_name}_top.png"),
            (cx, cy, studio_radius * 2.4),
            (cx, cy, 0.0),
            1024,
            1024,
            ortho=True,
            ortho_scale=ortho_scale,
            up_axis_north=True,
        )

    return stats


def render_overview() -> None:
    """Renders all three station assets side-by-side at true 1:1 scale for visual consistency check."""
    scene = reset_scene()
    mats = create_materials()

    hub_root, _ = build_drone_hub(mats)
    hub_root.location = (-13.0, 0.0, 0.0)

    pad_root, _ = build_drone_pad_module(mats)
    pad_root.location = (18.5, 4.0, 0.0)

    drop_root, _ = build_drone_dropoff(mats)
    drop_root.location = (16.5, -13.0, 0.0)

    setup_studio_lighting(scene, radius=42.0)
    render_camera(
        scene,
        os.path.join(EXPORT_DIR, "stations_overview.png"),
        location=(-10.0, -60.0, 35.0),
        target=(1.5, 0.5, 2.0),
        res_x=1440,
        res_y=810,
        ortho=False,
        lens=31.0,
    )


def main() -> None:
    summary = {}
    summary["drone_hub"] = run_asset_pipeline(
        "drone_hub",
        build_drone_hub,
        studio_radius=30.0,
        hero_cam=((-19.0, -37.5, 21.5), (0.5, 0.5, 2.4), 35.0),
        top_cam=(0.0, 0.0, 44.0),
    )
    summary["drone_dropoff"] = run_asset_pipeline(
        "drone_dropoff",
        build_drone_dropoff,
        studio_radius=12.0,
        hero_cam=((-11.6, -15.2, 8.2), (0.2, -0.1, 1.0), 37.0),
        top_cam=(0.0, 0.0, 14.8),
    )
    summary["drone_pad_module"] = run_asset_pipeline(
        "drone_pad_module",
        build_drone_pad_module,
        studio_radius=14.0,
        hero_cam=((-13.4, -17.4, 10.2), (0.3, -0.2, 0.8), 36.0),
        top_cam=None,
    )
    render_overview()

    print("\n=== STATION_EXPORT_SUMMARY_START ===")
    print(json.dumps(summary, indent=2))
    print("=== STATION_EXPORT_SUMMARY_END ===\n")


if __name__ == "__main__":
    main()
