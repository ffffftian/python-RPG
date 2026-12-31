# -*- coding: utf-8 -*-
"""显示层：摄像机 + 瓦片地图渲染 + 玩家/怪物绘制 + HUD + 战斗特效
只负责"把 world 的状态画出来"，不做任何游戏规则判断。
"""
import math
from functools import lru_cache

import pygame
from core.world import SPAWN_X, SPAWN_Y
from core.growth import SKILLS
from client.animator import ACTION_FRAMES, ATTACK_START, WALK_FRAMES, SpriteSheet, action_frame, walk_frame
from client.fonts import get_font

VIEW_W, VIEW_H = 800, 600          # 窗口大小（视口）
COL_GROUND_A = (46, 52, 64)        # 地面颜色A（棋盘格交错）
COL_GROUND_B = (52, 58, 70)
COL_WALL = (110, 110, 125)         # 墙
COL_ME = (80, 200, 120)            # 自己
COL_OTHER = (220, 120, 80)         # 别人
COOP_COLORS = ((255, 221, 132), (185, 210, 255))
# Visible idle height, shadow width and movement distance per frame, in pixels.
MONSTER_ART = {
    'slime': (16, 18, 8),
    'bat': (23, 14, 13),
    'goblin': (30, 24, 13),
    'skeleton': (32, 25, 11),
    'orc': (45, 39, 13),
}
HERO_ART = {'mage': (33, 13), 'archer': (32, 15), 'priest': (34, 15)}
MOTION_FOOT_OFFSET = 27
MOTION_COLUMNS = ATTACK_START + ACTION_FRAMES
SIGNATURE_SKILLS = {'mage': 'fireball', 'archer': 'power_shot', 'priest': 'heal'}
ROW_DOWN, ROW_UP, ROW_LEFT, ROW_RIGHT = 0, 1, 2, 3  # 英雄精灵图：行=方向
HERO_TINTS = {0: None,                     # 自己=原色
              1: (255, 185, 150),          # 别人1：暖橙
              2: (165, 205, 255),          # 别人2：冷蓝
              3: (215, 170, 255)}          # 别人3：淡紫（同职业靠颜色区分）
DARKNESS = 150          # 环境暗度（alpha 0~255，越大越黑）
TORCH_LIGHT_R = 110     # 火把光照半径（像素）
HERO_LIGHT_R = 95       # 英雄光环半径


class Camera:
    """摄像机：跟随目标，并把位置钳制在地图范围内"""

    def __init__(self, map_pixel_w, map_pixel_h):
        self.x = 0.0
        self.y = 0.0
        self.map_w = map_pixel_w
        self.map_h = map_pixel_h

    def follow(self, tx, ty):
        self.x = max(0, min(self.map_w - VIEW_W, tx - VIEW_W / 2))
        self.y = max(0, min(self.map_h - VIEW_H, ty - VIEW_H / 2))

    def apply(self, px, py):
        return px - self.x, py - self.y


class FloatText:
    """飘字：伤害数字/提示，向上飘并渐隐"""

    LIFE = 0.9   # 存活秒数

    def __init__(self, x, y, text, color):
        self.x, self.y, self.text, self.color = x, y, text, color
        self.life = self.LIFE

    def update_draw(self, screen, font, cam, dt):
        self.life -= dt
        self.y -= 40 * dt                 # 每秒上飘40像素
        if self.life <= 0:
            return False                  # False = 已过期，让调用方删掉
        sx, sy = cam.apply(self.x, self.y)
        alpha = max(0, min(255, int(255 * self.life / self.LIFE)))   # 越接近消失越透明
        surf = font.render(self.text, True, self.color)
        surf.set_alpha(alpha)
        screen.blit(surf, (sx - 20, sy))
        return True


