"""Geometry shared by combat targeting and collision."""
from math import hypot


def unit(x, y):
    length = hypot(x, y)
    return (x / length, y / length) if length else (0.0, 0.0)


def segment_box(x, y, dx, dy, left, top, right, bottom):
    """First intersection parameter on the closed segment, or None."""
    enter, leave = 0.0, 1.0
    for origin, delta, low, high in ((x, dx, left, right), (y, dy, top, bottom)):
        if delta == 0:
            if not low <= origin <= high:
                return None
            continue
        a, b = (low - origin) / delta, (high - origin) / delta
        enter = max(enter, min(a, b))
        leave = min(leave, max(a, b))
        if enter > leave:
            return None
    return enter


def box_hits(x, y, fx, fy, length, width, target):
    """Overlap a directional rectangle with the target's square collision box."""
    a, b, h = length / 2, width / 2, target.size / 2
    dx, dy = target.x - (x + fx * a), target.y - (y + fy * a)
    ax, ay = abs(fx), abs(fy)
    # Separating axes: two world axes, the attack's forward axis and its side axis.
    return (abs(dx) <= a * ax + b * ay + h and
            abs(dy) <= a * ay + b * ax + h and
            abs(dx * fx + dy * fy) <= a + h * (ax + ay) and
            abs(-dx * fy + dy * fx) <= b + h * (ax + ay))


def circle_hits(x, y, radius, target):
    half = target.size / 2
    dx = max(0, abs(target.x - x) - half)
    dy = max(0, abs(target.y - y) - half)
    return dx * dx + dy * dy <= radius * radius
