"""Generate sculpted supercar bodywork, Trackmania chevron PBR textures, and full closed sky sphere."""

from __future__ import annotations

from math import cos, pi, sin
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw


def loft(path: Path, stations: list[tuple[float, float, float, float, float]]) -> None:
    vertices = []
    for z, w, low, mid, top in stations:
        for x, y in (
            (-w * 0.84, low),
            (-w, mid),
            (-w * 0.86, top - 0.04),
            (-w * 0.56, top),
            (w * 0.56, top),
            (w * 0.86, top - 0.04),
            (w, mid),
            (w * 0.84, low),
        ):
            vertices.append((x, y, z))
    faces = []
    for j in range(len(stations) - 1):
        for i in range(8):
            a = j * 8 + i
            b = j * 8 + (i + 1) % 8
            faces.extend(((a, a + 8, b), (b, a + 8, b + 8)))
    for i in range(1, 7):
        faces.extend(
            (
                (0, i, i + 1),
                (len(vertices) - 8, len(vertices) - 8 + i + 1, len(vertices) - 8 + i),
            )
        )
    pts = np.array(vertices, dtype=np.float64)
    normals = np.zeros_like(pts)
    for a, b, c in faces:
        n = np.cross(pts[b] - pts[a], pts[c] - pts[a])
        normals[[a, b, c]] += n
    normals /= np.maximum(1e-10, np.linalg.norm(normals, axis=1))[:, None]
    with path.open("w", encoding="utf-8") as out:
        for p in pts:
            out.write(f"v {p[0]:.4f} {p[1]:.4f} {p[2]:.4f}\n")
        for n in normals:
            out.write(f"vn {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}\n")
        for tri in faces:
            out.write("f " + " ".join(f"{i+1}//{i+1}" for i in tri) + "\n")


