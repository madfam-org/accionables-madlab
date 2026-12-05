import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

import httpx
from mcp import Client, StdioServerParameters
from server import DEMO_CATALOGUE_URL, MAX_BODY_BYTES, TOOL, read_coverage

FIXTURE = {
    "success": True,
    "data": [
        {"id": "demo-a", "category": "creative", "taskCount": 7, "daysUntilEvent": 8},
        {"id": "demo-b", "category": "creative", "taskCount": 3, "daysUntilEvent": 12},
    ],
}
EXPECTED = {
    "total_templates": 2,
    "categories": [
        {
            "category": "creative",
            "templates": 2,
            "min_task_count": 3,
            "max_task_count": 7,
            "min_lead_days": 8,
            "max_lead_days": 12,
        },
    ],
}


def catalogue_response(body: bytes) -> httpx.Response:
    return httpx.Response(
        200,
        headers={"content-type": "application/json; charset=utf-8"},
        stream=httpx.ByteStream(body),
    )


class CatalogueTests(unittest.IsolatedAsyncioTestCase):
    async def test_projects_only_anonymous_category_summary(self):
        fixture = json.loads(json.dumps(FIXTURE))
        fixture["data"][0]["event"] = {"name": "Synthetic will not appear"}

        def handle(request):
            self.assertEqual(str(request.url), DEMO_CATALOGUE_URL)
            self.assertEqual(request.method, "GET")
            self.assertNotIn("cookie", request.headers)
            self.assertNotIn("authorization", request.headers)
            return catalogue_response(json.dumps(fixture).encode())

        result = await read_coverage(httpx.MockTransport(handle))
        self.assertEqual(result.model_dump(), EXPECTED)

    async def test_refuses_redirects_without_a_second_request(self):
        seen = []

        def handle(request):
            seen.append(str(request.url))
            return httpx.Response(302, headers={"location": "https://example.invalid/"})

        with self.assertRaises(httpx.HTTPStatusError):
            await read_coverage(httpx.MockTransport(handle))
        self.assertEqual(seen, [DEMO_CATALOGUE_URL])

    async def test_refuses_oversized_invalid_or_duplicate_data(self):
        invalid_catalogue = {
            **FIXTURE,
            "data": [{**FIXTURE["data"][0], "taskCount": True}],
        }
        duplicate_catalogue = {**FIXTURE, "data": FIXTURE["data"][:1] * 2}
        for body in (
            b" " * (MAX_BODY_BYTES + 1),
            json.dumps(invalid_catalogue).encode(),
            json.dumps(duplicate_catalogue).encode(),
        ):
            with self.subTest(length=len(body)):
                with self.assertRaises(ValueError):
                    await read_coverage(
                        httpx.MockTransport(lambda _request: catalogue_response(body))
                    )

    async def test_installed_stdio_advertises_only_the_read_and_refuses_arguments(self):
        launcher = dedent(
            """
            import runpy
            import sys
            import httpx

            def get_fixture(request):
                assert request.method == "GET"
                assert str(request.url) == "https://madlab.quest/api/demo-projects"
                return httpx.Response(
                    200, headers={"content-type": "application/json"},
                    stream=httpx.ByteStream(sys.argv[2].encode()),
                )

            original = httpx.AsyncClient
            def mocked_client(**kwargs):
                kwargs["transport"] = httpx.MockTransport(get_fixture)
                return original(**kwargs)

            httpx.AsyncClient = mocked_client
            runpy.run_path(sys.argv[1], run_name="__main__")
            """
        )
        with tempfile.TemporaryDirectory() as scratch:
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-B",
                    "-I",
                    "-c",
                    launcher,
                    str(Path(__file__).resolve().with_name("server.py")),
                    json.dumps(FIXTURE),
                ],
                cwd=scratch,
            )
            async with asyncio.timeout(10):
                async with Client(params, mode="legacy") as client:
                    tools = (await client.list_tools()).tools
                    self.assertEqual([tool.name for tool in tools], [TOOL.name])
                    self.assertTrue(tools[0].annotations.read_only_hint)
                    result = await client.call_tool(TOOL.name, {})
                    self.assertFalse(result.is_error)
                    self.assertEqual(result.structured_content, EXPECTED)
                    for name, arguments in (
                        (TOOL.name, {"url": "https://example.invalid/"}),
                        ("list_projects", {}),
                    ):
                        refusal = await client.call_tool(name, arguments)
                        self.assertTrue(refusal.is_error)
