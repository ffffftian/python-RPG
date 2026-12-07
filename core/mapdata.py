# -*- coding: utf-8 -*-
"""地图数据：加载 config/*.json，提供"某像素矩形是否撞墙"查询
纯逻辑，不依赖 pygame —— 服务器和客户端都使用它。
"""
import json
import os
from math import floor

from core.geometry import segment_box

TILE = 32   # 每格边长（像素），加载 json 时会用里面的值覆盖


class GameMap:
    def __init__(self, tile, w, h, grid):
        self.tile = tile           # 每格像素
        self.w = w                 # 宽（格数）
        self.h = h                 # 高（格数）
        self.grid = grid           # 二维列表 grid[行][列]，1=墙 0=地面
        self.pixel_w = w * tile    # 地图总宽（像素）
        self.pixel_h = h * tile    # 地图总高（像素）

    @classmethod
    def load(cls, path):
        """从 json 文件加载地图"""
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        m = cls(data['tile'], data['w'], data['h'], data['grid'])
        m.spawns = data.get('spawns', [])   # 怪物出生点（没有则为空列表）
        return m

    def solid_cell(self, row, col):
        """某个格子是否是墙；越界按墙处理（保险，防止数值异常穿出地图）"""
        if row < 0 or row >= self.h or col < 0 or col >= self.w:
            return True
        return self.grid[row][col] == 1

    def rect_hits_wall(self, x, y, w, h):
        """AABB 碰撞检测：左上角(x,y)、宽w、高h 的矩形是否压到任何墙格
        思路：算出矩形覆盖到的格子范围，逐格查询
        """
        c0 = int(x) // self.tile                    # 最左列
        c1 = int(x + w - 0.001) // self.tile        # 最右列（-0.001 防止正好压线多算一格）
        r0 = int(y) // self.tile                    # 最上行
        r1 = int(y + h - 0.001) // self.tile        # 最下行
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if self.solid_cell(r, c):
                    return True
        return False


    def wall_fraction(self, x, y, dx, dy, padding=0):
        """Return the earliest wall hit on a segment, including a swept half-size."""
        t = self.tile
        best = None
        c0 = floor((min(x, x + dx) - padding) / t)
        c1 = floor((max(x, x + dx) + padding) / t)
        r0 = floor((min(y, y + dy) - padding) / t)
        r1 = floor((max(y, y + dy) + padding) / t)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if self.solid_cell(r, c):
                    hit = segment_box(x, y, dx, dy, c*t - padding, r*t - padding,
                                      (c+1)*t + padding, (r+1)*t + padding)
                    if hit is not None and (best is None or hit < best):
                        best = hit
        return best

    def has_sight(self, x, y, tx, ty):
        return self.wall_fraction(x, y, tx - x, ty - y) is None


def default_map():
    """返回默认地图路径（相对 game 目录）"""
    return os.path.join(os.path.dirname(__file__), '..', 'config', 'map1.json')
