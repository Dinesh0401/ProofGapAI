"""Build an inspectable graph without changing the assurance decision rules."""
from dataclasses import dataclass
from datetime import datetime
import networkx as nx
from proofgap.engine import Observation, assess, is_decisive_observation

@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    observation: Observation
    observed_at: datetime


def build_graph(conditions: list[str], evidence: list[Evidence]) -> nx.DiGraph:
    result = assess(conditions, [e.observation for e in evidence])
    graph = nx.DiGraph()
    graph.add_node('claim', kind='claim', status=result.decision.value)
    for condition in conditions:
        node = ('condition', condition)
        status = 'supported' if condition in result.supported else 'contradicted' if condition in result.contradicted else 'unresolved'
        graph.add_node(node, kind='condition', status=status)
        graph.add_edge('claim', node, relation='requires')
    seen = set()
    for item in evidence:
        o = item.observation
        if not item.evidence_id.strip() or item.evidence_id in seen:
            raise ValueError('Evidence IDs must be nonempty and unique')
        if item.observed_at.utcoffset() is None:
            raise ValueError('Evidence timestamps must include timezone')
        if o.condition not in conditions:
            raise ValueError('Evidence references an unknown condition')
        seen.add(item.evidence_id)
        node = ('evidence', item.evidence_id)
        admitted = is_decisive_observation(o)
        graph.add_node(node, kind='evidence', source=o.source, observed_at=item.observed_at.isoformat(),
                       authoritative=o.authoritative is True, satisfied=o.satisfied if type(o.satisfied) is bool else None,
                       admitted=admitted)
        relation = 'unresolved' if not admitted else 'supports' if o.satisfied else 'contradicts'
        graph.add_edge(node, ('condition', o.condition), relation=relation)
    return graph
