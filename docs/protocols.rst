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
left out of the request, and names that the Thing Description neither declares nor uses in an ``href`` raise a ``ValueError``::

    # Form href: http://<host>:<port>/<thing_name>/property/level{?id}
    await consumed_thing.properties["level"].read(options={"uriVariables": {"id": "water"}})
    # GET http://<host>:<port>/<thing_name>/property/level?id=water

    # Form href: http://<host>:<port>/<thing_name>/action/scale/{factor}
    await consumed_thing.actions["scale"].invoke(2, options={"uriVariables": {"factor": 3}})
    # POST http://<host>:<port>/<thing_name>/action/scale/3

.. note:: ``read_all_properties`` and the other calls that handle several Properties do not expand URI templates this way.
