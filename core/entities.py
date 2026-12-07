# -*- coding: utf-8 -*-
"""实体：玩家和怪物（纯数据+行为，不依赖 pygame）
x,y 都是碰撞盒中心（像素）
"""
import random
from dataclasses import dataclass

from core.geometry import box_hits, unit


@dataclass
class PlayerAction:
    skill: str | None
    facing: tuple[float, float]
    windup: float
    recovery: float
    remaining: float
    released: bool = False


class Player:
    SIZE = 24
    SPEED = 200
    ATTACK_RANGE = 36        # 攻击判定盒中心离自己的距离
    ATTACK_BOX = 48          # 攻击判定盒边长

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
        self.hurt_t = 0
        self.atk = 0
        self.df = 0
        self.facing = (1, 0)      # 朝向，攻击方向用
        self.attack_cd = 0        # 攻击冷却剩余时间
        self.action = None
        self.life_id = 0          # 区分复活前后的目标
        # 成长系统数据
        self.skills = {}          # 技能id -> 等级（没学的技能不在里面）
        self.skill_cd = {}        # 技能id -> 冷却剩余
        self.inventory = []       # 背包 [{'id':物品id,'count':数量}, ...]
        self.equipment = {}       # 装备槽 -> 物品id {'weapon':..,'armor':..,'boots':..}


class Monster:
    SIZE = 26
    RECOVERY = 0.30

    def __init__(self, mtype, cfg, x, y):
        """cfg 是 config/monsters.json 里该类型的属性字典"""
        self.type = mtype
        self.model = cfg.get('color', mtype)
        self.name = cfg['name']
        self.x, self.y = x, y
        self.size = Monster.SIZE    # 碰撞盒边长
        self.home = (x, y)            # 出生点（重生用）
        self.max_hp = cfg['hp']
        self.hp = cfg['hp']
        self.hurt_t = 0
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
        self.facing = (-1.0, 0.0)
        self.attack_facing = self.facing
        self._target_life = 0
        self.recover = 0              # 攻击后摇剩余：出手后站定缓一拍（挥空也一样）
        self.move_dir = (0, 0)        # 巡逻方向
        self.think_timer = 0          # 巡逻"换向计时器"

    # ---- 以下都是 AI 逻辑：由 world.update 每帧调用 ----

    def update(self, dt, world):
        self.cd = max(0, self.cd - dt)
        if self.recover > 0:            # 后摇：刚出手，站定不动缓一拍
            self.recover = max(0, self.recover - dt)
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
        self.state = 'windup'
        self.windup_left = self.windup_time
        self._target = target
        self._target_life = target.life_id
        self.attack_facing = self.facing

    def attack_area(self, world):
        fx, fy = self.attack_facing
        length = self.attack_range if self.ranged else self.attack_range + 12
        width = Projectile.SIZE if self.ranged else 34
        return world.attack_area(self.x, self.y, fx, fy, length, width)

    def _do_attack(self, world):
        self.state = 'chase'
        self.cd = self.attack_cd_time
        self.recover = self.RECOVERY
        target = self._target
        self._target = None
        area = self.attack_area(world)
        world.events.append(('matk', self.type, *area))
        if self.ranged:
            world.spawn_monster_proj(self, *self.attack_facing)
        elif (target is not None and target.pid in world.players and
              target.life_id == self._target_life and box_hits(*area, target) and
              world.gmap.has_sight(self.x, self.y, target.x, target.y)):
            world.monster_hit_player(self, target)

    def _find_target(self, world):
        best, best_d = None, self.sight ** 2
        for player in world.players.values():
            distance = (player.x - self.x) ** 2 + (player.y - self.y) ** 2
            if distance <= best_d and world.gmap.has_sight(self.x, self.y, player.x, player.y):
                best, best_d = player, distance
        return best

    def _chase(self, dt, world, target):
        vx, vy = target.x - self.x, target.y - self.y
        facing = unit(vx, vy)
        if facing != (0, 0):
            self.facing = facing
        if vx * vx + vy * vy <= self.attack_range ** 2:
            if self.cd <= 0:
                self._start_windup(target)
        else:
            self.state = 'chase'
            world.move_entity(self, *facing, dt)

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
            self.facing = self.move_dir
            world.move_entity(self, *self.move_dir, dt)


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
        self.target_lives = {}
