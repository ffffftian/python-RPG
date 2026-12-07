# -*- coding: utf-8 -*-
"""Bake articulated sprite frames from the supplied character art (requires Pillow)."""
from argparse import ArgumentParser
from math import atan2, cos, degrees, hypot, radians, sin, sqrt, tau
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
SOURCE = ASSETS / '英雄和怪物' / '英雄模型和怪物模型.png'
CELL, ANCHOR, SAMPLE = 96, (48, 69), 3
SIDE = CELL * SAMPLE
RETUNE_ALPHA = [max(0, min(255, round((value - 155) * 255 / 72))) for value in range(256)]

# The crops select the large transparent models, above the original sample frames.
MODELS = {
    'mage': ((492, 20, 767, 292), 33, .50),
    'archer': ((831, 32, 1081, 292), 32, .49),
    'priest': ((1148, 24, 1405, 292), 34, .50),
    'slime': ((60, 500, 270, 669), 16, .50),
    'bat': ((300, 470, 600, 669), 17, .50),
    'goblin': ((620, 450, 905, 673), 30, .66),
    'skeleton': ((958, 465, 1184, 678), 32, .58),
    'orc': ((1202, 442, 1513, 680), 45, .61),
}
HEROES = ('mage', 'archer', 'priest')

# Wrist landmarks and sleeve widths keep the source cutouts attached to their joints.
JOINTS = {
    'mage': ((77, 60), (25, 67), 1.25),
    'archer': ((82, 55), (27, 65), 1.45),
    'priest': ((80, 53), (23, 66), 1.55),
    'goblin': ((33, 72), (92, 78), 1.6),
    'skeleton': ((23, 70), (82, 60), .8),
    'orc': ((23, 69), (91, 78), 2.7),
}

