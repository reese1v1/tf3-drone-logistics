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
# Color / DDS helpers (DXT1 / DXT5 / BC5_UNORM ATI2 with full mipmap chain, pure numpy)
# ---------------------------------------------------------------------------

# Pure flat ground/inlay materials safe for TF3 polygon_offset (from @geometry-fixer #21).
# Do NOT add materials shared with 3D vertical geometry (e.g. mat_white_mark, mat_cyan_paint,
# mat_asphalt_dark, mat_metal_dark, mat_cyan_emissive).
POLYGON_OFFSET_MATERIALS = frozenset({
    "mat_amber_paint_flat",
    "mat_joint_groove",
    "mat_coil_strip_standby",
    "mat_coil_strip_standby_cyan",
    "mat_copper_coil",
    "mat_gold_contact",
    "mat_pad_ring_standby",
})

POLYGON_OFFSET_BLOCK = """\t\tpolygon_offset = {
\t\t\tfragmentProperties = {
\t\t\t\t{
\t\t\t\t\tfactor = -2,
\t\t\t\t\tforceDepthWrite = true,
\t\t\t\t\tunits = -1.1,
\t\t\t\t},
\t\t\t},
\t\t},
"""


def is_station_export_path(path):
    """Auto-detect station exports (Option A PBR + tangents + BC5) while leaving vehicle exports untouched."""
    norm = os.path.normpath(str(path)).replace("\\", "/").lower()
    return "/stations/" in norm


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


def encode_bc4_channel_blocks(ch_u8):
    """Encode (H, W) uint8 single-channel image into D3D BC4_UNORM 8-byte blocks."""
    arr = pad_to_mult4(ch_u8[..., None])[..., 0]
    h, w = arr.shape
    bh, bw = h // 4, w // 4
    blocks = arr.reshape(bh, 4, bw, 4).transpose(0, 2, 1, 3).reshape(bh * bw, 16).astype(np.float32)

    r0_f = np.max(blocks, axis=1)
    r1_f = np.min(blocks, axis=1)
    r0_u8 = np.clip(np.round(r0_f), 0, 255).astype(np.uint8)
    r1_u8 = np.clip(np.round(r1_f), 0, 255).astype(np.uint8)
    equal = r0_u8 == r1_u8

    # 8-value interpolation palette (used when r0 > r1; equal blocks emit index 0 = exact r0 in both modes)
    p0 = r0_u8.astype(np.float32)
    p1 = r1_u8.astype(np.float32)
    pal = np.stack([
        p0,
        p1,
        (6.0 * p0 + 1.0 * p1) / 7.0,
        (5.0 * p0 + 2.0 * p1) / 7.0,
        (4.0 * p0 + 3.0 * p1) / 7.0,
        (3.0 * p0 + 4.0 * p1) / 7.0,
        (2.0 * p0 + 5.0 * p1) / 7.0,
        (1.0 * p0 + 6.0 * p1) / 7.0,
    ], axis=1)  # (N, 8)

    diff = np.abs(blocks[:, :, None] - pal[:, None, :])  # (N, 16, 8)
    best = np.argmin(diff, axis=-1).astype(np.uint64)    # (N, 16), 3 bits each
    best[equal] = 0

    shifts = (np.arange(16, dtype=np.uint64) * np.uint64(3))[None, :]
    idx_bits = np.bitwise_or.reduce(best << shifts, axis=1)  # lower 48 bits used
    idx_bytes = idx_bits.astype("<u8").view(np.uint8).reshape(bh * bw, 8)[:, :6]

    out = np.empty((bh * bw, 8), dtype=np.uint8)
    out[:, 0] = r0_u8
    out[:, 1] = r1_u8
    out[:, 2:8] = idx_bytes
    return out


def encode_bc5_blocks(rg_u8):
    """Encode (H, W, 2) uint8 image (R=normal.x, G=normal.y) into BC5_UNORM (ATI2) 16-byte blocks."""
    r_blocks = encode_bc4_channel_blocks(rg_u8[..., 0])
    g_blocks = encode_bc4_channel_blocks(rg_u8[..., 1])
    out = np.empty((r_blocks.shape[0], 16), dtype=np.uint8)
    out[:, 0:8] = r_blocks
    out[:, 8:16] = g_blocks
    return out.tobytes()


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


