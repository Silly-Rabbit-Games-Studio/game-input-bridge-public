"""Reflex mode: a short, bounded loop that reacts every frame between decisions.

The assistant picks a goal; this loop follows one colour and notices a still
view, up to 60 times a second, for at most MAX_REFLEX_MS. It does not
recognise objects or plan. Capture, input and timing are passed in, so the
loop is the same on Windows and Linux and can be tested with a simulated game.
"""

from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image, ImageChops, ImageStat

MAX_REFLEX_MS = 2000
MAX_REFLEX_HZ = 60
MAX_TURN_PER_FRAME = 60
MAX_TURN_PER_GOAL = 2400  # per axis; each frame stays capped at MAX_TURN_PER_FRAME
LOST_AFTER_S = 0.25
STILL_AFTER_S = 0.25
STILL_CHANGED_PERCENT = 0.5   # under this share of changed pixels counts as still
PIXEL_CHANGE_LEVEL = 12        # a pixel counts as changed above this step in any colour channel
ANALYSIS_WIDTH = 160
MIN_TARGET_PIXELS = 2
COLOR_FOLLOW_RATE = 0.3        # share of the matched pixels' colour taken into the reference per frame
MAX_COLOR_DRIFT = 2            # the reference stays within this many tolerances of the picked colour
AUTO_GAIN_DOWN = 0.7           # after repeated centre crossings (overshoot)
AUTO_GAIN_UP = 1.25            # when the target stays off-centre without crossing
AUTO_GAIN_WAIT_S = 0.3         # off-centre this long with no crossing before raising
MIN_GAIN, MAX_GAIN = 0.05, 2.0


def reduce_frame(frame: Image.Image) -> Image.Image:
    """Small copy for fast analysis; colours are kept, detail is not needed."""
    height = max(1, round(frame.height * ANALYSIS_WIDTH / frame.width))
    return frame.convert("RGB").resize((ANALYSIS_WIDTH, height), Image.NEAREST)


def sample_color(frame: Image.Image, x: int, y: int, radius: int = 2) -> tuple[int, int, int]:
    """Median colour of a small patch, so one stray pixel does not decide the target."""
    left, top = max(0, x - radius), max(0, y - radius)
    patch = frame.convert("RGB").crop((left, top, min(frame.width, x + radius + 1),
                                       min(frame.height, y + radius + 1)))
    stat = ImageStat.Stat(patch)
    return tuple(int(value) for value in stat.median)


def largest_channel(difference: Image.Image) -> Image.Image:
    red, green, blue = difference.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def color_mask(small: Image.Image, color, tolerance: int) -> Image.Image:
    """White where every channel is within tolerance of color."""
    color = tuple(round(value) for value in color)
    difference = ImageChops.difference(small, Image.new("RGB", small.size, color))
    return largest_channel(difference).point(lambda value: 255 if value <= tolerance else 0)


def matched_color(small: Image.Image, color, tolerance: int):
    """Average colour of the pixels that matched, or None when too few matched."""
    mask = color_mask(small, color, tolerance)
    if mask.histogram()[255] < MIN_TARGET_PIXELS:
        return None
    return tuple(ImageStat.Stat(small, mask).mean)


def follow_color(reference, matched, picked, tolerance: int) -> tuple[float, float, float]:
    """Move the reference a little toward what matched, so glow or shading changes do
    not lose the target, but never further than MAX_COLOR_DRIFT tolerances from the
    colour that was picked, so it cannot wander onto something else."""
    limit = tolerance * MAX_COLOR_DRIFT
    return tuple(max(p - limit, min(p + limit, r + (m - r) * COLOR_FOLLOW_RATE))
                 for r, m, p in zip(reference, matched, picked))


def find_color(small: Image.Image, color, tolerance: int):
    """Return the target centre as offsets from -1 to 1 and its pixel count, or None."""
    mask = color_mask(small, color, tolerance)
    count = mask.histogram()[255]
    if count < MIN_TARGET_PIXELS:
        return None, count
    # Column and row averages give the centroid without a per-pixel Python loop.
    columns = list(mask.resize((mask.width, 1), Image.BOX).tobytes())
    rows = list(mask.resize((1, mask.height), Image.BOX).tobytes())
    cx = sum(index * value for index, value in enumerate(columns)) / sum(columns)
    cy = sum(index * value for index, value in enumerate(rows)) / sum(rows)
    return (cx / max(1, mask.width - 1) * 2 - 1, cy / max(1, mask.height - 1) * 2 - 1), count


