# Security

This is an alpha release. Review your own application's authorization rules
and client compatibility before exposing sensitive operations.

## Report a problem

Contact the maintainer privately through the repository's security reporting
channel if available, or contact the repository owner directly. Include the
package version, affected configuration, expected behavior and a minimal
example using synthetic data. Keep real credentials, account data and
private traces out of GitHub issues.

## Before enabling tools

1. Expose the smallest useful set of operations. Treat every argument as
   untrusted. Apply object permissions, filter lists by account, validate
   tenant membership and derive ownership on the server.
2. Review each response as data that may be sent to a model. Never serialize
   credentials, session data, raw authentication objects or internal errors.
   `ToolError` messages are visible to the client. Keep them safe to disclose.
3. Explicitly label only side-effect-free functions with `read_only=True`.
   GET endpoints should also be side-effect free. Use unique request keys,
   database constraints or application-level idempotency for writes.
4. Restrict access to the endpoint. Enforce HTTPS, trusted hosts, correct
   proxy settings and rate limits. Keep private credentials within their
   intended system. Disable shared caches for authenticated routes and
   redact credentials, authorization codes and query strings in logs.
5. Exercise two accounts with different privileges through the direct API
   and MCP. Test denied object reads, duplicate writes, token revocation
   and permission changes. Use the [OAuth checklist](docs/oauth.md#verify-and-operate-the-provider)
   before deploying interactive login.

## Authentication boundaries

`auth="drf"` is for clients explicitly trusted with credentials for the same
application. The gateway requires authentication. The API still controls
individual operations. Callers may see tool schemas for operations the API
will ultimately deny. Add tool-level permissions if visibility is sensitive.

`auth="oauth"` uses the exact public resource, PKCE S256, signed consent
and separate read and write scopes. Only enable delegated DRF authentication
on routes whose policies accept this identity. Keep any required MFA in the
project's own login flow. Review each allowed client metadata host.

A custom authentication callable receives a Django request. Return an HTTP
response to deny access. On success, set the verified `request.user` and
return `None`. Use this mode for standalone functions with a non-cookie
credential. The transport endpoint is CSRF-exempt outside DRF's explicit
session checks. Do not rely on an ambient session in a custom callable.

`auth=public` opens every registered standalone function to anonymous use.
Never expose private data or sensitive actions this way. The example uses
local-only credentials and debug settings. Do not deploy it as a production
configuration.
