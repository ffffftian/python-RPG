# -*- coding: utf-8 -*-
"""世界逻辑：玩家表 + 怪物表 + 移动碰撞 + 战斗结算 + 死亡重生 + 事件
纯逻辑，不依赖 pygame。单人模式本地调用；多人模式由服务器每 tick 调用 update。
events 列表：战斗结算产生的可视化事件（飘字等），渲染层每帧取走 —— 以后多人模式直接把它广播即可。
"""
import time
import random

from core.mapdata import GameMap, default_map
from core.entities import Player, Monster, Projectile
from core import combat
from core import growth
from core import db
from core.growth import SKILLS, ITEMS

SPAWN_X, SPAWN_Y = 200, 200      # 玩家出生点（像素，中心）
RESPAWN_DELAY = 8.0              # 怪物死后重生间隔（秒）


class World:
    def __init__(self, gmap=None, monsters_cfg=None):
        self.gmap = gmap if gmap is not None else GameMap.load(default_map())
        self.players = {}     # id -> Player
        self.monsters = []    # [Monster]
        self.projectiles = [] # [Projectile] 飞行中的魔法弹
        self.next_id = 1
        self.events = []              # 本帧产生的事件，渲染层取走
        self.respawn_queue = []       # [(重生时间戳, type, x, y)]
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

    def add_player(self, name, cls='knight'):
        pid = self.next_id
        self.next_id += 1
        p = Player(pid, name, SPAWN_X, SPAWN_Y, cls)
        growth.recalc_stats(p)          # 初始化属性（等级基础值，满血）
        self.players[pid] = p
        return pid

    def remove_player(self, pid):
        self.players.pop(pid, None)

    # ---------- 通用移动（玩家怪物共用，分轴 + 二分贴墙） ----------

    def move_entity(self, e, dx, dy, dt):
        """按单位方向移动实体 e（需有 x,y,size,speed 属性）。
        斜向时归一化：除以√2，保证斜走和直走一样快。
        """
        if dx == 0 and dy == 0:
            return
        if dx != 0 and dy != 0:
            inv = 0.7071067811865476      # 1/√2
            dx, dy = dx * inv, dy * inv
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
            p.facing = (dx, dy)

    # ---------- 战斗 ----------

    def player_attack(self, pid):
        """玩家普攻：剑士=近战判定盒；弓手/法师/牧师=发射飞行弹道（有射程）"""
        p = self.players.get(pid)
        if not p or p.attack_cd > 0:
            return
        p.attack_cd = p.attack_cd_time   # 冷却=本职业攻击间隔
        p.act_t = p.ACT_T       # 触发攻击动作动画（渲染层读）
        fx, fy = p.facing
        if p.cls == 'knight':   # 近战：判定盒中心 = 玩家中心 + 朝向 * 射程
            bx = p.x + fx * p.attack_range
            by = p.y + fy * p.attack_range
            half = p.ATTACK_BOX / 2
            # 挥击特效：盒左上角/边长/朝向（渲染层按朝向画半月弧）
            self.events.append(('slash', bx - half, by - half, p.ATTACK_BOX, fx, fy))
            for m in self.monsters[:]:          # [:] 拷贝一份再遍历，删除安全
                mhalf = m.size / 2
                # AABB 重叠判断：两矩形在 x、y 上投影都有交集
                if abs(m.x - bx) < half + mhalf and abs(m.y - by) < half + mhalf:
                    dmg = combat.damage(p.atk, m.df)
                    m.hp -= dmg
                    self.events.append(('hit', m.x, m.y, f'-{dmg}'))
                    if m.hp <= 0:
                        self._kill_monster(p, m)
        else:                   # 远程：沿朝向发射职业弹道
            cfg = growth.CLASS_CFG[p.cls]
            self.projectiles.append(Projectile(
                p.x + fx * 14, p.y + fy * 14,             # 从身前出手
                p.x + fx * 100, p.y + fy * 100,           # 瞄准点只定方向
                cfg['pspeed'], int(p.atk * cfg['mult']),
                p.cls, 'player', p.attack_range, owner=p))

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
        self.respawn_queue.append((time.time() + RESPAWN_DELAY, m.type, m.home[0], m.home[1]))

    def _roll_drop(self, killer, m):
        """按掉落表逐项掷骰子，掉的东西直接进击杀者背包"""
        for item_id, rate in self.monsters_cfg.get(m.type, {}).get('drop', []):
            if random.random() < rate:
                growth.add_item(killer, item_id)
                self.events.append(('drop', killer.x, killer.y,
                                    f'获得 {ITEMS[item_id]["name"]}'))

    # ---------- 技能 ----------

    def cast_skill(self, pid, sid):
        """释放技能：检查已学+冷却，按技能形态结算伤害或治疗"""
        p = self.players.get(pid)
        if not p or sid not in p.skills or p.skill_cd.get(sid, 0) > 0:
            return False
        cfg = SKILLS[sid]
        lv = p.skills[sid]
        p.skill_cd[sid] = cfg['cd']
        t = cfg['type']
        if t == 'heal':
            healed = int(p.max_hp * growth.skill_heal_ratio(sid, lv))
            p.hp = min(p.max_hp, p.hp + healed)
            self.events.append(('heal', p.x, p.y, f'+{healed}'))
            return True
        mult = growth.skill_mult(sid, lv)
        hits = self._skill_targets(p, cfg, t)
        atk = int(p.atk * mult)
        for m in hits:
            dmg = combat.damage(atk, m.df)
            m.hp -= dmg
            self.events.append(('hit', m.x, m.y, f'-{dmg}'))
            if m.hp <= 0:
                self._kill_monster(p, m)
        if hits:
            self.events.append(('cast', sid, p.x, p.y))
        return True

    def _skill_targets(self, p, cfg, t):
        """按技能形态挑选命中的怪物（不结算，只挑选）"""
        out = []
        if t == 'melee':          # 面前矩形（同普攻但更大）
            fx, fy = p.facing
            bx, by = p.x + fx * cfg['range'], p.y + fy * cfg['range']
            half = cfg['box'] / 2
            for m in self.monsters[:]:
                if abs(m.x - bx) < half + m.size / 2 and abs(m.y - by) < half + m.size / 2:
                    out.append(m)
        elif t == 'aoe':          # 以自己为圆心
            r2 = cfg['radius'] ** 2
            for m in self.monsters[:]:
                dx, dy = m.x - p.x, m.y - p.y
                if dx * dx + dy * dy <= r2:
                    out.append(m)
        elif t == 'line':         # 长条：沿朝向的更远更大的矩形
            fx, fy = p.facing
            bx, by = p.x + fx * cfg['range'] / 2, p.y + fy * cfg['range'] / 2
            half_w = cfg['box'] / 2
            half_l = cfg['range'] / 2
            # 朝向水平时盒子横长，竖直时盒子竖长
            for m in self.monsters[:]:
                if abs(fx) >= abs(fy):
                    if abs(m.x - bx) < half_l + m.size / 2 and abs(m.y - by) < half_w + m.size / 2:
                        out.append(m)
                else:
                    if abs(m.x - bx) < half_w + m.size / 2 and abs(m.y - by) < half_l + m.size / 2:
                        out.append(m)
        return out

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
        self.events.append(('hit', p.x, p.y, f'-{dmg}', True))   # True=打在自己身上（红色）
        if p.hp <= 0:
            self._kill_player(p)

    # ---------- 魔法弹 ----------

    def spawn_monster_proj(self, m, tx, ty):
        """怪物 m 朝 (tx,ty) 发射一发魔法弹"""
        self.projectiles.append(Projectile(
            m.x, m.y, tx, ty, m.proj_speed, m.atk, 'monster', 'monster',
            m.sight + 150, owner=m))

    def _update_projectiles(self, dt):
        """弹道推进：直线飞、撞墙/射程尽头消失、按阵营命中结算、超时自毁"""
        alive = []
        for pr in self.projectiles:
            pr.life -= dt
            pr.range_left -= (pr.vx * pr.vx + pr.vy * pr.vy) ** 0.5 * dt   # 扣剩余射程
            nx, ny = pr.x + pr.vx * dt, pr.y + pr.vy * dt    # 匀速直线运动
            half = pr.SIZE / 2
            if pr.life <= 0 or pr.range_left <= 0 or \
                    self.gmap.rect_hits_wall(nx - half, ny - half, pr.SIZE, pr.SIZE):
                continue                                     # 超时 / 射程尽 / 撞墙：消失
            pr.x, pr.y = nx, ny
            if pr.faction == 'player':                       # 玩家弹：打怪物
                hit = None
                for m in self.monsters:
                    if (abs(m.x - pr.x) < (m.size + pr.SIZE) / 2 and
                            abs(m.y - pr.y) < (m.size + pr.SIZE) / 2):
                        hit = m
                        break
                if hit is not None:
                    dmg = combat.damage(pr.dmg, hit.df)
                    hit.hp -= dmg
                    self.events.append(('hit', hit.x, hit.y, f'-{dmg}'))
                    if hit.hp <= 0:
                        self._kill_monster(pr.owner, hit)    # 主人领经验/掉落
                else:
                    alive.append(pr)
            else:                                            # 怪物弹：打玩家
                hit = None
                for p in self.players.values():
                    if (abs(p.x - pr.x) < (p.size + pr.SIZE) / 2 and
                            abs(p.y - pr.y) < (p.size + pr.SIZE) / 2):
                        hit = p
                        break
                if hit is not None:
                    self.monster_hit_player(pr.owner, hit)   # 复用结算：扣血+飘字+死亡
                else:
                    alive.append(pr)
        self.projectiles = alive

    def _kill_player(self, p):
        p.hp = p.max_hp
        p.x, p.y = SPAWN_X, SPAWN_Y
        self.events.append(('respawn', p.x, p.y, f'{p.name} 阵亡，已复活'))

    # ---------- 主更新（每帧调用） ----------

    def update(self, dt):
        for p in self.players.values():
            p.attack_cd = max(0, p.attack_cd - dt)
            p.act_t = max(0, p.act_t - dt)             # 攻击动作动画倒计时
            for sid in p.skill_cd:                     # 技能冷却递减
                p.skill_cd[sid] = max(0, p.skill_cd[sid] - dt)
        for m in self.monsters:
            m.update(dt, self)
        self._update_projectiles(dt)
        # 到点的怪物重生
        now = time.time()
        due = [q for q in self.respawn_queue if q[0] <= now]
        if due:
            for (_, t, x, y) in due:
                self._spawn_one(t, x, y)
            self.respawn_queue = [q for q in self.respawn_queue if q[0] > now]
