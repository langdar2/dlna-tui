from __future__ import annotations

from textual.reactive import reactive
from textual.widgets import Static

from dlna.renderer import RendererState


def _fmt(seconds: int) -> str:
    seconds = int(seconds)
    if seconds >= 3600:
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        return f"{h}:{m:02d}:{s:02d}"
    m, s = divmod(seconds, 60)
    return f"{m}:{s:02d}"


class NowPlaying(Static):
    st: reactive[RendererState | None] = reactive(None)

    def render(self) -> str:
        if not self.st or not self.st.title:
            return "— nichts spielt —"
        s = self.st
        line = (f"▶ {s.title}   {_fmt(s.position)}/{_fmt(s.duration)}   "
                f"vol {int(s.volume * 100)}%   [{s.transport_state}]")
        return f"{line}\n{s.info}" if s.info else line