def change_mask(previous: Image.Image, current: Image.Image) -> Image.Image:
    """Per pixel, the largest change in any colour channel, so a pure colour change
    at the same brightness counts too."""
    return largest_channel(ImageChops.difference(previous.convert("RGB"), current.convert("RGB")))


def changed_percent(previous: Image.Image, current: Image.Image) -> float:
    """Share of pixels whose colour changed noticeably, from 0 to 100.

    Counting changed pixels, not averaging the change, keeps a small moving part
    of the view (ground passing underfoot) from looking still.
    """
    histogram = change_mask(previous, current).histogram()
    return sum(histogram[PIXEL_CHANGE_LEVEL + 1:]) * 100 / max(1, sum(histogram))


def view_change(before: Image.Image, after: Image.Image) -> dict:
    """Compare two reduced views of the same size: the changed share and the box
    around the change as fractions of the view (left, top, right, bottom, 0 to 1)."""
    changes = change_mask(before, after)
    histogram = changes.histogram()
    percent = sum(histogram[PIXEL_CHANGE_LEVEL + 1:]) * 100 / max(1, sum(histogram))
    box = changes.point(lambda value: 255 if value > PIXEL_CHANGE_LEVEL else 0).getbbox()
    width, height = changes.size
    return {"changed_percent": round(percent, 2),
            "changed_box": None if box is None else [
                round(box[0] / width, 3), round(box[1] / height, 3),
                round(box[2] / width, 3), round(box[3] / height, 3)]}


@dataclass
class ReflexGoal:
    duration_ms: int
    mode: str = "camera"            # camera, pointer or none (no target)
    color: tuple[int, int, int] | None = None
    tolerance: int = 40
    gain: float = 0.3
    track_vertical: bool = True
    stop_when_still: bool = False
    auto_gain: bool = False         # adjust gain during the goal from overshoot or lag
    checkpoints: tuple = ()


@dataclass
class ReflexReport:
    stop_reason: str = "time"
    frames: int = 0
    reached: int = 0
    seen: int = 0
    elapsed_s: float = 0.0
    active_s: float = 0.0
    final_offset: list | None = None
    crossings: int = 0
    camera_total: list = field(default_factory=lambda: [0, 0])
    final_gain: float | None = None
    gain_changes: int = 0
    final_color: list | None = None

    def gain_hint(self) -> str | None:
        """Plain advice from what the goal saw; None when tracking looked steady."""
        if not self.frames or self.seen == 0:
            return None
        if self.crossings >= 4 or (self.seen / self.frames < 0.95 and self.crossings >= 2):
            return "lower: the target kept crossing the centre (overshoot)"
        if self.final_offset and max(abs(v) for v in self.final_offset) > 0.25 and self.crossings == 0:
            return "raise: the target stayed off-centre"
        return None

    def as_dict(self) -> dict:
        return {"stop_reason": self.stop_reason, "checkpoints_reached": self.reached, "frames": self.frames,
                "reaction_hz": round((self.frames - 1) / self.active_s, 1) if self.active_s else 0.0,
                "target_seen": round(self.seen / self.frames, 3) if self.frames else 0.0,
                "final_offset": self.final_offset, "camera_total": list(self.camera_total),
                "centre_crossings": self.crossings,
                "gain_hint": self.gain_hint(),
                "final_gain": self.final_gain, "gain_changes": self.gain_changes,
                "final_target_color": self.final_color,
                "elapsed_ms": round(self.elapsed_s * 1000, 1)}


