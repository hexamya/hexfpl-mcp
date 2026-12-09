# Account integration — design and gate

## Current state

The default server has no account access. The local account context uses an opt-in, manually authored JSON snapshot, not a login or scrape. The provider protocol returns normalized read-only data. No passwords, cookies, refresh tokens, arbitrary tool-provided file paths, account writes or automatic network requests are part of this provider. Do not enable on a shared server: a single local MCP process trusts its connected client. Private fantasy data is shared with the model when an account tool is called.

## Authorization research (2026-12-09)

Unofficial references report PingOne OIDC, session-cookie and bearer-based access to FPL private endpoints, but none establishes permission for a third-party OAuth client. Official terms restrict automated access and data extraction. Public availability is not authorization. Live integration is gated pending explicit provider permission and a supported client registration/authorization path. Do not reuse another application's client identity or extract browser session secrets.

## Future adapter acceptance criteria

- Authorized registration and documented scopes; interactive user consent; no model-visible credentials.
- Use a supported authorization flow (e.g. authorization code + PKCE if offered), secure platform credential storage, bounded lifetimes, revocation/logout, account isolation and redacted errors.
- Validate the authenticated subject's entry binding; no arbitrary entry ID for own-team tools.
- No shared account cache, no fallbacks around denied access; test expiration, revocation and account switching against mocks and authorized test accounts.
- Separate write capability with explicit preview, human confirmation, deadline and state recheck, no blind retries, and verified outcome. No automatic chip activation.

## References

- https://fantasy.premierleague.com/help/terms
- https://github.com/jakesmith1997-sfc/fpl-api
- https://github.com/rishijatia/fantasy-pl-mcp/issues/21
- https://developer.pingidentity.com/pingone-api/auth/openid-connect-oauth-2/authorization/index.html
