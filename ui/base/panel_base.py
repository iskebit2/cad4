# ui/base/panel_base.py
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Callable, Iterable

from imgui_bundle import imgui

import app.commands as cmd
from app.settings.categories import Category
from ui.helpers.buffer import BufferedWritePolicy, FieldChange
from ui.helpers.schema_renderer import SchemaRenderer
from ui.helpers.schemas.base_schema import Field, Group, Table, default_write_mode

_STATUS_COLORS = {
    "info":  imgui.ImVec4(0.6, 0.8, 0.6, 1.0),
    "warn":  imgui.ImVec4(1.0, 0.6, 0.3, 1.0),
    "error": imgui.ImVec4(1.0, 0.4, 0.4, 1.0),
}
_DEFAULT_STATUS_COLOR = imgui.ImVec4(0.7, 0.7, 0.7, 1.0)


class PanelBase:
    __abstract__ = True
    panel_name: str | None = None
    title: str = ""
    category: Category = Category.TOOLS
    quick: bool = False
    menu_label: str | None = None
    icon: str | None = None
    shortcut: str | None = None
    context: tuple[str, ...] = ()

    width: int = 400
    height: int = 800
    pos_first_use: tuple[float, float] | None = (20.0, 20.0)
    default_pos: tuple[float, float] | None = (20.0, 20.0)

    as_toolbar: bool = False
    toolbar_height: int = 26
    toolbar_width: int = 560
    desc: str | None = None

    uses_draft: bool = False
    show_apply_bar: bool = False
    write_mode: str | None = None  # "buffered" | "immediate" | None (hedeften otomatik)
    refresh_geometry_on_apply: bool = True

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__dict__.get("panel_name"):
            cls.__abstract__ = False

    def __init__(self, app: Any = None, **overrides: Any) -> None:
        self._table_seq = 0
        self.app = app
        self.visible = False
        self._dirty = False
        self._target: Any = None

        self.policy = BufferedWritePolicy(on_change=self._on_buffer_changed)
        self.schema_renderer = SchemaRenderer(
            app,
            policy=self.policy,
            panel=self,
            read_hook=lambda t, f: self.policy.read_override([t], f.key, f),
        )

        for key, value in overrides.items():
            setattr(self, key, value)

    # ------------------------------------------------------------------
    # Kapsam & Proje Çözümleme
    # ------------------------------------------------------------------
    def _scope_key(self) -> str:
        return self.panel_name or type(self).__name__

    def _resolve_project(self) -> Any:
        project = getattr(self, "project", None)
        if project is not None:
            return project
        if self.app is None:
            return None
        for attr in ("draft_project", "current_project"):
            proj = getattr(self.app, attr, None)
            if proj is not None:
                return proj
        service = getattr(self.app, "project_service", None)
        return getattr(service, "project", None) if service is not None else None

    def _active_targets(self) -> Any:
        return self._target

    def _effective_write_mode(self) -> str:
        if self.write_mode in ("buffered", "immediate"):
            return self.write_mode
        targets = self._active_targets()
        if targets is not None:
            return default_write_mode(targets)
        return "buffered" if self.uses_draft else "immediate"

    def _should_show_apply_bar(self) -> bool:
        return bool(self.show_apply_bar and self._effective_write_mode() == "buffered")

    def _render_schema(self, targets: Any, groups: list[Group | Table]) -> None:
        """Şemayı panelin ortak buffer politikasıyla çizer ve aktif hedefi kaydeder."""
        self._target = targets
        self.schema_renderer.draw(targets, groups)
    # ------------------------------------------------------------------
    # Yaşam Döngüsü
    # ------------------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self.visible

    def show(self) -> None:
        self.open()

    def hide(self) -> None:
        self.close()

    def toggle(self) -> None:
        if self.visible:
            self.close()
        else:
            self.open()

    def open(self, **kwargs: Any) -> None:
        self.visible = True
        if self.uses_draft:
            self.policy.clear()

    def close(self) -> None:
        if self.uses_draft:
            self.policy.clear()
        self.visible = False

    def set_context(self, ctx: dict[str, Any]) -> None:
        for key in self.context:
            if key in ctx:
                setattr(self, key, ctx[key])
        self._on_context_ready()

    def _on_context_ready(self) -> None:
        pass

    # ------------------------------------------------------------------
    # Buffer & Apply / Revert API (Tüm alt paneller için standart)
    # ------------------------------------------------------------------
    def _on_buffer_changed(self) -> None:
        self._dirty = not self.policy.is_empty()

    def has_pending_changes(self) -> bool:
        return not self.policy.is_empty()

    def _render_schema(self, targets: Any, groups: list[Group | Table]) -> None:
        """Şemayı panelin ortak buffer politikasıyla çizer."""
        self.schema_renderer.draw(targets, groups)

    def _buffer_write(
        self,
        targets: Any,
        key: str,
        value: Any,
        *,
        setter: Callable[..., Any] | None = None,
        getter: Callable[[Any], Any] | None = None,
        immediate: bool = False,
    ) -> None:
        """Şema dışı özel widget değişikliklerini de aynı buffer'a yazar."""
        items = targets if isinstance(targets, list) else [targets]
        f = Field(key=key, setter=setter, getter=getter, mode="immediate" if immediate else "buffered")
        change = FieldChange(targets=items, key=key, value=value, field=f, immediate=immediate)
        if immediate or not self.uses_draft:
            self.schema_renderer.immediate_policy.write(change)
        else:
            self.policy.write(change)

    def _buffer_read(self, target: Any, key: str, default: Any = None) -> Any:
        hit, val = self.policy.read_override([target], key)
        if hit:
            return val
        return getattr(target, key, default)

    def apply(self) -> bool:
        if self.policy.is_empty():
            return False
        applied = self.policy.apply(self.app)
        if applied:
            self._dirty = False
            if self.refresh_geometry_on_apply and self.app is not None and hasattr(self.app, "put_command"):
                self.app.put_command(cmd.RefreshGeometry())
            self._on_applied()
        return applied

    def revert(self) -> None:
        self.policy.clear()
        self._dirty = False
        self._on_reverted()

    def _on_applied(self) -> None:
        """Alt sınıflar Apply sonrası özel işlem için ezebilir."""
        pass

    def _on_reverted(self) -> None:
        """Alt sınıflar Revert sonrası özel işlem için ezebilir."""
        pass

    # ------------------------------------------------------------------
    # Pencere & Çizim İskeleti
    # ------------------------------------------------------------------
    def _win_id(self) -> str:
        return f"{self.title}###{self._scope_key()}"

    def draw(self) -> None:
        if not self.visible:
            return
        if self.as_toolbar:
            self._draw_as_toolbar()
            return

        imgui.set_next_window_size(
            imgui.ImVec2(float(self.width), float(self.height)),
            imgui.Cond_.first_use_ever,
        )
        if self.pos_first_use:
            imgui.set_next_window_pos(
                imgui.ImVec2(float(self.pos_first_use[0]), float(self.pos_first_use[1])),
                imgui.Cond_.first_use_ever,
            )

        expanded, opened = imgui.begin(self._win_id(), True)
        try:
            if not opened:
                self.close()
                return
            if expanded:
                self._table_seq = 0
                if self._should_show_apply_bar():
                    self._draw_apply_bar()
                    imgui.separator()
                self.draw_content()
        finally:
            imgui.end()

    def _draw_apply_bar(self) -> None:
        io = imgui.get_io()
        pending = self.has_pending_changes()

        # Ctrl+Enter kısayolu
        if pending and io.key_ctrl and imgui.is_key_pressed(imgui.Key.enter):
            self.apply()
            pending = False

        if not pending:
            imgui.begin_disabled()
        if imgui.button(f"✔ Apply##apply_{self._scope_key()}"):
            self.apply()
        if not pending:
            imgui.end_disabled()

        imgui.same_line()

        if not pending:
            imgui.begin_disabled()
        if imgui.button(f"✖ Revert##revert_{self._scope_key()}"):
            self.revert()
        if not pending:
            imgui.end_disabled()

        imgui.same_line()
        count = self.policy.count()
        if count > 0:
            imgui.text_colored(imgui.ImVec4(1.0, 0.78, 0.30, 1.0), f"● Bekleyen: {count}")
        else:
            imgui.text_disabled("Bekleyen: 0")

    def _draw_as_toolbar(self) -> None:
        imgui.set_next_window_size(
            imgui.ImVec2(float(self.toolbar_width), float(self.toolbar_height + 22)),
            imgui.Cond_.first_use_ever,
        )
        if self.pos_first_use:
            imgui.set_next_window_pos(
                imgui.ImVec2(float(self.pos_first_use[0]), float(self.pos_first_use[1])),
                imgui.Cond_.first_use_ever,
            )

        imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(4.0, 2.0))
        imgui.push_style_var(imgui.StyleVar_.frame_padding, imgui.ImVec2(4.0, 2.0))
        imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(3.0, 2.0))
        flags = (
            imgui.WindowFlags_.no_scrollbar
            | imgui.WindowFlags_.no_scroll_with_mouse
            | imgui.WindowFlags_.always_auto_resize
        )
        expanded, opened = imgui.begin(self._win_id(), True, flags)
        try:
            if not opened:
                self.close()
                return
            if expanded:
                self._table_seq = 0
                self.draw_toolbar_content()
        finally:
            imgui.end()
            imgui.pop_style_var(3)

    def draw_toolbar_content(self) -> None:
        self.draw_content()

    def draw_content(self) -> None:
        pass

    # ------------------------------------------------------------------
    # Ortak UI Yardımcıları
    # ------------------------------------------------------------------
    def section_label(self, text: str) -> None:
        imgui.text_colored(imgui.ImVec4(0.7, 0.8, 0.9, 1.0), text)

    def status_line(self, text: str, kind: str = "info") -> None:
        imgui.text_colored(_STATUS_COLORS.get(kind, _DEFAULT_STATUS_COLOR), text)

    def action_button(self, label: str, width: float = 0.0, enabled: bool = True) -> bool:
        if not enabled:
            imgui.begin_disabled()
        clicked = imgui.button(label, imgui.ImVec2(float(width), 0.0))
        if not enabled:
            imgui.end_disabled()
        return bool(clicked and enabled)

    def _refresh(self) -> None:
        pass

    def _put(self, command: Any) -> None:
        if command is not None and self.app is not None and hasattr(self.app, "put_command"):
            self.app.put_command(command)

    def _text(self, text: str) -> None:
        imgui.text(str(text))

    def _header(self, text: str) -> None:
        imgui.spacing()
        imgui.text_colored(imgui.ImVec4(0.75, 0.85, 1.0, 1.0), text)
        imgui.separator()

    def _separator(self) -> None:
        imgui.spacing()
        imgui.separator()

    def _info(self, label: str, value: str) -> None:
        imgui.text_disabled(f"{label}:")
        imgui.same_line()
        imgui.text(str(value))

    def _float(
        self,
        label: str,
        value: Any,
        step: float = 0.1,
        fmt: str = "%.3f",
        on_change: Callable[[float], None] | None = None,
    ) -> None:
        imgui.text(label)
        imgui.same_line()
        imgui.set_next_item_width(-1)
        changed, v = imgui.input_float(
            f"##float_{self._scope_key()}_{label}", float(value or 0.0), step, step * 10, fmt
        )
        if changed and on_change is not None:
            on_change(v)

    def _int(
        self,
        label: str,
        value: Any,
        step: int = 1,
        on_change: Callable[[int], None] | None = None,
    ) -> None:
        imgui.text(label)
        imgui.same_line()
        imgui.set_next_item_width(-1)
        changed, v = imgui.input_int(
            f"##int_{self._scope_key()}_{label}", int(value or 0), step
        )
        if changed and on_change is not None:
            on_change(v)

    def _text_input(
        self,
        label: str,
        value: str,
        on_change: Callable[[str], None] | None = None,
    ) -> None:
        imgui.text(label)
        imgui.same_line()
        imgui.set_next_item_width(-1)
        changed, v = imgui.input_text(
            f"##str_{self._scope_key()}_{label}", str(value or "")
        )
        if changed and on_change is not None:
            on_change(v)

    def _checkbox(
        self,
        label: str,
        value: bool,
        on_change: Callable[[bool], None] | None = None,
    ) -> None:
        changed, v = imgui.checkbox(f"{label}##chk_{self._scope_key()}_{label}", bool(value))
        if changed and on_change is not None:
            on_change(v)

    def _combo(
        self,
        label: str,
        items: list[str],
        value: str,
        on_change: Callable[[str], None] | None = None,
    ) -> None:
        if not items:
            imgui.text_disabled(f"{label}: seçenek yok")
            return
        idx = items.index(value) if value in items else 0
        imgui.text(label)
        imgui.same_line()
        imgui.set_next_item_width(-1)
        changed, sel = imgui.combo(f"##combo_{self._scope_key()}_{label}", idx, items)
        if changed and on_change is not None:
            on_change(items[sel])

    @contextmanager
    def _columns(self, n: int):
        imgui.columns(n, f"##cols_{self._scope_key()}", border=False)
        try:
            yield
        finally:
            imgui.columns(1)

    def _button_row(self, buttons: Iterable[tuple[str, Callable[[], None]]]) -> None:
        first = True
        for label, cb in buttons:
            if not first:
                imgui.same_line()
            first = False
            if imgui.button(f"{label}##btn_{self._scope_key()}_{label}"):
                cb()

    def _table(
        self,
        columns: list[str],
        rows: list[list[Any]],
        on_cell_click: Callable[[list, int], None] | None = None,
        *,
        height: float = 0.0,
        action_col: int | None = None,
    ) -> None:
        if not rows:
            imgui.text_disabled("(boş)")
            return
        n = max(1, len(columns))
        flags = (
            imgui.TableFlags_.borders_inner_h
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.sizing_stretch_prop
            | imgui.TableFlags_.no_saved_settings
        )
        if height > 0.0:
            flags |= imgui.TableFlags_.scroll_y

        self._table_seq += 1
        tbl_id = f"##tbl_{self._scope_key()}_{self._table_seq}"
        outer_size = imgui.ImVec2(0.0, float(height)) if height > 0.0 else imgui.ImVec2(0.0, 0.0)

        if imgui.begin_table(tbl_id, n, flags, outer_size):
            if height > 0.0:
                imgui.table_setup_scroll_freeze(0, 1)
            for ci, col in enumerate(columns):
                if action_col is not None and ci == action_col:
                    imgui.table_setup_column(col, imgui.TableColumnFlags_.width_fixed, 44.0)
                else:
                    imgui.table_setup_column(col)
            imgui.table_headers_row()

            for ri, row in enumerate(rows):
                imgui.table_next_row()
                for ci in range(n):
                    imgui.table_set_column_index(ci)
                    val = row[ci] if ci < len(row) else ""
                    txt = "-" if val is None else str(val)

                    if on_cell_click is not None and (action_col is None or ci == action_col):
                        if action_col is not None and ci == action_col:
                            if imgui.small_button(f"{txt}##act_{ri}_{ci}"):
                                on_cell_click(row, ci)
                        else:
                            if imgui.selectable(f"{txt}##sel_{ri}_{ci}", False):
                                on_cell_click(row, ci)
                    else:
                        imgui.text(txt)
            imgui.end_table()