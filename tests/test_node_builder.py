import numpy as np

from domain.definition import Restraint, Spring
from domain.element import Node
from geometry.node_builder import NodeBuilder


def test_restraint_and_spring_geometry_follows_node_coordinates():
    builder = NodeBuilder()
    restraint = Restraint(ux=True, uy=True, uz=True)
    origin = Node(0.0, 0.0, 0.0, restraint=restraint, spring=Spring(u1=100.0))
    translated = Node(12.0, 34.0, 56.0, restraint=restraint, spring=Spring(u1=100.0))

    origin_vertices, _, _ = builder.build(origin)
    translated_vertices, _, _ = builder.build(translated)
    plain_vertices, _, _ = builder.build(Node())
    origin_positions = origin_vertices.reshape(-1, 9)[:, :3]
    translated_positions = translated_vertices.reshape(-1, 9)[:, :3]

    assert len(origin_vertices) > len(plain_vertices)
    assert np.allclose(
        translated_positions,
        origin_positions + np.array(translated.coords, dtype=np.float32),
    )
