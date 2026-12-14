# ui/helpers/schemas/plane_schema.py
from __future__ import annotations

import app.commands as cmd
from ui.helpers.schemas.base_schema import Action, Field, Group


def _apply_plane_to_viewport(plane, app, *, is_2d: bool = True) -> None:
    """Seçili Plane'i aktif viewport'un UCS ve ViewVolume'u yapar ve odaklanır."""
    if app is None or plane is None:
        return
    eng = getattr(app, "engine", None)
    vp = getattr(eng, "active_viewport", None) or getattr(app, "active_viewport", None)
    if vp is not None:
        plane.apply_to_viewport(vp, is_2d=is_2d, refocus=True)


def plane_schema(_obj=None) -> list[Group]:
    plane_actions = [
        Action(
            label="Aktif UCS Yap & Odakla (2D)",
            icon="⊡",
            tooltip="Düzlemi aktif viewport'un yerel koordinat sistemi (UCS) yapar ve düzleme dik odaklanır",
            callback=lambda pl, app: _apply_plane_to_viewport(pl, app, is_2d=True),
        ),
        Action(
            label="3D Odakla",
            icon="⬚",
            tooltip="Düzlemi aktif UCS yapar ve 3D perspektiften kesit hacmine odaklanır",
            callback=lambda pl, app: _apply_plane_to_viewport(pl, app, is_2d=False),
        ),
        Action(
            label="2D Görünüm Aç",
            icon="⊞",
            tooltip="Bu düzlem için ayrı bir 2D çalışma penceresi açar",
            callback=lambda pl, app: app.put_command(
                cmd.OpenPanel(
                    name="plane_2d_view",
                    kwargs={"plane": pl, "title": f"2D: {getattr(pl, 'name', 'Plane')}"},
                )
            )
            if app is not None and hasattr(app, "put_command")
            else None,
        ),
    ]

    return [
        Group(
            title="Genel",
            fields=[
                Field("name", "str", "Düzlem Adı"),
                Field("is_visible", "bool", "Görünür"),
                Field("color", "color", "Renk"),
                Field("plane_id", "str", "ID", editable=False),
            ],
            default_open=True,
            actions=plane_actions,
        ),
        Group(
            title="Koordinat Sistemi (UCS)",
            fields=[
                Field(
                    key="origin",
                    kind="float3",
                    label="Orijin",
                    getter=lambda pl: [float(x) for x in pl.ucs.origin],
                    setter=lambda pl, val: _update_plane_ucs(pl, origin=val),
                ),
                Field(
                    key="u",
                    kind="float3",
                    label="U Ekseni (X')",
                    getter=lambda pl: [float(x) for x in pl.ucs.x_axis],
                    setter=lambda pl, val: _update_plane_ucs(pl, u=val),
                ),
                Field(
                    key="v",
                    kind="float3",
                    label="V Ekseni (Y')",
                    getter=lambda pl: [float(x) for x in pl.ucs.y_axis],
                    setter=lambda pl, val: _update_plane_ucs(pl, v=val),
                ),
                Field(
                    key="normal",
                    kind="float3",
                    label="Normal (Z')",
                    editable=False,
                    getter=lambda pl: [float(x) for x in pl.ucs.z_axis],
                ),
            ],
            default_open=True,
        ),
        Group(
            title="Kesit Hacmi & Derinlik",
            fields=[
                Field(
                    key="depth_minus",
                    kind="float",
                    label="Alt Derinlik (-N)",
                    step=50.0,
                    format="%.1f",
                    unit="mm",
                    getter=lambda pl: pl.volume.depth_minus,
                    setter=lambda pl, val: setattr(pl.volume, "depth_minus", None if val is None else abs(float(val))),
                ),
                Field(
                    key="depth_plus",
                    kind="float",
                    label="Üst Derinlik (+N)",
                    step=50.0,
                    format="%.1f",
                    unit="mm",
                    getter=lambda pl: pl.volume.depth_plus,
                    setter=lambda pl, val: setattr(pl.volume, "depth_plus", None if val is None else abs(float(val))),
                ),
                Field(
                    key="mode",
                    kind="enum",
                    label="Clip Modu",
                    choices=["clip", "intersect", "strict"],
                    getter=lambda pl: pl.volume.mode.value,
                    setter=lambda pl, val: _set_volume_mode(pl, val),
                ),
            ],
            default_open=True,
        ),
        Group(
            title="U / V Sınırları (Opsiyonel)",
            fields=[
                Field(
                    key="u_min",
                    kind="float",
                    label="U Min",
                    step=100.0,
                    format="%.1f",
                    unit="mm",
                    getter=lambda pl: pl.volume.u_min,
                    setter=lambda pl, val: setattr(pl.volume, "u_min", None if val is None else float(val)),
                ),
                Field(
                    key="u_max",
                    kind="float",
                    label="U Max",
                    step=100.0,
                    format="%.1f",
                    unit="mm",
                    getter=lambda pl: pl.volume.u_max,
                    setter=lambda pl, val: setattr(pl.volume, "u_max", None if val is None else float(val)),
                ),
                Field(
                    key="v_min",
                    kind="float",
                    label="V Min",
                    step=100.0,
                    format="%.1f",
                    unit="mm",
                    getter=lambda pl: pl.volume.v_min,
                    setter=lambda pl, val: setattr(pl.volume, "v_min", None if val is None else float(val)),
                ),
                Field(
                    key="v_max",
                    kind="float",
                    label="V Max",
                    step=100.0,
                    format="%.1f",
                    unit="mm",
                    getter=lambda pl: pl.volume.v_max,
                    setter=lambda pl, val: setattr(pl.volume, "v_max", None if val is None else float(val)),
                ),
            ],
            default_open=False,
        ),
    ]


def _update_plane_ucs(pl, *, origin=None, u=None, v=None) -> None:
    import numpy as np
    from domain.ucs import UCS

    o = np.asarray(origin if origin is not None else pl.ucs.origin, dtype=float)
    uu = np.asarray(u if u is not None else pl.ucs.x_axis, dtype=float)
    vv = np.asarray(v if v is not None else pl.ucs.y_axis, dtype=float)
    try:
        pl.ucs = UCS.from_axes(o, uu, vv)
    except ValueError:
        pass


def _set_volume_mode(pl, val) -> None:
    from app.services.viewport_services import VolumeClipMode

    try:
        pl.volume.mode = VolumeClipMode(val.value if hasattr(val, "value") else str(val))
    except ValueError:
        pass