def make_booster_texture(path: Path) -> None:
    """Trackmania-inspired crimson booster deck with crisp double white chevrons."""
    w, h = 512, 512
    img = Image.new("RGB", (w, h), (214, 46, 36))
    draw = ImageDraw.Draw(img)
    # Subtle longitudinal racing stripes
    for x in range(0, w, 16):
        shade = 204 if (x // 16) % 2 == 0 else 222
        draw.rectangle((x, 0, x + 15, h), fill=(shade, 44, 34))
    # Center dashed white spine & side white lane lines
    draw.rectangle((16, 0, 28, h), fill=(246, 249, 255))
    draw.rectangle((w - 28, 0, w - 16, h), fill=(246, 249, 255))
    for y in range(20, h, 128):
        draw.rectangle((w // 2 - 7, y, w // 2 + 7, y + 68), fill=(248, 250, 255))
    # Double white forward chevrons on left & right lanes
    for cx in (138, w - 138):
        for cy in (140, 230, 396):
            pts = [
                (cx - 74, cy + 46),
                (cx, cy - 22),
                (cx + 74, cy + 46),
                (cx + 74, cy + 16),
                (cx, cy - 52),
                (cx - 74, cy + 16),
            ]
            draw.polygon(pts, fill=(252, 254, 255))
    img.save(path, quality=94)


def make_asphalt_texture(path: Path) -> None:
    """Glossy Beat Saber / Pistol Whip dark cyber-carbon track deck with glowing neon lane lines."""
    w, h = 512, 512
    u, v = np.meshgrid(np.linspace(-1.0, 1.0, w), np.arange(h))
    rng = np.random.default_rng(106)
    grain = rng.normal(0.0, 2.2, u.shape)
    rubber = 8.0 * np.exp(-(((np.abs(u) - 0.36) / 0.14) ** 2))
    joint = -8.0 * (v < 4) + 12.0 * ((v >= 4) & (v < 7))
    base = np.array([18.0, 22.0, 38.0])[None, None, :] + (grain - rubber + joint)[:, :, None]
    arr = np.clip(base, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img)
    # Bright cyan side edge rails + hot magenta center speed dashes
    draw.rectangle((10, 0, 22, h), fill=(48, 235, 255))
    draw.rectangle((w - 22, 0, w - 10, h), fill=(48, 235, 255))
    for y in range(28, h, 128):
        draw.rectangle((w // 2 - 5, y, w // 2 + 5, y + 62), fill=(248, 86, 178))
    img.save(path, quality=94)


def make_catch_texture(path: Path, accent_rgb: tuple[int, int, int], bg_rgb: tuple[int, int, int]) -> None:
    """High-contrast glowing cyber landing pad with crisp Beat Saber chevrons."""
    w, h = 512, 512
    img = Image.new("RGB", (w, h), bg_rgb)
    draw = ImageDraw.Draw(img)
    for y in range(44, h, 88):
        pts = [
            (40, y + 40),
            (w // 2, y - 16),
            (w - 40, y + 40),
            (w - 40, y + 14),
            (w // 2, y - 42),
            (40, y + 14),
        ]
        draw.polygon(pts, fill=accent_rgb)
    draw.rectangle((10, 0, 26, h), fill=accent_rgb)
    draw.rectangle((w - 26, 0, w - 10, h), fill=accent_rgb)
    img.save(path, quality=94)


def make_deflector_texture(path: Path) -> None:
    """Black-and-Red multi-chevron deflector board texture (Reference Image 3!)."""
    w, h = 512, 256
    img = Image.new("RGB", (w, h), (22, 26, 34))
    draw = ImageDraw.Draw(img)
    for col in range(4):
        x0 = 28 + col * 120
        xc = x0 + 48
        for row_y in range(28, h - 10, 44):
            pts = [
                (x0, row_y + 24),
                (xc, row_y + 4),
                (x0 + 96, row_y + 24),
                (x0 + 96, row_y + 10),
                (xc, row_y - 10),
                (x0, row_y + 10),
            ]
            draw.polygon(pts, fill=(242, 48, 36))
    draw.rectangle((0, 0, w - 1, 10), fill=(246, 248, 252))
    draw.rectangle((0, h - 11, w - 1, h - 1), fill=(246, 248, 252))
    img.save(path, quality=94)


def make_sky_sphere_and_texture(folder: Path) -> None:
    """Beat Saber / Pistol Whip cyber-synthwave midnight sky dome with neon horizon glow and crisp stars."""
    width, height = 2048, 1024
    yy, xx = np.mgrid[:height, :width]
    lat = (0.54 - yy / height) * pi
    above = np.clip(lat / (0.54 * pi), 0.0, 1.0)
    below = np.clip(-lat / (0.46 * pi), 0.0, 1.0)

    zenith_col = np.array([5.0, 8.0, 24.0])
    mid_sky_col = np.array([18.0, 24.0, 68.0])
    horizon_col = np.array([86.0, 32.0, 128.0])
    nadir_col = np.array([7.0, 10.0, 28.0])

    t_low = np.clip(above / 0.22, 0.0, 1.0)[:, :, None]
    t_high = np.clip((above - 0.22) / 0.78, 0.0, 1.0)[:, :, None]
    upper_sky = np.where(
        (above < 0.22)[:, :, None],
        horizon_col[None, None, :] * (1.0 - t_low**0.65) + mid_sky_col[None, None, :] * (t_low**0.65),
        mid_sky_col[None, None, :] * (1.0 - t_high**0.78) + zenith_col[None, None, :] * (t_high**0.78),
    )
    lower_sky = (
        horizon_col[None, None, :] * ((1.0 - below[:, :, None]) ** 1.35)
        + nadir_col[None, None, :] * (1.0 - (1.0 - below[:, :, None]) ** 1.35)
    )
    sky = np.where((lat >= 0)[:, :, None], upper_sky, lower_sky)

    # Subtle electric cyan-magenta horizon atmospheric band
    h_band = np.exp(-(((yy / height - 0.54) / 0.045) ** 2))[:, :, None]
    az = (xx / width) * 2.0 * pi
    cyan_mix = (0.5 + 0.5 * np.sin(az * 2.0))[:, :, None]
    sky += h_band * (cyan_mix * np.array([22.0, 118.0, 165.0]) + (1.0 - cyan_mix) * np.array([128.0, 26.0, 112.0]))

    # Synthwave horizon glow disc (ahead along -Z)
    sun_x, sun_y = width * 0.50, height * 0.48
    sun_core = np.exp(-((xx - sun_x) ** 2 + (yy - sun_y) ** 2) / (2.0 * 44.0**2))
    sun_halo = np.exp(-((xx - sun_x) ** 2 + (yy - sun_y) ** 2) / (2.0 * 170.0**2))
    sky += sun_halo[:, :, None] * np.array([92.0, 24.0, 86.0]) + sun_core[:, :, None] * np.array([150.0, 72.0, 110.0])

    # Crisp high-altitude cyber starfield
    rng = np.random.default_rng(77)
    star_y = rng.integers(12, int(height * 0.48), size=900)
    star_x = rng.integers(0, width, size=900)
    star_b = rng.uniform(140.0, 255.0, size=900)
    for sx, sy, sb in zip(star_x, star_y, star_b):
        sky[sy, sx] = np.maximum(sky[sy, sx], np.array([sb * 0.85, sb * 0.92, sb]))

    Image.fromarray(np.clip(sky, 0, 255).astype(np.uint8)).save(folder / "daylight.jpg", quality=94)

    # Closed inward-facing UV sphere (radius = 380m in camera space -> never clips any geometry!)
    n_lon, n_lat = 48, 24
    radius = 380.0
    verts = []
    uvs = []
    norms = []
    for j in range(n_lat + 1):
        v = j / n_lat
        phi = (0.5 - v) * pi  # +pi/2 zenith to -pi/2 nadir
        cp, sp = cos(phi), sin(phi)
        for i in range(n_lon + 1):
            u = i / n_lon
            theta = u * 2.0 * pi
            x = radius * cp * sin(theta)
            y = radius * sp
            z = -radius * cp * cos(theta)
            verts.append((x, y, z))
            uvs.append((u, 1.0 - v))
            norms.append((-cp * sin(theta), -sp, cp * cos(theta)))

    with (folder / "panorama.obj").open("w", encoding="utf-8") as out:
        for vx, vy, vz in verts:
            out.write(f"v {vx:.3f} {vy:.3f} {vz:.3f}\n")
        for u, v in uvs:
            out.write(f"vt {u:.5f} {v:.5f}\n")
        for nx, ny, nz in norms:
            out.write(f"vn {nx:.4f} {ny:.4f} {nz:.4f}\n")
        stride = n_lon + 1
        for j in range(n_lat):
            for i in range(n_lon):
                a = 1 + j * stride + i
                b = a + 1
                c = a + stride
                d = c + 1
                # Inward-facing winding so camera inside the sphere sees it cleanly
                out.write(f"f {a}/{a}/{a} {b}/{b}/{b} {d}/{d}/{d}\n")
                out.write(f"f {a}/{a}/{a} {d}/{d}/{d} {c}/{c}/{c}\n")


def generate_art(folder: Path) -> None:
    # Sleek Trackmania / Le-Mans futuristic white-and-crimson aero prototype bodywork
    loft(
        folder / "coachwork.obj",
        [
            (-2.02, 0.68, 0.15, 0.28, 0.34),
            (-1.62, 0.96, 0.14, 0.40, 0.50),
            (-0.98, 1.02, 0.14, 0.50, 0.64),
            (-0.48, 0.92, 0.14, 0.49, 0.60),
            (0.36, 0.95, 0.14, 0.52, 0.64),
            (1.06, 1.06, 0.16, 0.57, 0.74),
            (1.60, 1.02, 0.20, 0.55, 0.70),
            (1.90, 0.90, 0.28, 0.49, 0.58),
        ],
    )
    loft(
        folder / "canopy.obj",
        [
            (-1.12, 0.62, 0.48, 0.52, 0.56),
            (-0.46, 0.68, 0.50, 0.72, 0.94),
            (-0.12, 0.66, 0.55, 0.82, 1.02),
            (0.42, 0.64, 0.56, 0.80, 0.96),
            (1.10, 0.70, 0.60, 0.65, 0.70),
        ],
    )

    make_asphalt_texture(folder / "asphalt.jpg")
    make_booster_texture(folder / "booster.jpg")
    make_catch_texture(folder / "catch_vocal.jpg", (255, 206, 68), (28, 62, 92))
    make_catch_texture(folder / "catch_beat.jpg", (56, 228, 255), (24, 52, 78))
    make_deflector_texture(folder / "deflector.jpg")

    # Pistol Whip / Beat Saber dark obsidian skyscraper curtain-wall textures with crisp neon floor-lines!
    window_rng = np.random.default_rng(314)
    for name, base, glow in (
        ("azure", (16, 28, 54), (36, 215, 255)),
        ("limestone", (26, 20, 48), (242, 64, 168)),
        ("indigo", (14, 18, 42), (255, 194, 52)),
    ):
        facade = Image.new("RGB", (256, 512), base)
        pen = ImageDraw.Draw(facade)
        for row in range(32):
            is_neon_band = (row % 8 == 2)
            for col in range(16):
                x0, y0 = col * 16, row * 16
                if is_neon_band:
                    pen.rectangle((x0 + 1, y0 + 5, x0 + 14, y0 + 9), fill=glow)
                elif window_rng.random() < 0.24:
                    lit = tuple(int(base[i] * 0.35 + glow[i] * 0.65) for i in range(3))
                    pen.rectangle((x0 + 2, y0 + 3, x0 + 13, y0 + 11), fill=lit)
                else:
                    dim = tuple(int(c * 1.25) for c in base)
                    pen.rectangle((x0 + 2, y0 + 3, x0 + 13, y0 + 11), fill=dim)
        facade.save(folder / f"{name}.jpg", quality=94)

    make_sky_sphere_and_texture(folder)
