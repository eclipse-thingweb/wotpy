.. Copyright (c) 2026 Contributors to the Eclipse Foundation

.. _protocols:

Protocol Bindings
=================

Currently the API of the following protocols only works with a JSON representation of the data.

.. toctree::

    http
    mqtt
    coap
    websockets
    zenoh
    modbus

URI variables
-------------

When the ``href`` of a form of a consumed Thing is a URI template (see the
`uriVariables <https://www.w3.org/TR/wot-thing-description11/#form-uriVariables>`_ section of the Thing Description
specification and `RFC 6570 <https://www.rfc-editor.org/rfc/rfc6570>`_), the consumed Thing expands it with the values
passed in ``options["uriVariables"]``, falling back to the defaults declared in the Thing Description. This applies to
reading, writing and observing a Property, invoking an Action and subscribing to an Event. Variables without a value are
left out of the request, and variables that the Thing Description does not declare raise a ``ValueError``::

    # Form href: http://<host>:<port>/<thing_name>/property/level{?id}
    await consumed_thing.properties["level"].read(options={"uriVariables": {"id": "water"}})
    # GET http://<host>:<port>/<thing_name>/property/level?id=water

    # Form href: http://<host>:<port>/<thing_name>/action/scale/{factor}
    await consumed_thing.actions["scale"].invoke(2, options={"uriVariables": {"factor": 3}})
    # POST http://<host>:<port>/<thing_name>/action/scale/3

.. note:: ``read_all_properties`` and the other calls that handle several Properties do not expand URI templates this way.

The HTTP server supports the same variables for the Things it exposes. When a Thing declares ``uriVariables``, on the
Thing or on an interaction, the form ``href`` of that interaction ends with a template of their names, for example
``/<thing_name>/property/level{?id}``. The server reads the query string of each request, answers ``400`` for variables
that are not declared or whose value does not match the declared type (``string``, ``integer``, ``number`` or ``boolean``),
and fills in the declared defaults. The values reach the handler of a Property read or write and of an Action in the ``options`` argument, as
``options["uriVariables"]``. Every handler of an ``ExposedThing`` takes the ``options`` as its last argument, whether
or not the request carries variables (in which case ``uriVariables`` is empty or holds the declared defaults)::

    async def read_level(options):
        return levels[options["uriVariables"].get("id", "main")]

    async def write_level(value, options):
        levels[options["uriVariables"].get("id", "main")] = value

    async def scale(input_value, options):
        return input_value * options["uriVariables"]["factor"]

    exposed_thing.set_property_read_handler("level", read_level)
    exposed_thing.set_property_write_handler("level", write_level)
    exposed_thing.set_action_handler("scale", scale)

.. warning:: Handlers written before this change take no ``options`` and must be updated:
   ``read()`` becomes ``read(options)``, ``write(value)`` becomes ``write(value, options)`` and
   ``invoke(params)`` becomes ``invoke(params, options)``. This follows node-wot.

.. note:: Observing a Property and subscribing to an Event check the variables of the request, but do not pass them on yet.

.. note:: A variable that declares no ``type`` is passed as the string from the query. The Thing Description specification
   does not allow ``array`` or ``object`` schemas for URI variables, so a value for a variable of type ``array``,
   ``object`` or ``null`` gives a ``400``, as does a variable given more than once.

.. note:: The form for reading and writing all or several Properties (``/<thing_name>/properties``) carries only the URI
   variables that the Thing declares, for example ``/<thing_name>/properties{?unit}``. They are passed in ``options`` to
   the handler of each Property that is read or written. A variable that only a Property declares, or one that is not
   declared at all, gives a ``400``.

.. note:: The proxy handlers in ``wotpy.utils.proxy`` pass ``options`` on to the consumed Thing.
