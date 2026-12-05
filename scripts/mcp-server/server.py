"""Read a bounded aggregate of MADLAB's public landing-page demo templates."""

import asyncio
from typing import Annotated, Any, Literal

import httpx
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)
from pydantic import BaseModel, ConfigDict, Field

DEMO_CATALOGUE_URL = "https://madlab.quest/api/demo-projects"
MAX_BODY_BYTES = 32 * 1024
MAX_TEMPLATES = 16
Category = Literal["academic", "creative", "personal", "professional"]


class SourceTemplate(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    id: Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)]
    category: Category
    task_count: Annotated[int, Field(alias="taskCount", ge=1, le=250)]
    days_until_event: Annotated[int, Field(alias="daysUntilEvent", ge=1, le=365)]


class SourceCatalogue(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    success: Literal[True]
    data: Annotated[list[SourceTemplate], Field(min_length=1, max_length=MAX_TEMPLATES)]


class CategoryCoverage(BaseModel):
    category: Category
    templates: int
    min_task_count: int
    max_task_count: int
    min_lead_days: int
    max_lead_days: int


class DemoCoverage(BaseModel):
    total_templates: int
    categories: list[CategoryCoverage]


async def read_coverage(
    transport: httpx.AsyncBaseTransport | None = None,
) -> DemoCoverage:
    body = bytearray()
    async with asyncio.timeout(8):
        async with httpx.AsyncClient(
            timeout=5, follow_redirects=False, trust_env=False, transport=transport
        ) as client:
            async with client.stream(
                "GET",
                DEMO_CATALOGUE_URL,
                headers={"Accept": "application/json", "Accept-Encoding": "identity"},
            ) as response:
                response.raise_for_status()
                media_type = response.headers.get("content-type", "").partition(";")[0]
                encoding = response.headers.get("content-encoding", "identity")
                if (
                    media_type.strip().lower() != "application/json"
                    or encoding.lower() != "identity"
                ):
                    raise ValueError("Unexpected catalogue format.")
                async for chunk in response.aiter_raw(chunk_size=4096):
                    if len(body) + len(chunk) > MAX_BODY_BYTES:
                        raise ValueError("The catalogue exceeds its response limit.")
                    body.extend(chunk)

    catalogue = SourceCatalogue.model_validate_json(body)
    if len({template.id for template in catalogue.data}) != len(catalogue.data):
        raise ValueError("The catalogue contains duplicate entries.")

    grouped: dict[Category, list[SourceTemplate]] = {}
    for template in catalogue.data:
        grouped.setdefault(template.category, []).append(template)
    return DemoCoverage(
        total_templates=len(catalogue.data),
        categories=[
            CategoryCoverage(
                category=category,
                templates=len(templates),
                min_task_count=min(t.task_count for t in templates),
                max_task_count=max(t.task_count for t in templates),
                min_lead_days=min(t.days_until_event for t in templates),
                max_lead_days=max(t.days_until_event for t in templates),
            )
            for category, templates in sorted(grouped.items())
        ],
    )


TOOL = Tool(
    name="get_public_demo_template_coverage",
    description="Read public demo template counts and task and lead-day ranges by category.",
    inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
    outputSchema=DemoCoverage.model_json_schema(mode="serialization"),
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    ),
)


async def list_tools(
    _context: ServerRequestContext[Any], _params: PaginatedRequestParams | None
) -> ListToolsResult:
    return ListToolsResult(tools=[TOOL])


async def call_tool(
    _context: ServerRequestContext[Any], params: CallToolRequestParams
) -> CallToolResult:
    if params.name != TOOL.name or params.arguments:
        return CallToolResult(
            isError=True,
            content=[
                TextContent(type="text", text=f"Use {TOOL.name} without arguments.")
            ],
        )
    try:
        coverage = await read_coverage()
    except (httpx.HTTPError, TimeoutError, ValueError):
        return CallToolResult(
            isError=True,
            content=[
                TextContent(
                    type="text", text="The public demo catalogue is unavailable."
                )
            ],
        )
    return CallToolResult(
        content=[TextContent(type="text", text=coverage.model_dump_json())],
        structuredContent=coverage.model_dump(mode="json"),
    )


async def main() -> None:
    server = Server(
        "madlab-public-demo",
        version="0.1.0",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
