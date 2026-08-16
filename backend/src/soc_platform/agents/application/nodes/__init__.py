"""One module per graph node (docs/architecture/02-folder-structure.md's
`agents/application/nodes/` layout), each exposing a `NODE_NAME` constant
and an async `run(state: AgentState) -> dict` — the exact callable shape
`langgraph.graph.StateGraph.add_node` expects. `graph.py` is the only
importer of these; nothing here imports `langgraph` itself, keeping the
framework dependency at exactly one file.
"""
