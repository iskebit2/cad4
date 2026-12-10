from types import SimpleNamespace

from analysis.mesher import _clone_node
from analysis.mass_assembly import build_mass
from analysis.stiffness_assembly import _assemble_node_springs
from data.serializer import _decode, _encode
from domain.definition import NodalMass, Restraint, Spring
from domain.element import Node
from domain.math_model import MathModel
from domain.project import Project
from tools.s2k.s2k_scene_builder import _apply_joint_added_mass, _apply_joint_springs
from tools.s2k_exporter import S2KExporter


def test_node_schema_round_trip_and_legacy_migration():
    node = Node(
        label="new",
        mass=NodalMass(m1=2.0, i3=5.0),
        added_mass=NodalMass(m2=3.0),
        spring=Spring(u1=11.0, r2=13.0),
    )
    restored = _decode(_encode(node))

    assert isinstance(restored.mass, NodalMass)
    assert restored.mass.as_list() == [2.0, 0.0, 0.0, 0.0, 0.0, 5.0]
    assert restored.added_mass.as_list() == [0.0, 3.0, 0.0, 0.0, 0.0, 0.0]
    assert restored.spring.as_list() == [11.0, 0.0, 0.0, 0.0, 13.0, 0.0]

    legacy = _decode({
        "__object__": "Node",
        "label": "legacy",
        "x": 1.0,
        "y": 2.0,
        "z": 3.0,
        "mass_1": 4.0,
        "mmi_3": 5.0,
        "added_mass_2": 6.0,
        "spring_u1": 7.0,
        "spring_r3": 8.0,
    })
    assert legacy.mass.as_list() == [4.0, 0.0, 0.0, 0.0, 0.0, 5.0]
    assert legacy.added_mass.as_list() == [0.0, 6.0, 0.0, 0.0, 0.0, 0.0]
    assert legacy.spring.as_list() == [7.0, 0.0, 0.0, 0.0, 0.0, 8.0]
    assert isinstance(legacy.restraint, Restraint)
    assert not legacy.is_restrained()


def test_default_restraint_is_free_and_fixed_restraint_is_detected():
    assert Node().is_free()
    assert not Node().is_restrained()
    assert Node(restraint=Restraint(ux=True)).is_restrained()


def test_meshing_clone_and_analysis_use_structured_springs():
    node = Node(
        mass=NodalMass(m1=2.0),
        added_mass=NodalMass(i2=3.0),
        spring=Spring(r3=4.0),
    )
    cloned = _clone_node(node)
    assert cloned.mass.as_list() == node.mass.as_list()
    assert cloned.added_mass.as_list() == node.added_mass.as_list()
    assert cloned.spring.as_list() == node.spring.as_list()
    assert cloned.spring is not node.spring

    node.dof_indices = list(range(6))
    rows, cols, values = [], [], []
    assert _assemble_node_springs(node, rows, cols, values, num_dofs=6)
    assert values[0].tolist() == [4.0]

    model = MathModel()
    mass_node = Node(
        mass=NodalMass(m1=2.0, m2=3.0, m3=4.0, i1=5.0),
        added_mass=NodalMass(m3=1.0, i2=6.0),
    )
    model.add_node(mass_node)
    mass = build_mass(model, Project(), validate=True)
    diagonal = mass.M_global.diagonal()
    assert diagonal.tolist() == [2.0, 3.0, 5.0, 5.0, 6.0, 0.0]
    assert mass.total_self_kg == 0.0
    assert mass.total_kg == 0.0
    assert not any(mass.node_masses.values())
    assert mass.node_masses_by_axis[next(iter(model.nodes))] == (2000.0, 3000.0, 5000.0)
    assert not mass.warnings


def test_s2k_node_spring_import_and_export_use_structured_fields():
    node = Node(label="J1")
    ctx = SimpleNamespace(
        joint_springs={"J1": {"u1": 12.0, "r3": 8.0}},
    )
    _apply_joint_springs(ctx, {"J1": node})

    assert node.spring.as_list() == [12.0, 0.0, 0.0, 0.0, 0.0, 8.0]
    output = S2KExporter._joint_springs(
        SimpleNamespace(nodes={"J1": node}),
        {"nodes": {"J1"}},
    )
    assert "U1=12" in output
    assert "R3=8" in output

    _apply_joint_added_mass(
        SimpleNamespace(joint_added_mass={"J1": {"mass2": 14.0, "mmi1": 15.0}}),
        {"J1": node},
    )
    output = S2KExporter._joint_added_mass(
        SimpleNamespace(nodes={"J1": node}),
        {"nodes": {"J1"}},
    )
    assert "Mass2=14" in output
    assert "MMI1=15" in output
