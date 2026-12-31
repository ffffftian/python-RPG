import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

try:
    import pygame
except ImportError:
    pygame = None


def key(event_type, value):
    return pygame.event.Event(event_type, key=value)


@unittest.skipIf(pygame is None, '需要 pygame')
class LocalCoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from core import db

        tmp = cls.enterClassContext(tempfile.TemporaryDirectory())
        cls.enterClassContext(patch.object(db, 'DB_PATH', Path(tmp) / 'test.db'))
        cls.enterClassContext(patch.dict('os.environ', {'SDL_VIDEODRIVER': 'dummy',
                                                      'SDL_AUDIODRIVER': 'dummy'}))
        pygame.init()
        cls.addClassCleanup(pygame.quit)
        from client import input, local_coop, renderer
        import main

        cls.input = input
        cls.coop = local_coop
        cls.renderer = renderer
        cls.app = main
        cls.screen = pygame.display.set_mode((renderer.VIEW_W, renderer.VIEW_H))

    def test_direction_inputs_are_independent_and_single_aliases_still_work(self):
        p1 = self.input.DirectionInput(arrow_aliases=False)
        p2 = self.input.DirectionInput(self.coop.P2_KEYS, arrow_aliases=False)
        for move in (p1, p2):
            for pressed in (pygame.K_a, pygame.K_d, pygame.K_UP):
                move.key_down(pressed)
        self.assertEqual((p1.direction(), p2.direction()), ((1, 0), (0, -1)))
        p1.key_up(pygame.K_d)
        self.assertEqual((p1.direction(), p2.direction()), ((-1, 0), (0, -1)))
        p2.clear()
        self.assertEqual((p1.direction(), p2.direction()), ((-1, 0), (0, 0)))
        single = self.input.DirectionInput({'up': pygame.K_i})
        single.key_down(pygame.K_i)
        single.key_down(pygame.K_RIGHT)
        self.assertEqual(single.direction(), (1, -1))

    def test_two_players_move_turn_animate_and_stop_on_focus_loss(self):
        frames = [
            [key(pygame.KEYDOWN, pygame.K_RETURN)],
            [key(pygame.KEYDOWN, pygame.K_RIGHT), key(pygame.KEYDOWN, pygame.K_RETURN)],
            [],
            [key(pygame.KEYDOWN, pygame.K_d), key(pygame.KEYDOWN, pygame.K_s),
             key(pygame.KEYDOWN, pygame.K_RIGHT)],
            [pygame.event.Event(pygame.WINDOWFOCUSLOST), key(pygame.KEYDOWN, pygame.K_a),
             key(pygame.KEYDOWN, pygame.K_LEFT)],
            [pygame.event.Event(pygame.WINDOWFOCUSGAINED)],
            [key(pygame.KEYDOWN, pygame.K_LEFT)],
            [key(pygame.KEYDOWN, pygame.K_ESCAPE)],
        ]
        rendered = []
        original_draw = self.renderer.Renderer.draw

        def capture(renderer, world, pid, *args, **kwargs):
            original_draw(renderer, world, pid, *args, **kwargs)
            self.assertEqual(len(world.players), 2)
            self.assertFalse(world.monsters)
            rendered.append([(p.name, p.cls, p.x, p.y, p.facing, p._walk_moved, p.speed)
                             for p in world.players.values()])

        with patch.object(pygame.event, 'get', side_effect=frames), \
             patch.object(self.renderer.Renderer, 'draw', capture), \
             patch.object(self.coop, 'set_ime') as ime:
            clock = Mock()
            clock.tick.return_value = 17
            self.assertIsNone(self.coop.run_local_coop(self.screen, clock, 'test'))
        self.assertEqual([call.args for call in ime.call_args_list], [(False,), (True,)])
        initial, moving, unfocused, regained, resumed = rendered
        self.assertEqual([p[:2] for p in initial], [('玩家 1', 'knight'), ('玩家 2', 'mage')])
        self.assertLess(initial[0][2], initial[1][2])
        for old, moved in zip(initial, moving):
            self.assertTrue(moved[5])
            self.assertAlmostEqual(math.dist(old[2:4], moved[2:4]), moved[6] * self.coop.STEP)
        self.assertAlmostEqual(moving[0][4][0], 2 ** -.5)
        self.assertAlmostEqual(moving[0][4][1], 2 ** -.5)
        self.assertEqual(moving[1][4], (1, 0))
        for stopped in (unfocused, regained):
            self.assertEqual([p[2:4] for p in stopped], [p[2:4] for p in moving])
        self.assertEqual(resumed[0][2:4], regained[0][2:4])
        self.assertLess(resumed[1][2], regained[1][2])
        self.assertEqual(resumed[1][4], (-1, 0))

    def test_both_spawn_and_stop_at_walls_on_the_game_map(self):
        world = self.coop.World(monsters_cfg={})
        pids = (world.add_player('P1'), world.add_player('P2', spawn=(
            self.coop.SPAWN_X + world.gmap.tile, self.coop.SPAWN_Y)))
        for pid in pids:
            p = world.players[pid]
            initial_y = p.y
            for _ in range(180):
                world.try_move(pid, 0, -1, self.coop.STEP)
                half = p.size / 2
                self.assertFalse(world.gmap.rect_hits_wall(p.x - half, p.y - half, p.size, p.size))
            self.assertLess(p.y, initial_y)
            stopped = p.y
            world.try_move(pid, 0, -1, self.coop.STEP)
            self.assertEqual(p.y, stopped)

    def test_shared_camera_and_both_offscreen_indicators(self):
        world = self.coop.World(monsters_cfg={})
        pids = (world.add_player('P1', spawn=(100, 700)), world.add_player('P2', spawn=(1900, 700)))
        renderer = self.renderer.Renderer(self.screen, world.gmap)
        renderer.draw(world, pids[0], flip=False, local_pids=pids)
        self.assertEqual((renderer.cam.x, renderer.cam.y), (600, 400))
        for x, color in zip((15, 785), self.renderer.COOP_COLORS):
            self.assertEqual(tuple(self.screen.get_at((x, 300)))[:3], color)

    def test_cancel_and_close_during_second_character_selection(self):
        for event, expected in ((key(pygame.KEYDOWN, pygame.K_ESCAPE), None),
                                (pygame.event.Event(pygame.QUIT), 'quit')):
            with self.subTest(expected=expected), patch.object(self.coop, 'World') as world, \
                 patch.object(pygame.event, 'get', side_effect=[
                     [key(pygame.KEYDOWN, pygame.K_RETURN)], [event]]):
                self.assertEqual(self.coop.run_local_coop(self.screen, pygame.time.Clock(), 'test'), expected)
                world.assert_not_called()

    def test_main_menu_runs_coop_then_returns_and_runs_single_player(self):
        frames = [
            [], [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(400, 342))],
            [], [key(pygame.KEYDOWN, pygame.K_RETURN)],
            [], [key(pygame.KEYDOWN, pygame.K_RETURN)],
            [], [key(pygame.KEYDOWN, pygame.K_ESCAPE)],
            [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(400, 276))],
            [key(pygame.KEYDOWN, pygame.K_RETURN)],
            [], [pygame.event.Event(pygame.QUIT)],
        ]
        original_draw = self.renderer.Renderer.draw
        draw_player_counts = []

        def capture(renderer, world, pid, *args, **kwargs):
            draw_player_counts.append(len(world.players))
            original_draw(renderer, world, pid, *args, **kwargs)

        with patch.object(self.app, 'login_scene', return_value='test'), \
             patch.object(pygame.event, 'get', side_effect=frames), \
             patch.object(pygame, 'quit'), patch.object(self.renderer.Renderer, 'draw', capture):
            self.app.main()
        self.assertEqual(draw_player_counts, [2, 1])
