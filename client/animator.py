# -*- coding: utf-8 -*-
"""精灵图动画：切帧 + 逐帧播放（元气骑士同款原理：图片不变，按时间快速换帧）
不依赖 world/core，纯显示层工具。
"""
import os
from math import hypot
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


def motion_distance(entity, max_distance):
    """Track displacement for walk cycles and discard teleports."""
    x, y = entity.x, entity.y
    last_x, last_y = getattr(entity, '_draw_pos', (x, y))
    entity._draw_pos = (x, y)
    distance = hypot(x - last_x, y - last_y)
    return distance if 0.08 < distance <= max_distance else 0.0


def walk_frame(entity, dt, stride, frames):
    if dt <= 0:
        return int(getattr(entity, '_walk_phase', 0)), getattr(entity, '_walk_moved', False)
    distance = motion_distance(entity, entity.speed * dt + 1)
    if distance:
        entity._walk_phase = (getattr(entity, '_walk_phase', 0) + distance / stride) % frames
    else:
        entity._walk_phase = 0.0
    entity._walk_moved = bool(distance)
    return int(entity._walk_phase), entity._walk_moved


# Motion sheets: idle, six movement frames, then six frames per action.
WALK_FRAMES = 6
ATTACK_START = 1 + WALK_FRAMES
ACTION_FRAMES = 6


def action_frame(remaining, duration, released):
    progress = max(0, min(1, 1 - remaining / duration)) if duration else 1
    if not released:
        return min(2, int(3 * progress))
    if progress < .38:
        return 3
    if progress < .72:
        return 4
    return 5