def downsample_2x_normal(nrm_f32):
    """Downsample unit-length tangent-space normal map (H, W, 3) float32 and renormalize."""
    h, w, ch = nrm_f32.shape
    nh = max(1, h // 2)
    nw = max(1, w // 2)
    src = nrm_f32[: nh * 2 if h >= 2 else 1, : nw * 2 if w >= 2 else 1]
    if h >= 2 and w >= 2:
        src = src.reshape(nh, 2, nw, 2, ch).mean(axis=(1, 3))
    elif h >= 2:
        src = src.reshape(nh, 2, 1, ch).mean(axis=1)
    elif w >= 2:
        src = src.reshape(1, nw, 2, ch).mean(axis=2)
    lens = np.linalg.norm(src, axis=-1, keepdims=True)
    safe = lens > 1e-6
    out = np.where(safe, src / np.maximum(lens, 1e-6), np.array([0.0, 0.0, 1.0], dtype=np.float32))
    return out.astype(np.float32)


def normal_f32_to_rg_u8(nrm_f32):
    """Pack float32 unit normals [-1, 1] -> uint8 [0, 255] RG with neutral 0.0 -> 128."""
    rg = np.clip(np.round(nrm_f32[..., :2] * 127.0 + 128.0), 0, 255).astype(np.uint8)
    return rg


def _build_dds_header(w, h, mip_count, linear_size, fourcc):
    """Build exact 128-byte vanilla TF3 DDS header (dwFlags=0xa1007, dwDepth=1, dwCaps=0x401008)."""
    dw_flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000  # 0xa1007: CAPS|HEIGHT|WIDTH|PF|MIPMAPCOUNT|LINEARSIZE
    dw_caps = 0x8 | 0x1000 | 0x400000                       # 0x401008: COMPLEX|TEXTURE|MIPMAP
    header = struct.pack(
        "<4sIIIIIII44sII4sIIIIIIIIII",
        b"DDS ",
        124,
        dw_flags,
        h,
        w,
        linear_size,
        1,          # dwDepth = 1 (matches vanilla TF3 #18)
        mip_count,
        b"\x00" * 44,
        32,         # pfSize
        0x4,        # DDPF_FOURCC
        fourcc,
        0, 0, 0, 0, 0,
        dw_caps,
        0, 0, 0, 0,
    )
    assert len(header) == 128
    return header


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

    fourcc = b"DXT5" if is_dxt5 else b"DXT1"
    header = _build_dds_header(w, h, len(mips), len(mips[0]), fourcc)
    with open(path, "wb") as f:
        f.write(header)
        for m in mips:
            f.write(m)


def write_dds_bc5(path, nrm_f32):
    """Write BC5_UNORM (dwFourCC=b'ATI2') normal map DDS with renormalized full mipmap chain."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w = nrm_f32.shape[:2]
    if w < 64 or h < 64:
        nw, nh = max(64, w), max(64, h)
        nrm_f32 = np.tile(nrm_f32, ((nh + h - 1) // h, (nw + w - 1) // w, 1))[:nh, :nw]
        h, w = nrm_f32.shape[:2]
    assert (w & (w - 1)) == 0 and (h & (h - 1)) == 0, f"Normal map not power-of-2: {w}x{h} for {path}"

    mips = []
    cur = nrm_f32.astype(np.float32)
    while True:
        mips.append(encode_bc5_blocks(normal_f32_to_rg_u8(cur)))
        if cur.shape[0] == 1 and cur.shape[1] == 1:
            break
        cur = downsample_2x_normal(cur)

    header = _build_dds_header(w, h, len(mips), len(mips[0]), b"ATI2")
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
# Procedural tileable PBR texture generator (pure numpy, Option A stations)
# ---------------------------------------------------------------------------

def _mat_seed(name):
    import zlib
    return zlib.crc32(name.encode("utf-8")) & 0xFFFFFFFF


def _tileable_noise(h, w, fy, fx, rng):
    """100% seamless periodic value noise with quintic smoothstep interpolation."""
    grid = rng.random((fy, fx), dtype=np.float32)
    ys = (np.arange(h, dtype=np.float32) / h) * fy
    xs = (np.arange(w, dtype=np.float32) / w) * fx
    y0 = np.floor(ys).astype(np.int32) % fy
    x0 = np.floor(xs).astype(np.int32) % fx
    y1 = (y0 + 1) % fy
    x1 = (x0 + 1) % fx
    fy_f = ys - np.floor(ys)
    fx_f = xs - np.floor(xs)
    wy = fy_f * fy_f * fy_f * (fy_f * (fy_f * 6.0 - 15.0) + 10.0)
    wx = fx_f * fx_f * fx_f * (fx_f * (fx_f * 6.0 - 15.0) + 10.0)
    a = grid[y0[:, None], x0[None, :]]
    b = grid[y0[:, None], x1[None, :]]
    c = grid[y1[:, None], x0[None, :]]
    d = grid[y1[:, None], x1[None, :]]
    top = a + (b - a) * wx[None, :]
    bot = c + (d - c) * wx[None, :]
    return top + (bot - top) * wy[:, None]


def _tileable_fbm(h, w, base_fy, base_fx, octaves, rng, persistence=0.5):
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    fy, fx = base_fy, base_fx
    for _ in range(octaves):
        if fy > h or fx > w:
            break
        acc += amp * _tileable_noise(h, w, max(1, int(fy)), max(1, int(fx)), rng)
        norm += amp
        amp *= persistence
        fy *= 2
        fx *= 2
    return acc / max(norm, 1e-6)


def _tileable_panel_grid(h, w, rows, cols, seam_px=3.0, bevel_px=4.0, rng=None):
    """Return (seam_mask [0..1], bevel_height [0..1], cell_tint [-1..1]) for periodic rectangular panels."""
    ys = np.arange(h, dtype=np.float32)
    xs = np.arange(w, dtype=np.float32)
    cell_h = h / float(rows) if rows > 0 else float(h)
    cell_w = w / float(cols) if cols > 0 else float(w)

    if rows > 0:
        ry = np.mod(ys, cell_h)
        dy = np.minimum(ry, cell_h - ry)
    else:
        dy = np.full(h, 1e6, dtype=np.float32)
    if cols > 0:
        rx = np.mod(xs, cell_w)
        dx = np.minimum(rx, cell_w - rx)
    else:
        dx = np.full(w, 1e6, dtype=np.float32)

    d = np.minimum(dy[:, None], dx[None, :])
    half_seam = seam_px * 0.5
    t_bevel = np.clip((d - half_seam) / max(bevel_px, 1e-3), 0.0, 1.0)
    bevel_h = t_bevel * t_bevel * (3.0 - 2.0 * t_bevel)
    seam_mask = 1.0 - bevel_h

    rr = max(1, rows)
    cc = max(1, cols)
    if rng is not None:
        ct = rng.uniform(-1.0, 1.0, size=(rr, cc)).astype(np.float32)
    else:
        ct = np.zeros((rr, cc), dtype=np.float32)
    iy = np.floor(ys / cell_h).astype(np.int32) % rr if rows > 0 else np.zeros(h, dtype=np.int32)
    ix = np.floor(xs / cell_w).astype(np.int32) % cc if cols > 0 else np.zeros(w, dtype=np.int32)
    cell_tint = ct[iy[:, None], ix[None, :]]
    return seam_mask, bevel_h, cell_tint


def height_to_normal(height, strength=1.0):
    """Convert periodic height field H[row, col] (DDS top-left layout) to unit tangent-space normals.

    Derivation matching export_to_tf3.py UV convention:
      - Exported mesh UVs store tv = 1.0 - v, so +u goes +col (right) and +tv goes +row (down).
      - Tangents are computed against exported (u, tv), giving T ≈ +dP/du and
        B = cross(N, T)*w ≈ +dP/dtv (matching vanilla TF3 #18 heliport_hangar_lod0.msh).
      - For surface S(u, tv) = P(u, tv) + H(u, tv)*N:
          dS/du  = T + (dH/du)*N
          dS/dtv = B + (dH/dtv)*N
        Normal N_s ∝ (-dH/du)*T + (-dH/dtv)*B + N.
      - Thus nx = -dH/dcol * strength, ny = -dH/drow * strength, nz = 1.0 (normalized).
    """
    h = height.astype(np.float32)
    dh_du = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5
    dh_dv = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * 0.5
    nx = -dh_du * strength
    ny = -dh_dv * strength
    nz = np.ones_like(h)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    return np.stack([nx * inv_l, ny * inv_l, nz * inv_l], axis=-1).astype(np.float32)


# Physical repeat scale (meters per tile) for station box-projected UVs
STATION_UV_SCALE = {
    "mat_concrete_light": 0.25,     # 4.0m tile (2x2 poured 2m slabs)
    "mat_concrete_curb": 0.35,      # ~2.85m tile
    "mat_asphalt_pad": 0.25,        # 4.0m tile
    "mat_asphalt_dark": 0.25,       # 4.0m tile
    "mat_metal_light": 1.0 / 3.0,   # 3.0m architectural cladding tile
    "mat_metal_dark": 1.0 / 3.0,    # 3.0m cladding tile
    "mat_slate_panel": 1.0 / 3.0,   # 3.0m ribbed wall tile
    "mat_slate_frame": 0.4,         # 2.5m frame tile
    "mat_cabinet_slate": 0.45,      # ~2.2m cabinet steel tile
    "mat_battery_pack_body": 0.625, # 1.6m molded rib tile
    "mat_solar_panel": 0.5,         # 2.0m photovoltaic grid
    "mat_wood_pallet": 0.625,       # 1.6m pallet plank tile
    "mat_crate_warm": 0.625,        # 1.6m crate tile
    "mat_crate_blue": 0.625,
    "mat_crate_orange": 0.625,
    "mat_tire_rubber": 0.8,
    "mat_conduit_cable": 1.0,
    "mat_windsock_orange": 1.0,
    "mat_windsock_white": 1.0,
    "mat_glass_window": 0.3333,     # 3.0m curtain-wall mullion grid
    "mat_copper_coil": 0.5,
    "mat_gold_contact": 1.0,
    "mat_coil_strip_standby": 0.75,
    "mat_coil_strip_standby_cyan": 0.75,
    "mat_pad_ring_standby": 0.5,
    "mat_joint_groove": 0.5,
    "mat_amber_paint_flat": 0.5,
    "mat_amber_safety": 0.5,
    "mat_cyan_paint": 0.5,
    "mat_white_mark": 0.5,
}

# Material recipe table: (recipe_kind, resolution)
STATION_PBR_RECIPES = {
    "mat_concrete_light": ("concrete", 1024),
    "mat_concrete_curb": ("concrete_curb", 512),
    "mat_asphalt_pad": ("asphalt", 1024),
    "mat_asphalt_dark": ("asphalt_dark", 1024),
    "mat_metal_light": ("cladding_light", 1024),
    "mat_metal_dark": ("cladding_dark", 1024),
    "mat_metal_silver": ("brushed_metal", 512),
    "mat_arm_aluminum": ("brushed_metal", 512),
    "mat_slate_frame": ("powder_coat", 512),
    "mat_slate_panel": ("ribbed_panel", 512),
    "mat_cabinet_slate": ("cabinet_metal", 512),
    "mat_battery_pack_body": ("battery_body", 512),
    "mat_solar_panel": ("solar_panel", 512),
    "mat_wood_pallet": ("wood_pallet", 512),
    "mat_crate_warm": ("crate_wood", 512),
    "mat_crate_blue": ("crate_polymer", 512),
    "mat_crate_orange": ("crate_polymer", 512),
    "mat_tire_rubber": ("rubber", 512),
    "mat_conduit_cable": ("conduit", 512),
    "mat_windsock_orange": ("fabric", 512),
    "mat_windsock_white": ("fabric", 512),
    "mat_amber_paint_flat": ("painted_ground", 512),
    "mat_amber_safety": ("powder_coat", 512),
    "mat_cyan_paint": ("painted_fascia", 512),
    "mat_white_mark": ("painted_ground", 512),
    "mat_joint_groove": ("joint_groove", 512),
    "mat_copper_coil": ("copper_coil", 512),
    "mat_gold_contact": ("gold_contact", 512),
    "mat_coil_strip_standby": ("coil_standby", 512),
    "mat_coil_strip_standby_cyan": ("coil_standby", 512),
    "mat_pad_ring_standby": ("brushed_metal", 512),
    "mat_glass_window": ("window_glass", 512),
}


def generate_station_pbr_maps(sname, base_lin, metallic, roughness):
    """Generate seamless tileable (alb_srgb_u8, mga_u8, nrm_f32) for opaque station materials.

    Aesthetic: sleek modern hi-tech electric drone hub with moderate weathering
    (subtle expansion/panel seams, aggregate/brushed/wood micro-relief, mild grime & seam AO).
    Returns None if the material should stay un-textured.
    """
    spec = STATION_PBR_RECIPES.get(sname)
    if spec is None:
        return None
    kind, sz = spec
    h = w = sz
    rng = np.random.default_rng(_mat_seed(sname))
    base = np.array(base_lin, dtype=np.float32).reshape(1, 1, 3)

    alb_lin = np.broadcast_to(base, (h, w, 3)).copy()
    met = np.full((h, w), float(metallic), dtype=np.float32)
    rgh = np.full((h, w), float(roughness), dtype=np.float32)
    ao = np.ones((h, w), dtype=np.float32)
    height = np.zeros((h, w), dtype=np.float32)
    nrm_strength = 1.6

    if kind in ("concrete", "concrete_curb"):
        is_curb = kind == "concrete_curb"
        n_broad = _tileable_fbm(h, w, 4, 4, 4, rng, 0.55)
        n_med = _tileable_fbm(h, w, 16, 16, 3, rng, 0.55)
        n_fine = rng.random((h, w), dtype=np.float32)
        rows, cols = (1, 4) if is_curb else (2, 2)
        seam, bevel_h, ctint = _tileable_panel_grid(
            h, w, rows, cols, seam_px=4.0 if not is_curb else 5.0, bevel_px=6.0, rng=rng
        )
        # Subtle mineral aggregate & light rain/oil mottling (moderate weathering)
        grime = np.clip((0.5 - n_broad) * 1.4, 0.0, 1.0)
        speck = (n_fine - 0.5) * (0.09 if is_curb else 0.06)
        lum_mod = 1.0 + ctint * 0.035 + (n_broad - 0.5) * 0.11 + (n_med - 0.5) * 0.06 + speck
        # Mild warm dust/rain tint inside grime patches and seams
        grime_tint = np.array([0.84, 0.82, 0.78], dtype=np.float32).reshape(1, 1, 3)
        alb_lin = alb_lin * lum_mod[..., None]
        alb_lin = alb_lin * (1.0 - grime[..., None] * 0.10) + (alb_lin * grime_tint) * (grime[..., None] * 0.10)
        alb_lin *= (1.0 - seam[..., None] * 0.36)
        rgh = np.clip((0.76 if is_curb else 0.72) + (n_broad - 0.5) * 0.14 + (n_med - 0.5) * 0.08 + seam * 0.14, 0.55, 0.96)
        met *= 0.0
        ao = np.clip(1.0 - seam * 0.24 - grime * 0.07 - (1.0 - n_med) * 0.05, 0.65, 1.0)
        height = bevel_h * 0.75 + n_med * 0.18 + n_fine * (0.12 if is_curb else 0.07)
        nrm_strength = 2.6 if is_curb else 2.1

    elif kind in ("asphalt", "asphalt_dark"):
        dark = kind == "asphalt_dark"
        n_broad = _tileable_fbm(h, w, 4, 4, 4, rng, 0.55)
        n_med = _tileable_fbm(h, w, 32, 32, 3, rng, 0.6)
        n_agg = rng.random((h, w), dtype=np.float32)
        n_agg2 = _tileable_noise(h, w, h // 2, w // 2, rng)
        # Subtle brighter limestone flecks in dark bitumen
        fleck = np.clip((n_agg - 0.84) * 5.0, 0.0, 1.0)
        wear = np.clip((n_broad - 0.52) * 2.0, 0.0, 1.0)
        lum_mod = 1.0 + (n_broad - 0.5) * 0.16 + (n_med - 0.5) * 0.14 + (n_agg - 0.5) * 0.18
        alb_lin = alb_lin * lum_mod[..., None] + fleck[..., None] * (0.018 if dark else 0.032)
        # Faint rotor-wash / dust ring mottling on lighter pad asphalt
        if not dark:
            alb_lin *= (1.0 - wear[..., None] * 0.05)
        rgh = np.clip((0.78 if dark else 0.74) + (n_med - 0.5) * 0.16 + (n_agg2 - 0.5) * 0.10 - wear * 0.08, 0.56, 0.96)
        met *= 0.0
        ao = np.clip(0.92 + (n_med - 0.5) * 0.14 + (n_agg - 0.5) * 0.08 - (0.5 - n_broad).clip(0, 1) * 0.08, 0.74, 1.0)
        height = n_med * 0.30 + n_agg2 * 0.40 + n_agg * 0.35
        nrm_strength = 2.8 if not dark else 2.2

    elif kind in ("cladding_light", "cladding_dark"):
        is_dark = kind == "cladding_dark"
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        # Horizontal architectural cladding panels + fine vertical brushed grain
        seam, bevel_h, ctint = _tileable_panel_grid(h, w, 4, 2, seam_px=3.5, bevel_px=4.5, rng=rng)
        brush = _tileable_fbm(h, w, 8, 128, 2, rng, 0.5)
        # Faint vertical rain streak weathering near horizontal seams
        ys = np.arange(h, dtype=np.float32) / h
        panel_v = np.mod(ys * 4.0, 1.0)[:, None]
        streak_noise = _tileable_fbm(h, w, 2, 48, 2, rng, 0.5)
        streak = np.clip((1.0 - panel_v * 2.4), 0.0, 1.0) * np.clip(streak_noise - 0.42, 0.0, 1.0) * 1.4
        lum_mod = 1.0 + ctint * 0.032 + (n_broad - 0.5) * 0.06 + (brush - 0.5) * 0.035 - streak * (0.09 if not is_dark else 0.07)
        alb_lin = alb_lin * lum_mod[..., None]
        alb_lin *= (1.0 - seam[..., None] * 0.32)
        base_met = max(metallic, 0.48 if is_dark else 0.36)
        met = np.clip(base_met + ctint * 0.04 - streak * 0.14 - seam * 0.20, 0.0, 1.0)
        base_rgh = np.clip(roughness, 0.30, 0.52)
        rgh = np.clip(base_rgh + (n_broad - 0.5) * 0.08 + (brush - 0.5) * 0.05 + streak * 0.16 + seam * 0.22, 0.22, 0.85)
        ao = np.clip(1.0 - seam * 0.26 - streak * 0.06, 0.68, 1.0)
        height = bevel_h * 0.80 + brush * 0.08 + n_broad * 0.05
        nrm_strength = 2.4

    elif kind == "ribbed_panel":
        # Vertical standing-seam corrugation + horizontal break seam
        xs = np.arange(w, dtype=np.float32) / w
        ribs = 0.5 + 0.5 * np.cos(xs * (2.0 * math.pi * 12.0))[None, :]
        rib_profile = np.clip((ribs - 0.25) / 0.5, 0.0, 1.0)
        rib_profile = rib_profile * rib_profile * (3.0 - 2.0 * rib_profile)
        seam, bevel_h, ctint = _tileable_panel_grid(h, w, 2, 0, seam_px=3.0, bevel_px=3.5, rng=rng)
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        alb_lin = alb_lin * (1.0 + ctint * 0.025 + (n_broad - 0.5) * 0.07 + (rib_profile - 0.5) * 0.05)[..., None]
        alb_lin *= (1.0 - seam[..., None] * 0.30)
        met = np.clip(max(metallic, 0.45) - seam * 0.18, 0.0, 1.0)
        rgh = np.clip(roughness + (n_broad - 0.5) * 0.08 + (1.0 - rib_profile) * 0.06 + seam * 0.18, 0.25, 0.88)
        ao = np.clip(0.84 + rib_profile * 0.16 - seam * 0.22, 0.64, 1.0)
        height = rib_profile * 0.72 * (0.35 + 0.65 * bevel_h) + n_broad * 0.05
        nrm_strength = 3.0

    elif kind == "brushed_metal":
        brush = _tileable_fbm(h, w, 6, 128, 3, rng, 0.55)
        n_broad = _tileable_fbm(h, w, 4, 4, 2, rng, 0.5)
        seam, bevel_h, _ = _tileable_panel_grid(h, w, 2, 2, seam_px=2.0, bevel_px=2.5, rng=rng)
        alb_lin = alb_lin * (1.0 + (brush - 0.5) * 0.07 + (n_broad - 0.5) * 0.05)[..., None]
        alb_lin *= (1.0 - seam[..., None] * 0.22)
        met = np.clip(max(metallic, 0.72) + (brush - 0.5) * 0.08 - seam * 0.20, 0.0, 1.0)
        rgh = np.clip(roughness + (brush - 0.5) * 0.10 + (n_broad - 0.5) * 0.06 + seam * 0.18, 0.14, 0.75)
        ao = np.clip(1.0 - seam * 0.20, 0.76, 1.0)
        height = bevel_h * 0.55 + brush * 0.22
        nrm_strength = 1.8

    elif kind == "cabinet_metal":
        seam, bevel_h, ctint = _tileable_panel_grid(h, w, 2, 2, seam_px=3.0, bevel_px=4.0, rng=rng)
        peel = _tileable_fbm(h, w, 64, 64, 2, rng, 0.5)
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        # Subtle ventilation louver bands on upper-middle strip of each panel
        ys = np.mod(np.arange(h, dtype=np.float32) / (h * 0.5), 1.0)[:, None]
        xs = np.mod(np.arange(w, dtype=np.float32) / (w * 0.5), 1.0)[None, :]
        in_louver = (xs > 0.18) & (xs < 0.82) & (ys > 0.14) & (ys < 0.30)
        louver_wave = np.where(in_louver, 0.5 + 0.5 * np.sin(ys * (2.0 * math.pi * 24.0)), 1.0).astype(np.float32)
        alb_lin = alb_lin * (1.0 + ctint * 0.028 + (n_broad - 0.5) * 0.06)[..., None]
        alb_lin *= (1.0 - seam[..., None] * 0.34) * (0.86 + 0.14 * louver_wave[..., None])
        met = np.clip(max(metallic, 0.38) - seam * 0.18, 0.0, 1.0)
        rgh = np.clip(roughness + (peel - 0.5) * 0.08 + (n_broad - 0.5) * 0.07 + seam * 0.20, 0.26, 0.88)
        ao = np.clip(1.0 - seam * 0.24 - (1.0 - louver_wave) * 0.16, 0.62, 1.0)
        height = bevel_h * 0.72 + louver_wave * 0.22 + peel * 0.06
        nrm_strength = 2.6

    elif kind == "battery_body":
        ys = np.arange(h, dtype=np.float32) / h
        ribs = 0.5 + 0.5 * np.cos(ys * (2.0 * math.pi * 16.0))[:, None]
        peel = _tileable_fbm(h, w, 64, 64, 2, rng, 0.5)
        seam, bevel_h, _ = _tileable_panel_grid(h, w, 2, 2, seam_px=2.5, bevel_px=3.0, rng=rng)
        alb_lin = alb_lin * (1.0 + (ribs - 0.5) * 0.05 + (peel - 0.5) * 0.04)[..., None]
        alb_lin *= (1.0 - seam[..., None] * 0.28)
        met = np.clip(metallic + (ribs - 0.5) * 0.04, 0.0, 1.0)
        rgh = np.clip(roughness + (peel - 0.5) * 0.09 + (1.0 - ribs) * 0.06, 0.24, 0.82)
        ao = np.clip(0.86 + ribs * 0.14 - seam * 0.20, 0.66, 1.0)
        height = bevel_h * 0.55 + ribs * 0.35 + peel * 0.10
        nrm_strength = 2.4

    elif kind == "powder_coat":
        peel = _tileable_fbm(h, w, 64, 64, 2, rng, 0.5)
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        alb_lin = alb_lin * (1.0 + (n_broad - 0.5) * 0.07 + (peel - 0.5) * 0.03)[..., None]
        rgh = np.clip(roughness + (peel - 0.5) * 0.09 + (n_broad - 0.5) * 0.08, 0.26, 0.82)
        ao = np.clip(0.95 + (n_broad - 0.5) * 0.08, 0.84, 1.0)
        height = peel * 0.60 + n_broad * 0.20
        nrm_strength = 1.4

    elif kind == "solar_panel":
        # Crisp photovoltaic cell grid with silver busbars & slight cell-to-cell blue-slate shift
        seam, bevel_h, ctint = _tileable_panel_grid(h, w, 4, 4, seam_px=5.0, bevel_px=2.5, rng=rng)
        # Fine thin silver collector busbars across cells
        xs = np.mod(np.arange(w, dtype=np.float32) * (4.0 / w), 1.0)[None, :]
        ys = np.mod(np.arange(h, dtype=np.float32) * (4.0 / h), 1.0)[:, None]
        busbar = ((np.abs(xs - 0.25) < 0.012) | (np.abs(xs - 0.75) < 0.012)).astype(np.float32)
        finger = (np.abs(np.mod(ys * 8.0, 1.0) - 0.5) < 0.03).astype(np.float32) * 0.35
        grid_metal = np.clip(busbar + finger, 0.0, 1.0) * (1.0 - seam)
        cell_var = (1.0 + ctint * 0.14)[..., None]
        silver_lin = np.array([0.52, 0.56, 0.62], dtype=np.float32).reshape(1, 1, 3)
        frame_lin = np.array([0.34, 0.38, 0.42], dtype=np.float32).reshape(1, 1, 3)
        alb_lin = alb_lin * cell_var
        alb_lin = alb_lin * (1.0 - grid_metal[..., None]) + silver_lin * grid_metal[..., None]
        alb_lin = alb_lin * (1.0 - seam[..., None]) + frame_lin * seam[..., None]
        met = np.clip(0.15 + grid_metal * 0.72 + seam * 0.45, 0.0, 1.0)
        rgh = np.clip(0.10 + seam * 0.28 + (1.0 - bevel_h) * 0.10, 0.08, 0.55)
        ao = np.clip(1.0 - seam * 0.18, 0.78, 1.0)
        height = bevel_h * 0.85 + grid_metal * 0.05
        nrm_strength = 2.0

    elif kind == "wood_pallet":
        seam, bevel_h, ctint = _tileable_panel_grid(h, w, 6, 1, seam_px=5.0, bevel_px=4.0, rng=rng)
        grain_long = _tileable_fbm(h, w, 8, 2, 4, rng, 0.55)
        grain_fine = _tileable_fbm(h, w, 96, 8, 2, rng, 0.5)
        rings = 0.5 + 0.5 * np.sin((grain_long * 14.0 + np.arange(h, dtype=np.float32)[:, None] * 0.04) * math.pi)
        grain = 0.55 * rings + 0.45 * grain_fine
        warm_shift = np.stack([1.0 + ctint * 0.09, 1.0 + ctint * 0.06, 1.0 + ctint * 0.02], axis=-1)
        alb_lin = alb_lin * warm_shift * (0.86 + grain * 0.26)[..., None]
        alb_lin *= (1.0 - seam[..., None] * 0.52)
        met *= 0.0
        rgh = np.clip(0.72 + (1.0 - grain) * 0.16 + seam * 0.14, 0.56, 0.96)
        ao = np.clip(1.0 - seam * 0.34 - (1.0 - grain) * 0.06, 0.55, 1.0)
        height = bevel_h * 0.72 + grain * 0.24
        nrm_strength = 2.8

    elif kind == "crate_wood":
        seam, bevel_h, ctint = _tileable_panel_grid(h, w, 4, 4, seam_px=3.0, bevel_px=4.0, rng=rng)
        grain = _tileable_fbm(h, w, 24, 6, 3, rng, 0.55)
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        alb_lin = alb_lin * (1.0 + ctint * 0.04 + (grain - 0.5) * 0.14 + (n_broad - 0.5) * 0.08)[..., None]
        alb_lin *= (1.0 - seam[..., None] * 0.32)
        met *= 0.0
        rgh = np.clip(roughness + (grain - 0.5) * 0.12 + seam * 0.14, 0.52, 0.94)
        ao = np.clip(1.0 - seam * 0.24, 0.70, 1.0)
        height = bevel_h * 0.70 + grain * 0.22
        nrm_strength = 2.2

    elif kind == "crate_polymer":
        seam, bevel_h, ctint = _tileable_panel_grid(h, w, 2, 4, seam_px=3.0, bevel_px=4.5, rng=rng)
        ys = np.arange(h, dtype=np.float32) / h
        ribs = 0.5 + 0.5 * np.cos(ys * (2.0 * math.pi * 12.0))[:, None]
        stipple = _tileable_fbm(h, w, 64, 64, 2, rng, 0.5)
        alb_lin = alb_lin * (1.0 + ctint * 0.03 + (stipple - 0.5) * 0.05 + (ribs - 0.5) * 0.05)[..., None]
        alb_lin *= (1.0 - seam[..., None] * 0.26)
        met *= 0.0
        rgh = np.clip(roughness + (stipple - 0.5) * 0.10 + (1.0 - ribs) * 0.06, 0.30, 0.80)
        ao = np.clip(0.88 + ribs * 0.12 - seam * 0.22, 0.68, 1.0)
        height = bevel_h * 0.60 + ribs * 0.30 + stipple * 0.10
        nrm_strength = 2.2

    elif kind == "rubber":
        n_med = _tileable_fbm(h, w, 32, 32, 3, rng, 0.6)
        stipple = rng.random((h, w), dtype=np.float32)
        xs = np.arange(w, dtype=np.float32) / w
        tread = 0.5 + 0.5 * np.cos(xs * (2.0 * math.pi * 10.0))[None, :]
        alb_lin = alb_lin * (1.0 + (n_med - 0.5) * 0.12 + (stipple - 0.5) * 0.06)[..., None]
        met *= 0.0
        rgh = np.clip(0.76 + (n_med - 0.5) * 0.14 + (stipple - 0.5) * 0.08, 0.58, 0.96)
        ao = np.clip(0.88 + tread * 0.12, 0.78, 1.0)
        height = tread * 0.35 + n_med * 0.35 + stipple * 0.25
        nrm_strength = 2.2

    elif kind == "conduit":
        xs = np.arange(w, dtype=np.float32) / w
        rings = 0.5 + 0.5 * np.cos(xs * (2.0 * math.pi * 24.0))[None, :]
        peel = _tileable_fbm(h, w, 32, 32, 2, rng, 0.5)
        alb_lin = alb_lin * (1.0 + (rings - 0.5) * 0.10 + (peel - 0.5) * 0.05)[..., None]
        met *= 0.0
        rgh = np.clip(roughness + (1.0 - rings) * 0.10 + (peel - 0.5) * 0.08, 0.32, 0.85)
        ao = np.clip(0.78 + rings * 0.22, 0.72, 1.0)
        height = rings * 0.82 + peel * 0.12
        nrm_strength = 3.2

    elif kind == "fabric":
        ys = np.arange(h, dtype=np.float32)[:, None]
        xs = np.arange(w, dtype=np.float32)[None, :]
        warp = 0.5 + 0.5 * np.sin(xs * (2.0 * math.pi / 6.0))
        weft = 0.5 + 0.5 * np.sin(ys * (2.0 * math.pi / 6.0))
        weave = 0.5 * (warp + weft)
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        alb_lin = alb_lin * (1.0 + (weave - 0.5) * 0.08 + (n_broad - 0.5) * 0.08)[..., None]
        met *= 0.0
        rgh = np.clip(0.84 + (1.0 - weave) * 0.08, 0.72, 0.96)
        ao = np.clip(0.90 + weave * 0.10, 0.84, 1.0)
        height = weave * 0.65 + n_broad * 0.25
        nrm_strength = 1.9

    elif kind == "painted_ground":
        # Weathered flat apron paint: subtle asphalt micro-grain + light scuff/wear variation
        n_broad = _tileable_fbm(h, w, 6, 6, 4, rng, 0.55)
        n_fine = rng.random((h, w), dtype=np.float32)
        scuff = np.clip((0.46 - n_broad) * 1.8, 0.0, 1.0)
        alb_lin = alb_lin * (1.0 + (n_broad - 0.5) * 0.10 + (n_fine - 0.5) * 0.05 - scuff * 0.10)[..., None]
        met *= 0.0
        rgh = np.clip(0.68 + scuff * 0.18 + (n_fine - 0.5) * 0.08, 0.50, 0.94)
        ao = np.clip(0.92 + (n_broad - 0.5) * 0.12 - scuff * 0.05, 0.80, 1.0)
        height = n_broad * 0.35 + n_fine * 0.35
        nrm_strength = 1.6

    elif kind == "painted_fascia":
        peel = _tileable_fbm(h, w, 48, 48, 2, rng, 0.5)
        brush = _tileable_fbm(h, w, 6, 96, 2, rng, 0.5)
        alb_lin = alb_lin * (1.0 + (brush - 0.5) * 0.06 + (peel - 0.5) * 0.03)[..., None]
        met = np.clip(max(metallic, 0.15) + (brush - 0.5) * 0.04, 0.0, 1.0)
        rgh = np.clip(roughness + (peel - 0.5) * 0.10 + (brush - 0.5) * 0.06, 0.24, 0.72)
        ao = np.clip(0.95 + (brush - 0.5) * 0.06, 0.86, 1.0)
        height = peel * 0.40 + brush * 0.35
        nrm_strength = 1.2

    elif kind == "joint_groove":
        n_med = _tileable_fbm(h, w, 24, 24, 3, rng, 0.6)
        n_fine = rng.random((h, w), dtype=np.float32)
        alb_lin = alb_lin * (0.90 + n_med * 0.20)[..., None]
        met *= 0.0
        rgh = np.clip(0.84 + (n_med - 0.5) * 0.12, 0.68, 0.98)
        ao = np.clip(0.74 + n_med * 0.16, 0.62, 0.92)
        height = n_med * 0.55 + n_fine * 0.35
        nrm_strength = 2.0

    elif kind == "copper_coil":
        # Isotropic smooth satin warm copper (no directional stripes -> zero moire on circular arcs)
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        n_fine = _tileable_fbm(h, w, 32, 32, 3, rng, 0.55)
        alb_lin = alb_lin * (0.94 + n_broad * 0.10 + (n_fine - 0.5) * 0.04)[..., None]
        met = np.clip(0.84 + (n_broad - 0.5) * 0.06, 0.78, 0.90)
        rgh = np.clip(0.32 + (n_fine - 0.5) * 0.08 + (n_broad - 0.5) * 0.06, 0.24, 0.44)
        ao = np.clip(0.94 + (n_broad - 0.5) * 0.08, 0.86, 1.0)
        height = n_broad * 0.35 + n_fine * 0.45
        nrm_strength = 0.55

    elif kind == "gold_contact":
        # Refined muted satin brass/gold (#C4A15C) with isotropic micro-grain (roughness ~0.32)
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        n_fine = _tileable_fbm(h, w, 32, 32, 3, rng, 0.55)
        # sRGB #C4A15C -> linear (0.5520, 0.3564, 0.1070)
        base_gold_lin = np.array([0.5520, 0.3564, 0.1070], dtype=np.float32).reshape(1, 1, 3)
        alb_lin = base_gold_lin * (0.95 + n_broad * 0.08 + (n_fine - 0.5) * 0.04)[..., None]
        met = np.clip(0.88 + (n_broad - 0.5) * 0.06, 0.80, 0.92)
        rgh = np.clip(0.32 + (n_fine - 0.5) * 0.07 + (n_broad - 0.5) * 0.05, 0.25, 0.42)
        ao = np.clip(0.95 + (n_broad - 0.5) * 0.06, 0.88, 1.0)
        height = n_broad * 0.30 + n_fine * 0.40
        nrm_strength = 0.45

    elif kind == "coil_standby":
        # Unified smooth isotropic dark slate-cyan (#1E3A4A) satin inlay (no bars/grids)
        n_broad = _tileable_fbm(h, w, 4, 4, 3, rng, 0.5)
        n_fine = _tileable_fbm(h, w, 24, 24, 3, rng, 0.55)
        # sRGB #1E3A4A -> linear (0.01298, 0.04231, 0.06848)
        base_cyan_lin = np.array([0.01298, 0.04231, 0.06848], dtype=np.float32).reshape(1, 1, 3)
        alb_lin = base_cyan_lin * (0.94 + n_broad * 0.12 + (n_fine - 0.5) * 0.04)[..., None]
        met = np.clip(0.32 + (n_broad - 0.5) * 0.06, 0.25, 0.40)
        rgh = np.clip(0.34 + (n_fine - 0.5) * 0.07 + (n_broad - 0.5) * 0.05, 0.26, 0.46)
        ao = np.clip(0.95 + (n_broad - 0.5) * 0.06, 0.88, 1.0)
        height = n_broad * 0.25 + n_fine * 0.35
        nrm_strength = 0.35

    elif kind == "window_glass":
        seam, bevel_h, ctint = _tileable_panel_grid(h, w, 2, 2, seam_px=4.0, bevel_px=2.0, rng=rng)
        wave = _tileable_fbm(h, w, 4, 4, 2, rng, 0.5)
        mullion_lin = np.array([0.08, 0.09, 0.11], dtype=np.float32).reshape(1, 1, 3)
        alb_lin = alb_lin * (1.0 + ctint * 0.08)[..., None]
        alb_lin = alb_lin * (1.0 - seam[..., None]) + mullion_lin * seam[..., None]
        met = np.clip(0.22 + seam * 0.45, 0.0, 1.0)
        rgh = np.clip(0.08 + (wave - 0.5) * 0.03 + seam * 0.36, 0.05, 0.65)
        ao = np.clip(1.0 - seam * 0.18, 0.78, 1.0)
        height = bevel_h * 0.55 + wave * 0.08
        nrm_strength = 0.9

    alb_srgb_u8 = np.clip(np.round(linear_to_srgb(alb_lin) * 255.0), 0, 255).astype(np.uint8)
    met_2d = np.broadcast_to(met, (h, w))
    rgh_2d = np.broadcast_to(rgh, (h, w))
    ao_2d = np.broadcast_to(ao, (h, w))
    mga_u8 = np.stack([
        np.clip(np.round(met_2d * 255.0), 0, 255),
        np.clip(np.round((1.0 - rgh_2d) * 255.0), 0, 255),
        np.clip(np.round(ao_2d * 255.0), 0, 255),
    ], axis=-1).astype(np.uint8)
    nrm_f32 = height_to_normal(height, strength=nrm_strength)
    return alb_srgb_u8, mga_u8, nrm_f32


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


def compute_vertex_tangents(pos_list, uv_list, nrm_list, submeshes_idx):
    """Compute Mikk-style orthogonalized vertex tangents (Tx, Ty, Tz, w) against exported (u, tv).

    Returns (tan_list, submesh_tan_indices) matching vanilla TF3 #18:
      - |T.xyz| == 1.0, dot(N, T) == 0.0
      - dot(T, dP/du) ≈ +1.0, dot(cross(N, T) * w, dP/dtv) ≈ +1.0
      - w in {+1.0, -1.0}
    """
    pos_arr = np.asarray(pos_list, dtype=np.float64)
    uv_arr = np.asarray(uv_list, dtype=np.float64)
    nrm_arr = np.asarray(nrm_list, dtype=np.float64)

    # Accumulate per unique (pos_idx, uv_idx, nrm_idx) corner so UV/normal seams stay clean
    t_acc = {}
    b_acc = {}

    for ip_arr, iu_arr, in_arr in submeshes_idx:
        n_idx = len(ip_arr)
        for base in range(0, n_idx, 3):
            ip0, ip1, ip2 = ip_arr[base], ip_arr[base + 1], ip_arr[base + 2]
            iu0, iu1, iu2 = iu_arr[base], iu_arr[base + 1], iu_arr[base + 2]
            in0, in1, in2 = in_arr[base], in_arr[base + 1], in_arr[base + 2]

            p0, p1, p2 = pos_arr[ip0], pos_arr[ip1], pos_arr[ip2]
            uv0, uv1, uv2 = uv_arr[iu0], uv_arr[iu1], uv_arr[iu2]

            e1 = p1 - p0
            e2 = p2 - p0
            du1 = uv1[0] - uv0[0]
            dv1 = uv1[1] - uv0[1]
            du2 = uv2[0] - uv0[0]
            dv2 = uv2[1] - uv0[1]
            det = du1 * dv2 - du2 * dv1
            if abs(det) > 1e-12:
                inv_det = 1.0 / det
                t_tri = (e1 * dv2 - e2 * dv1) * inv_det
                b_tri = (e2 * du1 - e1 * du2) * inv_det
            else:
                t_tri = np.zeros(3, dtype=np.float64)
                b_tri = np.zeros(3, dtype=np.float64)

            for key in ((ip0, iu0, in0), (ip1, iu1, in1), (ip2, iu2, in2)):
                prev_t = t_acc.get(key)
                if prev_t is None:
                    t_acc[key] = t_tri.copy()
                    b_acc[key] = b_tri.copy()
                else:
                    prev_t += t_tri
                    b_acc[key] += b_tri

    tan_list = []
    tan_map = {}
    corner_to_tan = {}

    for key, t_sum in t_acc.items():
        n = nrm_arr[key[2]]
        nl = math.sqrt(float(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]))
        if nl < 1e-8:
            n = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        else:
            n = n / nl

        # Gram-Schmidt orthogonalize T against N
        t = t_sum - n * float(np.dot(n, t_sum))
        tl = math.sqrt(float(t[0] * t[0] + t[1] * t[1] + t[2] * t[2]))
        if tl < 1e-8:
            # Degenerate zero-UV triangle: pick deterministic unit vector perpendicular to N
            ref = np.array([1.0, 0.0, 0.0], dtype=np.float64) if abs(n[2]) > 0.9 else np.array([0.0, 0.0, 1.0], dtype=np.float64)
            t = np.cross(ref, n)
            t /= max(math.sqrt(float(np.dot(t, t))), 1e-12)
            w = 1.0
        else:
            t = t / tl
            b_sum = b_acc[key]
            bl = math.sqrt(float(b_sum[0] * b_sum[0] + b_sum[1] * b_sum[1] + b_sum[2] * b_sum[2]))
            if bl < 1e-8:
                w = 1.0
            else:
                w = 1.0 if float(np.dot(np.cross(n, t), b_sum)) >= 0.0 else -1.0

        tk = (round(float(t[0]), 4), round(float(t[1]), 4), round(float(t[2]), 4), w)
        tidx = tan_map.get(tk)
        if tidx is None:
            tidx = len(tan_list)
            tan_map[tk] = tidx
            tan_list.append((float(t[0]), float(t[1]), float(t[2]), w))
        corner_to_tan[key] = tidx

    submesh_tan_indices = []
    for ip_arr, iu_arr, in_arr in submeshes_idx:
        it_arr = [corner_to_tan[(ip, iu, in_i)] for ip, iu, in_i in zip(ip_arr, iu_arr, in_arr)]
        submesh_tan_indices.append(it_arr)

    return tan_list, submesh_tan_indices


def write_mtl_and_textures(mat, mat_dir, tex_rel_prefix="tex/", enable_pbr=None):
    """Create TF3 .mtl + .dds textures for a Blender material; returns mtl filename."""
    if enable_pbr is None:
        enable_pbr = is_station_export_path(mat_dir)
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
    poly_offset_lua = POLYGON_OFFSET_BLOCK if (enable_pbr and sname in POLYGON_OFFSET_MATERIALS) else ""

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
{poly_offset_lua}\t}},
\ttype = "EMISSIVE",
}}
end
"""
    else:
        nrm_fn = None
        if enable_pbr and not is_transparent and img_node is None:
            pbr_maps = generate_station_pbr_maps(sname, base_lin, metallic, roughness)
        else:
            pbr_maps = None

        if pbr_maps is not None:
            alb_u8, mga_arr_u8, nrm_f32 = pbr_maps
            alb_fn = f"{sname}_alb.dds"
            mga_fn = f"{sname}_mga.dds"
            nrm_fn = f"{sname}_nrm.dds"
            write_dds(os.path.join(mat_dir, "tex", alb_fn), alb_u8, is_dxt5=False)
            write_dds(os.path.join(mat_dir, "tex", mga_fn), mga_arr_u8, is_dxt5=False)
            write_dds_bc5(os.path.join(mat_dir, "tex", nrm_fn), nrm_f32)
            wrap_mode = "REPEAT"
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
{poly_offset_lua}\t}},
\ttype = "PHYS_TRANSPARENT",
}}
end
"""
        else:
            if nrm_fn is not None:
                mtl_type = "PHYSICAL_NRML_MAP"
                normal_block = f"""\t\tmap_normal = {{
\t\t\tfragmentSamplers = {{
\t\t\t\tnormalTex = {{
\t\t\t\t\tfileName = "{tex_rel_prefix}{nrm_fn}",
\t\t\t\t\tredGreen = true,
\t\t\t\t\ttype = "TWOD",
\t\t\t\t\twrapS = "REPEAT",
\t\t\t\t\twrapT = "REPEAT",
\t\t\t\t}},
\t\t\t}},
\t\t}},
"""
            else:
                mtl_type = "PHYSICAL"
                normal_block = ""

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
{normal_block}{poly_offset_lua}\t}},
\ttype = "{mtl_type}",
}}
end
"""

    with open(mtl_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return mtl_name


# ---------------------------------------------------------------------------
# Mesh export (.msh + .msh.blob)
# ---------------------------------------------------------------------------

def _box_project_uv(co, poly_nrm, uv_scale):
    ax, ay, az = abs(poly_nrm[0]), abs(poly_nrm[1]), abs(poly_nrm[2])
    if az >= ax and az >= ay:
        return co.x * uv_scale, co.y * uv_scale
    if ax >= ay:
        return co.y * uv_scale, co.z * uv_scale
    return co.x * uv_scale, co.z * uv_scale


def export_mesh_object(obj, msh_dir, msh_base_name, mat_dir, mat_rel_prefix="mat/", exported_mats=None, scale_xyz=None, scale_pivot=(0.0, 0.0, 0.0), enable_pbr=None):
    """Export a Blender mesh object in LOCAL object space to .msh + .msh.blob.

    Returns (msh_rel_path, used_mtl_rel_paths, tri_count).
    """
    if enable_pbr is None:
        enable_pbr = is_station_export_path(mat_dir) or is_station_export_path(msh_dir)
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
            exported_mats[sname] = write_mtl_and_textures(mat, mat_dir, enable_pbr=enable_pbr)
        used_mtls.append(f"{mat_rel_prefix}{exported_mats[sname]}")

        # Apply crisp world-space box-projected UVs for tiled PBR station materials only
        # (preserves custom UVs on charge_pulse animations, labels, and linked images)
        uv_scale = None
        if enable_pbr and sname in STATION_UV_SCALE and "charge_pulse" not in sname and "label" not in sname:
            has_img = False
            if mat.node_tree:
                bsdf_n = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
                if bsdf_n is not None and find_linked_image(bsdf_n.inputs["Base Color"]) is not None:
                    has_img = True
            if not has_img:
                uv_scale = STATION_UV_SCALE[sname]

        ip_arr, iu_arr, in_arr = [], [], []
        for tri in tris:
            poly_nrm = mesh.polygons[tri.polygon_index].normal
            use_smooth = mesh.polygons[tri.polygon_index].use_smooth
            for vi, li in zip(tri.vertices, tri.loops):
                co = mesh.vertices[vi].co
                ip_arr.append(get_pos(co))
                if uv_scale is not None:
                    bu, bv = _box_project_uv(co, poly_nrm, uv_scale)
                    iu_arr.append(get_uv(bu, bv))
                elif uv_layer is not None:
                    uv = uv_layer[li].uv
                    iu_arr.append(get_uv(uv[0], uv[1]))
                else:
                    iu_arr.append(get_uv(0.0, 0.0))
                nrm = mesh.vertices[vi].normal if use_smooth else poly_nrm
                in_arr.append(get_nrm(nrm))
            tri_total += 1
        submeshes_idx.append((ip_arr, iu_arr, in_arr))

    eval_obj.to_mesh_clear()

    tan_list = None
    submesh_tan_indices = None
    if enable_pbr and pos_list:
        tan_list, submesh_tan_indices = compute_vertex_tangents(pos_list, uv_list, nrm_list, submeshes_idx)

    # Build binary blob: position (f32x3), uv0 (f32x2), normal (f32x3), [tangent (f32x4)], then indices (u32)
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

    tan_off = 0
    tan_bytes = b""
    if tan_list is not None:
        tan_bytes = np.array(tan_list, dtype="<f4").tobytes()
        tan_off = len(blob)
        blob += tan_bytes

    submesh_lua = []
    for sm_i, (ip_arr, iu_arr, in_arr) in enumerate(submeshes_idx):
        p_b = np.array(ip_arr, dtype="<u4").tobytes()
        u_b = np.array(iu_arr, dtype="<u4").tobytes()
        n_b = np.array(in_arr, dtype="<u4").tobytes()

        po = len(blob)
        blob += p_b
        uo = len(blob)
        blob += u_b
        no = len(blob)
        blob += n_b

        tan_idx_lua = ""
        if submesh_tan_indices is not None:
            t_b = np.array(submesh_tan_indices[sm_i], dtype="<u4").tobytes()
            to = len(blob)
            blob += t_b
            tan_idx_lua = f"\n\t\t\t\t\ttangent = {{ count = {len(t_b)}, offset = {to}, }},"

        submesh_lua.append(f"""\t\t\t{{
\t\t\t\tindices = {{
\t\t\t\t\tnormal = {{ count = {len(n_b)}, offset = {no}, }},
\t\t\t\t\tposition = {{ count = {len(p_b)}, offset = {po}, }},{tan_idx_lua}
\t\t\t\t\tuv0 = {{ count = {len(u_b)}, offset = {uo}, }},
\t\t\t\t}},
\t\t\t}},""")

    msh_fn = f"{msh_base_name}_lod0.msh"
    blob_fn = f"{msh_base_name}_lod0.msh.blob"
    with open(os.path.join(msh_dir, blob_fn), "wb") as bf:
        bf.write(blob)

    tan_attr_lua = ""
    if tan_list is not None:
        tan_attr_lua = f"\n\t\ttangent = {{ count = {len(tan_bytes)}, numComp = 4, offset = {tan_off}, }},"

    msh_lua = f"""function data()
return {{
\tsubMeshes = {{
{chr(10).join(submesh_lua)}
\t}},
\tvertexAttr = {{
\t\tnormal = {{ count = {len(nrm_bytes)}, numComp = 3, offset = {nrm_off}, }},
\t\tposition = {{ count = {len(pos_bytes)}, numComp = 3, offset = {pos_off}, }},{tan_attr_lua}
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
            scale_xyz=scale_xyz, scale_pivot=scale_pivot, enable_pbr=True,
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
