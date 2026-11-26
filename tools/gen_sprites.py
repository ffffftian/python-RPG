# -*- coding: utf-8 -*-
"""像素风精灵图生成器（100%程序绘制，原创美术，无外部素材）
原理：先在 16×16 的小网格上用几何图元画一帧，再用 NEAREST 最近邻放大 2 倍
      得到 32×32 的像素块风格单帧，最后按"行=方向/种类、列=帧序号"拼成整图。

输出到 game/assets/：
  hero_me.png    英雄-自己(绿)   4行(下/上/左/右)×6列(0-3走路,4-5攻击)
  hero_other.png 英雄-别人(橙)   同上
  slime.png      史莱姆          1行×6列(0-3弹跳,4-5扑咬)，朝左
  bat.png        蝙蝠            1行×6列(0-3扇翅,4-5施法)
  orc.png        兽人            1行×6列(0-3走路,4-5抡棒)，朝左
  orb.png        魔法弹          1行×4列(脉动光球)
  preview.png    全部帧预览(棋盘底，方便肉眼检查)

用法：python tools/gen_sprites.py   （想调外观改完本文件重跑即可）
"""
import math
import os
from PIL import Image, ImageDraw, ImageOps

BASE = 16     # 基础像素网格边长（先画小图）
SCALE = 2     # 放大倍数：16*2=32 像素/帧
OUT = os.path.join(os.path.dirname(__file__), '..', 'assets')

# ---- 调色板（RGBA，A=255 不透明） ----
SKIN = (240, 200, 160, 255)
HAIR = (92, 60, 40, 255)
EYE = (30, 30, 40, 255)
PANTS = (70, 80, 100, 255)
SHOE = (45, 40, 38, 255)
BELT = (50, 42, 36, 255)
WHITE = (245, 245, 245, 255)
GREEN = (86, 180, 110, 255)     # 自己的铠甲主色
ORANGE = (225, 130, 80, 255)    # 别人的铠甲主色
SLIME = (126, 200, 96, 255)
SLIME_L = (190, 240, 160, 255)
SLIME_D = (88, 152, 66, 255)
BAT = (150, 120, 205, 255)
BAT_W = (126, 94, 185, 255)
RED = (255, 70, 70, 255)
ORC = (150, 112, 82, 255)
ORC_D = (108, 78, 55, 255)
LEATHER = (96, 66, 46, 255)
CLUB = (120, 88, 56, 255)
CLUB_H = (156, 120, 84, 255)
SHADOW = (15, 15, 20, 70)       # 半透明脚底阴影
STEEL = (198, 210, 226, 255)    # 剑刃
HILT = (120, 88, 56, 255)       # 剑柄
ORB_CORE = (235, 205, 255, 255)   # 魔法弹内核
ORB_MID = (190, 120, 255, 255)    # 魔法弹中层
ORB_GLOW = (150, 80, 220, 110)    # 魔法弹外发光(半透明)


def rect(d, x0, y0, x1, y1, c):
    """闭区间矩形填充"""
    d.rectangle([x0, y0, x1, y1], fill=c)


def px(d, x, y, c):
    d.point((x, y), fill=c)


def shadow(d, cx, half):
    """脚底椭圆阴影：cx=中心x，half=半径"""
    d.ellipse([cx - half, 13, cx + half, 15], fill=SHADOW)


# ---------------- 英雄 ----------------

