"""Opt-in, local-only observation pairs. Never inject input or replay a lesson."""
import inspect
import io
import json
import math
import re
import time
import uuid
from functools import wraps
from pathlib import Path

from PIL import Image, ImageChops


class LearningMode:
    def __init__(self, root, clock=time.monotonic):
        self.root = Path(root)
        self.clock = clock
        self.session = None
        self.rows = []
        self.pending = None
        self.error = None

    def stop(self, reason=None):
        self.session = self.pending = None
        self.error = reason

    def start(self, game, objective, window, limit):
        if self.session:
            raise ValueError("Stop the current lesson first.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{2,63}", game):
            raise ValueError("Use a short game label.")
        if not objective.strip() or len(objective) > 160 or not 1 <= limit <= 100:
            raise ValueError("Use a short objective and a limit of 1 to 100.")
        self.folder = self.root / uuid.uuid4().hex
        self.folder.mkdir(parents=True, exist_ok=False)
        self.rows = []
        self.error = None
        self.session = (window, self.clock() + 600, limit)
        self.game, self.objective = game, objective
        self.area_check = None

    def enabled(self):
        if self.session and self.clock() >= self.session[1]:
            self.stop("expired")
        return self.session is not None

    def status(self):
        active = self.enabled()
        rows = self.rows
        labeled = [r for r in rows if r["outcome"] != "unknown"]
        success = sum(r["outcome"] == "success" for r in labeled)
        return dict(active=active, reason=self.error, pairs=len(rows), calibration=self.calibration(),
                    session_id=self.folder.name if hasattr(self, "folder") else None,
                    demonstration_pending=self.pending is not None,
                    reviewed=len(labeled), successes=success,
                    success_percent=round(100*success/len(labeled), 1) if labeled else None,
                    mean_ms=round(sum(r["elapsed_ms"] for r in rows)/len(rows), 1) if rows else None,
                    possible_stalls=sum(r["possible_stall"] for r in rows),
                    latest=rows[-1] if rows else None)

    def frame(self, capture):
        if not self.enabled():
            raise ValueError("Learning Mode is off.")
        try:
            data = capture(self.session[0])
            with Image.open(io.BytesIO(data)) as source:
                frame = source.convert("RGB")
            frame.thumbnail((480, 320))
            # Exclude the usual chat / coordinate area and lower HUD.
            frame.paste("black", (0, 0, frame.width, frame.height//3))
            frame.paste("black", (0, frame.height*4//5, frame.width, frame.height))
            return frame
        except Exception:
            self.stop("capture or focus changed")
            raise

    def write(self, row):
        target = self.folder / ("%03d.json" % row["id"])
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(row, indent=2, allow_nan=False), encoding="utf8")
        temp.replace(target)

    def save(self, before, after, actions, elapsed, source, completed, reason):
        if not self.enabled() or before.size != after.size:
            self.stop("expired or resized")
            return
        idx = len(self.rows)+1
        box = (0, before.height//3, before.width, before.height*4//5)
        diff = ImageChops.difference(before, after).crop(box).convert("L")
        pct = 100 * sum(diff.histogram()[14:]) / (diff.width*diff.height)
        moving = any(a.get("keys") for a in actions)
        mouse = sum(math.hypot(a.get("dx", 0), a.get("dy", 0)) for a in actions)
        row = dict(map_check=self.area_check, id=idx, game=self.game, objective=self.objective, source=source,
                   actions=actions, completed_steps=completed, stop_reason=reason,
                   elapsed_ms=round(elapsed*1000, 2), changed_percent=round(pct, 3),
                   possible_stall=bool(moving and pct < 1), outcome="unknown",
                   change_per_mouse_count=round(pct/mouse, 4) if mouse else None)
        for label, image in (("before", before), ("after", after)):
            row[label] = f"{idx:03d}-{label}.jpg"
            image.save(self.folder / row[label], quality=75)
        self.write(row)
        self.rows.append(row)
        if idx >= self.session[2]:
            self.stop("limit reached")

    def review(self, session_id, index, outcome, correction, area="", origin="", destination="", degrees=None):
        if (not self.rows or session_id != self.folder.name or not 1 <= index <= len(self.rows)
                or outcome not in ("success", "failure", "unknown") or len(correction) > 200):
            raise ValueError("Check the session, pair, outcome and short correction.")
        if any((area, origin, destination)) and not all(0 < len(v.strip()) <= 80 for v in (area, origin, destination)):
            raise ValueError("Use a world/area and both observed landmarks, or leave all three blank.")
        if degrees is not None and (type(degrees) not in (int,float) or not .01 <= abs(degrees) <= 180):
            raise ValueError("Enter a measured turn of 0.01 to 180 degrees.")
        check = self.rows[index-1].get("map_check")
        if area and (not check or check["area"] != area or check["state"] == "unchecked"):
            raise ValueError("Inspect and report this area before recording a route.")
        row = dict(self.rows[index-1], outcome=outcome, correction=correction,
                   area=area, origin=origin, destination=destination, degrees=degrees)
        self.write(row)
        self.rows[index-1] = row
        return row

    def demonstrate(self, action, capture):
        if action == "begin":
            if self.pending:
                raise ValueError("Finish the current demonstration first.")
            self.pending = (self.frame(capture), self.clock())
        elif self.pending and action in ("walk", "turn", "mine", "store", "jump", "interact"):
            before, started = self.pending
            self.pending = None
            self.save(before, self.frame(capture), [{"reported": action}],
                      self.clock()-started, "demonstration", 1, None)
        else:
            raise ValueError("Begin first, then supply a demonstration label.")
        return self.status()

    def observe(self, lock, capture):
        def decorate(fn):
            signature = inspect.signature(fn)

            @wraps(fn)
            def observed(*args, **kwargs):
                with lock:
                    if not self.enabled():
                        return fn(*args, **kwargs)
                    if self.pending:
                        raise ValueError("Finish the human demonstration or stop Learning Mode.")
                    opts = signature.bind(*args, **kwargs)
                    opts.apply_defaults()
                    request = opts.arguments
                    if request["expected_window"] != self.session[0][0]:
                        self.stop("different target")
                        raise ValueError("Learning target changed. No input sent.")
                    steps = request.get("steps") or [request]
                    before = self.frame(capture)
                    started = self.clock()
                    try:
                        result = fn(*args, **kwargs)
                    except Exception:
                        self.stop("action interrupted")
                        raise
                    elapsed = self.clock()-started
                    if result.isError:
                        self.stop("action failed")
                        return result
                    try:
                        meta = result.structuredContent or {}
                        count = meta.get("completed_steps", len(steps))
                        actions = []
                        for step in steps[:count]:
                            action = {k: step[k] for k in ("dx", "dy", "duration_ms", "sprint",
                                      "button", "click_ms", "slot", "settle_ms", "scroll")
                                      if step.get(k) is not None}
                            action["keys"] = [k for k in step.get("keys") or []
                                              if k in ("w","a","s","d","space","shift","ctrl")]
                            if step.get("tap") or step.get("tap_keys"):
                                action["tap"] = "redacted"
                            actions.append(action)
                        self.save(before, self.frame(capture), actions, elapsed, "bridge",
                                  count, meta.get("stop_reason"))
                    except Exception:
                        # Input may already have happened. Preserve its true result.
                        self.stop("pair not saved; inspect game before continuing")
                    return result
            return observed
        return decorate

    def routes(self, game, area, start):
        """Return recent reviewed observations, never raw inputs for replay."""
        found = []
        if self.root.is_dir():
            sessions = (p for p in self.root.iterdir() if re.fullmatch("[0-9a-f]{32}", p.name)
                        and p.is_dir() and not p.is_symlink())
            for directory in sorted(sessions, key=lambda p: p.stat().st_mtime, reverse=True)[:50]:
                for path in sorted(directory.glob("[0-9][0-9][0-9].json"), reverse=True):
                    try:
                        if path.is_symlink() or path.stat().st_size > 65536:
                            continue
                        row = json.loads(path.read_text(encoding="utf8"))
                        if (not isinstance(row, dict) or row.get("game") != game
                                or row.get("area") != area or not row.get("origin")
                                or not row.get("destination") or row.get("outcome") not in ("success","failure")
                                or (start and start != row["origin"])):
                            continue
                        found.append({k: row.get(k) for k in ("origin", "destination", "outcome", "map_check",
                                      "correction", "source", "elapsed_ms", "possible_stall")})
                        if len(found) >= 12:
                            return found
                    except (OSError, ValueError):
                        continue
        return found

    def inspect(self, area):
        self.area_check = {"area": area, "state": "unchecked"}
        self.checked_at = self.clock()

    def report(self, area, state, evidence):
        if (not self.enabled() or not self.area_check or self.area_check["area"] != area
                or self.clock()-self.checked_at > 60 or not 0 < len(evidence.strip()) <= 160
                or state not in ("visible", "partial", "empty", "unavailable", "unchecked")):
            raise ValueError("Inspect this area again and give a short observation.")
        self.area_check = dict(area=area, state=state, evidence=evidence)
        return dict(self.area_check, guidance=(
            "Compare the route and destination with visible landmarks." if state == "visible" else
            "Inspect the map menu, inventory and confirmed bindings first." if state == "unchecked" else
            "Map coverage incomplete. Use coordinates and short visible segments."))

    def calibration(self):
        """Suggest a scale only for repeated, measured horizontal camera turns."""
        from statistics import median
        samples = []
        for row in self.rows:
            if row["outcome"] != "success" or not row.get("degrees") or len(row["actions"]) != 1:
                continue
            a = row["actions"][0]
            if a.get("dx") and not (a.get("dy") or a.get("keys") or a.get("button") or a.get("tap")):
                samples.append(abs(row["degrees"] / a["dx"]))
        result = {"measured_turns": len(samples), "applied": False}
        if len(samples) >= 3:
            center = median(samples)
            if max(abs(x-center) for x in samples) <= center * .20:
                result["degrees_per_requested_unit"] = round(center, 5)
                result["suggested_units_for_5_degrees"] = max(1, round(5/center))
        return result
