# -*- coding: utf-8 -*-
"""实体：玩家和怪物（纯数据+行为，不依赖 pygame）
x,y 都是碰撞盒中心（像素）
"""
import random


class Player:
    SIZE = 24
    SPEED = 200
    ATTACK_RANGE = 36        # 攻击判定盒中心离自己的距离
    ATTACK_BOX = 48          # 攻击判定盒边长
    ACT_T = 0.25             # 攻击动作动画时长（秒），渲染层读取播放挥砍帧

    def __init__(self, pid, name, x, y, cls='knight'):
        self.pid = pid
        self.name = name
        self.cls = cls              # 职业：knight/mage/archer/priest（决定外观贴图）
        self.x, self.y = x, y
        self.size = Player.SIZE     # 碰撞盒边长（实例属性，方便以后按装备/职业变化）
        self.speed = Player.SPEED   # 移动速度（实例属性，方便以后被技能/装备修改）
        self.attack_range = Player.ATTACK_RANGE   # 攻击范围（recalc_stats 按职业+等级重算）
        self.attack_cd_time = 1.0   # 攻击间隔=1/攻速（recalc_stats 按职业重算）
        # 基础属性（实际数值由 growth.recalc_stats 统一重算：等级基础+装备加成）
        self.level = 1
        self.exp = 0
        self.skill_points = 0     # 技能点（升级获得）
        self.max_hp = 0           # 先置0，add_player 里 recalc 后为满血
        self.hp = 0
        self.atk = 0
        self.df = 0
        self.facing = (1, 0)      # 朝向，攻击方向用
        self.attack_cd = 0        # 攻击冷却剩余时间
        self.act_t = 0            # 攻击动作动画倒计时（>0 表示正在挥砍）
        # 成长系统数据
        self.skills = {}          # 技能id -> 等级（没学的技能不在里面）
        self.skill_cd = {}        # 技能id -> 冷却剩余
        self.inventory = []       # 背包 [{'id':物品id,'count':数量}, ...]
        self.equipment = {}       # 装备槽 -> 物品id {'weapon':..,'armor':..,'boots':..}