class Renderer:
    def __init__(self, screen, gmap):
        self.screen = screen
        self.gmap = gmap
        self.cam = Camera(gmap.pixel_w, gmap.pixel_h)
        self.font = get_font(16)
        self.big_font = get_font(20, bold=True)
        self.floats = []        # 飘字列表
        self.effects = []
        self.fx_overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        self.hero_sheets = {kind: SpriteSheet(f'motion/{kind}.png', 4, MOTION_COLUMNS + ACTION_FRAMES)
                            for kind in HERO_ART}
        self.hero_sheets['knight'] = SpriteSheet('hero_knight_motion.png', 4, 9)
        self._tint_cache = {}
        self.mon_sheets = {kind: SpriteSheet(f'motion/{kind}.png', 4, MOTION_COLUMNS) for kind in MONSTER_ART}
        self.orb = SpriteSheet('orb.png', 1, 4)                # 蝙蝠的魔法弹
        # 职业普攻弹道：6帧 = 0-3飞行循环 + 4-5消散
        self.proj_sheets = {'monster': self.orb,
                            'archer': SpriteSheet('proj_arrow.png', 1, 6),
                            'mage': SpriteSheet('proj_mage.png', 1, 6),
                            'priest': SpriteSheet('proj_priest.png', 1, 6)}
        self.t = 0.0            # 全局动画时钟（魔法弹/火把脉动用）
        # ---- 攻击特效帧序列（48像素/帧）----
        self.slash_sheet = SpriteSheet('slash.png', 1, 4)       # 玩家蓝白月牙斩
        self.slash_orc = SpriteSheet('slash_orc.png', 1, 4)     # 兽人橙色月牙斩
        self.fx_slime = SpriteSheet('fx_slime.png', 1, 4)       # 史莱姆陷地地刺
        # ---- 技能特效帧序列 ----
        self.fx_sheets = {'aoe': SpriteSheet('fx_aoe.png', 1, 6),    # 旋风
                          'heal': SpriteSheet('fx_heal.png', 1, 5),  # 治疗法阵
                          'line': SpriteSheet('fx_line.png', 1, 6)}  # 火焰冲击
        # ---- 地图贴图与装饰 ----
        self.tile_ground = SpriteSheet('tile_ground.png', 1, 3)  # 石砖地面3变体
        self.tile_wall = SpriteSheet('tile_wall.png', 1, 2)      # 石砖墙2变体
        self.props = [SpriteSheet(n, 1, 1) for n in
                      ('prop_tree.png', 'prop_pine.png', 'prop_rock.png',
                       'prop_crate.png', 'prop_barrel.png', 'prop_flower.png')]
        self.torch = SpriteSheet('prop_torch.png', 1, 2)         # 火把2帧火焰
        self.props.append(self.torch)   # 火把放装饰表末位（画火焰帧+光晕）
        self.torch_glows = [self._torch_glow(gmap.tile, alpha) for alpha in (33, 45, 55, 66, 78)]
        self.decor = self._build_decor(gmap)                     # 装饰物布置
        # ---- 脚底影子：多层同心椭圆叠加出边缘羽化的软阴影（去背景素材不带影子）----
        self.shadow = pygame.Surface((26, 10), pygame.SRCALPHA)
        for i in range(5):                     # 由小到大叠5层，中心最深边缘渐隐
            r = pygame.Rect(0, 0, 8 + i * 5, 3 + i * 2)
            r.center = (13, 5)
            pygame.draw.ellipse(self.shadow, (15, 15, 20, 8 * (i + 1)), r)
        # ---- 光照系统：全屏暗幕 + 径向渐变光斑 ----
        self.dark = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        self.lights_torch = [self._make_light(TORCH_LIGHT_R, DARKNESS + d)
                             for d in (60, 85, 110)]   # 三档亮度轮换=火光摇曳
        self.light_hero = self._make_light(HERO_LIGHT_R, DARKNESS + 45)

    @staticmethod
    def _torch_glow(tile, alpha):
        glow = pygame.Surface((tile * 2, tile * 2), pygame.SRCALPHA)
        pygame.draw.circle(glow, (255, 180, 80, alpha), (tile, tile), round(tile * 0.9))
        return glow

    @staticmethod
    def _make_light(radius, intensity):
        """径向渐变光斑：黑色 + alpha从边缘0线性升到中心intensity。
        使用时对暗幕做 BLEND_RGBA_SUB：光斑alpha越大处暗幕被减得越透明=越亮，
        中心最亮、向外渐暗，形成光圈"""
        light = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
        for i in range(radius):
            r = radius - i
            a = min(255, int(intensity * (i / radius)))   # 钳制到255防超限
            pygame.draw.circle(light, (0, 0, 0, a), (radius, radius), r)
        return light

    def _draw_darkness(self, world):
        """光照层：全屏暗幕盖在场景上，火把/英雄位置用径向光斑把暗幕
        减透明（BLEND_RGBA_SUB）= 光源处渐变亮，其余地方变暗"""
        self.dark.fill((0, 0, 0, DARKNESS))
        t = self.gmap.tile
        torch_i = len(self.props) - 1
        for r, c, pi in self.decor:               # 火把光圈（视口内的才处理）
            if pi != torch_i:
                continue
            sx, sy = self.cam.apply(c * t + t // 2, r * t + t // 2)
            if -TORCH_LIGHT_R <= sx <= VIEW_W + TORCH_LIGHT_R and \
               -TORCH_LIGHT_R <= sy <= VIEW_H + TORCH_LIGHT_R:
                li = int(self.t * 6 + r * 2 + c) % 3     # 三档亮度轮换=火光摇曳
                self.dark.blit(self.lights_torch[li],
                               (sx - TORCH_LIGHT_R, sy - TORCH_LIGHT_R),
                               special_flags=pygame.BLEND_RGBA_SUB)
        for p in world.players.values():           # 英雄光环：脚下渐变亮圈
            sx, sy = self.cam.apply(p.x, p.y)
            self.dark.blit(self.light_hero, (sx - HERO_LIGHT_R, sy - HERO_LIGHT_R),
                           special_flags=pygame.BLEND_RGBA_SUB)
        self.screen.blit(self.dark, (0, 0))

    def _build_decor(self, gmap):
        """按格子坐标哈希确定性布置装饰：约8%地面格子有道具，
        纯显示不参与碰撞；避开玩家出生点和怪物出生点附近"""
        t = gmap.tile
        sc, sr = SPAWN_X // t, SPAWN_Y // t
        blocked = {(sr + dr, sc + dc) for dr in range(-2, 3) for dc in range(-2, 3)}
        for s in getattr(gmap, 'spawns', []):    # 怪物出生点也别挡
            blocked.add((s['y'] // t, s['x'] // t))
        decor = []
        for r_ in range(gmap.h):
            for c_ in range(gmap.w):
                if gmap.solid_cell(r_, c_) or (r_, c_) in blocked:
                    continue
                h = (r_ * 73856093 ^ c_ * 19349663) & 0xffffffff   # 坐标哈希
                if h % 100 < 8:                  # 8%概率放装饰
                    decor.append((r_, c_, (h // 8) % len(self.props)))
        return decor

    def draw(self, world, my_pid, dt=0.0, flip=True, *, local_pids=()):
        me = world.players.get(my_pid)
        local_players = tuple(world.players[pid] for pid in local_pids)
        if local_players:
            self.cam.follow(sum(p.x for p in local_players) / len(local_players),
                            sum(p.y for p in local_players) / len(local_players))
        elif me:
            self.cam.follow(me.x, me.y)
        self.t += dt           # 全局动画时钟推进

        # 消费逻辑层事件 -> 生成视觉对象
        self._consume_events(world.events)
        world.events.clear()

        self._draw_tiles()
        for m in world.monsters:
            if self._visible(m.x, m.y, 72):
                self._draw_monster(m, dt)
        for p in world.players.values():
            if self._visible(p.x, p.y):
                self._draw_player(p, p.pid == my_pid, dt, show_status=not local_players)
        self._draw_darkness(world)
        for pr in world.projectiles:
            self._draw_projectile(pr)
        self._draw_effects(dt)
        # 飘字最上层
        self.floats = [f for f in self.floats if f.update_draw(self.screen, self.big_font, self.cam, dt)]
        if local_players:
            self._draw_coop_markers(local_players)
        elif me:
            self._draw_hud(me)
        if flip:
            pygame.display.flip()

    def _draw_coop_markers(self, players):
        center = pygame.Vector2(VIEW_W / 2, VIEW_H / 2)
        for index, player in enumerate(players):
            color = COOP_COLORS[index]
            sx, sy = self.cam.apply(player.x, player.y)
            label = self._label(f'P{index + 1}', color)
            if 0 <= sx < VIEW_W and 0 <= sy < VIEW_H:
                x = max(22, min(VIEW_W - 22, sx))
                y = sy - 38 if sy >= 72 else sy + 28
                badge = label.get_rect(center=(x, y))
            else:
                ray = pygame.Vector2(sx, sy) - center
                # 用屏幕中心到角色的射线求内缩边界交点。
                scale = max(abs(ray.x) / (center.x - 35), abs(ray.y) / (center.y - 60))
                edge = center + ray / scale
                forward = ray.normalize()
                side = pygame.Vector2(-forward.y, forward.x)
                base = edge + forward * 16
                pygame.draw.polygon(self.screen, color,
                                    (base + forward * 9, base + side * 6, base - side * 6))
                badge = label.get_rect(center=edge)
            pygame.draw.rect(self.screen, (30, 37, 55), badge.inflate(8, 4), border_radius=4)
            self.screen.blit(label, badge)

    # ---------- 事件 -> 特效 ----------

    def _consume_events(self, events):
        for ev in events:
            kind = ev[0]
            if kind == 'hit':
                _, x, y, text = ev[0], ev[1], ev[2], ev[3]
                on_me = len(ev) > 4
                color = (255, 90, 90) if on_me else (255, 230, 120)
                self.floats.append(FloatText(x, y - 20, text, color))
            elif kind == 'kill':
                self.floats.append(FloatText(ev[1], ev[2] - 36, ev[3], (255, 200, 60)))
            elif kind == 'levelup':
                self.floats.append(FloatText(ev[1], ev[2] - 52, ev[3], (120, 220, 255)))
            elif kind == 'respawn':
                self.floats.append(FloatText(SPAWN_X, SPAWN_Y - 40, ev[3], (255, 120, 120)))
            elif kind == 'heal':
                self.floats.append(FloatText(ev[1], ev[2] - 30, ev[3], (120, 255, 140)))
            elif kind == 'drop':
                self.floats.append(FloatText(ev[1], ev[2] - 44, ev[3], (255, 210, 90)))
            elif kind == 'learn':
                self.floats.append(FloatText(ev[1], ev[2] - 58, ev[3], (170, 200, 255)))
            elif kind in ('cast', 'swing', 'matk', 'launch', 'impact', 'fade'):
                self.effects.append([ev, 0.0])
            elif kind == 'notice':
                self.floats.append(FloatText(ev[1], ev[2] - 42, ev[3], (190, 216, 250)))

    def _visible(self, x, y, margin=48):
        sx, sy = self.cam.apply(x, y)
        return -margin <= sx <= VIEW_W + margin and -margin <= sy <= VIEW_H + margin

    def _area_points(self, area):
        x, y, fx, fy, length, width = area
        sx, sy = self.cam.apply(x, y)
        ox, oy = -fy * width / 2, fx * width / 2
        ex, ey = sx + fx * length, sy + fy * length
        return [(sx + ox, sy + oy), (ex + ox, ey + oy),
                (ex - ox, ey - oy), (sx - ox, sy - oy)]

    @staticmethod
    @lru_cache(maxsize=448)
    def _fx_frame(sheet, index, width, height, degrees):
        image = sheet.frame(0, index)
        if (width, height) != image.get_size():
            image = pygame.transform.scale(image, (width, height))
        return pygame.transform.rotate(image, degrees) if degrees else image

    def _draw_effects(self, dt):
        if not self.effects:
            return
        self.fx_overlay.fill((0, 0, 0, 0))
        durations = {'cast': .40, 'swing': .22, 'matk': .30, 'launch': .13,
                     'impact': .23, 'fade': .14}
        alive = []
        for effect in self.effects:
            ev, elapsed = effect
            kind = ev[0]
            progress = elapsed / durations[kind]
            if progress >= 1:
                continue
            if kind in ('cast', 'swing', 'matk'):
                name, area = (None, ev[1:]) if kind == 'swing' else (ev[1], ev[2:])
                self._draw_attack_effect(kind, name, area, progress)
            else:
                self._draw_burst(*ev[1:4], kind, progress, kind == 'impact' and ev[4])
            effect[1] += dt
            alive.append(effect)
        self.effects = alive
        self.screen.blit(self.fx_overlay, (0, 0))

    def _draw_attack_effect(self, kind, name, area, progress):
        x, y, fx, fy, length, width = area
        if not self._visible(x, y, length + 48):
            return
        sx, sy = self.cam.apply(x, y)
        shape = SKILLS[name]['type'] if kind == 'cast' else 'melee'
        angle = round(-math.degrees(math.atan2(fy, fx)))
        if kind == 'matk' and name == 'bat':
            self._draw_burst(x + fx * 12, y + fy * 12, 'monster', 'launch', progress, False)
            return
        if shape in ('heal', 'aoe'):
            sheet = self.fx_sheets[shape]
            radius = round(length) if shape == 'aoe' else 26
            color = (119, 220, 255) if shape == 'aoe' else (255, 218, 133)
            pygame.draw.circle(self.fx_overlay, (*color, int(175 * (1-progress))),
                               (round(sx), round(sy)), radius, 2)
            pygame.draw.circle(self.fx_overlay, (*color, int(70 * (1-progress))),
                               (round(sx), round(sy)), max(2, round(radius * (.65 + .30 * progress))), 1)
            fw = fh = 72 if shape == 'aoe' else 58
            angle = 0
        else:
            if length < 2:
                return
            sx += fx * length * .5
            sy += fy * length * .5
            color = (255, 160, 78) if shape == 'line' or kind == 'matk' else (141, 220, 255)
            if kind != 'matk':
                pygame.draw.polygon(self.fx_overlay, (*color, int(100 * (1-progress))), self._area_points(area), 1)
            if shape == 'line':
                sheet = self.fx_sheets['line']
                fw, fh = round(length), round(width)
            elif kind == 'matk' and name == 'slime':
                sheet = self.fx_slime
                fw, fh = round(length), round(width)
            else:
                sheet = self.slash_orc if kind == 'matk' else self.slash_sheet
                fw, fh = min(round(length), round(width)), round(width)
                angle += 180
        if sheet.ok:
            index = min(sheet.cols - 1, int(progress * sheet.cols))
            image = self._fx_frame(sheet, index, max(1, fw), max(1, fh), angle)
            self.fx_overlay.blit(image, image.get_rect(center=(round(sx), round(sy))))

    def _draw_burst(self, x, y, style, kind, progress, hit):
        if not self._visible(x, y):
            return
        sx, sy = self.cam.apply(x, y)
        color = {'archer': (170, 224, 255), 'mage': (191, 126, 255),
                 'priest': (255, 219, 137), 'monster': (233, 139, 253), 'power_shot': (177, 243, 147)}.get(style, (230, 245, 255))
        radius = (4 + 13 * progress) if kind == 'impact' else (2 + 7 * progress)
        alpha = round(230 * (1 - progress))
        pygame.draw.circle(self.fx_overlay, (*color, alpha), (round(sx), round(sy)), round(radius), 1)
        for i in range(6 if hit else 4):
            angle = i * math.tau / (6 if hit else 4) + .25
            vx, vy = math.cos(angle), math.sin(angle)
            start = (sx + vx * radius, sy + vy * radius)
            end = (sx + vx * (radius + 5), sy + vy * (radius + 5))
            pygame.draw.line(self.fx_overlay, (*color, alpha), start, end, 2 if hit else 1)

    # ---------- 绘制 ----------

    def _draw_tiles(self):
        t = self.gmap.tile
        c0 = int(self.cam.x) // t
        r0 = int(self.cam.y) // t
        c1 = int(self.cam.x + VIEW_W) // t + 1
        r1 = int(self.cam.y + VIEW_H) // t + 1
        for r in range(r0, r1):
            for c in range(c0, c1):
                sx, sy = self.cam.apply(c * t, r * t)
                rect = pygame.Rect(int(sx), int(sy), t, t)
                if self.gmap.solid_cell(r, c):
                    if self.tile_wall.ok:    # 石砖墙，裂纹变体按坐标哈希
                        self.screen.blit(self.tile_wall.frame(0, (r * 3 + c) & 1), rect)
                    else:
                        pygame.draw.rect(self.screen, COL_WALL, rect)
                else:
                    if self.tile_ground.ok:  # 石砖地面，3变体按坐标哈希
                        self.screen.blit(self.tile_ground.frame(0, (r * 7 + c * 13) % 3), rect)
                    else:
                        color = COL_GROUND_A if (r + c) % 2 == 0 else COL_GROUND_B
                        pygame.draw.rect(self.screen, color, rect)
        # 装饰层：树/石/箱/桶/花，纯显示不挡路
        for r, c, pi in self.decor:
            if not (r0 <= r <= r1 and c0 <= c <= c1):
                continue
            sx, sy = self.cam.apply(c * t, r * t)
            if pi == len(self.props) - 1:    # 火把：火焰2帧 + 闪烁光晕
                self.screen.blit(self.torch.frame(0, int(self.t * 6) % 2), (int(sx), int(sy)))
                glow_index = round(2 + 2 * math.sin(self.t * 5 + r + c))
                glow = self.torch_glows[glow_index]
                self.screen.blit(glow, (int(sx) - t // 2, int(sy) - t // 2))
            else:
                self.screen.blit(self.props[pi].frame(0, 0), (int(sx), int(sy)))

    def _draw_bar(self, sx, sy, w, ratio, bg, fg):
        """血条通用画法：底色 + 按比例的前景色"""
        pygame.draw.rect(self.screen, bg, pygame.Rect(sx, sy, w, 5))
        pygame.draw.rect(self.screen, fg, pygame.Rect(sx, sy, int(w * max(0, ratio)), 5))

    def _hero_sheet(self, p, is_me):
        """按职业取精灵表；自己用原色，别人按 pid 染色区分（同职业也能分辨）"""
        cls = getattr(p, 'cls', 'knight')
        tid = 0 if is_me else 1 + p.pid % 3
        key = (cls, tid)
        if key not in self._tint_cache:
            base = self.hero_sheets.get(cls)
            if base is None:
                base = self.hero_sheets['knight']
            t = HERO_TINTS[tid]
            if t is None:
                self._tint_cache[key] = base
            else:
                copy = SpriteSheet.__new__(SpriteSheet)
                copy.ok, copy.cols = base.ok, base.cols
                copy.frames = [[f.copy() for f in row] for row in base.frames]
                for row in copy.frames:                # 乘法染色：保留明暗只偏色相
                    for f in row:
                        f.fill(t, special_flags=pygame.BLEND_RGB_MULT)
                self._tint_cache[key] = copy
        return self._tint_cache[key]

    @staticmethod
    @lru_cache(maxsize=128)
    def _flash(image):
        bright = image.copy()
        bright.fill((100, 82, 65, 0), special_flags=pygame.BLEND_RGB_ADD)
        return bright

    @lru_cache(maxsize=128)
    def _label(self, text, color):
        return self.font.render(text, True, color)

    @staticmethod
    def _direction_row(facing):
        fx, fy = facing
        if abs(fy) > abs(fx) or (abs(fx) == abs(fy) and fy < 0):
            return ROW_UP if fy < 0 else ROW_DOWN
        return ROW_LEFT if fx < 0 else ROW_RIGHT

    @lru_cache(maxsize=8)
    def _entity_shadow(self, width):
        height = max(6, round(width * 10 / 26))
        return pygame.transform.scale(self.shadow, (width, height))

    def _draw_body(self, entity, image, sx, sy, foot_offset, shadow_width=26):
        shadow = self._entity_shadow(shadow_width)
        self.screen.blit(shadow, (sx - shadow_width / 2, sy + 10 - shadow.get_height() / 2))
        if entity.hurt_t > .055:
            image = self._flash(image)
        self.screen.blit(image, image.get_rect(midbottom=(round(sx), round(sy + 12 + foot_offset))))

    def _entity_status(self, entity, sx, sy, height, width, hero):
        label = self._label(entity.name, (240, 240, 240) if hero else (220, 220, 220))
        top = round(sy + 4 - height)
        self._draw_bar(sx - width / 2, top, width, entity.hp / entity.max_hp,
                       (60, 30, 30), (90, 210, 110) if hero else (220, 80, 80))
        self.screen.blit(label, label.get_rect(midbottom=(round(sx), top - 3)))

    def _draw_player(self, p, is_me, dt=0.0, *, show_status=True):
        sx, sy = self.cam.apply(p.x, p.y)
        sheet = self._hero_sheet(p, is_me)
        action = p.action
        art = HERO_ART.get(p.cls)
        if sheet.ok:
            row = self._direction_row(action.facing if action else p.facing)
            if art is None:
                # The knight keeps the original frame indices, stride and anchor.
                col, moving = walk_frame(p, dt, 17, 5)
                if action:
                    pose = 0 if not action.released else 1 if action.remaining > action.recovery * .46 else 2
                    col = 6 + pose
                else:
                    col = 1 + col if moving else 0
                self._draw_body(p, sheet.frame(row, col), sx, sy, foot_offset=11)
            else:
                _, stride = art
                col, moving = walk_frame(p, dt, stride, WALK_FRAMES)
                col = 1 + col if moving else 0
                if action:
                    duration = action.recovery if action.released else action.windup
                    start = ATTACK_START
                    if action.skill and SIGNATURE_SKILLS.get(p.cls) == action.skill:
                        start += ACTION_FRAMES
                    col = start + action_frame(action.remaining, duration, action.released)
                self._draw_body(p, sheet.frame(row, col), sx, sy, MOTION_FOOT_OFFSET)
        else:
            color = COL_ME if is_me else COL_OTHER
            pygame.draw.rect(self.screen, color, (sx - p.size / 2, sy - p.size / 2, p.size, p.size))
        if show_status:
            self._entity_status(p, sx, sy, art[0] if art else 32, p.size, True)

    def _draw_monster(self, monster, dt=0.0):
        sx, sy = self.cam.apply(monster.x, monster.y)
        sheet = self.mon_sheets.get(monster.model)
        height, shadow, stride = MONSTER_ART.get(monster.model, (26, 26, 12))
        if sheet and sheet.ok:
            col, moving = walk_frame(monster, dt, stride, WALK_FRAMES)
            col = 1 + col if moving else 0
            winding_up = monster.state == 'windup'
            attacking = winding_up or monster.recover > 0
            row = self._direction_row(monster.attack_facing if attacking else monster.facing)
            if attacking:
                if winding_up:
                    remaining, duration = monster.windup_left, monster.windup_time
                else:
                    remaining, duration = monster.recover, monster.RECOVERY
                col = ATTACK_START + action_frame(remaining, duration, not winding_up)
            elif monster.model == 'bat':
                col = 1 + int(self.t * 12 + monster.home[0] / 60) % WALK_FRAMES
            self._draw_body(monster, sheet.frame(row, col), sx, sy, MOTION_FOOT_OFFSET, shadow)
        else:
            size = monster.size
            pygame.draw.rect(self.screen, (180, 180, 180), (sx - size / 2, sy - size / 2, size, size))
        self._entity_status(monster, sx, sy, height, max(20, shadow), False)

    def _draw_projectile(self, pr):
        """飞行弹道：0-3帧飞行循环；射程剩不到30%时切4-5消散帧（逐步消失）；
        箭矢按飞行方向旋转，光球本身圆润不用转"""
        sx, sy = self.cam.apply(pr.x, pr.y)
        if not (-60 < sx < VIEW_W + 60 and -60 < sy < VIEW_H + 60):   # 视口裁剪
            return
        sh = self.proj_sheets.get(pr.kind, self.orb)
        if not sh.ok:
            return
        if sh.cols > 4 and pr.range_left < pr.max_range * 0.3:                        # 接近射程尽头：消散
            col = 4 if pr.range_left > pr.max_range * 0.15 else 5
        else:
            col = int(self.t * 12) % 4                                # 飞行循环 12帧/秒
        index = min(col, sh.cols - 1)
        angle = round(-math.degrees(math.atan2(pr.vy, pr.vx))) if pr.kind == 'archer' else 0
        img = self._fx_frame(sh, index, *sh.frame(0, index).get_size(), angle)
        self.screen.blit(img, (sx - img.get_width() / 2, sy - img.get_height() / 2))

    def _draw_hud(self, me):
        """左上角状态栏：名字/等级/技能点/血条/经验条"""
        x, y = 14, 12
        title = f'{me.name}  Lv.{me.level}'
        if me.skill_points > 0:
            title += f'  技能点:{me.skill_points}(按K学习)'
        self.screen.blit(self.big_font.render(title, True, (240, 240, 240)), (x, y))
        # 血条
        pygame.draw.rect(self.screen, (60, 30, 30), pygame.Rect(x, y + 30, 200, 14))
        hp_w = int(200 * max(0, me.hp / me.max_hp))
        pygame.draw.rect(self.screen, (90, 210, 110), pygame.Rect(x, y + 30, hp_w, 14))
        self.screen.blit(self.font.render(f'{me.hp:g}/{me.max_hp:g}', True, (255, 255, 255)), (x + 210, y + 30))
        # 经验条
        from core.combat import next_exp
        need = next_exp(me.level)
        pygame.draw.rect(self.screen, (40, 40, 70), pygame.Rect(x, y + 50, 200, 10))
        exp_w = int(200 * me.exp / need)
        pygame.draw.rect(self.screen, (110, 160, 255), pygame.Rect(x, y + 50, exp_w, 10))
        self.screen.blit(self.font.render(f'EXP {me.exp}/{need}', True, (200, 200, 255)), (x + 210, y + 48))
