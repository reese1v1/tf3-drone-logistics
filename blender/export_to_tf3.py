"""Convert Blender 5.3.1 .blend assets directly into native Transport Fever 3 format.

Outputs (.msh, .msh.blob, .mtl, .dds, .ani, .mdl) directly into drone_logistics_1/content/:
  - delivery_drone.mdl            (keeps Stage 1 verified airVehicle physics envelope!)
  - stations/drone/models/drone_dropoff_pad.mdl
  - stations/drone/models/drone_dropoff_maint.mdl
  - stations/drone/models/drone_pad_module.mdl
  - stations/drone/models/drone_hub_hangar.mdl
  - stations/drone/models/drone_hub_station.mdl

Run headless via Blender 5.3:
  "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" --background --python blender/export_to_tf3.py
"""

import math
import os
import re
import struct
import bmesh
import bpy
import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPORTS_DIR = os.path.join(REPO_ROOT, "blender", "exports")
CONTENT_DIR = os.path.join(REPO_ROOT, "drone_logistics_1", "content")


# ---------------------------------------------------------------------------
# Color / DDS helpers (DXT1 / DXT5 with full mipmap chain, pure numpy)
# ---------------------------------------------------------------------------

def linear_to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def rgb_to_565(rgb):
    r = np.clip(np.round(rgb[..., 0] * 31.0 / 255.0), 0, 31).astype(np.uint16)
    g = np.clip(np.round(rgb[..., 1] * 63.0 / 255.0), 0, 63).astype(np.uint16)
    b = np.clip(np.round(rgb[..., 2] * 31.0 / 255.0), 0, 31).astype(np.uint16)
    return (r << 11) | (g << 5) | b


def unpack_565(c565):
    r = ((c565 >> 11) & 31).astype(np.float32) * (255.0 / 31.0)
    g = ((c565 >> 5) & 63).astype(np.float32) * (255.0 / 63.0)
    b = (c565 & 31).astype(np.float32) * (255.0 / 31.0)
    return np.stack([r, g, b], axis=-1)


