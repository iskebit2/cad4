from app.commands.base import CommandMeta, CommandResult
from app.commands.registry import CommandRegistry
from app.services.plane_service import PlaneService
from dataclasses import dataclass


@dataclass
class OptionalToggle:
    enabled: bool | None = None


def test_optional_bool_cli_false_parses_false():
    from app.commands.registry import _build_auto_factory

    factory = _build_auto_factory(OptionalToggle)
    command = factory(["0"])

    assert command is not None
    assert command.enabled is False


def test_dispatch_returns_error_for_handler_exception():
    registry = CommandRegistry()

    @dataclass
    class BrokenCommand:
        pass

    def broken(app, command):
        raise RuntimeError("boom")

    registry.register(BrokenCommand, broken, CommandMeta(label="Broken"))
    result = registry.dispatch(object(), BrokenCommand())

    assert result.handled is False
    assert result.level == "error"
    assert "Boom" not in result.message
    assert "boom" in result.message


def test_plane_service_supports_create_update_delete_and_activate():
    service = PlaneService(object())
    plane = service.create_plane(name="Kat 1", origin=[0, 0, 0], normal=[0, 0, 1])

    assert service.get(plane.plane_id) is plane
    assert service.update_plane(plane.plane_id, {"name": "Degismis"}) is plane
    assert plane.name == "Degismis"
    assert service.set_active_ucs(plane.plane_id)
    assert service.active is plane
    assert service.delete_plane(plane.plane_id) is plane
    assert service.active is None
