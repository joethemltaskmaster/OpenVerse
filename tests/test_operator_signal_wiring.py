"""Static guard: every OperatorWindow signal it emits must reach main.py."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_emitted_operator_signals_are_connected_in_main():
    operator_tree = ast.parse((ROOT / "ui" / "operator_window.py").read_text(encoding="utf-8"))
    main_tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))

    emitted = set()
    for node in ast.walk(operator_tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "emit"
            and isinstance(node.func.value, ast.Attribute)
            and isinstance(node.func.value.value, ast.Name)
            and node.func.value.value.id == "self"
        ):
            emitted.add(node.func.value.attr)

    connected = set()
    for node in ast.walk(main_tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "connect"
            and isinstance(node.func.value, ast.Attribute)
            and isinstance(node.func.value.value, ast.Name)
            and node.func.value.value.id == "operator"
        ):
            connected.add(node.func.value.attr)

    assert emitted, "No OperatorWindow signals were detected."
    assert emitted <= connected, f"Unconnected OperatorWindow signals: {sorted(emitted - connected)}"
