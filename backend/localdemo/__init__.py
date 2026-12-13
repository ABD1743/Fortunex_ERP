"""Local demo of Fortunex ERP on one PC: no Azure, no Docker, no Microsoft sign-in.

Not part of the product. The container image does not contain this package, production settings do
not install it, and ``localdemo.apps`` refuses to start unless the server is a development server
on this computer. See ``docs/modules/local-demo.md``.

It replaces only what a PC does not have:

* **Sign-in.** ``issuer`` plays Microsoft Entra ID: it signs tokens with a key made on this PC, for
  the demo people only. The API checks them with its normal validator.
* **Roles.** ``access`` gives the demo people the permissions and approval roles that the Role &
  Data Scope module will hold. Everyone else stays denied.

Everything else (PostgreSQL with row-level security, the document and AI workers, the rules, the
approval engine, the audit trail) is the production code.
"""
