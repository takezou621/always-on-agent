"""Phase 2 stub: Credential Proxy.

Design rule (fixed in Phase 1): tools NEVER read secrets from env/files
directly. In Phase 2, a proxy outside the agent process will inject
short-lived credentials at tool-call time, scoped per tool, and audit
every issuance in a table the agent cannot write to.
"""
from __future__ import annotations


class CredentialProxy:
    def get(self, name: str, *, tool: str) -> str:
        raise NotImplementedError("Credential Proxy is Phase 2 — no credentials are available to tools in Phase 1")
