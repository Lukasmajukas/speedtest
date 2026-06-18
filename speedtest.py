#!/usr/bin/env python3
"""SpeedTest — Colorful macOS Network Performance Analyzer"""

import sys
import time
import threading
import math


def ensure_deps():
    import subprocess, importlib
    needed = []
    for pkg, imp in [("speedtest-cli", "speedtest"), ("rich", "rich")]:
        try:
            importlib.import_module(imp)
        except ImportError:
            needed.append(pkg)
    if needed:
        print(f"Installing {', '.join(needed)} …")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install"] + needed + ["-q"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

ensure_deps()

from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.text import Text
from rich.table import Table
from rich.align import Align
from rich import box
from rich.layout import Layout
import speedtest as _st

console = Console()

# ── State ──────────────────────────────────────────────────────────────
class State:
    def __init__(self):
        self.lock     = threading.Lock()
        self.phase    = "init"
        self.ping     = None
        self.download = None
        self.upload   = None
        self.server   = None
        self.error    = None

state = State()

# ── Color helpers ───────────────────────────────────────────────────────
def ping_color(ms):
    if ms is None: return "bright_black"
    if ms < 15:  return "bright_green"
    if ms < 40:  return "green"
    if ms < 80:  return "yellow"
    if ms < 150: return "orange3"
    return "red"

def speed_color(mbps):
    if mbps is None: return "bright_black"
    if mbps < 5:   return "red"
    if mbps < 25:  return "orange3"
    if mbps < 100: return "yellow"
    if mbps < 500: return "green"
    return "bright_green"

def ping_label(ms):
    if ms is None: return ""
    if ms < 15:  return "Excellent ✦"
    if ms < 40:  return "Good ✓"
    if ms < 80:  return "Average"
    if ms < 150: return "Poor"
    return "Bad ✗"

def speed_label(mbps):
    if mbps is None: return ""
    if mbps < 5:   return "Very Slow"
    if mbps < 25:  return "Slow"
    if mbps < 100: return "Good ✓"
    if mbps < 500: return "Fast ✦"
    return "Blazing ✦✦"

# ── Animation helpers ───────────────────────────────────────────────────
WAVE  = "▁▂▃▄▅▆▇█▇▆▅▄▃▂▁"
SPIN  = "⣾⣽⣻⢿⡿⣟⣯⣷"
SPARKS = "✦✧⋆·"

GRAD_COLORS = [
    "bright_blue", "blue", "bright_cyan",
    "cyan", "bright_magenta", "magenta", "bright_blue",
]
BAR_COLORS = ["bright_cyan", "bright_green", "bright_yellow"]