# Coordinates are percentages in each trimmed model. Each entry has a joint and a cutout.
RIGS = {
    'mage': {
        'legs': (((42, 78), [(37, 76), (54, 76), (50, 91), (50, 101), (29, 101), (32, 86)]),
                 ((59, 77), [(51, 76), (70, 76), (69, 101), (52, 101)])),
        'gear': ((62, 50), [(64, 50), (77, 43), (82, 28), (82, 21), (102, 14), (102, 42),
                             (80, 55), (76, 65), (68, 98), (62, 98), (67, 68), (60, 57)]),
        'off': ((32, 51), [(30, 50), (42, 50), (41, 59), (27, 74), (18, 72), (22, 63)]),
        'head': ([(27, 35), (53, 29), (68, 33), (69, 46), (60, 55), (43, 52), (30, 47)],
                 ('#342136', '#532c4b', '#9e5872', '#c77a8c')),
    },
    'archer': {
        'legs': (((34, 75), [(26, 75), (49, 75), (44, 101), (19, 101), (21, 88)]),
                 ((53, 75), [(46, 72), (61, 73), (70, 87), (78, 101), (48, 101)])),
        'gear': ((59, 50), [(59, 47), (71, 42), (76, 31), (78, 12), (101, 12), (101, 52),
                             (89, 75), (69, 89), (61, 78), (73, 65), (66, 60), (56, 59)]),
        'off': ((30, 49), [(29, 44), (42, 50), (40, 63), (35, 73), (23, 72), (20, 62), (21, 53)]),
        'head': ([(28, 31), (52, 28), (66, 29), (67, 42), (59, 50), (39, 46), (28, 40)],
                 ('#252e1e', '#354825', '#597643', '#8d9f57')),
    },
    'priest': {
        'legs': (((34, 83), [(22, 92), (47, 92), (47, 101), (20, 101)]),
                 ((55, 82), [(47, 92), (68, 92), (69, 101), (47, 101)])),
        'gear': ((60, 48), [(66, 42), (72, 34), (72, 1), (101, 0), (101, 32), (84, 51),
                             (80, 64), (74, 100), (68, 100), (72, 66), (55, 58), (54, 52)]),
        'off': ((28, 47), [(24, 44), (37, 46), (34, 60), (26, 74), (13, 74), (12, 62), (17, 52)]),
        'head': ([(23, 29), (55, 18), (64, 26), (64, 40), (60, 49), (42, 54), (28, 43)],
                 ('#573927', '#926038', '#c79659', '#edd694')),
    },
    'goblin': {
        'legs': (((56, 77), [(47, 75), (66, 76), (62, 101), (40, 101)]),
                 ((78, 76), [(67, 74), (86, 73), (92, 101), (67, 101)])),
        'gear': ((45, 58), [(0, 27), (33, 19), (42, 44), (42, 57), (51, 64), (46, 83), (29, 84), (0, 76)]),
        'head': ([(43, 27), (60, 20), (78, 24), (82, 39), (77, 51), (64, 58), (44, 53)],
                 ('#2c3a23', '#40512b', '#5c7134', '#708749')),
        'off': ((85, 54), [(81, 48), (92, 46), (101, 54), (101, 85), (90, 91), (79, 85), (77, 71)]),
    },
    'skeleton': {
        'legs': (((49, 70), [(42, 69), (57, 70), (55, 83), (48, 101), (27, 101), (35, 86)]),
                 ((65, 70), [(58, 69), (70, 68), (77, 84), (84, 101), (63, 101), (58, 85)])),
        'gear': ((40, 49), [(35, 42), (29, 56), (22, 47), (11, 18), (0, 17), (0, 65), (14, 83),
                             (29, 85), (33, 70), (41, 62), (47, 49)]),
        'head': ([(40, 20), (49, 14), (70, 17), (74, 30), (67, 43), (50, 41), (39, 32)],
                 ('#70685a', '#928a78', '#bbb5a3', '#d9d5c8')),
        'off': ((73, 44), [(73, 38), (85, 41), (102, 41), (101, 80), (88, 85), (76, 76), (67, 58)]),
    },
    'orc': {
        'legs': (((45, 78), [(35, 74), (58, 74), (58, 90), (51, 101), (32, 101), (30, 92)]),
                 ((70, 78), [(58, 74), (80, 73), (85, 93), (91, 101), (62, 101), (60, 90)])),
        'gear': ((37, 46), [(33, 44), (42, 49), (39, 66), (43, 82), (38, 90), (18, 86), (0, 73), (0, 42), (23, 39)]),
        'head': ([(38, 26), (48, 17), (68, 17), (75, 28), (73, 44), (65, 52), (48, 50), (36, 43)],
                 ('#4d2226', '#6d3336', '#904947', '#a9544b')),
        'off': ((83, 45), [(79, 38), (90, 40), (101, 50), (104, 88), (92, 93), (81, 83), (76, 70), (73, 59)]),
    },
}

# Per-frame torso lean, weapon angle/shift, free arm angle/shift, foot spread.
ATTACKS = {
    'mage': [(-2, -10, -1, 0, 10, 0, 0, 1), (-4, -23, -2, -1, 16, 0, 0, 2),
             (-5, -30, -3, -2, 30, 1, -2, 3), (7, 30, 5, -4, -26, 2, -3, 5),
             (3, 18, 3, -1, -12, 1, -1, 3), (0, 8, 1, 0, -5, 0, 0, 1)],
    'priest': [(-2, -12, -1, -1, 11, 1, -1, 1), (-3, -21, -2, -2, 21, 2, -3, 2),
               (-3, -30, -2, -3, 30, 3, -4, 2), (6, 26, 4, -3, -18, 2, -2, 4),
               (3, 15, 2, -1, -9, 1, -1, 2), (1, 5, 1, 0, -3, 0, 0, 1)],
    'goblin': [(4, -16, 0, -1, 8, 0, 0, 1), (9, -43, -1, -2, 18, -1, -2, 2),
               (12, -58, -2, -2, 15, -2, -2, 3), (-13, 77, -5, -1, -25, -2, -3, 5),
               (-8, 48, -3, 1, -12, -1, 0, 3), (-2, 13, -1, 0, -4, 0, 0, 1)],
    'skeleton': [(0, -18, 0, 0, 12, -1, -2, 1), (4, -37, 0, -2, 21, -2, -4, 2),
                 (8, -47, 1, -3, 32, -4, -5, 3), (-9, 51, -5, -2, 8, -2, -2, 4),
                 (-4, 32, -2, 1, 2, -1, -1, 2), (0, 9, -1, 0, 0, 0, 0, 1)],
    'orc': [(4, -20, 1, -4, 11, -1, -2, 1), (8, -42, 0, -8, 26, -5, -6, 3),
            (12, -62, -1, -11, 37, -8, -10, 4), (-15, 32, -10, 6, -32, -9, -1, 6),
            (-10, 16, -6, 7, -15, -6, 1, 4), (-3, 5, -2, 2, -4, -2, 0, 2)],
}
SIGNATURES = {
    'mage': [(-3, -19, -1, -2, 27, 1, -2, 2), (-6, -33, -3, -3, 42, 3, -3, 3),
             (-8, -45, -4, -5, 46, 3, -4, 4), (11, 49, 7, -6, -40, 3, 1, 6),
             (5, 27, 4, -2, -22, 1, 0, 4), (1, 10, 1, 0, -7, 0, 0, 2)],
    'priest': [(-2, -11, -2, -2, 22, 2, -2, 1), (-4, -16, -6, -6, 60, 5, -6, 2),
               (-3, -12, -8, -10, 83, 8, -11, 2), (0, -9, -8, -9, 72, 7, -9, 4),
               (1, -7, -6, -5, 49, 3, -5, 3), (0, -3, -2, -2, 20, 1, -2, 1)],
}


