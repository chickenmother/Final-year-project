"""Rendering for the task-based game core."""
import io
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame
from PIL import Image

IMG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "images")

if not pygame.display.get_init():
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
if pygame.display.get_surface() is None:
    pygame.display.set_mode((1, 1))


def _load(name, fallback_size, fallback_color):
    path = os.path.join(IMG_DIR, name)
    try:
        return pygame.image.load(path).convert()
    except Exception:
        surf = pygame.Surface(fallback_size)
        surf.fill(fallback_color)
        return surf


_BG = _load("background.png", (1600, 900), (10, 12, 24))
_PLAYER = _load("player.jpg", (48, 48), (80, 200, 120))
_ROCK = _load("rock.png", (64, 64), (120, 110, 100))
_BULLET = _load("bullet.png", (8, 16), (255, 230, 80))

_frames = {}
_rock_cache = {}
_bg_cache = {}
_player_cache = {}

# WS5 "render load": draw the scene N times per frame. The pixels are identical
# (every layer is opaque and redrawn at the same position), so only the raster
# work changes - which is exactly what a heavier renderer costs and what a
# codec-based pipeline never pays on the client.  Default 1 = the shipped game;
# a plan can raise it per run (``render_overdraw``), and Y forwards the value to
# End Z because in client_render D runs there.
_OVERDRAW = max(1, min(64, int(os.environ.get("FYP_RENDER_OVERDRAW", "1") or 1)))
# WS6 "render at the delivery size": draw the scene straight into the frame the
# encoder wants instead of rendering at the world size and resizing. The resize
# costs 2.7 ms (scale) to 5.4 ms (smoothscale) at 1920x1080 on this rig, and it
# also blurs the frame it produces, so it is worth asking what a native-size
# renderer costs. Off by default: the shipped behaviour is unchanged.
_NATIVE = os.environ.get("FYP_RENDER_NATIVE") == "1"
_RENDERER = os.environ.get("FYP_RENDERER", "cpu").strip().lower()
if _RENDERER not in ("cpu", "gpu"):
    _RENDERER = "cpu"
_GPU_FALLBACK_WARNED = False
_GPU_FAILED = False


def renderer_mode():
    """Active renderer backend (``"cpu"`` or ``"gpu"``)."""
    return _RENDERER


def set_renderer(mode):
    """Switch renderer backend between ``"cpu"`` and ``"gpu"``. Returns applied mode."""
    global _RENDERER, _GPU_FALLBACK_WARNED, _GPU_FAILED
    norm = str(mode or "cpu").strip().lower()
    _RENDERER = "gpu" if norm == "gpu" else "cpu"
    _GPU_FALLBACK_WARNED = False
    _GPU_FAILED = False
    return _RENDERER


def set_overdraw(n):
    """Set the per-frame overdraw factor (1 = normal). Returns the applied value."""
    global _OVERDRAW
    try:
        value = int(n)
    except (TypeError, ValueError):
        value = 1
    _OVERDRAW = max(1, min(64, value))
    return _OVERDRAW


def overdraw():
    """The overdraw factor in force in this process."""
    return _OVERDRAW


def _frame(world_w, world_h):
    key = (world_w, world_h)
    if key not in _frames:
        _frames[key] = pygame.Surface((world_w, world_h))
    return _frames[key]


def _background(world_w, world_h):
    key = (world_w, world_h)
    surf = _bg_cache.get(key)
    if surf is None:
        surf = pygame.transform.smoothscale(_BG, key)
        _bg_cache[key] = surf
    return surf


def _player(size):
    key = tuple(size)
    surf = _player_cache.get(key)
    if surf is None:
        surf = pygame.transform.smoothscale(_PLAYER, key)
        _player_cache[key] = surf
    return surf


def _rock(w):
    w = max(1, int(w))
    surf = _rock_cache.get(w)
    if surf is None:
        surf = pygame.transform.scale(_ROCK, (w, w))
        _rock_cache[w] = surf
    return surf


