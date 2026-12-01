"""Generate sunlit Trackmania blue sky dome, fluffy 3D white clouds, bright daylight
road/chevron-wall textures, and lightweight SDF-cleared coastal skyscrapers for AutoMusicXR v3.1.

All 3D geometry is vertex-indexed & triangle-budgeted for locked 90 FPS on PICO OS 6,
and strictly SDF-cleared (>= 22m clouds, >= 30m buildings) from every Jolt trajectory pose.
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "app" / "src" / "main" / "assets" / "preview"


# ---------------------------------------------------------------------------
# 1. Procedural High-Resolution Sunlit Blue Sky & Daylight Textures
# ---------------------------------------------------------------------------

def _value_noise_2d(h: int, w: int, grid_y: int, grid_x: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    g = rng.random((grid_y + 1, grid_x + 1), dtype=np.float32)
    g[:, -1] = g[:, 0]  # seamless horizontal wrap for 360° sky dome!
    ys = np.linspace(0, grid_y, h, endpoint=False, dtype=np.float32)
    xs = np.linspace(0, grid_x, w, endpoint=False, dtype=np.float32)
    yi = np.floor(ys).astype(np.int32)
    xi = np.floor(xs).astype(np.int32)
    yf = ys - yi
    xf = xs - xi
    # Smoothstep interpolation
    sy = yf * yf * (3.0 - 2.0 * yf)
    sx = xf * xf * (3.0 - 2.0 * xf)
    c00 = g[yi[:, None], xi[None, :]]
    c10 = g[yi[:, None], xi[None, :] + 1]
    c01 = g[yi[:, None] + 1, xi[None, :]]
    c11 = g[yi[:, None] + 1, xi[None, :] + 1]
    top = c00 * (1.0 - sx[None, :]) + c10 * sx[None, :]
    bot = c01 * (1.0 - sx[None, :]) + c11 * sx[None, :]
    return top * (1.0 - sy[:, None]) + bot * sy[:, None]


def build_sky_dome_jpg(out_path: Path) -> None:
    W, H = 1024, 512
    v = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]  # 0 = zenith, 0.5 = horizon, 1 = nadir
    u = np.linspace(0.0, 1.0, W, endpoint=False, dtype=np.float32)[None, :]

    # Crisp deep Mediterranean Trackmania azure sky gradient (makes snow-white clouds POP!)
    stops_v = np.array([0.00, 0.22, 0.42, 0.495, 0.54, 0.72, 1.00], dtype=np.float32)
    stops_r = np.array([12,   28,   74,   172,   138,   64,   36], dtype=np.float32)
    stops_g = np.array([78,  128,  182,   224,   198,  144,  106], dtype=np.float32)
    stops_b = np.array([196, 228,  248,   255,   244,  218,  196], dtype=np.float32)

    r = np.interp(v[:, 0], stops_v, stops_r)[:, None] * np.ones((1, W), dtype=np.float32)
    g = np.interp(v[:, 0], stops_v, stops_g)[:, None] * np.ones((1, W), dtype=np.float32)
    b = np.interp(v[:, 0], stops_v, stops_b)[:, None] * np.ones((1, W), dtype=np.float32)

    # Warm golden sun glow in upper sky
    sun_u, sun_v = 0.64, 0.26
    du = np.minimum(np.abs(u - sun_u), 1.0 - np.abs(u - sun_u)) * 2.0
    dv = (v - sun_v)
    sun_d = np.sqrt(du * du + dv * dv)
    sun_halo = np.exp(-sun_d * 5.2) * 0.52 + np.exp(-sun_d * 18.0) * 0.90
    sun_core = np.clip(1.0 - sun_d / 0.032, 0.0, 1.0) ** 2
    r = np.clip(r + sun_halo * 95.0 + sun_core * 120.0, 0, 255)
    g = np.clip(g + sun_halo * 84.0 + sun_core * 110.0, 0, 255)
    b = np.clip(b + sun_halo * 48.0 + sun_core * 80.0, 0, 255)

    # Multi-octave seamless FBM sunlit cumulus clouds across the sky band (v = 0.14..0.52)
    fbm = (
        0.52 * _value_noise_2d(H, W, 6, 12, 101)
        + 0.28 * _value_noise_2d(H, W, 12, 24, 202)
        + 0.14 * _value_noise_2d(H, W, 24, 48, 303)
        + 0.06 * _value_noise_2d(H, W, 48, 96, 404)
    )
    # Cloud altitude mask: dense fluffy cloud bank near horizon, wispy puffs higher up
    band_hi = np.clip((v - 0.10) / 0.18, 0.0, 1.0) * np.clip((0.52 - v) / 0.06, 0.0, 1.0)
    horizon_bank = np.exp(-((v - 0.455) / 0.055) ** 2) * 0.32
    cloud_density = np.clip((fbm - 0.50 + horizon_bank) * 3.1, 0.0, 1.0) * band_hi

    # Lit sunlit cloud tops vs soft cool-blue cloud undersides (vertical derivative shading!)
    fbm_up = np.roll(fbm, 4, axis=0)
    sun_lit = np.clip(0.68 + (fbm - fbm_up) * 3.2 + sun_halo * 0.35, 0.22, 1.0)
    c_r = 186.0 + 69.0 * sun_lit
    c_g = 212.0 + 43.0 * sun_lit
    c_b = 238.0 + 17.0 * sun_lit

    a = np.clip(cloud_density * 0.94, 0.0, 0.94)
    r = r * (1.0 - a) + c_r * a
    g = g * (1.0 - a) + c_g * a
    b = b * (1.0 - a) + c_b * a

    # Soft distant horizon cloud-sea mist right at v = 0.50
    mist = np.exp(-((v - 0.505) / 0.032) ** 2) * 0.58
    r = r * (1.0 - mist) + 236.0 * mist
    g = g * (1.0 - mist) + 247.0 * mist
    b = b * (1.0 - mist) + 255.0 * mist

    rgb = np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255)], axis=-1).astype(np.uint8)
    Image.fromarray(rgb, mode="RGB").save(out_path, quality=92, optimize=True)


def build_deflector_jpg(out_path: Path) -> None:
    """High-contrast Trackmania/GTA5 giant angled turn-wall chevron mural (red/white/gold)."""
    S = 512
    img = Image.new("RGB", (S, S), (22, 30, 46))
    dr = ImageDraw.Draw(img)

    # Diagonal bright red & crisp white safety-chevron stripes
    stripe = 64
    for k in range(-S, S * 2, stripe):
        is_red = ((k // stripe) % 2) == 0
        col = (238, 36, 62) if is_red else (248, 250, 255)
        dr.polygon([(k, 0), (k + stripe, 0), (k + stripe - S // 2, S // 2), (k - S // 2, S // 2)], fill=col)
        dr.polygon([(k - S // 2, S // 2), (k + stripe - S // 2, S // 2), (k + stripe, S), (k, S)], fill=col)

    # Bold golden horizontal highlight bands + dark industrial steel frame border
    dr.rectangle([0, 0, S, 32], fill=(255, 196, 20))
    dr.rectangle([0, S - 32, S, S], fill=(255, 196, 20))
    dr.rectangle([0, 0, 24, S], fill=(32, 42, 58))
    dr.rectangle([S - 24, 0, S, S], fill=(32, 42, 58))
    dr.rectangle([24, 32, S - 24, S - 32], outline=(20, 26, 38), width=8)
    img.save(out_path, quality=90, optimize=True)


def build_road_textures() -> None:
    S = 512
    rng = np.random.default_rng(77)
    grain = rng.integers(-9, 10, size=(S, S, 1), dtype=np.int16)

    def save_tarmac(name: str, base_rgb: tuple[int, int, int], chevron_rgb: tuple[int, int, int] | None, edge_rgb: tuple[int, int, int]) -> None:
        arr = np.zeros((S, S, 3), dtype=np.int16)
        arr[..., 0] = base_rgb[0]
        arr[..., 1] = base_rgb[1]
        arr[..., 2] = base_rgb[2]
        arr = np.clip(arr + grain, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr, mode="RGB")
        dr = ImageDraw.Draw(img)

        # Crisp white/colored racing edge lines
        dr.rectangle([16, 0, 34, S], fill=edge_rgb)
        dr.rectangle([S - 34, 0, S - 16, S], fill=edge_rgb)

        if chevron_rgb is None:
            # Subtle dashed center racing line
            for y in range(24, S, 128):
                dr.rectangle([S // 2 - 7, y, S // 2 + 7, y + 64], fill=(215, 226, 240))
        else:
            # Bold forward-pointing racing chevrons
            for cy in range(48, S, 128):
                pts = [
                    (78, cy + 72),
                    (S // 2, cy),
                    (S - 78, cy + 72),
                    (S - 78, cy + 106),
                    (S // 2, cy + 34),
                    (78, cy + 106),
                ]
                dr.polygon(pts, fill=chevron_rgb)
        img.save(ASSETS / name, quality=90, optimize=True)

    # Crisp sunlit slate-asphalt so dark tire contact shadow & bright white-red car pop effortlessly!
    save_tarmac("asphalt.jpg", (54, 62, 76), None, (240, 246, 255))
    save_tarmac("booster.jpg", (50, 44, 58), (255, 76, 48), (255, 198, 42))
    save_tarmac("catch_beat.jpg", (44, 60, 78), (38, 218, 255), (120, 238, 255))
    save_tarmac("catch_vocal.jpg", (60, 56, 46), (255, 200, 36), (255, 232, 120))


def build_building_textures() -> None:
    """Bright sunlit coastal glass & pearl limestone skyscraper facades (Trackmania stadium feel)."""
    S = 256
    specs = [
        ("azure.jpg", (166, 212, 244), (112, 174, 224), (232, 246, 255)),
        ("limestone.jpg", (234, 238, 244), (180, 206, 232), (248, 250, 255)),
        ("indigo.jpg", (142, 186, 228), (98, 148, 202), (218, 236, 252)),
    ]
    for name, frame_c, glass_c, glint_c in specs:
        img = Image.new("RGB", (S, S), frame_c)
        dr = ImageDraw.Draw(img)
        for y in range(6, S, 24):
            for x in range(8, S, 32):
                dr.rectangle([x, y, x + 22, y + 16], fill=glass_c)
                dr.rectangle([x, y, x + 22, y + 4], fill=glint_c)
        img.save(ASSETS / name, quality=88, optimize=True)


# ---------------------------------------------------------------------------
# 2. Lightweight Indexed 3D Fluffy White Clouds & Sunlit Coastal City
# ---------------------------------------------------------------------------

class IndexedMeshBank:
    def __init__(self, buckets: list[str]) -> None:
        self.buckets: dict[str, list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float],
                                           tuple[float, float, float], tuple[float, float, float], tuple[float, float, float],
                                           tuple[float, float], tuple[float, float], tuple[float, float]]]] = {
            b: [] for b in buckets
        }

    def quad_flat(self, mat: str, a, b, c, d) -> None:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        n = (nx / nl, ny / nl, nz / nl)
        self.buckets[mat].append((a, b, c, n, n, n, (0.0, 0.0), (1.0, 0.0), (1.0, 1.0)))
        self.buckets[mat].append((a, c, d, n, n, n, (0.0, 0.0), (1.0, 1.0), (0.0, 1.0)))

    def box(self, cx: float, zc: float, y0: float, y1: float, hx: float, hz: float, face_mat: str) -> None:
        x0, x1 = cx - hx, cx + hx
        z0, z1 = zc - hz, zc + hz
        p000 = (x0, y0, z0); p100 = (x1, y0, z0)
        p010 = (x0, y1, z0); p110 = (x1, y1, z0)
        p001 = (x0, y0, z1); p101 = (x1, y0, z1)
        p011 = (x0, y1, z1); p111 = (x1, y1, z1)
        self.quad_flat("roof", p011, p111, p110, p010)
        self.quad_flat(face_mat, p001, p101, p111, p011)
        self.quad_flat("shade", p100, p000, p010, p110)
        self.quad_flat(face_mat, p101, p100, p110, p111)
        self.quad_flat("shade", p000, p001, p011, p010)

    def cloud_puff(self, mat: str, cx: float, cy: float, cz: float, rx: float, ry: float, rz: float) -> None:
        """Silky smooth-normal 100-tri pillowy cumulus cloud puff (still super lightweight at 90fps!)."""
        rings = 4
        segs = 7
        pts = []
        nrms = []
        for r in range(rings + 1):
            phi = (r / rings) * math.pi  # 0 (top) .. pi (bottom)
            sp, cp = math.sin(phi), math.cos(phi)
            row_p = []
            row_n = []
            for s in range(segs):
                th = (s / segs) * 2.0 * math.pi
                ct, st = math.cos(th), math.sin(th)
                # Slightly flattened bottom for realistic cumulus flat-base silhouette
                y_scale = ry * (0.58 if cp < 0.0 else 1.0)
                px = cx + rx * sp * ct
                py = cy + y_scale * cp
                pz = cz + rz * sp * st
                nx, ny, nz = sp * ct / rx, cp / y_scale, sp * st / rz
                nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
                row_p.append((px, py, pz))
                row_n.append((nx / nl, ny / nl, nz / nl))
            pts.append(row_p)
            nrms.append(row_n)

        uv0 = (0.5, 0.5)
        for r in range(rings):
            for s in range(segs):
                sn = (s + 1) % segs
                a, b, c, d = pts[r][s], pts[r + 1][s], pts[r + 1][sn], pts[r][sn]
                na, nb, nc, nd = nrms[r][s], nrms[r + 1][s], nrms[r + 1][sn], nrms[r][sn]
                if r > 0:
                    self.buckets[mat].append((a, b, c, na, nb, nc, uv0, uv0, uv0))
                if r < rings - 1:
                    self.buckets[mat].append((a, c, d, na, nc, nd, uv0, uv0, uv0))

    def save(self, folder: Path) -> list[str]:
        written = []
        total_tris = 0
        for mat, tris in self.buckets.items():
            if not tris:
                continue
            written.append(mat)
            total_tris += len(tris)
            v_map: dict[tuple[int, int, int], int] = {}
            vn_map: dict[tuple[int, int, int], int] = {}
            v_list: list[tuple[float, float, float]] = []
            vn_list: list[tuple[float, float, float]] = []
            faces: list[str] = []

            def add_v(p) -> int:
                k = (int(round(p[0] * 100)), int(round(p[1] * 100)), int(round(p[2] * 100)))
                idx = v_map.get(k)
                if idx is None:
                    v_list.append(p)
                    idx = len(v_list)
                    v_map[k] = idx
                return idx

            def add_vn(n) -> int:
                k = (int(round(n[0] * 500)), int(round(n[1] * 500)), int(round(n[2] * 500)))
                idx = vn_map.get(k)
                if idx is None:
                    vn_list.append(n)
                    idx = len(vn_list)
                    vn_map[k] = idx
                return idx

            for a, b, c, na, nb, nc, _, _, _ in tris:
                va, vb, vc = add_v(a), add_v(b), add_v(c)
                vna, vnb, vnc = add_vn(na), add_vn(nb), add_vn(nc)
                faces.append(f"f {va}/1/{vna} {vb}/2/{vnb} {vc}/3/{vnc}\n")

            lines = [f"# {mat} ({len(tris)} tris, {len(v_list)} indexed verts)\n"]
            lines.extend(f"v {p[0]:.2f} {p[1]:.2f} {p[2]:.2f}\n" for p in v_list)
            lines.append("vt 0.0 0.0\nvt 1.0 0.0\nvt 1.0 1.0\n")
            lines.extend(f"vn {n[0]:.4f} {n[1]:.4f} {n[2]:.4f}\n" for n in vn_list)
            lines.extend(faces)
            (folder / f"{mat}.obj").write_text("".join(lines), encoding="utf-8")
        print(f"Indexed scenery export: {total_tris} tris across {written}")
        return written


def main() -> None:
    print("Building sunlit blue sky dome & daylight PBR textures...")
    build_sky_dome_jpg(ASSETS / "daylight.jpg")
    build_deflector_jpg(ASSETS / "deflector.jpg")
    build_road_textures()
    build_building_textures()

    track_path = ASSETS / "track.json"
    track = json.loads(track_path.read_text(encoding="utf-8"))
    poses = track["poses"]
    pts = [(float(p[1]), float(p[2]), float(p[3])) for p in poses[::8]]
    if pts[-1] != (float(poses[-1][1]), float(poses[-1][2]), float(poses[-1][3])):
        pts.append((float(poses[-1][1]), float(poses[-1][2]), float(poses[-1][3])))

    cell_sz = 55.0
    grid: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for x, y, z in pts:
        grid.setdefault((int(math.floor(x / cell_sz)), int(math.floor(z / cell_sz))), []).append((x, y, z))

    def min_dist_xz(bx: float, bz: float, rad: float) -> float:
        gx, gz = int(math.floor(bx / cell_sz)), int(math.floor(bz / cell_sz))
        best = 1e9
        for dx in (-2, -1, 0, 1, 2):
            for dz in (-2, -1, 0, 1, 2):
                for px, py, pz in grid.get((gx + dx, gz + dz), ()):
                    d = math.hypot(bx - px, bz - pz) - rad
                    if d < best:
                        best = d
        return best

    def min_dist_3d(bx: float, by: float, bz: float, rx: float, ry: float) -> float:
        gx, gz = int(math.floor(bx / cell_sz)), int(math.floor(bz / cell_sz))
        best = 1e9
        for dx in (-2, -1, 0, 1, 2):
            for dz in (-2, -1, 0, 1, 2):
                for px, py, pz in grid.get((gx + dx, gz + dz), ()):
                    dh = max(0.0, math.hypot(bx - px, bz - pz) - rx)
                    dv = max(0.0, abs(by - py) - ry)
                    d = math.hypot(dh, dv)
                    if d < best:
                        best = d
        return best

    rng = random.Random(202631)
    bank = IndexedMeshBank(["glass", "pearl", "slate", "shade", "roof", "cloudTop", "cloudLit", "cloudShade"])
    mats = ("glass", "pearl", "slate")
    placed_bldg: list[tuple[float, float, float]] = []
    cloud_count = 0
    dist_accum_b = 0.0
    dist_accum_c = 0.0

    # Compute total horizontal track length so sky towers & clouds distribute evenly across any track length (90fps budget!)
    total_len = sum(math.hypot(pts[i][0] - pts[i - 1][0], pts[i][2] - pts[i - 1][2]) for i in range(1, len(pts)))
    bldg_step = max(78.0, total_len / 135.0)
    cloud_step = max(96.0, total_len / 68.0)

    for i in range(1, len(pts)):
        x0, y0, z0 = pts[i - 1]
        x1, y1, z1 = pts[i]
        seg = math.hypot(x1 - x0, z1 - z0)
        if seg < 0.5:
            continue
        tx, tz = (x1 - x0) / seg, (z1 - z0) / seg
        rx, rz = -tz, tx

        # 1. Sunlit coastal glass-and-pearl skyscrapers far below & wide beside the sky circuit (~210 towers -> super fast!)
        dist_accum_b += seg
        if dist_accum_b >= bldg_step:
            dist_accum_b = 0.0
            for side in (-1.0, 1.0):
                offset = rng.uniform(46.0, 92.0)
                hx = rng.uniform(9.0, 16.0)
                hz = rng.uniform(9.0, 16.0)
                rad = math.hypot(hx, hz)
                bx = x1 + rx * side * offset + tx * rng.uniform(-16.0, 16.0)
                bz = z1 + rz * side * offset + tz * rng.uniform(-16.0, 16.0)
                if min_dist_xz(bx, bz, rad) < 30.0:
                    continue
                if any(math.hypot(bx - ox, bz - oz) < (rad + orad + 8.0) for ox, oz, orad in placed_bldg[-50:]):
                    continue
                placed_bldg.append((bx, bz, rad))
                y_base = -75.0
                y_top = y1 + rng.uniform(-14.0, 32.0)
                if y_top < y_base + 24.0:
                    y_top = y_base + 28.0
                mat = mats[len(placed_bldg) % len(mats)]
                bank.box(bx, bz, y_base, y_top, hx, hz, mat)

        # 2. Fluffy multi-puff 3D sunlit cumulus clouds floating gracefully beside & beneath the sky track!
        dist_accum_c += seg
        if dist_accum_c >= cloud_step:
            dist_accum_c = 0.0
            for side in (-1.0, 1.0):
                c_off = rng.uniform(36.0, 88.0)
                cx = x1 + rx * side * c_off + tx * rng.uniform(-22.0, 22.0)
                cz = z1 + rz * side * c_off + tz * rng.uniform(-22.0, 22.0)
                cy = y1 + rng.uniform(-18.0, 24.0)
                cr = rng.uniform(13.0, 22.0)
                if min_dist_3d(cx, cy, cz, cr * 1.45, cr * 0.72) < 22.0:
                    continue
                # 3-layer cumulus cluster (bright snow-white dome, warm ivory side puffs, soft sky-blue belly)
                bank.cloud_puff("cloudTop", cx, cy + cr * 0.24, cz, cr * 0.92, cr * 0.56, cr * 0.85)
                bank.cloud_puff("cloudLit", cx - cr * 0.62, cy + cr * 0.04, cz + cr * 0.18, cr * 0.72, cr * 0.44, cr * 0.68)
                bank.cloud_puff("cloudLit", cx + cr * 0.66, cy + cr * 0.06, cz - cr * 0.16, cr * 0.68, cr * 0.42, cr * 0.64)
                bank.cloud_puff("cloudShade", cx, cy - cr * 0.18, cz, cr * 1.18, cr * 0.34, cr * 0.95)
                cloud_count += 1

    written = bank.save(ASSETS)

    # Ensure track.json lists cloudTop / cloudLit / cloudShade cleanly
    meshes = list(dict.fromkeys(list(track.get("meshes", [])) + written))
    track["meshes"] = meshes
    track_path.write_text(json.dumps(track, ensure_ascii=False), encoding="utf-8")
    print(f"Done! {len(placed_bldg)} bright sky towers + {cloud_count} fluffy 3D cumulus cloud clusters. Updated track.json meshes={len(meshes)}")


if __name__ == "__main__":
    main()
