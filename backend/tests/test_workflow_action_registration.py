import pytest

from app.workflow_runtime import DurableWorkflowRuntime


@pytest.fixture
def runtime():
    instance = DurableWorkflowRuntime(":memory:")
    yield instance
    instance.close()


@pytest.mark.parametrize(
    "reference",
    [
        "capability:demo-tool@1.0.0",
        "capability:demo.tool@0.2.3",
        "capability:demo_tool@2.4.6",
        "capability:demo-tool@1.2.3-rc.1",
        "capability:demo-tool@1.2.3+build.7",
    ],
)
def test_register_action_accepts_pinned_capability_references(runtime, reference):
    def handler(payload, context):
        return {"ok": True}

    runtime.register_action(reference, handler)

    assert runtime.actions[reference] is handler


@pytest.mark.parametrize(
    "reference",
    [
        "",
        "demo-tool@1.0.0",
        "capability:Demo-tool@1.0.0",
        "capability:ab@1.0.0",
        "capability:demo-tool@01.0.0",
        "capability:demo-tool@1.00.0",
        "capability:demo-tool@1.0.00",
        "capability:demo-tool@1.0",
        "capability:demo-tool@1.0.0/",
        "capability:demo-tool@1.0.0\\n",
        "capability:demo-tool@1.0.0-",
        "capability:demo-tool@1.0.0+",
    ],
)
def test_register_action_rejects_invalid_capability_references(runtime, reference):
    with pytest.raises(ValueError, match="pinned capability"):
        runtime.register_action(reference, lambda payload, context: {})


@pytest.mark.parametrize("reference", [None, 1, [], {}])
def test_register_action_rejects_non_string_reference_types(runtime, reference):
    with pytest.raises(TypeError, match="name must be a string"):
        runtime.register_action(reference, lambda payload, context: {})


@pytest.mark.parametrize("handler", [None, "callable", 1, {}, []])
def test_register_action_rejects_non_callable_handlers(runtime, handler):
    with pytest.raises(TypeError, match="handler must be callable"):
        runtime.register_action("capability:demo-tool@1.0.0", handler)


def test_register_action_rejects_duplicate_pinned_reference(runtime):
    reference = "capability:demo-tool@1.0.0"
    runtime.register_action(reference, lambda payload, context: {"first": True})

    with pytest.raises(ValueError, match="already registered"):
        runtime.register_action(reference, lambda payload, context: {"second": True})

    assert runtime.actions[reference]({"input": True}, {}) == {"first": True}
