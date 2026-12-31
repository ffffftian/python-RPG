"""同机双人共用一个窗口和模拟世界。"""
import pygame

from client.input import DirectionInput
from client.renderer import Renderer, VIEW_W
from client.scenes import create_scene, set_ime
from client.settings import settings
from core.world import MAX_STEPS, SPAWN_X, SPAWN_Y, STEP, World


P2_KEYS = {'up': pygame.K_UP, 'down': pygame.K_DOWN,
           'left': pygame.K_LEFT, 'right': pygame.K_RIGHT}


def run_local_coop(screen, clock, username):
    characters = []
    for number in (1, 2):
        character = create_scene(screen, clock, username, player_number=number)
        if character is None or character == 'quit':
            return character
        characters.append(character)

    world = World(monsters_cfg={})
    p1 = world.add_player(*characters[0])
    p2 = world.add_player(*characters[1], spawn=(SPAWN_X + world.gmap.tile, SPAWN_Y))
    pids = (p1, p2)
    inputs = (DirectionInput(arrow_aliases=False), DirectionInput(P2_KEYS, arrow_aliases=False))
    renderer = Renderer(screen, world.gmap)
    names = [name if len(name) <= 12 else name[:11] + '…' for name, _ in characters]
    controls = f'P1 {names[0]} [WASD]    P2 {names[1]} [方向键]    Esc 返回主菜单'
    hint = renderer.font.render(controls, True, (240, 240, 240))
    hint_rect = hint.get_rect(midtop=(VIEW_W // 2, 12))
    pygame.display.set_caption('Python RPG - 本地双人')
    set_ime(False)
    accumulator = 0.0
    focused = True
    try:
        while True:
            frame_time = min(clock.tick(60) / 1000.0, STEP * MAX_STEPS)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return 'quit'
                if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    return None
                if event.type == pygame.WINDOWFOCUSLOST:
                    focused = False
                    accumulator = 0.0
                    frame_time = 0.0
                    for move in inputs:
                        move.clear()
                elif event.type == pygame.WINDOWFOCUSGAINED:
                    focused = True
                elif focused and event.type == pygame.KEYDOWN:
                    for move in inputs:
                        move.key_down(event.key)
                elif focused and event.type == pygame.KEYUP:
                    for move in inputs:
                        move.key_up(event.key)

            accumulator += frame_time if focused else 0.0
            sim_dt = 0.0
            while accumulator >= STEP:
                for pid, move in zip(pids, inputs):
                    dx, dy = move.direction()
                    world.try_move(pid, dx, dy, STEP)
                world.update(STEP)
                accumulator -= STEP
                sim_dt += STEP

            renderer.draw(world, p1, sim_dt, flip=False, local_pids=pids)
            pygame.draw.rect(screen, (30, 37, 55), hint_rect.inflate(20, 10), border_radius=6)
            screen.blit(hint, hint_rect)
            settings.apply_brightness(screen)
            pygame.display.flip()
    finally:
        set_ime(True)
