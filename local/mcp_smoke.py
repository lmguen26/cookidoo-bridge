"""Actual MCP stdio protocol smoke; no account credentials needed."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile

import family_memory as memory
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    with tempfile.TemporaryDirectory() as home:
        db = memory.initialize(Path(home) / "fixture.sqlite3")
        with memory.write(db) as c:
            memory.upsert_recipe(c, {"kind": "official", "id": "r1", "title": "Recette synthétique"})
        await qualify(db)


def response_data(result):
    assert not result.isError, result
    return result.structuredContent or json.loads(result.content[0].text)


async def qualify(db):
    env={k:v for k,v in os.environ.items() if k not in ("COOKIDOO_EMAIL","COOKIDOO_PASSWORD","COOKIDOO_MEMORY_DB")}
    env["COOKIDOO_MEMORY_DB"] = str(db)
    params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name("mcp_readonly.py").resolve())],env=env)
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools=await session.list_tools()
            names=sorted(t.name for t in tools.tools)
            assert names==sorted(["capabilities","search_recipes","list_collections","list_created_recipes","get_recipe_details","get_planned_calendar","get_cooking_history","get_recipe_interactions","get_family_memory_summary","get_family_memory_context","get_family_analytics","discover_cookidoo","generate_family_scenarios","get_local_calendar","get_local_inventory","get_local_ingredient_needs","get_local_recipe_versions","get_local_cooklang_recipe"]),names
            result=await session.call_tool("capabilities",{})
            assert response_data(result)["version"] == "0.8.1.1"
            scenarios = response_data(await session.call_tool(
                "generate_family_scenarios", {"start_date": "2026-01-04", "days": 30}
            ))
            assert set(scenarios["scenarios"]) == {"continuity", "balance", "discovery"}
            assert all(len(days) == 30 and days[0]["main"]["id"] == "r1"
                       for days in scenarios["scenarios"].values())
            local = response_data(await session.call_tool("get_local_inventory",{}))
            assert local == {"ingredients":[],"stock":[]}
            print("MCP tools:",", ".join(names))
            print("Capabilities:",json.dumps(result.structuredContent or [c.model_dump() for c in result.content],ensure_ascii=False))
            print("PASS: MCP stdio discovery and local 30-day scenarios.")

if __name__=="__main__":
    asyncio.run(main())
