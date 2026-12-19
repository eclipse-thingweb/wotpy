#!/usr/bin/env python

# Copyright (c) 2018 CTIC Centro Tecnologico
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
General utilities.
"""

import json

from tornado.web import HTTPError

from wotpy.wot.enums import DataType

APPLICATION_JSON = "application/json"


def get_exposed_thing(server, title):
    """Utility function to retrieve an ExposedThing
    from the HTTPServer or raise an HTTPError."""

    try:
        return server.get_exposed_thing(title)
    except ValueError:
        raise HTTPError(reason=f"Unknown Thing: {title}")


def parse_json_body(req_handler):
    """Parses the request body as JSON and returns the resulting object."""

    try:
        parsed_body = json.loads(req_handler.request.body)
    except Exception as ex:
        raise HTTPError(log_message="Error decoding JSON: {}".format(ex))
    return parsed_body


def request_auth(req_handler, scheme, thing_name):
    """If authentication fails request authentication from the client with the correct scheme."""

    req_handler.set_header("WWW-Authenticate", f"{scheme} realm={thing_name}")
    req_handler.set_status(401)
    req_handler.finish()


def declared_uri_variables(interaction):
    """Returns the URI variables declared for an interaction, as a dict of name to schema.
    Variables declared on the interaction take precedence over those of the Thing."""

    thing_variables = interaction.thing.uri_variables or {}
    interaction_variables = interaction.uri_variables or {}

    return {**thing_variables, **interaction_variables}


def _cast_scalar(value, data_type):
    """Casts a query string value to the given scalar data type. A variable that declares
    no type keeps the string it arrived as, since that is all a query string can carry.
    Arrays, objects and null raise a ValueError."""

    if data_type == DataType.INTEGER:
        return int(value)

    if data_type == DataType.NUMBER:
        return float(value)

    if data_type == DataType.BOOLEAN:
        if value not in ("true", "false"):
            raise ValueError(value)
        return value == "true"

    if data_type is None or data_type == DataType.STRING:
        return value

    raise ValueError("Unsupported type: {}".format(data_type))


def _cast_uri_variable(raw_values, schema):
    """Casts the raw query string value of a URI variable according to its schema.
    The Thing Description specification does not allow array or object schemas for URI
    variables, so those, like null, raise a ValueError. A value given more than once
    also raises a ValueError."""

    if len(raw_values) != 1:
        raise ValueError("Expected a single value")

    return _cast_scalar(raw_values[0], schema.type)


def _parse_uri_variables(req_handler, declared, ignored=()):
    """Reads the URI variables from the query string of the request, checks them against
    the declared ones (a dict of name to schema) and casts them to the declared types.
    Declared variables that are missing take their default value, if they have one.
    Query arguments named in ignored are not URI variables and are left alone.
    Raises an HTTP 400 error for undeclared variables and for values of the wrong type."""

    query = req_handler.request.query_arguments

    unknown = sorted(set(query) - set(declared) - set(ignored))
    if unknown:
        raise HTTPError(400, reason="Unknown URI variables: {}".format(", ".join(unknown)))

    values = {}
    for name, schema in declared.items():
        if name not in query:
            if schema.default is not None:
                values[name] = schema.default
            continue

        try:
            raw_values = [value.decode("utf-8") for value in query[name]]
            values[name] = _cast_uri_variable(raw_values, schema)
        except ValueError:
            raise HTTPError(400, reason="Invalid value for URI variable: {}".format(name))

    return values


def parse_uri_variables(req_handler, interaction):
    """Reads and checks the URI variables of a request for an interaction. Those declared
    on the interaction and on its Thing are accepted, and any other variable is a 400."""

    return _parse_uri_variables(req_handler, declared_uri_variables(interaction))


def uri_variable_options(req_handler, interaction):
    """Returns the options to pass to the ExposedThing for the URI variables of the request."""

    return {"uriVariables": parse_uri_variables(req_handler, interaction)}


def thing_uri_variable_options(req_handler, thing, ignored=()):
    """Returns the options for a request that is not tied to one interaction, such as
    reading or writing several properties. Only the URI variables declared on the Thing
    are accepted; variables of a single property, or undeclared ones, are a 400."""

    declared = thing.uri_variables or {}

    return {"uriVariables": _parse_uri_variables(req_handler, declared, ignored)}
