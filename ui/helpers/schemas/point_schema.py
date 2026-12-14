# ui/helpers/schemas/point_schema.py
import app.commands as cmd
from ui.helpers.schemas.base_schema import Action, Field, Group, Table, _common_header, _put_cmd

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

