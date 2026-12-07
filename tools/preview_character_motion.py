"""Create enlarged walk/attack previews from the exact atlases loaded by the game."""
from argparse import ArgumentParser
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
KINDS = ('archer', 'priest', 'mage', 'goblin', 'skeleton', 'orc')
LABELS = ('弓手', '牧师', '法师', '哥布林', '骷髅兵', '兽人')
DIRECTIONS = ('向下', '向上', '向左', '向右')
BG = '#142231'


def cell(sheet, row, column):
    return sheet.crop((column * 96, row * 96, (column + 1) * 96, (row + 1) * 96))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, default=ROOT / 'game/assets/motion')
    parser.add_argument('--output', type=Path, default=ROOT / '.screenshots')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    font_path = Path('C:/Windows/Fonts/msyh.ttc')
    font = ImageFont.truetype(str(font_path), 19) if font_path.exists() else ImageFont.load_default()
    sheets = {kind: Image.open(args.assets / f'{kind}.png').convert('RGBA') for kind in KINDS}
    for row, direction in enumerate(DIRECTIONS):
        for action, start, kinds in (('walk', 1, KINDS[:2]), ('attack', 7, KINDS), ('skill', 13, KINDS[:3])):
            contact = Image.new('RGB', (1296, len(kinds) * 210), BG)
            draw = ImageDraw.Draw(contact)
            for r, kind in enumerate(kinds):
                for step in range(6):
                    sprite = cell(sheets[kind], row, start + step).resize((216, 216), Image.Resampling.NEAREST)
                    contact.paste(sprite, (step * 216, r * 210 - 6), sprite)
                    draw.text((step * 216 + 6, r * 210 + 5),
                              f'{LABELS[KINDS.index(kind)]} {direction} {step + 1}', font=font, fill='#d9e5ed')
            contact.save(args.output / f'motion-{action}-{row}.png')

    frames = []
    for row in (3, 2, 0, 1):
        for skill in (False, True):
            for step in range(12):
                preview = Image.new('RGB', (1000, 948), BG)
                draw = ImageDraw.Draw(preview)
                draw.text((18, 8), f'动作修正版 · {DIRECTIONS[row]} · 2.5 倍预览', font=font, fill='#d9e5ed')
                for index, kind in enumerate(KINDS):
                    x, y = (index % 2) * 500, 40 + (index // 2) * 300
                    draw.rounded_rectangle((x + 8, y, x + 492, y + 290), radius=10, fill='#203244')
                    draw.text((x + 18, y + 8), LABELS[index], font=font, fill='#f0ddb9')
                    label = '技能' if skill and kind in KINDS[:3] else '攻击'
                    for slot, column in enumerate((1 + step % 6, (13 if label == '技能' else 7) + step % 6)):
                        sprite = cell(sheets[kind], row, column).resize((240, 240), Image.Resampling.NEAREST)
                        px = x + 8 + slot * 242
                        draw.line((px + 24, y + 213, px + 212, y + 213), fill='#426074')
                        preview.paste(sprite, (px, y + 40), sprite)
                        draw.text((px + 85, y + 260), '行走' if slot == 0 else label, font=font, fill='#b7cad8')
                frames.append(preview)
    # One palette keeps unchanged parts of the image from flickering between GIF frames.
    palette = Image.new('RGB', (500, 474 * 8), BG)
    for i in range(8):
        palette.paste(frames[i * 12 + 3].resize((500, 474)), (0, i * 474))
    palette = palette.quantize(colors=256)
    frames = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    frames[0].save(args.output / 'character-motion-fixed.gif', save_all=True, append_images=frames[1:],
                   duration=110, loop=0, disposal=2, optimize=False)
    print(f'Wrote four-direction contact sheets and GIF to {args.output}')


if __name__ == '__main__':
    main()
