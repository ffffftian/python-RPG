# -*- coding: utf-8 -*-
"""阶段1原型 - 客户端
单人模式：python client.py 玩家名              （WASD 或 方向键都能动）
双人调试：python client.py --two 名字1 名字2    （单窗口：WASD控制1号，方向键控制2号）
"""
import socket
import threading
import json
import sys
import pygame            # 游戏库：窗口、绘图、键盘
from client.fonts import get_font

HOST = '127.0.0.1'      # 服务器地址：127.0.0.1 = 本机（联机时改成服务器电脑的局域网IP）
PORT = 9999
W, H = 800, 600          # 窗口宽高

state = {'players': {}}  # 本地保存的最近一次服务器快照


def net_thread(sock):
    """后台线程：只负责收服务器消息，更新全局 state"""
    global state
    buf = ''
    while True:
        data = sock.recv(4096).decode('utf-8')
        if not data:                       # 服务器断开
            print('与服务器断开连接')
            pygame.quit()
            sys.exit()
        buf += data
        while '\n' in buf:
            line, buf = buf.split('\n', 1)
            if line.strip():
                state = json.loads(line)   # 整体替换，不会出现半条消息


def connect(name):
    """以指定名字连接服务器：发加入消息并启动接收线程，返回套接字"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((HOST, PORT))
    sock.sendall((json.dumps({'type': 'join', 'name': name}) + '\n').encode('utf-8'))
    threading.Thread(target=net_thread, args=(sock,), daemon=True).start()
    return sock


def send_dir(sock, dx, dy):
    """把移动方向发给指定连接"""
    sock.sendall((json.dumps({'type': 'input', 'dx': dx, 'dy': dy}) + '\n').encode('utf-8'))


def main():
    # ---- 解析命令行参数 ----
    args = sys.argv[1:]                      # 去掉脚本名本身
    two_mode = '--two' in args               # 是否双人调试模式
    args = [a for a in args if a != '--two'] # 列表推导式：从参数里剔除 '--two'，剩下的是名字
    if not args:
        args = ['玩家']
    if two_mode and len(args) == 1:          # --two 只给一个名字时自动补第二个
        args.append('玩家2')
    my_names = args[:2] if two_mode else args[:1]   # 本窗口控制的名字（切片取前N个）

    # ---- 建立连接：双人模式开两条，单人模式开一条 ----
    sock1 = connect(my_names[0])
    sock2 = connect(my_names[1]) if two_mode else None

    # ---- 初始化 Pygame ----
    pygame.init()
    screen = pygame.display.set_mode((W, H))
    pygame.display.set_caption('多人原型 - ' + ' + '.join(my_names))
    clock = pygame.time.Clock()
    font = get_font(16)

    running = True
    last1 = None      # 玩家1上次发送的方向（没变就不重发）
    last2 = None      # 玩家2上次发送的方向
    while running:
        clock.tick(60)

        # 1. 事件处理：点 X 退出
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False

        # 2. 读键盘。单人模式：两套键都归玩家1；双人模式：WASD归1，方向键归2
        k = pygame.key.get_pressed()
        arrows_for_p1 = not two_mode
        dx1 = (k[pygame.K_d] or (arrows_for_p1 and k[pygame.K_RIGHT])) \
            - (k[pygame.K_a] or (arrows_for_p1 and k[pygame.K_LEFT]))
        dy1 = (k[pygame.K_s] or (arrows_for_p1 and k[pygame.K_DOWN])) \
            - (k[pygame.K_w] or (arrows_for_p1 and k[pygame.K_UP]))
        if (dx1, dy1) != last1:
            send_dir(sock1, dx1, dy1)
            last1 = (dx1, dy1)

        if two_mode:
            dx2 = k[pygame.K_RIGHT] - k[pygame.K_LEFT]
            dy2 = k[pygame.K_DOWN] - k[pygame.K_UP]
            if (dx2, dy2) != last2:
                send_dir(sock2, dx2, dy2)
                last2 = (dx2, dy2)

        # 3. 渲染：本窗口控制的玩家画绿色，其他人画橙色
        screen.fill((30, 30, 40))
        for pid, p in state.get('players', {}).items():
            color = (80, 200, 120) if p['name'] in my_names else (220, 120, 80)
            pygame.draw.circle(screen, color, (p['x'], p['y']), 16)
            label = font.render(p['name'], True, (240, 240, 240))
            screen.blit(label, (p['x'] - 20, p['y'] - 40))
        tip = 'WASD/方向键移动' if not two_mode else '绿1: WASD    绿2: 方向键'
        screen.blit(font.render(tip, True, (150, 150, 160)), (10, 10))
        pygame.display.flip()

    sock1.close()
    if sock2:
        sock2.close()
    pygame.quit()


if __name__ == '__main__':
    main()
