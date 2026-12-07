# -*- coding: utf-8 -*-
"""SQLite 数据库：职业属性表 classes + 怪物属性表 monsters
首次运行自动建库导入种子数据；数值来源《各职业和怪物的属性》文档。
"""
import hashlib
import json
import os
import secrets
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'game.db')

# 职业种子：id, 名称, 基础血, 血成长, 基础攻, 攻成长, 基础防, 防成长, 移速,
#            射程, 射程成长, 弹速, 伤害倍率, 攻速
CLASS_SEED = [
    ('knight', '剑士', 160, 15, 18, 2, 12, 1.5, 150, 36, 6, 0, 1.0, 1.0),
    ('mage', '法师', 100, 8, 25, 3, 5, 0.5, 145, 220, 6, 320, 1.1, 0.85),
    ('archer', '弓箭手', 115, 10, 16, 2, 7, 0.8, 185, 260, 6, 420, 1.0, 1.5),
    ('priest', '牧师', 135, 12, 14, 1.5, 9, 1, 150, 220, 6, 300, 0.9, 1.1),
]

# 怪物种子：id, 名称, 血, 攻, 防, 移速, 视野, 攻击距离, 前摇, 远程(0/1), 弹速,
#            攻速, 经验, 配色, 品阶(normal/elite), 掉落表(JSON文本)
GOBLIN_SEED = ('goblin', '哥布林', 48, 12, 3, 110, 180, 33, 0.38, 0, 200, 0.95, 18,
               'goblin', 'normal', json.dumps([['hp_potion', 0.25]]))
MONSTER_SEED = [
    ('slime', '史莱姆', 35, 8, 1, 65, 200, 32, 0.4, 0, 200, 0.7, 15, 'slime', 'normal',
     json.dumps([["hp_potion", 0.40], ["wood_sword", 0.10]])),
    ('bat', '蝙蝠', 25, 10, 0, 155, 260, 240, 0.5, 1, 200, 1.2, 20, 'bat', 'normal',
     json.dumps([["hp_potion", 0.30], ["wind_boots", 0.08]])),
    ('skeleton', '骷髅兵', 65, 15, 5, 90, 240, 34, 0.5, 0, 200, 0.8, None, 'skeleton', 'normal',
     '[]'),
    ('orc', '兽人', 120, 22, 8, 70, 220, 36, 0.6, 0, 200, 0.65, 35, 'orc', 'normal',
     json.dumps([["hp_potion", 0.50], ["iron_sword", 0.10], ["iron_armor", 0.08]])),
    GOBLIN_SEED,
    # 精英怪（暂不上地图、无技能，经验/掉落留空待定）
    ('elite_slime', '精英史莱姆', 180, 15, 8, 75, 220, 36, 0.5, 0, 200, 0.8, None, 'slime', 'elite',
     '[]'),
    ('elite_skeleton', '精英骷髅骑士', 280, 25, 15, 100, 260, 40, 0.6, 0, 200, 1.0, None, 'skeleton', 'elite',
     '[]'),
    ('elite_orc', '精英兽人战士', 400, 32, 18, 85, 260, 42, 0.7, 0, 200, 0.8, None, 'orc', 'elite',
     '[]'),
    # Boss（第一章·暗影魔王，等级10；技能待实现，经验/掉落待定）
    ('boss_shadow', '暗影魔王', 2500, 45, 20, 90, 400, 40, 0.7, 0, 200, 0.8, None, 'demon', 'boss',
     '[]'),
]


def init_db():
    """建库建表，空表则导入种子数据（幂等，重复运行无副作用）"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    try:
        cur = con.cursor()
        cur.execute("""CREATE TABLE IF NOT EXISTS classes(
            id TEXT PRIMARY KEY, name TEXT,
            base_hp REAL, hp_per_lv REAL, base_atk REAL, atk_per_lv REAL,
            base_df REAL, df_per_lv REAL, speed REAL,
            attack_range INT, range_per_lv INT, proj_speed INT, atk_mult REAL,
            atk_speed REAL)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS monsters(
            id TEXT PRIMARY KEY, name TEXT,
            hp INT, atk INT, df INT, speed INT, sight INT,
            attack_range INT, windup REAL, ranged INT, proj_speed INT,
            atk_speed REAL, exp INT, color TEXT, rank TEXT, drops TEXT)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS accounts(
            username TEXT PRIMARY KEY, pwd_hash TEXT, salt TEXT)""")
        if cur.execute("SELECT COUNT(*) FROM classes").fetchone()[0] == 0:
            cur.executemany("INSERT INTO classes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", CLASS_SEED)
        if cur.execute("SELECT COUNT(*) FROM monsters").fetchone()[0] == 0:
            cur.executemany("INSERT INTO monsters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", MONSTER_SEED)
        elif cur.execute("SELECT 1 FROM monsters WHERE id = ?", (GOBLIN_SEED[0],)).fetchone() is None:
            cur.execute("INSERT OR IGNORE INTO monsters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", GOBLIN_SEED)
        if cur.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 0:
            _insert_account(con, 'test', '123456')   # 内置测试账号
        con.commit()
    finally:
        con.close()


def _hash_pwd(pwd, salt):
    """盐值哈希：sha256(salt+pwd)，数据库不存明文密码"""
    return hashlib.sha256((salt + pwd).encode('utf-8')).hexdigest()


def _insert_account(con, username, password):
    """向已打开的连接插入账号，主键冲突抛 IntegrityError"""
    salt = secrets.token_hex(8)         # 每账号随机盐
    con.execute("INSERT INTO accounts VALUES(?,?,?)",
                (username, _hash_pwd(password, salt), salt))


def add_account(username, password):
    """注册新账号 -> (是否成功, 失败原因)"""
    init_db()
    con = sqlite3.connect(DB_PATH)
    try:
        try:
            _insert_account(con, username, password)
            con.commit()
            return True, ''
        except sqlite3.IntegrityError:      # 主键冲突 = 账号已存在
            return False, '该账号已被注册'
    finally:
        con.close()


def verify_account(username, password):
    """校验账号密码 -> bool"""
    init_db()
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        r = con.execute("SELECT * FROM accounts WHERE username=?",
                        (username,)).fetchone()
    finally:
        con.close()
    return bool(r) and r['pwd_hash'] == _hash_pwd(password, r['salt'])


def load_classes():
    """读职业表 -> {职业id: 属性字典}，含兼容旧代码的 range/pspeed/mult 短键"""
    init_db()
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row       # 查询结果可按列名取值
    try:
        rows = con.execute("SELECT * FROM classes").fetchall()
    finally:
        con.close()
    out = {}
    for r in rows:
        d = dict(r)
        d['range'] = d.pop('attack_range')
        d['pspeed'] = d.pop('proj_speed')
        d['mult'] = d.pop('atk_mult')
        out[d.pop('id')] = d
    return out


def load_monsters():
    """读怪物表 -> {怪物id: 属性字典}，字段结构与原 monsters.json 一致"""
    init_db()
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM monsters").fetchall()
    finally:
        con.close()
    out = {}
    for r in rows:
        d = dict(r)
        mid = d.pop('id')
        d['def'] = d.pop('df')          # 防御字段名与原 JSON 保持一致
        d['ranged'] = bool(d['ranged'])  # 0/1 -> False/True
        d['exp'] = d['exp'] or 0         # 经验留空(NULL)的按0处理
        d['attack_cd'] = 1 / d['atk_speed']      # 攻速 -> 攻击间隔
        d['drop'] = json.loads(d.pop('drops'))   # 列名 drops 避开 SQL 保留字
        out[mid] = d
    return out