def _hero_body(d, direction, f, tunic):
    """画 16×16 英雄的一帧。direction: down/up/left；f: 0..3 走路帧"""
    # 头发
    rect(d, 5, 1, 10, 3, HAIR)
    if direction == 'down':
        rect(d, 5, 4, 10, 6, SKIN)                    # 正脸
        rect(d, 4, 3, 4, 5, HAIR)
        rect(d, 11, 3, 11, 5, HAIR)                   # 鬓角
        px(d, 6, 5, EYE)
        px(d, 9, 5, EYE)                              # 两只眼
    elif direction == 'up':
        rect(d, 5, 4, 10, 6, HAIR)                    # 后脑勺：整块头发
    else:  # left 侧面
        rect(d, 5, 4, 8, 6, SKIN)                     # 侧脸
        rect(d, 9, 4, 11, 6, HAIR)                    # 后脑勺头发
        px(d, 5, 5, EYE)                              # 侧面一只眼
    # 躯干
    rect(d, 5, 7, 10, 10, tunic)
    rect(d, 5, 10, 10, 10, BELT)                      # 腰带
    # 手臂：帧1左臂摆、帧3右臂摆（上提1像素表示摆动）
    la = -1 if f == 1 else 0
    ra = -1 if f == 3 else 0
    rect(d, 4, 8 + la, 4, 10 + la, SKIN)
    if direction != 'left':                           # 侧面只露一只手臂
        rect(d, 11, 8 + ra, 11, 10 + ra, SKIN)
    # 腿：帧3抬左腿、帧1抬右腿（抬起的腿短1像素+鞋上移）
    l_up = (f == 3)
    r_up = (f == 1)
    rect(d, 6, 12, 7, 13 - l_up, PANTS)
    rect(d, 8, 12, 9, 13 - r_up, PANTS)
    rect(d, 6, 14 - l_up, 7, 14 - l_up, SHOE)
    rect(d, 8, 14 - r_up, 9, 14 - r_up, SHOE)
    shadow(d, 8, 4)


def _hero_sword(d, direction, f):
    """攻击帧的剑：f=4 起手举剑，f=5 朝面向方向刺出"""
    if direction == 'down':
        if f == 4:
            rect(d, 12, 1, 12, 5, STEEL)
            rect(d, 12, 6, 12, 6, HILT)      # 头侧举剑
        else:
            rect(d, 8, 10, 8, 14, STEEL)
            rect(d, 8, 9, 8, 9, HILT)        # 身前下刺
    elif direction == 'up':
        if f == 4:
            rect(d, 3, 1, 3, 5, STEEL)
            rect(d, 3, 6, 3, 6, HILT)
        else:
            rect(d, 8, 0, 8, 3, STEEL)
            rect(d, 8, 4, 8, 4, HILT)        # 头顶上刺
    else:  # left
        if f == 4:
            rect(d, 4, 1, 4, 5, STEEL)
            rect(d, 4, 6, 4, 6, HILT)        # 左手举剑
        else:
            rect(d, 0, 8, 4, 8, STEEL)
            rect(d, 5, 8, 5, 8, HILT)        # 平刺向左


