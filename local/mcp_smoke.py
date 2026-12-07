"""Actual MCP stdio protocol smoke; no account credentials needed."""
import asyncio
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    env={k:v for k,v in os.environ.items() if k not in ("COOKIDOO_EMAIL","COOKIDOO_PASSWORD","COOKIDOO_MEMORY_DB")}
    params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name("mcp_readonly.py").resolve())],env=env)
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools=await session.list_tools()
            names=sorted(t.name for t in tools.tools)
            assert names==sorted(["capabilities","search_recipes","list_collections","list_created_recipes","get_recipe_details","get_planned_calendar","get_cooking_history","get_recipe_interactions","get_family_memory_summary","get_family_memory_context","get_family_analytics","discover_cookidoo","generate_family_scenarios"]),names
            result=await session.call_tool("capabilities",{})
            assert not result.isError
            print("MCP tools:",", ".join(names))
            print("Capabilities:",json.dumps(result.structuredContent or [c.model_dump() for c in result.content],ensure_ascii=False))
            print("PASS: MCP stdio discovery and invocation; no live Cookidoo login.")

if __name__=="__main__":
    asyncio.run(main())
