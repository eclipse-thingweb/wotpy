#!/usr/bin/env python

# Copyright (c) 2025 National Technical University of Athens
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
import random
import threading
import time
import uuid

import pytest
from faker import Faker
from unittest.mock import MagicMock, patch

from tests.protocols.helpers import \
    client_test_on_property_change, \
    client_test_on_event, \
    client_test_read_all_properties, \
    client_test_read_multiple_properties, \
    client_test_read_property, \
    client_test_write_all_properties, \
    client_test_write_multiple_properties, \
    client_test_write_property, \
    client_test_invoke_action, \
    client_test_invoke_action_error
from tests.protocols.zenoh.router import is_test_router_online, ROUTER_SKIP_REASON
from tests.utils import run_test_coroutine
from wotpy.protocols.exceptions import ClientRequestTimeout
from wotpy.protocols.zenoh.client import ZenohClient
from wotpy.wot.dictionaries.interaction import ActionFragmentDict
from wotpy.wot.td import ThingDescription

pytestmark = pytest.mark.skipif(asyncio.run(is_test_router_online()) is False, reason=ROUTER_SKIP_REASON)


@pytest.mark.asyncio
async def test_read_property(zenoh_servient):
    """Property values may be retrieved using the Zenoh binding client."""

    await client_test_read_property(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_read_all_properties(zenoh_servient):
    """All readable property values may be retrieved using Zenoh queries."""

    await client_test_read_all_properties(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_read_multiple_properties(zenoh_servient):
    """Selected property values may be retrieved using the Zenoh binding client."""

    await client_test_read_multiple_properties(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_write_property(zenoh_servient):
    """Properties may be updated using the Zenoh binding client."""

    await client_test_write_property(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_write_all_properties(zenoh_servient):
    """All writable property values may be updated using the Zenoh binding client."""

    await client_test_write_all_properties(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_write_multiple_properties(zenoh_servient):
    """Selected property values may be updated using the Zenoh binding client."""

    await client_test_write_multiple_properties(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_invoke_action(zenoh_servient):
    """Actions may be invoked using the Zenoh binding client."""

    await client_test_invoke_action(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_invoke_action_error(zenoh_servient):
    """Errors raised by Actions are propagated propertly by the Zenoh binding client."""

    await client_test_invoke_action_error(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_on_property_change(zenoh_servient):
    """Property updates may be observed using the Zenoh binding client."""

    await client_test_on_property_change(zenoh_servient, ZenohClient)


@pytest.mark.asyncio
async def test_on_event(zenoh_servient):
    """Event emissions may be observed using the Zenoh binding client."""

    await client_test_on_event(zenoh_servient, ZenohClient)


def _effect_dummy(*args, **kwargs):
    """Coroutine mock side effect that does nothing and returns a Mock."""

    def _coro():
        time.sleep(0)
        return MagicMock()

    return _coro()


def _build_zenoh_mock():
    """Returns a mock of the Zenoh Session class."""

    mock_session = MagicMock()
    mock_session.connect.side_effect = _effect_dummy
    mock_session.close.side_effect = _effect_dummy
    mock_session.declare_subscriber.side_effect = _effect_dummy
    mock_session.put.side_effect = _effect_dummy

    mock_cls = MagicMock()
    mock_cls.return_value = mock_session

    return mock_cls


@pytest.mark.asyncio
async def test_timeout_invoke_action(zenoh_servient):
    """Timeouts can be defined on Action invocations."""

    exposed_thing = next(zenoh_servient.exposed_things)
    action_name = next(iter(exposed_thing.actions.keys()))
    td = ThingDescription.from_thing(exposed_thing.thing)
    zenoh_mock = _build_zenoh_mock()

    timeout = random.random()

    async def test_coroutine():
        with patch('wotpy.protocols.zenoh.client.zenoh.open', new=zenoh_mock):
            zenoh_client = ZenohClient()

            with pytest.raises(ClientRequestTimeout):
                await zenoh_client.invoke_action(td, action_name, Faker().pystr(), timeout=timeout)

    await run_test_coroutine(test_coroutine)


@pytest.mark.asyncio
async def test_timeout_read_property(zenoh_servient):
    """Timeouts can be defined on Property reads."""

    exposed_thing = next(zenoh_servient.exposed_things)
    prop_name = next(iter(exposed_thing.properties.keys()))
    td = ThingDescription.from_thing(exposed_thing.thing)
    zenoh_mock = _build_zenoh_mock()

    timeout = random.random()

    async def test_coroutine():
        with patch('wotpy.protocols.zenoh.client.zenoh.open', new=zenoh_mock):
            zenoh_client = ZenohClient()

            with pytest.raises(ClientRequestTimeout):
                await zenoh_client.read_property(td, prop_name, timeout=timeout)

    await run_test_coroutine(test_coroutine)


@pytest.mark.asyncio
async def test_timeout_write_property(zenoh_servient):
    """Timeouts can be defined on Property writes."""

    exposed_thing = next(zenoh_servient.exposed_things)
    prop_name = next(iter(exposed_thing.properties.keys()))
    td = ThingDescription.from_thing(exposed_thing.thing)
    zenoh_mock = _build_zenoh_mock()

    timeout = random.random()

    async def test_coroutine():
        with patch('wotpy.protocols.zenoh.client.zenoh.open', new=zenoh_mock):
            zenoh_client = ZenohClient()

            with pytest.raises(ClientRequestTimeout):
                await zenoh_client.write_property(td, prop_name, Faker().pystr(), timeout=timeout)

    await run_test_coroutine(test_coroutine)


@pytest.mark.asyncio
async def test_concurrent_actions(zenoh_servient):
    """A completed invocation must not remove another invocation's Zenoh listener."""

    exposed_thing = next(zenoh_servient.exposed_things)
    action_name = uuid.uuid4().hex
    second_started = asyncio.Event()
    release_second = asyncio.Event()

    async def action_handler(value, options):
        if value == 1:
            # Wait for the second invocation to start
            # to make sure they subscribe to the same topic concurrently
            await second_started.wait()
            return value * 10

        second_started.set()
        await release_second.wait()
        return value * 10

    exposed_thing.add_action(
        action_name,
        ActionFragmentDict({
            "input": {"type": "number"},
            "output": {"type": "number"}
        }),
        action_handler
    )
    zenoh_servient.refresh_forms()
    td = ThingDescription.from_thing(exposed_thing.thing)
    client = ZenohClient()

    first = asyncio.create_task(client.invoke_action(td, action_name, 1, timeout=3))
    second = asyncio.create_task(client.invoke_action(td, action_name, 2, timeout=3))

    try:
        await asyncio.wait_for(second_started.wait(), timeout=3)
        assert await asyncio.wait_for(first, timeout=3) == 10

        release_second.set()
        assert await asyncio.wait_for(second, timeout=4) == 20
    finally:
        release_second.set()
        for task in (first, second):
            if not task.done():
                task.cancel()
        await asyncio.gather(first, second, return_exceptions=True)
        await client.close()


@pytest.mark.asyncio
async def test_cancel_before_subscribe(zenoh_servient):
    """An invocation cancelled before subscribing must not release
    another invocation's subscription on the same topic."""

    exposed_thing = next(zenoh_servient.exposed_things)
    action_name = uuid.uuid4().hex
    action_started = asyncio.Event()
    release_action = asyncio.Event()

    async def action_handler(value, options):
        action_started.set()
        await release_action.wait()
        return value * 10

    exposed_thing.add_action(
        action_name,
        ActionFragmentDict({
            "input": {"type": "number"},
            "output": {"type": "number"}
        }),
        action_handler
    )
    zenoh_servient.refresh_forms()
    td = ThingDescription.from_thing(exposed_thing.thing)
    client = ZenohClient()

    # Gate the session init of the second invocation so that it is
    # guaranteed to be inside _init_client when it is cancelled
    init_started = asyncio.Event()
    init_release = asyncio.Event()
    original_init_client = client._init_client
    init_calls = 0

    async def gated_init_client(router_url):
        nonlocal init_calls
        init_calls += 1

        if init_calls > 1:
            init_started.set()
            await init_release.wait()

        return await original_init_client(router_url)

    client._init_client = gated_init_client

    waiting = asyncio.create_task(client.invoke_action(td, action_name, 2, timeout=10))
    tasks = [waiting]

    try:
        # The waiting invocation holds the subscription on the result topic
        await asyncio.wait_for(action_started.wait(), timeout=3)

        cancelled = asyncio.create_task(client.invoke_action(td, action_name, 1, timeout=10))
        tasks.append(cancelled)

        await asyncio.wait_for(init_started.wait(), timeout=3)
        cancelled.cancel()
        init_release.set()
        await asyncio.gather(cancelled, return_exceptions=True)

        # The cancelled invocation never acquired a reference, so the
        # waiting invocation must still receive its result
        release_action.set()
        assert await asyncio.wait_for(waiting, timeout=5) == 20
    finally:
        release_action.set()
        init_release.set()
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await client.close()


@pytest.mark.asyncio
async def test_reopen_after_close(zenoh_servient):
    """A client can be used again after close(). The session and its
    subscriptions are declared again on the new session."""

    exposed_thing = next(zenoh_servient.exposed_things)
    action_name = next(iter(exposed_thing.actions.keys()))
    td = ThingDescription.from_thing(exposed_thing.thing)
    client = ZenohClient()

    assert await client.invoke_action(td, action_name, 5, timeout=3) == 10

    await client.close()

    assert await client.invoke_action(td, action_name, 5, timeout=3) == 10

    await client.close()


@pytest.mark.asyncio
async def test_close_during_operation(zenoh_servient):
    """Closing the client while an operation is in flight does not crash the
    operation. It ends with the standard request timeout."""

    exposed_thing = next(zenoh_servient.exposed_things)
    action_name = uuid.uuid4().hex
    action_started = asyncio.Event()
    release_action = asyncio.Event()

    async def action_handler(value, options):
        action_started.set()
        await release_action.wait()
        return value * 10

    exposed_thing.add_action(
        action_name,
        ActionFragmentDict({
            "input": {"type": "number"},
            "output": {"type": "number"}
        }),
        action_handler
    )
    zenoh_servient.refresh_forms()
    td = ThingDescription.from_thing(exposed_thing.thing)
    client = ZenohClient(msg_wait_timeout_secs=0.1)

    waiting = asyncio.create_task(client.invoke_action(td, action_name, 2, timeout=1))

    try:
        await asyncio.wait_for(action_started.wait(), timeout=3)

        await client.close()
        release_action.set()

        with pytest.raises(ClientRequestTimeout):
            await asyncio.wait_for(waiting, timeout=5)
    finally:
        release_action.set()

        if not waiting.done():
            waiting.cancel()

        await asyncio.gather(waiting, return_exceptions=True)


@pytest.mark.asyncio
async def test_close_waits_for_pending_open():
    """Closing waits for a pending open and closes the resulting session."""

    client = ZenohClient()
    router_url = "tcp/localhost:7447"
    session = MagicMock()
    open_started = threading.Event()
    release_open = threading.Event()

    def fake_open(config):
        open_started.set()
        assert release_open.wait(timeout=5)
        return session

    async def test_coroutine():
        with patch('wotpy.protocols.zenoh.client.zenoh.open', new=fake_open):
            open_task = asyncio.create_task(client._init_client(router_url))
            close_task = None

            try:
                # Wait until the open is holding the router lock
                while not open_started.is_set():
                    await asyncio.sleep(0.001)

                close_task = asyncio.create_task(client.close())

                # Yield to close() which will block on the router lock until open() finishes
                await asyncio.sleep(0)
                assert not close_task.done()

                # Let the open finish so close() can close the new session
                release_open.set()
                assert await open_task is session
                await close_task

                session.close.assert_called_once_with()
                assert router_url not in client._session
            finally:
                release_open.set()

                tasks = [open_task]
                if close_task is not None:
                    tasks.append(close_task)

                for task in tasks:
                    if not task.done():
                        task.cancel()

                await asyncio.gather(*tasks, return_exceptions=True)
                await client.close()

    await run_test_coroutine(test_coroutine)