def canvas():
    return Image.new('RGBA', (SIDE, SIDE))


def scaled_points(points):
    return [(round(x * SAMPLE), round(y * SAMPLE)) for x, y in points]


def warp(image, pivot, angle=0, dx=0, dy=0, sx=1, sy=1):
    """Inverse affine transform in canvas coordinates, with an explicit joint pivot."""
    cx, cy = (value * SAMPLE for value in pivot)
    tx, ty = cx + dx * SAMPLE, cy + dy * SAMPLE
    cos_a, sin_a = cos(radians(angle)), sin(radians(angle))
    a, b = cos_a / sx, sin_a / sx
    d, e = -sin_a / sy, cos_a / sy
    return image.transform(image.size, Image.Transform.AFFINE,
                           (a, b, cx - a * tx - b * ty, d, e, cy - d * tx - e * ty),
                           Image.Resampling.BICUBIC)


def paste_model(source, kind):
    crop, height, center = MODELS[kind]
    image = source.crop(crop)
    alpha = image.getchannel('A').point(RETUNE_ALPHA)
    image.putalpha(alpha)
    image = image.crop(alpha.getbbox())
    width = height * image.width / image.height
    image = image.resize((round(width * SAMPLE), height * SAMPLE), Image.Resampling.LANCZOS)
    x, y = ANCHOR[0] - center * width, ANCHOR[1] - height
    result = canvas()
    result.alpha_composite(image, (round(x * SAMPLE), round(y * SAMPLE)))
    return result, lambda px, py: (x + px / 100 * width, y + py / 100 * height)


def mask_polygon(points):
    mask = Image.new('L', (SIDE, SIDE))
    ImageDraw.Draw(mask).polygon(scaled_points(points), fill=255)
    return mask


def masked(image, mask):
    result = image.copy()
    result.putalpha(ImageChops.multiply(image.getchannel('A'), mask))
    return result


