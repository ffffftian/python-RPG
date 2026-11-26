# -*- coding: utf-8 -*-
"""原图资产切割管线：把 美术图片素材/ 里的参考图自动抠图、切割、缩放，
生成游戏 assets/ 用的规整贴图（与 gen_sprites.py 输出格式完全一致）。

用法：
  python tools/slice_art.py scan   # 扫描模式：输出连通块索引预览图 scan_*.png
  python tools/slice_art.py build  # 构建模式：按确认好的索引生成最终 assets
"""
import math
import os
import sys
from collections import deque
from glob import glob

import numpy as np
from PIL import Image, ImageDraw

from gen_sprites import build_sheet

SRC = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', '美术图片素材'))
OUT = os.path.join(os.path.dirname(__file__), '..', 'assets')
HERO_SRC = os.path.join(SRC, '英雄模型和怪物模型.png')
# 逐帧行走序列目录（源帧朝右；往左=水平镜像；上下方向直接用原帧）
WALK_DIRS = {
    'knight': os.path.join(SRC, '剑士行走动作抽帧'),
}
FX_NORM = os.path.join(SRC, '普通攻击特效.png')
FX_SKILL = os.path.join(SRC, '技能特效.png')
MAP_SRC = os.path.join(SRC, '攻击特效和建筑模型.png')
PROJ_SRC = os.path.join(SRC, '弓箭手，法师，牧师普攻特效.png')

TINT_FRAMES = 32       # 角色/道具目标帧尺寸
FX_SIZE = 48           # 特效目标帧尺寸


# ---------------- 通用工具 ----------------

def load_rgba(path):
    return Image.open(path).convert('RGBA')


def alpha_mask(img, thresh=100):
    return np.asarray(img.getchannel('A')) >= thresh


def components(mask, min_px=200):
    """4邻域BFS连通块 -> [(像素数, x0,y0,x1,y1)]（含式bbox）"""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out = []
    for sy in range(h):
        for sx in range(w):
            if mask[sy, sx] and not seen[sy, sx]:
                q = deque([(sy, sx)])
                seen[sy, sx] = True
                n, x0, x1, y0, y1 = 0, sx, sx, sy, sy
                while q:
                    y, x = q.popleft()
                    n += 1
                    x0, x1 = min(x0, x), max(x1, x)
                    y0, y1 = min(y0, y), max(y1, y)
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            q.append((ny, nx))
                if n >= min_px:
                    out.append({'n': n, 'box': (x0, y0, x1, y1)})
    return out


def split_by_col_gaps(img, mask, box, min_w=24):
    """块内按全空列切开（修合并在一起的小帧）"""
    x0, y0, x1, y1 = box
    sub = mask[y0:y1 + 1, x0:x1 + 1]
    col_has = sub.any(axis=0)
    pieces = []
    start = None
    for i, has in enumerate(list(col_has) + [False]):
        if has and start is None:
            start = i
        elif not has and start is not None:
            if i - start >= min_w:
                pieces.append((x0 + start, y0, x0 + i - 1, y1))
            start = None
    return pieces


def crop_rgba(img, box, pad=1):
    """按bbox裁剪（各方向留pad像素）"""
    x0, y0, x1, y1 = box
    return img.crop((max(0, x0 - pad), max(0, y0 - pad),
                     min(img.width, x1 + pad + 1), min(img.height, y1 + pad + 1)))


def fit_canvas(img, size, bottom_anchor=True):
    """等比缩放到 size 内并居中（默认底部对齐=脚踩地面）。
    先清掉 alpha<60 的半透明背景残留（参考图的渐变底）"""
    img = img.copy()
    r, g, b, a = img.split()
    img.putalpha(a.point(lambda v: 0 if v < 60 else v))
    img.thumbnail((size, size), Image.LANCZOS)
    canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    x = (size - img.width) // 2
    y = (size - img.height) if bottom_anchor else (size - img.height) // 2
    y = min(y, size - img.height)
    canvas.paste(img, (x, y), img)
    return canvas


def hue_shift(img, dh):
    """色相偏移（用于剑士变橙色版等），保持alpha"""
    img = img.copy().convert('RGBA')
    alpha = img.getchannel('A')
    hsv = np.asarray(img.convert('RGB').convert('HSV'), dtype=np.int16)
    hsv[..., 0] = (hsv[..., 0] + dh) % 256
    out = Image.fromarray(hsv.astype('uint8'), 'HSV').convert('RGBA')
    out.putalpha(alpha)
    return out


