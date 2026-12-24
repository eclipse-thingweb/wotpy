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

"""Tests for URI variables on the HTTP server side."""

import json
import uuid

import pytest
import pytest_asyncio
import tornado.httpclient

from tests.utils import find_free_port
from wotpy.protocols.enums import InteractionVerbs
from wotpy.protocols.http.server import HTTPServer
from wotpy.protocols.utils import expand_uri_template
from wotpy.wot.constants import WOT_TD_CONTEXT_URL_V1_1
from wotpy.wot.dictionaries.interaction import (
    ActionFragmentDict,
    EventFragmentDict,
    PropertyFragmentDict,
)
from wotpy.wot.dictionaries.thing import ThingFragment
from wotpy.wot.exposed.thing import ExposedThing
from wotpy.wot.servient import Servient
from wotpy.wot.thing import Thing


@pytest_asyncio.fixture
async def uri_server():
    """HTTP server with a Thing whose interactions declare URI variables.
    Returns the server, the Thing and a list where the handlers record their calls."""

    calls = []
    thing_fragment = ThingFragment({
        "@context": [WOT_TD_CONTEXT_URL_V1_1],
        "id": uuid.uuid4().urn,
        "title": uuid.uuid4().hex,
        "securityDefinitions": {"nosec_sc": {"scheme": "nosec"}},
        "security": "nosec_sc",
        "uriVariables": {"unit": {"type": "string", "default": "celsius"}},
    })
    exposed_thing = ExposedThing(servient=Servient(), thing=Thing(thing_fragment=thing_fragment))

    async def read_level(options):
        calls.append(("read", options))
        return 1

    async def write_level(value, options):
        calls.append(("write", value, options))

    async def read_plain(options):
        calls.append(("plain", options))
        return 2

    exposed_thing.add_property("level", PropertyFragmentDict({
        "type": "integer",
        "observable": True,
        "uriVariables": {
            "id": {"type": "string"},
            "count": {"type": "integer"},
            "ratio": {"type": "number"},
            "flag": {"type": "boolean"},
        },
    }), value=0)
    exposed_thing.set_property_read_handler("level", read_level)
    exposed_thing.set_property_write_handler("level", write_level)

    exposed_thing.add_property("plain", PropertyFragmentDict({
        "type": "integer",
        "uriVariables": {"id": {"type": "string"}},
    }), value=0)
    exposed_thing.set_property_read_handler("plain", read_plain)

    async def read_free(options):
        calls.append(("free", options))
        return 3

    exposed_thing.add_property("free", PropertyFragmentDict({
        "type": "integer",
        "uriVariables": {
            "note": {"description": "free text"},
            "kinds": {"type": "array"},
            "blob": {"type": "object"},
        },
    }), value=0)
    exposed_thing.set_property_read_handler("free", read_free)

    async def scale(value, options):
        calls.append(("invoke", value, options))
        return value

    exposed_thing.add_action("scale", ActionFragmentDict({
        "input": {"type": "number"},
        "output": {"type": "number"},
        "uriVariables": {"factor": {"type": "integer"}},
    }), scale)

    exposed_thing.add_event("alarm", EventFragmentDict({
        "type": "object",
        "uriVariables": {"zone": {"type": "string"}},
    }))

    server = HTTPServer(port=find_free_port())
    server.add_exposed_thing(exposed_thing)
    await server.start()

    yield server, exposed_thing, calls

    await server.stop()


def _href(server, exposed_thing, interaction_name, kind, verb):
    interaction = getattr(exposed_thing.thing, kind)[interaction_name]
    forms = server.build_forms("localhost", interaction)
    return next(form.href for form in forms if verb in form.op)


async def _fetch(href, variables=None, **kwargs):
    url = expand_uri_template(href, variables or {})
    request = tornado.httpclient.HTTPRequest(url, **kwargs)
    return await tornado.httpclient.AsyncHTTPClient().fetch(request, raise_error=False)