def hero_frame(direction, f, tunic):
    """取一帧英雄：f=0..3 走路帧，f=4..5 攻击帧（站立姿势+剑）；right = 画 left 再镜像"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = 'left' if direction == 'right' else direction
    _hero_body(d, base, 0 if f >= 4 else f, tunic)   # 攻击帧用站立姿势打底
    if f >= 4:
        _hero_sword(d, base, f)
    if direction == 'right':
        img = ImageOps.mirror(img)
    return img


# ---------------- 史莱姆 ----------------

def slime_frame(f):
    """弹跳循环：宽高挤压(落地扁)→拉长(跳起瘦)；f=4 蓄力压扁 / f=5 扑咬拉长"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if f < 4:
        w, h = [(13, 10), (12, 9), (10, 12), (12, 9)][f]   # 走路各帧宽/高
    else:
        w, h = (14, 8) if f == 4 else (9, 13)              # 攻击：蓄力扁 / 扑咬长
    x0, x1 = 8 - w // 2, 8 + w // 2
    y1 = 13
    y0 = y1 - h
    shadow(d, 8, w // 2 + 1)
    d.ellipse([x0, y0, x1, y1], fill=SLIME)           # 身体半球
    d.line([x0 + 2, y1 - 1, x1 - 2, y1 - 1], fill=SLIME_D)   # 底边暗色
    px(d, x0 + 2, y0 + 3, SLIME_L)                    # 左上高光
    ey = y0 + h // 2                                  # 眼睛行
    px(d, 6, ey, WHITE)
    px(d, 9, ey, WHITE)
    px(d, 6, ey + 1, EYE)
    px(d, 9, ey + 1, EYE)                             # 黑瞳
    if f == 5:                                        # 扑咬帧：张开的黑嘴
        rect(d, 6, ey + 2, 9, ey + 3, EYE)
    else:
        px(d, 7, ey + 2, EYE)
        px(d, 8, ey + 2, EYE)                         # 普通嘴
    return img


# ---------------- 蝙蝠 ----------------

def bat_frame(f):
    """扇翅循环：翅尖高度轮换 + 身体上下起伏；f=4 施法聚气 / f=5 释放下压"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if f < 4:
        flap = [3, 6, 9, 6][f]      # 翅尖y：3=上扬 9=下压
        bob = [0, 1, 2, 1][f]       # 身体下沉量
    else:
        flap = 2 if f == 4 else 10  # 聚气=翅高收 / 释放=翅猛下压
        bob = 0 if f == 4 else 3
    shadow(d, 8, 3)
    d.polygon([(6, 7 + bob), (5, 10 + bob), (1, flap + bob)], fill=BAT_W)   # 左翅三角
    d.polygon([(9, 7 + bob), (10, 10 + bob), (14, flap + bob)], fill=BAT_W)  # 右翅三角
    d.ellipse([6, 6 + bob, 9, 11 + bob], fill=BAT)    # 身体
    px(d, 6, 5 + bob, BAT_W)
    px(d, 9, 5 + bob, BAT_W)                          # 耳朵
    px(d, 6, 8 + bob, RED)
    px(d, 9, 8 + bob, RED)                            # 红眼
    px(d, 7, 11 + bob, WHITE)
    px(d, 8, 11 + bob, WHITE)                         # 牙
    if f >= 4:                                        # 施法：嘴前聚起魔法光点
        if f == 4:
            px(d, 4, 8, ORB_CORE)
            px(d, 3, 8, ORB_MID)
        else:
            px(d, 3, 8, ORB_CORE)
            px(d, 2, 8, ORB_MID)
            px(d, 3, 7, ORB_GLOW)
    return img


# ---------------- 兽人 ----------------

def orc_frame(f):
    """走路循环：块头大，前手持木棒，腿交替；f=4 举棒过头 / f=5 横抡向左"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    shadow(d, 8, 5)
    rect(d, 4, 1, 11, 6, ORC)                         # 大头
    rect(d, 4, 1, 11, 2, ORC_D)                       # 头发
    px(d, 5, 4, EYE)                                  # 朝左一只眼
    px(d, 5, 6, WHITE)
    px(d, 5, 7, WHITE)                                # 獠牙
    rect(d, 4, 8, 11, 12, LEATHER)                    # 皮甲躯干
    rect(d, 4, 8, 11, 8, ORC_D)                       # 护肩
    rect(d, 2, 9, 3, 11, ORC)                         # 前手臂
    if f == 4:                                        # 攻击起手：木棒举过头
        rect(d, 7, 0, 8, 4, CLUB)
        rect(d, 6, 0, 9, 2, CLUB_H)
    elif f == 5:                                      # 攻击挥出：木棒横抡向左
        rect(d, 0, 8, 3, 9, CLUB)
        rect(d, 0, 7, 1, 10, CLUB_H)
    else:                                             # 平时：木棒扛在身侧
        rect(d, 0, 6, 1, 10, CLUB)
        rect(d, 0, 4, 2, 6, CLUB_H)
    rect(d, 12, 9, 13, 11, ORC)                       # 后手臂
    l_up = (f == 3) and f < 4                         # 攻击帧腿站定
    r_up = (f == 1) and f < 4
    rect(d, 5, 13, 6, 14 - l_up, ORC_D)               # 两条腿交替抬
    rect(d, 9, 13, 10, 14 - r_up, ORC_D)
    return img


# ---------------- 魔法弹 ----------------

def orb_frame(f):
    """脉动光球：4帧半径 3→4→5→4 循环，外发光半透明"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = [3, 4, 5, 4][f]
    d.ellipse([8 - r - 1, 8 - r - 1, 8 + r + 1, 8 + r + 1], fill=ORB_GLOW)   # 外发光
    d.ellipse([8 - r, 8 - r, 8 + r, 8 + r], fill=ORB_MID)                    # 中层
    d.ellipse([8 - r + 1, 8 - r + 1, 8 + r - 1, 8 + r - 1], fill=ORB_CORE)   # 内核
    return img


# ---------------- 攻击特效帧序列（模板：攻击特效1/2 蓝色月牙斩） ----------------

CRESCENT_PARAM = [                 # 每帧: (外圆半径, 内圆中心x, 内圆半径)
    (4.5, 11.0, 2.8),              # f0 小月牙
    (6.2, 11.5, 4.2),              # f1 峰值大月牙
    (6.2, 11.5, 4.2),              # f2 碎裂（中段剔除）
    (5.0, 11.0, 3.5),              # f3 残影
]
CRESCENT_PARTICLES = [             # f2/f3 的飞散粒子坐标
    [],
    [],
    [(3, 3), (12, 2), (4, 12), (13, 13), (2, 8)],
    [(4, 4), (11, 3), (3, 11), (12, 12), (2, 8), (9, 14), (14, 7)],
]


def crescent_frame(f, pal):
    """月牙斩一帧：两个圆的距离场生成月牙遮罩，外圈自动加辉光。
    pal = (核心色, 中间色, 辉光色)"""
    core, mid, glow = pal
    r_out, cut_x, r_in = CRESCENT_PARAM[f]
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    for y in range(BASE):
        for x in range(BASE):
            px_, py_ = x + 0.5, y + 0.5
            d1 = ((px_ - 8) ** 2 + (py_ - 8) ** 2) ** 0.5    # 到外圆心距离
            d2 = ((px_ - cut_x) ** 2 + (py_ - 8) ** 2) ** 0.5  # 到内圆心距离
            in_mask = d1 <= r_out and d2 >= r_in
            if in_mask and f == 2 and abs(py_ - 8) < 1.9:
                continue                     # 碎裂帧：剔掉中段只剩上下两角
            if in_mask:
                img.putpixel((x, y), core if d1 < r_out - 1.3 else mid)
            elif d1 <= r_out + 1.2 and d2 >= r_in - 1.0:
                img.putpixel((x, y), glow)   # 辉光圈
    for (qx, qy) in CRESCENT_PARTICLES[f]:   # 飞散粒子
        img.putpixel((qx, qy), mid)
    return img


def slime_slam_frame(f):
    """史莱姆陷地帧：暗斑+冲击环+地刺（模板：攻击特效1第3行地刺）"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = [5, 7, 8, 9][f]
    k = [1.0, 0.9, 0.8, 0.5][f]              # 越往后越淡
    d.ellipse([8 - r, 8 - r, 8 + r, 8 + r], fill=(14, 22, 12, int(150 * k)))   # 下陷暗斑
    d.ellipse([8 - r, 8 - r, 8 + r, 8 + r], outline=(140, 230, 110, int(220 * k)))
    if f >= 1:
        d.ellipse([8 - r + 2, 8 - r + 2, 8 + r - 2, 8 + r - 2],
                  outline=(195, 255, 165, int(160 * k)))                      # 内环
    n_spk = [0, 4, 6, 6][f]                  # 地刺数量
    h_spk = [0, 2, 4, 2][f]                  # 地刺高度
    for i in range(n_spk):
        a = math.radians(i * (360 / n_spk) + 30 * f)
        cxs, cys = 8 + math.cos(a) * (r - 1), 8 + math.sin(a) * (r - 1)   # 刺根
        tipx, tipy = 8 + math.cos(a) * (r - 1 + h_spk), 8 + math.sin(a) * (r - 1 + h_spk)
        wx, wy = -math.sin(a), math.cos(a)   # 刺根的垂直方向
        d.polygon([(cxs + wx, cys + wy), (cxs - wx, cys - wy), (tipx, tipy)],
                  fill=(160, 235, 130, int(230 * k)))
    for (qx, qy) in ([(2, 4), (13, 11)] if f >= 2 else []):   # 飞溅碎屑
        img.putpixel((qx, qy), (195, 255, 165, int(200 * k)))
    return img


def vortex_frame(f):
    """旋风技能帧：双旋臂旋转扩张（模板：攻击特效1第4行旋涡）"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    rr = 4.0 + f * 0.55                      # 半径逐帧扩张
    for arm in (0, 180):                     # 两条旋臂
        base = arm + f * 70                  # 每帧旋转70°
        for step in range(14):
            a = math.radians(base + step * 7)
            px_ = 8 + math.cos(a) * rr * (0.55 + step * 0.035)   # 越转越外=螺旋
            py_ = 8 + math.sin(a) * rr * (0.55 + step * 0.035)
            c = (170, 225, 255, 255) if step > 10 else (90, 160, 255, 255)
            if 0 <= int(px_) < BASE and 0 <= int(py_) < BASE:
                img.putpixel((int(px_), int(py_)), c)
    img.putpixel((8, 8), (220, 245, 255, 255))   # 中心亮点
    return img


HEAL_K = [0.5, 0.85, 1.0, 1.0, 0.85, 0.55]   # 法阵透明度包络：渐显-保持-渐隐


def heal_frame(f):
    """治疗技能帧：金色法阵+旋转四星光（模板：建筑图金色法阵）"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    k = HEAL_K[f]
    r = [5, 6, 7, 7, 6, 5][f]
    d.ellipse([8 - r, 8 - r, 8 + r, 8 + r], outline=(255, 215, 80, int(230 * k)))
    d.ellipse([8 - r + 2, 8 - r + 2, 8 + r - 2, 8 + r - 2],
              outline=(255, 245, 170, int(200 * k)))
    for i in range(4):                       # 四颗旋转星光
        a = math.radians(45 + i * 90 + f * 25)
        sx_, sy_ = 8 + math.cos(a) * r, 8 + math.sin(a) * r
        for dx_, dy_ in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            px_, py_ = int(sx_) + dx_, int(sy_) + dy_
            if 0 <= px_ < BASE and 0 <= py_ < BASE:
                img.putpixel((px_, py_), (255, 250, 200, int(255 * k)))
    return img


FLAME_LEN = [5, 8, 11, 12, 10, 7]            # 火舌长度包络：喷出-峰值-回落


def flame_frame(f):
    """火焰冲击帧：向右喷出的火舌+前列火星（模板：技能特效"火焰冲击"行）"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    L = FLAME_LEN[f]
    k = [0.7, 1.0, 1.0, 1.0, 0.85, 0.6][f]
    for dy in range(-2, 3):                  # 火舌：中间长上下短=舌形
        w = L - (2 - abs(dy)) * 2
        if w <= 0:
            continue
        col = (255, 240, 150, int(255 * k)) if abs(dy) <= 0 else \
              (255, 170, 40, int(240 * k)) if abs(dy) == 1 else (255, 90, 30, int(220 * k))
        d.line([1, 8 + dy, 1 + w, 8 + dy], fill=col, width=1)
    for i in range(3):                       # 火星：越到后期飞得越远
        ex = 2 + L + i * 2 + f
        ey = 8 + (-1 if i == 0 else 0 if i == 1 else 2)
        if ex < BASE:
            img.putpixel((ex, ey), (255, 200, 90, int(230 * k)))
    return img


# ---------------- 地图贴图与装饰（模板：建筑图地砖/建筑/道具行） ----------------

def ground_variant(v):
    """石砖地面 3 变体：0=完好 1=裂纹 2=苔藓"""
    img = Image.new('RGBA', (BASE, BASE), (56, 62, 74, 255))
    d = ImageDraw.Draw(img)
    for by in range(0, BASE, 4):             # 砖缝横线
        d.line([0, by, BASE - 1, by], fill=(44, 50, 60, 255))
        off = 4 if (by // 4) % 2 else 0      # 每行错位半砖
        for bx in range(off, BASE, 8):
            d.line([bx, by, bx, by + 3], fill=(44, 50, 60, 255))
    if v == 1:                               # 裂纹
        d.line([3, 5, 6, 8, 5, 11], fill=(38, 43, 52, 255))
    if v == 2:                               # 苔藓
        for (mx, my) in ((2, 1), (5, 3), (11, 2), (8, 9), (13, 12), (3, 13)):
            img.putpixel((mx, my), (74, 118, 64, 255))
    if v != 1:
        for (lx, ly) in ((5, 6), (12, 10)):  # 高光砖点
            img.putpixel((lx, ly), (66, 73, 86, 255))
    return img


def wall_variant(v):
    """石砖墙 2 变体：顶部亮面(假高度) + 正面砖块 + 底部阴影"""
    img = Image.new('RGBA', (BASE, BASE), (108, 112, 128, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, BASE - 1, 2], fill=(152, 157, 172, 255))   # 顶面高光
    d.line([0, 3, BASE - 1, 3], fill=(80, 84, 98, 255))
    for by in range(4, BASE, 4):             # 正面砖缝
        d.line([0, by, BASE - 1, by], fill=(74, 78, 92, 255))
        off = 4 if (by // 4) % 2 else 0
        for bx in range(off, BASE, 8):
            d.line([bx, max(4, by), bx, by + 3], fill=(74, 78, 92, 255))
    d.line([0, BASE - 1, BASE - 1, BASE - 1], fill=(58, 62, 74, 255))  # 底部阴影
    if v == 1:                               # 裂纹变体
        d.line([9, 5, 7, 9, 10, 13], fill=(64, 68, 82, 255))
        img.putpixel((4, 8), (64, 68, 82, 255))
    return img


def prop_tree():
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([7, 11, 8, 14], fill=(110, 76, 46, 255))          # 树干
    d.ellipse([3, 2, 12, 12], fill=(44, 112, 52, 255))            # 树冠
    d.ellipse([5, 3, 10, 8], fill=(66, 148, 72, 255))             # 亮面
    for (lx, ly) in ((5, 4), (9, 6), (6, 9)):
        img.putpixel((lx, ly), (96, 190, 96, 255))                # 高光点
    return img


def prop_pine():
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(8, 0), (12, 6), (4, 6)], fill=(38, 100, 52, 255))
    d.polygon([(8, 4), (13, 10), (3, 10)], fill=(50, 122, 62, 255))
    d.polygon([(8, 8), (14, 14), (2, 14)], fill=(60, 140, 72, 255))
    d.rectangle([7, 14, 8, 15], fill=(100, 70, 42, 255))
    return img


def prop_rock():
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([2, 6, 13, 14], fill=(118, 123, 135, 255))
    d.ellipse([4, 6, 10, 11], fill=(142, 148, 160, 255))
    img.putpixel((5, 7), (180, 186, 196, 255))
    d.ellipse([2, 12, 13, 14], fill=(84, 88, 100, 255))           # 底部暗面
    return img


def prop_crate():
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([3, 3, 12, 12], fill=(150, 110, 60, 255))
    d.rectangle([3, 3, 12, 12], outline=(96, 66, 36, 255))
    d.line([4, 4, 11, 11], fill=(120, 86, 46, 255), width=2)      # X 交叉板条
    d.line([11, 4, 4, 11], fill=(120, 86, 46, 255), width=2)
    d.rectangle([3, 3, 12, 4], fill=(170, 128, 72, 255))          # 顶部亮
    return img


def prop_barrel():
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([4, 3, 11, 13], fill=(140, 100, 54, 255))
    d.ellipse([4, 1, 11, 5], fill=(170, 128, 72, 255))            # 桶口
    d.ellipse([6, 2, 9, 4], fill=(110, 78, 42, 255))
    d.line([4, 6, 11, 6], fill=(70, 60, 52, 255), width=1)        # 铁箍
    d.line([4, 10, 11, 10], fill=(70, 60, 52, 255), width=1)
    d.line([4, 3, 4, 13], fill=(110, 78, 42, 255))                # 侧边暗
    return img


def prop_torch_frame(f):
    """火把 2 帧：火焰形状轮换（渲染层还会叠加光晕）"""
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([8, 8, 7, 14], fill=(110, 76, 46, 255), width=2)       # 木柄
    d.ellipse([6, 2, 10, 8], fill=(255, 120, 30, 255))            # 外焰
    if f == 0:
        d.ellipse([7, 3, 9, 6], fill=(255, 230, 120, 255))
        img.putpixel((8, 1), (255, 200, 80, 255))
    else:
        d.ellipse([7, 4, 9, 7], fill=(255, 230, 120, 255))
        img.putpixel((6, 1), (255, 200, 80, 255))
        img.putpixel((10, 2), (255, 170, 60, 255))
    return img


def prop_flower():
    img = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([8, 9, 8, 12], fill=(70, 130, 60, 255))                # 茎
    for (px_, py_, c) in ((7, 7, (240, 130, 170, 255)), (9, 7, (240, 130, 170, 255)),
                          (8, 6, (250, 160, 190, 255)), (8, 8, (250, 210, 120, 255))):
        img.putpixel((px_, py_), c)                               # 花瓣+花芯
    img.putpixel((10, 11), (90, 150, 70, 255))                    # 叶
    return img


# ---------------- 拼图与输出 ----------------

def build_sheet(frame_rows, scale=SCALE):
    """把帧拼成整图并 NEAREST 放大（保持像素块边缘）。
    单元格尺寸取帧的实际尺寸（兼容 16px手绘帧 与 32/48px真实素材帧）"""
    rows = len(frame_rows)
    cols = len(frame_rows[0])
    cw = max(im.width for im in frame_rows[0])
    ch = max(im.height for im in frame_rows[0])
    sheet = Image.new('RGBA', (cw * cols, ch * rows), (0, 0, 0, 0))
    for r, row in enumerate(frame_rows):
        for c, im in enumerate(row):
            sheet.paste(im, (c * cw, r * ch))
    return sheet.resize((cw * cols * scale, ch * rows * scale), Image.NEAREST)


def preview(groups):
    """所有帧放到棋盘底上拼一张预览图"""
    cell = BASE * SCALE + 6
    total_rows = sum(len(g) for g, _ in groups)
    w = cell * (1 + max(len(g[0]) for g, _ in groups))
    h = cell * total_rows
    img = Image.new('RGBA', (w, h), (60, 60, 70, 255))
    d = ImageDraw.Draw(img)
    for yy in range(0, h, 8):                          # 棋盘格
        for xx in range(0, w, 8):
            if (xx // 8 + yy // 8) % 2 == 0:
                d.rectangle([xx, yy, xx + 7, yy + 7], fill=(76, 76, 88, 255))
    y = 0
    for group, name in groups:
        for r, row in enumerate(group):
            for c, im in enumerate(row):
                img.paste(im.resize((BASE * SCALE, BASE * SCALE), Image.NEAREST),
                          (c * cell + 6, y + 6), im.resize((BASE * SCALE, BASE * SCALE), Image.NEAREST))
            y += cell
        d.text((w - 90, y - cell // 2 - 6), name, fill=(255, 255, 255, 255))
    return img


def main():
    os.makedirs(OUT, exist_ok=True)
    dirs = ('down', 'up', 'left', 'right')
    NF = 6                                  # 每种 6 帧：0-3 走路，4-5 攻击
    hero_me = [[hero_frame(dr, f, GREEN) for f in range(NF)] for dr in dirs]
    hero_other = [[hero_frame(dr, f, ORANGE) for f in range(NF)] for dr in dirs]
    slime = [[slime_frame(f) for f in range(NF)]]
    bat = [[bat_frame(f) for f in range(NF)]]
    orc = [[orc_frame(f) for f in range(NF)]]
    orb = [[orb_frame(f) for f in range(4)]]

    # ---- 特效帧序列（48像素/帧，scale=3）----
    pal_player = ((240, 250, 255, 255), (140, 200, 255, 255), (60, 120, 255, 110))
    pal_orc = ((255, 240, 210, 255), (255, 170, 70, 255), (255, 90, 30, 110))
    slash = [[crescent_frame(f, pal_player) for f in range(4)]]
    slash_orc = [[crescent_frame(f, pal_orc) for f in range(4)]]
    fx_slime = [[slime_slam_frame(f) for f in range(4)]]
    fx_aoe = [[vortex_frame(f) for f in range(6)]]
    fx_heal = [[heal_frame(f) for f in range(6)]]
    fx_line = [[flame_frame(f) for f in range(6)]]

    # ---- 地图贴图与装饰（32像素/帧）----
    ground = [[ground_variant(v) for v in range(3)]]
    wall = [[wall_variant(v) for v in range(2)]]
    props = {
        'prop_tree.png': [[prop_tree()]],
        'prop_pine.png': [[prop_pine()]],
        'prop_rock.png': [[prop_rock()]],
        'prop_crate.png': [[prop_crate()]],
        'prop_barrel.png': [[prop_barrel()]],
        'prop_flower.png': [[prop_flower()]],
        'prop_torch.png': [[prop_torch_frame(0), prop_torch_frame(1)]],
    }

    files = {
        'hero_me.png': build_sheet(hero_me),
        'hero_other.png': build_sheet(hero_other),
        'slime.png': build_sheet(slime),
        'bat.png': build_sheet(bat),
        'orc.png': build_sheet(orc),
        'orb.png': build_sheet(orb),
        'slash.png': build_sheet(slash, scale=3),
        'slash_orc.png': build_sheet(slash_orc, scale=3),
        'fx_slime.png': build_sheet(fx_slime, scale=3),
        'fx_aoe.png': build_sheet(fx_aoe, scale=3),
        'fx_heal.png': build_sheet(fx_heal, scale=3),
        'fx_line.png': build_sheet(fx_line, scale=3),
        'tile_ground.png': build_sheet(ground),
        'tile_wall.png': build_sheet(wall),
        **{n: build_sheet(fr) for n, fr in props.items()},
    }
    for name, im in files.items():
        path = os.path.join(OUT, name)
        im.save(path)
        print(f'生成 {path}  {im.size[0]}x{im.size[1]}')

    pv = preview([(hero_me, 'hero_me'), (hero_other, 'hero_other'),
                  (slime, 'slime'), (bat, 'bat'), (orc, 'orc'), (orb, 'orb'),
                  (slash, 'slash'), (slash_orc, 'slash_orc'), (fx_slime, 'fx_slime'),
                  (fx_aoe, 'fx_aoe'), (fx_heal, 'fx_heal'), (fx_line, 'fx_line'),
                  (ground, 'ground'), (wall, 'wall'),
                  *[(fr, n[:-4]) for n, fr in props.items()]])
    pv.save(os.path.join(OUT, 'preview.png'))
    print(f'生成 {os.path.join(OUT, "preview.png")}  请打开查看效果')


if __name__ == '__main__':
    main()
