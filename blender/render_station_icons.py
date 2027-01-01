"""Render TF3-style isometric station icons (240x150 RGBA TGA) and previews (720x405 RGB TGA)
from the existing Blender source files without modifying any .blend file.

Usage:
    blender --background --python blender/render_station_icons.py
"""
from __future__ import annotations

import math
import pathlib
import struct
import bpy
from mathutils import Vector

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
EXPORTS_DIR = REPO_ROOT / "blender" / "exports"
OUT_DIR = REPO_ROOT / "drone_logistics_1" / "content" / "stations" / "drone"
SCRATCH_DIR = pathlib.Path(
    r"C:\Users\Pei Li\.gemini\antigravity\brain\f7c2c2a4-7b37-46c1-991d-46cee28f8678\scratch\rendered_icons"
)

# Match TF3 vanilla air station specs (base/content/stations/air.zip):
# - icon: 240x150, 32-bit uncompressed RGBA TGA (desc=0x08), transparent background
# - preview: 720x405, 24-bit uncompressed RGB TGA (desc=0x00), opaque daylight ground
ICON_W, ICON_H = 240, 150
ICON_SS = 4  # 4x supersample (960x600) for crisp Lanczos/area downsample with premul alpha
PREV_W, PREV_H = 720, 405

TARGETS = [
    {
        "name": "drone_hub",
        "blend": EXPORTS_DIR / "drone_hub.blend",
        "icon_out": OUT_DIR / "drone_hub.tga",
        "prev_out": OUT_DIR / "drone_hub_preview@2x.tga",
        # Azimuth (deg around Z, 0=+X, -90=-Y, -135=front-left) and elevation (deg)
        "icon_az": -132.0,
        "icon_el": 33.0,
        "icon_pad": 1.05,
        "icon_offset": (0.0, 0.0, 0.0),
        "prev_az": -130.0,
        "prev_el": 29.0,
        "prev_lens": 44.0,
        "prev_pad": 1.03,
        "sun_az": -155.0,
        "sun_el": 48.0,
    },
    {
        "name": "drone_dropoff",
        "blend": EXPORTS_DIR / "drone_dropoff.blend",
        "icon_out": OUT_DIR / "drone_dropoff.tga",
        "prev_out": OUT_DIR / "drone_dropoff_preview@2x.tga",
        "icon_az": -48.0,
        "icon_el": 34.0,
        "icon_pad": 1.04,
        "icon_offset": (0.0, 0.0, 0.0),
        "prev_az": -48.0,
        "prev_el": 29.0,
        "prev_lens": 44.0,
        "prev_pad": 1.05,
        "sun_az": -115.0,
        "sun_el": 46.0,
    },
    {
        "name": "drone_pad_module",
        "blend": EXPORTS_DIR / "drone_pad_module.blend",
        "icon_out": OUT_DIR / "drone_pad_module.tga",
        "prev_out": OUT_DIR / "drone_pad_module_preview@2x.tga",
        "icon_az": -138.0,
        "icon_el": 34.0,
        "icon_pad": 1.04,
        "icon_offset": (0.0, 0.0, 0.0),
        "prev_az": -138.0,
        "prev_el": 30.0,
        "prev_lens": 44.0,
        "prev_pad": 1.05,
        "sun_az": -155.0,
        "sun_el": 46.0,
    },
]


def dir_from_az_el(az_deg: float, el_deg: float) -> Vector:
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    return Vector((
        math.cos(el) * math.cos(az),
        math.cos(el) * math.sin(az),
        math.sin(el),
    )).normalized()


def mesh_bounds_world(objs):
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    corners = []
    for o in objs:
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            corners.append(w)
            mins.x = min(mins.x, w.x)
            mins.y = min(mins.y, w.y)
            mins.z = min(mins.z, w.z)
            maxs.x = max(maxs.x, w.x)
            maxs.y = max(maxs.y, w.y)
            maxs.z = max(maxs.z, w.z)
    # Exact vertex bounds for tight framing (ignoring inflated bound boxes)
    return mins, maxs, corners


def mesh_vertex_extremes(objs):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in objs:
        ev = o.evaluated_get(depsgraph)
        me = ev.to_mesh()
        mw = ev.matrix_world
        for v in me.vertices:
            pts.append(mw @ v.co)
        ev.to_mesh_clear()
    return pts


def clear_lights_and_cameras():
    for o in list(bpy.data.objects):
        if o.type in ("LIGHT", "CAMERA"):
            bpy.data.objects.remove(o, do_unlink=True)


