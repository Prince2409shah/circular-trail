"""Does Neo4j follow our links better than PostgreSQL? (Phase 4.5, ADR-018)

Copies the links from PostgreSQL to an EMPTY Neo4j, asks both the same three questions about
every clause, checks that the answers are equal, and times each query.

    docker run --rm -p 127.0.0.1:7687:7687 -e NEO4J_AUTH=none neo4j:community
    uv run --with neo4j python experiments/graph_store/compare_stores.py
"""

import time
from collections.abc import Callable
from datetime import date
from statistics import median, quantiles
from typing import Any

from neo4j import GraphDatabase
from sqlalchemy import text

from circulartrail.storage.db import make_engine, make_session_factory
from circulartrail.storage.queries import (
    amendment_chain,
    clause_changes,
    counterparts,
    linked_clauses,
)

DAYS = (date(2019, 6, 1), date(2024, 6, 1), date(2026, 12, 1))
HOPS = 3
ROUNDS = 3

CHAIN = """
MATCH p = (s:Instrument)-[:ACTS_ON*1..20]->(:Instrument {key: $key})
WHERE all(r IN relationships(p) WHERE r.type IN ['AMENDS', 'SUPERSEDES'])
WITH relationships(p)[0] AS r, length(p) AS depth
RETURN startNode(r).key, endNode(r).key, r.on, depth
"""
HISTORY = """
MATCH (c:Clause {key: $key, path: $path})
OPTIONAL MATCH (c)-[:EQUIVALENT_TO*1..5]->(old:Clause)
WITH c, collect(DISTINCT old) AS olds
UNWIND [c] + olds AS clause
OPTIONAL MATCH (s:Instrument)-[r:CHANGED]->(clause)
RETURN clause.key, clause.path, s.key, r.kind, r.on
"""
LINKED = """
MATCH p = (a:Clause {key: $key, path: $path})-[:REFERS_TO*1..3]->(b:Clause)
WHERE a <> b
  AND all(r IN relationships(p) WHERE r.from <= $day AND (r.to IS NULL OR $day < r.to))
  AND all(n IN nodes(p)[1..] WHERE EXISTS {
        (n)-[:HAS]->(v:Version) WHERE v.from <= $day AND (v.to IS NULL OR $day < v.to) })
RETURN b.path, min(length(p))
"""

COPY = {
    "UNWIND $rows AS r CREATE (:Instrument {id: r.id, key: r.key})": """
        SELECT id, instrument_key AS key FROM instruments""",
    "UNWIND $rows AS r CREATE (:Clause {id: r.id, key: r.key, path: r.path})": """
        SELECT p.id, i.instrument_key AS key, p.path
        FROM provisions p JOIN instruments i ON i.id = p.instrument_id""",
    """UNWIND $rows AS r MATCH (c:Clause {id: r.id})
       CREATE (c)-[:HAS]->(:Version {from: r.start, to: r.stop})""": """
        SELECT provision_id AS id, lower(valid_period) AS start, upper(valid_period) AS stop
        FROM provision_versions""",
    """UNWIND $rows AS r MATCH (s:Instrument {id: r.s}), (t:Instrument {id: r.t})
       CREATE (s)-[:ACTS_ON {type: r.type, on: r.day}]->(t)""": """
        SELECT source_instrument_id AS s, target_instrument_id AS t, relation_type AS type,
               effective_on AS day
        FROM relations WHERE relation_type IN ('AMENDS', 'SUPERSEDES')""",
    """UNWIND $rows AS r MATCH (s:Instrument {id: r.s}), (c:Clause {id: r.t})
       CREATE (s)-[:CHANGED {kind: r.kind, on: r.day}]->(c)""": """
        SELECT source_instrument_id AS s, target_provision_id AS t, change_kind AS kind,
               effective_on AS day
        FROM relations WHERE relation_type IN ('AMENDS', 'WITHDRAWS')""",
    """UNWIND $rows AS r MATCH (s:Clause {id: r.s}), (t:Clause {id: r.t})
       CREATE (s)-[:EQUIVALENT_TO]->(t)""": """
        SELECT source_provision_id AS s, target_provision_id AS t
        FROM relations WHERE relation_type = 'EQUIVALENT_TO'""",
    """UNWIND $rows AS r MATCH (s:Clause {id: r.s}), (t:Clause {id: r.t})
       CREATE (s)-[:REFERS_TO {from: r.start, to: r.stop}]->(t)""": """
        SELECT r.source_provision_id AS s, r.target_provision_id AS t,
               r.effective_on AS start, upper(v.valid_period) AS stop
        FROM relations r JOIN provision_versions v ON v.provision_id = r.source_provision_id
             AND lower(v.valid_period) = r.effective_on
        WHERE r.relation_type = 'REFERS_TO' AND r.confidence = 1""",
}


