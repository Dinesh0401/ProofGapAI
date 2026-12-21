from datetime import datetime, timezone
import pytest
from proofgap.engine import Observation
from proofgap.graph import Evidence, build_graph


def evidence(id, value, condition='a', authoritative=True):
    return Evidence(id, Observation(condition, value, 'db', authoritative), datetime.now(timezone.utc))


def test_conflict_is_preserved():
    g = build_graph(['a'], [evidence('1', True), evidence('2', False)])
    assert g.nodes['claim']['status'] == 'UNKNOWN'
    assert g.nodes[('condition', 'a')]['status'] == 'unresolved'
    assert g.edges[('evidence', '1'), ('condition', 'a')]['relation'] == 'supports'
    assert g.edges[('evidence', '2'), ('condition', 'a')]['relation'] == 'contradicts'


def test_missing_evidence():
    g = build_graph(['a'], [])
    assert g.nodes[('condition', 'a')]['status'] == 'unresolved'


def test_duplicate_id():
    with pytest.raises(ValueError):
        build_graph(['a'], [evidence('1', True), evidence('1', False)])


def test_unknown_condition():
    with pytest.raises(ValueError):
        build_graph(['a'], [evidence('1', True, 'b')])


def test_untrusted_evidence():
    g = build_graph(['a'], [evidence('1', True, authoritative=False)])
    assert g.edges[('evidence', '1'), ('condition', 'a')]['relation'] == 'unresolved'


@pytest.mark.parametrize(("value", "authority"), [(1, True), (0, True), (True, "false"), (False, 1)])
def test_malformed_observation_cannot_create_decisive_edge(value, authority):
    item = evidence("invalid", value, authoritative=authority)
    graph = build_graph(["a"], [item])
    assert graph.nodes["claim"]["status"] == "UNKNOWN"
    assert graph.nodes[("evidence", "invalid")]["admitted"] is False
    assert graph.edges[("evidence", "invalid"), ("condition", "a")]["relation"] == "unresolved"
