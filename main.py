# -*- coding: utf-8 -*-
"""游戏入口：python main.py
流程：登录/注册（SQLite 账号库）→ 主菜单 → 选择职业 → 游戏（移动/战斗/技能/背包）
支持逐级回退：选职业Esc→主菜单，主菜单Esc→登录；游戏内Esc打开暂停设置
"""
import pygame
from core.world import MAX_STEPS, STEP, World
from core.growth import skills_for_class
from client.renderer import Renderer, VIEW_W, VIEW_H
from client.scenes import (login_scene, create_scene, menu_scene,
                           settings_scene, set_ime)
from client.panels import BagPanel, SkillPanel, draw_skill_bar
from client.input import DirectionInput
from client.local_coop import run_local_coop
from client.settings import settings


def main():
    pygame.init()
    screen = pygame.display.set_mode((VIEW_W, VIEW_H))
    clock = pygame.time.Clock()

    # ---- 会话循环：登录 → 主菜单 → 选职业 → 游戏，各级可回退 ----
    username = login_scene(screen, clock)
    while username is not None:
        # ① 主菜单（可反复进设置）
        while True:
            act = menu_scene(screen, clock, username)
            if act == 'settings':
                if settings_scene(screen, clock) == 'quit':
                    pygame.quit()
                    return
            else:
                break
        if act == 'back':                    # 回退到登录界面
            username = login_scene(screen, clock)
            continue
        if act == 'online':
            from client.online import run_online
            result = run_online(clock, username)
            screen = pygame.display.set_mode((VIEW_W, VIEW_H))
            if result == 'quit':
                break
            continue
        if act == 'local_coop':
            if run_local_coop(screen, clock, username) == 'quit':
                break
            continue
        if act != 'start':                   # 点X/退出游戏
            break
        # ② 选择职业（Esc回主菜单重选；点X整个退出）
        created = create_scene(screen, clock, username)
        if created == 'quit':
            break
        if created is None:
            continue
        charname, cls = created

        # ③ 进入游戏（单人：Esc打开设置即暂停）
        set_ime(False)   # 游戏画面禁用输入法：移动/技能键不再被中文输入法截获
        game_caption = f'Python RPG - 单人模式 ({charname})'
        pygame.display.set_caption(game_caption)
        skill_order = skills_for_class(cls)
        world = World()
        my_pid = world.add_player(charname, cls)
        renderer = Renderer(screen, world.gmap)
        bag = BagPanel()
        skill_panel = SkillPanel()
        keys = settings.keys         # 键位表引用（设置里改键后这里同步生效）
        move_keys = DirectionInput({k: keys[k] for k in ('up', 'down', 'left', 'right')})
        running = True
        back_to_menu = False
        accumulator = 0.0
        pending_skill = None
        pending_attack = False
        while running:
            frame_time = min(clock.tick(60) / 1000.0, STEP * MAX_STEPS)
            paused = False

            # 1. 事件处理（面板打开时按键优先给面板）
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    running = False
                elif e.type == pygame.WINDOWFOCUSLOST:
                    move_keys.clear()
                    pending_skill = None
                    pending_attack = False
                elif e.type == pygame.KEYUP:               # 松开：从按键栈移除
                    move_keys.key_up(e.key)
                elif e.type == pygame.KEYDOWN:
                    move_keys.key_down(e.key)              # 按下：入栈（后按优先）
                    if e.key == pygame.K_ESCAPE:
                        if bag.open or skill_panel.open:   # 先关面板
                            bag.open = skill_panel.open = False
                        else:                              # 打开暂停设置（阻塞=暂停）
                            set_ime(True)
                            r = settings_scene(screen, clock, in_game=True)
                            set_ime(False)
                            if r == 'quit':
                                running = False
                            elif r == 'exit':              # 退出→主菜单重新选职业
                                running = False
                                back_to_menu = True
                            pygame.display.set_caption(game_caption)
                            paused = True
                            pending_skill = None
                            pending_attack = False
                            keys = settings.keys
                            # 改键后重建方向输入
                            move_keys = DirectionInput(
                                {k: keys[k] for k in ('up', 'down', 'left', 'right')})
                            break
                    elif e.key == keys['bag']:
                        skill_panel.open = False
                        bag.toggle()
                    elif e.key == keys['skill']:
                        bag.open = False
                        skill_panel.toggle()
                    elif bag.open:
                        bag.handle_key(e, world, my_pid)
                    elif skill_panel.open:
                        skill_panel.handle_key(e, world, my_pid)
                    elif e.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
                        pending_skill = skill_order[e.key - pygame.K_1]
                    elif e.key in (keys['attack'], pygame.K_SPACE):
                        pending_attack = True

            if not running:
                break
            panel_open = bag.open or skill_panel.open
            if panel_open:
                pending_skill = None
                pending_attack = False
            dx, dy = (0, 0) if panel_open else move_keys.direction()
            held = pygame.key.get_pressed()
            held_attack = not panel_open and (held[keys['attack']] or held[pygame.K_SPACE])
            sim_dt = 0.0
            accumulator = 0.0 if paused else accumulator + frame_time
            while accumulator >= STEP:
                world.try_move(my_pid, dx, dy, STEP)
                if pending_skill is not None:
                    world.cast_skill(my_pid, pending_skill)
                    pending_skill = None
                elif pending_attack or held_attack:
                    world.player_attack(my_pid)
                pending_attack = False
                world.update(STEP)
                accumulator -= STEP
                sim_dt += STEP
            renderer.draw(world, my_pid, sim_dt, flip=False)
            if bag.open:
                bag.draw(screen, world, my_pid, renderer.font)
            if skill_panel.open:
                skill_panel.draw(screen, world, my_pid, renderer.font)
            draw_skill_bar(screen, world.players[my_pid], renderer.font)
            settings.apply_brightness(screen)    # 亮度遮罩（设置里调）
            pygame.display.flip()

        if not back_to_menu:
            break                # 点X关闭 → 彻底退出
        set_ime(True)            # 回主菜单（后续选职业可输中文名）
    pygame.quit()


if __name__ == '__main__':
    main()
