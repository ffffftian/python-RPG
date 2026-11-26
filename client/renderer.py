# -*- coding: utf-8 -*-
"""显示层：摄像机 + 瓦片地图渲染 + 玩家/怪物绘制 + HUD + 战斗特效
只负责"把 world 的状态画出来"，不做任何游戏规则判断。
"""
import math
import pygame
from core.world import SPAWN_X, SPAWN_Y
from core.growth import SKILLS
from client.animator import SpriteSheet, move_state, step_anim, attack_frame
from client.fonts import get_font

VIEW_W, VIEW_H = 800, 600          # 窗口大小（视口）
COL_GROUND_A = (46, 52, 64)        # 地面颜色A（棋盘格交错）
COL_GROUND_B = (52, 58, 70)
COL_WALL = (110, 110, 125)         # 墙
COL_ME = (80, 200, 120)            # 自己
COL_OTHER = (220, 120, 80)         # 别人
MONSTER_COLORS = {                 # 怪物配色（对应数据库 monsters 表的 color 字段）
    'slime': (120, 190, 90),
    'bat': (150, 120, 200),
    'orc': (200, 100, 80),
    'skeleton': (215, 215, 195),
}
HERO_FPS = 8                                        # 英雄走路动画帧率
MONSTER_FPS = {'slime': 6, 'bat': 10, 'orc': 7, 'skeleton': 7}   # 各怪物动画帧率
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
        self.slash = None       # 挥击特效 (x, y, size, 剩余时间)
        self.casts = []         # 技能特效 [(sid, x, y, life), ...]
        self.mon_fx = []        # 怪物攻击特效 [x, y, dirx, diry, 类型, 剩余时间]
        # ---- 精灵图动画（图片由 tools/slice_art.py 从美术素材切图生成）----
        # 每种图 6 列：0-3 走路帧，4-5 攻击帧；魔法弹 4 列脉动
        self.hero_sheets = {c: SpriteSheet(f'hero_{c}.png', 4)      # 列数自动识别(走路帧数可变)
                            for c in ('knight', 'mage', 'archer', 'priest')}
        self._tint_cache = {}    # (职业, 色号) -> 染色后的精灵表（同职业玩家区分用）
        self.mon_sheets = {t: SpriteSheet(f'{t}.png', 1, 6) for t in MONSTER_COLORS}
        self.orb = SpriteSheet('orb.png', 1, 4)                # 蝙蝠的魔法弹
        # 职业普攻弹道：6帧 = 0-3飞行循环 + 4-5消散
        self.proj_sheets = {'monster': self.orb,
                            'archer': SpriteSheet('proj_arrow.png', 1, 6),
                            'mage': SpriteSheet('proj_mage.png', 1, 6),
                            'priest': SpriteSheet('proj_priest.png', 1, 6)}
        self.t = 0.0            # 全局动画时钟（魔法弹/火把脉动用）
        # 怪物图只画朝左，朝右 = 水平镜像；启动时缓存好，避免每帧翻转
        self.mon_flip = {t: [pygame.transform.flip(sh.frames[0][c], True, False)
                             for c in range(sh.cols)]
                         for t, sh in self.mon_sheets.items() if sh.ok}
        # ---- 攻击特效帧序列（48像素/帧）----
        self.slash_sheet = SpriteSheet('slash.png', 1, 4)       # 玩家蓝白月牙斩
        self.slash_orc = SpriteSheet('slash_orc.png', 1, 4)     # 兽人橙色月牙斩
        self.fx_slime = SpriteSheet('fx_slime.png', 1, 4)       # 史莱姆陷地地刺
        # ---- 技能特效帧序列 ----
        self.fx_sheets = {'aoe': SpriteSheet('fx_aoe.png', 1, 6),    # 旋风
                          'heal': SpriteSheet('fx_heal.png', 1, 6),  # 治疗法阵
                          'line': SpriteSheet('fx_line.png', 1, 6)}  # 火焰冲击
        # ---- 地图贴图与装饰 ----
        self.tile_ground = SpriteSheet('tile_ground.png', 1, 3)  # 石砖地面3变体
        self.tile_wall = SpriteSheet('tile_wall.png', 1, 2)      # 石砖墙2变体
        self.props = [SpriteSheet(n, 1, 1) for n in
                      ('prop_tree.png', 'prop_pine.png', 'prop_rock.png',
                       'prop_crate.png', 'prop_barrel.png', 'prop_flower.png')]
        self.torch = SpriteSheet('prop_torch.png', 1, 2)         # 火把2帧火焰
        self.props.append(self.torch)   # 火把放装饰表末位（画火焰帧+光晕）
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

    def draw(self, world, my_pid, dt=0.0, flip=True):
        me = world.players.get(my_pid)
        if me:
            self.cam.follow(me.x, me.y)
        self.t += dt           # 全局动画时钟推进

        # 消费逻辑层事件 -> 生成视觉对象
        self._consume_events(world.events)
        world.events.clear()

        self._draw_tiles()
        self._draw_casts(dt)
        for m in world.monsters:
            self._draw_monster(m, dt)
        self._draw_mon_fx(dt)                          # 怪物攻击特效（盖在怪物上面）
        self._draw_slash(dt)                           # 玩家斩击特效
        for pr in getattr(world, 'projectiles', []):   # 飞行中的魔法弹
            self._draw_projectile(pr)
        for pid, p in world.players.items():
            self._draw_player(p, pid == my_pid, dt)
        self._draw_darkness(world)      # 光照层：暗幕+光源渐变挖亮（在飘字/HUD之下）
        # 飘字最上层
        self.floats = [f for f in self.floats if f.update_draw(self.screen, self.big_font, self.cam, dt)]
        if me:
            self._draw_hud(me)
        if flip:
            pygame.display.flip()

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
            elif kind == 'slash':
                _, bx, by, size = ev[0], ev[1], ev[2], ev[3]
                dirx, diry = (ev[4], ev[5]) if len(ev) > 5 else (1.0, 0.0)
                self.slash = [bx, by, size, 0.2, dirx, diry]   # 存活0.2秒
            elif kind == 'cast':
                self.casts.append([ev[1], ev[2], ev[3], 0.25])   # [sid, x, y, 剩余]
            elif kind == 'matk':        # 怪物出手特效（挥空也会发这个事件）
                _, x, y, dirx, diry, mtype = ev
                life = {'slime': 0.3, 'bat': 0.18, 'orc': 0.22, 'skeleton': 0.22}.get(mtype, 0.2)
                self.mon_fx.append([x, y, dirx, diry, mtype, life, life])

    def _draw_casts(self, dt):
        """技能特效：按技能形态播放帧序列（aoe旋风/heal法阵/line火焰冲击），0.25秒"""
        alive = []
        for c in self.casts:
            c[3] -= dt
            if c[3] <= 0:
                continue
            sid, x, y, life = c[0], c[1], c[2], c[3]
            cfg = SKILLS[sid]
            sx, sy = self.cam.apply(x, y)
            sh = self.fx_sheets.get(cfg['type'])
            if sh and sh.ok:                     # 帧序列：进度越深帧号越大
                col = int((1 - life / 0.25) * sh.cols) % sh.cols
                img = sh.frame(0, col)
                self.screen.blit(img, (sx - img.get_width() / 2, sy - img.get_height() / 2))
                alive.append(c)
                continue
            # 帧图缺失时退回旧几何画法
            alpha = int(255 * life / 0.25)
            t = cfg['type']
            if t == 'aoe':
                r = int(cfg['radius'] * (1 - life / 0.25 * 0.3))   # 半径微扩
                pygame.draw.circle(self.screen, (255, 200, 90), (int(sx), int(sy)), r, 3)
            elif t == 'heal':
                pygame.draw.circle(self.screen, (120, 255, 140), (int(sx), int(sy)), 40, 3)
            else:   # melee / line：矩形
                w = cfg.get('range', 60) if t == 'line' else cfg.get('box', 60)
                h = cfg.get('box', 60) if t == 'line' else cfg.get('box', 60)
                s = pygame.Surface((int(w), int(h)), pygame.SRCALPHA)
                s.fill((255, 170, 60, alpha))
                self.screen.blit(s, (sx - w / 2, sy - h / 2))
            alive.append(c)
        self.casts = alive

    def _draw_slash(self, dt):
        """玩家挥砍特效：蓝白月牙斩帧序列（小月牙→峰值→碎裂→粒子消散）"""
        if not self.slash:
            return
        self.slash[3] -= dt
        if self.slash[3] <= 0:
            self.slash = None
            return
        bx, by, size, life = self.slash[0], self.slash[1], self.slash[2], self.slash[3]
        dirx, diry = self.slash[4], self.slash[5]
        cx, cy = self.cam.apply(bx + size / 2, by + size / 2)   # 判定盒中心=特效中心
        if self.slash_sheet.ok:
            k = life / 0.2
            col = int((1 - k) * self.slash_sheet.cols) % self.slash_sheet.cols
            img = pygame.transform.rotate(self.slash_sheet.frame(0, col),
                                          180 - math.degrees(math.atan2(diry, dirx)))
            # 月牙凸面朝局部-x，+180°把凸面对准出手方向
            self.screen.blit(img, (cx - img.get_width() / 2, cy - img.get_height() / 2))
        else:   # 帧图缺失时退回弧线画法
            self._slash_arc(cx, cy, dirx, diry, int(size * 0.9), (255, 235, 160), life / 0.2)

    def _slash_arc(self, cx, cy, dirx, diry, radius, color, k):
        """通用半月斩击弧（玩家/兽人共用）：局部+x=出手方向，
        三层圆弧线由外到内、由亮到淡 + 出手落点闪光，再整体旋转到实际朝向"""
        side = radius * 2 + 10
        s = pygame.Surface((side, side), pygame.SRCALPHA)
        rect = s.get_rect()
        for inset, a in ((0, 255), (int(radius * 0.5), 200), (int(radius), 140)):
            pygame.draw.arc(s, (*color, int(a * k)),       # *解包RGB + 拼alpha
                            rect.inflate(-inset * 2, -inset * 2), -0.95, 0.95, 3)
        # 落点闪光：画在局部+x方向上，随整图一起旋转
        pygame.draw.circle(s, (*color, int(230 * k)),
                           (side // 2 + int(radius * 0.6), side // 2), 4)
        ang = -math.degrees(math.atan2(diry, dirx))        # 局部+x对齐出手方向
        s = pygame.transform.rotate(s, ang)
        self.screen.blit(s, (cx - s.get_width() / 2, cy - s.get_height() / 2))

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
                glow = pygame.Surface((t * 2, t * 2), pygame.SRCALPHA)
                pygame.draw.circle(glow, (255, 180, 80, int(55 + 25 * math.sin(self.t * 5))),
                                   (t, t), int(t * 0.9))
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
            if base is None or not base.ok:
                base = self.hero_sheets['knight']      # 缺图兜底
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

    def _draw_player(self, p, is_me, dt=0.0):
        sx, sy = self.cam.apply(p.x, p.y)
        sheet = self._hero_sheet(p, is_me)
        if sheet.ok:
            # 1) 判断本帧是否在移动 -> 2) 推进动画时钟取帧 -> 3) 按朝向选行
            moved, _, _ = move_state(p)
            col = step_anim(p, dt, HERO_FPS, moved, sheet.cols - 2)   # 走路帧=总列数-攻击2帧
            atk = attack_frame(p, sheet.cols)   # 攻击中则覆盖为攻击帧(起手/挥出)
            if atk is not None:
                col = atk
            fx, fy = p.facing
            if fx < 0:
                row = ROW_LEFT
            elif fx > 0:
                row = ROW_RIGHT
            elif fy < 0:
                row = ROW_UP
            else:
                row = ROW_DOWN
            img = sheet.frame(row, col)
            # 精灵底部对齐碰撞盒底部（碰撞盒24px，图32px，所以中心上移4px）
            self.screen.blit(self.shadow, (sx - 13, sy + 5))   # 脚底影子
            self.screen.blit(img, (sx - img.get_width() / 2,
                                   sy - img.get_height() / 2 - 4))
        else:   # 图片缺失时退回原来的方块画法
            half = p.size / 2
            color = COL_ME if is_me else COL_OTHER
            pygame.draw.rect(self.screen, color,
                             pygame.Rect(int(sx - half), int(sy - half), p.size, p.size))
        label = self.font.render(p.name, True, (240, 240, 240))
        self.screen.blit(label, (sx - 20, sy - p.size - 8))
        self._draw_bar(sx - p.size / 2, sy - p.size - 16, p.size, p.hp / p.max_hp,
                       (60, 30, 30), (90, 210, 110))

    def _draw_monster(self, m, dt=0.0):
        sx, sy = self.cam.apply(m.x, m.y)
        sh = self.mon_sheets.get(m.type)
        if sh and sh.ok:
            moved, dx, _ = move_state(m)
            if dx < 0:          # 用水平位移更新朝向，静止时保持上次朝向
                m._face = 'left'
            elif dx > 0:
                m._face = 'right'
            col = step_anim(m, dt, MONSTER_FPS.get(m.type, 7), moved, sh.cols - 2)
            atk = attack_frame(m, sh.cols)    # 攻击中覆盖为攻击帧
            if atk is not None:
                col = atk
            if getattr(m, '_face', 'left') == 'right':
                img = self.mon_flip[m.type][col]
            else:
                img = sh.frame(0, col)
            self.screen.blit(self.shadow, (sx - 13, sy + 5))   # 脚底影子
            self.screen.blit(img, (sx - img.get_width() / 2,
                                   sy - img.get_height() / 2 - 4))
        else:   # 图片缺失时退回原来的方块画法
            half = m.size / 2
            color = MONSTER_COLORS.get(m.type, (180, 180, 180))
            pygame.draw.rect(self.screen, color,
                             pygame.Rect(int(sx - half), int(sy - half), m.size, m.size))
        label = self.font.render(m.name, True, (220, 220, 220))
        self.screen.blit(label, (sx - 20, sy - m.size - 8))
        self._draw_bar(sx - m.size / 2, sy - m.size - 16, m.size, m.hp / m.max_hp,
                       (60, 30, 30), (220, 80, 80))

    def _draw_mon_fx(self, dt):
        """怪物攻击特效：史莱姆=陷地地刺帧；兽人=橙色月牙斩帧；蝙蝠=施法扩散光环"""
        alive = []
        for fx in self.mon_fx:
            fx[5] -= dt
            if fx[5] <= 0:
                continue
            x, y, dirx, diry, mtype, life, life0 = fx
            k = life / life0                   # 剩余比例 1→0
            sx, sy = self.cam.apply(x, y)
            if mtype == 'slime':               # 周身陷地+地刺帧序列
                if self.fx_slime.ok:
                    col = int((1 - k) * self.fx_slime.cols) % self.fx_slime.cols
                    img = self.fx_slime.frame(0, col)
                    self.screen.blit(img, (sx - img.get_width() / 2,
                                           sy - img.get_height() / 2))
                else:
                    self._slime_slam(sx, sy, k)
            elif mtype == 'skeleton':     # 骷髅兵：骨白挥砍弧
                self._slash_arc(sx + dirx * 24, sy + diry * 24, dirx, diry,
                                18, (230, 230, 210), k)
            elif mtype == 'orc':               # 前方橙色月牙斩帧序列
                if self.slash_orc.ok:
                    col = int((1 - k) * self.slash_orc.cols) % self.slash_orc.cols
                    img = pygame.transform.rotate(self.slash_orc.frame(0, col),
                                                  180 - math.degrees(math.atan2(diry, dirx)))
                    self.screen.blit(img, (sx + dirx * 24 - img.get_width() / 2,
                                           sy + diry * 24 - img.get_height() / 2))
                else:
                    self._slash_arc(sx + dirx * 24, sy + diry * 24, dirx, diry,
                                    20, (255, 150, 60), k)
            else:                              # 蝙蝠：施法扩散光环（紫）
                r = int(4 + (1 - k) * 12)      # 半径随时间扩大
                s = pygame.Surface((44, 44), pygame.SRCALPHA)
                pygame.draw.circle(s, (190, 120, 255, int(220 * k)), (22, 22), r, 2)
                self.screen.blit(s, (sx + dirx * 22 - 22, sy + diry * 22 - 22))
            alive.append(fx)
        self.mon_fx = alive

    def _slime_slam(self, sx, sy, k):
        """史莱姆周身陷地：暗色下陷圆 + 内外两圈绿色冲击环 + 六向放射裂纹"""
        r = int(12 + 28 * (1 - k))             # 冲击半径随时间扩张 12→40
        side = r * 2 + 16
        s = pygame.Surface((side, side), pygame.SRCALPHA)
        c = side // 2
        pygame.draw.circle(s, (14, 22, 12, int(150 * k)), (c, c), int(r * 0.85))       # 下陷暗斑
        pygame.draw.circle(s, (140, 230, 110, int(220 * k)), (c, c), r, 2)             # 外冲击环
        pygame.draw.circle(s, (195, 255, 165, int(170 * k)), (c, c), int(r * 0.6), 2)  # 内环
        for i in range(6):                     # 六向放射裂纹
            a = math.radians(i * 60)
            x0, y0 = c + math.cos(a) * r * 0.4, c + math.sin(a) * r * 0.4
            x1, y1 = c + math.cos(a) * (r + 7), c + math.sin(a) * (r + 7)
            pygame.draw.line(s, (95, 150, 75, int(210 * k)), (x0, y0), (x1, y1), 2)
        self.screen.blit(s, (sx - c, sy - c))

    def _draw_projectile(self, pr):
        """飞行弹道：0-3帧飞行循环；射程剩不到30%时切4-5消散帧（逐步消失）；
        箭矢按飞行方向旋转，光球本身圆润不用转"""
        sx, sy = self.cam.apply(pr.x, pr.y)
        if not (-60 < sx < VIEW_W + 60 and -60 < sy < VIEW_H + 60):   # 视口裁剪
            return
        sh = self.proj_sheets.get(pr.kind, self.orb)
        if not sh.ok:
            return
        if pr.range_left < pr.max_range * 0.3:                        # 接近射程尽头：消散
            col = 4 if pr.range_left > pr.max_range * 0.15 else 5
        else:
            col = int(self.t * 12) % 4                                # 飞行循环 12帧/秒
        img = sh.frame(0, min(col, sh.cols - 1))
        if pr.kind == 'arrow' and (pr.vx or pr.vy):                   # 箭头指向飞行方向
            img = pygame.transform.rotate(img, -math.degrees(math.atan2(pr.vy, pr.vx)))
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
        self.screen.blit(self.font.render(f'{me.hp}/{me.max_hp}', True, (255, 255, 255)), (x + 210, y + 30))
        # 经验条
        from core.combat import next_exp
        need = next_exp(me.level)
        pygame.draw.rect(self.screen, (40, 40, 70), pygame.Rect(x, y + 50, 200, 10))
        exp_w = int(200 * me.exp / need)
        pygame.draw.rect(self.screen, (110, 160, 255), pygame.Rect(x, y + 50, exp_w, 10))
        self.screen.blit(self.font.render(f'EXP {me.exp}/{need}', True, (200, 200, 255)), (x + 210, y + 48))
