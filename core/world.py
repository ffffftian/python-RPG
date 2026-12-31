# -*- coding: utf-8 -*-
"""世界逻辑：玩家表 + 怪物表 + 移动碰撞 + 战斗结算 + 死亡重生 + 事件
纯逻辑，不依赖 pygame。单人模式本地调用；多人模式由服务器每 tick 调用 update。
events 列表：战斗结算产生的可视化事件（飘字等），渲染层每帧取走 —— 以后多人模式直接把它广播即可。
"""
import random
from math import hypot

from core.mapdata import GameMap, default_map
from core.entities import Player, PlayerAction, Monster, Projectile
from core.geometry import box_hits, circle_hits, segment_box, unit
from core import combat
from core import growth
from core import db
from core.growth import SKILLS, ITEMS

SPAWN_X, SPAWN_Y = 200, 200      # 玩家出生点（像素，中心）
STEP = 1 / 60
MAX_STEPS = 5
STARTER_SKILLS = {'knight': 'slash', 'mage': 'fireball', 'archer': 'power_shot', 'priest': 'heal'}
RESPAWN_DELAY = 8.0              # 怪物死后重生间隔（秒）


class World:
    def __init__(self, gmap=None, monsters_cfg=None):
        self.gmap = gmap if gmap is not None else GameMap.load(default_map())
        self.players = {}     # id -> Player
        self.monsters = []    # [Monster]
        self.projectiles = [] # [Projectile] 飞行中的魔法弹
        self.next_id = 1
        self.events = []              # 本帧产生的事件，渲染层取走
        self.elapsed = 0.0
        self.respawn_queue = []       # [(重生的游戏时刻, type, x, y)]
        # 怪物属性配置（数据库 monsters 表）
        if monsters_cfg is None:
            monsters_cfg = db.load_monsters()
        self.monsters_cfg = monsters_cfg
        self._spawn_all()

    # ---------- 生成 ----------

    def _spawn_all(self):
        """按地图数据里的出生点生成全部怪物"""
        for s in getattr(self.gmap, 'spawns', []):
            cfg = self.monsters_cfg.get(s['type'])
            if cfg:
                self.monsters.append(Monster(s['type'], cfg, s['x'], s['y']))

    def _spawn_one(self, mtype, x, y):
        self.monsters.append(Monster(mtype, self.monsters_cfg[mtype], x, y))

    # ---------- 玩家 ----------

    def available_spawn(self):
        # 从出生点往外找，既避开墙，也避开已走到出生区的玩家。
        for radius in range(4):
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    if max(abs(dx), abs(dy)) != radius:
                        continue
                    x = SPAWN_X + dx * self.gmap.tile
                    y = SPAWN_Y + dy * self.gmap.tile
                    if self._free(x, y, Player.SIZE) and all(
                            max(abs(p.x - x), abs(p.y - y)) >= (p.size + Player.SIZE) / 2
                            for p in self.players.values()):
                        return x, y
        return None

    def add_player(self, name, cls='knight', *, spawn=(SPAWN_X, SPAWN_Y)):
        pid = self.next_id
        self.next_id += 1
        p = Player(pid, name, *spawn, cls)
        growth.recalc_stats(p)          # 初始化属性（等级基础值，满血）
        starter = STARTER_SKILLS.get(cls)
        if starter:
            p.skills[starter] = 1
        self.players[pid] = p
        return pid

    def remove_player(self, pid):
        self.players.pop(pid, None)

    # ---------- 通用移动（玩家怪物共用，分轴 + 二分贴墙） ----------

    def move_entity(self, e, dx, dy, dt):
        """Normalize once here for both raw input and AI direction vectors."""
        if not (dx or dy):
            return
        dx, dy = unit(dx, dy)
        step = e.speed * dt
        # x 轴
        nx = e.x + dx * step
        if self._free(nx, e.y, e.size):
            e.x = nx
        else:
            lo, hi = e.x, nx
            for _ in range(8):
                mid = (lo + hi) / 2
                if self._free(mid, e.y, e.size):
                    lo = mid
                else:
                    hi = mid
            e.x = lo
        # y 轴
        ny = e.y + dy * step
        if self._free(e.x, ny, e.size):
            e.y = ny
        else:
            lo, hi = e.y, ny
            for _ in range(8):
                mid = (lo + hi) / 2
                if self._free(e.x, mid, e.size):
                    lo = mid
                else:
                    hi = mid
            e.y = lo

    def _free(self, x, y, size):
        """中心(x,y)边长size的方形是否无碰撞"""
        half = size / 2
        return not self.gmap.rect_hits_wall(x - half, y - half, size, size)

    def try_move(self, pid, dx, dy, dt):
        """玩家移动入口：移动 + 记录朝向（攻击用）"""
        p = self.players.get(pid)
        if not p:
            return
        self.move_entity(p, dx, dy, dt)
        if dx or dy:
            p.facing = unit(dx, dy)

    # ---------- 战斗 ----------

    def attack_area(self, x, y, fx, fy, length, width):
        """Clip attacks at the first wall along the attack axis."""
        wall = self.gmap.wall_fraction(x, y, fx * length, fy * length)
        return x, y, fx, fy, length if wall is None else length * wall, width

    def player_attack(self, pid):
        p = self.players.get(pid)
        if not p or p.action or p.attack_cd > 0:
            return False
        windup, recovery = (0.12, 0.18) if p.cls == 'knight' else (0.14, 0.14)
        p.action = PlayerAction(None, p.facing, windup, recovery, windup)
        p.attack_cd = p.attack_cd_time
        return True

    def _release_attack(self, p, action):
        fx, fy = action.facing
        if p.cls == 'knight':
            length = p.attack_range + p.ATTACK_BOX / 2
            area = self.attack_area(p.x, p.y, fx, fy, length, p.ATTACK_BOX)
            self.events.append(('swing', *area))
            self._damage_targets(p, p.atk, lambda target: box_hits(*area, target))
        else:
            cfg = growth.CLASS_CFG[p.cls]
            self._launch_player_proj(p, fx, fy, cfg['pspeed'], int(p.atk * cfg['mult']), p.attack_range)

    def _launch_player_proj(self, p, fx, fy, speed, damage, reach, charged=False):
        x, y = p.x + fx * 14, p.y + fy * 14
        self.events.append(('launch', x, y, 'power_shot' if charged else p.cls))
        self.projectiles.append(Projectile(x, y, x + fx, y + fy, speed, damage, p.cls,
                                           'player', reach, owner=p))

    def _damage_targets(self, p, atk, contains):
        for m in self.monsters[:]:
            if contains(m) and self.gmap.has_sight(p.x, p.y, m.x, m.y):
                self._hit_monster(p, m, atk)

    def _hit_monster(self, owner, target, atk):
        dmg = combat.damage(atk, target.df)
        target.hp -= dmg
        target.hurt_t = 0.12
        self.events.append(('hit', target.x, target.y, f'-{dmg}'))
        if target.hp <= 0:
            self._kill_monster(owner, target)

    def _kill_monster(self, killer, m):
        self.monsters.remove(m)
        killer.exp += m.exp
        self.events.append(('kill', m.x, m.y, f'{m.name} 被击败 +{m.exp}exp'))
        self._roll_drop(killer, m)
        ups = combat.try_level_up(killer)
        if ups:
            self.events.append(('levelup', killer.x, killer.y,
                                f'升级! Lv{killer.level} 技能点+{ups}'))
        # 排队重生
        self.respawn_queue.append((self.elapsed + RESPAWN_DELAY, m.type, m.home[0], m.home[1]))

    def _roll_drop(self, killer, m):
        """按掉落表逐项掷骰子，掉的东西直接进击杀者背包"""
        for item_id, rate in self.monsters_cfg.get(m.type, {}).get('drop', []):
            if random.random() < rate:
                growth.add_item(killer, item_id)
                self.events.append(('drop', killer.x, killer.y,
                                    f'获得 {ITEMS[item_id]["name"]}'))

    # ---------- 技能 ----------

    def cast_skill(self, pid, sid):
        p = self.players.get(pid)
        if not p or sid not in SKILLS:
            return False
        cooldown = p.skill_cd.get(sid, 0)
        cfg = SKILLS[sid]
        if sid not in p.skills:
            reason = '尚未学习'
        elif cooldown > 0:
            reason = f'冷却 {cooldown:.1f}s'
        elif p.action:
            reason = '动作尚未结束'
        elif cfg['type'] == 'heal' and p.hp >= p.max_hp:
            reason = '生命已满'
        else:
            windup, recovery = cfg['windup'], cfg['recovery']
            p.action = PlayerAction(sid, p.facing, windup, recovery, windup)
            p.skill_cd[sid] = cfg['cd']
            return True
        self.events.append(('notice', p.x, p.y, reason))
        return False

    def _release_skill(self, p, action):
        sid = action.skill
        cfg = SKILLS[sid]
        level = p.skills[sid]
        kind = cfg['type']
        if kind == 'heal':
            requested = int(p.max_hp * growth.skill_heal_ratio(sid, level))
            healed = min(p.max_hp - p.hp, requested)
            p.hp += healed
            self.events.append(('cast', sid, p.x, p.y, *action.facing, 0, 0))
            self.events.append(('heal', p.x, p.y, f'+{healed:g}'))
            return
        atk = int(p.atk * growth.skill_mult(sid, level))
        if kind == 'projectile':
            self._launch_player_proj(p, *action.facing, cfg['speed'], atk, cfg['range'], charged=True)
        elif kind == 'aoe':
            radius = cfg['radius']
            self.events.append(('cast', sid, p.x, p.y, *action.facing, radius, 0))
            self._damage_targets(p, atk, lambda target: circle_hits(p.x, p.y, radius, target))
        else:
            area = self.attack_area(p.x, p.y, *action.facing, cfg['range'], cfg['box'])
            self.events.append(('cast', sid, *area))
            self._damage_targets(p, atk, lambda target: box_hits(*area, target))

    def _update_action(self, p, dt):
        action = p.action
        if not action:
            return
        action.remaining -= dt
        if action.remaining > 1e-9:
            return
        if action.released:
            p.action = None
            return
        action.released = True
        action.remaining += action.recovery
        if action.skill is None:
            self._release_attack(p, action)
        else:
            self._release_skill(p, action)

    # ---------- 物品/技能入口（薄封装：阶段5服务器直接转发到这里） ----------

    def learn_skill(self, pid, sid):
        p = self.players.get(pid)
        if p and growth.learn_skill(p, sid):
            self.events.append(('learn', p.x, p.y,
                                f'学会 {SKILLS[sid]["name"]} Lv{p.skills[sid]}'))
            return True
        return False

    def use_item(self, pid, item_id):
        p = self.players.get(pid)
        healed = growth.use_item(p, item_id) if p else None
        if healed is not None:
            self.events.append(('heal', p.x, p.y, f'+{healed}'))
        return healed

    def equip_item(self, pid, item_id):
        p = self.players.get(pid)
        return growth.equip(p, item_id) if p else False

    def unequip_item(self, pid, slot):
        p = self.players.get(pid)
        return growth.unequip(p, slot) if p else False

    def monster_hit_player(self, m, p):
        """怪物攻击玩家"""
        dmg = combat.damage(m.atk, p.df)
        p.hp -= dmg
        p.hurt_t = 0.12
        self.events.append(('hit', p.x, p.y, f'-{dmg}', True))   # True=打在自己身上（红色）
        if p.hp <= 0:
            self._kill_player(p)

    # ---------- 魔法弹 ----------

    def spawn_monster_proj(self, m, fx, fy):
        pr = Projectile(m.x, m.y, m.x + fx, m.y + fy, m.proj_speed,
                        m.atk, 'monster', 'monster', m.attack_range, owner=m)
        pr.target_lives = {pid: p.life_id for pid, p in self.players.items()}
        self.projectiles.append(pr)

    def _update_projectiles(self, dt):
        alive = []
        for pr in self.projectiles:
            speed = hypot(pr.vx, pr.vy)
            travel_time = min(dt, pr.life, pr.range_left / speed) if speed else 0
            dx, dy = pr.vx * travel_time, pr.vy * travel_time
            half = pr.SIZE / 2
            wall = self.gmap.wall_fraction(pr.x, pr.y, dx, dy, half)
            earliest, hit = wall, None
            targets = self.monsters if pr.faction == 'player' else self.players.values()
            for target in targets:
                if pr.faction == 'monster' and pr.target_lives.get(target.pid, target.life_id) != target.life_id:
                    continue
                extent = half + target.size / 2
                fraction = segment_box(pr.x, pr.y, dx, dy, target.x - extent,
                                       target.y - extent, target.x + extent, target.y + extent)
                if fraction is not None and (earliest is None or fraction < earliest):
                    earliest, hit = fraction, target
            if earliest is not None:
                x, y = pr.x + dx * earliest, pr.y + dy * earliest
                self.events.append(('impact', x, y, pr.kind, hit is not None))
                if hit is not None:
                    if pr.faction == 'player':
                        self._hit_monster(pr.owner, hit, pr.dmg)
                    else:
                        self.monster_hit_player(pr.owner, hit)
                continue
            pr.x += dx
            pr.y += dy
            pr.life -= travel_time
            pr.range_left -= speed * travel_time
            if speed and pr.life > 1e-9 and pr.range_left > 1e-9:
                alive.append(pr)
            else:
                self.events.append(('fade', pr.x, pr.y, pr.kind))
        self.projectiles = alive

    def _kill_player(self, p):
        p.hp = p.max_hp
        p.action = None
        p.hurt_t = 0
        p.life_id += 1
        p.x, p.y = SPAWN_X, SPAWN_Y
        self.events.append(('respawn', p.x, p.y, f'{p.name} 阵亡，已复活'))

    # ---------- 主更新（每帧调用） ----------

    def update(self, dt):
        self.elapsed += dt
        for p in self.players.values():
            p.attack_cd = max(0, p.attack_cd - dt)
            p.hurt_t = max(0, p.hurt_t - dt)
            for sid in p.skill_cd:                     # 技能冷却递减
                p.skill_cd[sid] = max(0, p.skill_cd[sid] - dt)
            self._update_action(p, dt)
        for m in self.monsters:
            m.hurt_t = max(0, m.hurt_t - dt)
            m.update(dt, self)
        self._update_projectiles(dt)
        # 到点的怪物重生
        now = self.elapsed
        due = [q for q in self.respawn_queue if q[0] <= now]
        if due:
            for (_, t, x, y) in due:
                self._spawn_one(t, x, y)
            self.respawn_queue = [q for q in self.respawn_queue if q[0] > now]
