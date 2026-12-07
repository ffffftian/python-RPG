"""Build the knight motion sheet from the project's pixel art. Run from any folder."""
from math import cos, sin, pi
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
CELL = 48
PIVOT = (24, 37)


def base_frame(sheet, column):
    return sheet.crop((column * 32, 96, (column + 1) * 32, 128))


def put_body(frame, dx=0, dy=0):
    canvas = Image.new('RGBA', (CELL, CELL))
    canvas.alpha_composite(frame, (PIVOT[0] - 16 + dx, PIVOT[1] - 32 + dy))
    return canvas


def sheathe(frame):
    frame = frame.copy()
    ImageDraw.Draw(frame).polygon([(19, 24), (31, 26), (31, 30), (22, 28)], fill=(0, 0, 0, 0))
    return frame


def vertical_frame(source, back, step):
    frame = Image.new('RGBA', (32, 32))
    d = ImageDraw.Draw(frame)
    outline, hair, hair_light = '#252137', '#4e3533', '#775044'
    navy, blue, sky = '#172747', '#234889', '#426bb0'
    silver, bronze, leather = '#a6b6cc', '#be8548', '#563a35'
    left_foot, right_foot = 30 + step, 30 - step
    d.polygon([(10, 22), (22, 22), (22, right_foot), (18, right_foot), (16, 26),
               (14, left_foot), (10, left_foot)], fill=outline)
    d.line((12, 25, 12, left_foot - 1), fill=leather, width=2)
    d.line((20, 25, 20, right_foot - 1), fill=leather, width=2)
    d.polygon([(10, 14), (22, 14), (24, 21), (22, 26), (10, 26), (8, 21)], fill=outline)
    if back:
        d.polygon([(11, 15), (20, 15), (22, 20), (23 + step, 28), (18, 26),
                   (14, 28), (8 + step, 27)], fill=navy)
        d.polygon([(12, 16), (20, 16), (21 + step, 25), (18, 24), (12 + step, 26)], fill=blue)
        d.line((13, 17, 12 + step, 24), fill=sky, width=2)
        d.polygon([(10, 8), (13, 5), (19, 5), (22, 7), (23, 12), (21, 15),
                   (12, 15), (9, 12)], fill=outline)
        d.polygon([(12, 8), (15, 6), (19, 6), (21, 8), (21, 12), (19, 14),
                   (12, 13), (11, 10)], fill=hair)
        d.line((13, 8, 18, 7), fill=hair_light, width=2)
    else:
        d.rectangle((11, 15, 21, 22), fill=blue)
        d.polygon([(12, 16), (20, 16), (21, 18), (18, 21), (13, 20)], fill=silver)
        d.line((12, 16, 20, 16), fill='#d7dce7')
        d.line((11, 22, 21, 22), fill=leather, width=2)
        d.point((16, 22), fill=bronze)
        frame.alpha_composite(source.crop((9, 4, 25, 15)), (8, 4))
    d.rectangle((8, 17, 10, 20), fill=sky)
    d.rectangle((22, 17, 24, 20), fill=sky)
    d.point((9, 21 + (step < 0)), fill='#d3986d')
    d.point((23, 21 + (step > 0)), fill='#d3986d')
    return frame


def blade(frame, grip, angle, reach):
    draw = ImageDraw.Draw(frame)
    dx, dy = cos(angle), sin(angle)

    def point(a, b=0):
        return round(grip[0] + a * dx - b * dy), round(grip[1] + a * dy + b * dx)

    draw.polygon([point(2, -2), point(reach - 3, -2), point(reach), point(reach - 3, 2), point(2, 2)],
                 fill='#819cc0', outline='#273954')
    draw.line((point(3, -1), point(reach - 2, -1)), fill='#ebf4ff')
    draw.line((point(3, 1), point(reach - 3, 1)), fill='#577aab')
    draw.line((point(1, -3), point(1, 3)), fill='#c08a50', width=2)
    draw.line((point(-2), point(0)), fill='#322c40', width=2)
    draw.point(grip, fill='#e5aa7d')
    return frame


def sprite_row(sheet, direction):
    source = base_frame(sheet, 0)
    if direction == 'left':
        return [ImageOps.mirror(frame) for frame in sprite_row(sheet, 'right')]
    if direction == 'right':
        idle = put_body(source)
        walk = [put_body(base_frame(sheet, i)) for i in range(5)]
        body_x, body_y = 1, 0
        angle, idle_grip = 0, None
    else:
        back = direction == 'up'
        angle = -pi / 2 if back else pi / 2
        body_x, body_y = 0, -1 if back else 1
        idle_grip = (31, 28)
        idle = blade(put_body(vertical_frame(source, back, 0)), idle_grip, angle - .42, 10)
        walk = [blade(put_body(vertical_frame(source, back, step)), idle_grip, angle - .42, 10)
                for step in (-1, 0, 1, 0, -1)]
    poses = []
    for phase, (swing, reach) in enumerate(((-1.38, 16), (0, 20), (.92, 16))):
        if direction == 'right':
            body = sheathe(base_frame(sheet, (0, 2, 3)[phase]))
            grip = ((27, 28), (30, 28), (28, 28))[phase]
        else:
            body = vertical_frame(source, direction == 'up', (-1, 1, 0)[phase])
            grip = (31, 27 + (phase == 1))
        pose = put_body(body, body_x if phase == 1 else 0, body_y if phase == 1 else 0)
        poses.append(blade(pose, grip, angle + swing, reach))
    return [idle, *walk, *poses]


def main():
    sheet = Image.open(ASSETS / 'hero_knight.png').convert('RGBA')
    output = Image.new('RGBA', (CELL * 9, CELL * 4))
    for row, direction in enumerate(('down', 'up', 'left', 'right')):
        for col, frame in enumerate(sprite_row(sheet, direction)):
            output.alpha_composite(frame, (col * CELL, row * CELL))
    output.save(ASSETS / 'hero_knight_motion.png')


if __name__ == '__main__':
    main()
