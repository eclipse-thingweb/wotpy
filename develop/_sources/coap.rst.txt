CoAP
====

This section describes the mapping between the high-level actions that can be executed on a Thing and the
messages exchanged with the server when using the CoAP Protocol Binding.

All messages are serialized in JSON format.

Form elements
-------------

Form elements produced by the CoAP binding vary depending on the type of interaction. All forms contain the following fields:

===============   ===========
Field             Description
===============   ===========
``op``            Interaction verb (e.g. ``readproperty``) associated with this form element.
``href``          The CoAP URL used to interface with the Thing server for this interaction verb.
``contentType``   This field will always contain the MIME media type for JSON.
===============   ===========

Servers in the CoAP binding expose four distinct resources, one for each interaction type (i.e. property, action, event and all-properties).
Things and interactions are uniquely identified using query arguments in the CoAP URL for the appropriate resource.

Interaction Model mapping
-------------------------

.. note:: The CoAP binding leverages `CoAP Observe <https://tools.ietf.org/html/rfc7641>`_ to implement server-side messaging when subscribing to properties and events.

Read Property
^^^^^^^^^^^^^

Form::

    {
        "op": "readproperty",
        "contentType": "application/json",
        "href": "coap://<host>:<port>/property?thing=<thing_name>&name=<property_name>"
    }

Request::

    GET coap://<host>:<port>/property?thing=<thing_name>&name=<property_name>

Response::

    CoAP 2.05 Content

    <property_value>

Write Property
^^^^^^^^^^^^^^

Form::

    {
        "op": "writeproperty",
        "contentType": "application/json",
        "href": "coap://<host>:<port>/property?thing=<thing_name>&name=<property_name>"
    }

Request::

    PUT coap://<host>:<port>/property?thing=<thing_name>&name=<property_name>

    <property_value>

Response::

    CoAP 2.04 Changed


Observe Property changes
^^^^^^^^^^^^^^^^^^^^^^^^

Form::

    {
        "op": "observeproperty",
        "contentType": "application/json",
        "href": "coap://<host>:<port>/property?thing=<thing_name>&name=<property_name>"
    }

The interface of the *observe property* verb is equivalent to the *read property* verb with the exception that the client must register as an **observer** (as defined by the RFC) to start receiving server-side messages.

Invoke Action
^^^^^^^^^^^^^

Form::

    {
        "op": "invokeaction",
        "contentType": "application/json",
        "href": "coap://<host>:<port>/action?thing=<thing_name>&name=<action_name>"
    }

Request::

    POST coap://<host>:<port>/action?thing=<thing_name>&name=<action_name>

    <action_argument>

The server waits until the invocation completes and then answers with the final
result:

Response::

    CoAP 2.05 Content
    Content-Format: application/json (50)

    <action_result>

If the invocation fails the server still answers 2.05 Content but the payload is a
JSON string of the form ``"error <message>"``. An unknown Thing or Action yields
4.04 NotFound and missing query arguments yield 4.00 Bad Request.

Observe Event
^^^^^^^^^^^^^

Form::

    {
        "op": "subscribeevent",
        "contentType": "application/json",
        "href": "coap://<host>:<port>/event?thing=<thing_name>&name=<event_name>"
    }

Subscriptions to the event are created by **observing** the resource::

    GET coap://<host>:<port>/event?thing=<thing_name>&name=<event_name>

Each server response for an active subscription will contain the most recent event emission::

    CoAP 2.05 Content

    {
        "name": <event_name>,
        "data": <event_payload>,
        "time": <timestamp_ms>
    }

Read All / Multiple Properties
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Form::

    {
        "op": ["readallproperties", "readmultipleproperties"],
        "contentType": "application/json",
        "href": "coap://<host>:<port>/properties?thing=<thing_name>"
    }

Request::

    GET coap://<host>:<port>/properties?thing=<thing_name>

Optionally, a comma-separated list of Property names can be passed in the
``properties`` query argument to read only a subset of the Properties::

    GET coap://<host>:<port>/properties?thing=<thing_name>&properties=<property_name_1>,<property_name_2>

Response::

    CoAP 2.05 Content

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
        "href": "coap://<host>:<port>/properties?thing=<thing_name>"
    }

Request::

    PUT coap://<host>:<port>/properties?thing=<thing_name>

    {
        "<property_name_1>": <property_value_1>,
        "<property_name_2>": <property_value_2>
    }

Response::

    CoAP 2.04 Changed
