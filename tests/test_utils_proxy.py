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

"""Tests for the proxy handlers of the utils module."""

import pytest

from wotpy.utils.proxy import (
    build_action_invoke_proxy,
    build_prop_read_proxy,
    build_prop_write_proxy,
)


class _FakeInteraction:
    """Stands in for a consumed property or action and records the calls."""

    def __init__(self, calls):
        self._calls = calls

    async def read(self, **kwargs):
        self._calls.append(("read", kwargs.get("options")))
        return 7

    async def write(self, value, **kwargs):
        self._calls.append(("write", value, kwargs.get("options")))

    async def invoke(self, value, **kwargs):
        self._calls.append(("invoke", value, kwargs.get("options")))
        return value


class _FakeConsumedThing:
    def __init__(self, calls):
        self.properties = {"level": _FakeInteraction(calls)}
        self.actions = {"scale": _FakeInteraction(calls)}


@pytest.mark.asyncio
async def test_proxies_take_options_and_forward_the_calls():
    """The proxy handlers take the options argument and forward it to the consumed Thing."""

    calls = []
    thing = _FakeConsumedThing(calls)
    options = {"uriVariables": {"unit": "kelvin"}}

    assert await build_prop_read_proxy(thing, "level")(options) == 7
    await build_prop_write_proxy(thing, "level")(5, options)
    assert await build_action_invoke_proxy(thing, "scale")({"input": 2}, options) == 2

    assert calls == [("read", options), ("write", 5, options), ("invoke", 2, options)]
