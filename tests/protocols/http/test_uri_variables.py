#!/usr/bin/env python

# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# Permission is hereby granted, free of charge, to any person obtaining a copy of
# this software and associated documentation files (the "Software"), to deal in
# the Software without restriction, including without limitation the rights to
# use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
# the Software, and to permit persons to whom the Software is furnished to do so,
# subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS
# FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
# COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER
# IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
# CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
#
# SPDX-License-Identifier: MIT

import asyncio
import json

import pytest
import pytest_asyncio
import tornado.httpserver
import tornado.web

from tests.utils import find_free_port
from wotpy.protocols.http.client import HTTPClient
from wotpy.wot.constants import WOT_TD_CONTEXT_URL_V1_1
from wotpy.wot.servient import Servient
from wotpy.wot.td import ThingDescription


class RecordingHandler(tornado.web.RequestHandler):
    """Records the requests it receives and answers with a fixed JSON value."""

    def initialize(self, requests, response):
        self._requests = requests
        self._response = response

    def _handle(self):
        self._requests.append((self.request.method, self.request.uri, self.request.body))
        self.set_header("Content-Type", "application/json")
        # Actions answer with an object, properties with a plain value
        self.write(json.dumps({"result": self._response} if self.request.method == "POST" else self._response))

    get = put = post = _handle


@pytest_asyncio.fixture
async def recording_server():
    """Starts an HTTP server that records the requests it receives.
    Yields the base URL and the list of recorded (method, uri, body) tuples."""

    port = find_free_port()
    requests = []
    app = tornado.web.Application([
        (r"/.*", RecordingHandler, {"requests": requests, "response": 42})
    ])
    server = tornado.httpserver.HTTPServer(app)
    server.listen(port, address="127.0.0.1")

    yield "http://127.0.0.1:{}".format(port), requests

    server.stop()
    await server.close_all_connections()


def build_td(base_url):
    """Builds a Thing Description whose forms use URI templates."""

    def forms(path, ops):
        return [{
            "href": "{}/{}".format(base_url, path),
            "op": ops,
            "contentType": "application/json"
        }]

    return ThingDescription({
        "@context": [WOT_TD_CONTEXT_URL_V1_1],
        "id": "urn:uuid:3d1e2f8a-6b0e-4c55-9d53-8a5d1d0c6a11",
        "title": "uri-variables-thing",
        "securityDefinitions": {"nosec_sc": {"scheme": "nosec"}},
        "security": "nosec_sc",
        "properties": {
            "level": {
                "type": "number",
                "observable": True,
                "uriVariables": {
                    "id": {"type": "string"},
                    "unit": {"type": "string"}
                },
                "forms": forms("level{?id,unit}", ["readproperty", "writeproperty"]) + forms(
                    "level/observe{?id}", ["observeproperty"])
            },
            "plain": {
                "type": "number",
                "forms": forms("plain", ["readproperty"])
            }
        },
        "actions": {
            "scale": {
                "input": {"type": "number"},
                "output": {"type": "number"},
                "uriVariables": {"factor": {"type": "integer"}},
                "forms": forms("scale/{factor}{?mode}", ["invokeaction"])
            }
        }
    })


@pytest.mark.asyncio
async def test_read_property_uri_variables(recording_server):
    """The HTTP client expands URI templates when reading a property."""

    base_url, requests = recording_server
    td = build_td(base_url)

    value = await HTTPClient().read_property(
        td, "level", uri_variables={"id": "a b", "unit": "cm"})

    assert value == 42
    assert requests == [("GET", "/level?id=a%20b&unit=cm", b"")]


@pytest.mark.asyncio
async def test_read_property_without_uri_variables(recording_server):
    """Template variables that are not given are left out of the request."""

    base_url, requests = recording_server
    td = build_td(base_url)

    await HTTPClient().read_property(td, "level")
    await HTTPClient().read_property(td, "level", uri_variables={"id": "x"})
    await HTTPClient().read_property(td, "plain")

    assert [uri for _, uri, _ in requests] == ["/level", "/level?id=x", "/plain"]


@pytest.mark.asyncio
async def test_write_property_uri_variables(recording_server):
    """The HTTP client expands URI templates when writing a property."""

    base_url, requests = recording_server
    td = build_td(base_url)

    await HTTPClient().write_property(td, "level", 7, uri_variables={"id": "water"})

    assert requests == [("PUT", "/level?id=water", b"7")]


@pytest.mark.asyncio
async def test_invoke_action_uri_variables(recording_server):
    """The HTTP client expands URI templates when invoking an action."""

    base_url, requests = recording_server
    td = build_td(base_url)

    result = await HTTPClient().invoke_action(
        td, "scale", 2, uri_variables={"factor": 3, "mode": "fast"})

    assert result == {"result": 42}
    assert requests == [("POST", "/scale/3?mode=fast", b"2")]


@pytest.mark.asyncio
async def test_on_property_change_uri_variables(recording_server):
    """The HTTP client expands URI templates when observing a property."""

    base_url, requests = recording_server
    td = build_td(base_url)

    first_event = asyncio.get_running_loop().create_future()
    subscription = HTTPClient().on_property_change(
        td, "level", uri_variables={"id": "water"}
    ).subscribe(lambda event: first_event.done() or first_event.set_result(event))

    event = await asyncio.wait_for(first_event, timeout=10)
    subscription.dispose()

    assert event.data.value == 42
    assert requests[0] == ("GET", "/level/observe?id=water", b"")


@pytest.mark.asyncio
async def test_consumed_thing_uri_variables(recording_server):
    """URI variables given through the ConsumedThing API reach the HTTP client."""

    base_url, requests = recording_server
    servient = Servient(catalogue_port=None)
    wot = await servient.start()

    try:
        consumed = wot.consume(build_td(base_url).to_str())
        level = consumed.properties["level"]

        await level.read(uri_variables={"id": "a", "unit": "m"})
        await level.write(1, uri_variables={"id": "b"})
        await consumed.actions["scale"].invoke(2, uri_variables={"factor": 5})
        await consumed.read_property("level", uri_variables={"unit": "km"})
    finally:
        await servient.shutdown()

    assert [(method, uri) for method, uri, _ in requests] == [
        ("GET", "/level?id=a&unit=m"),
        ("PUT", "/level?id=b"),
        ("POST", "/scale/5"),
        ("GET", "/level?unit=km"),
    ]
