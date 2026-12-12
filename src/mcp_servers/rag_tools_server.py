"""FastMCP server exposing the 5 Agentic RAG Tools."""
from mcp.server.fastmcp import FastMCP
from src.mcp_servers.rag_tools import (
    chunk_ranker_tool,
    rag_evaluator_tool,
    response_synthesizer_tool,
    semantic_retriever_tool,
    vector_indexer_tool,
)

mcp = FastMCP("invoice-rag-tools")

mcp.tool()(vector_indexer_tool)
mcp.tool()(semantic_retriever_tool)
mcp.tool()(chunk_ranker_tool)
mcp.tool()(response_synthesizer_tool)
mcp.tool()(rag_evaluator_tool)


if __name__ == "__main__":
    mcp.run()
