HTTP
====

This section describes the mapping between the high-level actions that can be executed on a Thing and the
messages exchanged with the server when using the HTTP Protocol Binding.

All messages are serialized in JSON format.

Form elements
-------------

Form elements produced by the HTTP binding vary depending on the type of interaction. All forms contain the following fields:

===============   ===========
Field             Description
===============   ===========
``op``            Interaction verb (e.g. ``readproperty``) associated with this form element.
``href``          The HTTP URL used to interface with the Thing server for this interaction verb.
``contentType``   This field will always contain the MIME media type for JSON.
===============   ===========

Interaction Model mapping
-------------------------

.. note:: The HTTP binding adopts the *long-polling* pattern to deal with server-side messages. In practice, this means that the server will keep the connection open on requests to the *property subscription* and *event subscription* endpoints until a value is emitted or a timeout occurs.

Read Property
^^^^^^^^^^^^^

Form::

    {
        "op": "readproperty",
        "contentType": "application/json",
        "href": "http://<host>:<port>/<thing_name>/property/<property_name>"
    }

Request::

    GET http://<host>:<port>/<thing_name>/property/<property_name>

Response::

    HTTP 200

    <property_value>

Write Property
^^^^^^^^^^^^^^

Form::

    {
        "op": "writeproperty",
        "contentType": "application/json",
        "href": "http://<host>:<port>/<thing_name>/property/<property_name>"
    }

Request::

    PUT http://<host>:<port>/<thing_name>/property/<property_name>

    <property_value>

Response::

    HTTP 200 (empty body)

Invoke Action
^^^^^^^^^^^^^

Form::

    {
        "op": "invokeaction",
        "contentType": "application/json",
        "href": "http://<host>:<port>/<thing_name>/action/<action_name>"
    }

Request::

    POST http://<host>:<port>/<thing_name>/action/<action_name>
    Content-Type: application/json

    <action_argument>

The server waits until the invocation completes and then answers with the final
result as the response body:

Response::

    HTTP 200
    Content-Type: application/json

    <action_result>

If the invocation fails the server replies with an HTTP error status (500) and the
error message instead.


Observe Property changes
^^^^^^^^^^^^^^^^^^^^^^^^

Form::

    {
        "op": "observeproperty",
        "contentType": "application/json",
        "href": "http://<host>:<port>/<thing_name>/property/<property_name>/subscription"
    }

Subscriptions are automatically managed by the HTTP binding. A subscription is initialized on each request and cancelled after a value is emitted::

    GET http://<host>:<port>/<thing_name>/property/<property_name>/subscription

The response format is the same as the *read property* verb::

    HTTP 200

    <property_value>

Observe Event
^^^^^^^^^^^^^

Form::

    {
        "op": "subscribeevent",
        "contentType": "application/json",
        "href": "http://<host>:<port>/<thing_name>/event/<event_name>/subscription"
    }

Request::

    GET http://<host>:<port>/<thing_name>/event/<event_name>/subscription

Response::

    HTTP 200

    <event_payload>

Please note that subscriptions are also managed automatically, as occurs in the *observe property* case.

Read All / Multiple Properties
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Form::

    {
        "op": ["readallproperties", "readmultipleproperties"],
        "contentType": "application/json",
        "href": "http://<host>:<port>/<thing_name>/properties"
    }

Request::

    GET http://<host>:<port>/<thing_name>/properties

Optionally, a comma-separated list of Property names can be passed in the
``properties`` query argument to read only a subset of the Properties::

    GET http://<host>:<port>/<thing_name>/properties?properties=<property_name_1>,<property_name_2>

Response::

    HTTP 200

    {
        "<property_name_1>": <property_value_1>,
        "<property_name_2>": <property_value_2>
    }

Write All / Multiple Properties
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Form::

    {
        "op": ["writeallproperties", "writemultipleproperties"],
        "contentType": "application/json",
        "href": "http://<host>:<port>/<thing_name>/properties"
    }

Request::

    PUT http://<host>:<port>/<thing_name>/properties

    {
        "<property_name_1>": <property_value_1>,
        "<property_name_2>": <property_value_2>
    }

Response::

    HTTP 200 (empty body)

URI variables
-------------

When the ``href`` of a form of a consumed Thing is a URI template (see the
`uriVariables <https://www.w3.org/TR/wot-thing-description11/#form-uriVariables>`_ section of the Thing Description
specification and `RFC 6570 <https://www.rfc-editor.org/rfc/rfc6570>`_), the HTTP client expands it with the values
passed in the ``uri_variables`` argument. This is supported when reading, writing and observing a Property and when
invoking an Action. Variables without a value are left out of the request::

    # Form href: http://<host>:<port>/<thing_name>/property/level{?id}
    await consumed_thing.properties["level"].read(uri_variables={"id": "water"})
    # GET http://<host>:<port>/<thing_name>/property/level?id=water

    # Form href: http://<host>:<port>/<thing_name>/action/scale/{factor}
    await consumed_thing.actions["scale"].invoke(2, uri_variables={"factor": 3})
    # POST http://<host>:<port>/<thing_name>/action/scale/3

.. note:: Other Protocol Bindings and Events do not support URI variables yet.
