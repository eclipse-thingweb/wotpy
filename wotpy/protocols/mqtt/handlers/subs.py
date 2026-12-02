#!/usr/bin/env python

# Copyright (c) 2018 CTIC Centro Tecnologico
# Copyright (c) 2025 National Technical University of Athens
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
Class that subscribes to all the Interactions of one kind for
all the ExposedThings contained by a Protocol Binding server.
"""

import logging

from wotpy.wot.enums import InteractionTypes


class InteractionsSubscriber:
    """Class that subscribes to all the Interactions of one kind for
    all the ExposedThings contained by a Protocol Binding server."""

    def __init__(self, interaction_type, server, on_next_builder):
        assert interaction_type in [InteractionTypes.PROPERTY, InteractionTypes.EVENT]
        self._interaction_type = interaction_type
        self._server = server
        self._on_next_builder = on_next_builder
        self._subs = {}
        self._logr = logging.getLogger(__name__)

    def _dispose_exposed_thing_subs(self, exp_thing):
        """Disposes of all currently active subscriptions for the given ExposedThing."""

        if exp_thing not in self._subs:
            return

        for key in self._subs[exp_thing]:
            self._subs[exp_thing][key].dispose()

        self._subs.pop(exp_thing)

    def _interaction_attr_name(self):
        """Returns the attribute name of the Thing and ExposedThing
        iterator for the current type of interactions."""

        return {
            InteractionTypes.PROPERTY: "properties",
            InteractionTypes.EVENT: "events"
        }.get(self._interaction_type)

    def _get_exposed_thing_interaction_set(self, exp_thing):
        """Returns the set of interactions that should be observed."""

        attr = self._interaction_attr_name()

        intrc_expected = set(exp_thing.thing.__getattribute__(attr).values())

        if self._interaction_type == InteractionTypes.PROPERTY:
            intrc_expected = set(item for item in intrc_expected if item.observable)

        return intrc_expected

    def _refresh_exposed_thing_subs(self, exp_thing):
        """Refresh the subscriptions for the given ExposedThing."""

        if exp_thing not in self._subs:
            self._subs[exp_thing] = {}

        thing_subs = self._subs[exp_thing]

        intrc_expected = self._get_exposed_thing_interaction_set(exp_thing)
        intrc_current = set(thing_subs.keys())
        intrc_remove = intrc_current.difference(intrc_expected)

        for intrc in intrc_remove:
            thing_subs[intrc].dispose()
            thing_subs.pop(intrc)

        intrc_new = [item for item in intrc_expected if item not in thing_subs]

        attr = self._interaction_attr_name()

        for intrc in intrc_new:
            on_next = self._on_next_builder(exp_thing, intrc)
            exp_thing_intrc = exp_thing.__getattribute__(attr)[intrc.name]

            def on_error(err):
                self._logr.warning("Error on subscription to {}: {}".format(exp_thing_intrc, err))
                thing_subs[intrc].dispose()
                thing_subs.pop(intrc)

            thing_subs[intrc] = exp_thing_intrc.subscribe(on_next=on_next, on_error=on_error)

    def dispose(self):
        """Disposes of all the currently active subscriptions."""

        for exp_thing in list(self._subs.keys()):
            self._dispose_exposed_thing_subs(exp_thing)

    def refresh(self):
        """Refresh all subscriptions for the entire set of ExposedThings."""

        things_expected = set(self._server.exposed_things)
        things_current = set(self._subs.keys())
        things_remove = things_current.difference(things_expected)

        for exp_thing in things_remove:
            self._dispose_exposed_thing_subs(exp_thing)

        for exp_thing in things_expected:
            self._refresh_exposed_thing_subs(exp_thing)
