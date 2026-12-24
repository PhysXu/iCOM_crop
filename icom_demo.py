"""生成可重复的合成 4D-STEM 数据，用已知的旋转和离焦演示实空间裁剪。

这是用梯度编码一阶矩的几何模型，仅用于演示与测试，不模拟多重散射。
"""

import numpy as np
from scipy.ndimage import convolve, gaussian_filter, shift
from scipy.special import expit


PARAMS = dict(
    center_x=15.5, center_y=15.5, radius_px=9.0,
    rotation_deg=32.0, shear=2/3,
)


def _sample(y, x, rng):
    """不同取向的两层六角晶格，含扭转叠层、孔洞与少量吸附原子。"""
    def texture(sigma):
        field = gaussian_filter(rng.normal(size=x.shape), sigma)
        return field / field.std()

    def rotate(x0, y0, angle):
        a = np.deg2rad(angle)
        c, s = np.cos(a), np.sin(a)
        return c * x0 + s * y0, c * y0 - s * x0

    def flake(cx, cy, angle, edges):
        # 六个晶面的法线依次相隔 60°。边缘加少量粗糙度。
        distances = [r - rotate(x - cx, y - cy, angle + 60 * i)[0]
                     for i, r in enumerate(edges)]
        return expit((np.minimum.reduce(distances) + 0.8 * texture(1.8)) / 0.95)

    def lattice(angle):
        # 以相邻晶格基向量为坐标，叠加两组强度不同的原子列。
        u, v = rotate(x + 0.45 * texture(12), y + 0.45 * texture(12), angle)
        v = v * (2 / np.sqrt(3))
        u = u - 0.5 * v
        u, v = u * (2 * np.pi / 8.8), v * (2 * np.pi / 8.8)

        def atoms(d):
            peaks = np.cos(u + d) + np.cos(v + d) + np.cos(u + v + 2 * d)
            return np.exp(0.93 * (peaks - 3))

        return atoms(0) + 0.65 * atoms(2 * np.pi / 3)

    lower = flake(91, 87, -15, [75, 77, 60, 68, 73, 61])
    lower *= 1 - flake(70, 60, -15, [15, 13, 16, 14, 12, 15])
    lower *= 1 - flake(129, 76, -15, [6] * 6)
    upper = flake(152, 111, 4, [47, 48, 48, 39, 39, 40])
    phi = lower * (0.25 + lattice(15))
    phi += upper * (0.25 + lattice(34))
    phi *= 1 + 0.05 * texture(5)
    for cx, cy in rng.uniform((14, 14), (202, 166), (23, 2)):
        phi += 0.6 * np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / 4)
    return phi + 0.025 * texture(2)


def generate_demo(path):
    """写入标准轴序 (scan_y, scan_x, q_y, q_x) 的 uint16 .npy 文件。"""
    rng = np.random.default_rng(431)
    ny, nx, nq = 180, 216, 32
    potential = _sample(*np.indices((ny, nx)), rng)
    gy, gx = np.gradient(potential)
    p = PARAMS
    a = np.deg2rad(p['rotation_deg'])
    c, s = np.cos(a), np.sin(a)
    # 用几何离焦圆斑平均非负投影势，独立生成盘外散射强度。
    disk_radius = 8.2
    blur = abs(p['shear']) * disk_radius
    axis = np.arange(-np.ceil(blur), np.ceil(blur) + 1)
    probe = np.clip(blur + 0.5 - np.hypot(axis[:, None], axis), 0, 1)
    adf = convolve(np.maximum(potential, 0), probe / probe.sum())
    data = np.empty((ny, nx, nq, nq), dtype=np.uint16)
    for iy, ix in np.ndindex(nq, nq):
        qx, qy = ix - p['center_x'], iy - p['center_y']
        r = np.hypot(qx, qy)
        # 探测器角度坐标转换到扫描坐标后，生成随角度变化的视差。
        dx, dy = c * qx - s * qy, s * qx + c * qy
        if r < p['radius_px'] + 1:
            offset = (p['shear'] * dy, p['shear'] * dx)
            signal = shift(gx * dx + gy * dy, offset, order=1, mode='nearest')
            disk = 350 * expit((disk_radius - r) / 0.22)
            counts = 0.15 + disk * np.maximum(1 + 0.18 * signal, 0.01)
        else:
            counts = 0.15 + 5.0 * (12 / r)**3 * adf
        data[:, :, iy, ix] = rng.poisson(counts)
    with open(path, 'wb') as output:
        np.save(output, data, allow_pickle=False)


def generate_nbed_demo(path):
    """A separated-disk scan with COM contrast and no imposed parallax.

    Synthetic illustration of the uncertainty fallback, not a multislice model.
    The scan has a folded edge, round voids and differently oriented domains.
    """
    rng = np.random.default_rng(163)
    h, w, n = 120, 144, 64
    y, x = np.indices((h, w))
    centers = rng.uniform((0, 0), (w, h), (36, 2))
    distance = (x[..., None]-centers[:, 0])**2 + (y[..., None]-centers[:, 1])**2
    domains = np.argmin(distance, axis=-1)
    crystal = rng.uniform(.65, 1.22, len(centers))[domains]
    phi = crystal * expit((x-.28*y-8-4*np.sin(.14*y))/1.2)
    phi += .54*expit((y+.32*x-82+5*np.cos(x/12))/1.3)
    for cx, cy, r in ((65, 54, 14), (87, 67, 5), (110, 30, 8), (50, 98, 4)):
        phi *= expit((np.hypot(x-cx, y-cy)-r)/.9)
    phi = gaussian_filter(phi, .9)
    gy, gx = np.gradient(phi)
    yy, xx = np.indices((n, n)) - (n-1)/2
    r = np.hypot(xx, yy)
    disk = 3000*expit((3.9-r)/.24)
    angle = np.deg2rad(38.)
    dx = np.cos(angle)*xx - np.sin(angle)*yy
    dy = np.cos(angle)*yy + np.sin(angle)*xx
    diffuse = 8*np.exp(-r/12.)
    spots = sum(62*expit((3.9-np.hypot(xx-20*np.cos(a), yy-20*np.sin(a)))/.22)
                for a in np.arange(6)*np.pi/3)
    # Write bounded scan strips so the demo needs no full in-memory cube.
    output = np.lib.format.open_memmap(path, 'w+', dtype='uint16', shape=(h, w, n, n))
    for i in range(h):
        gradient = gx[i, :, None, None]*dx + gy[i, :, None, None]*dy
        counts = disk*(1+.26*gradient) + .25 + phi[i, :, None, None]*(diffuse+spots)
        output[i] = rng.poisson(np.maximum(counts, 0.))
    output.flush()
    del output
