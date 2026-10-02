from pathlib import Path
from collections import deque
import random
import pygame

BASE_DIR = Path(__file__).resolve().parent
ASSETS = BASE_DIR / "assets"
SPRITES = ASSETS / "sprites"
TILES = ASSETS / "tiles"
SOUNDS = ASSETS / "sounds"
MUSIC = ASSETS / "music"
MAPS = BASE_DIR / "maps"

TILE = 48
UI = 64
FPS = 60
PLAYER_SPEED = 4
CAT_SPEED = 1.7
CAT_CHASE_SPEED = 2.4
CAT_VIEW = TILE * 6
CAT_MEMORY = 4.0
SNAP = 18

WHITE = (245, 238, 220)
BLACK = (0, 0, 0)
UI_BG = (35, 25, 22)
UI_TEXT = (255, 225, 150)
RED = (220, 70, 70)
GREEN = (110, 220, 120)
PANEL = (22, 16, 15)

LEVELS = [
    {
        "name": "Ночная кухня",
        "cols": 25,
        "rows": 17,
        "cats": 3,
        "cheese": 0.62,
        "traps": 3,
        "floor": TILES / "floor.png",
        "wall": TILES / "wall.png",
        "music": MUSIC / "kitchen_stealth_chiptune_loop.wav",
        "map": MAPS / "generated_level_1.txt",
    },
    {
        "name": "Сырная кладовая",
        "cols": 23,
        "rows": 17,
        "cats": 4,
        "cheese": 0.58,
        "traps": 7,
        "floor": TILES / "pantry_floor.png",
        "wall": TILES / "pantry_wall.png",
        "music": MUSIC / "pantry_stealth_loop.wav",
        "map": MAPS / "generated_level_2.txt",
    },
    {
        "name": "Секретный погреб",
        "cols": 21,
        "rows": 15,
        "cats": 5,
        "cheese": 0.54,
        "traps": 9,
        "floor": TILES / "cellar_floor.png",
        "wall": TILES / "cellar_wall.png",
        "music": MUSIC / "cellar_stealth_loop.wav",
        "map": MAPS / "generated_level_3.txt",
    },
]

DIRECTIONS = {
    "left": pygame.Vector2(-1, 0),
    "right": pygame.Vector2(1, 0),
    "up": pygame.Vector2(0, -1),
    "down": pygame.Vector2(0, 1),
}

OPPOSITE = {"left": "right", "right": "left", "up": "down", "down": "up"}
KEYS = [(pygame.K_w, "up"), (pygame.K_s, "down"), (pygame.K_a, "left"), (pygame.K_d, "right")]


def cell_center(cell):
    return pygame.Vector2(cell[0] * TILE + TILE / 2, cell[1] * TILE + TILE / 2)


def grid_center(value):
    return round((value - TILE / 2) / TILE) * TILE + TILE / 2


def draw_text(surface, font, text, center, color=WHITE):
    img = font.render(text, True, color)
    surface.blit(img, img.get_rect(center=center))


def play_music(path, volume):
    if not path.exists():
        return
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        pygame.mixer.music.load(str(path))
        pygame.mixer.music.set_volume(volume)
        pygame.mixer.music.play(-1)
    except pygame.error:
        pass


def load_frames(path, frame_size, content_size=None, count=5):
    sheet = pygame.image.load(str(path)).convert_alpha()
    frame_w = sheet.get_width() // count
    frame_h = sheet.get_height()
    frames = []
    for i in range(count):
        frame = sheet.subsurface((i * frame_w, 0, frame_w, frame_h)).copy()
        box = frame.get_bounding_rect(min_alpha=1)
        if box.width and box.height:
            frame = frame.subsurface(box).copy()
        max_w, max_h = content_size or frame_size
        scale = min(max_w / frame.get_width(), max_h / frame.get_height())
        size = (max(1, round(frame.get_width() * scale)), max(1, round(frame.get_height() * scale)))
        frame = pygame.transform.scale(frame, size)
        image = pygame.Surface(frame_size, pygame.SRCALPHA)
        image.blit(frame, frame.get_rect(center=image.get_rect().center))
        frames.append(image)
    return frames


