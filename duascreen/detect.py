"""Monitor detection (read-only hyprctl) and the preview commands."""

import json
import shutil
import subprocess
from dataclasses import dataclass

PX_PER_MM_ESTIMATE = 3.78  # ~96 dpi


class DetectError(RuntimeError):
    pass


def normalize_description(description, make="", model="", serial=""):
    """Return 'make model' with any trailing serial removed."""
    make, model, serial = (make or "").strip(), (model or "").strip(), (serial or "").strip()
    if make and model:
        return "%s %s" % (make, model)
    desc = (description or "").strip()
    if serial and desc.endswith(serial) and len(desc) > len(serial):
        return desc[: -len(serial)].strip()
    parts = desc.split()
    if len(parts) >= 3 and any(c.isdigit() for c in parts[-1]):
        return " ".join(parts[:-1])
    return desc


@dataclass
class Monitor:
    name: str
    description: str
    make: str
    model: str
    serial: str
    width: int
    height: int
    x: int
    y: int
    scale: float
    physical_width: int
    physical_height: int
    transform: int = 0

    @property
    def rotated(self):
        """True for 90/270 degree transforms (1, 3, 5, 7)."""
        return self.transform in (1, 3, 5, 7)

    @property
    def label(self):
        """Stored description: 'make model', serial removed."""
        return normalize_description(self.description, self.make, self.model, self.serial)

    def size_mm(self):
        """Return (width_mm, height_mm, estimated), as seen after rotation."""
        if self.physical_width > 0 and self.physical_height > 0:
            w, h, est = float(self.physical_width), float(self.physical_height), False
        else:
            w = round(self.width / PX_PER_MM_ESTIMATE, 1)
            h = round(self.height / PX_PER_MM_ESTIMATE, 1)
            est = True
        if self.rotated:
            w, h = h, w
        return w, h, est

    @property
    def px_per_mm(self):
        pw = self.physical_width if self.physical_width > 0 else self.width / PX_PER_MM_ESTIMATE
        return self.width / pw if pw else 0.0

    def to_dict(self):
        w, h, est = self.size_mm()
        return {
            "name": self.name,
            "description": self.label,
            "rotated": self.rotated,
            "width_px": self.width,
            "height_px": self.height,
            "width_mm": w,
            "height_mm": h,
            "estimated": est,
            "px_per_mm": round(self.px_per_mm, 3),
        }


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _float(v, default=1.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def parse_monitors(data):
    """Parse the decoded JSON of `hyprctl monitors -j`; sorted left to right."""
    if not isinstance(data, list):
        raise DetectError("unexpected hyprctl output (not a list)")
    out = []
    for m in data:
        if not isinstance(m, dict) or not m.get("name") or m.get("disabled"):
            continue
        out.append(
            Monitor(
                name=str(m["name"]),
                description=str(m.get("description") or m["name"]),
                make=str(m.get("make") or ""),
                model=str(m.get("model") or ""),
                serial=str(m.get("serial") or ""),
                width=_int(m.get("width")),
                height=_int(m.get("height")),
                x=_int(m.get("x")),
                y=_int(m.get("y")),
                scale=_float(m.get("scale")),
                physical_width=_int(m.get("physicalWidth")),
                physical_height=_int(m.get("physicalHeight")),
                transform=_int(m.get("transform")),
            )
        )
    out.sort(key=lambda mo: (mo.x, mo.name))
    return out


def detect_monitors():
    """Run read-only `hyprctl monitors -j`."""
    if shutil.which("hyprctl") is None:
        raise DetectError("hyprctl not found (is Hyprland installed?)")
    try:
        proc = subprocess.run(
            ["hyprctl", "monitors", "-j"],
            capture_output=True, text=True, errors="replace", timeout=10,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise DetectError("hyprctl failed: %s" % e)
    if proc.returncode != 0:
        raise DetectError("hyprctl failed: %s" % (proc.stderr.strip() or proc.returncode))
    try:
        return parse_monitors(json.loads(proc.stdout))
    except (ValueError, RecursionError) as e:
        raise DetectError("could not parse hyprctl output: %s" % e)


def run_preview(stop=False):
    """Start or hide the Omarchy screensaver preview. Returns (ok, message)."""
    if shutil.which("omarchy-shell") is None:
        return False, "omarchy-shell not found: preview needs the Omarchy shell"
    action = "hidePreview" if stop else "previewScreensaver"
    try:
        proc = subprocess.run(
            ["omarchy-shell", "lock", action],
            capture_output=True, text=True, errors="replace", timeout=15,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return False, "omarchy-shell failed: %s" % e
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        return False, "omarchy-shell lock %s failed: %s" % (action, err or proc.returncode)
    return True, "preview stopped" if stop else "preview started (press P to stop)"