def remove_flat_bg(img, thresh=40):
    """去掉接近背景色的像素（用于无透明通道的建筑图，背景近纯黑）"""
    arr = np.asarray(img.convert('RGB'), dtype=np.int16)
    # 背景色 = 四角像素中位数
    corners = np.concatenate([arr[:8, :8].reshape(-1, 3), arr[:8, -8:].reshape(-1, 3),
                              arr[-8:, :8].reshape(-1, 3), arr[-8:, -8:].reshape(-1, 3)])
    bg = np.median(corners, axis=0)
    dist = np.abs(arr - bg).sum(axis=2)
    alpha = np.where(dist > thresh, 255, 0).astype('uint8')
    out = img.convert('RGBA')
    out.putalpha(Image.fromarray(alpha))
    return out


def contact_sheet(items, path, cell=72):
    """带索引编号的预览图：items = [(label, PIL.Image)]"""
    cols = 10
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new('RGBA', (cols * cell, rows * (cell + 14)), (45, 45, 55, 255))
    d = ImageDraw.Draw(sheet)
    for i, (label, im) in enumerate(items):
        cx, cy = (i % cols) * cell, (i // cols) * (cell + 14)
        th = im.copy()
        th.thumbnail((cell - 4, cell - 4), Image.LANCZOS)
        sheet.paste(th, (cx + 2, cy + 2), th)
        d.text((cx + 2, cy + cell - 10), str(label), fill=(255, 255, 120, 255))
    sheet.save(path)
    print('预览 ->', path)


# ---------------- 扫描模式 ----------------

def scan():
    hero = load_rgba(HERO_SRC)
    comps = components(alpha_mask(hero), min_px=200)
    comps.sort(key=lambda c: (c['box'][1] // 90, c['box'][0]))
    items = []
    for i, c in enumerate(comps):
        for j, piece in enumerate(split_by_col_gaps(hero, alpha_mask(hero), c['box'])):
            items.append(('%d.%d' % (i, j), crop_rgba(hero, piece)))
    contact_sheet(items[:90], os.path.join(SRC, 'scan_hero.png'))

    for src, out_name in ((FX_NORM, 'scan_fxnorm.png'), (FX_SKILL, 'scan_fxskill.png')):
        img = load_rgba(src)
        comps = components(alpha_mask(img, 60), min_px=300)
        comps.sort(key=lambda c: (c['box'][1] // 100, c['box'][0]))
        items = []
        for i, c in enumerate(comps):
            items.append((i, crop_rgba(img, c['box'])))
        contact_sheet(items, os.path.join(SRC, out_name))

    mp = remove_flat_bg(load_rgba(MAP_SRC))
    comps = components(np.asarray(mp.getchannel('A')) >= 100, min_px=400)
    comps.sort(key=lambda c: (c['box'][1] // 100, c['box'][0]))
    items = []
    for i, c in enumerate(comps):
        items.append((i, crop_rgba(mp, c['box'])))
    contact_sheet(items, os.path.join(SRC, 'scan_map.png'))
    print('组件数: hero=%d fxnorm=%d fxskill=%d map=%d' % (
        len(components(alpha_mask(hero), 200)),
        len(components(alpha_mask(load_rgba(FX_NORM), 60), 300)),
        len(components(alpha_mask(load_rgba(FX_SKILL), 60), 300)),
        len(components(np.asarray(mp.getchannel('A')) >= 100, 400))))


# ---------------- 构建模式：按 scan 确认的索引生成最终资产 ----------------

# 索引映射（来自 scan_*.png 人工确认）
CLS = {  # 职业: (大模型索引, 行走小帧索引列表, 小帧朝向)
    'knight': ('0.0', ['4.0', '5.0', '6.0'], 'right'),
    'mage': ('1.0', ['7.0', '8.0'], 'left'),
    'archer': ('2.0', ['10.0', '11.0'], 'right'),
    'priest': ('3.0', ['12.0', '13.0'], 'left'),
}
MONS = {  # 怪物: (大模型索引, 行走小帧索引列表)
    'slime': ('15.0', ['20.0', '21.0', '22.0']),
    'bat': ('16.0', ['23.0', '24.0']),
    'orc': ('17.0', ['25.0', '26.0', '27.0']),
    'skeleton': ('18.0', ['28.0']),
    'demon': ('19.0', ['29.0']),
}
SLASH_FRAMES = ['2.0', '4.0', '6.0', '8.0']                     # 普通攻击特效-蓝色月牙
FX_SLIME_FRAMES = ['48.0', '50.0', '52.0', '55.0']              # 地面爆炸
FX_AOE_FRAMES = ['58.0', '59.0', '60.0', '61.0', '63.0', '65.0']    # 龙卷风
FX_LINE_FRAMES = ['88.0', '90.0', '92.0', '93.0', '95.0', '96.0']   # 火焰冲击
FX_HEAL_FRAMES = ['40.0', '41.0', '43.0', '45.0', '46.0', '39.0']   # 金色冲击波环
MAP_TILES = ['31.0', '32.0', '34.0']                          # 石砖地面3变体(含苔藓)
MAP_WALL = ['39.0']                                       # 石墙块
PROPS = {'prop_tree.png': '50.0', 'prop_pine.png': '51.0', 'prop_rock.png': '54.0',
         'prop_crate.png': '56.0', 'prop_barrel.png': '58.0',
         'prop_flower.png': '53.0', 'prop_torch.png': '60.0'}


def collect_pieces(img, min_px, gap_min_w, band=100):
    """组件切割 + 块内空列细分 -> {label: Image}，label='行内序号.细分序号'"""
    comps = components(alpha_mask(img, 100 if min_px == 200 else 60), min_px=min_px)
    comps.sort(key=lambda c: (c['box'][1] // (90 if min_px == 200 else band),
                              c['box'][0]))
    out = {}
    for i, c in enumerate(comps):
        pieces = split_by_col_gaps(img, alpha_mask(img, 100 if min_px == 200 else 60),
                                   c['box'], min_w=gap_min_w) or [c['box']]
        for j, piece in enumerate(pieces):
            out['%d.%d' % (i, j)] = crop_rgba(img, piece)
    return out


def explode_wide(minis):
    """宽高比>1.4的合并块按数量均分竖切（如两三只并排小帧粘在一块）"""
    out = []
    for m in minis:
        n = max(1, round(m.width / m.height))
        if n > 1 and m.width / m.height > 1.4:
            w1 = m.width // n
            out += [m.crop((i * w1, 0, (i + 1) * w1, m.height)) for i in range(n)]
        else:
            out.append(m)
    return out


def norm_minis(minis, target=30):
    """行走帧尺寸归一化：所有帧统一缩放到相同高度（修弓箭手忽大忽小——
    源图里同一角色就有大小两档帧），只过滤低于24px的破碎小块"""
    keep = [m for m in minis if m.height >= 24]
    out = []
    for m in keep:
        s = target / m.height
        out.append(m.resize((max(1, round(m.width * s)), target), Image.LANCZOS))
    return out


def fade_img(im, k):
    """整帧透明度乘 k（做弹道消散帧用）"""
    im = im.copy()
    r, g, b, a = im.split()
    im.putalpha(a.point(lambda v: int(v * k)))
    return im


def walk_cycle(minis, facing, size=TINT_FRAMES):
    """把1-3张行走小帧扩成4帧循环；按朝向决定是否镜像。
    返回 (left_row, right_row) 两行各4帧"""
    minis = norm_minis(explode_wide(minis))   # 先拆合并块，再归一化尺寸
    if len(minis) == 1:
        a = fit_canvas(minis[0], size)
        up = Image.new('RGBA', (size, size), (0, 0, 0, 0)); up.paste(a, (0, -1), a)
        down = Image.new('RGBA', (size, size), (0, 0, 0, 0)); down.paste(a, (0, 1), a)
        frames = [a, up, a, down]      # 单帧：上下1px位移合成摆动
    elif len(minis) == 2:
        a, b = (fit_canvas(m, size) for m in minis)
        up = Image.new('RGBA', (size, size), (0, 0, 0, 0)); up.paste(b, (0, -1), b)
        frames = [a, up, b, a]
    else:
        a, b, c = (fit_canvas(m, size) for m in minis[:3])
        frames = [a, b, c, b]
    mir = [f.transpose(Image.FLIP_LEFT_RIGHT) for f in frames]
    if facing == 'left':
        return frames, mir
    return mir, frames


def character_sheet(big, minis, facing):
    """4行(下/上/左/右)×6列(0-3行走,4-5攻击) 32px 角色表"""
    left, right = walk_cycle(minis, facing)
    down = [f.transpose(Image.FLIP_LEFT_RIGHT) if facing == 'left' else f for f in left]
    atk = fit_canvas(big, TINT_FRAMES)
    atk2 = fit_canvas(big.resize((int(TINT_FRAMES * 0.88), int(TINT_FRAMES * 0.94)),
                                 Image.LANCZOS), TINT_FRAMES)
    rows = [down, down, left, right]
    return build_sheet([row + [atk, atk2] for row in rows], scale=1)


def load_walk_frames(folder, n=None, size=TINT_FRAMES):
    """读取逐帧行走序列：所有帧取bbox并集后用同一矩形裁剪、同一比例缩放，
    再贴到32px画布底部中心——保证各帧人物大小一致（修忽大忽小）。
    n=None 时用目录里全部帧按文件名顺序循环（人工抽好的帧不再二次抽样）"""
    paths = sorted(glob(os.path.join(folder, '*.png')))
    imgs = [load_rgba(p) for p in paths]
    boxes = [im.getbbox() for im in imgs]
    uni = (min(b[0] for b in boxes), min(b[1] for b in boxes),
           max(b[2] for b in boxes), max(b[3] for b in boxes))    # 并集包围盒
    frames = []
    for im in imgs:
        im = im.crop(uni)                     # 统一裁剪=统一缩放比例
        im.thumbnail((size, size), Image.LANCZOS)
        cv = Image.new('RGBA', (size, size), (0, 0, 0, 0))
        cv.paste(im, ((size - im.width) // 2, size - im.height), im)
        frames.append(cv)
    if n:
        idx = [round(k * len(frames) / n) % len(frames) for k in range(n)]   # 循环均匀抽样
        return [frames[i] for i in idx]
    return frames


def character_sheet_dir(walk, big):
    """用逐帧行走序列拼角色表：下/上/右=原帧(朝右)，左=镜像；4-5列攻击帧"""
    left = [f.transpose(Image.FLIP_LEFT_RIGHT) for f in walk]
    atk = fit_canvas(big, TINT_FRAMES)
    atk2 = fit_canvas(big.resize((int(TINT_FRAMES * 0.88), int(TINT_FRAMES * 0.94)),
                                 Image.LANCZOS), TINT_FRAMES)
    rows = [walk, walk, left, walk]
    return build_sheet([row + [atk, atk2] for row in rows], scale=1)


def build():
    hero = load_rgba(HERO_SRC)
    hpieces = collect_pieces(hero, 200, 28)

    # ---- 职业/怪物贴图 ----
    files = {}
    for cls, (big_k, mini_ks, facing) in CLS.items():
        if cls in WALK_DIRS:                               # 有逐帧行走序列的职业优先用
            files['hero_%s.png' % cls] = character_sheet_dir(
                load_walk_frames(WALK_DIRS[cls]), hpieces[big_k])
        else:
            files['hero_%s.png' % cls] = character_sheet(
                hpieces[big_k], [hpieces[k] for k in mini_ks], facing)
    for mon, (big_k, mini_ks) in MONS.items():
        big = fit_canvas(hpieces[big_k], TINT_FRAMES)
        minis = [fit_canvas(hpieces[k], TINT_FRAMES) for k in mini_ks]
        if len(minis) == 1:
            a = minis[0]
            up = Image.new('RGBA', (TINT_FRAMES, TINT_FRAMES), (0, 0, 0, 0)); up.paste(a, (0, -1), a)
            frames = [a, up, a, down_up(a)]
        elif len(minis) == 2:
            a, b = minis
            frames = [a, b, a, b]
        else:
            a, b, c = minis[:3]
            frames = [a, b, c, b]
        files['%s.png' % mon] = build_sheet([frames + [big, big]], scale=1)

    # ---- 特效帧 ----
    fxn = collect_pieces(load_rgba(FX_NORM), 300, 16)
    slash = [fit_canvas(fxn[k], FX_SIZE, bottom_anchor=False) for k in SLASH_FRAMES]
    files['slash.png'] = build_sheet([slash], scale=1)
    files['slash_orc.png'] = build_sheet([[hue_shift(s, 130) for s in slash]], scale=1)

    fxs = collect_pieces(load_rgba(FX_SKILL), 300, 16)
    for name, keys in (('fx_slime.png', FX_SLIME_FRAMES), ('fx_aoe.png', FX_AOE_FRAMES),
                       ('fx_line.png', FX_LINE_FRAMES), ('fx_heal.png', FX_HEAL_FRAMES)):
        frames = [fit_canvas(fxs[k], FX_SIZE, bottom_anchor=False) for k in keys]
        files[name] = build_sheet([frames], scale=1)

    # ---- 职业普攻弹道帧（模板：弓箭手，法师，牧师普攻特效.png 合集）----
    # 每种 6 帧 = 0-3 飞行循环 + 4-5 消散（射程尽头逐步消失）
    proj = collect_pieces(load_rgba(PROJ_SRC), 300, 16, band=200)
    PROJ_ROWS = {
        'proj_arrow.png': (['0.0', '1.0', '2.0', '3.0'], ['4.0', '5.0']),
        'proj_mage.png':  (['11.0', '12.0', '13.0', '15.0'], ['14.0', '8.0']),
        'proj_priest.png': (['22.0', '24.0', '25.0', '26.0'], ['27.0', '16.0']),
    }
    for name, (fly, fade) in PROJ_ROWS.items():
        frames = [fit_canvas(proj[k], FX_SIZE, bottom_anchor=False) for k in fly]
        frames.append(fade_img(fit_canvas(proj[fade[0]], FX_SIZE, bottom_anchor=False), 0.6))
        frames.append(fade_img(fit_canvas(proj[fade[1]], FX_SIZE, bottom_anchor=False), 0.3))
        files[name] = build_sheet([frames], scale=1)

    # ---- 地图贴图与装饰 ----
    mp = remove_flat_bg(load_rgba(MAP_SRC))
    mpieces = collect_pieces(mp, 400, 16)
    files['tile_ground.png'] = build_sheet(
        [[fit_canvas(mpieces[k], TINT_FRAMES, bottom_anchor=False) for k in MAP_TILES]], scale=1)
    wall0 = fit_canvas(mpieces[MAP_WALL[0]], TINT_FRAMES, bottom_anchor=False)
    r, g, b, a = wall0.split()             # 变体2 = 变体1调暗（保持alpha）
    wall1 = Image.merge('RGBA', (r.point(lambda v: int(v * 0.68)),
                                 g.point(lambda v: int(v * 0.68)),
                                 b.point(lambda v: int(v * 0.68)), a))
    files['tile_wall.png'] = build_sheet([[wall0, wall1]], scale=1)
    for name, key in PROPS.items():
        files[name] = build_sheet(
            [[fit_canvas(mpieces[key], TINT_FRAMES)] * (2 if name == 'prop_torch.png' else 1)],
            scale=1)

    for name, im in files.items():
        path = os.path.join(OUT, name)
        im.save(path)
        print('生成 %s  %dx%d' % (path, im.width, im.height))

    # ---- 放大预览：关键贴图 3 倍放大拼图，供人工检查 ----
    zoom_src = ['hero_knight.png', 'hero_mage.png', 'slime.png', 'orc.png',
                'slash.png', 'fx_slime.png', 'fx_aoe.png', 'fx_heal.png',
                'fx_line.png', 'tile_ground.png', 'tile_wall.png', 'prop_tree.png']
    cell = 150
    sheet = Image.new('RGBA', (cell * 6, cell * 2), (70, 70, 80, 255))
    for i, n in enumerate(zoom_src):
        im = Image.open(os.path.join(OUT, n)).convert('RGBA')
        im = im.resize((im.width * 3, im.height * 3), Image.NEAREST)
        im.thumbnail((cell - 8, cell - 8), Image.LANCZOS)
        sheet.paste(im, ((i % 6) * cell + 4, (i // 6) * cell + 4), im)
    sheet.save(os.path.join(SRC, 'build_preview.png'))
    print('预览 ->', os.path.join(SRC, 'build_preview.png'))


def down_up(a):
    down = Image.new('RGBA', a.size, (0, 0, 0, 0))
    down.paste(a, (0, 1), a)
    return down


if __name__ == '__main__':
    {'scan': scan, 'build': build}.get(sys.argv[1] if len(sys.argv) > 1 else 'scan', scan)()