def scrolling_wave(frame: int, width: int) -> Text:
    """Rainbow scrolling wave bar."""
    t = Text(justify="center")
    for i in range(width):
        ch    = WAVE[(frame * 2 + i * 3) % len(WAVE)]
        color = GRAD_COLORS[(i * len(GRAD_COLORS) // max(width, 1)) % len(GRAD_COLORS)]
        t.append(ch, style=color)
    return t

def gradient_bar(ratio: float, width: int = 26) -> Text:
    """Filled progress bar with color gradient."""
    filled = int(min(max(ratio, 0.0), 1.0) * width)
    t = Text()
    for i in range(filled):
        color = BAR_COLORS[i * len(BAR_COLORS) // max(filled, 1)]
        t.append("█", style=color)
    t.append("░" * (width - filled), style="bright_black")
    return t

def pulse_bar(frame: int, width: int = 26) -> Text:
    """Pulsing bar used while a measurement is in progress."""
    ratio = 0.25 + 0.55 * (math.sin(frame * 0.22) + 1) / 2
    return gradient_bar(ratio, width)

def ping_bar(ms, max_ms: int = 200, width: int = 26) -> Text:
    """Low ping → full bar (inverted)."""
    if ms is None:
        return Text("─" * width, style="bright_black")
    ratio = max(0.0, 1.0 - ms / max_ms)
    color = ping_color(ms)
    filled = int(ratio * width)
    t = Text()
    t.append("█" * filled, style=color)
    t.append("░" * (width - filled), style="bright_black")
    return t

def speed_bar(mbps, max_mbps: int = 1000, width: int = 26,
              animating: bool = False, frame: int = 0) -> Text:
    if animating:
        return pulse_bar(frame, width)
    if mbps is None:
        return Text("─" * width, style="bright_black")
    return gradient_bar(mbps / max_mbps, width)

# ── Render ──────────────────────────────────────────────────────────────
def make_header(frame: int) -> Panel:
    title = Text(justify="center")
    palette = ["bright_cyan","cyan","bright_blue","blue","bright_magenta","magenta"]
    for i, ch in enumerate("⚡ SPEEDTEST ⚡"):
        title.append(ch, style=f"bold {palette[(i + frame // 5) % len(palette)]}")
    grid = Table.grid()
    grid.add_column(justify="center")
    grid.add_row(title)
    grid.add_row(scrolling_wave(frame, width=max(console.width - 6, 20)))
    return Panel(Align.center(grid), border_style="bright_blue", padding=(0, 1))


def make_server(server) -> Panel:
    if server is None:
        txt = Text.from_markup(f"[bright_black]{SPIN[0]} Connecting…[/bright_black]",
                               justify="center")
        return Panel(Align.center(txt),
                     title="[bold bright_blue]🌐  Server[/bold bright_blue]",
                     border_style="blue dim", padding=(0, 1))

    grid = Table.grid(padding=(0, 2))
    grid.add_column(justify="right",  style="dim white")
    grid.add_column(justify="left")
    grid.add_row("🌐 Provider",
                 Text(server.get("sponsor", "?"), style="bold bright_cyan"))
    grid.add_row("📍 Location",
                 Text(f"{server.get('name','?')}, {server.get('country','?')}",
                      style="bright_white"))
    grid.add_row("🔗 Host",
                 Text(server.get("host", "?"), style="bright_blue"))
    grid.add_row("📡 Distance",
                 Text(f"{server.get('d', 0):.0f} km", style="bright_white"))
    return Panel(Align.center(grid),
                 title="[bold bright_blue]🌐  Server[/bold bright_blue]",
                 border_style="blue", padding=(0, 1))


def make_metric(title: str, icon: str, value, unit: str,
                label: str, bar: Text, color: str,
                active: bool, frame: int) -> Panel:
    spin = f"{SPIN[frame % len(SPIN)]} " if active else ""

    val_text = Text(justify="center")
    if value is not None:
        val_text.append(f"{value:.1f}", style=f"bold {color}")
        val_text.append(f" {unit}",     style=f"dim {color}")
    else:
        val_text.append("  —",  style="bright_black bold")
        val_text.append(f" {unit}", style="bright_black dim")

    status_text = Text(justify="center")
    if active:
        status_text.append(f"{spin}measuring…", style=f"dim {color}")
    elif label:
        status_text.append(label, style=f"dim {color}")

    content = Table.grid()
    content.add_column(justify="center")
    content.add_row(Align.center(val_text))
    content.add_row(Align.center(bar))
    content.add_row(Align.center(status_text))

    border = f"bold {color}" if active else color
    return Panel(content,
                 title=f"[bold {color}]{icon}  {title}[/bold {color}]",
                 border_style=border,
                 padding=(1, 2))


def make_status(phase: str, error, frame: int) -> Panel:
    info = {
        "init":     ("Initializing",       "bright_black"),
        "server":   ("Finding best server", "bright_blue"),
        "ping":     ("Measuring ping",      "bright_yellow"),
        "download": ("Measuring download",  "bright_cyan"),
        "upload":   ("Measuring upload",    "bright_magenta"),
        "done":     ("Complete  ✓",         "bright_green"),
        "error":    (f"Error — {error}",    "bright_red"),
    }
    label, color = info.get(phase, ("Working…", "white"))
    spin = SPIN[frame % len(SPIN)] + "  " if phase not in ("done", "error") else ""
    txt = Text.from_markup(f"[{color}]{spin}{label}[/{color}]", justify="center")
    return Panel(Align.center(txt), border_style="bright_black", padding=(0, 0))


def render(frame: int) -> Layout:
    with state.lock:
        phase    = state.phase
        ping     = state.ping
        download = state.download
        upload   = state.upload
        server   = state.server
        error    = state.error

    # Build panels
    header_p = make_header(frame)
    server_p = make_server(server)

    ping_p = make_metric(
        "PING", "🏓", ping, "ms",
        ping_label(ping),
        ping_bar(ping) if phase != "ping" else pulse_bar(frame),
        ping_color(ping),
        phase == "ping", frame,
    )
    dl_p = make_metric(
        "DOWNLOAD", "⬇", download, "Mbps",
        speed_label(download),
        speed_bar(download, animating=(phase == "download"), frame=frame),
        speed_color(download),
        phase == "download", frame,
    )
    ul_p = make_metric(
        "UPLOAD", "⬆", upload, "Mbps",
        speed_label(upload),
        speed_bar(upload, animating=(phase == "upload"), frame=frame),
        speed_color(upload),
        phase == "upload", frame,
    )
    status_p = make_status(phase, error, frame)

    # Assemble layout
    root = Layout()
    root.split_column(
        Layout(name="header",  size=4),
        Layout(name="server",  size=7),
        Layout(name="metrics", size=10),
        Layout(name="status",  size=3),
    )
    root["metrics"].split_row(
        Layout(name="ping"),
        Layout(name="dl"),
        Layout(name="ul"),
    )
    root["header"].update(header_p)
    root["server"].update(server_p)
    root["metrics"]["ping"].update(ping_p)
    root["metrics"]["dl"].update(dl_p)
    root["metrics"]["ul"].update(ul_p)
    root["status"].update(status_p)
    return root


# ── Speed-test worker ───────────────────────────────────────────────────
def run_test():
    try:
        with state.lock:
            state.phase = "server"

        s = _st.Speedtest(secure=True)
        s.get_best_server()

        srv = s.results.server
        with state.lock:
            state.server = srv
            state.ping   = srv.get("latency", 0)
            state.phase  = "download"

        dl = s.download()
        with state.lock:
            state.download = dl / 1e6
            state.phase    = "upload"

        ul = s.upload()
        with state.lock:
            state.upload = ul / 1e6
            state.phase  = "done"

    except Exception as exc:
        with state.lock:
            state.error = str(exc)
            state.phase = "error"


# ── Main ────────────────────────────────────────────────────────────────
def main():
    threading.Thread(target=run_test, daemon=True).start()

    frame = 0
    with Live(render(0), console=console, refresh_per_second=20,
              screen=True, vertical_overflow="visible") as live:
        while True:
            live.update(render(frame))
            frame += 1
            time.sleep(1 / 20)

            with state.lock:
                done = state.phase in ("done", "error")

            if done:
                live.update(render(frame))
                time.sleep(3.5)
                break

    # ── Final summary ───────────────────────────────────────────────────
    with state.lock:
        p, dl, ul = state.ping, state.download, state.upload
        phase, error = state.phase, state.error

    console.print()
    if phase == "done":
        console.rule("[bold bright_green]Results[/bold bright_green]")
        console.print(
            f"  🏓 Ping      "
            f"[{ping_color(p)} bold]{p:.1f} ms[/{ping_color(p)} bold]"
            f"  [dim]{ping_label(p)}[/dim]"
        )
        console.print(
            f"  ⬇  Download  "
            f"[{speed_color(dl)} bold]{dl:.2f} Mbps[/{speed_color(dl)} bold]"
            f"  [dim]{speed_label(dl)}[/dim]"
        )
        console.print(
            f"  ⬆  Upload    "
            f"[{speed_color(ul)} bold]{ul:.2f} Mbps[/{speed_color(ul)} bold]"
            f"  [dim]{speed_label(ul)}[/dim]"
        )
        console.print()
    else:
        console.print(f"[bright_red]✗ {error}[/bright_red]")


if __name__ == "__main__":
    main()
