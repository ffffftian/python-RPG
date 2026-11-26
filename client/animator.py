# -*- coding: utf-8 -*-
"""精灵图动画：切帧 + 逐帧播放（元气骑士同款原理：图片不变，按时间快速换帧）
不依赖 world/core，纯显示层工具。
"""
import os
import pygame

ASSETS = os.path.join(os.path.dirname(__file__), '..', 'assets')


class SpriteSheet:
    """把整张精灵图按 rows×cols 网格切成单帧 Surface"""

    def __init__(self, filename, rows, cols=None):
        path = os.path.join(ASSETS, filename)
        self.ok = os.path.exists(path)      # 文件不存在时 ok=False，渲染层退回方块画法
        self.cols = cols
        self.frames = []                    # frames[行][列] = Surface
        if self.ok:
            img = pygame.image.load(path).convert_alpha()
            if cols is None:                # 未指定列数时自动识别：帧为正方形
                cols = img.get_width() // (img.get_height() // rows)
            self.cols = cols
            fw = img.get_width() // cols    # 整除得单帧宽高
            fh = img.get_height() // rows
            for r in range(rows):
                self.frames.append([
                    img.subsurface((c * fw, r * fh, fw, fh)) for c in range(cols)
                ])

    def frame(self, row, col):
        return self.frames[row][col % self.cols]


def move_state(e):
    """记录实体上一帧位置，返回 (本帧是否移动, 水平位移, 垂直位移)。
    状态直接挂在实体属性 _lx/_ly 上：怪物死亡重生是新对象，会自动回到默认值。"""
    lx = getattr(e, '_lx', e.x)
    ly = getattr(e, '_ly', e.y)
    moved = (lx != e.x) or (ly != e.y)
    dx, dy = e.x - lx, e.y - ly
    e._lx, e._ly = e.x, e.y
    return moved, dx, dy


def step_anim(e, dt, fps, moved, nframes):
    """推进实体动画时钟，返回当前帧序号；静止时归零（第0帧=站立姿态）"""
    if not moved:
        e._anim_t = 0.0
        return 0
    e._anim_t = getattr(e, '_anim_t', 0.0) + dt
    return int(e._anim_t * fps) % nframes


ACT_HALF = 0.125   # 攻击动作半程时刻（总时长0.25秒，逻辑层 act_t 倒计时）


def attack_frame(e, cols=6):
    """实体正在攻击时返回攻击帧列号：前半程=倒数第2列(起手)，后半程=末列(挥出)；
    否则 None。攻击帧固定在精灵表最后两列，走路帧数可变"""
    t = getattr(e, 'act_t', 0)
    if t <= 0:
        return None
    return cols - 2 if t > ACT_HALF else cols - 1
