# -*- coding: utf-8 -*-
"""战斗公式：伤害计算、经验表、升级奖励（纯函数，好测试）"""


def damage(atk, df):
    """伤害公式：攻击力 - 防御力，取整防小数成长出小数伤害，至少造成1点"""
    return max(int(atk - df), 1)


def next_exp(level):
    """升到下一级所需经验：等级越高要得越多（线性成长曲线）"""
    return 40 + 20 * (level - 1)


def try_level_up(p):
    """经验够就连升（可能一次打很多经验），返回升了几级"""
    from core import growth   # 函数内导入，避免模块加载顺序问题
    ups = 0
    while p.exp >= next_exp(p.level):
        p.exp -= next_exp(p.level)
        p.level += 1
        p.skill_points += 1                    # 每级奖励1技能点
        growth.recalc_stats(p)                 # 属性按"等级基础+装备加成"重算
        p.hp = p.max_hp                        # 升级回满血
        ups += 1
    return ups
