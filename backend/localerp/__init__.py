"""The real Fortunex ERP on one PC, until it has its server: real people, each with their own login.

Separate from the demo (``localdemo``), where anyone may choose a person: another database, other
ports, sign-in with employee ID and password, and production's settings for the API. Only this
computer reaches it, because there is no encrypted connection (HTTPS) yet. See
``docs/modules/people-and-sign-in.md``. The container image does not contain this package.
"""
