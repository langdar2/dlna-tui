from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from async_upnp_client.profiles.dlna import DmrDevice, DmsDevice
try:
    from dlna.display import get_display
except ImportError:
    get_display = None

from rich.table import Table as RichTable
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Input, ListItem, ListView, Label, Static, Tree

from dlna.art import to_ansi
from dlna.crate import count_play, radio_tracks, rate, song_key
from dlna.vuio import handoff, media_ids
from dlna.discovery import build_device, discover
from dlna.length import mp4_seconds
from dlna.models import Container, Queue, Track
from dlna.renderer import Renderer
from dlna.server import MusicServer
from dlna.store import Store
from .widgets import NowPlaying

# Lokales Cache-Verzeichnis für Cover-Bilder. Angelegt erst beim ersten
# Schreiben, nicht beim Import -- sonst legt schon jeder Testlauf es an.
_COVER_CACHE = Path.home() / ".cache" / "dlna-tui" / "covers"
_MAX_COVER_CACHE_SIZE = 50  # Max number of cover files to keep

# Logger
log = logging.getLogger(__name__)


QUEUE_VIEW_MAX = 200  # queue rows to render; see _sync_queue_view

# When a play counts, after the Last.fm / ListenBrainz scrobble rule: half the
# track or 4 minutes, whichever is first, and tracks of 30s or less never
# count. The server sends no duration for m4a (measured: 0 of 228 mp4 tracks,
# all 583 flac), so those fall back to a flat 30s -- lenient for long tracks,
# but long enough that skipping past one does not score it.
PLAY_THRESHOLD_SECONDS = 30
PLAY_CAP_SECONDS = 240
MIN_SCORABLE_SECONDS = 30


