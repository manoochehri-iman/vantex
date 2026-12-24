from dataclasses import dataclass

import pytest

from vantex.extensions import (
    KIND_CONTRACTS,
    AnalysisLimits,
    AnalysisOptions,
    ExtensionDescriptor,
    ExtensionKind,
    ExtensionRegistrationError,
    ExtensionRegistry,
    ExtensionWarning,
    default_registry,
)


@dataclass(frozen=True, slots=True)
class _Provider:
    descriptor: ExtensionDescriptor


def provider(
    extension_id: str,
    kind: ExtensionKind = ExtensionKind.RULE,
    enabled_by_default: bool = False,
) -> _Provider:
    return _Provider(
        ExtensionDescriptor(
            id=extension_id,
            version="1.0.0",
            kind=kind,
            capabilities=("cap",),
            coverage_note="Python AST only",
            enabled_by_default=enabled_by_default,
        )
    )


def test_registry_registers_optional_providers_deterministically() -> None:
    registry = ExtensionRegistry([provider("z.rule"), provider("a.rule")])
    registry.register(provider("m.analyzer", ExtensionKind.ANALYZER))

    assert [item.id for item in registry.descriptors()] == [
        "a.rule",
        "m.analyzer",
        "z.rule",
    ]
    assert [item.id for item in registry.descriptors(ExtensionKind.RULE)] == [
        "a.rule",
        "z.rule",
    ]
    assert registry.get("a.rule").descriptor.version == "1.0.0"
    assert [item.id for item in default_registry().descriptors()] == [
        "vantex.core.discovery",
        "vantex.core.languages",
        "vantex.core.reporting",
        "vantex.core.structure",
        "vantex.mcp.stdio",
        "vantex.security.python_taint",
        "vantex.security.rules",
        "vantex.verification.witness",
    ]


def test_every_extension_kind_has_a_typed_contract() -> None:
    assert set(KIND_CONTRACTS) == set(ExtensionKind)
    expected_methods = {
        ExtensionKind.DISCOVERY: "discover",
        ExtensionKind.LANGUAGE_PROFILE: "profile",
        ExtensionKind.ANALYZER: "analyze",
        ExtensionKind.RULE: "evaluate",
        ExtensionKind.OUTPUT: "render",
        ExtensionKind.POLICY: "check",
        ExtensionKind.MCP_TOOL: "call",
        ExtensionKind.RENDERER: "render",
        ExtensionKind.PAGE: "page",
    }
    for kind, method in expected_methods.items():
        contract = KIND_CONTRACTS[kind]
        assert hasattr(contract, "descriptor")
        assert hasattr(contract, method)

    registry = default_registry()
    enabled = registry.descriptors(options=AnalysisOptions())
    assert all(item.enabled_by_default for item in enabled)
    assert [item.id for item in enabled] == [
        "vantex.core.discovery",
        "vantex.core.languages",
        "vantex.core.reporting",
        "vantex.core.structure",
    ]
    activated = registry.descriptors(
        options=AnalysisOptions(
            enabled_extensions=frozenset({"vantex.security.python_taint"})
        )
    )
    assert "vantex.security.python_taint" in [item.id for item in activated]


def test_registry_rejects_invalid_and_duplicate_providers() -> None:
    registry = ExtensionRegistry()

    with pytest.raises(ExtensionRegistrationError):
        registry.register(object())  # type: ignore[arg-type]
    with pytest.raises(ExtensionRegistrationError):
        registry.register(_Provider(ExtensionDescriptor("", "1.0.0", ExtensionKind.RULE)))
    with pytest.raises(ExtensionRegistrationError):
        registry.register(
            _Provider(ExtensionDescriptor("x", "", ExtensionKind.RULE))
        )
    with pytest.raises(ExtensionRegistrationError):
        registry.register(
            _Provider(ExtensionDescriptor("x", "1.0.0", "invalid"))  # type: ignore[arg-type]
        )

    registry.register(provider("x"))
    with pytest.raises(ExtensionRegistrationError):
        registry.register(provider("x"))
    with pytest.raises(KeyError):
        registry.get("missing")


def test_options_enable_and_disable_extensions() -> None:
    registry = ExtensionRegistry(
        [
            provider("default.on", enabled_by_default=True),
            provider("opt.in"),
            provider("opt.out"),
        ]
    )
    options = AnalysisOptions(
        enabled_extensions=frozenset({"opt.in"}),
        disabled_extensions=frozenset({"default.on"}),
    )

    assert [item.id for item in registry.descriptors(options=options)] == ["opt.in"]
    assert AnalysisOptions().allows(provider("opt.in").descriptor) is False
    assert AnalysisOptions().allows(provider("default.on", enabled_by_default=True).descriptor) is True


def test_descriptor_and_limits_serialize_additively() -> None:
    options = AnalysisOptions(limits=AnalysisLimits(max_files=5))
    descriptor = provider("x").descriptor

    assert options.limits.to_dict()["max_files"] == 5
    assert descriptor.to_dict() == {
        "id": "x",
        "version": "1.0.0",
        "kind": "rule",
        "capabilities": ["cap"],
        "coverage_note": "Python AST only",
        "enabled_by_default": False,
    }
    assert ExtensionWarning("x", "load_failed", "boom").to_dict() == {
        "extension_id": "x",
        "code": "load_failed",
        "message": "boom",
    }


def test_load_entry_points_is_opt_in_and_tolerates_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vantex import extensions

    class _Entry:
        def __init__(self, name: str, loader: object) -> None:
            self.name = name
            self._loader = loader

        def load(self) -> object:
            if isinstance(self._loader, Exception):
                raise self._loader
            return self._loader

    registry = ExtensionRegistry()
    entries = [
        _Entry("b.broken", RuntimeError("bad wheel")),
        _Entry("a.good", provider("a.good")),
        _Entry("c.duplicate", provider("a.good")),
        _Entry("d.factory", lambda: provider("d.factory")),
    ]
    monkeypatch.setattr(
        extensions.importlib.metadata,
        "entry_points",
        lambda *, group: entries,
    )

    warnings = registry.load_entry_points("vantex.test.extensions")

    assert [item.id for item in registry.descriptors()] == ["a.good", "d.factory"]
    assert [(w.extension_id, w.code) for w in warnings] == [
        ("b.broken", "load_failed"),
        ("c.duplicate", "duplicate_or_invalid"),
    ]
