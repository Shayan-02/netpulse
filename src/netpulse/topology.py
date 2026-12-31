"""Explicit dependency graph and conservative current-outage correlation."""

from collections import defaultdict

from sqlalchemy import delete, select

from .models import MonitorDependency, Target


def relationships(db):
    graph = defaultdict(set)
    for child, parent in db.execute(
        select(MonitorDependency.target_id, MonitorDependency.upstream_id)
    ):
        graph[child].add(parent)
    return graph


def ancestors(graph, child):
    seen = set()
    queue = list(graph.get(child, ()))
    while queue:
        node = queue.pop()
        if node not in seen:
            seen.add(node)
            queue.extend(graph.get(node, ()))
    return seen


def replace_upstreams(db, child, upstreams):
    ids = set(upstreams)
    if db.get(Target, child) is None:
        raise LookupError("Target not found")
    if any(db.get(Target, ident) is None for ident in ids):
        raise LookupError("Upstream target not found")
    graph = relationships(db)
    graph[child] = ids
    if child in ancestors(graph, child):
        raise ValueError("Dependency cycle is not allowed")
    db.execute(delete(MonitorDependency).where(MonitorDependency.target_id == child))
    db.add_all([MonitorDependency(target_id=child, upstream_id=ident) for ident in ids])


def incidents(db):
    graph = relationships(db)
    from .services import maintenance_active

    down = {
        t.id: t
        for t in db.scalars(select(Target).where(Target.enabled.is_(True), Target.status == "down"))
        if not maintenance_active(t)
    }
    result = []
    for node in sorted(down):
        # A topmost currently failed registered upstream is a candidate, not proof.
        upstream_down = ancestors(graph, node) & down.keys()
        roots = sorted(
            parent for parent in upstream_down if not (ancestors(graph, parent) & down.keys())
        )
        result.append(
            {
                "target_id": node,
                "target_name": down[node].name,
                "candidate_root_ids": roots or [node],
                "correlated": bool(roots),
                "confidence": "possible" if roots else "unconfirmed",
            }
        )
    return result