def _hp_bar(surf, rect, hp, max_hp, color=(80, 220, 120), scale=1.0):
    if max_hp <= 0:
        return
    width = max(1, rect.width)
    h = max(1, int(round(4 * scale)))
    x, y = rect.left, rect.top - int(round(7 * scale))
    pygame.draw.rect(surf, (40, 40, 40), (x, y, width, h))
    frac = max(0.0, min(1.0, hp / max_hp))
    pygame.draw.rect(surf, color, (x, y, int(width * frac), h))


def render_surface(game, size, smooth=True):
    global _GPU_FALLBACK_WARNED, _GPU_FAILED
    if _RENDERER == "gpu" and not _GPU_FAILED:
        try:
            from . import render_gpu

            return render_gpu.render_gpu_surface(game, size, overdraw=_OVERDRAW)
        except Exception as exc:
            _GPU_FAILED = True
            if not _GPU_FALLBACK_WARNED:
                print(f"[render] GPU renderer failed ({exc!r}); falling back to CPU Pygame")
                _GPU_FALLBACK_WARNED = True

    world_w, world_h = game.workload.width, game.workload.height
    # Native mode draws into the delivery-sized frame with every coordinate scaled:
    # same scene, same entity counts, no resize afterwards.
    native = _NATIVE and tuple(size) != (world_w, world_h)
    if native:
        width, height = int(size[0]), int(size[1])
        sx, sy = width / float(world_w), height / float(world_h)
    else:
        width, height, sx, sy = world_w, world_h, 1.0, 1.0
    frame = _frame(width, height)
    frame.fill((0, 0, 0))

    def box(rect):
        """The same rectangle in frame coordinates (identity when not native)."""
        if sx == 1.0 and sy == 1.0:
            return rect
        return pygame.Rect(int(rect.x * sx), int(rect.y * sy),
                           max(1, int(rect.w * sx)), max(1, int(rect.h * sy)))

    # WS5: the loop body is the scene; repeating it redraws the same pixels at
    # the same places, so the frame is unchanged while the raster cost scales -
    # the "heavier renderer" axis with the simulation held constant.
    for _ in range(_OVERDRAW):
        frame.blit(_background(width, height), (0, 0))

        for obstacle in game.obstacles:
            frame.blit(_rock(max(1, int(obstacle.rect.width * sx))), box(obstacle.rect))

        for bot in game.bots:
            rect = box(bot.rect)
            pygame.draw.rect(frame, (210, 90, 70), rect)
            pygame.draw.rect(frame, (255, 210, 120), rect, 2)
            _hp_bar(frame, rect, bot.hp, bot.max_hp, (230, 90, 90), scale=sy)

        frame.blit(_player((max(1, int(game.player.rect.w * sx)),
                            max(1, int(game.player.rect.h * sy)))), box(game.player.rect))
        _hp_bar(frame, box(game.player.rect), game.player.hp, game.player.max_hp,
                scale=sy)

        for bullet in game.bullets:
            pygame.draw.rect(frame, (255, 225, 90), box(bullet.rect))

        for p in game.effects.particles:
            pygame.draw.circle(frame, p.color, (int(p.x * sx), int(p.y * sy)),
                               max(1, int(p.radius * sx)))

    if native or tuple(size) == (world_w, world_h):
        return frame
    scaler = pygame.transform.smoothscale if smooth else pygame.transform.scale
    return scaler(frame, size)


def to_image(surface):
    return Image.frombytes("RGB", surface.get_size(), pygame.image.tobytes(surface, "RGB"))


def render_image(game, size, smooth=True):
    return to_image(render_surface(game, size, smooth))


def render_jpeg(game, size, quality, smooth=True):
    buf = io.BytesIO()
    render_image(game, size, smooth).save(buf, "JPEG", quality=int(quality))
    return buf.getvalue()