def pad_to_mult4(arr):
    h, w = arr.shape[:2]
    nh = max(4, ((h + 3) // 4) * 4)
    nw = max(4, ((w + 3) // 4) * 4)
    if nh == h and nw == w:
        return arr
    out = np.zeros((nh, nw, arr.shape[2]), dtype=arr.dtype)
    out[:h, :w] = arr
    if nh > h:
        out[h:, :w] = arr[-1:]
    if nw > w:
        out[:, w:] = out[:, w - 1 : w]
    return out


def encode_dxt1_blocks(rgb_u8):
    """Encode (H, W, 3) uint8 image (multiples of 4) into DXT1 bytes."""
    rgb = pad_to_mult4(rgb_u8)
    h, w = rgb.shape[:2]
    bh, bw = h // 4, w // 4
    blocks = rgb.reshape(bh, 4, bw, 4, 3).transpose(0, 2, 1, 3, 4).reshape(bh * bw, 16, 3).astype(np.float32)

    # Min/max along dominant axis (simple luma + spread heuristic, clean for logos & weaves)
    luma = blocks[..., 0] * 0.299 + blocks[..., 1] * 0.587 + blocks[..., 2] * 0.114
    i_min = np.argmin(luma, axis=1)
    i_max = np.argmax(luma, axis=1)
    idx_ar = np.arange(blocks.shape[0])
    c_min = blocks[idx_ar, i_min]
    c_max = blocks[idx_ar, i_max]

    # Pack to 565 and ensure c0 >= c1 for 4-color DXT1 interpolation mode
    c0_565 = rgb_to_565(c_max)
    c1_565 = rgb_to_565(c_min)
    swap = c0_565 < c1_565
    tmp = c0_565.copy()
    c0_565 = np.where(swap, c1_565, c0_565)
    c1_565 = np.where(swap, tmp, c1_565)

    p0 = unpack_565(c0_565)
    p1 = unpack_565(c1_565)
    equal = c0_565 == c1_565

    # Palette: 0=p0, 1=p1, 2=(2p0+p1)/3, 3=(p0+2p1)/3
    pal = np.stack([
        p0,
        p1,
        (2.0 * p0 + p1) / 3.0,
        (p0 + 2.0 * p1) / 3.0,
    ], axis=1)  # (N, 4, 3)

    diff = blocks[:, :, None, :] - pal[:, None, :, :]  # (N, 16, 4, 3)
    dist2 = np.sum(diff * diff, axis=-1)  # (N, 16, 4)
    best = np.argmin(dist2, axis=-1).astype(np.uint32)  # (N, 16)
    best[equal] = 0

    shifts = (np.arange(16, dtype=np.uint32) * 2)[None, :]
    bits = np.bitwise_or.reduce(best << shifts, axis=1).astype(np.uint32)

    out = np.empty((bh * bw,), dtype=[("c0", "<u2"), ("c1", "<u2"), ("bits", "<u4")])
    out["c0"] = c0_565
    out["c1"] = c1_565
    out["bits"] = bits
    return out.tobytes()


def encode_dxt5_const_alpha_blocks(rgba_u8):
    """Encode (H, W, 4) uint8 image with uniform alpha into DXT5 bytes."""
    rgba = pad_to_mult4(rgba_u8)
    rgb_bytes = encode_dxt1_blocks(rgba[..., :3])
    n_blocks = len(rgb_bytes) // 8
    alpha_val = int(round(float(np.mean(rgba[..., 3]))))
    alpha_block = struct.pack("<BB6s", alpha_val, alpha_val, b"\x00" * 6)
    chunks = bytearray(n_blocks * 16)
    for i in range(n_blocks):
        o = i * 16
        chunks[o : o + 8] = alpha_block
        chunks[o + 8 : o + 16] = rgb_bytes[i * 8 : i * 8 + 8]
    return bytes(chunks)


def downsample_2x(arr):
    h, w, ch = arr.shape
    nh = max(1, h // 2)
    nw = max(1, w // 2)
    src = arr[: nh * 2 if h >= 2 else 1, : nw * 2 if w >= 2 else 1].astype(np.float32)
    if h >= 2 and w >= 2:
        src = src.reshape(nh, 2, nw, 2, ch).mean(axis=(1, 3))
    elif h >= 2:
        src = src.reshape(nh, 2, 1, ch).mean(axis=1)
    elif w >= 2:
        src = src.reshape(1, nw, 2, ch).mean(axis=2)
    return np.clip(np.round(src), 0, 255).astype(np.uint8)


def write_dds(path, img_u8, is_dxt5=False):
    """Write DXT1 (RGB) or DXT5 (RGBA constant alpha) DDS file with full mipmap chain (min 64x64 for PC+Console ModHub validator)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w = img_u8.shape[:2]
    # Enforce ModHub PC + Console (2x downscale) minimum dimension (>= 64x64)
    if w < 64 or h < 64:
        nw, nh = max(64, w), max(64, h)
        img_u8 = np.tile(img_u8, ((nh + h - 1) // h, (nw + w - 1) // w, 1))[:nh, :nw]
        h, w = img_u8.shape[:2]
    # Enforce power-of-2 >= 64 for cleanest mipmaps
    assert (w & (w - 1)) == 0 and (h & (h - 1)) == 0, f"Texture not power-of-2: {w}x{h} for {path}"

    mips = []
    cur = img_u8
    while True:
        if is_dxt5:
            mips.append(encode_dxt5_const_alpha_blocks(cur))
        else:
            mips.append(encode_dxt1_blocks(cur[..., :3]))
        if cur.shape[0] == 1 and cur.shape[1] == 1:
            break
        cur = downsample_2x(cur)

    # DDS header (128 bytes)
    dw_flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000  # CAPS|HEIGHT|WIDTH|PF|MIPMAPCOUNT|LINEARSIZE
    linear_size = len(mips[0])
    fourcc = b"DXT5" if is_dxt5 else b"DXT1"
    dw_caps = 0x8 | 0x1000 | 0x400000  # COMPLEX|TEXTURE|MIPMAP
    header = struct.pack(
        "<4sIIIIIII44sII4sIIIIIIIIII",
        b"DDS ",
        124,
        dw_flags,
        h,
        w,
        linear_size,
        0,
        len(mips),
        b"\x00" * 44,
        32,
        0x4,  # DDPF_FOURCC
        fourcc,
        0, 0, 0, 0, 0,
        dw_caps,
        0, 0, 0, 0,
    )
    assert len(header) == 128
    with open(path, "wb") as f:
        f.write(header)
        for m in mips:
            f.write(m)


def resize_nearest_or_bilinear(arr, target_w, target_h):
    h, w, ch = arr.shape
    if h == target_h and w == target_w:
        return arr
    ys = np.linspace(0, h - 1, target_h)
    xs = np.linspace(0, w - 1, target_w)
    y0 = np.floor(ys).astype(int)
    x0 = np.floor(xs).astype(int)
    y1 = np.minimum(y0 + 1, h - 1)
    x1 = np.minimum(x0 + 1, w - 1)
    wy = (ys - y0)[:, None, None]
    wx = (xs - x0)[None, :, None]
    f = arr.astype(np.float32)
    out = (
        f[y0[:, None], x0[None, :]] * (1 - wy) * (1 - wx)
        + f[y0[:, None], x1[None, :]] * (1 - wy) * wx
        + f[y1[:, None], x0[None, :]] * wy * (1 - wx)
        + f[y1[:, None], x1[None, :]] * wy * wx
    )
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def nearest_pow2(n, min_v=4, max_v=512):
    p = min_v
    while p < n and p < max_v:
        p *= 2
    return min(p, max_v)


# ---------------------------------------------------------------------------
# Material extraction (handles Blender 5.3 procedural Mix / ColorRamp / Image)
# ---------------------------------------------------------------------------

def eval_socket_color(sock, default=(0.5, 0.5, 0.5)):
    """Recursively resolve average linear RGB from a Blender shader color socket."""
    if not sock.is_linked:
        val = sock.default_value
        return np.array([val[0], val[1], val[2]], dtype=np.float32)
    node = sock.links[0].from_node
    if node.type == "MIX":
        # Blender 4+/5.x ShaderNodeMix (data_type == 'RGBA')
        a = eval_socket_color(node.inputs[6], default) if len(node.inputs) > 6 else np.array(default, np.float32)
        b = eval_socket_color(node.inputs[7], default) if len(node.inputs) > 7 else np.array(default, np.float32)
        fac = float(node.inputs[0].default_value) if not node.inputs[0].is_linked else 0.5
        return a * (1.0 - fac) + b * fac
    if node.type == "VALTORGB":
        elems = node.color_ramp.elements
        if elems:
            cols = [np.array(e.color[:3], dtype=np.float32) for e in elems]
            return sum(cols) / len(cols)
    if node.type == "RGB":
        c = node.outputs[0].default_value
        return np.array([c[0], c[1], c[2]], dtype=np.float32)
    if node.type == "TEX_IMAGE" and node.image is not None:
        img = node.image
        px = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
        return px[:, :3].mean(axis=0)
    return np.array(default, dtype=np.float32)


def eval_socket_scalar(sock, default=0.5):
    if not sock.is_linked:
        return float(sock.default_value)
    node = sock.links[0].from_node
    if node.type == "MAP_RANGE":
        return 0.5 * (float(node.inputs["To Min"].default_value) + float(node.inputs["To Max"].default_value))
    if node.type == "VALTORGB":
        elems = node.color_ramp.elements
        if elems:
            return float(sum(e.color[0] for e in elems) / len(elems))
    return float(default)


def find_linked_image(sock):
    if sock.is_linked and sock.links[0].from_node.type == "TEX_IMAGE":
        return sock.links[0].from_node.image
    return None


def safe_name(name):
    return re.sub(r"[^a-z0-9_]", "_", name.lower())


def write_mtl_and_textures(mat, mat_dir, tex_rel_prefix="tex/"):
    """Create TF3 .mtl + .dds textures for a Blender material; returns mtl filename."""
    sname = safe_name(mat.name)
    os.makedirs(os.path.join(mat_dir, "tex"), exist_ok=True)
    mtl_name = f"{sname}.mtl"
    mtl_path = os.path.join(mat_dir, mtl_name)

    bsdf = None
    if mat.node_tree:
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)

    if bsdf is None:
        base_lin = np.array([0.5, 0.5, 0.5], dtype=np.float32)
        metallic = 0.0
        roughness = 0.5
        alpha = 1.0
        em_str = 0.0
        em_lin = np.zeros(3, dtype=np.float32)
        img_node = None
    else:
        img_node = find_linked_image(bsdf.inputs["Base Color"])
        base_lin = eval_socket_color(bsdf.inputs["Base Color"])
        metallic = float(np.clip(eval_socket_scalar(bsdf.inputs["Metallic"], 0.0), 0.0, 1.0))
        roughness = float(np.clip(eval_socket_scalar(bsdf.inputs["Roughness"], 0.5), 0.04, 1.0))
        alpha = float(np.clip(eval_socket_scalar(bsdf.inputs["Alpha"], 1.0), 0.0, 1.0))
        em_str = float(bsdf.inputs["Emission Strength"].default_value) if "Emission Strength" in bsdf.inputs else 0.0
        em_lin = eval_socket_color(bsdf.inputs["Emission Color"], (0.0, 0.0, 0.0)) if "Emission Color" in bsdf.inputs else np.zeros(3, np.float32)

    is_glass_window = "glass_window" in sname
    is_emissive = (em_str >= 0.5 and float(np.max(em_lin)) > 0.05 and not is_glass_window)
    is_transparent = (alpha < 0.95) and not is_emissive

    if is_emissive:
        tex_fn = f"{sname}_emi.dds"
        em_srgb = np.clip(np.round(linear_to_srgb(em_lin) * 255.0), 0, 255).astype(np.uint8)
        img_arr = np.broadcast_to(em_srgb[None, None, :], (4, 4, 3)).copy()
        write_dds(os.path.join(mat_dir, "tex", tex_fn), img_arr, is_dxt5=False)
        scale = min(18.0, max(2.0, em_str * 1.8))
        content = f"""function data()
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
\t\t\t\t\tfileName = "{tex_rel_prefix}{tex_fn}",
\t\t\t\t\ttype = "TWOD",
\t\t\t\t\twrapS = "REPEAT",
\t\t\t\t\twrapT = "REPEAT",
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t}},
\ttype = "EMISSIVE",
}}
end
"""
    else:
        gloss = float(np.clip(1.0 - roughness, 0.0, 1.0))
        mga_u8 = np.array([
            int(round(metallic * 255.0)),
            int(round(gloss * 255.0)),
            255,  # AO = 1.0
        ], dtype=np.uint8)
        mga_fn = f"{sname}_mga.dds"
        write_dds(
            os.path.join(mat_dir, "tex", mga_fn),
            np.broadcast_to(mga_u8[None, None, :], (4, 4, 3)).copy(),
            is_dxt5=False,
        )

        if img_node is not None and img_node.size[0] > 0 and img_node.size[1] > 0:
            iw, ih = img_node.size[0], img_node.size[1]
            raw = np.array(img_node.pixels[:], dtype=np.float32).reshape(ih, iw, 4)
            # Blender img.pixels row 0 is BOTTOM; flip to top-left for DirectX/DDS
            raw = raw[::-1]
            if img_node.colorspace_settings.name == "sRGB":
                # Blender stores image.pixels in sRGB for sRGB color space PNGs?
                # No: bpy img.pixels is linear only for float images; 8-bit PNG pixels are sRGB byte values!
                # Check: empirically img.pixels on 8-bit sRGB PNG returns values matching the PNG bytes directly!
                rgb_u8 = np.clip(np.round(raw[..., :3] * 255.0), 0, 255).astype(np.uint8)
            else:
                rgb_u8 = np.clip(np.round(linear_to_srgb(raw[..., :3]) * 255.0), 0, 255).astype(np.uint8)
            tw = nearest_pow2(iw, 64, 512)
            th = nearest_pow2(ih, 64, 512)
            rgb_u8 = resize_nearest_or_bilinear(rgb_u8, tw, th)
            alb_fn = f"{sname}_alb.dds"
            write_dds(os.path.join(mat_dir, "tex", alb_fn), rgb_u8, is_dxt5=False)
            wrap_mode = "CLAMP_TO_EDGE" if "label" in sname else "REPEAT"
        else:
            srgb_u8 = np.clip(np.round(linear_to_srgb(base_lin) * 255.0), 0, 255).astype(np.uint8)
            if is_transparent:
                a_u8 = int(round(alpha * 255.0))
                rgba_u8 = np.array([srgb_u8[0], srgb_u8[1], srgb_u8[2], a_u8], dtype=np.uint8)
                alb_fn = f"{sname}_albo.dds"
                write_dds(
                    os.path.join(mat_dir, "tex", alb_fn),
                    np.broadcast_to(rgba_u8[None, None, :], (4, 4, 4)).copy(),
                    is_dxt5=True,
                )
            else:
                alb_fn = f"{sname}_alb.dds"
                write_dds(
                    os.path.join(mat_dir, "tex", alb_fn),
                    np.broadcast_to(srgb_u8[None, None, :], (4, 4, 3)).copy(),
                    is_dxt5=False,
                )
            wrap_mode = "REPEAT"

        if is_transparent:
            content = f"""function data()
return {{
\t__version = "",
\torder = 0,
\tparams = {{
\t\talpha_test = {{
\t\t\tfragmentProperties = {{
\t\t\t\t{{
\t\t\t\t\tcutout = false,
\t\t\t\t\tsorted = true,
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
\t\tmap_albedo_opacity = {{
\t\t\tfragmentSamplers = {{
\t\t\t\talbedoOpacityTex = {{
\t\t\t\t\tfileName = "{tex_rel_prefix}{alb_fn}",
\t\t\t\t\ttype = "TWOD",
\t\t\t\t\twrapS = "{wrap_mode}",
\t\t\t\t\twrapT = "{wrap_mode}",
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t\tmap_metal_gloss_ao = {{
\t\t\tfragmentSamplers = {{
\t\t\t\tmetalGlossAoTex = {{
\t\t\t\t\tfileName = "{tex_rel_prefix}{mga_fn}",
\t\t\t\t\ttype = "TWOD",
\t\t\t\t\twrapS = "REPEAT",
\t\t\t\t\twrapT = "REPEAT",
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t}},
\ttype = "PHYS_TRANSPARENT",
}}
end
"""
        else:
            content = f"""function data()
return {{
\t__version = "",
\torder = 0,
\tparams = {{
\t\tlight_receiver = {{
\t\t\tfragmentProperties = {{
\t\t\t\t{{
\t\t\t\t\tisLegacyMaterial = false,
\t\t\t\t\tlightMask = 2,
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t\tmap_albedo = {{
\t\t\tfragmentSamplers = {{
\t\t\t\talbedoTex = {{
\t\t\t\t\tfileName = "{tex_rel_prefix}{alb_fn}",
\t\t\t\t\ttype = "TWOD",
\t\t\t\t\twrapS = "{wrap_mode}",
\t\t\t\t\twrapT = "{wrap_mode}",
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t\tmap_metal_gloss_ao = {{
\t\t\tfragmentSamplers = {{
\t\t\t\tmetalGlossAoTex = {{
\t\t\t\t\tfileName = "{tex_rel_prefix}{mga_fn}",
\t\t\t\t\ttype = "TWOD",
\t\t\t\t\twrapS = "REPEAT",
\t\t\t\t\twrapT = "REPEAT",
\t\t\t\t}},
\t\t\t}},
\t\t}},
\t}},
\ttype = "PHYSICAL",
}}
end
"""

    with open(mtl_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return mtl_name


# ---------------------------------------------------------------------------
# Mesh export (.msh + .msh.blob)
# ---------------------------------------------------------------------------

def export_mesh_object(obj, msh_dir, msh_base_name, mat_dir, mat_rel_prefix="mat/", exported_mats=None, scale_xyz=None, scale_pivot=(0.0, 0.0, 0.0)):
    """Export a Blender mesh object in LOCAL object space to .msh + .msh.blob.

    Returns (msh_rel_path, used_mtl_rel_paths, tri_count).
    """
    os.makedirs(msh_dir, exist_ok=True)
    if exported_mats is None:
        exported_mats = {}

    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    mesh = eval_obj.to_mesh()

    # Optional non-uniform vertex scaling (keeps Z grounded and hub buildings untouched)
    if scale_xyz is not None:
        sx, sy, sz = scale_xyz
        px, py, pz = scale_pivot
        for v in mesh.vertices:
            v.co.x = px + (v.co.x - px) * sx
            v.co.y = py + (v.co.y - py) * sy
            v.co.z = pz + (v.co.z - pz) * sz
        mesh.update()

    # Triangulate via loop_triangles without modifying source object
    mesh.calc_loop_triangles()
    uv_layer = mesh.uv_layers.active.data if mesh.uv_layers.active else None

    # Group triangles by material slot index (preserving order)
    by_mat = {}
    for tri in mesh.loop_triangles:
        mi = tri.material_index
        if mi not in by_mat:
            by_mat[mi] = []
        by_mat[mi].append(tri)

    pos_list = []
    pos_map = {}
    uv_list = []
    uv_map = {}
    nrm_list = []
    nrm_map = {}

    def get_pos(co):
        k = (round(co.x, 5), round(co.y, 5), round(co.z, 5))
        idx = pos_map.get(k)
        if idx is None:
            idx = len(pos_list)
            pos_map[k] = idx
            pos_list.append((co.x, co.y, co.z))
        return idx

    def get_uv(u, v):
        # DirectX/TF3 top-left V=0 matches DDS row-0 top-left flip above
        tv = 1.0 - v
        k = (round(u, 5), round(tv, 5))
        idx = uv_map.get(k)
        if idx is None:
            idx = len(uv_list)
            uv_map[k] = idx
            uv_list.append((u, tv))
        return idx

    def get_nrm(n):
        nl = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
        if nl < 1e-8:
            nx, ny, nz = 0.0, 0.0, 1.0
        else:
            nx, ny, nz = n[0] / nl, n[1] / nl, n[2] / nl
        k = (round(nx, 4), round(ny, 4), round(nz, 4))
        idx = nrm_map.get(k)
        if idx is None:
            idx = len(nrm_list)
            nrm_map[k] = idx
            nrm_list.append((nx, ny, nz))
        return idx

    submeshes_idx = []
    used_mtls = []
    tri_total = 0

    for mi in sorted(by_mat.keys()):
        tris = by_mat[mi]
        if not tris:
            continue
        mat = mesh.materials[mi] if mi < len(mesh.materials) and mesh.materials[mi] else None
        if mat is None:
            continue
        sname = safe_name(mat.name)
        if sname not in exported_mats:
            exported_mats[sname] = write_mtl_and_textures(mat, mat_dir)
        used_mtls.append(f"{mat_rel_prefix}{exported_mats[sname]}")

        ip_arr, iu_arr, in_arr = [], [], []
        for tri in tris:
            poly_nrm = mesh.polygons[tri.polygon_index].normal
            use_smooth = mesh.polygons[tri.polygon_index].use_smooth
            for vi, li in zip(tri.vertices, tri.loops):
                ip_arr.append(get_pos(mesh.vertices[vi].co))
                if uv_layer is not None:
                    uv = uv_layer[li].uv
                    iu_arr.append(get_uv(uv[0], uv[1]))
                else:
                    iu_arr.append(get_uv(0.0, 0.0))
                nrm = mesh.vertices[vi].normal if use_smooth else poly_nrm
                in_arr.append(get_nrm(nrm))
            tri_total += 1
        submeshes_idx.append((ip_arr, iu_arr, in_arr))

    eval_obj.to_mesh_clear()

    # Build binary blob: position (f32x3), uv0 (f32x2), normal (f32x3), then indices (u32)
    blob = bytearray()
    pos_bytes = np.array(pos_list, dtype="<f4").tobytes()
    uv_bytes = np.array(uv_list, dtype="<f4").tobytes()
    nrm_bytes = np.array(nrm_list, dtype="<f4").tobytes()

    pos_off = 0
    blob += pos_bytes
    uv_off = len(blob)
    blob += uv_bytes
    nrm_off = len(blob)
    blob += nrm_bytes

    submesh_lua = []
    for ip_arr, iu_arr, in_arr in submeshes_idx:
        p_b = np.array(ip_arr, dtype="<u4").tobytes()
        u_b = np.array(iu_arr, dtype="<u4").tobytes()
        n_b = np.array(in_arr, dtype="<u4").tobytes()

        po = len(blob)
        blob += p_b
        uo = len(blob)
        blob += u_b
        no = len(blob)
        blob += n_b

        submesh_lua.append(f"""\t\t\t{{
\t\t\t\tindices = {{
\t\t\t\t\tnormal = {{ count = {len(n_b)}, offset = {no}, }},
\t\t\t\t\tposition = {{ count = {len(p_b)}, offset = {po}, }},
\t\t\t\t\tuv0 = {{ count = {len(u_b)}, offset = {uo}, }},
\t\t\t\t}},
\t\t\t}},""")

    msh_fn = f"{msh_base_name}_lod0.msh"
    blob_fn = f"{msh_base_name}_lod0.msh.blob"
    with open(os.path.join(msh_dir, blob_fn), "wb") as bf:
        bf.write(blob)

    msh_lua = f"""function data()
return {{
\tsubMeshes = {{
{chr(10).join(submesh_lua)}
\t}},
\tvertexAttr = {{
\t\tnormal = {{ count = {len(nrm_bytes)}, numComp = 3, offset = {nrm_off}, }},
\t\tposition = {{ count = {len(pos_bytes)}, numComp = 3, offset = {pos_off}, }},
\t\tuv0 = {{ count = {len(uv_bytes)}, numComp = 2, offset = {uv_off}, }},
\t}},
}}
end
"""
    with open(os.path.join(msh_dir, msh_fn), "w", encoding="utf-8", newline="\n") as mf:
        mf.write(msh_lua)

    return msh_fn, used_mtls, tri_total


def fmt_transf_col_major(tx=0.0, ty=0.0, tz=0.0, s=1.0, rot_z=0.0):
    c = math.cos(rot_z) * s
    si = math.sin(rot_z) * s
    return (
        f"{{ {c:.6f}, {si:.6f}, 0, 0, "
        f"{-si:.6f}, {c:.6f}, 0, 0, "
        f"0, 0, {s:.6f}, 0, "
        f"{tx:.6f}, {ty:.6f}, {tz:.6f}, 1, }}"
    )


def fmt_lua_list(items):
    return "{ " + ", ".join(f'"{x}"' for x in items) + ", }"


def write_rotor_animations(ani_dir):
    os.makedirs(ani_dir, exist_ok=True)
    # 37 steps for 1 full 360-deg revolution around +Z per 1000ms
    steps = 36
    times = [round(i * 1000.0 / steps) for i in range(steps + 1)]
    for name, sign in [("rotor_spin_cw.ani", -1.0), ("rotor_spin_ccw.ani", 1.0)]:
        transfs = []
        for i in range(steps + 1):
            ang = sign * (2.0 * math.pi * i / steps)
            c = math.cos(ang)
            s = math.sin(ang)
            transfs.append(f"\t\t{{ {c:.6f}, {s:.6f}, 0, 0, {-s:.6f}, {c:.6f}, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, }},")
        txt = f"""function data()
return {{
\ttimes = {{ {', '.join(str(t) for t in times)}, }},
\ttransfs = {{
{chr(10).join(transfs)}
\t}},
}}
end
"""
        with open(os.path.join(ani_dir, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
    # Static idle animation so rotors remain visible when parked!
    idle_txt = """function data()
return {
\ttimes = { 0, },
\ttransfs = {
\t\t{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, },
\t},
}
end
"""
    with open(os.path.join(ani_dir, "rotor_idle.ani"), "w", encoding="utf-8", newline="\n") as f:
        f.write(idle_txt)


def write_micro_box_msh(msh_dir, msh_base_name, half_size):
    """Write a minimal watertight 12-triangle box mesh (.msh + .msh.blob) for landing-gear bogie nodes."""
    os.makedirs(msh_dir, exist_ok=True)
    h = float(half_size)
    # 8 corners of [-h, +h]^3
    corners = [
        (-h, -h, -h), ( h, -h, -h), ( h,  h, -h), (-h,  h, -h),
        (-h, -h,  h), ( h, -h,  h), ( h,  h,  h), (-h,  h,  h),
    ]
    faces = [
        ((0, 2, 1), (0, 0, -1)), ((0, 3, 2), (0, 0, -1)),  # -Z
        ((4, 5, 6), (0, 0,  1)), ((4, 6, 7), (0, 0,  1)),  # +Z
        ((0, 1, 5), (0, -1, 0)), ((0, 5, 4), (0, -1, 0)),  # -Y
        ((2, 3, 7), (0,  1, 0)), ((2, 7, 6), (0,  1, 0)),  # +Y
        ((1, 2, 6), ( 1, 0, 0)), ((1, 6, 5), ( 1, 0, 0)),  # +X
        ((3, 0, 4), (-1, 0, 0)), ((3, 4, 7), (-1, 0, 0)),  # -X
    ]
    pos_list = corners
    uv_list = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]
    nrm_list = []
    nrm_map = {}
    ip_arr, iu_arr, in_arr = [], [], []
    for tri_idx, nrm in faces:
        ni = nrm_map.get(nrm)
        if ni is None:
            ni = len(nrm_list)
            nrm_map[nrm] = ni
            nrm_list.append(nrm)
        for k, vi in enumerate(tri_idx):
            ip_arr.append(vi)
            iu_arr.append(k)
            in_arr.append(ni)

    blob = bytearray()
    pos_bytes = np.array(pos_list, dtype="<f4").tobytes()
    uv_bytes = np.array(uv_list, dtype="<f4").tobytes()
    nrm_bytes = np.array(nrm_list, dtype="<f4").tobytes()
    pos_off = 0
    blob += pos_bytes
    uv_off = len(blob)
    blob += uv_bytes
    nrm_off = len(blob)
    blob += nrm_bytes
    p_b = np.array(ip_arr, dtype="<u4").tobytes()
    u_b = np.array(iu_arr, dtype="<u4").tobytes()
    n_b = np.array(in_arr, dtype="<u4").tobytes()
    po = len(blob)
    blob += p_b
    uo = len(blob)
    blob += u_b
    no = len(blob)
    blob += n_b

    msh_fn = f"{msh_base_name}_lod0.msh"
    blob_fn = f"{msh_base_name}_lod0.msh.blob"
    with open(os.path.join(msh_dir, blob_fn), "wb") as bf:
        bf.write(blob)

    msh_lua = f"""function data()
return {{
\tsubMeshes = {{
\t\t\t{{
\t\t\t\tindices = {{
\t\t\t\t\tnormal = {{ count = {len(n_b)}, offset = {no}, }},
\t\t\t\t\tposition = {{ count = {len(p_b)}, offset = {po}, }},
\t\t\t\t\tuv0 = {{ count = {len(u_b)}, offset = {uo}, }},
\t\t\t\t}},
\t\t\t}},
\t}},
\tvertexAttr = {{
\t\tnormal = {{ count = {len(nrm_bytes)}, numComp = 3, offset = {nrm_off}, }},
\t\tposition = {{ count = {len(pos_bytes)}, numComp = 3, offset = {pos_off}, }},
\t\tuv0 = {{ count = {len(uv_bytes)}, numComp = 2, offset = {uv_off}, }},
\t}},
}}
end
"""
    with open(os.path.join(msh_dir, msh_fn), "w", encoding="utf-8", newline="\n") as mf:
        mf.write(msh_lua)
    return msh_fn


# ---------------------------------------------------------------------------
# Export Delivery Drone Mk.I (PRESERVES Stage 1 physics envelope!)
# ---------------------------------------------------------------------------

def export_delivery_drone():
    blend_path = os.path.join(EXPORTS_DIR, "delivery_drone.blend")
    bpy.ops.wm.open_mainfile(filepath=blend_path)
    out_dir = os.path.join(CONTENT_DIR, "vehicle", "drone")
    msh_dir = os.path.join(out_dir, "msh")
    mat_dir = os.path.join(out_dir, "mat")
    ani_dir = os.path.join(out_dir, "ani")
    import shutil
    for d in (msh_dir, mat_dir, ani_dir):
        if os.path.isdir(d):
            shutil.rmtree(d)
    write_rotor_animations(ani_dir)

    exported_mats = {}
    children_lua = []
    total_tris = 0

    # Ensure mat_rubber.mtl exists for landing-gear bogie micro-meshes
    rubber_mat = bpy.data.materials.get("mat_rubber")
    if rubber_mat is not None:
        rubber_sname = safe_name(rubber_mat.name)
        exported_mats[rubber_sname] = write_mtl_and_textures(rubber_mat, mat_dir)
        gear_mtl = f"mat/{exported_mats[rubber_sname]}"
    else:
        gear_mtl = "mat/mat_rubber.mtl"

    # Real mesh nodes matching Stage 1 airVehicle.config (axles={"w2_rgt","w2_lft"}, wheels={"w1"}).
    # TF3 vehicle_util::GetAircraftInfo asserts mi.bogies.size() == 2; meshless nodes caused it to fail!
    # Rear bogie meshes sit hidden inside the rear rubber skid pads; front w1 is an invisible 8mm micro-box.
    gear_nodes = [
        ("w1",     ( 0.46,  0.00, 0.03), 0.004),
        ("w2_rgt", (-0.46, -0.56, 0.03), 0.010),
        ("w2_lft", (-0.46,  0.56, 0.03), 0.010),
    ]
    for gear_name, pos, half_sz in gear_nodes:
        gear_msh = write_micro_box_msh(msh_dir, gear_name, half_sz)
        total_tris += 12
        children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tmaterials = {{ "{gear_mtl}", }},
\t\t\t\t\t\t\tmesh = "msh/{gear_msh}",
\t\t\t\t\t\t\tname = "{gear_name}",
\t\t\t\t\t\t\ttransf = {fmt_transf_col_major(pos[0], pos[1], pos[2])},
\t\t\t\t\t\t}},""")

    for obj in sorted(bpy.data.objects, key=lambda x: x.name):
        if obj.type != "MESH" or obj.parent is None or obj.parent.name != "drone_root":
            continue
        # cargo_box_01 is now driven dynamically by TF3 native loadIndicator.cargoBay (hidden when empty)
        if obj.name == "cargo_box_01":
            continue
        msh_fn, used_mtls, tris = export_mesh_object(obj, msh_dir, obj.name, mat_dir, "mat/", exported_mats)
        total_tris += tris
        loc = obj.location
        rot_z = obj.rotation_euler.z

        if obj.name.startswith("rotor_"):
            idx = int(obj.name.split("_")[1])
            spin_ani = "ani/rotor_spin_cw.ani" if (idx % 2 == 1) else "ani/rotor_spin_ccw.ani"
            # Wrap in rotor_i_mount so rotor_i spins strictly in place around local +Z
            children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tname = "{obj.name}_mount",
\t\t\t\t\t\t\ttransf = {fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t\tchildren = {{
\t\t\t\t\t\t\t\t{{
\t\t\t\t\t\t\t\t\tanimations = {{
\t\t\t\t\t\t\t\t\t\tprops_off = {{ params = {{ id = "ani/rotor_idle.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t\t\t\tprops_on = {{ params = {{ id = "{spin_ani}", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\t\t\tmaterials = {fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\t\t\ttransf = {fmt_transf_col_major()},
\t\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t}},""")
        elif obj.name == "beaconlight":
            children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tanimations = {{
\t\t\t\t\t\t\t\tbeacon_lights = {{ params = {{ id = "::/vehicle/shared/ani/beacon_lights.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\tmaterials = {fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\ttransf = {fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t}},""")
        elif obj.name == "strobelight":
            children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tanimations = {{
\t\t\t\t\t\t\t\tstrobe_lights = {{ params = {{ id = "::/vehicle/shared/ani/strobe_lights.ani", }}, type = "FILE_REF", }},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\tmaterials = {fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\ttransf = {fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t}},""")
        else:
            children_lua.append(f"""\t\t\t\t\t\t{{
\t\t\t\t\t\t\tmaterials = {fmt_lua_list(used_mtls)},
\t\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\t\ttransf = {fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t\t}},""")

    # 1.25x visual scale: crisp visibility from aerial camera while fitting comfortably inside the 12m x 12m drop-off pad
    # CRITICAL: Stage 1 verified physics envelope (boundingInfo, collider, extent, airVehicle) stays UNCHANGED!
    mdl_txt = f"""function data()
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
\t\t\t\ttransf = {fmt_transf_col_major()},
\t\t\t\tchildren = {{
\t\t\t\t\t{{
\t\t\t\t\t\tname = "drone_root",
\t\t\t\t\t\t-- 0.50x ultra-compact visual scale; shifted -2.21m to align symmetric drone with kaman_k_max extent center
\t\t\t\t\t\ttransf = {fmt_transf_col_major(-2.21, 0.0, 0.0, 0.50)},
\t\t\t\t\t\tchildren = {{
{chr(10).join(children_lua)}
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
\t\t\tmaxThrust = 80000,
\t\t\ttimeToFullThrust = 3,
\t\t\ttopSpeed = 52.7778,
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
\t\t\tprice = 180000,
\t\t}},
\t\tdescription = {{
\t\t\tdescription = _("DRONE_VEHICLE_DESCRIPTION"),
\t\t\tname = _("DRONE_VEHICLE_NAME"),
\t\t}},
\t\temissions = {{
\t\t\tnoise = {{ score = 8, }},
\t\t\tpollution = {{ score = 0, }},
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
\t\tloadIndicator = {{
\t\t\tconfigs = {{
\t\t\t\tbay_0 = {{
\t\t\t\t\tcargoBay = {{
\t\t\t\t\t\tbbMax = {{ 0.45, 0.32, 0.52, }},
\t\t\t\t\t\tbbMin = {{ -0.45, -0.32, 0.13, }},
\t\t\t\t\t\tcapacity = 12,
\t\t\t\t\t\tcargoFormats = {{ "SMALL", }},
\t\t\t\t\t\tchildId = "drone_root",
\t\t\t\t\t\tgridSize = {{ }},
\t\t\t\t\t\tsizePolicy = "BEST_FIT",
\t\t\t\t\t\ttype = "DISCRETE",
\t\t\t\t\t}},
\t\t\t\t}},
\t\t\t}},
\t\t\tslots = {{ }},
\t\t}},
\t\tmaintenance = {{
\t\t\tlifespan = 25000,
\t\t\trunningCosts = 15000,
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
\t\t\t\t\t\t\t\tcapacity = 12,
\t\t\t\t\t\t\t\tcargoTypeSet = {{
\t\t\t\t\t\t\t\t\tcargoClassesExcluded = {{ }},
\t\t\t\t\t\t\t\t\tcargoClassesIncluded = {{ "GOODS", }},
\t\t\t\t\t\t\t\t\tcargoTypesExcluded = {{ }},
\t\t\t\t\t\t\t\t\tcargoTypesIncluded = {{ }},
\t\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\t\tloadIndicator = "bay_0",
\t\t\t\t\t\t\t\tseats = {{ }},
\t\t\t\t\t\t\t}},
\t\t\t\t\t\t\ttoHide = {{ }},
\t\t\t\t\t\t}},
\t\t\t\t\t}},
\t\t\t\t}},
\t\t\t}},
\t\t\tengineTransportModes = {{ "HELICOPTER", }},
\t\t\tfilterTags = {{ "drone", }},
\t\t\tloadSpeed = 4,
\t\t\ttransportModes = {{ "HELICOPTER", }},
\t\t}},
\t}},
\tversion = 2,
}}
end
"""
    mdl_path = os.path.join(out_dir, "delivery_drone.mdl")
    with open(mdl_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(mdl_txt)
    print(f"[OK] delivery_drone.mdl ({total_tris} tris, {len(exported_mats)} mats)")


# ---------------------------------------------------------------------------
# Export static station sub-models sharing stations/drone/models/{msh,mat}
# ---------------------------------------------------------------------------

def export_static_mdl(blend_file, mdl_name, include_names, models_root, exported_mats, per_obj_scale=None, default_scale=None):
    bpy.ops.wm.open_mainfile(filepath=os.path.join(EXPORTS_DIR, blend_file))
    msh_dir = os.path.join(models_root, "msh")
    mat_dir = os.path.join(models_root, "mat")

    children_lua = []
    min_pt = [1e9, 1e9, 1e9]
    max_pt = [-1e9, -1e9, -1e9]
    total_tris = 0

    for obj in sorted(bpy.data.objects, key=lambda x: x.name):
        if obj.type != "MESH" or obj.name.startswith("_render"):
            continue
        if include_names is not None and obj.name not in include_names:
            continue
        sc_info = (per_obj_scale or {}).get(obj.name, default_scale)
        scale_xyz, scale_pivot = (sc_info if sc_info else (None, (0.0, 0.0, 0.0)))
        msh_fn, used_mtls, tris = export_mesh_object(
            obj, msh_dir, obj.name, mat_dir, "mat/", exported_mats,
            scale_xyz=scale_xyz, scale_pivot=scale_pivot,
        )
        total_tris += tris
        loc = obj.location
        rot_z = obj.rotation_euler.z
        children_lua.append(f"""\t\t\t\t\t{{
\t\t\t\t\t\tmaterials = {fmt_lua_list(used_mtls)},
\t\t\t\t\t\tmesh = "msh/{msh_fn}",
\t\t\t\t\t\tname = "{obj.name}",
\t\t\t\t\t\ttransf = {fmt_transf_col_major(loc.x, loc.y, loc.z, 1.0, rot_z)},
\t\t\t\t\t}},""")
        import mathutils
        sx, sy, sz = scale_xyz if scale_xyz else (1.0, 1.0, 1.0)
        px, py, pz = scale_pivot
        for corner in obj.bound_box:
            p = obj.matrix_world @ mathutils.Vector(corner)
            ps = [px + (p[0] - px) * sx, py + (p[1] - py) * sy, pz + (p[2] - pz) * sz]
            for i in range(3):
                min_pt[i] = min(min_pt[i], ps[i])
                max_pt[i] = max(max_pt[i], ps[i])

    he = [(max_pt[i] - min_pt[i]) * 0.5 for i in range(3)]
    ctr = [(max_pt[i] + min_pt[i]) * 0.5 for i in range(3)]

    mdl_txt = f"""function data()
return {{
\tboundingInfo = {{
\t\tbbMax = {{ {max_pt[0]:.4f}, {max_pt[1]:.4f}, {max_pt[2]:.4f}, }},
\t\tbbMin = {{ {min_pt[0]:.4f}, {min_pt[1]:.4f}, {min_pt[2]:.4f}, }},
\t}},
\tcollider = {{
\t\tparams = {{
\t\t\thalfExtents = {{ {max(0.1, he[0]):.4f}, {max(0.1, he[1]):.4f}, {max(0.1, he[2]):.4f}, }},
\t\t}},
\t\ttransf = {fmt_transf_col_major(ctr[0], ctr[1], ctr[2])},
\t\ttype = "BOX",
\t}},
\tlods = {{
\t\t{{
\t\t\tnode = {{
\t\t\t\tname = "RootNode",
\t\t\t\ttransf = {fmt_transf_col_major()},
\t\t\t\tchildren = {{
{chr(10).join(children_lua)}
\t\t\t\t}},
\t\t\t}},
\t\t\tvisibleFrom = 0,
\t\t\tvisibleTo = 3500,
\t\t}},
\t}},
\tmetadata = {{ }},
\tversion = 2,
}}
end
"""
    mdl_path = os.path.join(models_root, f"{mdl_name}.mdl")
    with open(mdl_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(mdl_txt)
    print(f"[OK] {mdl_name}.mdl ({total_tris} tris, min={[round(v,2) for v in min_pt]}, max={[round(v,2) for v in max_pt]})")


def main():
    import sys
    if "--stations-only" not in sys.argv:
        import build_drone_variants
        build_drone_variants.main()
    if "--drone-only" in sys.argv:
        print("DONE! (--drone-only: skipped station models)")
        return

    st_models = os.path.join(CONTENT_DIR, "stations", "drone", "models")
    # Clean stale generated files inside stations/drone/models to avoid orphans
    if os.path.isdir(st_models):
        import shutil
        shutil.rmtree(st_models)
    os.makedirs(st_models, exist_ok=True)

    exported_mats = {}
    # Compact 8m x 8m urban drop-off pad (0.6667x X/Y, 0.85x Z)
    dropoff_scale = ((8.0 / 12.0, 8.0 / 12.0, 0.85), (0.0, 0.0, 0.0))
    export_static_mdl(
        "drone_dropoff.blend",
        "drone_dropoff_pad",
        {"dropoff_apron", "dropoff_landing_pad", "dropoff_parcel_locker", "dropoff_infrastructure"},
        st_models,
        exported_mats,
        default_scale=dropoff_scale,
    )
    export_static_mdl(
        "drone_dropoff.blend",
        "drone_dropoff_maint",
        {"dropoff_maintenance_kiosk"},
        st_models,
        exported_mats,
        default_scale=dropoff_scale,
    )
    # Ultra-compact 8m x 8m flush-tiling expansion pad module (0.50x X/Y, 0.75x Z)
    export_static_mdl(
        "drone_pad_module.blend",
        "drone_pad_module",
        None,
        st_models,
        exported_mats,
        default_scale=((0.50, 0.50, 0.75), (0.0, 0.0, 0.0)),
    )
    export_static_mdl(
        "drone_hub.blend",
        "drone_hub_hangar",
        {"hub_hangar"},
        st_models,
        exported_mats,
    )
    # Keep hub buildings 38m x 32m full-size; shrink only the landing pad circle (13.8m -> 7.6m) around (-9, 1)
    export_static_mdl(
        "drone_hub.blend",
        "drone_hub_station",
        {"hub_apron", "hub_landing_pad", "hub_cargo_staging", "hub_infrastructure"},
        st_models,
        exported_mats,
        per_obj_scale={"hub_landing_pad": ((0.55, 0.55, 1.0), (-9.0, 1.0, 0.0))},
    )
    print(f"DONE! Total shared station materials: {len(exported_mats)}")


if __name__ == "__main__":
    main()
