# -*- coding: utf-8 -*-
"""成长系统：技能学习与释放、物品与装备、属性重算（纯逻辑，不依赖 pygame）
配置来源：config/skills.json 和 config/items.json
"""
import json
import os

CFG_DIR = os.path.join(os.path.dirname(__file__), '..', 'config')


def _load(name):
    with open(os.path.join(CFG_DIR, name), 'r', encoding='utf-8') as f:
        return json.load(f)


SKILLS = _load('skills.json')     # 技能id -> 配置
ITEMS = _load('items.json')       # 物品id -> 配置
MAX_SKILL_LEVEL = 3               # 技能最高3级
LEARN_COST = 1                    # 学习/升级一次花1技能点

# 技能等级带来的数值成长：每升1级，倍率+0.3、治疗比例+0.05
MULT_PER_LV = 0.3
HEAL_PER_LV = 0.05

# 职业属性（数据库 classes 表加载，含 base_hp/hp_per_lv/... 及 range/pspeed/mult）
from core import db
CLASSES = db.load_classes()
CLASS_CFG = CLASSES    # 兼容旧引用：world.py 取 range/pspeed/mult


def skill_mult(sid, lv):
    """技能伤害倍率（含等级加成）"""
    return SKILLS[sid]['mult'] + MULT_PER_LV * (lv - 1)


def skill_heal_ratio(sid, lv):
    """治疗比例（含等级加成）"""
    return SKILLS[sid]['ratio'] + HEAL_PER_LV * (lv - 1)


def recalc_stats(p):
    """按 等级基础值 + 职业配置 + 装备加成 重算玩家属性：
    基础值和每级成长全部来自数据库 classes 表（各职业可独立配置），
    生命值处理：上限涨多少当前生命涨多少（不白赚也不亏）。
    """
    lv = p.level
    ccfg = CLASSES.get(getattr(p, 'cls', 'knight'), CLASSES['knight'])
    base = {'max_hp': ccfg['base_hp'] + ccfg['hp_per_lv'] * (lv - 1),
            'atk': ccfg['base_atk'] + ccfg['atk_per_lv'] * (lv - 1),
            'df': ccfg['base_df'] + ccfg['df_per_lv'] * (lv - 1),
            'speed': ccfg['speed'],
            'attack_range': ccfg['range'] + ccfg['range_per_lv'] * (lv - 1)}
    # 叠加装备加成
    for item_id in p.equipment.values():
        for k, v in ITEMS[item_id]['bonus'].items():
            base[k] = base.get(k, 0) + v
    old_max = p.max_hp
    p.max_hp = base['max_hp']
    p.atk = base['atk']
    p.df = base['df']
    p.speed = base['speed']
    p.attack_range = base['attack_range']
    p.attack_cd_time = 1 / ccfg['atk_speed']   # 攻速 -> 攻击间隔
    if old_max:
        p.hp = max(1, min(p.hp + (p.max_hp - old_max), p.max_hp))
    else:
        p.hp = p.max_hp


# ---------- 背包 ----------

def add_item(p, item_id, count=1):
    """入包：已有同类物品就叠加数量，否则新增一条"""
    for slot in p.inventory:
        if slot['id'] == item_id:
            slot['count'] += count
            return
    p.inventory.append({'id': item_id, 'count': count})


def remove_item(p, item_id, count=1):
    """出包：数量不够返回 False"""
    for slot in p.inventory:
        if slot['id'] == item_id:
            if slot['count'] < count:
                return False
            slot['count'] -= count
            if slot['count'] == 0:
                p.inventory.remove(slot)
            return True
    return False


def use_item(p, item_id):
    """使用消耗品（红药）"""
    cfg = ITEMS[item_id]
    if cfg['type'] != 'consumable' or not remove_item(p, item_id):
        return None
    healed = min(cfg['heal'], p.max_hp - p.hp)   # 不超过上限
    p.hp += healed
    return healed


def equip(p, item_id):
    """穿戴装备：从背包取出放入装备槽，原槽装备回背包"""
    cfg = ITEMS[item_id]
    if cfg['type'] != 'equip' or not remove_item(p, item_id):
        return False
    slot = cfg['slot']
    old = p.equipment.get(slot)          # 原来这槽穿的
    p.equipment[slot] = item_id
    if old:
        add_item(p, old)                 # 旧装备退回背包
    recalc_stats(p)
    return True


def unequip(p, slot):
    """脱下装备放回背包"""
    item_id = p.equipment.pop(slot, None)
    if item_id:
        add_item(p, item_id)
        recalc_stats(p)
        return True
    return False


# ---------- 技能 ----------


def skills_for_class(cls):
    ranged_slot = 'power_shot' if cls == 'archer' else 'fireball'
    return 'slash', 'whirl', ranged_slot, 'heal'

def learn_skill(p, sid):
    """学习或升级技能（花技能点），返回是否成功"""
    if sid not in skills_for_class(p.cls):
        return False
    lv = p.skills.get(sid, 0)
    if lv >= MAX_SKILL_LEVEL or p.skill_points < LEARN_COST:
        return False
    p.skill_points -= LEARN_COST
    p.skills[sid] = lv + 1
    return True


def skill_at_key(p, key):
    """按键数字找已学技能id（没学返回 None）"""
    for sid, lv in p.skills.items():
        if SKILLS[sid]['key'] == key:
            return sid
    return None
