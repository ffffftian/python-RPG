import math
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from core import db
from core.entities import Monster, Projectile
from core.mapdata import GameMap

with tempfile.TemporaryDirectory() as tmp, patch.object(db, 'DB_PATH', Path(tmp) / 'test.db'):
    from core.world import RESPAWN_DELAY, World

STEP = 1 / 60
SLIME = {'name': 'Slime', 'hp': 200, 'atk': 50, 'def': 0, 'speed': 0,
         'sight': 0, 'attack_range': 32, 'attack_cd': 1, 'exp': 0}


class MonsterRosterTests(unittest.TestCase):
    def test_existing_database_adds_goblin_once_and_keeps_other_stats(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(db, 'DB_PATH', Path(tmp) / 'roster.db'):
            db.init_db()
            with closing(sqlite3.connect(db.DB_PATH)) as con, con:
                con.execute("DELETE FROM monsters WHERE id = 'goblin'")
                con.execute("UPDATE monsters SET hp = 123 WHERE id = 'orc'")
            world = World()
            self.assertEqual(sum(monster.model == 'goblin' for monster in world.monsters), 1)
            self.assertEqual(world.monsters_cfg['orc']['hp'], 123)
            db.init_db()
            with closing(sqlite3.connect(db.DB_PATH)) as con, con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM monsters WHERE id = 'goblin'").fetchone()[0], 1)

    def test_elite_uses_species_model_and_patrol_updates_facing(self):
        world = World(GameMap(32, 30, 30, [[0] * 30 for _ in range(30)]), {})
        monster = Monster('elite_skeleton', {**SLIME, 'color': 'skeleton', 'speed': 60}, 200, 200)
        monster.think_timer = 1
        monster.move_dir = (0, -1)
        monster.update(STEP, world)
        self.assertEqual(monster.model, 'skeleton')
        self.assertEqual(monster.facing, (0, -1))
        self.assertLess(monster.y, 200)


class CombatTests(unittest.TestCase):
    def setUp(self):
        self.world = World(GameMap(32, 30, 30, [[0] * 30 for _ in range(30)]), {'slime': SLIME})
        self.pid = self.world.add_player('Knight')
        self.p = self.world.players[self.pid]

    def monster(self, x, y):
        m = Monster('slime', SLIME, x, y)
        self.world.monsters.append(m)
        return m

    def advance(self, steps):
        for _ in range(steps):
            self.world.update(STEP)

    def events(self, kind):
        return [event for event in self.world.events if event[0] == kind]

    def test_attack_locks_aim_and_hits_once_at_release(self):
        m = self.monster(200, 240)
        self.world.try_move(self.pid, 0, 1, 0)
        self.assertTrue(self.world.player_attack(self.pid))
        self.world.try_move(self.pid, -1, 0, 0)
        self.advance(7)
        self.assertEqual(m.hp, m.max_hp)
        self.assertFalse(self.world.cast_skill(self.pid, 'slash'))
        self.advance(1)
        self.assertEqual(m.hp, m.max_hp - self.p.atk)
        self.assertEqual(self.events('swing')[0][3:5], (0.0, 1.0))
        self.advance(100)
        self.assertEqual(len(self.events('hit')), 1)

    def test_empty_cast_uses_cooldown_and_still_has_effect(self):
        self.assertTrue(self.world.cast_skill(self.pid, 'slash'))
        self.advance(12)
        self.assertEqual(len(self.events('cast')), 1)
        self.assertFalse(self.events('hit'))
        self.assertGreater(self.p.skill_cd['slash'], 0)
        self.assertFalse(self.world.cast_skill(self.pid, 'slash'))
        self.assertEqual(len(self.events('notice')), 1)

    def test_fire_rotates_and_excludes_target_outside_side_boundary(self):
        pid = self.world.add_player('Mage', 'mage')
        self.world.try_move(pid, 1, 1, 0)
        outside = self.monster(320, 225)
        inside = self.monster(276, 276)
        self.assertTrue(self.world.cast_skill(pid, 'fireball'))
        self.advance(19)
        self.assertEqual(outside.hp, outside.max_hp)
        self.assertLess(inside.hp, inside.max_hp)
        self.assertAlmostEqual(self.events('cast')[0][4], math.sqrt(.5))

    def test_wall_shields_melee_and_clips_cast(self):
        self.p.x, self.p.y = 210, 208
        self.world.gmap.grid[6][7] = 1
        m = self.monster(270, 208)
        self.world.cast_skill(self.pid, 'slash')
        self.advance(12)
        self.assertEqual(m.hp, m.max_hp)
        self.assertAlmostEqual(self.events('cast')[0][6], 14)

    def test_heal_reports_actual_value_and_full_hp_preserves_cooldown(self):
        pid = self.world.add_player('Priest', 'priest')
        p = self.world.players[pid]
        self.assertFalse(self.world.cast_skill(pid, 'heal'))
        self.assertNotIn('heal', p.skill_cd)
        p.hp -= 4
        self.assertTrue(self.world.cast_skill(pid, 'heal'))
        self.advance(15)
        self.assertEqual(p.hp, p.max_hp)
        self.assertEqual(self.events('heal')[0][-1], '+4')
        self.assertEqual(self.events('cast')[0][1], 'heal')

    def test_archer_starts_with_charged_shot_in_slot_three(self):
        from core.growth import skills_for_class

        pid = self.world.add_player('Archer', 'archer')
        p = self.world.players[pid]
        self.assertEqual(skills_for_class(p.cls)[2], 'power_shot')
        self.assertTrue(self.world.cast_skill(pid, 'power_shot'))
        self.advance(14)
        self.assertEqual(self.world.projectiles, [])
        self.advance(1)
        self.assertEqual(self.events('launch')[0][-1], 'power_shot')
        self.assertGreater(self.world.projectiles[0].vx, 500)

    def test_projectile_uses_nearest_contact_and_stops_at_wall(self):
        self.world.gmap.grid[6][10] = 1
        far = self.monster(378, 208)
        near = self.monster(280, 208)
        for _ in range(2):
            self.world.projectiles.append(Projectile(200, 208, 201, 208, 850, 25, 'archer',
                                                     'player', 450, self.p))
            self.world.update(.30)
            if near in self.world.monsters:
                self.world.monsters.remove(near)
        self.assertLess(near.hp, near.max_hp)
        self.assertEqual(far.hp, far.max_hp)
        self.assertEqual([event[-1] for event in self.events('impact')], [True, False])
        self.assertFalse(self.world.projectiles)

    def test_windup_can_be_dodged_sideways(self):
        m = self.monster(170, 200)
        m._chase(STEP, self.world, self.p)
        self.assertEqual(m.state, 'windup')
        self.p.x, self.p.y = 170, 231
        self.advance(32)
        self.assertEqual(self.p.hp, self.p.max_hp)
        self.assertEqual(len(self.events('matk')), 1)

    def test_windup_is_cancelled_on_player_respawn(self):
        m = self.monster(210, 200)
        m._chase(STEP, self.world, self.p)
        self.world.player_attack(self.pid)
        self.world._kill_player(self.p)
        self.assertIsNone(self.p.action)
        self.advance(32)
        self.assertEqual(self.p.hp, self.p.max_hp)
        self.assertFalse(self.events('swing'))

    def test_respawn_uses_simulation_time(self):
        self.world._kill_monster(self.p, self.monster(500, 500))
        self.assertFalse(self.world.monsters)
        self.world.update(RESPAWN_DELAY - .1)
        self.assertFalse(self.world.monsters)
        self.world.update(.11)
        self.assertEqual(len(self.world.monsters), 1)

    def test_normalized_diagonal_speed_for_raw_and_unit_input(self):
        for x, y in ((1, 1), (math.sqrt(.5), math.sqrt(.5)), (1, 0)):
            self.p.x = self.p.y = 200
            self.world.move_entity(self.p, x, y, STEP)
            self.assertAlmostEqual(math.hypot(self.p.x - 200, self.p.y - 200), self.p.speed * STEP)