def run_reflex(goal: ReflexGoal, *, grab: Callable[[], Image.Image], check: Callable[[], None],
               turn: Callable[[int, int], None], point: Callable[[float, float], None],
               now: Callable[[], float], sleep: Callable[[float], None]) -> ReflexReport:
    """Run one goal. check() raises to stop (focus or emergency stop); callers release keys."""
    report = ReflexReport()
    started = now()
    deadline = started + goal.duration_ms / 1000
    frame_time = 1 / MAX_REFLEX_HZ
    color = goal.color
    stable = 0
    last_seen = started
    history = deque()   # (time, reduced frame) covering the last STILL_AFTER_S
    first_frame = last_frame = None
    width = height = None
    gain = goal.gain
    reference = tuple(float(value) for value in goal.color) if goal.color is not None else None
    crossings_since_change = 0
    off_centre_since = None
    while True:
        frame_started = now()
        if frame_started >= deadline:
            report.stop_reason = "time"
            break
        check()
        first_frame = first_frame if first_frame is not None else frame_started
        last_frame = frame_started
        frame = grab()
        width = width or frame.width
        height = height or frame.height
        small = reduce_frame(frame)
        report.frames += 1
        if goal.color is not None:
            offset, _ = find_color(small, reference, goal.tolerance)
            if goal.checkpoints:
                centered = offset is not None and abs(offset[0]) <= .06 and (not goal.track_vertical or abs(offset[1]) <= .06)
                stable = stable+1 if centered else 0
                if stable == 2:
                    report.reached += 1
                    if report.reached > len(goal.checkpoints):
                        report.stop_reason = "checkpoints_complete"
                        break
                    color = goal.checkpoints[report.reached-1]
                    reference = color
                    stable = 0
                    last_seen = frame_started
                    offset = None
            if offset is None:
                if frame_started - last_seen >= LOST_AFTER_S:
                    report.stop_reason = "target_lost"
                    break
            else:
                report.seen += 1
                last_seen = frame_started
                crossed = report.final_offset is not None and any(
                    old * new < 0 and abs(new) > 0.02
                    for old, new in zip(report.final_offset, offset))
                if crossed:
                    report.crossings += 1
                    crossings_since_change += 1
                report.final_offset = [round(offset[0], 3), round(offset[1], 3)]
                matched = matched_color(small, reference, goal.tolerance)
                if matched is not None:
                    reference = follow_color(reference, matched, color, goal.tolerance)
                if goal.auto_gain and goal.mode == "camera":
                    # Damped self-tuning: back off after overshoot, push when sluggish.
                    if crossings_since_change >= 2:
                        gain = max(MIN_GAIN, gain * AUTO_GAIN_DOWN)
                        report.gain_changes += 1
                        crossings_since_change = 0
                        off_centre_since = None
                    elif max(abs(v) for v in offset) > 0.25 and not crossed and report.crossings == 0:
                        if off_centre_since is None:
                            off_centre_since = frame_started
                        elif frame_started - off_centre_since >= AUTO_GAIN_WAIT_S:
                            gain = min(MAX_GAIN, gain * AUTO_GAIN_UP)
                            report.gain_changes += 1
                            off_centre_since = frame_started
                    else:
                        off_centre_since = None
                if goal.mode == "camera":
                    # Offsets are fractions of half the view on each axis; scale each
                    # by its own half-size so up/down matches left/right.
                    dx = round(gain * offset[0] * width / 2)
                    dy = round(gain * offset[1] * height / 2) if goal.track_vertical else 0
                    dx = max(-MAX_TURN_PER_FRAME, min(MAX_TURN_PER_FRAME, dx))
                    dy = max(-MAX_TURN_PER_FRAME, min(MAX_TURN_PER_FRAME, dy))
                    if (abs(report.camera_total[0] + dx) > MAX_TURN_PER_GOAL
                            or abs(report.camera_total[1] + dy) > MAX_TURN_PER_GOAL):
                        report.stop_reason = "camera_limit"
                        break
                    if dx or dy:
                        turn(dx, dy)
                        report.camera_total[0] += dx
                        report.camera_total[1] += dy
                elif goal.mode == "pointer":
                    point(offset[0], offset[1])
        if goal.stop_when_still:
            # Compare with the view a quarter second ago, so slow steady motion
            # (small per-frame change) still counts as moving.
            history.append((frame_started, small))
            while len(history) > 1 and frame_started - history[1][0] >= STILL_AFTER_S:
                history.popleft()
            oldest_time, oldest = history[0]
            if (frame_started - oldest_time >= STILL_AFTER_S
                    and changed_percent(oldest, small) < STILL_CHANGED_PERCENT):
                report.stop_reason = "still"
                break
        remaining = frame_started + frame_time - now()
        if remaining > 0:
            sleep(remaining)
    report.elapsed_s = now() - started
    report.final_gain = round(gain, 3)
    if reference is not None:
        report.final_color = [round(value) for value in reference]
    if first_frame is not None and last_frame is not None:
        report.active_s = last_frame - first_frame
    return report