@pytest.mark.asyncio
async def test_forms_list_the_declared_uri_variables(uri_server):
    """The form hrefs end with a URI template of the declared variables, the Thing's included."""

    server, thing, _ = uri_server

    read_href = _href(server, thing, "level", "properties", InteractionVerbs.READ_PROPERTY)
    observe_href = _href(server, thing, "level", "properties", InteractionVerbs.OBSERVE_PROPERTY)
    invoke_href = _href(server, thing, "scale", "actions", InteractionVerbs.INVOKE_ACTION)
    event_href = _href(server, thing, "alarm", "events", InteractionVerbs.SUBSCRIBE_EVENT)

    assert read_href.endswith("/property/level{?unit,id,count,ratio,flag}")
    assert observe_href.endswith("/property/level/subscription{?unit,id,count,ratio,flag}")
    assert invoke_href.endswith("/action/scale{?unit,factor}")
    assert event_href.endswith("/event/alarm/subscription{?unit,zone}")


@pytest.mark.asyncio
async def test_property_read_gets_cast_uri_variables(uri_server):
    """Query variables are cast to their declared types and passed to the read handler."""

    server, thing, calls = uri_server
    href = _href(server, thing, "level", "properties", InteractionVerbs.READ_PROPERTY)
    variables = {"id": "a b", "count": 3, "ratio": 0.5, "flag": "true"}

    response = await _fetch(href, variables, method="GET")

    assert response.code == 200
    assert calls == [("read", {"uriVariables": {
        "unit": "celsius",
        "id": "a b",
        "count": 3,
        "ratio": 0.5,
        "flag": True,
    }})]


@pytest.mark.asyncio
async def test_default_values_apply_without_a_query(uri_server):
    """Declared defaults are passed when the request has no query."""

    server, thing, calls = uri_server
    href = _href(server, thing, "level", "properties", InteractionVerbs.READ_PROPERTY)

    response = await _fetch(href, method="GET")

    assert response.code == 200
    assert calls == [("read", {"uriVariables": {"unit": "celsius"}})]


@pytest.mark.asyncio
async def test_property_write_gets_uri_variables(uri_server):
    """URI variables reach the write handler."""

    server, thing, calls = uri_server
    href = _href(server, thing, "level", "properties", InteractionVerbs.WRITE_PROPERTY)

    response = await _fetch(href, {"id": "x"}, method="PUT", body=json.dumps(5))

    assert response.code == 200
    assert calls == [("write", 5, {"uriVariables": {"unit": "celsius", "id": "x"}})]


@pytest.mark.asyncio
async def test_action_invoke_gets_uri_variables(uri_server):
    """URI variables reach the action handler."""

    server, thing, calls = uri_server
    href = _href(server, thing, "scale", "actions", InteractionVerbs.INVOKE_ACTION)

    response = await _fetch(href, {"factor": 4}, method="POST", body=json.dumps(2))

    assert response.code == 200
    assert json.loads(response.body) == 2
    assert calls == [("invoke", 2, {"uriVariables": {"unit": "celsius", "factor": 4}})]


@pytest.mark.asyncio
async def test_handler_always_gets_options(uri_server):
    """Handlers get the options argument even when the request has no query."""

    server, thing, calls = uri_server
    href = _href(server, thing, "plain", "properties", InteractionVerbs.READ_PROPERTY)

    response = await _fetch(href, method="GET")

    assert response.code == 200
    assert json.loads(response.body) == 2
    assert calls == [("plain", {"uriVariables": {"unit": "celsius"}})]


@pytest.mark.asyncio
async def test_variable_without_a_type_is_a_string(uri_server):
    """A declared variable with no type keeps its value as a string."""

    server, thing, calls = uri_server
    href = _href(server, thing, "free", "properties", InteractionVerbs.READ_PROPERTY)

    response = await _fetch(href, {"note": "7"}, method="GET")

    assert response.code == 200
    assert calls == [("free", {"uriVariables": {
        "unit": "celsius", "note": "7",
    }})]


@pytest.mark.asyncio
@pytest.mark.parametrize("variables", [{"kinds": "a"}, {"blob": "x"}])
async def test_array_and_object_variables_are_rejected(uri_server, variables):
    """The Thing Description does not allow array or object URI variables, so a value gives a 400."""

    server, thing, calls = uri_server
    href = _href(server, thing, "free", "properties", InteractionVerbs.READ_PROPERTY)

    response = await _fetch(href, variables, method="GET")

    assert response.code == 400
    assert calls == []


@pytest.mark.asyncio
async def test_all_properties_form_lists_the_thing_variables(uri_server):
    """The top-level form for all properties carries only the Thing's URI variables."""

    server, thing, _ = uri_server
    forms = server.build_top_level_forms("localhost", thing.thing)

    assert len(forms) == 1
    assert forms[0].href.endswith("/properties{?unit}")


