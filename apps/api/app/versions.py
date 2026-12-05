"""API versions.

A version is a date. Each key is pinned to the version that was current when
it was created, so a change to the API never breaks an integration that did
not ask for it. A request can ask for another version with the
`Trilho-Version` header. There is one version so far.
"""

from __future__ import annotations

from .errors import invalid

VERSIONS = ("2026-12-01",)
CURRENT = VERSIONS[-1]
HEADER = "Trilho-Version"


def check(version: str) -> str:
    if version not in VERSIONS:
        raise invalid(
            "unsupported_api_version",
            f"Unknown API version {version}. Supported: " + ", ".join(VERSIONS) + ".",
            HEADER,
        )
    return version


def resolve(requested: str | None, pinned: str | None) -> str:
    """The header wins; otherwise the key's pinned version. Keys made before
    pinning existed are on the first version."""
    if requested is not None:
        return check(requested.strip())
    return pinned or VERSIONS[0]
