from unittest.mock import Mock

import pytest


@pytest.fixture
def graph(monkeypatch):
    from importlib import import_module
    module = import_module("module.screen.screen")
    auto = Mock()
    clock = Mock()
    clock.sleep.return_value = None
    monkeypatch.setattr(module, "auto", auto)
    monkeypatch.setattr(module, "time", clock)
    screen = Mock()
    return lambda operations, **kwargs: module.Screen.perform_operations(screen, operations, **kwargs), auto, clock


@pytest.mark.parametrize("ack", [False, None, 1, "ok"])
def test_strict_graph_stops_on_unconfirmed_input(graph, ack):
    run, auto, clock = graph
    auto.click_element.side_effect = [ack, True]
    assert run(["auto.click_element('first')", "time.sleep(0.6)",
                "auto.click_element('second')"], require_confirmation=True) is False
    auto.click_element.assert_called_once_with("first")
    clock.sleep.assert_not_called()


def test_strict_graph_allows_literal_delay_between_confirmed_inputs(graph):
    run, auto, clock = graph
    auto.click_element.return_value = True
    assert run(["auto.click_element('first')", "time.sleep(0.6)",
                "auto.click_element('second')"], require_confirmation=True) is True
    assert auto.click_element.call_count == 2
    clock.sleep.assert_called_once_with(0.6)


@pytest.mark.parametrize("operations", [[], ["time.sleep(0.6)"], ["None"]])
def test_strict_graph_requires_input_receipt(graph, operations):
    run, _, _ = graph
    assert run(operations, require_confirmation=True) is False


@pytest.mark.parametrize("absent", [False, None])
def test_strict_graph_skips_absent_terminal_guard(graph, absent):
    run, auto, clock = graph
    auto.click_element.return_value = True
    auto.find_element.return_value = absent
    assert run(["auto.click_element('first')", "time.sleep(0.6)",
                "auto.find_element('optional') and auto.click_element('second')"],
               require_confirmation=True) is True
    auto.click_element.assert_called_once_with("first")
    auto.find_element.assert_called_once_with("optional")
    clock.sleep.assert_called_once_with(0.6)


@pytest.mark.parametrize("ack", [False, None, 1, "ok", True])
def test_strict_graph_checks_dispatched_terminal_click(graph, ack):
    run, auto, _ = graph
    auto.find_element.return_value = (1, 2)
    auto.click_element.side_effect = [True, ack]
    assert run(["auto.click_element('first')",
                "auto.find_element('optional') and auto.click_element('second')"],
               require_confirmation=True) is (ack is True)
    assert auto.click_element.call_count == 2
    auto.find_element.assert_called_once_with("optional")


@pytest.mark.parametrize("operations", [
    ["auto.find_element('optional') and auto.click_element('second')"],
    ["auto.click_element('first')",
     "auto.find_element('optional') and auto.click_element('second')",
     "auto.click_element('third')"],
])
def test_strict_graph_rejects_absent_nonterminal_or_only_guard(graph, operations):
    run, auto, _ = graph
    auto.click_element.return_value = True
    auto.find_element.return_value = None
    assert run(operations, require_confirmation=True) is False
    assert auto.click_element.call_count == (1 if len(operations) == 3 else 0)


def test_strict_graph_does_not_skip_guard_exception(graph):
    run, auto, _ = graph
    auto.click_element.return_value = True
    auto.find_element.side_effect = RuntimeError("failed")
    assert run(["auto.click_element('first')",
                "auto.find_element('optional') and auto.click_element('second')"],
               require_confirmation=True) is False
    auto.click_element.assert_called_once_with("first")


def test_strict_graph_stops_on_ordinary_exception(graph):
    run, auto, _ = graph
    auto.click_element.side_effect = [RuntimeError("failed"), True]
    assert run(["auto.click_element('first')", "auto.click_element('second')"], require_confirmation=True) is False
    auto.click_element.assert_called_once_with("first")


@pytest.mark.parametrize("receipts,expected", [
    ([False, RuntimeError("failed"), True], False),
    ([True, None, True], None),
    ([None, False, True], False),
    ([True, True, True], True),
])
def test_best_effort_graph_reports_result_after_all_operations(graph, receipts, expected):
    run, auto, _ = graph
    auto.click_element.side_effect = receipts
    assert run(["auto.click_element('first')", "auto.click_element('second')",
                "auto.click_element('third')"]) is expected
    assert auto.click_element.call_count == 3