def draw_back(image, project, part):
    polygon, palette = part
    mask = mask_polygon([project(*xy) for xy in polygon])
    left, top, right, bottom = mask.getbbox()
    detail = canvas()
    draw = ImageDraw.Draw(detail)
    draw.rectangle((left, top, right, bottom), fill=palette[0])
    for i in range(4):
        off = max(2, (right - left) // 6)
        x = left + i * off
        draw.polygon([(x, top), (x + off * 2, top), (x + off, bottom), (x - off, bottom)], fill=palette[1 + i % 3])
    mask = ImageChops.multiply(mask, image.getchannel('A'))
    result = image.copy()
    result.paste(detail, (0, 0), mask)
    return result


def make_rig(model, project, spec):
    whole = Image.new('L', (SIDE, SIDE), 255)
    cuts = {}
    # Hands and staff ends must not be consumed by the overlapping leg masks.
    limbs = dict(gear=spec['gear'], off=spec['off'], near=spec['legs'][0], far=spec['legs'][1])
    for name, (joint, polygon) in limbs.items():
        cut = mask_polygon([project(*xy) for xy in polygon])
        cut = ImageChops.multiply(cut, whole)
        cuts[name] = cut
        whole = ImageChops.subtract(whole, cut)
    fragments = components(ImageChops.multiply(model.getchannel('A'), whole))
    supports = {name: ImageChops.multiply(model.getchannel('A'), cut).filter(ImageFilter.MaxFilter(9))
                for name, cut in cuts.items()}
    # Approximate polygons can leave fingertips or boot edges on the stationary torso.
    # Assign these disconnected source pixels to the adjoining moving limb.
    for fragment in sorted(fragments, key=len, reverse=True)[1:]:
        owner = max(supports, key=lambda name: sum(supports[name].getpixel(point) for point in fragment))
        cut_pixels = cuts[owner].load()
        body_pixels = whole.load()
        for point in fragment:
            cut_pixels[point] = 255
            body_pixels[point] = 0
    parts = {name: (masked(model, cut.filter(ImageFilter.MaxFilter(5))), project(*limbs[name][0]))
             for name, cut in cuts.items()}
    torso = masked(model, whole)
    return parts, torso


def components(alpha, threshold=24):
    pixels = alpha.load()
    bounds = alpha.getbbox()
    if bounds is None:
        return []
    left, top, right, bottom = bounds
    remaining = {(x, y) for y in range(top, bottom) for x in range(left, right) if pixels[x, y] >= threshold}
    result = []
    while remaining:
        pending = [remaining.pop()]
        region = []
        while pending:
            x, y = pending.pop()
            region.append((x, y))
            for dx, dy in ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
                neighbor = x + dx, y + dy
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    pending.append(neighbor)
        result.append(region)
    return result


def moved_point(point, joint, angle, dx=0, dy=0):
    x, y = point[0] - joint[0], point[1] - joint[1]
    a = radians(angle)
    return joint[0] + cos(a) * x - sin(a) * y + dx, joint[1] + sin(a) * x + cos(a) * y + dy


def joint_texture(model, joint, radius):
    x, y = scaled_points([joint])[0]
    r = max(2, round(radius * SAMPLE))
    patch = model.crop((x - r, y - r, x + r + 1, y + r + 1))
    opaque = [(px, py, patch.getpixel((px, py))) for py in range(patch.height)
              for px in range(patch.width) if patch.getpixel((px, py))[3] > 160]
    if not opaque:
        raise ValueError(f'Joint outside source silhouette: {joint}')
    # Extend the original sleeve texture only across the exposed joint, not the whole body.
    for py in range(patch.height):
        for px in range(patch.width):
            if patch.getpixel((px, py))[3] < 255:
                color = min(opaque, key=lambda pixel: (pixel[0] - px) ** 2 + (pixel[1] - py) ** 2)[2]
                patch.putpixel((px, py), (*color[:3], 255))
    return patch


def connect_joint(layer, texture, start, end, radius):
    length = hypot(end[0] - start[0], end[1] - start[1])
    patch = texture.resize((max(1, round((length + radius * 2) * SAMPLE)),
                            max(1, round(radius * 2 * SAMPLE))), Image.Resampling.BICUBIC)
    mask = Image.new('L', patch.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, patch.width - 1, patch.height - 1),
                                          radius=patch.height // 2, fill=255)
    patch.putalpha(mask)
    connector = canvas()
    connector.alpha_composite(patch, (round((start[0] - radius) * SAMPLE),
                                      round((start[1] - radius) * SAMPLE)))
    angle = degrees(atan2(end[1] - start[1], end[0] - start[0]))
    layer.alpha_composite(warp(connector, start, angle))


def limb_pose(joint, wrist, angle, dx, dy):
    target = moved_point(wrist, joint, angle, dx, dy)
    length = hypot(wrist[0] - joint[0], wrist[1] - joint[1])
    reach = hypot(target[0] - joint[0], target[1] - joint[1])
    # A lunge moves the arm through the shoulder; it cannot lengthen the arm indefinitely.
    if reach > length * 1.2:
        scale = length * 1.2 / reach
        dx += joint[0] + (target[0] - joint[0]) * scale - target[0]
        dy += joint[1] + (target[1] - joint[1]) * scale - target[1]
    return angle, dx, dy


def draw_legs(frame, parts, textures, walk, spread, gait, phase=None):
    for side, sign in (('far', 1), ('near', -1)):
        leg, joint = parts[side]
        kick = walk * sign
        angle = 11 * kick + spread * sign * 1.5
        lift = max(0, kick if phase is None else phase * sign) * 1.7
        height = ANCHOR[1] - joint[1]
        stretch = max(.7, (height - gait - lift) / height)
        root = (joint[0], joint[1] + gait)
        connect_joint(frame, textures[side], root, root, 1.5)
        frame.alpha_composite(warp(leg, joint, angle=angle, dy=gait, sy=stretch))


def articulated(parts, torso, pose, local_pivot, textures, wrists, radius, walk=0, gait=0, depth=0, phase=None):
    lean, weapon, wx, wy, free, ax, ay, spread = pose
    frame, upper = canvas(), canvas()
    draw_legs(frame, parts, textures, walk, spread, gait, phase)
    upper.alpha_composite(torso)
    for name, angle, dx, dy, wrist in (('off', free, ax, ay, wrists[1]),
                                        ('gear', weapon, wx, wy, wrists[0])):
        limb, shoulder = parts[name]
        angle, dx, dy = limb_pose(shoulder, wrist, angle, dx, dy)
        connect_joint(upper, textures[name], shoulder, (shoulder[0] + dx, shoulder[1] + dy), radius)
        upper.alpha_composite(warp(limb, shoulder, angle, dx, dy))
    frame.alpha_composite(warp(upper, local_pivot, lean, dx=depth * .4, dy=gait))
    return frame


def elbow_point(shoulder, wrist, upper_length, lower_length, bend=1):
    dx, dy = wrist[0] - shoulder[0], wrist[1] - shoulder[1]
    distance = max(.001, hypot(dx, dy))
    reach = min(distance, upper_length + lower_length - .001)
    along = (upper_length ** 2 - lower_length ** 2 + reach ** 2) / (2 * reach)
    across = sqrt(max(0, upper_length ** 2 - along ** 2)) * bend
    return shoulder[0] + (along * dx - across * dy) / distance, shoulder[1] + (along * dy + across * dx) / distance


def archer_attack(parts, torso, project, textures, stage, direction, charged):
    frame, upper = canvas(), canvas()
    draw_legs(frame, parts, textures, 0, 1.2, 0)
    upper.alpha_composite(torso)
    strength = 1 if charged else .8
    lift = (0, 1.2, 1.8, 1.8, .7, 0)[stage]
    grip = project(78, 54)
    grip = (grip[0] + (0, .7, 1, .6, .3, 0)[stage], grip[1] - lift)
    aim = {'right': 0, 'down': 90, 'up': -90}[direction]
    if direction != 'right':
        grip = project(55, 66 if direction == 'down' else 39)
    aim += (0, -2, -2, 0, 1, 0)[stage]
    a = radians(aim)
    forward, cross = (cos(a), sin(a)), (-sin(a), cos(a))

    def point(x, y):
        return grip[0] + forward[0] * x + cross[0] * y, grip[1] + forward[1] * x + cross[1] * y

    pull = (4.2, 6.5, 8.7)[stage] * strength if stage < 3 else 2
    nock = point(-pull, 0)
    tip_x = -2 - (.11 * pull if stage < 3 else 0)
    top, bottom = point(tip_x, -9.3), point(tip_x, 9.3)
    draw = ImageDraw.Draw(upper)
    draw.line(scaled_points((top, nock, bottom)), fill='#d8cfb0', width=2)
    # Only the string snaps forward on release; the drawing hand recoils by the cheek.
    resting = project(27, 65)
    recover = (0, 0, 0, 0, .5, 1)[stage]
    drawn = nock if stage < 3 else point(-8.7 * strength - .6, -.3)
    draw_hand = tuple(drawn[i] * (1 - recover) + resting[i] * recover for i in range(2))
    for name, hand, lengths, bend in (('gear', grip, (5.4, 5.4), 1),
                                       ('off', draw_hand, (6.1, 6.1), 1)):
        shoulder = parts[name][1]
        elbow = elbow_point(shoulder, hand, *lengths, bend)
        connect_joint(upper, textures[name], shoulder, elbow, 1.5)
        connect_joint(upper, textures[name], elbow, hand, 1.15)

    # A continuous bow curve avoids rotating a cutout that also contains the forearm.
    bow = []
    for i in range(25):
        t = i / 24
        bow.append(point(tip_x + (1 - tip_x) * sin(t * tau / 2), -9.3 + 18.6 * t))
    draw = ImageDraw.Draw(upper)
    draw.line(scaled_points(bow), fill='#4c301c', width=7)
    draw.line(scaled_points(bow), fill='#bb8b43', width=4)
    draw.line(scaled_points((point(.9, -1.4), point(.9, 1.4))), fill='#6c4a29', width=5)
    if stage < 3:
        tip = point(5, 0)
        draw.line(scaled_points((nock, tip)), fill='#d8c396', width=2)
        draw.polygon(scaled_points((tip, point(2.7, -1), point(2.7, 1))), fill='#e6e9db')
    for hand in (grip, draw_hand):
        hx, hy = scaled_points([hand])[0]
        draw.ellipse((hx - 3, hy - 3, hx + 3, hy + 3), fill='#e3b680', outline='#745032', width=1)
    frame.alpha_composite(upper)
    return frame


def biped_frames(model, project, kind, direction):
    spec = RIGS[kind]
    is_hero = kind in HEROES
    if direction == 'up':
        model = draw_back(model, project, spec['head'])
    parts, torso = make_rig(model, project, spec)
    gear_wrist, off_wrist, radius = JOINTS[kind]
    wrists = project(*gear_wrist), project(*off_wrist)
    textures = {name: joint_texture(model, pivot, radius if name in ('gear', 'off') else 1.5)
                for name, (_, pivot) in parts.items()}
    joint = project(53, 74)
    frames = [model]
    stride = {'archer': 1.15, 'priest': .66, 'goblin': 1.25, 'orc': .86}.get(kind, 1)
    for i in range(6):
        tick = i * tau / 6
        k = sin(tick) * stride
        rise = -.45 * (1 - cos(tick * 2)) * (1.3 if kind == 'orc' else 1)
        pose = (2 * k, 7 * k, .6 * k, -.7, -14 * k, -.75 * k, -.55, 0)
        frames.append(articulated(parts, torso, pose, joint, textures, wrists, radius,
                                  walk=k, gait=rise, phase=cos(tick) * stride))
    attack_sequences = [] if kind == 'archer' else [ATTACKS[kind]]
    if kind == 'archer':
        frames.extend(archer_attack(parts, torso, project, textures, stage, direction, charged)
                      for charged in (False, True) for stage in range(6))
    elif is_hero:
        attack_sequences.append(SIGNATURES[kind])
    for sequence in attack_sequences:
        for index, pose in enumerate(sequence):
            # The weapon arm also sweeps vertically on use when facing up/down.
            pose = list(pose)
            if not is_hero:
                pose[1] = -pose[1]
            toward = -1 if direction == 'up' else 1 if direction == 'down' else 0
            if toward and index == 3:
                rotation = (65 if is_hero else -58) * toward
                pose[1] += rotation * (.58 if kind == 'priest' else 1)
                pose[3] += 5 * toward
            gait = 1.4 if index == 3 and kind == 'orc' else -.8 if index in (1, 2) else 0
            frames.append(articulated(parts, torso, pose, joint, textures, wrists, radius,
                                      walk=.4 if index < 3 else -.65, gait=gait, depth=toward))
    if direction in ('up', 'down'):
        frames = [warp(frame, ANCHOR, sx=.91 if direction == 'up' else .89) for frame in frames]
    return frames


def slime_frames(model, direction):
    direction_x = 1 if direction == 'right' else 0
    direction_y = 1 if direction == 'down' else -1 if direction == 'up' else 0
    walk = ((1.17, .78, 0), (.99, 1.02, -2), (.90, 1.14, -5), (.96, 1.02, -6),
            (1.04, .95, -3), (1.19, .78, 0))
    frames = [model, *[warp(model, ANCHOR, dx=direction_x * i * .35, dy=lift, sx=w, sy=h)
                       for i, (w, h, lift) in enumerate(walk)]]
    hit = ((1.10, .86, 0, 0), (1.25, .68, -1, 0), (1.35, .54, -1, 0),
           (.90, 1.18, 5, -5), (1.27, .69, 3, 0), (1.05, 1.02, 1, -1))
    frames.extend(warp(model, ANCHOR, dx=direction_x * lunge, dy=lift + direction_y * lunge * .56,
                       sx=w, sy=h) for w, h, lunge, lift in hit)
    return frames


def bat_frames(model, project, direction):
    if direction == 'up':
        model = draw_back(model, project, ([(39, 42), (62, 42), (64, 58), (59, 66), (40, 67), (36, 57)],
                                         ('#262033', '#382846', '#493450', '#59405e')))
    left = mask_polygon([project(*xy) for xy in [(0, 0), (34, 0), (44, 33), (35, 74), (0, 72)]])
    right = mask_polygon([project(*xy) for xy in [(63, 0), (100, 0), (100, 71), (66, 70), (58, 46)]])
    wings = masked(model, left), masked(model, right)
    body = masked(model, ImageOps.invert(ImageChops.lighter(left, right)))
    joints = project(36, 55), project(64, 55)
    to_side = int(direction == 'right')
    frames = []
    sheet = ((0, 0, 1, 0), (25, -2, 1.04, 0), (15, -1, .99, 1), (-5, 1, 1, 1),
             (-32, 2, .95, .5), (-20, 1, .98, -.5), (12, -1, 1, -.5),
             (-18, 1, .85, 0), (-36, 2, .67, -1), (-49, 3, .55, -2),
             (29, -3, 1.21, 4), (12, -2, 1.08, 2), (-21, 1, .92, 1))
    for angle, dy, spread, drift in sheet:
        frame = canvas()
        frame.alpha_composite(warp(wings[0], joints[0], angle, dx=drift * to_side, dy=dy - 6, sx=spread))
        frame.alpha_composite(warp(wings[1], joints[1], -angle, dx=drift * to_side, dy=dy - 6, sx=spread))
        frame.alpha_composite(warp(body, ANCHOR, angle=5 * to_side, dx=drift * to_side, dy=dy - 6))
        frames.append(frame)
    return frames


def finish(frame, preserve_thin_details=False):
    # Keep a clean pixel edge once the joint transforms have been baked.
    sprite = frame.resize((CELL, CELL), Image.Resampling.LANCZOS)
    threshold = 24 if preserve_thin_details else 70
    sprite.putalpha(sprite.getchannel('A').point(lambda alpha: 0 if alpha < threshold else min(255, alpha + 35)))
    bounds = sprite.getbbox()
    if bounds and (bounds[0] < 1 or bounds[1] < 1 or bounds[2] > CELL - 1 or bounds[3] > CELL - 1):
        raise ValueError(f'Clipped frame at {bounds}')
    return sprite


def build(kind, source):
    model, project = paste_model(source, kind)
    if kind == 'slime':
        make_frames = lambda direction: slime_frames(model, direction)
    elif kind == 'bat':
        make_frames = lambda direction: bat_frames(model, project, direction)
    else:
        make_frames = lambda direction: biped_frames(model, project, kind, direction)
    preserve = kind in RIGS
    right = [finish(frame, preserve) for frame in make_frames('right')]
    rows = [[finish(frame, preserve) for frame in make_frames('down')],
            [finish(frame, preserve) for frame in make_frames('up')],
            [ImageOps.mirror(frame) for frame in right], right]
    if kind in ('skeleton', 'goblin', 'orc'):
        rows[2], rows[3] = rows[3], rows[2]  # Masters face left.
    output = Image.new('RGBA', (CELL * len(right), CELL * len(rows)))
    for row, frames in enumerate(rows):
        for index, frame in enumerate(frames):
            output.alpha_composite(frame, (index * CELL, row * CELL))
    return output


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ASSETS / 'motion')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with Image.open(SOURCE) as source:
        for kind in MODELS:
            filename = f'{kind}.png'
            try:
                sheet = build(kind, source)
            except ValueError as error:
                raise ValueError(f'{filename}: {error}') from error
            sheet.save(args.output / filename)


if __name__ == '__main__':
    main()