def hitbox_collide(a, b):
    return a.hitbox.colliderect(b.hitbox)


class SoundManager:
    def __init__(self):
        self.enabled = True
        self.walking = False
        self.cooldown = {}
        self.sounds = {}
        self.channels = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.set_num_channels(8)
            self.channels = {
                "walk": pygame.mixer.Channel(1),
                "warning": pygame.mixer.Channel(2),
                "catch": pygame.mixer.Channel(3),
                "trap": pygame.mixer.Channel(4),
                "level": pygame.mixer.Channel(5),
            }
            files = {
                "walk": "mouse_move.mp3",
                "warning": "cat_warning.mp3",
                "catch": "cat_catch.mp3",
                "trap": "trap_trigger.wav",
                "level": "level_complete.wav",
            }
            volumes = {"walk": 0.12, "warning": 0.45, "catch": 0.7, "trap": 0.6, "level": 0.5}
            for name, file in files.items():
                self.sounds[name] = pygame.mixer.Sound(str(SOUNDS / file))
                self.sounds[name].set_volume(volumes[name])
        except (pygame.error, FileNotFoundError):
            self.enabled = False

    def update(self, dt):
        for name in list(self.cooldown):
            self.cooldown[name] = max(0, self.cooldown[name] - dt)

    def move_sound(self, active):
        if not self.enabled:
            return
        if active and not self.walking:
            self.channels["walk"].play(self.sounds["walk"], loops=-1)
            self.walking = True
        if not active and self.walking:
            self.channels["walk"].stop()
            self.walking = False

    def play(self, name, delay=0.3):
        if not self.enabled or self.cooldown.get(name, 0) > 0:
            return
        if name in ("catch", "trap", "level"):
            self.move_sound(False)
        self.channels[name].play(self.sounds[name])
        self.cooldown[name] = delay


