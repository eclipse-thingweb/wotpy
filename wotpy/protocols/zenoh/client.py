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

"""
Classes that contain the client logic for the Zenoh protocol.
"""

import asyncio
import json
import logging
import pprint
import time
import uuid
from urllib import parse

import reactivex
import zenoh

from wotpy.protocols.client import BaseProtocolClient
from wotpy.protocols.enums import InteractionVerbs, Protocols
from wotpy.protocols.exceptions import (ClientRequestTimeout,
                                        FormNotFoundException)
from wotpy.protocols.zenoh.enums import ZenohSchemes
from wotpy.protocols.zenoh.handlers.action import ActionZenohHandler
from wotpy.protocols.zenoh.handlers.property import PropertyZenohHandler
from wotpy.protocols.zenoh.utils import build_zenoh_config
from wotpy.protocols.utils import is_scheme_form
from wotpy.utils.utils import handle_observer_finalization
from wotpy.wot.events import (EmittedEvent, PropertyChangeEmittedEvent,
                              PropertyChangeEventInit)


class _TopicState:
    """Holds all the state for a topic subscription on a router."""

    def __init__(self):
        self.subscriber = None
        self.messages = []
        self.condition = asyncio.Condition()
        self.refcount = 0


class ZenohClient(BaseProtocolClient):
    """Implementation of the protocol client interface for the Zenoh protocol."""

    DEFAULT_MSG_WAIT_TIMEOUT_SECS = 5
    DEFAULT_MSG_TTL_SECS = 15

    def __init__(self,
                 msg_wait_timeout_secs=DEFAULT_MSG_WAIT_TIMEOUT_SECS,
                 msg_ttl_secs=DEFAULT_MSG_TTL_SECS,
                 timeout_default=DEFAULT_MSG_WAIT_TIMEOUT_SECS):
        self._msg_wait_timeout_secs = msg_wait_timeout_secs
        self._msg_ttl_secs = msg_ttl_secs
        self._timeout_default = timeout_default
        self._session = {}
        self._session_locks = {}
        self._topic_states = {}
        self._lock_subscribers = asyncio.Lock()
        self._logr = logging.getLogger(__name__)

    def _session_lock(self, router_url):
        """Returns the lock that serializes session creation for the given router URL."""

        if router_url not in self._session_locks:
            self._session_locks[router_url] = asyncio.Lock()

        return self._session_locks[router_url]

    async def _init_client(self, router_url):
        """Opens the shared session for the given router URL if it is not open yet.
        Sessions are kept open and reused for the entire lifetime of this client."""

        if router_url in self._session:
            return self._session[router_url]

        async with self._session_lock(router_url):
            if router_url in self._session:
                return self._session[router_url]

            config = build_zenoh_config(router_url)

            self._logr.debug("Connecting Zenoh client to {} with config: {}".format(
                router_url, pprint.pformat(config)))

            loop = asyncio.get_running_loop()

            # zenoh.open performs a blocking handshake and must not run on the loop
            # asyncio.shield lets the caller be cancelled without stopping the open itself
            open_future = loop.run_in_executor(None, lambda: zenoh.open(config))

            try:
                session = await asyncio.shield(open_future)
            except asyncio.CancelledError:
                # The caller was cancelled, but the open may still complete
                # Close the session once it does so it is not leaked
                def close_opened_session(future):
                    if future.cancelled():
                        return

                    try:
                        opened = future.result()
                    except Exception:
                        return

                    try:
                        loop.run_in_executor(None, opened.close)
                    except RuntimeError:
                        pass

                open_future.add_done_callback(close_opened_session)
                raise

            self._session[router_url] = session

            return session

    async def close(self):
        """Closes all sessions, waiting for any pending session creation."""

        loop = asyncio.get_running_loop()

        # Locks cover both active sessions and pending opens
        for router_url in set(self._session_locks):
            async with self._session_lock(router_url):
                session = self._session.pop(router_url, None)

                # Drop the subscription state so that a reopened session
                # declares its subscribers again
                self._topic_states.pop(router_url, None)

                if session is None:
                    continue

                try:
                    self._logr.debug(
                        "Disconnecting Zenoh client: {}".format(router_url))
                    await loop.run_in_executor(None, session.close)
                except Exception as ex:
                    self._logr.warning(
                        "Error disconnecting: {}".format(ex),
                        exc_info=True)

    async def _new_message(self, router_url, msg, topic):
        """Adds the message to the internal queue and notifies all topic listeners."""

        state = self._topic_states.get(router_url, {}).get(topic)

        if state is None:
            self._logr.warning(
                "Received message for unknown topic: {}".format(topic))
            return

        state.messages.append({
            "id": uuid.uuid4().hex,
            "data": json.loads(msg),
            "time": time.time()
        })

        async with state.condition:
            state.condition.notify_all()

        self._clean_messages(router_url)

    async def _deliver(self, router_url, msg, topic):
        """Handles a message received from the router."""

        try:
            await self._new_message(router_url, msg, topic)
        except Exception as ex:
            self._logr.warning(
                "Error processing message: {}".format(ex),
                exc_info=True)

    async def _release_topic(self, router_url, topic):
        """Releases a reference to the subscription on the given topic.
        The subscriber and its message state are torn down when the last
        reference is released."""

        async with self._lock_subscribers:
            states_by_topic = self._topic_states.get(router_url, {})
            state = states_by_topic.get(topic)

            if state is None:
                return

            state.refcount -= 1
            if state.refcount:
                return

            try:
                self._logr.debug(
                    "Undeclaring subscriber for topic: {}".format(topic))
                state.subscriber.undeclare()
            except Exception as ex:
                self._logr.warning(
                    "Error undeclaring subscriber: {}".format(ex),
                    exc_info=True)

            states_by_topic.pop(topic, None)

            if not states_by_topic:
                # The session itself is left open for reuse and closed on close()
                self._topic_states.pop(router_url, None)

    async def _subscribe(self, router_url, topic):
        """Subscribes to a topic."""

        loop = asyncio.get_running_loop()

        # Zenoh callbacks run on a different thread. Using asyncio.run() would
        # create a different loop that creates overhead
        def listener(sample):
            msg = sample.payload.to_string()
            # Deliver under the declared topic and not sample.key_expr
            # key_expr may be a wildcard but we want the actual topic
            coro = self._deliver(router_url, msg, topic)
            asyncio.run_coroutine_threadsafe(coro, loop)

        async with self._lock_subscribers:
            if router_url not in self._session:
                return

            states_by_topic = self._topic_states.setdefault(router_url, {})
            state = states_by_topic.get(topic)

            if state is not None:
                state.refcount += 1
                return

            state = _TopicState()
            states_by_topic[topic] = state

            try:
                state.subscriber = self._session[router_url].declare_subscriber(topic, listener)
                state.refcount = 1
            except Exception:
                states_by_topic.pop(topic, None)
                if not states_by_topic:
                    self._topic_states.pop(router_url, None)
                raise

    async def _publish(self, router_url, topic, payload):
        """Publishes a message with the given payload in a topic."""

        if router_url not in self._session:
            return

        self._session[router_url].put(topic, payload)

    def _topic_messages(self, router_url, topic, from_time=None, ignore_ids=None):
        """Returns a generator that yields the messages in the
        delivered messages queue for the given topic."""

        state = self._topic_states.get(router_url, {}).get(topic)

        if state is None:
            return

        for msg in state.messages:
            is_on_time = from_time is None or msg["time"] >= from_time
            is_ignored = ignore_ids is not None and msg["id"] in ignore_ids

            if is_on_time and not is_ignored:
                yield msg["id"], msg["data"], msg["time"]

    def _clean_messages(self, router_url):
        """Removes the messages that have expired according to the TTL."""

        states_by_topic = self._topic_states.get(router_url)

        if states_by_topic is None:
            return

        now = time.time()

        for state in states_by_topic.values():
            state.messages = [
                msg for msg in state.messages
                if (now - msg["time"]) < self._msg_ttl_secs
            ]

    def _next_match(self, router_url, topic, func):
        """Returns the first message match in the internal messages queue or None."""

        return next((item for item in self._topic_messages(router_url, topic) if func(item)), None)

    async def _wait_condition(self, condition):
        """Acquires the lock of the condition and waits on it."""

        async with condition:
            await condition.wait()

    async def _wait_on_message(self, router_url, topic):
        """Waits for the arrival of a message in the given topic."""

        state = self._topic_states.get(router_url, {}).get(topic)

        if state is None:
            # The subscription is gone for example because close() was called during the operation
            # If we don't sleep, we starve the event loop
            await asyncio.sleep(self._msg_wait_timeout_secs)
            return

        try:
            await asyncio.wait_for(
                self._wait_condition(state.condition),
                timeout=self._msg_wait_timeout_secs)
        except asyncio.TimeoutError:
            pass

    @classmethod
    def _pick_zenoh_href(cls, td, forms, op=None):
        """Picks the most appropriate Zenoh form href from the given list of forms."""

        def is_op_form(form):
            try:
                return op is None or op == form.op or op in form.op
            except TypeError:
                return False

        return next((
            form.href for form in forms
            if is_scheme_form(form, td.base, ZenohSchemes.list()) and is_op_form(form)
        ), None)

    @classmethod
    def _parse_href(cls, href):
        """Take an Zenoh form href and returns
        the Zenoh router URL and the topic separately."""

        parsed_href = parse.urlparse(href)

        transport = parsed_href.scheme.split("+")[-1]
        netloc = parsed_href.netloc
        topic = parsed_href.path.strip("/")

        assert transport and netloc and topic

        return {
            "router_url": "{}/{}".format(transport, netloc),
            "topic": topic
        }

    @property
    def protocol(self):
        """Protocol of this client instance.
        A member of the Protocols enum."""

        return Protocols.ZENOH

    def is_supported_interaction(self, td, name):
        """Returns True if the any of the Forms for the Interaction
        with the given name is supported in this Protocol Binding client."""

        forms = td.get_forms(name)

        forms_zenoh = [
            form for form in forms
            if is_scheme_form(form, td.base, ZenohSchemes.list())
        ]

        return len(forms_zenoh) > 0

    async def invoke_action(self, td, name, input_value, timeout=None):
        """Invokes an Action on a remote Thing.
        Returns a Future."""

        timeout = timeout if timeout else self._timeout_default

        href = self._pick_zenoh_href(td, td.get_action_forms(name))

        if href is None:
            raise FormNotFoundException()

        parsed_href = self._parse_href(href)
        router_url = parsed_href["router_url"]

        topic_invoke = parsed_href["topic"]
        topic_result = ActionZenohHandler.to_result_topic(topic_invoke)

        subscribed = False

        try:
            await self._init_client(router_url)
            await self._subscribe(router_url, topic_result)
            subscribed = True

            input_data = {
                "id": uuid.uuid4().hex,
                "input": input_value
            }

            input_payload = json.dumps(input_data).encode()

            await self._publish(router_url, topic_invoke, input_payload)

            ini = time.time()

            while True:
                self._logr.debug(
                    "Checking invocation topic: {}".format(topic_result))

                if timeout and (time.time() - ini) > timeout:
                    self._logr.warning(
                        "Timeout invoking Action: {}".format(topic_result))
                    raise ClientRequestTimeout

                msg_match = self._next_match(
                    router_url, topic_result,
                    lambda item: item[1].get("id") == input_data.get("id"))

                if not msg_match:
                    await self._wait_on_message(router_url, topic_result)
                    continue

                msg_id, msg_data, msg_time = msg_match

                if msg_data.get("error", None) is not None:
                    raise Exception(msg_data.get("error"))
                else:
                    return msg_data.get("result")
        finally:
            if subscribed:
                await self._release_topic(router_url, topic_result)

    async def write_property(self, td, name, value, timeout=None, wait_ack=True):
        """Updates the value of a Property on a remote Thing.
        Due to the Zenoh binding design this coroutine yields as soon as the write message has
        been published and will not wait for a custom write handler that yields to another coroutine
        Returns a Future."""

        timeout = timeout if timeout else self._timeout_default

        href_write = self._pick_zenoh_href(
            td, td.get_property_forms(name),
            op=InteractionVerbs.WRITE_PROPERTY)

        if href_write is None:
            raise FormNotFoundException()

        parsed_href_write = self._parse_href(href_write)
        router_url = parsed_href_write["router_url"]

        topic_write = parsed_href_write["topic"]
        topic_ack = PropertyZenohHandler.to_write_ack_topic(topic_write)

        subscribed = False

        try:
            await self._init_client(router_url)
            await self._subscribe(router_url, topic_ack)
            subscribed = True

            write_data = {
                "action": "write",
                "value": value,
                "ack": uuid.uuid4().hex
            }

            write_payload = json.dumps(write_data).encode()

            await self._publish(router_url, topic_write, write_payload)

            if not wait_ack:
                return

            ini = time.time()

            while True:
                self._logr.debug(
                    "Checking write ACK topic: {}".format(topic_ack))

                if timeout and (time.time() - ini) > timeout:
                    self._logr.warning(
                        "Timeout writing Property: {}".format(topic_ack))
                    raise ClientRequestTimeout

                msg_match = self._next_match(
                    router_url, topic_ack,
                    lambda item: item[1].get("ack") == write_data.get("ack"))

                if msg_match:
                    msg_id, msg_data, msg_time = msg_match
                    if msg_data.get("error", None) is not None:
                        raise Exception(msg_data.get("error"))
                    break

                await self._wait_on_message(router_url, topic_ack)
        finally:
            if subscribed:
                await self._release_topic(router_url, topic_ack)

    async def read_property(self, td, name, timeout=None):
        """Reads the value of a Property on a remote Thing.
        Returns a Future."""

        timeout = timeout if timeout else self._timeout_default

        forms = td.get_property_forms(name)

        href_read = self._pick_zenoh_href(
            td, forms,
            op=InteractionVerbs.READ_PROPERTY)

        if href_read is None:
            raise FormNotFoundException()

        parsed_href_read = self._parse_href(href_read)
        router_url = parsed_href_read["router_url"]
        topic_read = parsed_href_read["topic"]

        get_timeout = timeout if timeout else self._msg_wait_timeout_secs

        session = await self._init_client(router_url)

        loop = asyncio.get_running_loop()

        def do_get():
            return list(session.get(
                topic_read,
                zenoh.handlers.FifoChannel(1),
                timeout=get_timeout))

        self._logr.debug("Reading property via Zenoh get: {}".format(topic_read))

        replies = await loop.run_in_executor(None, do_get)

        if not replies:
            raise ClientRequestTimeout

        reply = replies[0]
        if reply.ok is None:
            raise RuntimeError("Zenoh property read: Invalid reply format")
        elif not reply.ok:
            err_text = reply.err.payload.to_string() if reply.err is not None else "Unknown error"
            raise RuntimeError(f"Zenoh property read error: {err_text}")

        return json.loads(reply.ok.payload.to_string()).get("value")

    async def read_all_properties(self, td, timeout=None, options=None, form=None):
        """Reads all readable Properties using a Zenoh wildcard query."""

        forms = [form] if form is not None else td.forms
        href = self._pick_zenoh_href(
            td, forms, op=InteractionVerbs.READ_ALL_PROPERTIES)

        if href is None:
            raise FormNotFoundException()

        parsed_href = self._parse_href(href)
        router_url = parsed_href["router_url"]
        topic_read_all = parsed_href["topic"]
        timeout = timeout if timeout else self._timeout_default

        session = await self._init_client(router_url)
        loop = asyncio.get_running_loop()

        def do_get():
            return list(session.get(topic_read_all, timeout=timeout))

        replies = await loop.run_in_executor(None, do_get)
        if not replies:
            raise ClientRequestTimeout

        reply = replies[0]
        if reply.ok is None:
            raise RuntimeError("Zenoh property read: Invalid reply format")
        if not reply.ok:
            err_text = reply.err.payload.to_string() if reply.err is not None else "Unknown error"
            raise RuntimeError(f"Zenoh property read error: {err_text}")

        return json.loads(reply.ok.payload.to_string()).get("properties", {})

    async def read_multiple_properties(self, td, property_names, timeout=None, options=None, form=None):
        """Reads a collection of properties. Returns a dict of property names and values."""

        names = list(property_names)
        values = await asyncio.gather(*(
            self.read_property(td, name, timeout=timeout)
            for name in names
        ))
        return dict(zip(names, values))

    async def write_multiple_properties(self, td, values, timeout=None, options=None, form=None):
        """Writes a collection of properties using a single Zenoh wildcard write."""

        return await self.write_all_properties(
            td, values, timeout=timeout, options=options, form=form)

    async def write_all_properties(self, td, values, timeout=None, options=None, form=None):
        """Writes all writable Properties using a single Zenoh wildcard write."""

        timeout = timeout if timeout else self._timeout_default

        forms = [form] if form is not None else td.forms
        href = self._pick_zenoh_href(
            td, forms, op=InteractionVerbs.WRITE_ALL_PROPERTIES)

        if href is None:
            raise FormNotFoundException()

        parsed_href = self._parse_href(href)
        router_url = parsed_href["router_url"]
        topic_write = parsed_href["topic"]
        topic_ack = PropertyZenohHandler.to_write_ack_topic(topic_write)

        subscribed = False

        try:
            await self._init_client(router_url)
            await self._subscribe(router_url, topic_ack)
            subscribed = True

            write_data = {
                "action": "write",
                "values": values,
                "ack": uuid.uuid4().hex
            }

            await self._publish(router_url, topic_write, json.dumps(write_data).encode())

            ini = time.time()

            while True:
                self._logr.debug(
                    "Checking write-all ACK topic: {}".format(topic_ack))

                if timeout and (time.time() - ini) > timeout:
                    self._logr.warning(
                        "Timeout writing all Properties: {}".format(topic_ack))
                    raise ClientRequestTimeout

                msg_match = self._next_match(
                    router_url, topic_ack,
                    lambda item: item[1].get("ack") == write_data.get("ack"))

                if msg_match:
                    msg_id, msg_data, msg_time = msg_match
                    if msg_data.get("error", None) is not None:
                        raise Exception(msg_data.get("error"))
                    break

                await self._wait_on_message(router_url, topic_ack)
        finally:
            if subscribed:
                await self._release_topic(router_url, topic_ack)

    def _build_subscribe(self, router_url, topic, next_item_builder):
        """Builds the subscribe function that should be passed when
        constructing an Observable to listen for messages on an Zenoh topic."""

        def subscribe(observer, scheduler):
            """Subscriber function that listens for Zenoh messages
            on a given topic and passes them to the Observer."""

            state = {}

            async def deliver_message(sample):
                msg_data = json.loads(sample.payload.to_string())
                try:
                    next_item = next_item_builder(msg_data)
                    observer.on_next(next_item)
                except Exception as ex:
                    self._logr.warning(
                        "Subscription message error: {}".format(ex), exc_info=True)

            @handle_observer_finalization(observer)
            async def callback():
                loop = asyncio.get_running_loop()

                def listener(sample):
                    coro = deliver_message(sample)
                    asyncio.run_coroutine_threadsafe(coro, loop)

                session = await self._init_client(router_url)

                self._logr.debug("Subscribing on <{}> to {}".format(router_url, topic))
                state["subscriber"] = session.declare_subscriber(topic, listener)

                # Waits until the task is cancelled on unsubscribe, so the
                # observer is not completed while the subscription is active.
                await asyncio.Event().wait()

            def unsubscribe():
                """Cancels the delivery task and undeclares the subscriber."""

                state["task"].cancel()

                async def disconnect():
                    subscriber = state.get("subscriber")

                    if subscriber is None:
                        return

                    try:
                        subscriber.undeclare()
                    except Exception as ex:
                        self._logr.warning(
                            "Subscription disconnection error: {}".format(ex))

                asyncio.create_task(disconnect())

            state["task"] = asyncio.create_task(callback())

            return unsubscribe

        return subscribe

    def on_property_change(self, td, name):
        """Subscribes to property changes on a remote Thing.
        Returns an Observable"""

        forms = td.get_property_forms(name)

        href = self._pick_zenoh_href(
            td, forms,
            op=InteractionVerbs.OBSERVE_PROPERTY)

        if href is None:
            raise FormNotFoundException()

        parsed_href = self._parse_href(href)

        router_url = parsed_href["router_url"]
        topic = parsed_href["topic"]

        def next_item_builder(msg_data):
            msg_value = msg_data.get("value")
            init = PropertyChangeEventInit(name=name, value=msg_value)
            return PropertyChangeEmittedEvent(init=init)

        subscribe = self._build_subscribe(
            router_url=router_url,
            topic=topic,
            next_item_builder=next_item_builder)

        return reactivex.create(subscribe)

    def on_event(self, td, name):
        """Subscribes to an event on a remote Thing.
        Returns an Observable."""

        forms = td.get_event_forms(name)

        href = self._pick_zenoh_href(
            td, forms,
            op=InteractionVerbs.SUBSCRIBE_EVENT)

        if href is None:
            raise FormNotFoundException()

        parsed_href = self._parse_href(href)

        router_url = parsed_href["router_url"]
        topic = parsed_href["topic"]

        def next_item_builder(msg_data):
            return EmittedEvent(init=msg_data.get("data"), name=name)

        subscribe = self._build_subscribe(
            router_url=router_url,
            topic=topic,
            next_item_builder=next_item_builder)

        return reactivex.create(subscribe)

    def on_td_change(self, url):
        """Subscribes to Thing Description changes on a remote Thing.
        Returns an Observable."""

        raise NotImplementedError