@pytest.mark.asyncio
async def test_all_properties_read_passes_the_thing_variables(uri_server):
    """Thing-level variables reach the handler of each property that is read."""

    server, thing, calls = uri_server
    url = "http://localhost:{}/{}/properties?properties=plain&unit=kelvin".format(
        server.port, thing.url_name)

    response = await _fetch(url, method="GET")

    assert response.code == 200
    assert json.loads(response.body) == {"plain": 2}
    assert calls == [("plain", {"uriVariables": {"unit": "kelvin"}})]


@pytest.mark.asyncio
async def test_all_properties_read_uses_the_thing_default(uri_server):
    """Without a query, reading all properties passes the Thing-level default."""

    server, thing, calls = uri_server
    url = "http://localhost:{}/{}/properties".format(server.port, thing.url_name)

    response = await _fetch(url, method="GET")

    assert response.code == 200
    assert {call[0] for call in calls} == {"read", "plain", "free"}
    assert all(call[-1] == {"uriVariables": {"unit": "celsius"}} for call in calls)


@pytest.mark.asyncio
async def test_all_properties_write_passes_the_thing_variables(uri_server):
    """Thing-level variables reach the handler of each property that is written."""

    server, thing, calls = uri_server
    url = "http://localhost:{}/{}/properties?unit=kelvin".format(server.port, thing.url_name)

    response = await _fetch(
        url, method="PUT", headers={"Content-Type": "application/json"}, body=json.dumps({"level": 5}))

    assert response.code in (200, 204)
    assert calls == [("write", 5, {"uriVariables": {"unit": "kelvin"}})]


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["GET", "PUT"])
@pytest.mark.parametrize("query", ["id=x", "cache=1", "unit=kelvin&id=x"])
async def test_all_properties_rejects_other_variables(uri_server, method, query):
    """Property-level and undeclared variables give a 400 when reading or writing several properties."""

    server, thing, calls = uri_server
    url = "http://localhost:{}/{}/properties?{}".format(server.port, thing.url_name, query)
    kwargs = {"headers": {"Content-Type": "application/json"}, "body": "{}"} if method == "PUT" else {}

    response = await _fetch(url, method=method, **kwargs)

    assert response.code == 400
    assert calls == []


@pytest.mark.asyncio
async def test_variable_that_is_not_utf8_is_rejected(uri_server):
    """A value that cannot be decoded as UTF-8 gives a 400, not a server error."""

    server, thing, calls = uri_server
    href = _href(server, thing, "level", "properties", InteractionVerbs.READ_PROPERTY)

    response = await _fetch(href.split("{")[0] + "?id=%FF", method="GET")

    assert response.code == 400
    assert calls == []


@pytest.mark.asyncio
async def test_repeated_scalar_variable_is_rejected(uri_server):
    """A variable that is not an array can be given only once."""

    server, thing, calls = uri_server
    href = _href(server, thing, "level", "properties", InteractionVerbs.READ_PROPERTY)

    response = await _fetch(expand_uri_template(href, {}) + "?id=a&id=b", method="GET")

    assert response.code == 400
    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("variables", [
    {"other": "1"},
    {"count": "abc"},
    {"ratio": "abc"},
    {"flag": "yes"},
])
async def test_invalid_uri_variables_are_rejected(uri_server, variables):
    """Unknown variables and values of the wrong type give a 400 and no handler call."""

    server, thing, calls = uri_server
    href = _href(server, thing, "level", "properties", InteractionVerbs.READ_PROPERTY)
    base_href = href.split("{")[0]

    query = "&".join("{}={}".format(key, value) for key, value in variables.items())
    response = await _fetch(base_href + "?" + query, method="GET")

    assert response.code == 400
    assert calls == []


@pytest.mark.asyncio
async def test_unknown_variable_on_action_and_event_is_rejected(uri_server):
    """Action and event requests are checked against the declared variables too."""

    server, thing, calls = uri_server
    invoke_href = _href(server, thing, "scale", "actions", InteractionVerbs.INVOKE_ACTION)
    event_href = _href(server, thing, "alarm", "events", InteractionVerbs.SUBSCRIBE_EVENT)

    invoke = await _fetch(invoke_href.split("{")[0] + "?zone=1", method="POST", body="1")
    event = await _fetch(event_href.split("{")[0] + "?factor=1", method="GET")

    assert invoke.code == 400
    assert event.code == 400
    assert calls == []
