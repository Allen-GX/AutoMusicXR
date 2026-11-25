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
    """Crisp racing asphalt with subtle rubber groove, white shoulders, and center dashes."""
    w, h = 512, 512
    u, v = np.meshgrid(np.linspace(-1.0, 1.0, w), np.arange(h))
    rng = np.random.default_rng(106)
    grain = rng.normal(0.0, 3.2, u.shape)
    rubber = 16.0 * np.exp(-(((np.abs(u) - 0.36) / 0.13) ** 2))
    joint = -14.0 * (v < 4) + 6.0 * ((v >= 4) & (v < 7))
    base = np.array([58.0, 68.0, 82.0])[None, None, :] + (grain - rubber + joint)[:, :, None]
    arr = np.clip(base, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img)
    draw.rectangle((14, 0, 24, h), fill=(225, 234, 245))
    draw.rectangle((w - 24, 0, w - 14, h), fill=(225, 234, 245))
    for y in range(32, h, 128):
        draw.rectangle((w // 2 - 5, y, w // 2 + 5, y + 58), fill=(236, 242, 248))
    img.save(path, quality=93)


def make_catch_texture(path: Path, accent_rgb: tuple[int, int, int], bg_rgb: tuple[int, int, int]) -> None:
    """Target landing pad texture with glowing chevron stripes."""
    w, h = 512, 512
    img = Image.new("RGB", (w, h), bg_rgb)
    draw = ImageDraw.Draw(img)
    for y in range(48, h, 96):
        pts = [
            (48, y + 42),
            (w // 2, y - 16),
            (w - 48, y + 42),
            (w - 48, y + 16),
            (w // 2, y - 42),
            (48, y + 16),
        ]
        draw.polygon(pts, fill=accent_rgb)
    draw.rectangle((12, 0, 26, h), fill=accent_rgb)
    draw.rectangle((w - 26, 0, w - 12, h), fill=accent_rgb)
    img.save(path, quality=93)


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
    """Full closed equirectangular sky sphere with vivid Trackmania azure sky & sunlit cumulus bands."""
    width, height = 2048, 1024
    yy, xx = np.mgrid[:height, :width]
    # v in [0, 1] from zenith (0) -> horizon (0.54) -> nadir (1.0)
    lat = (0.54 - yy / height) * pi  # positive above horizon, negative below
    above = np.clip(lat / (0.54 * pi), 0.0, 1.0)
    below = np.clip(-lat / (0.46 * pi), 0.0, 1.0)

    zenith_col = np.array([18.0, 96.0, 224.0])
    mid_sky_col = np.array([62.0, 162.0, 248.0])
    horizon_col = np.array([196.0, 232.0, 255.0])
    nadir_mist = np.array([142.0, 194.0, 236.0])

    # Crisp rapid transition from horizon mist into vivid azure blue!
    t_low = np.clip(above / 0.24, 0.0, 1.0)[:, :, None]
    t_high = np.clip((above - 0.24) / 0.76, 0.0, 1.0)[:, :, None]
    upper_sky = np.where(
        (above < 0.24)[:, :, None],
        horizon_col[None, None, :] * (1.0 - t_low**0.72) + mid_sky_col[None, None, :] * (t_low**0.72),
        mid_sky_col[None, None, :] * (1.0 - t_high**0.82) + zenith_col[None, None, :] * (t_high**0.82),
    )
    lower_sky = (
        horizon_col[None, None, :] * ((1.0 - below[:, :, None]) ** 0.75)
        + nadir_mist[None, None, :] * (1.0 - (1.0 - below[:, :, None]) ** 0.75)
    )
    sky = np.where((lat >= 0)[:, :, None], upper_sky, lower_sky)

    # Multi-octave seamless tileable sunlit cumulus & cirrus clouds
    rng = np.random.default_rng(77)
    noise = np.zeros((height, width), dtype=np.float64)
    for octave, weight in enumerate((0.46, 0.26, 0.15, 0.08, 0.05)):
        gh, gw = 6 * (2**octave), 12 * (2**octave)
        grid = rng.integers(0, 256, (gh, gw), dtype=np.uint8)
        grid[:, -1] = grid[:, 0]
        layer = np.asarray(Image.fromarray(grid).resize((width, height), Image.Resampling.BICUBIC)) / 255.0
        noise += layer * weight

    cloud_band = (
        0.95 * np.exp(-(((yy / height - 0.45) / 0.11) ** 2))
        + 0.72 * np.exp(-(((yy / height - 0.62) / 0.15) ** 2))
        + 0.38 * np.exp(-(((yy / height - 0.28) / 0.10) ** 2))
    )
    clouds = np.clip((noise - 0.47) * 4.1, 0.0, 0.92) * np.clip(cloud_band, 0.0, 1.0)
    cloud_col = np.where(
        (yy / height < 0.52)[:, :, None],
        np.array([255.0, 254.0, 252.0]),
        np.array([224.0, 238.0, 252.0]),
    )
    sky = sky * (1.0 - clouds[:, :, None]) + cloud_col * clouds[:, :, None]

    # Bright sunlit halo in upper-left sky
    sun_x, sun_y = width * 0.40, height * 0.33
    sun_core = np.exp(-((xx - sun_x) ** 2 + (yy - sun_y) ** 2) / (2.0 * 32.0**2))
    sun_halo = np.exp(-((xx - sun_x) ** 2 + (yy - sun_y) ** 2) / (2.0 * 110.0**2))
    sky += sun_halo[:, :, None] * np.array([58.0, 52.0, 34.0]) + sun_core[:, :, None] * np.array([95.0, 90.0, 72.0])

    Image.fromarray(np.clip(sky, 0, 255).astype(np.uint8)).save(folder / "daylight.jpg", quality=93)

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

    # Crisp PBR glass skyscraper curtain-wall textures
    window_rng = np.random.default_rng(314)
    for name, base in (
        ("azure", (92, 156, 198)),
        ("limestone", (206, 212, 218)),
        ("indigo", (72, 114, 156)),
    ):
        facade = Image.new("RGB", (256, 512), tuple(int(c * 0.68) for c in base))
        pen = ImageDraw.Draw(facade)
        for row in range(32):
            for col in range(16):
                x0, y0 = col * 16, row * 16
                refl = 11 * cos(col * 0.82 + row * 0.08) + 18 * (1.0 - row / 32.0)
                val = window_rng.uniform(-12, 12) + refl
                tint = tuple(int(np.clip(c + val, 0, 255)) for c in base)
                pen.rectangle((x0 + 1, y0 + 1, x0 + 14, y0 + 13), fill=tint)
                pen.line((x0, y0, x0, y0 + 15), fill=tuple(int(min(255, c * 0.82 + 48)) for c in base))
        facade.save(folder / f"{name}.jpg", quality=93)

    make_sky_sphere_and_texture(folder)