class Maze:
    def __init__(self, level):
        self.level = level
        self.cols = level["cols"] if level["cols"] % 2 else level["cols"] - 1
        self.rows = level["rows"] if level["rows"] % 2 else level["rows"] - 1

    def generate(self):
        grid = [["#" for _ in range(self.cols)] for _ in range(self.rows)]
        start = (1, 1)
        grid[1][1] = " "
        self.carve(grid, start)
        self.add_passages(grid)
        self.place_objects(grid, start)
        return grid

    def carve(self, grid, start):
        stack = [start]
        while stack:
            col, row = stack[-1]
            ways = [(2, 0), (-2, 0), (0, 2), (0, -2)]
            random.shuffle(ways)
            moved = False
            for dx, dy in ways:
                next_col, next_row = col + dx, row + dy
                if 1 <= next_col < self.cols - 1 and 1 <= next_row < self.rows - 1 and grid[next_row][next_col] == "#":
                    grid[row + dy // 2][col + dx // 2] = " "
                    grid[next_row][next_col] = " "
                    stack.append((next_col, next_row))
                    moved = True
                    break
            if not moved:
                stack.pop()

    def add_passages(self, grid):
        opened = 0
        for _ in range(self.cols * self.rows // 3):
            if opened >= self.cols * self.rows // 18:
                break
            col = random.randrange(2, self.cols - 2)
            row = random.randrange(2, self.rows - 2)
            h = grid[row][col - 1] == " " and grid[row][col + 1] == " "
            v = grid[row - 1][col] == " " and grid[row + 1][col] == " "
            if grid[row][col] == "#" and (h or v):
                grid[row][col] = " "
                opened += 1

    def place_objects(self, grid, start):
        cells = [(c, r) for r in range(1, self.rows - 1) for c in range(1, self.cols - 1) if grid[r][c] != "#"]
        distances = self.distances(grid, start)
        busy = {start}
        cats = self.choose_cells(cells, busy, distances, self.level["cats"], 10, 5)
        busy.update(cats)
        traps = self.choose_cells(cells, busy, distances, self.level["traps"], 7, 4)
        busy.update(traps)

        for col, row in cells:
            if (col, row) not in busy and random.random() <= self.level["cheese"]:
                grid[row][col] = "."

        cheese = [(c, r) for r in range(self.rows) for c in range(self.cols) if grid[r][c] == "."]
        if len(cheese) < 22:
            free = [cell for cell in cells if cell not in busy]
            random.shuffle(free)
            for col, row in free[:22 - len(cheese)]:
                grid[row][col] = "."

        for col, row in cats:
            grid[row][col] = "C"
        for col, row in traps:
            grid[row][col] = "T"
        grid[start[1]][start[0]] = "P"

    def choose_cells(self, cells, busy, distances, count, min_distance, gap):
        variants = [cell for cell in cells if cell not in busy and distances.get(cell, 0) >= min_distance]
        result = []
        for cell in sorted(variants, key=lambda x: distances.get(x, 0), reverse=True):
            if len(result) == count:
                break
            if all(abs(cell[0] - old[0]) + abs(cell[1] - old[1]) >= gap for old in result):
                result.append(cell)
        return result

    def distances(self, grid, start):
        result = {start: 0}
        queue = deque([start])
        while queue:
            col, row = queue.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                cell = (col + dx, row + dy)
                c, r = cell
                if 0 <= c < self.cols and 0 <= r < self.rows and grid[r][c] != "#" and cell not in result:
                    result[cell] = result[(col, row)] + 1
                    queue.append(cell)
        return result


class LevelMap:
    def __init__(self, level):
        self.level = level
        self.grid = Maze(level).generate()
        self.rows = len(self.grid)
        self.cols = len(self.grid[0])
        self.width = self.cols * TILE
        self.height = self.rows * TILE
        self.walls = []
        self.cheese_cells = []
        self.trap_cells = []
        self.cat_cells = []
        self.player_cell = (1, 1)
        self.save_map()
        self.floor = pygame.transform.scale(pygame.image.load(str(level["floor"])).convert(), (TILE, TILE))
        self.wall = pygame.transform.scale(pygame.image.load(str(level["wall"])).convert(), (TILE, TILE))
        self.parse()
        self.surface = self.build_surface()

    def save_map(self):
        MAPS.mkdir(exist_ok=True)
        self.level["map"].write_text("\n".join("".join(row) for row in self.grid), encoding="utf-8")

    def parse(self):
        for row, line in enumerate(self.grid):
            for col, mark in enumerate(line):
                if mark == "#":
                    self.walls.append(pygame.Rect(col * TILE, row * TILE, TILE, TILE))
                elif mark == ".":
                    self.cheese_cells.append((col, row))
                elif mark == "T":
                    self.trap_cells.append((col, row))
                elif mark == "C":
                    self.cat_cells.append((col, row))
                elif mark == "P":
                    self.player_cell = (col, row)

    def build_surface(self):
        surface = pygame.Surface((self.width, self.height))
        for row, line in enumerate(self.grid):
            for col, mark in enumerate(line):
                place = (col * TILE, row * TILE)
                surface.blit(self.floor, place)
                if mark == "#":
                    surface.blit(self.wall, place)
        return surface

    def draw(self, surface):
        surface.blit(self.surface, (0, UI))

    def blocked(self, rect):
        if rect.left < 0 or rect.top < 0 or rect.right > self.width or rect.bottom > self.height:
            return True
        return any(rect.colliderect(wall) for wall in self.walls)

    def line_of_sight(self, start, finish):
        distance = start.distance_to(finish)
        if distance == 0:
            return True
        step = (finish - start).normalize() * 8
        point = pygame.Vector2(start)
        for _ in range(int(distance // 8)):
            point += step
            if self.blocked(pygame.Rect(point.x - 2, point.y - 2, 4, 4)):
                return False
        return True


class AnimatedSprite(pygame.sprite.Sprite):
    def __init__(self, hitbox_size):
        super().__init__()
        self.animations = {}
        self.animation = "idle"
        self.frame = 0
        self.timer = 0
        self.anim_speed = 0.11
        self.image = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
        self.rect = self.image.get_rect()
        self.hitbox = pygame.Rect(0, 0, *hitbox_size)
        self.pos = pygame.Vector2()

    def set_animation(self, name):
        if name not in self.animations:
            name = "idle"
        if self.animation != name:
            self.animation = name
            self.frame = 0
            self.timer = 0

    def sync(self):
        center = (round(self.pos.x), round(self.pos.y))
        self.rect.center = center
        self.hitbox.center = center

    def animate(self, dt):
        frames = self.animations[self.animation]
        self.timer += dt
        if self.timer >= self.anim_speed:
            self.timer = 0
            self.frame = (self.frame + 1) % len(frames)
        center = self.rect.center
        self.image = frames[self.frame]
        self.rect = self.image.get_rect(center=center)


class MovingSprite(AnimatedSprite):
    def __init__(self, hitbox_size, level_map):
        super().__init__(hitbox_size)
        self.map = level_map
        self.move_speed = PLAYER_SPEED
        self.direction = pygame.Vector2()
        self.direction_name = "idle"
        self.moving = False

    def can_move(self, direction):
        if direction.length_squared() == 0:
            return False
        test = self.hitbox.copy()
        test.centerx += round(direction.x * (self.move_speed + 1))
        test.centery += round(direction.y * (self.move_speed + 1))
        return not self.map.blocked(test)

    def snap(self, direction, strict=False):
        if direction.x:
            target = grid_center(self.pos.y)
            if abs(target - self.pos.y) <= SNAP:
                self.pos.y = target
                self.sync()
                return True
            return not strict
        if direction.y:
            target = grid_center(self.pos.x)
            if abs(target - self.pos.x) <= SNAP:
                self.pos.x = target
                self.sync()
                return True
            return not strict
        return True

    def move(self):
        if self.direction.length_squared() == 0:
            self.moving = False
            return
        self.snap(self.direction)
        if self.can_move(self.direction):
            self.pos += self.direction * self.move_speed
            self.sync()
            self.moving = True
        else:
            self.direction.update(0, 0)
            self.direction_name = "idle"
            self.moving = False

    def near_center(self):
        return abs(grid_center(self.pos.x) - self.pos.x) < 5 and abs(grid_center(self.pos.y) - self.pos.y) < 5


class Player(MovingSprite):
    def __init__(self, cell, level_map):
        super().__init__((26, 26), level_map)
        size = (56, 56)
        self.animations = {
            "left": load_frames(SPRITES / "mouse_left.png", size, (50, 32)),
            "right": load_frames(SPRITES / "mouse_right.png", size, (50, 32)),
            "up": load_frames(SPRITES / "mouse_up.png", size, (36, 48)),
            "down": load_frames(SPRITES / "mouse_down.png", size, (36, 48)),
            "idle": load_frames(SPRITES / "mouse_idle.png", size, (48, 32)),
        }
        self.image = self.animations["idle"][0]
        self.spawn(cell)

    def spawn(self, cell):
        self.pos = cell_center(cell)
        self.direction.update(0, 0)
        self.direction_name = "idle"
        self.set_animation("idle")
        self.sync()

    def update(self, dt):
        keys = pygame.key.get_pressed()
        selected = None
        for key, name in KEYS:
            if keys[key]:
                selected = name
                break

        if selected is None:
            self.direction.update(0, 0)
            self.direction_name = "idle"
            self.moving = False
        else:
            direction = DIRECTIONS[selected]
            old_pos = self.pos.copy()
            if self.snap(direction, strict=True) and self.can_move(direction):
                self.direction = pygame.Vector2(direction)
                self.direction_name = selected
                self.move()
            else:
                self.pos = old_pos
                self.sync()
                self.direction.update(0, 0)
                self.direction_name = "idle"
                self.moving = False

        self.set_animation(self.direction_name)
        self.animate(dt)


class Cheese(AnimatedSprite):
    def __init__(self, cell):
        super().__init__((24, 24))
        self.animations = {"idle": load_frames(SPRITES / "cheese_idle.png", (42, 42), (42, 42))}
        self.image = self.animations["idle"][0]
        self.pos = cell_center(cell)
        self.sync()

    def update(self, dt):
        self.animate(dt)


class Trap(pygame.sprite.Sprite):
    active_image = None
    used_image = None

    def __init__(self, cell):
        super().__init__()
        if Trap.active_image is None:
            Trap.active_image = pygame.transform.scale(pygame.image.load(str(TILES / "mouse_trap.png")).convert_alpha(), (TILE, TILE))
            Trap.used_image = pygame.transform.scale(pygame.image.load(str(TILES / "mouse_trap_used.png")).convert_alpha(), (TILE, TILE))
        self.active = True
        self.image = Trap.active_image
        self.rect = self.image.get_rect(center=cell_center(cell))
        self.hitbox = pygame.Rect(0, 0, 28, 28)
        self.hitbox.center = self.rect.center

    def trigger(self):
        self.active = False
        self.image = Trap.used_image


class Cat(MovingSprite):
    def __init__(self, cell, level_map, player):
        super().__init__((32, 32), level_map)
        self.player = player
        self.start_cell = cell
        self.mode = "patrol"
        self.just_saw_player = False
        self.move_speed = CAT_SPEED
        self.target_cell = None
        self.chase_timer = 0
        size = (68, 68)
        self.animations = {
            "left": load_frames(SPRITES / "cat_left.png", size, (62, 42)),
            "right": load_frames(SPRITES / "cat_right.png", size, (62, 42)),
            "up": load_frames(SPRITES / "cat_up.png", size, (42, 60)),
            "down": load_frames(SPRITES / "cat_down.png", size, (42, 60)),
            "idle": load_frames(SPRITES / "cat_idle.png", size, (50, 60)),
        }
        self.image = self.animations["idle"][0]
        self.spawn(cell)

    def spawn(self, cell):
        self.pos = cell_center(cell)
        self.direction_name = random.choice(list(DIRECTIONS))
        self.direction = pygame.Vector2(DIRECTIONS[self.direction_name])
        self.facing_name = self.direction_name
        self.facing = pygame.Vector2(self.direction)
        self.mode = "patrol"
        self.target_cell = None
        self.chase_timer = 0
        self.just_saw_player = False
        self.set_animation("idle")
        self.sync()

    def update(self, dt):
        self.just_saw_player = False

        if self.can_see_player():
            self.just_saw_player = self.mode != "chase"
            self.mode = "chase"
            self.chase_timer = CAT_MEMORY
            self.target_cell = self.player_cell()
        elif self.chase_timer > 0:
            self.mode = "chase"
            self.chase_timer -= dt
        else:
            self.mode = "patrol"
            self.target_cell = None

        if self.mode == "chase":
            self.move_speed = CAT_CHASE_SPEED
            self.choose_chase_direction()
        else:
            self.move_speed = CAT_SPEED
            self.choose_patrol_direction()

        if self.direction.length_squared() > 0:
            self.facing_name = self.direction_name
            self.facing = pygame.Vector2(self.direction)
            self.move()
            self.set_animation(self.direction_name)
        else:
            self.moving = False
            self.set_animation("idle")

        self.animate(dt)

    def current_cell(self):
        col = int(round((self.pos.x - TILE / 2) / TILE))
        row = int(round((self.pos.y - TILE / 2) / TILE))
        return col, row

    def player_cell(self):
        col = int(round((self.player.pos.x - TILE / 2) / TILE))
        row = int(round((self.player.pos.y - TILE / 2) / TILE))
        return col, row

    def free_cell(self, cell):
        col, row = cell
        return 0 <= col < self.map.cols and 0 <= row < self.map.rows and self.map.grid[row][col] != "#"

    def can_see_player(self):
        distance = self.pos.distance_to(self.player.pos)
        if distance == 0 or distance > CAT_VIEW:
            return False
        return self.map.line_of_sight(self.pos, self.player.pos)

    def available(self, allow_back=False):
        result = []
        col, row = self.current_cell()
        for name, direction in DIRECTIONS.items():
            if not allow_back and name == OPPOSITE.get(self.direction_name):
                continue
            cell = (col + int(direction.x), row + int(direction.y))
            if self.free_cell(cell):
                result.append(name)
        return result

    def fix_position_if_stuck(self):
        if self.direction.length_squared() == 0 and not self.near_center():
            self.pos.x = grid_center(self.pos.x)
            self.pos.y = grid_center(self.pos.y)
            self.sync()

    def choose_patrol_direction(self):
        if self.direction.length_squared() > 0 and not self.near_center() and self.can_move(self.direction):
            return

        self.fix_position_if_stuck()
        variants = self.available() or self.available(True)

        if not variants:
            self.direction.update(0, 0)
            self.direction_name = "idle"
            return

        if self.direction_name in variants and random.random() < 0.7:
            choice = self.direction_name
        else:
            choice = random.choice(variants)

        self.direction_name = choice
        self.direction = pygame.Vector2(DIRECTIONS[choice])

    def choose_chase_direction(self):
        if self.direction.length_squared() > 0 and not self.near_center() and self.can_move(self.direction):
            return

        self.fix_position_if_stuck()
        target = self.target_cell or self.player_cell()
        direction = self.path_direction(target)

        if direction is None:
            direction = self.greedy_direction()

        if direction is None:
            self.direction.update(0, 0)
            self.direction_name = "idle"
            return

        self.direction_name = direction
        self.direction = pygame.Vector2(DIRECTIONS[direction])

    def greedy_direction(self):
        variants = self.available(True)
        if not variants:
            return None
        return min(variants, key=lambda name: (self.pos + DIRECTIONS[name] * TILE).distance_to(self.player.pos))

    def path_direction(self, target):
        start = self.current_cell()
        if target is None or not self.free_cell(target):
            return None
        if start == target:
            return self.greedy_direction()

        queue = deque([start])
        previous = {start: None}

        while queue:
            cell = queue.popleft()
            if cell == target:
                break
            col, row = cell
            for direction in DIRECTIONS.values():
                next_cell = (col + int(direction.x), row + int(direction.y))
                if self.free_cell(next_cell) and next_cell not in previous:
                    previous[next_cell] = cell
                    queue.append(next_cell)

        if target not in previous:
            return None

        step = target
        while previous[step] != start:
            step = previous[step]
            if step is None:
                return None

        dx = step[0] - start[0]
        dy = step[1] - start[1]
        for name, direction in DIRECTIONS.items():
            if dx == int(direction.x) and dy == int(direction.y):
                return name
        return None

class Game:
    def __init__(self):
        pygame.init()
        try:
            pygame.mixer.init()
        except pygame.error:
            pass
        self.window = pygame.display.set_mode((1180, 760), pygame.RESIZABLE)
        pygame.display.set_caption("Cat & Mouse: Cheese Chase")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("arial", 26, bold=True)
        self.small_font = pygame.font.SysFont("arial", 18)
        self.big_font = pygame.font.SysFont("arial", 46, bold=True)
        self.title_font = pygame.font.SysFont("arial", 76, bold=True)
        self.sounds = SoundManager()
        self.state = "menu"
        self.level_index = 0
        self.score = 0
        self.lives = 3
        self.damage_timer = 0
        self.intro_timer = 0
        self.level_map = None
        self.frame = None
        self.player = None
        self.cheeses = pygame.sprite.Group()
        self.traps = pygame.sprite.Group()
        self.cats = pygame.sprite.Group()
        self.menu_bg = self.load_menu_bg()
        play_music(MUSIC / "menu_moonlight_loop.wav", 0.08)

    def load_menu_bg(self):
        for path in (ASSETS / "menu" / "menu_background.png", ASSETS / "backgrounds" / "menu_background.png"):
            if path.exists():
                return pygame.image.load(str(path)).convert()
        return None

    def start_level(self, index):
        self.level_index = max(0, min(index, len(LEVELS) - 1))
        self.level_map = LevelMap(LEVELS[self.level_index])
        self.frame = pygame.Surface((self.level_map.width, self.level_map.height + UI)).convert()
        self.reset_level(full=True)
        play_music(LEVELS[self.level_index]["music"], 0.13)

    def reset_level(self, full=False):
        self.player = Player(self.level_map.player_cell, self.level_map)
        self.cheeses = pygame.sprite.Group(*[Cheese(cell) for cell in self.level_map.cheese_cells])
        self.traps = pygame.sprite.Group(*[Trap(cell) for cell in self.level_map.trap_cells])
        self.cats = pygame.sprite.Group(*[Cat(cell, self.level_map, self.player) for cell in self.level_map.cat_cells])
        self.score = 0
        self.lives = 3
        self.damage_timer = 0
        self.intro_timer = 2 if full else 0
        self.state = "play"

    def run(self):
        running = True
        while running:
            dt = self.clock.tick(FPS) / 1000
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and self.handle_key(event.key) == "quit":
                    running = False
            if self.state == "play":
                self.update(dt)
            else:
                self.sounds.move_sound(False)
                self.sounds.update(dt)
            self.draw()
            pygame.display.flip()
        pygame.quit()

    def handle_key(self, key):
        if self.state == "menu":
            if key == pygame.K_ESCAPE:
                return "quit"
            if key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_1):
                self.start_level(0)
            elif key == pygame.K_2:
                self.start_level(1)
            elif key == pygame.K_3:
                self.start_level(2)
            return None

        if self.state == "play":
            if key == pygame.K_ESCAPE:
                self.state = "pause"
            elif key == pygame.K_r:
                self.reset_level()
            elif key == pygame.K_n:
                self.start_level(self.level_index)
            return None

        if self.state == "pause":
            if key == pygame.K_ESCAPE:
                self.state = "play"
            elif key == pygame.K_r:
                self.reset_level()
            elif key == pygame.K_n:
                self.start_level(self.level_index)
            elif key == pygame.K_m:
                self.to_menu()
            elif key == pygame.K_q:
                return "quit"
            return None

        if self.state in ("win", "game_over"):
            if key == pygame.K_r:
                self.start_level(0 if self.state == "win" else self.level_index)
            elif key in (pygame.K_m, pygame.K_ESCAPE):
                self.to_menu()
            elif key == pygame.K_q:
                return "quit"
        return None

    def update(self, dt):
        self.intro_timer = max(0, self.intro_timer - dt)
        self.damage_timer = max(0, self.damage_timer - dt)
        self.sounds.update(dt)
        self.player.update(dt)
        self.sounds.move_sound(self.player.moving)
        self.cheeses.update(dt)

        warning = False
        for cat in self.cats:
            cat.update(dt)
            warning = warning or cat.just_saw_player
        if warning:
            self.sounds.play("warning", 0.7)

        collected = pygame.sprite.spritecollide(self.player, self.cheeses, True, hitbox_collide)
        if collected:
            self.score += len(collected) * 10

        if self.damage_timer <= 0:
            self.check_traps()
        if self.damage_timer <= 0 and pygame.sprite.spritecollide(self.player, self.cats, False, hitbox_collide):
            self.sounds.play("catch", 0.2)
            self.damage(reset_cats=True)
        if len(self.cheeses) == 0:
            self.next_level()

    def check_traps(self):
        for trap in pygame.sprite.spritecollide(self.player, self.traps, False, hitbox_collide):
            if trap.active:
                trap.trigger()
                self.sounds.play("trap", 0.4)
                self.damage(reset_cats=False)
                break

    def damage(self, reset_cats):
        self.lives -= 1
        if self.lives <= 0:
            self.state = "game_over"
            return
        self.player.spawn(self.level_map.player_cell)
        if reset_cats:
            for cat in self.cats:
                cat.spawn(cat.start_cell)
        self.damage_timer = 1

    def next_level(self):
        self.sounds.play("level", 0.8)
        if self.level_index < len(LEVELS) - 1:
            self.start_level(self.level_index + 1)
        else:
            self.state = "win"

    def to_menu(self):
        self.sounds.move_sound(False)
        self.state = "menu"
        play_music(MUSIC / "menu_moonlight_loop.wav", 0.08)

    def draw(self):
        if self.state == "menu":
            self.draw_menu()
            return
        self.frame.fill(BLACK)
        self.draw_ui()
        self.level_map.draw(self.frame)
        self.draw_group(self.traps)
        self.draw_group(self.cheeses)
        self.draw_group(self.cats)
        self.frame.blit(self.player.image, self.player.rect.move(0, UI))
        if self.intro_timer > 0 and self.state == "play":
            self.draw_intro()
        if self.state == "pause":
            self.draw_overlay("Пауза", "ESC — продолжить    R — рестарт    N — новая карта    M — меню    Q — выход", UI_TEXT)
        if self.state == "win":
            self.draw_overlay("Победа!", "R — начать заново    M — главное меню    Q — выход", GREEN)
        if self.state == "game_over":
            self.draw_overlay("Игра окончена", "R — повторить уровень    M — главное меню    Q — выход", RED)
        self.present()

    def draw_group(self, group):
        for sprite in group:
            self.frame.blit(sprite.image, sprite.rect.move(0, UI))

    def draw_menu(self):
        w, h = self.window.get_size()
        if self.menu_bg:
            self.window.blit(pygame.transform.scale(self.menu_bg, (w, h)), (0, 0))
        else:
            self.window.fill((20, 18, 24))
        shadow = pygame.Surface((w, h), pygame.SRCALPHA)
        shadow.fill((0, 0, 0, 80))
        self.window.blit(shadow, (0, 0))
        draw_text(self.window, self.title_font, "Cat & Mouse", (w // 2, 110), UI_TEXT)
        draw_text(self.window, self.big_font, "Cheese Chase", (w // 2, 175), (255, 190, 120))
        draw_text(self.window, self.font, "Собери сыр и не попадись котам", (w // 2, 245), WHITE)
        for i, level in enumerate(LEVELS, 1):
            draw_text(self.window, self.font, f"{i} — {level['name']}", (w // 2, 305 + i * 45), UI_TEXT)
        draw_text(self.window, self.small_font, "ENTER — начать с первого уровня    ESC — выход", (w // 2, h - 80), WHITE)

    def draw_ui(self):
        pygame.draw.rect(self.frame, UI_BG, (0, 0, self.frame.get_width(), UI))
        level = LEVELS[self.level_index]
        self.frame.blit(self.font.render(f"Уровень {self.level_index + 1}/{len(LEVELS)}: {level['name']}    Сыр: {self.score}    Жизни: {self.lives}", True, UI_TEXT), (16, 8))
        self.frame.blit(self.small_font.render("WASD — движение     N — новая карта     R — рестарт     ESC — пауза", True, (220, 200, 165)), (16, 40))

    def draw_intro(self):
        level = LEVELS[self.level_index]
        overlay = pygame.Surface((self.level_map.width, self.level_map.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 110))
        self.frame.blit(overlay, (0, UI))
        draw_text(self.frame, self.big_font, f"Уровень {self.level_index + 1}: {level['name']}", (self.level_map.width // 2, UI + self.level_map.height // 2 - 18), UI_TEXT)
        draw_text(self.frame, self.small_font, "Собери сыр, обходи мышеловки и не попадайся котам", (self.level_map.width // 2, UI + self.level_map.height // 2 + 24), WHITE)

    def draw_overlay(self, title, subtitle, color):
        overlay = pygame.Surface(self.frame.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 155))
        self.frame.blit(overlay, (0, 0))
        panel = pygame.Rect(0, 0, 620, 220)
        panel.center = (self.frame.get_width() // 2, self.frame.get_height() // 2)
        pygame.draw.rect(self.frame, PANEL, panel, border_radius=20)
        pygame.draw.rect(self.frame, UI_TEXT, panel, 2, border_radius=20)
        draw_text(self.frame, self.big_font, title, (panel.centerx, panel.top + 70), color)
        draw_text(self.frame, self.small_font, subtitle, (panel.centerx, panel.top + 128), WHITE)

    def present(self):
        w, h = self.window.get_size()
        fw, fh = self.frame.get_size()
        scale = min(w / fw, h / fh)
        size = (max(1, int(fw * scale)), max(1, int(fh * scale)))
        x = (w - size[0]) // 2
        y = (h - size[1]) // 2
        self.window.fill(BLACK)
        self.window.blit(pygame.transform.scale(self.frame, size), (x, y))


if __name__ == "__main__":
    Game().run()
