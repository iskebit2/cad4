# ui/helpers/schemas/solid_schema.py
import app.commands as cmd
from ui.helpers.schemas.base_schema import Action, Field, Group, _common_header

def solid_schema(_obj=None) -> list[Group]:
    return [
        _common_header(),
        Group(
            "Solid",
            [
                Field("vertex_count", "info", "Köşe Sayısı"),
                Field("face_count", "info", "Yüzey Sayısı"),
                Field("material_name", "info", "Malzeme"),
                Field("solid_prop", "str", "Solid Prop"),
            ],
            default_open=True,
            actions=Action(
                        label="Malzeme",
                        command=lambda target: cmd.OpenPanel(name="definition", kwargs={"target": target}),
                    ),
        ),
    ]