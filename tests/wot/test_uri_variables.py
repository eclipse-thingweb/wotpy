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
from wotpy.wot.constants import WOT_TD_CONTEXT_URL_V1_1
from wotpy.wot.consumed.thing import ConsumedThing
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
        "uriVariables": {"id": {"type": "string"}},
        "properties": {
            "level": {
                "type": "number",
                "observable": True,
                "uriVariables": {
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
        "events": {
            "alarm": {
                "uriVariables": {"zone": {"type": "string"}},
                "forms": forms("alarm{?zone}", ["subscribeevent"])
            }
        },
        "actions": {
            "level": {
                "uriVariables": {"id": {"type": "string", "default": "own"}},
                "forms": forms("level/reset{?id}", ["invokeaction"])
            },
            "scale": {
                "input": {"type": "number"},
                "output": {"type": "number"},
                "uriVariables": {
                    "factor": {"type": "integer"},
                    "mode": {"type": "string", "default": "fast"}
                },
                "forms": forms("scale/{factor}{?mode}", ["invokeaction"])
            }
        }
    })


@pytest_asyncio.fixture
async def consumed_thing(recording_server):
    """Consumes the URI template TD. Yields the consumed Thing and the recorded requests."""

    base_url, requests = recording_server
    servient = Servient(catalogue_port=None)
    wot = await servient.start()

    yield wot.consume(build_td(base_url).to_str()), requests

    await servient.shutdown()


def recorded_uris(requests):
    return [(method, uri) for method, uri, _ in requests]


@pytest.mark.asyncio
async def test_affordances_expand_uri_variables(consumed_thing):
    """Reading, writing and invoking expand the URI template of the form."""

    consumed, requests = consumed_thing
    level = consumed.properties["level"]

    await level.read(options={"uriVariables": {"id": "a b", "unit": "m"}})
    await level.write(1, options={"uriVariables": {"id": "b"}})
    await consumed.actions["scale"].invoke(2, options={"uriVariables": {"factor": 5, "mode": "slow"}})
    await consumed.read_property("level", options={"uriVariables": {"unit": "km"}})

    assert recorded_uris(requests) == [
        ("GET", "/level?id=a%20b&unit=m"),
        ("PUT", "/level?id=b"),
        ("POST", "/scale/5?mode=slow"),
        ("GET", "/level?unit=km"),
    ]


@pytest.mark.asyncio
async def test_defaults_and_missing_uri_variables(consumed_thing):
    """TD defaults fill the gaps and variables without a value are left out."""

    consumed, requests = consumed_thing

    await consumed.actions["scale"].invoke(2, options={"uriVariables": {"factor": 3}})
    await consumed.properties["level"].read()
    await consumed.properties["plain"].read()

    assert recorded_uris(requests) == [
        ("POST", "/scale/3?mode=fast"),
        ("GET", "/level"),
        ("GET", "/plain"),
    ]


@pytest.mark.asyncio
async def test_undeclared_uri_variable(consumed_thing):
    """A variable that the TD does not declare is rejected before any request."""

    consumed, requests = consumed_thing

    with pytest.raises(ValueError):
        await consumed.properties["level"].read(options={"uriVariables": {"color": "red"}})

    assert requests == []


@pytest.mark.asyncio
async def test_consumed_td_is_not_modified(consumed_thing):
    """Expanding the hrefs for one call leaves the consumed TD untouched."""

    consumed, requests = consumed_thing
    before = consumed.td.to_str()

    await consumed.properties["level"].read(options={"uriVariables": {"id": "x"}})
    await consumed.properties["level"].read(options={"uriVariables": {"id": "y"}})

    assert consumed.td.to_str() == before
    assert [uri for _, uri in recorded_uris(requests)] == ["/level?id=x", "/level?id=y"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind, name, variable, path", [
    ("properties", "level", "id", "/level/observe?id=water"),
    ("events", "alarm", "zone", "/alarm?zone=water"),
])
async def test_subscriptions_expand_uri_variables(consumed_thing, kind, name, variable, path):
    """Observing a property and subscribing to an event expand the URI template."""

    consumed, requests = consumed_thing
    first_event = asyncio.get_running_loop().create_future()

    subscription = getattr(consumed, kind)[name].subscribe(
        lambda event: first_event.done() or first_event.set_result(event),
        options={"uriVariables": {variable: "water"}})

    await asyncio.wait_for(first_event, timeout=10)
    subscription.dispose()

    assert recorded_uris(requests)[0] == ("GET", path)


@pytest.mark.asyncio
async def test_same_name_in_properties_and_actions(consumed_thing):
    """An Action uses its own variables when a Property has the same name, and
    a variable declared on the Interaction overrides the Thing level one."""

    consumed, requests = consumed_thing

    await consumed.actions["level"].invoke(1)
    await consumed.actions["level"].invoke(1, options={"uriVariables": {"id": "x"}})

    assert recorded_uris(requests) == [
        ("POST", "/level/reset?id=own"),
        ("POST", "/level/reset?id=x"),
    ]


@pytest.mark.asyncio
async def test_malformed_template_in_another_form(consumed_thing):
    """A form with a malformed template does not stop the others from working."""

    consumed, requests = consumed_thing
    doc = consumed.td.to_dict()
    doc["properties"]["plain"]["forms"].append(
        {"href": "other://localhost/x{a b}", "op": ["readproperty"]})
    other = ConsumedThing(consumed.servient, ThingDescription(doc))

    await other.read_property("plain")

    assert recorded_uris(requests) == [("GET", "/plain")]


@pytest.mark.asyncio
async def test_variable_used_in_href_but_not_declared(consumed_thing):
    """A variable that only appears in a form href is rejected, the TD has to declare it."""

    consumed, requests = consumed_thing
    doc = consumed.td.to_dict()
    doc["properties"]["plain"]["forms"][0]["href"] += "{?extra}"
    other = ConsumedThing(consumed.servient, ThingDescription(doc))

    with pytest.raises(ValueError):
        await other.read_property("plain", options={"uriVariables": {"extra": "1"}})

    assert requests == []
