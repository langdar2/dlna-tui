from __future__ import annotations

from textual.reactive import reactive
from textual.widgets import Static

from dlna.renderer import RendererState


def _fmt(seconds: float) -> str:
    total = max(0, int(seconds))          # Kommazahl abschneiden, negatives klemmen auf 0
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"     # ab 1 Stunde: h:mm:ss
    return f"{m}:{s:02d}"                 # darunter: m:ss


def _fmt_long(seconds: float) -> str:
    total = max(0, int(seconds))              # Kommazahl abschneiden, negatives klemmen auf 0
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"             # immer h:mm:ss


class NowPlaying(Static):
    st: reactive[RendererState | None] = reactive(None)

    def render(self) -> str:
        if not self.st or not self.st.title:
            return "— nichts spielt —"
        s = self.st
        line = (f"▶ {s.title}   {_fmt(s.position)}/{_fmt(s.duration)}   "
                f"vol {int(s.volume * 100)}%   [{s.transport_state}]")
        return f"{line}\n{s.info}" if s.info else line
