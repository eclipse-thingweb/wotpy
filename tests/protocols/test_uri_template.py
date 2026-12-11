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

import pytest

from wotpy.protocols.utils import expand_uri_template

VARIABLES = {
    "var": "value",
    "hello": "Hello World!",
    "path": "/foo/bar",
    "x": "1024",
    "y": "768",
    "empty": "",
    "list": ["red", "green", "blue"],
    "keys": {"semi": ";", "dot": ".", "comma": ","},
    "flag": True,
    "count": 3,
    "undef": None
}


@pytest.mark.parametrize("template,expected", [
    ("{var}", "value"),
    ("{hello}", "Hello%20World%21"),
    ("{+hello}", "Hello%20World!"),
    ("{+path}/here", "/foo/bar/here"),
    ("{#var}", "#value"),
    ("{.var}", ".value"),
    ("{/var,empty}", "/value/"),
    ("{;x,y,empty}", ";x=1024;y=768;empty"),
    ("{?x,y}", "?x=1024&y=768"),
    ("{?x,y,empty}", "?x=1024&y=768&empty="),
    ("{&x}", "&x=1024"),
    ("{var:3}", "val"),
    ("{list}", "red,green,blue"),
    ("{?list}", "?list=red,green,blue"),
    ("{?list*}", "?list=red&list=green&list=blue"),
    ("{keys}", "semi,%3B,dot,.,comma,%2C"),
    ("{?keys*}", "?semi=%3B&dot=.&comma=%2C"),
    ("{?flag,count}", "?flag=true&count=3"),
    ("{?undef}", ""),
    ("{?undef,x}", "?x=1024"),
    ("{?missing}", ""),
    ("http://localhost/a{?x,y}#frag", "http://localhost/a?x=1024&y=768#frag"),
    ("http://localhost/a", "http://localhost/a"),
])
def test_expand_uri_template(template, expected):
    """URI templates are expanded following RFC 6570."""

    assert expand_uri_template(template, VARIABLES) == expected


def test_expand_uri_template_without_variables():
    """A template can be expanded without any variable values."""

    assert expand_uri_template("http://localhost/a{?x,y}") == "http://localhost/a"
    assert expand_uri_template("http://localhost/a{?x,y}", {}) == "http://localhost/a"


def test_expand_uri_template_invalid_expression():
    """Invalid template expressions raise a ValueError."""

    with pytest.raises(ValueError):
        expand_uri_template("http://localhost/a{?x y}", VARIABLES)


def test_expand_uri_template_empty_composite_values():
    """Lists and objects without any defined member are left out."""

    variables = {"empty_list": [], "empty_dict": {}, "none_list": [None], "none_dict": {"a": None}}

    assert expand_uri_template("http://localhost/a{?empty_list,empty_dict}", variables) == "http://localhost/a"
    assert expand_uri_template("http://localhost/a{?none_list,none_dict}", variables) == "http://localhost/a"
    assert expand_uri_template("http://localhost/a{?empty_list*,empty_dict*}", variables) == "http://localhost/a"
