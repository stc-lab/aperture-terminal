"""The browser edition: this same engine, compiled to WebAssembly and run inside a web page.

``transport`` replaces the network stack, ``engine`` is the entry point the page calls, and ``snapshot`` runs at
build time to copy the public-domain sources that web pages may not read directly.
"""
