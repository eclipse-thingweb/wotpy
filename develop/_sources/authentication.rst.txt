.. _authentication:

Authentication Mechanisms
=========================

The table below lists the security schemes the protocol bindings implement.

.. list-table::
   :widths: 12 42 8 8 8 11 8
   :header-rows: 1

   * - Scheme
     - Description
     - HTTP
     - CoAP
     - MQTT
     - WebSocket
     - Zenoh
   * - ``nosec``
     - No security
     - ✔
     - ✔
     -
     -
     -
   * - ``basic``
     - Username and password (HTTP Basic)
     - ✔
     - ✔
     -
     -
     -
   * - ``bearer``
     - Bearer token checked against a stored token
     - ✔
     -
     -
     -
     -
   * - ``oauth2``
     - Bearer token validated by an external introspection endpoint
     - ✔
     -
     -
     -
     -
   * - ``oidc4vp``
     - OpenID Connect for Verifiable Presentations. Verification happens in an external component so the binding itself does not enforce it
     - ⚠️
     -
     -
     -
     -

A few extra notes:

* ``oauth2`` needs the ``endpoint`` field of the security scheme to point at a token introspection endpoint that replies with an ``active`` flag
* MQTT, WebSocket and Zenoh do not enforce WoT security schemes on the messages they exchange. The MQTT binding does support broker-level login through the ``username`` and ``password`` arguments of its client and server
