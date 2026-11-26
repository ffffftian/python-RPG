# -*- coding: utf-8 -*-
"""地图生成工具：生成 config/map1.json（64x48格瓦片地图 + 怪物出生点）
运行：python tools/gen_map.py
数据含义：0=地面(可走)  1=墙(障碍)
"""
import json
import os
import random

W, H = 64, 48          # 地图宽高（格数）-> 2048x1536 像素
TILE = 32              # 每格边长（像素）

# 障碍物列表：(列, 行, 宽, 高) 单位=格。散布几堵墙让玩家绕路
BLOCKS = [
    (8, 8, 6, 2), (20, 15, 2, 8), (40, 30, 10, 2), (30, 5, 2, 6),
    (50, 40, 8, 2), (15, 35, 8, 2), (45, 10, 2, 8), (5, 25, 10, 2),
    (35, 20, 2, 6), (55, 20, 6, 2),
]

# 怪物出生数量：类型 -> 只数
SPAWN_COUNTS = {'slime': 5, 'bat': 4, 'orc': 3}
PLAYER_SPAWN = (200, 200)          # 玩家出生点（像素），怪物避开附近 300 像素
random.seed(42)                    # 固定随机种子：每次生成的地图完全一样（可复现）


def gen_spawns(grid):
    """随机挑地面格作为怪物出生点，返回 [{'type','x','y'}, ...]（像素中心）"""
    spawns = []
    need = [t for t, n in SPAWN_COUNTS.items() for _ in range(n)]  # 展开成 ['slime'x5,'bat'x4,'orc'x3]
    tries = 0
    while need and tries < 10000:
        tries += 1
        r, c = random.randrange(2, H - 2), random.randrange(2, W - 2)   # 只在内部区域
        if grid[r][c] == 1:
            continue
        x, y = c * TILE + TILE // 2, r * TILE + TILE // 2
        # 离玩家出生点太近的不要
        if abs(x - PLAYER_SPAWN[0]) + abs(y - PLAYER_SPAWN[1]) < 300:
            continue
        # 离已有出生点太近的不要（间隔至少2格，避免怪扎堆）
        if any(abs(x - s['x']) + abs(y - s['y']) < 64 for s in spawns):
            continue
        t = need.pop(0)
        spawns.append({'type': t, 'x': x, 'y': y})
    return spawns


def gen():
    # 二维列表：H行 x W列，先全部填0（地面）
    grid = [[0] * W for _ in range(H)]
    # 四周外墙
    for c in range(W):
        grid[0][c] = 1
        grid[H - 1][c] = 1
    for r in range(H):
        grid[r][0] = 1
        grid[r][W - 1] = 1
    # 内部障碍块
    for (c0, r0, bw, bh) in BLOCKS:
        for r in range(r0, r0 + bh):
            for c in range(c0, c0 + bw):
                grid[r][c] = 1
    spawns = gen_spawns(grid)
    data = {'tile': TILE, 'w': W, 'h': H, 'grid': grid, 'spawns': spawns}
    out = os.path.join(os.path.dirname(__file__), '..', 'config', 'map1.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    print(f'生成完成: {os.path.normpath(out)}  {W}x{H}格, 障碍块{len(BLOCKS)}个, 怪物{len(spawns)}只')


if __name__ == '__main__':
    gen()
