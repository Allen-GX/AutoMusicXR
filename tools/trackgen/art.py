"""Original coupe bodywork and a wraparound daylight skyline for the Portal."""

from math import pi, sin, cos
import numpy as np
from PIL import Image, ImageDraw


def loft(path, stations):
    # Each station is a transverse slice: bumper height, waist and roof.
    vertices = []
    for z, w, low, mid, top in stations:
        for x, y in (
            (-w * 0.83, low),
            (-w, mid),
            (-w * 0.84, top - 0.045),
            (-w * 0.57, top),
            (w * 0.57, top),
            (w * 0.84, top - 0.045),
            (w, mid),
            (w * 0.83, low),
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
    pts = np.array(vertices)
    normals = np.zeros_like(pts)
    for a, b, c in faces:
        n = np.cross(pts[b] - pts[a], pts[c] - pts[a])
        normals[[a, b, c]] += n
    normals /= np.maximum(1e-10, np.linalg.norm(normals, axis=1))[:, None]
    with path.open("w") as out:
        for p in pts:
            out.write("v %.4f %.4f %.4f\n" % tuple(p))
        for n in normals:
            out.write("vn %.5f %.5f %.5f\n" % tuple(n))
        for tri in faces:
            out.write("f " + " ".join(f"{i+1}//{i+1}" for i in tri) + "\n")


def generate_art(folder):
    loft(
        folder / "coachwork.obj",
        [
            (-1.98, 0.70, 0.18, 0.32, 0.38),
            (-1.67, 0.97, 0.17, 0.43, 0.56),
            (-1.02, 1.00, 0.16, 0.52, 0.68),
            (-0.60, 0.91, 0.15, 0.50, 0.61),
            (0.32, 0.93, 0.15, 0.52, 0.63),
            (1.03, 1.05, 0.17, 0.58, 0.78),
            (1.57, 1.02, 0.22, 0.56, 0.74),
            (1.86, 0.91, 0.32, 0.51, 0.61),
        ],
    )
    loft(
        folder / "canopy.obj",
        [
            (-1.10, 0.66, 0.52, 0.55, 0.58),
            (-0.48, 0.72, 0.54, 0.74, 0.96),
            (-0.17, 0.69, 0.58, 0.84, 1.04),
            (0.39, 0.67, 0.6, 0.84, 1.00),
            (1.12, 0.76, 0.65, 0.68, 0.73),
        ],
    )
    # Repeating asphalt with rubbed-in rubber along the two tire lines and an expansion joint.
    u, v = np.meshgrid(np.linspace(-1, 1, 256), np.arange(256))
    grain = np.random.default_rng(106).normal(0, 2.6, u.shape)
    rubber = 14 * np.exp(-(((abs(u) - 0.34) / 0.11) ** 2))
    value = grain - rubber - 12 * (v < 2) + 5 * (v == 2) + 5 * np.abs(u)
    asphalt = np.clip(np.array([94, 106, 120]) + value[:, :, None], 0, 255).astype(
        np.uint8
    )
    Image.fromarray(asphalt).save(folder / "asphalt.jpg", quality=92)
    # Glazed curtain wall, mullions, closed blinds and reflected strips of sky.
    window_rng = np.random.default_rng(314)
    for name, base in (
        ("azure", (104, 158, 184)),
        ("limestone", (171, 171, 157)),
        ("indigo", (95, 131, 160)),
    ):
        facade = Image.new("RGB", (256, 512), tuple(int(c * 0.72) for c in base))
        pen = ImageDraw.Draw(facade)
        for row in range(32):
            for col in range(16):
                x0, y0 = col * 16, row * 16
                reflection = (
                    9 * cos(col * 0.87 + row * 0.06)
                    + 7 * cos(row * 0.4)
                    + 16 * (1 - row / 32)
                )
                value = window_rng.uniform(-13, 13) + reflection
                tint = tuple(int(np.clip(c + value, 0, 255)) for c in base)
                pen.rectangle((x0 + 1, y0 + 1, x0 + 14, y0 + 13), fill=tint)
                if window_rng.random() < 0.2:
                    pen.rectangle(
                        (x0 + 2, y0 + 1, x0 + 13, y0 + int(window_rng.integers(3, 9))),
                        fill=tuple(int(c * 0.79 + 42) for c in tint),
                    )
                pen.line(
                    (x0, y0, x0, y0 + 15), fill=tuple(int(c * 0.75 + 45) for c in base)
                )
        facade.save(folder / (name + ".jpg"), quality=93)
    width, height = 2048, 768
    yy, xx = np.mgrid[:height, :width]
    horizon = height * 0.56
    elev = np.clip((horizon - yy) / horizon, 0, 1)
    sky = (
        np.array([249, 228, 188])[None, None, :] * (1 - elev[:, :, None] ** 0.58)
        + np.array([54, 154, 225]) * elev[:, :, None] ** 0.58
    )
    rng = np.random.default_rng(41)
    noise = np.zeros_like(elev)
    for i, weight in enumerate((0.48, 0.25, 0.15, 0.075, 0.045)):
        field = rng.integers(0, 256, (5 * 2**i, 16 * 2**i), dtype=np.uint8)
        field[:, -1] = field[:, 0]
        plane = Image.fromarray(field).resize((width, height), Image.Resampling.BICUBIC)
        noise += np.asarray(plane) / 255 * weight
    cloud = np.clip((noise - 0.46) * 4.5, 0, 0.93) * np.clip(elev * 7, 0, 1)
    sun = np.exp(-((xx - width * 0.52) ** 2 + (yy - horizon + 55) ** 2) / (2 * 48**2))
    sky = sky * (1 - cloud[:, :, None]) + np.array([255, 249, 230]) * cloud[:, :, None]
    sky += sun[:, :, None] * 48
    img = Image.fromarray(np.uint8(np.clip(sky, 0, 255)))
    draw = ImageDraw.Draw(img)
    for level, (color, shadow) in enumerate(
        [((178, 195, 199), (158, 178, 188)), ((144, 169, 177), (119, 149, 168))]
    ):
        x = -20
        while x < width:
            w = int(rng.integers(5, 24))
            tip = int(
                horizon + rng.integers(-36, 18) + 14 * level - 20 * cos(x * 0.013)
            )
            if rng.random() < 0.08:
                tip -= int(rng.integers(12, 28))
            draw.rectangle((x, tip, x + w, height), fill=color)
            draw.rectangle((x + w * 0.63, tip, x + w, height), fill=shadow)
            if w > 11:
                for sy in range(tip + 4, int(horizon) + 40, 5):
                    draw.line((x + 1, sy, x + w - 1, sy), fill=shadow)
            x += w + int(rng.integers(0, 5))
    img.save(folder / "daylight.jpg", quality=92)
    with (folder / "panorama.obj").open("w") as out:
        for i in range(65):
            angle = 2 * pi * i / 64
            for y in (-55, 55):
                out.write(f"v {88*sin(angle):.5f} {y} {-88*cos(angle):.5f}\n")
            out.write(f"vt {i/64:.6f} 0\nvt {i/64:.6f} 1\n")
        for i in range(64):
            a = 2 * i + 1
            for tri in ((a, a + 2, a + 1), (a + 1, a + 2, a + 3)):
                out.write("f " + " ".join(f"{j}/{j}" for j in tri) + "\n")