def main() -> None:
    session = make_session_factory(make_engine())()
    driver = GraphDatabase.driver("bolt://localhost:7687", auth=None)
    graph = driver.session()
    if graph.run("MATCH (n) RETURN count(n)").single(strict=True)[0]:
        raise SystemExit("this Neo4j already holds data; use an empty one")

    begin = time.perf_counter()
    for name, prop in (("Instrument", "id"), ("Instrument", "key"), ("Clause", "id")):
        graph.run(f"CREATE INDEX FOR (n:{name}) ON (n.{prop})").consume()
    graph.run("CREATE INDEX FOR (n:Clause) ON (n.key, n.path)").consume()
    graph.run("CALL db.awaitIndexes()").consume()
    for cypher, sql in COPY.items():
        rows = [dict(r) for r in session.execute(text(sql)).mappings()]
        graph.run(cypher, rows=rows).consume()
    print(f"copied to Neo4j in {time.perf_counter() - begin:.1f} s\n")

    def cypher_rows(query: str, **kw: Any) -> set[tuple[Any, ...]]:
        return {
            tuple(v.to_native() if hasattr(v, "to_native") else v for v in r.values())
            for r in graph.run(query, **kw)
        }

    def history_sql(key: str, path: str) -> set[tuple[Any, ...]]:
        out: set[tuple[Any, ...]] = set()
        older = counterparts(session, key, path, "older")
        for k, p in [(key, path), *((c.instrument_key, c.path) for c in older)]:
            changes = clause_changes(session, k, p)
            out |= {(k, p, c.source_key, c.kind, c.effective_on) for c in changes}
            if not changes:
                out.add((k, p, None, None, None))
        return out

    clauses = [
        (k, p)
        for k, p in session.execute(
            text(
                "SELECT instrument_key, path FROM provisions p JOIN instruments i "
                "ON i.id = p.instrument_id WHERE instrument_type LIKE '%direction' ORDER BY 1, 2"
            )
        )
    ]
    directions = sorted({k for k, _ in clauses})
    tasks: list[tuple[str, list[tuple[Any, ...]], Callable[..., Any], Callable[..., Any]]] = [
        (
            "amendment chain of a document",
            [(k,) for k in directions],
            lambda k: {
                (c.source_key, c.target_key, c.effective_on, c.depth)
                for c in amendment_chain(session, k)
            },
            lambda k: cypher_rows(CHAIN, key=k),
        ),
        (
            "history of a clause, older direction included",
            clauses,
            history_sql,
            lambda k, p: cypher_rows(HISTORY, key=k, path=p),
        ),
        (
            f"clauses within {HOPS} references, on a day",
            [(k, p, d) for k, p in clauses for d in DAYS],
            lambda k, p, d: set(linked_clauses(session, k, p, d, HOPS)),
            lambda k, p, d: cypher_rows(LINKED, key=k, path=p, day=d),
        ),
    ]
    print("| Question | Inputs | Equal answers | PostgreSQL median / p95 | Neo4j median / p95 |")
    print("|---|---|---|---|---|")
    for name, inputs, sql_fn, cypher_fn in tasks:
        times: dict[str, list[float]] = {"sql": [], "cypher": []}
        equal = 0
        sql_fn(*inputs[0]), cypher_fn(*inputs[0])  # the first call also pays for planning
        for round_no in range(ROUNDS if len(inputs) < 10 else 1):
            for args in inputs:
                t0 = time.perf_counter()
                a = sql_fn(*args)
                t1 = time.perf_counter()
                b = cypher_fn(*args)
                times["sql"].append(t1 - t0)
                times["cypher"].append(time.perf_counter() - t1)
                equal += round_no == 0 and a == b
        cells = [
            f"{1000 * median(t):.1f} / {1000 * quantiles(t, n=20)[-1]:.1f} ms"
            for t in times.values()
        ]
        print(f"| {name} | {len(inputs)} | {equal} | {cells[0]} | {cells[1]} |")
    driver.close()


if __name__ == "__main__":
    main()