def play_threshold(duration_s: int) -> int | None:
    """Seconds of listening that make a play; None if this track never counts."""
    if duration_s <= 0:
        return PLAY_THRESHOLD_SECONDS
    if duration_s <= MIN_SCORABLE_SECONDS:
        return None
    return min(PLAY_CAP_SECONDS, duration_s // 2)


class DlnaApp(App):
    CSS = "Tree { width: 50%; } ListView { width: 50%; } NowPlaying { height: 2; }"
    BINDINGS = [
        ("space", "toggle", "Play/Pause"),
        ("n", "next", "Next"),
        ("p", "prev", "Prev"),
        ("a", "enqueue", "Queue"),
        ("plus", "vol_up", "Vol+"),
        ("minus", "vol_down", "Vol-"),
        ("right", "seek_fwd", "Seek+"),
        ("left", "seek_back", "Seek-"),
        ("slash", "search", "Filter"),
        ("c", "crate_radio", "Radio"),
        ("f", "favorite", "Fav ★"),
        ("b", "ban", "Ban ✗"),
        ("x", "handoff", "An VuIO"),
        ("i", "info", "Info"),
        ("d", "devices", "Geräte"),
        ("question_mark", "help", "Hilfe"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self, store: Store, requester, event_handler,
                 srv_info=None, rnd_info=None):
        super().__init__()
        self.store = store
        self.requester = requester
        self.event_handler = event_handler
        self._srv_info = srv_info
        self._rnd_info = rnd_info
        self.server: MusicServer | None = None
        self.renderer: Renderer | None = None
        self.queue = Queue()
        self._node_obj: dict = {}  # ponytail: grows unbounded on re-search; prune if it matters
        self._last_state = ""
        self._marked = -1  # queue row currently showing the ▶ marker
        self._heard_seconds = 0  # how long the current track has been playing
        self._play_counted = False  # already reported to CrateMind
        self._playing_key = None  # (id, index) of the track the timer belongs to
        self._playing_track: Track | None = None
        self._length_asked: set = set()  # track ids whose length we already looked up
        self._tasks: set = set()  # keep create_task refs alive (else GC can cancel them)
        self._filter_node = None  # tree node being filtered in place; None = not filtering
        self._filter_cache: dict[str, list] = {}  # cid -> children (one browse per folder)
        self.radio = False  # CrateMind auto-continue: keep queueing similar tracks when it empties
        self._radio_busy = False  # guard against overlapping radio fetches
        self._queue_gen = 0  # bumped when the user replaces the queue; see _append_radio
        self.handed_off = False  # VuIO drives the playlist; we stop advancing
        self.radio_limit = int(os.environ.get("RADIO_LIMIT", "10"))  # tracks per radio fetch
        self._heard: set[str] = set()  # track ids already queued; radio skips them
        # Optional OLED. Not "self.display": Textual's App already has a
        # display property that is always True, which would bypass the check.
        self.pixel_display = None
        self._display_cover: tuple = (None, None)  # (track key, raw cover bytes)
        if get_display is not None:
            dev = get_display()
            if dev is not None and dev.is_available():
                self.pixel_display = dev

    def compose(self) -> ComposeResult:
        yield Header()
        yield Input(placeholder="/ Ordner filtern…", id="filter")
        with Horizontal():
            yield Tree("Server", id="browser")
            yield ListView(id="queue")
        yield NowPlaying(id="now")
        yield Footer()

    async def on_mount(self) -> None:
        if self._srv_info:
            await self.set_server(self._srv_info)
        if self._rnd_info:
            await self.set_renderer(self._rnd_info)
        self.query_one("#browser", Tree).focus()  # keys drive playback, not the filter box
        self.set_interval(1.0, self._poll)

    async def set_server(self, info) -> None:
        self.server = MusicServer(
            DmsDevice(await build_device(info, self.requester), self.event_handler))
        self._srv_info = info
        self.store.last_server = info.udn
        self.store.save()
        tree = self.query_one("#browser", Tree)
        tree.root.remove_children()
        self._node_obj.clear()
        self._filter_cache.clear()
        self._filter_node = None
        await self._load_children(tree.root, "0")
        tree.root.expand()
        self._update_subtitle()

    async def set_renderer(self, info) -> None:
        self.renderer = Renderer(
            DmrDevice(await build_device(info, self.requester), self.event_handler),
            on_error=lambda m: self.notify(m, severity="error"))
        self._rnd_info = info
        self.store.last_renderer = info.udn
        self.store.save()
        self._last_state = ""
        await self.renderer.subscribe(self._refresh_state)
        self._update_subtitle()

    def _update_subtitle(self) -> None:
        srv = self._srv_info.name if self._srv_info else "—"
        rnd = self._rnd_info.name if self._rnd_info else "—"
        # Queue length always; the radio badge only while radio is on, so the
        # icon never claims radio is running when it is not.
        n = len(self.queue.tracks)
        radio = f"  ({n} Titel)" if n else ""
        if self.radio:
            radio = f"  📻 Radio{' ⏳' if self._radio_busy else ''} ({n})"
        if self.handed_off:
            radio = "  ⇢ VuIO"
        self.sub_title = f"{srv} → {rnd}{radio}"

    async def _load_children(self, node, object_id: str) -> None:
        for obj in await self.server.browse(object_id):
            child = node.add(obj.title, allow_expand=isinstance(obj, Container))
            self._node_obj[child.id] = obj

    async def on_tree_node_expanded(self, event: Tree.NodeExpanded) -> None:
        obj = self._node_obj.get(event.node.id)
        if isinstance(obj, Container) and not event.node.children:
            await self._load_children(event.node, obj.id)

    async def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        obj = self._node_obj.get(event.node.id)
        if isinstance(obj, Track):
            if not self.renderer:
                self.notify("Kein Renderer gewählt (d)", severity="warning")
                return
            # Queue every track in the same folder/album, starting at this one, so
            # playback continues automatically. Use the real folder contents, not
            # the visible tree nodes, so a filter doesn't truncate the queue.
            cid = self._container_id_of(event.node.parent) if event.node.parent else "0"
            tracks = [t for t in await self._folder_items(cid) if isinstance(t, Track)]
            idx = next((i for i, t in enumerate(tracks) if t.id == obj.id), -1)
            if idx < 0:  # track not in that folder listing (e.g. root-level item)
                tracks, idx = [obj], 0
            self.queue = Queue(tracks, idx)
            self._queue_gen += 1  # strand any radio fetch still running for the old song
            self.handed_off = False  # we're driving again
            self.radio = False  # user picked a track; stop auto-continuing
            self._update_subtitle()
            await self.renderer.play(obj)  # start audio first; the pane can lag
            await self._sync_queue_view()

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _poll(self) -> None:
        # Interval tick: refresh cached position/volume, then redraw.
        if self.renderer:
            await self.renderer.update()
            self._tick_play_time()
        self._refresh_state()
        self._update_display()

    def _update_display(self) -> None:
        """Hand the playing track to the LED display without waiting for it.

        Bluetooth uploads take far longer than the one-second tick, so this
        only schedules the work; the display skips a tick while a previous
        upload is still running and sends nothing when the picture is the same.
        """
        if not self.pixel_display or not self.renderer or not self.queue.current():
            return
        track = self.queue.current()
        state = self.renderer.state()
        # Prefer the renderer's own seconds; Track.duration is DIDL's
        # "H:MM:SS" string, empty for m4a.
        total = state.duration or _hms_seconds(track.duration)
        self._spawn(self._push_display(track, state.position, total))

    async def _push_display(self, track: Track, position: float, total: float) -> None:
        key = (track.id, self.queue.index)
        cover = None
        if track.art_uri and self._display_cover[0] != key:
            try:  # best effort: no cover just means the plain tile
                cover = await asyncio.to_thread(_http_get, track.art_uri)
            except Exception:
                cover = b""
            self._display_cover = (key, cover)
        await self.pixel_display.update(key, track.title, track.artist,
                                        position, total, cover)

    def _tick_play_time(self) -> None:
        """Count listening time and report a play once it passes the threshold.

        Driven by the one-second poll rather than by position, which stalls at
        0 on streams whose duration VuIO reports as 0, and jumps on a seek.
        """
        self._note_track_change()
        if self.handed_off or self.renderer.state().transport_state != "PLAYING":
            return
        self._heard_seconds += 1
        track = self.queue.current()
        if not track or self._play_counted:
            return
        need = play_threshold(_hms_seconds(track.duration))
        if need is not None and self._heard_seconds >= need:
            self._play_counted = True  # set first: the report is slow and async
            self._spawn(self._report_play(track, skipped=False))

    def _ensure_length(self, track: Track | None) -> None:
        """Fill in a missing length from the file's own header, once per track.

        The server sends none for m4a and the renderer then reports none over
        UPnP either, even though it shows the right length itself. Setting it on
        the Track makes the title bar, the LED display and the play threshold
        all see the same number.
        """
        if (not track or track.duration or not track.media_url
                or track.id in self._length_asked):
            return
        self._length_asked.add(track.id)
        self._spawn(self._fetch_length(track))

    async def _fetch_length(self, track: Track) -> None:
        seconds = await asyncio.to_thread(mp4_seconds, track.media_url)
        if seconds > 0:
            track.duration = f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"

    def _note_track_change(self) -> None:
        """Restart the play timer when the current track changed, and report
        the one being left as skipped if it never reached the threshold.

        Hooked into the poll rather than into each play() call: advance, n/p,
        radio and picking from the tree all move the queue, and one place that
        notices the result cannot be forgotten at a new call site.
        """
        track = self.queue.current()
        now = (track.id, self.queue.index) if track else None
        if now == self._playing_key:
            return
        left = self._playing_track
        if (left and not self._play_counted and self._heard_seconds > 0
                and play_threshold(_hms_seconds(left.duration)) is not None):
            self._spawn(self._report_play(left, skipped=True))
        self._playing_key, self._playing_track = now, track
        self._heard_seconds = 0
        self._play_counted = False
        self._ensure_length(track)

    async def _report_play(self, track: Track, skipped: bool) -> None:
        try:
            await count_play(track.media_url, skipped, track.title,
                             track.artist, track.album)
        except Exception:
            pass  # ponytail: a lost playcount is not worth interrupting playback

    def _refresh_state(self) -> None:
        if not self.renderer:
            return
        st = self.renderer.state()
        # Many renderers don't echo media_title back via GENA; fall back to the
        # track we queued so "nichts spielt" doesn't show while audio plays.
        current = self.queue.current()
        if current:
            if not st.title:
                st.title = current.title
            st.info = current.info
            if not st.duration:  # renderer reports none for these streams
                st.duration = _hms_seconds(current.duration)
        self.query_one("#now", NowPlaying).st = st
        self._mark_current()  # every index change lands here, whoever caused it
        # Advance only on the PLAYING->STOPPED edge; level-triggering would skip
        # tracks while the renderer sits in STOPPED for several ticks before the
        # next one reports PLAYING.
        if (st.transport_state == "STOPPED" and self._last_state not in ("", "STOPPED")
                and not self.handed_off):  # VuIO advances its own playlist
            nxt = self.queue.advance()
            if nxt:
                self._spawn(self.renderer.play(nxt))
            elif self.radio and not self._radio_busy:
                self._spawn(self._radio_continue())  # queue ran dry -> fetch more
        self._last_state = st.transport_state

    async def action_toggle(self) -> None:
        current = self.queue.current()
        if not current or not self.renderer:
            return
        state = self.renderer.state().transport_state
        if state == "PLAYING":
            await self.renderer.pause()
        elif state == "PAUSED_PLAYBACK":
            await self.renderer.resume()
        else:
            await self.renderer.play(current)

    async def action_next(self) -> None:
        nxt = self.queue.advance()
        if nxt and self.renderer:
            await self.renderer.play(nxt)

    async def action_prev(self) -> None:
        prv = self.queue.prev()
        if prv and self.renderer:
            await self.renderer.play(prv)

    async def action_enqueue(self) -> None:
        node = self.query_one("#browser", Tree).cursor_node
        obj = self._node_obj.get(node.id) if node else None
        if isinstance(obj, Track):
            self.queue.append(obj)
            last = len(self.queue.tracks) - 1
            qview = self.query_one("#queue", ListView)
            if len(qview.children) == last:  # view in sync and under the cap
                qview.append(ListItem(Label(self._queue_label(last))))

    async def action_vol_up(self) -> None:
        if self.renderer:
            await self.renderer.set_volume(self.renderer.state().volume + 0.05)

    async def action_vol_down(self) -> None:
        if self.renderer:
            await self.renderer.set_volume(self.renderer.state().volume - 0.05)

    async def action_seek_fwd(self) -> None:
        if self.renderer:
            await self.renderer.seek(10)

    async def action_seek_back(self) -> None:
        if self.renderer:
            await self.renderer.seek(-10)

    async def action_search(self) -> None:
        if self.server:
            self.query_one("#filter", Input).focus()

    def _current_container_node(self):
        """The tree node whose children are 'the current folder' for filtering."""
        tree = self.query_one("#browser", Tree)
        node = tree.cursor_node
        if node is None:
            return tree.root
        obj = self._node_obj.get(node.id)
        if isinstance(obj, Container):
            return node  # cursor sits on a folder -> filter its contents
        return node.parent or tree.root  # cursor on a leaf -> filter its folder

    def _container_id_of(self, node) -> str:
        obj = self._node_obj.get(node.id)
        return obj.id if isinstance(obj, Container) else "0"

    async def _folder_items(self, cid: str) -> list:
        if cid not in self._filter_cache:
            self._filter_cache[cid] = await self.server.browse(cid)
        return self._filter_cache[cid]

    async def _fill(self, node, cid: str, q: str = "") -> None:
        node.remove_children()
        for o in await self._folder_items(cid):
            if q in o.title.lower():  # folders match too, not just tracks
                child = node.add(o.title, allow_expand=isinstance(o, Container))
                self._node_obj[child.id] = o
        node.expand()

    async def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "filter" or not self.server:
            return
        q = event.value.strip().lower()
        if not q:  # cleared: restore the folder's full contents in place
            await self._restore_filtered_folder()
            return
        if self._filter_node is None:  # keep ancestors; filter only this folder's node
            self._filter_node = self._current_container_node()
        await self._fill(self._filter_node, self._container_id_of(self._filter_node), q)

    async def _restore_filtered_folder(self) -> None:
        node, self._filter_node = self._filter_node, None
        if node is not None:
            await self._fill(node, self._container_id_of(node))

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "filter":  # Enter: jump into the filtered results
            self._focus_results()

    def _focus_results(self) -> None:
        """Move focus from the filter box onto the first result so it's playable."""
        tree = self.query_one("#browser", Tree)
        tree.focus()
        node = self._filter_node or tree.root
        if node.children:
            tree.move_cursor(node.children[0])

    def on_key(self, event) -> None:
        if event.key == "down" and getattr(self.focused, "id", None) == "filter":
            event.stop()
            self._focus_results()
        if event.key == "escape" and getattr(self.focused, "id", None) == "filter":
            event.stop()
            self._spawn(self._clear_filter())

    async def _clear_filter(self) -> None:
        """Empty the filter box and put the filtered folder back in full.

        Restored directly rather than via Input.Changed: setting an already
        empty box raises no event, yet the folder may still be filtered.
        """
        self.query_one("#filter", Input).value = ""
        await self._restore_filtered_folder()

    def _get_target_track(self, cursor_only: bool = True) -> Track | None:
        """Get the track to act on: cursor track or current queue track.
        
        Args:
            cursor_only: If True, only check tree cursor. If False, fall back to
                        queue current track.
        """
        tree = self.query_one("#browser", Tree)
        node = tree.cursor_node
        obj = self._node_obj.get(node.id) if node else None
        if isinstance(obj, Track):
            return obj
        return self.queue.current() if not cursor_only else None

    def _seed_track(self) -> Track | None:
        """What to base radio on: the cursor track, else what's playing."""
        return self._get_target_track(cursor_only=False)

    def _queue_label(self, i: int) -> str:
        t = self.queue.tracks[i]
        # Pad the others so titles stay aligned when the marker moves.
        mark = "▶ " if i == self.queue.index else "  "
        rating = {1: " ★", -1: " ✗"}.get(self.store.rating_of(t.id), "")
        return f"{mark}{t.title}{rating}"

    async def _sync_queue_view(self) -> None:
        qview = self.query_one("#queue", ListView)
        await qview.clear()
        # ponytail: cap the rows. An album plus radio stays far under this, but
        # the server's flat "All Music" holds thousands, and mounting that many
        # widgets freezes the UI for seconds. Past the cap the pane shows the
        # head of the queue and _mark_current leaves the marker alone; paginate
        # if browsing huge flat folders ever becomes a real workflow.
        for i in range(min(len(self.queue.tracks), QUEUE_VIEW_MAX)):
            qview.append(ListItem(Label(self._queue_label(i))))
        self._marked = self.queue.index

    def _mark_current(self, force: bool = False) -> None:
        """Move the ▶ marker to the playing track. Touches only the two rows
        that change, so browsing the queue isn't interrupted by a redraw.
        `force` also redraws when the index is unchanged but a label is not —
        after a rating, whose ★/✗ sits in the same row."""
        if self._marked == self.queue.index and not force:
            return
        items = list(self.query_one("#queue", ListView).children)
        if len(items) != len(self.queue.tracks):
            return  # view not in sync (manual adds); next _sync_queue_view redraws
        for i in (self._marked, self.queue.index):
            if 0 <= i < len(items):
                items[i].query_one(Label).update(self._queue_label(i))
        self._marked = self.queue.index

    async def _append_radio(self, seed: Track) -> int | None:
        """Fetch similar tracks for seed and append to the queue, skipping ones
        already heard this session. Returns how many were actually added, or
        None if the user replaced the queue while the fetch was in flight."""
        # Keyed by song, not file id: the same track off a compilation or as a
        # remaster is a different id but the same thing to listen to.
        self._heard.update(song_key(t.artist, t.title) for t in self.queue.tracks)
        gen = self._queue_gen
        recs = await radio_tracks(seed.title, seed.artist, self.radio_limit,
                                  seed.album, seed.media_url)
        if gen != self._queue_gen:
            return None  # user replaced queue during fetch
        added = 0
        for t in recs:
            key = song_key(t.artist, t.title)
            if key in self._heard:
                continue
            self._heard.add(key)
            self.queue.append(t)
            added += 1
        if added:
            await self._sync_queue_view()
        return added

    async def action_handoff(self) -> None:
        """Give the queue to VuIO so it survives this app closing."""
        if not self.queue.tracks:
            self.notify("Queue ist leer", severity="warning")
            return
        if not self._rnd_info:
            self.notify("Kein Renderer gewählt (d)", severity="warning")
            return
        if media_ids(self.queue.tracks) is None:
            self.notify("Queue enthält Titel, die VuIO nicht kennt", severity="warning")
            return
        self.notify("Übergebe Queue an VuIO…")
        # Set this before releasing the renderer: stopping it raises the
        # PLAYING->STOPPED edge, and we must not treat that as "advance".
        self.handed_off = True
        try:
            n, proto = await handoff(
                self.queue.tracks, self._rnd_info.udn, self._rnd_info.location,
                self.queue.index, f"dlna-tui: {self.queue.current().title}")
        except Exception as exc:  # never claim a handoff that didn't happen
            self.handed_off = False
            self.notify(f"Übergabe fehlgeschlagen: {exc}", severity="error")
            return
        self.radio = False  # VuIO owns the playlist now
        self._update_subtitle()
        self.notify(f"{n} Titel an VuIO übergeben ({proto}) – läuft ohne die App weiter")

    async def action_crate_radio(self) -> None:
        seed = self._seed_track()
        if not seed:
            self.notify("Kein Track für Radio (erst abspielen/auswählen)", severity="warning")
            return
        self.notify(f"Radio: suche Ähnliches zu {seed.title}…")
        # Switching to radio means leaving the album: drop what the folder
        # queued behind the current track, or the suggestions would only start
        # playing after the whole rest of it. Those tracks count as heard, so
        # radio doesn't hand straight back what was just skipped.
        idle = self.queue.current() is None
        self._heard.update(song_key(t.artist, t.title) for t in self.queue.tracks)
        self.queue.drop_after_current()
        if self._radio_busy:  # auto-continue is already fetching
            return
        self._radio_busy = True
        try:
            n = await self._append_radio(seed)
        finally:
            self._radio_busy = False
        if n is None:  # user picked another track meanwhile; don't hijack its queue
            return
        self.radio = True  # keep going automatically when the queue later empties
        self._update_subtitle()
        if n and idle and self.renderer:  # nothing was playing -> start the radio
            nxt = self.queue.current()
            if nxt:
                await self.renderer.play(nxt)
        self.notify(f"Radio an – {n} Titel ergänzt" if n else "Radio: nichts Neues gefunden",
                    severity="information" if n else "warning")

    async def _radio_continue(self) -> None:
        self._radio_busy = True
        try:
            seed = self.queue.current()
            if not (seed and self.renderer):
                return
            if await self._append_radio(seed):
                nxt = self.queue.advance()
                if nxt:
                    await self.renderer.play(nxt)
        finally:
            self._radio_busy = False

    async def _rate(self, wanted: int, word: str) -> None:
        """Rate the current track, or clear the rating if it already has it."""
        obj = self._get_target_track(cursor_only=False)
        if not obj:
            self.notify("Kein Track gewählt", severity="warning")
            return
        rating = 0 if self.store.rating_of(obj.id) == wanted else wanted
        try:
            known = await rate(obj.media_url, rating, obj.title, obj.artist, obj.album)
        except Exception as exc:
            self.notify(f"CrateMind nicht erreicht: {exc}", severity="error")
            return
        # Store locally either way: the rating still shows in the player, and
        # CrateMind simply has no analysis to attach it to.
        self.store.set_rating(obj.id, rating, obj.title)
        self._mark_current(force=True)
        if rating == 0:
            self.notify(f"Bewertung entfernt: {obj.title}")
        else:
            self.notify(f"{word}: {obj.title}"
                        + ("" if known else " (CrateMind kennt ihn nicht)"),
                        severity="information" if known else "warning")

    async def action_favorite(self) -> None:
        await self._rate(1, "Favorit ★")

    async def action_ban(self) -> None:
        await self._rate(-1, "Nicht mehr spielen ✗")

    async def action_help(self) -> None:
        await self.push_screen(HelpScreen(self.BINDINGS))

    async def action_info(self) -> None:
        node = self.query_one("#browser", Tree).cursor_node
        obj = self._node_obj.get(node.id) if node else None
        if not isinstance(obj, Track):
            obj = self.queue.current()
        if isinstance(obj, Track):
            await self.push_screen(TrackInfoScreen(obj))
        else:
            self.notify("Kein Track ausgewählt", severity="warning")

    async def action_devices(self) -> None:
        await self.push_screen(DeviceScreen(self))

    async def action_quit(self) -> None:
        self.store.save()
        if self.pixel_display:  # don't leave the last frame glowing after we are gone
            await self.pixel_display.close()
        self.exit()


def _hms_seconds(text: str) -> int:
    """Seconds from DIDL's "H:MM:SS[.fff]"; 0 when missing or unreadable."""
    try:
        parts = (text or "").strip().split(":")
    except (ValueError, AttributeError):
        return 0
    if len(parts) == 2:  # "M:SS" ohne Stundenfeld
        parts.insert(0, "0")
    if len(parts) != 3:
        return 0
    try:
        h, m, sec = parts
        return int(h) * 3600 + int(m) * 60 + int(float(sec))
    except ValueError:
        return 0


def _get_cover_path(art_uri: str) -> Path:
    """Lokalen Cache-Pfad für ein Cover basierend auf der URI ermitteln."""
    import hashlib
    uri_hash = hashlib.md5(art_uri.encode()).hexdigest()
    return _COVER_CACHE / f"{uri_hash}.jpg"


def _cleanup_cover_cache() -> None:
    """Remove oldest cover files if cache exceeds max size."""
    if not _COVER_CACHE.is_dir():
        return
    files = sorted(_COVER_CACHE.iterdir(), key=os.path.getmtime)
    while len(files) > _MAX_COVER_CACHE_SIZE:
        try:
            files[0].unlink()
            files = files[1:]
        except OSError:
            break


def _http_get(url: str) -> bytes:
    # Binary-safe, stdlib: AiohttpRequester decodes bodies to text, which
    # corrupts image bytes. Run under asyncio.to_thread (blocking urlopen).
    import urllib.request
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.read()


async def _get_cover_data(art_uri: str, width: int) -> object:
    """Cover als ANSI-Renderable, mit lokalem Cache; sonst ein Hinweistext."""
    if not art_uri:
        return "(kein Cover)"
    cover_path = _get_cover_path(art_uri)
    if cover_path.exists():
        try:
            art = to_ansi(cover_path.read_bytes(), width=width)
            os.utime(cover_path)  # mark as recently used for eviction
            return art
        except Exception:
            pass  # unreadable cache entry: fetch it again
    try:
        data = await asyncio.to_thread(_http_get, art_uri)
    except Exception as exc:  # ponytail: cover is best-effort, never fatal
        return f"(Cover fehlgeschlagen: {exc})"
    try:
        _COVER_CACHE.mkdir(parents=True, exist_ok=True)
        cover_path.write_bytes(data)
        _cleanup_cover_cache()
    except OSError:
        pass  # cache is an optimisation; showing the cover still works
    try:
        return to_ansi(data, width=width)
    except Exception as exc:  # undecodable image
        return f"(Cover fehlgeschlagen: {exc})"


# What each key does, for the help screen. Keyed by action, so the screen is
# built from BINDINGS and a key added there without an entry here fails
# test_every_binding_is_explained instead of silently missing from the help.
HELP_TEXT = {
    "toggle": "Wiedergabe starten oder pausieren",
    "next": "Nächster Titel der Queue",
    "prev": "Vorheriger Titel der Queue",
    "enqueue": "Gewählten Titel hinten an die Queue hängen",
    "vol_up": "Lauter",
    "vol_down": "Leiser",
    "seek_fwd": "Im Titel vorspulen",
    "seek_back": "Im Titel zurückspulen",
    "search": "Ordner im Baum filtern",
    "crate_radio": "Radio: Rest der Queue durch ähnliche Titel aus CrateMind "
                   "ersetzen und automatisch weiterspielen",
    "favorite": "Als Favorit markieren ★ (nochmal drücken hebt es auf); "
                "bevorzugt den Titel in CrateMind-Playlists",
    "ban": "Nie mehr spielen ✗ (nochmal drücken hebt es auf); "
           "entfernt den Titel aus CrateMind-Playlists",
    "handoff": "Queue an VuIO übergeben, damit sie nach dem Beenden weiterläuft",
    "info": "Details und Cover zum gewählten Titel",
    "devices": "Server und Renderer auswählen",
    "help": "Diese Hilfe",
    "quit": "Beenden",
}

_KEY_NAMES = {"space": "Leertaste", "plus": "+", "minus": "-", "right": "→",
              "left": "←", "slash": "/", "question_mark": "?"}


def help_rows(bindings) -> list[tuple[str, str]]:
    """(key as shown, explanation) for every binding, in binding order."""
    return [(_KEY_NAMES.get(key, key), HELP_TEXT.get(action, label))
            for key, action, label in bindings]


class HelpScreen(ModalScreen):
    BINDINGS = [("escape", "close", "Schließen"),
                ("question_mark", "close", "Schließen")]
    CSS = ("HelpScreen { align: center middle; } "
           "#help_box { width: 80%; max-width: 90; height: auto; max-height: 90%; "
           "border: round $accent; padding: 1 2; } "
           "#help_box Static { width: 1fr; }")

    def __init__(self, bindings):
        super().__init__()
        self.rows = help_rows(bindings)

    def compose(self) -> ComposeResult:
        # A grid rather than padded text, so a long explanation wraps within
        # its own column instead of under the key.
        table = RichTable.grid(padding=(0, 2))
        table.add_column(style="bold", no_wrap=True)
        table.add_column()
        for key, text in self.rows:
            table.add_row(key, text)
        with Vertical(id="help_box"):
            yield Label("[b]Tastenbelegung[/]\n")
            yield Static(table)
            yield Label("\n[dim]Bewertungen und Plays gehen an CrateMind. Ein Titel "
                        "zählt nach der Hälfte (höchstens 4 min, ohne Längenangabe "
                        "30 s) als gespielt, früheres Weiterschalten als Skip.[/]")
            yield Label("[dim]Esc / ? schließt[/]")

    def action_close(self) -> None:
        self.dismiss()


class TrackInfoScreen(ModalScreen):
    BINDINGS = [("escape", "close", "Schließen"), ("i", "close", "Schließen")]
    CSS = ("TrackInfoScreen { align: center middle; } "
           "#info_box { width: 80%; max-width: 100; height: auto; max-height: 90%; "
           "border: round $accent; padding: 1 2; } "
           "#info_box Static { width: 1fr; }")

    def __init__(self, track: Track):
        super().__init__()
        self.track = track

    def compose(self) -> ComposeResult:
        t = self.track
        lines = [f"Titel:  {t.title}"]
        for label, val in (("Artist", t.artist), ("Album", t.album),
                           ("Dauer", t.duration), ("Media", t.info)):
            if val:
                lines.append(f"{label}:{' ' * (7 - len(label))}{val}")
        lines.append(f"URL:    {t.media_url}")
        with Vertical(id="info_box"):
            yield Static("\n".join(lines))
            yield Static("Cover lädt…" if t.art_uri else "(kein Cover)", id="cover")
            yield Label("[dim]Esc / i schließt[/]")

    async def on_mount(self) -> None:
        if not self.track.art_uri:
            return
        # Match the cover to the box: 80% of the terminal (capped at 100), minus
        # border + padding, so it fills the modal on any size without overflowing.
        box_w = min(int(self.app.size.width * 0.8), 100)
        cover_w = max(20, box_w - 6)
        art = await _get_cover_data(self.track.art_uri, cover_w)
        self.query_one("#cover", Static).update(art)

    def action_close(self) -> None:
        self.dismiss()


class DeviceItem(ListItem):
    def __init__(self, info, kind: str):
        super().__init__(Label(info.name))
        self.info = info
        self.kind = kind


class DeviceScreen(ModalScreen):
    BINDINGS = [("escape", "close", "Schließen")]
    CSS = "DeviceScreen { align: center middle; } ListView { width: 60%; height: auto; }"

    def __init__(self, app_ref: "DlnaApp"):
        super().__init__()
        self._app = app_ref

    def compose(self) -> ComposeResult:
        yield Label("Server (Enter wählt):")
        yield ListView(id="pick_servers")
        yield Label("Renderer (Enter wählt):")
        yield ListView(id="pick_renderers")
        yield Label("Esc schließt")

    async def on_mount(self) -> None:
        servers, renderers = await discover()
        sv = self.query_one("#pick_servers", ListView)
        for d in servers:
            sv.append(DeviceItem(d, "server"))
        rv = self.query_one("#pick_renderers", ListView)
        for d in renderers:
            rv.append(DeviceItem(d, "renderer"))

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        if item.kind == "server":
            await self._app.set_server(item.info)
            self._app.notify(f"Server: {item.info.name}")
        else:
            await self._app.set_renderer(item.info)
            self._app.notify(f"Renderer: {item.info.name}")
        self.dismiss()

    def action_close(self) -> None:
        self.dismiss()