def setup_world(transparent: bool):
    scene = bpy.context.scene
    world = bpy.data.worlds.get("IconWorld") or bpy.data.worlds.new("IconWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    if transparent:
        bg.inputs["Color"].default_value = (0.76, 0.84, 0.94, 1.0)
        bg.inputs["Strength"].default_value = 0.92
    else:
        bg.inputs["Color"].default_value = (0.68, 0.78, 0.89, 1.0)
        bg.inputs["Strength"].default_value = 0.82
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def add_lighting(sun_az: float, sun_el: float):
    # Warm daylight key sun matching TF3's crisp outdoor station renders
    sun_data = bpy.data.lights.new("IconSun", type="SUN")
    sun_data.energy = 3.8
    sun_data.color = (1.0, 0.95, 0.87)
    sun_data.angle = math.radians(2.2)
    sun_obj = bpy.data.objects.new("IconSun", sun_data)
    bpy.context.collection.objects.link(sun_obj)
    sun_dir = dir_from_az_el(sun_az, sun_el)
    sun_obj.location = sun_dir * 40.0
    sun_obj.rotation_euler = (-sun_dir).to_track_quat("-Z", "Y").to_euler()

    # Soft cool fill sun from opposite side (prevents black crevices)
    fill_data = bpy.data.lights.new("IconFill", type="SUN")
    fill_data.energy = 0.68
    fill_data.color = (0.78, 0.87, 1.0)
    fill_data.angle = math.radians(25.0)
    if hasattr(fill_data, "use_shadow"):
        fill_data.use_shadow = False
    fill_obj = bpy.data.objects.new("IconFill", fill_data)
    bpy.context.collection.objects.link(fill_obj)
    fill_dir = dir_from_az_el(sun_az + 145.0, 38.0)
    fill_obj.location = fill_dir * 40.0
    fill_obj.rotation_euler = (-fill_dir).to_track_quat("-Z", "Y").to_euler()


def setup_render_common(w: int, h: int, transparent: bool, samples: int = 64):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = transparent
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if transparent else "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    if hasattr(scene, "eevee"):
        eevee = scene.eevee
        if hasattr(eevee, "taa_render_samples"):
            eevee.taa_render_samples = samples
        if hasattr(eevee, "use_raytracing"):
            eevee.use_raytracing = True
    # Bright, natural color management matching TF3 vanilla UI icons
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.18
    scene.view_settings.gamma = 1.0


def add_ortho_camera(pts, center_offset, az_deg: float, el_deg: float, aspect: float, pad: float):
    cam_data = bpy.data.cameras.new("IconCam")
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 500.0
    cam_obj = bpy.data.objects.new("IconCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj

    view_dir = dir_from_az_el(az_deg, el_deg)
    rot_q = (-view_dir).to_track_quat("-Z", "Y")
    right = rot_q @ Vector((1, 0, 0))
    up = rot_q @ Vector((0, 1, 0))

    # Project all vertices onto camera right/up axes to center & fit precisely
    us = [p.dot(right) for p in pts]
    vs = [p.dot(up) for p in pts]
    ds = [p.dot(view_dir) for p in pts]

    u_min, u_max = min(us), max(us)
    v_min, v_max = min(vs), max(vs)
    u_mid = 0.5 * (u_min + u_max) + center_offset[0]
    v_mid = 0.5 * (v_min + v_max) + center_offset[1]
    d_mid = 0.5 * (min(ds) + max(ds)) + center_offset[2]

    width_needed = (u_max - u_min) * pad
    height_needed = (v_max - v_min) * pad
    cam_data.ortho_scale = max(width_needed, height_needed * aspect)

    target = right * u_mid + up * v_mid + view_dir * d_mid
    cam_obj.location = target + view_dir * 120.0
    cam_obj.rotation_euler = rot_q.to_euler()
    return cam_obj


def add_persp_camera(pts, az_deg: float, el_deg: float, lens: float, aspect: float, pad: float):
    cam_data = bpy.data.cameras.new("PrevCam")
    cam_data.type = "PERSP"
    cam_data.lens = lens
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 500.0
    cam_obj = bpy.data.objects.new("PrevCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj

    view_dir = dir_from_az_el(az_deg, el_deg)
    rot_q = (-view_dir).to_track_quat("-Z", "Y")
    right = rot_q @ Vector((1, 0, 0))
    up = rot_q @ Vector((0, 1, 0))

    us = [p.dot(right) for p in pts]
    vs = [p.dot(up) for p in pts]
    ds = [p.dot(view_dir) for p in pts]
    target = (
        right * (0.5 * (min(us) + max(us)))
        + up * (0.5 * (min(vs) + max(vs)))
        + view_dir * (0.5 * (min(ds) + max(ds)))
    )

    hfov = 2.0 * math.atan((cam_data.sensor_width / 2.0) / lens)
    vfov = 2.0 * math.atan(math.tan(hfov / 2.0) / aspect)
    tan_h = math.tan(hfov / 2.0)
    tan_v = math.tan(vfov / 2.0)

    # Compute tightest distance that fits every vertex inside padded frame
    dist = 10.0
    for _ in range(12):
        need = 0.0
        for p in pts:
            rel = p - target
            depth = dist - rel.dot(view_dir)
            if depth <= 0.1:
                need = dist * 1.5
                break
            x_req = abs(rel.dot(right)) * pad / tan_h + rel.dot(view_dir)
            y_req = abs(rel.dot(up)) * pad / tan_v + rel.dot(view_dir)
            need = max(need, x_req, y_req)
        dist = 0.5 * dist + 0.5 * need if need < dist else need

    cam_obj.location = target + view_dir * dist
    cam_obj.rotation_euler = rot_q.to_euler()
    return cam_obj


def add_preview_ground(objs):
    mins, maxs, _ = mesh_bounds_world(objs)
    cx = 0.5 * (mins.x + maxs.x)
    cy = 0.5 * (mins.y + maxs.y)
    span = max(maxs.x - mins.x, maxs.y - mins.y) * 28.0

    bpy.ops.mesh.primitive_plane_add(size=span, location=(cx, cy, -0.02))
    ground = bpy.context.active_object
    ground.name = "_TempPreviewGround"

    mat = bpy.data.materials.new("_TempPreviewGroundMat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.92
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.12

    texcoord = nt.nodes.new("ShaderNodeTexCoord")
    noise1 = nt.nodes.new("ShaderNodeTexNoise")
    noise1.inputs["Scale"].default_value = 0.25
    noise1.inputs["Detail"].default_value = 6.0
    noise1.inputs["Roughness"].default_value = 0.65

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    # TF3 warm muted grassy meadow palette matching heliport_preview@2x.png
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (0.115, 0.155, 0.068, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.215, 0.250, 0.118, 1.0)

    nt.links.new(texcoord.outputs["Object"], noise1.inputs["Vector"])
    nt.links.new(noise1.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    ground.data.materials.append(mat)
    return ground


def load_image_rgba_u8(png_path: pathlib.Path):
    img = bpy.data.images.load(str(png_path), check_existing=False)
    w, h = img.size[0], img.size[1]
    # Blender stores pixels bottom-to-top, linear/display RGBA floats
    px = list(img.pixels[:])
    bpy.data.images.remove(img)
    return w, h, px


def downsample_premul_rgba(w: int, h: int, px: list[float], tw: int, th: int) -> bytes:
    """Box-filter downsample in premultiplied alpha space -> bottom-to-top BGRA bytes."""
    sx = w // tw
    sy = h // th
    assert w == tw * sx and h == th * sy
    out = bytearray(tw * th * 4)
    n = sx * sy
    for ty in range(th):
        for tx in range(tw):
            ar = ag = ab = aa = 0.0
            for dy in range(sy):
                row_off = (ty * sy + dy) * w * 4
                for dx in range(sx):
                    i = row_off + (tx * sx + dx) * 4
                    r, g, b, a = px[i], px[i + 1], px[i + 2], px[i + 3]
                    ar += r * a
                    ag += g * a
                    ab += b * a
                    aa += a
            a_avg = aa / n
            if a_avg > 1e-5:
                r_avg = ar / aa
                g_avg = ag / aa
                b_avg = ab / aa
            else:
                r_avg = g_avg = b_avg = 0.0
            oi = (ty * tw + tx) * 4
            out[oi] = max(0, min(255, int(round(b_avg * 255.0))))
            out[oi + 1] = max(0, min(255, int(round(g_avg * 255.0))))
            out[oi + 2] = max(0, min(255, int(round(r_avg * 255.0))))
            out[oi + 3] = max(0, min(255, int(round(a_avg * 255.0))))
    return bytes(out)


def write_tga(path: pathlib.Path, w: int, h: int, bpp: int, desc: int, bgr_or_bgra_bt: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = struct.pack(
        "<BBBHHBHHHHBB",
        0,     # id length
        0,     # colormap type
        2,     # uncompressed true-color
        0, 0, 0,
        0, 0,
        w, h,
        bpp,
        desc,
    )
    path.write_bytes(header + bgr_or_bgra_bt)


def write_preview_tga_from_png(png_path: pathlib.Path, tga_path: pathlib.Path):
    w, h, px = load_image_rgba_u8(png_path)
    out = bytearray(w * h * 3)
    for idx in range(w * h):
        i = idx * 4
        o = idx * 3
        out[o] = max(0, min(255, int(round(px[i + 2] * 255.0))))
        out[o + 1] = max(0, min(255, int(round(px[i + 1] * 255.0))))
        out[o + 2] = max(0, min(255, int(round(px[i] * 255.0))))
    write_tga(tga_path, w, h, 24, 0x00, bytes(out))


def save_rgba_preview_png(tga_path: pathlib.Path, png_path: pathlib.Path):
    """Save 240x150 TGA as PNG for quick visual inspection."""
    import zlib
    b = tga_path.read_bytes()
    w, h = struct.unpack("<HH", b[12:16])
    ch = b[16] // 8
    raw = b[18:18 + w * h * ch]
    rows = []
    for y in range(h):
        sy = h - 1 - y
        row = raw[sy * w * ch:(sy + 1) * w * ch]
        buf = bytearray()
        for x in range(w):
            bb, gg, rr = row[x * ch], row[x * ch + 1], row[x * ch + 2]
            if ch == 4:
                buf.extend((rr, gg, bb, row[x * ch + 3]))
            else:
                buf.extend((rr, gg, bb))
        rows.append(b"\x00" + bytes(buf))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6 if ch == 4 else 2, 0, 0, 0)
    png_path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
        + chunk(b"IEND", b"")
    )


def render_target(cfg: dict):
    print(f"\n=== Rendering {cfg['name']} ===")
    bpy.ops.wm.open_mainfile(filepath=str(cfg["blend"]))
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)

    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH" and not o.hide_render]
    pts = mesh_vertex_extremes(mesh_objs)

    # 1. Transparent isometric menu icon (render 4x supersampled -> downsample cleanly)
    clear_lights_and_cameras()
    setup_world(transparent=True)
    add_lighting(cfg["sun_az"], cfg["sun_el"])
    setup_render_common(ICON_W * ICON_SS, ICON_H * ICON_SS, transparent=True, samples=64)
    add_ortho_camera(
        pts,
        cfg["icon_offset"],
        cfg["icon_az"],
        cfg["icon_el"],
        ICON_W / ICON_H,
        cfg["icon_pad"],
    )
    icon_ss_png = SCRATCH_DIR / f"{cfg['name']}_icon_ss.png"
    bpy.context.scene.render.filepath = str(icon_ss_png)
    bpy.ops.render.render(write_still=True)

    w, h, px = load_image_rgba_u8(icon_ss_png)
    bgra = downsample_premul_rgba(w, h, px, ICON_W, ICON_H)
    write_tga(cfg["icon_out"], ICON_W, ICON_H, 32, 0x08, bgra)
    save_rgba_preview_png(cfg["icon_out"], SCRATCH_DIR / f"{cfg['name']}_icon_240x150.png")
    print(f"Wrote {cfg['icon_out']} ({cfg['icon_out'].stat().st_size} B)")

    # 2. Daylight preview image (720x405 24-bit RGB)
    clear_lights_and_cameras()
    setup_world(transparent=False)
    add_lighting(cfg["sun_az"], cfg["sun_el"])
    ground = add_preview_ground(mesh_objs)
    setup_render_common(PREV_W, PREV_H, transparent=False, samples=64)
    add_persp_camera(
        pts,
        cfg["prev_az"],
        cfg["prev_el"],
        cfg["prev_lens"],
        PREV_W / PREV_H,
        cfg["prev_pad"],
    )
    prev_png = SCRATCH_DIR / f"{cfg['name']}_preview_720x405.png"
    bpy.context.scene.render.filepath = str(prev_png)
    bpy.ops.render.render(write_still=True)
    write_preview_tga_from_png(prev_png, cfg["prev_out"])
    print(f"Wrote {cfg['prev_out']} ({cfg['prev_out'].stat().st_size} B)")

    bpy.data.objects.remove(ground, do_unlink=True)


def main():
    for cfg in TARGETS:
        render_target(cfg)
    print("\nALL STATION ICONS & PREVIEWS RENDERED OK.")


if __name__ == "__main__":
    main()
