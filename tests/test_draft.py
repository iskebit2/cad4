# ui/helpers/schemas/base_schema.py
import app.commands as cmd
from dataclasses import dataclass, field
from typing import Any, Callable

DEFAULT_PALETTE = [
    (0.90, 0.90, 0.90), (0.55, 0.55, 0.55), (0.20, 0.20, 0.20),
    (0.95, 0.30, 0.25), (0.95, 0.55, 0.20), (0.95, 0.85, 0.25),
    (0.35, 0.85, 0.40), (0.25, 0.75, 0.90), (0.30, 0.50, 0.95),
    (0.60, 0.35, 0.90), (0.90, 0.35, 0.70), (0.60, 0.40, 0.20),
]

PRESETS = {
    "restraints": {
        "Serbest":  {"ux": False, "uy": False, "uz": False,
                     "rx": False, "ry": False, "rz": False},
        "Mafsal":   {"ux": True,  "uy": True,  "uz": True,
                     "rx": False, "ry": False, "rz": False},
        "Ankastre": {"ux": True,  "uy": True,  "uz": True,
                     "rx": True,  "ry": True,  "rz": True},
    },

    "cardinal": {
        "Center": 10,
        "Top Left": 1,
        "Top Center": 2,
        "Top Right": 3,
    },
}

VECTOR_SCHEMAS = {
    "restraint": {
        "components": [
            ("ux", "UX"), ("uy", "UY"), ("uz", "UZ"),
            ("rx", "RX"), ("ry", "RY"), ("rz", "RZ"),
        ],
        "presets": "restraints",
    },

    "spring": {
        "components": [
            ("u1", "U1"), ("u2", "U2"), ("u3", "U3"),
            ("r1", "R1"), ("r2", "R2"), ("r3", "R3"),
        ],
    },

    "mass": {
        "components": [
            ("m1", "M1"), ("m2", "M2"), ("m3", "M3"),
            ("i1", "I1"), ("i2", "I2"), ("i3", "I3"),
        ],
    },
}

@dataclass
class Field:
    key: str
    kind: str = "auto"          # "float", "int", "str", "bool", "enum", "color", "info", ...
    label: str | None = None
    choices: list | None = None
    editable: bool = True
    step: float = 0.1
    format: str = "%.3f"
    unit: str | None = None
    action: "Action | None" = None
    getter: Callable[[Any], Any] | None = None
    setter: Callable[[Any, Any], Any] | None = None

@dataclass
class Action:
    label: str
    callback: Callable[[Any, Any], Any] | None = None
    command: Any = None
    schema: str | None = None
    icon: str | None = None
    tooltip: str | None = None
    enabled: bool = True

@dataclass
class Group:
    title: str
    fields: list[Field] = field(default_factory=list)
    default_open: bool = False
    actions: list[Action | tuple] = field(default_factory=list)

@dataclass
class Table:
    title: str
    columns: list[str]                # sütun başlıkları
    rows: list[list[Any]]             # satır verileri
    default_open: bool = True

@dataclass
class Section:
    """Bir şemanın en üst öğesi: grup + tablo karışık olabilir."""
    title: str
    items: list[Group | Table] = field(default_factory=list)
    default_open: bool = True


def _resolve_app_project(app):
    if app is None:
        return None
    proj = getattr(app, "current_project", None)
    if proj is not None:
        return proj
    ps = getattr(app, "project_service", None)
    return getattr(ps, "project", None) if ps else None


def _common_header() -> Group:
    return Group(
        title="Genel",
        fields=[
            Field("label", "str", "Etiket"),
            Field("is_selected", "bool", "Seçili"),
            Field("is_visible", "bool", "Görünür"),
            Field("color", "color", "Renk"),
            Field("unique_id", "int", "ID", editable=False),
            Field("element_type", "str", "Tip", editable=False),
        ],
        default_open=True,
    )





# ui/helpers/schemas/point_schema.py

def point_schema(_obj=None) -> list[Group]:
    return [
        _common_header(),
        Group(
            title="Konum",
            fields=[
                Field("x", "float", "X", step=0.1, format="%.3f"),
                Field("y", "float", "Y", step=0.1, format="%.3f"),
                Field("z", "float", "Z", step=0.1, format="%.3f"),
            ],
        ),
        Group(
            title="Yapısal",
            fields=[
                Field("restraint", "command", "Mesnet", action=Action("Edit", schema="restraint")),
                Field("spring", "command", "Yay", action=Action("Edit", schema="spring")),
                Field("mass", "command", "Kütle", action=Action("Edit", schema="mass")),
                Field("added_mass", "command", "Ek Kütle", action=Action("Edit", schema="mass")),
                Field(
                    "loads",
                    "command",
                    "Noktasal Yük",
                    action=Action(
                        label="Yük Ata",
                        command=lambda target: cmd.OpenPanel(name="joint_load", kwargs={"target": target}),
                    ),
                ),
            ],
        ),
    ]

