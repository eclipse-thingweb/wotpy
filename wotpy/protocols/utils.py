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
Utility functions used by client and server implementations.
"""

import re
import urllib
from urllib.parse import quote


def is_scheme_form(form, base, scheme):
    """Returns True if the scheme of the URI for
    the given Form matches the scheme argument."""

    resolved_url = form.resolve_uri(base=base)

    if not resolved_url:
        return False

    parsed_scheme = urllib.parse.urlparse(resolved_url).scheme

    return parsed_scheme in scheme if isinstance(scheme, list) else parsed_scheme == scheme


def pick_form(td, forms, schemes, op=None):
    """Picks the Form that will be used to connect to the remote Thing."""

    for scheme in schemes:
        scheme_forms = [
            form for form in forms
            if is_scheme_form(form, td.base, scheme)
        ]

        if op is not None:
            scheme_forms = [form for form in scheme_forms if form.op == op]

        if len(scheme_forms):
            return scheme_forms[0]

    return None


_TEMPLATE_EXPRESSION = re.compile(r"\{([^{}]*)\}")
_TEMPLATE_VARSPEC = re.compile(r"^([A-Za-z0-9_.%]+)(?:(\*)|:([1-9][0-9]{0,3}))?$")
_PCT_TRIPLET = re.compile(r"(%[0-9A-Fa-f]{2})")
_RESERVED_CHARS = ":/?#[]@!$&'()*+,;="

# Operator -> (prefix, separator, named, string used for empty values, allow reserved)
_TEMPLATE_OPERATORS = {
    "": ("", ",", False, "", False),
    "+": ("", ",", False, "", True),
    "#": ("#", ",", False, "", True),
    ".": (".", ".", False, "", False),
    "/": ("/", "/", False, "", False),
    ";": (";", ";", True, "", False),
    "?": ("?", "&", True, "=", False),
    "&": ("&", "&", True, "=", False),
}


def _template_scalar(value):
    """Converts a scalar value to the string used when expanding a URI template."""

    if isinstance(value, bool):
        return "true" if value else "false"

    return str(value)


def _template_encode(value, allow_reserved):
    """Percent-encodes a string for a URI template expansion."""

    if not allow_reserved:
        return quote(value, safe="")

    # Reserved characters and existing percent-encoded triplets are kept as they are
    return "".join(
        part if _PCT_TRIPLET.fullmatch(part) else quote(part, safe=_RESERVED_CHARS)
        for part in _PCT_TRIPLET.split(value)
    )


def _template_expression(expression, variables):
    """Expands a single URI template expression (the text between the braces)."""

    operator = expression[0] if expression and expression[0] in "+#./;?&" else ""
    prefix, separator, named, if_empty, allow_reserved = _TEMPLATE_OPERATORS[operator]

    def encode(value):
        return _template_encode(value, allow_reserved)

    def named_item(name, encoded):
        return name + "=" + encoded if encoded else name + if_empty

    parts = []

    for varspec in expression[len(operator):].split(","):
        match = _TEMPLATE_VARSPEC.match(varspec)

        if match is None:
            raise ValueError("Invalid URI template expression: {{{}}}".format(expression))

        name, explode, max_length = match.groups()
        value = variables.get(name)

        if value is None:
            continue

        if isinstance(value, (list, tuple)):
            items = [encode(_template_scalar(item)) for item in value if item is not None]

            if not items:
                continue

            if explode:
                parts.extend(named_item(name, item) if named else item for item in items)
            else:
                parts.append(named_item(name, ",".join(items)) if named else ",".join(items))
        elif isinstance(value, dict):
            pairs = [
                (encode(str(key)), encode(_template_scalar(item)))
                for key, item in value.items() if item is not None
            ]

            if not pairs:
                continue

            if explode:
                parts.extend(named_item(key, item) for key, item in pairs)
            else:
                flat = ",".join(key + "," + item for key, item in pairs)
                parts.append(named_item(name, flat) if named else flat)
        else:
            text = _template_scalar(value)

            if max_length:
                text = text[:int(max_length)]

            encoded = encode(text)
            parts.append(named_item(name, encoded) if named else encoded)

    return prefix + separator.join(parts) if parts else ""


def uri_template_variables(template):
    """Returns the names of the variables used in a URI Template."""

    return {
        match.group(1)
        for expression in _TEMPLATE_EXPRESSION.findall(template)
        for varspec in expression.lstrip("+#./;?&").split(",")
        for match in [_TEMPLATE_VARSPEC.match(varspec)] if match
    }


def expand_uri_template(template, variables=None):
    """Expands a URI Template (RFC 6570) using the given variable values.
    This is how the href of a Form that uses uriVariables is turned into a URL.
    Variables that are not given (or are None) are left out of the result."""

    variables = variables or {}

    return _TEMPLATE_EXPRESSION.sub(
        lambda match: _template_expression(match.group(1), variables), template
    )