class Monster:
    SIZE = 26
    ACT_T = 0.25           # 攻击动作动画时长（秒），渲染层读取播放攻击帧

    def __init__(self, mtype, cfg, x, y):
        """cfg 是 config/monsters.json 里该类型的属性字典"""
        self.type = mtype
        self.name = cfg['name']
        self.x, self.y = x, y
        self.size = Monster.SIZE    # 碰撞盒边长
        self.home = (x, y)            # 出生点（重生用）
        self.max_hp = cfg['hp']
        self.hp = cfg['hp']
        self.atk = cfg['atk']
        self.df = cfg['def']
        self.speed = cfg['speed']
        self.sight = cfg['sight']             # 视野：多远会发现玩家
        self.attack_range = cfg['attack_range']   # 攻击距离
        self.attack_cd_time = cfg['attack_cd']    # 攻击间隔
        self.exp = cfg['exp']               # 击杀奖励经验
        # 攻击方式
        self.windup_time = cfg.get('windup', 0.5)   # 前摇时长：站定蓄力，结束后才结算
        self.ranged = cfg.get('ranged', False)      # True=远程魔法弹
        self.proj_speed = cfg.get('proj_speed', 200)
        # AI 状态
        self.state = 'patrol'    # 'patrol' 巡逻 / 'chase' 追击 / 'windup' 蓄力前摇
        self.windup_left = 0     # 前摇剩余时间
        self._target = None      # 蓄力时锁定的目标
        self.cd = 0                   # 当前攻击冷却剩余
        self.act_t = 0                # 攻击动作动画倒计时（>0 表示正在攻击）
        self.recover = 0              # 攻击后摇剩余：出手后站定缓一拍（挥空也一样）
        self.move_dir = (0, 0)        # 巡逻方向
        self.think_timer = 0          # 巡逻"换向计时器"

    # ---- 以下都是 AI 逻辑：由 world.update 每帧调用 ----

    def update(self, dt, world):
        self.cd = max(0, self.cd - dt)
        self.act_t = max(0, self.act_t - dt)
        if self.recover > 0:            # 后摇：刚出手，站定不动缓一拍
            self.recover -= dt
            return
        if self.state == 'windup':
            # 前摇：站定蓄力不移动，给玩家反应时间
            self.windup_left -= dt
            if self.windup_left <= 0:
                self._do_attack(world)
            return
        target = self._find_target(world)
        if target is not None:
            self._chase(dt, world, target)
        else:
            self.state = 'patrol'
            self._patrol(dt, world)

    def _start_windup(self, target):
        """进入蓄力：锁敌站定，前摇结束才真正出手"""
        self.state = 'windup'
        self.windup_left = self.windup_time
        self._target = target

    def _do_attack(self, world):
        """前摇结束的结算：先无条件下攻击特效事件（挥空也出特效），再判命中/发射。
        近战=仍在射程才命中；远程=朝目标当前位置发射魔法弹。"""
        self.state = 'chase'
        self.cd = self.attack_cd_time
        self.act_t = Monster.ACT_T
        self.recover = 0.3               # 后摇：动作+特效播放期间站定
        t = self._target
        self._target = None
        if t is None or t.pid not in world.players:   # 目标已离场（断线）
            return
        vx, vy = t.x - self.x, t.y - self.y
        dist = (vx * vx + vy * vy) ** 0.5
        d = dist if dist > 0 else 1.0
        dirx, diry = vx / d, vy / d      # 出手方向（攻击特效朝这边放）
        world.events.append(('matk', self.x, self.y, dirx, diry, self.type))
        if self.ranged:
            if dist <= self.sight + 120:              # 目标太远（如刚复活传送走）就不浪费弹药
                world.spawn_monster_proj(self, t.x, t.y)
        else:
            if dist <= self.attack_range + 12:        # 前摇期间拉开距离即可躲开（+12容差）
                world.monster_hit_player(self, t)

    def _find_target(self, world):
        """返回视野内最近的玩家（没玩家或都太远返回 None）"""
        best, best_d = None, self.sight
        for p in world.players.values():
            d = abs(p.x - self.x) + abs(p.y - self.y)   # 曼哈顿距离，够用且快
            if d <= best_d:
                best, best_d = p, d
        return best

    def _chase(self, dt, world, target):
        """追击：朝玩家移动；贴到攻击距离且冷却好了就进入蓄力前摇"""
        vx, vy = target.x - self.x, target.y - self.y
        dist = (vx * vx + vy * vy) ** 0.5               # 欧氏距离（勾股定理）
        if dist <= self.attack_range:
            if self.cd <= 0:
                self._start_windup(target)              # 不再瞬发：先蓄力
        elif dist > 0:
            self.state = 'chase'
            world.move_entity(self, vx / dist, vy / dist, dt)   # 归一化成单位方向

    def _patrol(self, dt, world):
        """巡逻：随机走走停停"""
        self.think_timer -= dt
        if self.think_timer <= 0:
            # 随机选：60%换个方向走，40%停下发呆
            if random.random() < 0.6:
                self.move_dir = random.choice([(-1, 0), (1, 0), (0, -1), (0, 1)])
            else:
                self.move_dir = (0, 0)
            self.think_timer = random.uniform(1.0, 3.0)   # uniform: 区间内随机浮点数
        if self.move_dir != (0, 0):
            world.move_entity(self, self.move_dir[0], self.move_dir[1], dt)


class Projectile:
    """飞行弹道：直线飞行，撞墙/命中/飞满射程/超时消失。纯数据，不依赖 pygame。
    发射瞬间锁定方向，之后直线飞——横向走位即可躲开。
    faction 决定打谁：'monster' 弹打玩家，'player' 弹打怪物。
    """
    SIZE = 12        # 碰撞盒边长（判定用）
    LIFE = 3.0       # 最长存活秒数（超时自毁，防止飞出地图还残留）

    def __init__(self, x, y, tx, ty, speed, dmg, kind, faction, max_range, owner=None):
        """(x,y)=出发点；(tx,ty)=瞄准点（只取方向）；kind=外观；max_range=射程"""
        dx, dy = tx - x, ty - y
        d = (dx * dx + dy * dy) ** 0.5
        if d == 0:
            d = 1.0                                # 防除零：贴脸时随便给个方向
        self.x, self.y = x, y
        self.vx = dx / d * speed                   # 单位方向 × 弹速 = 速度向量
        self.vy = dy / d * speed
        self.dmg = dmg
        self.kind = kind                           # 'monster'/'archer'/'mage'/'priest'
        self.faction = faction                     # 阵营：决定命中判定打哪边
        self.max_range = max_range
        self.range_left = max_range                # 剩余射程：飞够就逐步消散
        self.owner = owner                          # 玩家弹需要主人领经验/掉落
        self.life = Projectile.LIFE
