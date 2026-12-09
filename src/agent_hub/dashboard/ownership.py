"""Who may see and drive an agent from the dashboard.

On a hub with verified sign-in (Cloudflare Access), an agent's conversations,
transcripts, photos and controls belong to the person who claimed it. Admins
see everything. Nobody else does, including for an agent nobody has claimed
yet: claim it first. A robot that goes home with a maker hears their household,
so "signed in" is not enough to read it.

A hub without verified sign-in (LAN, class night) has nobody to tell apart, so
everyone who reaches the dashboard sees every agent, as before.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import HTTPException, Request, status

from agent_hub.dashboard.access_identity import OperatorIdentity
from agent_hub.registry.models import Agent, OperatorRole
from agent_hub.registry.store import RegistryStore

# Per-agent routes that decide for themselves: the agent page shows a stranger
# only the name, owner and a Claim button, and claiming has its own rules.
_SELF_CHECKED_ROUTES = frozenset(
    {
        "/dashboard/agents/{device_id}",
        "/dashboard/agents/{device_id}/claim",
    }
)


def identity_of(request: Request) -> OperatorIdentity | None:
    """The verified identity authentication attached to this request, if any."""
    identity = getattr(request.state, "operator_identity", None)
    return identity if isinstance(identity, OperatorIdentity) else None


def role_of(request: Request) -> str:
    """The operator role authentication attached to this request."""
    return str(getattr(request.state, "operator_role", OperatorRole.ADMIN.value))


def may_use_agent(agent: Agent, identity: OperatorIdentity | None, role: str) -> bool:
    """Whether this person may see the agent's data and drive it.

    Args:
        agent: The agent being opened.
        identity: The verified identity, or None on a hub without sign-in.
        role: The person's operator role.

    Returns:
        True for admins, for everyone on a hub without verified sign-in, and
        for the person who claimed the agent. False otherwise, including for
        an agent nobody has claimed.
    """
    if identity is None or role == OperatorRole.ADMIN.value:
        return True
    return bool(agent.owner_subject) and agent.owner_subject == identity.subject


def image_dir_name(device_id: str) -> str:
    """The folder under the image root that a device's photos are saved in."""
    return device_id.replace(":", "-")


def make_agent_access_check(
    store: RegistryStore,
) -> Callable[[Request], Awaitable[None]]:
    """Build the router dependency that guards every per-agent route.

    Args:
        store: Registry store, to look the agent up.

    Returns:
        A dependency that raises 403 when the request names an agent this
        person may not use. Routes without a ``device_id`` path parameter,
        unknown agents (the route answers 404 itself) and the self-checked
        routes pass through.
    """

    async def check(request: Request) -> None:
        device_id = request.path_params.get("device_id")
        if not device_id:
            return
        route = request.scope.get("route")
        if getattr(route, "path", "") in _SELF_CHECKED_ROUTES:
            return
        agent = await store.get_agent(str(device_id))
        if agent is None:
            return
        if not may_use_agent(agent, identity_of(request), role_of(request)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=refusal(agent, identity_of(request)),
            )

    return check


def refusal(agent: Agent, identity: OperatorIdentity | None) -> str:
    """Why this person can't open the agent, in words they can act on."""
    if agent.owner_subject:
        return "This agent belongs to someone else."
    return "Nobody has claimed this agent yet. Claim it on its page to use it."


async def image_owner(store: RegistryStore, image_root: Path, image: Path) -> Agent | None:
    """The agent a saved photo belongs to, from the folder it was saved in.

    Photos are saved as ``<image root>/<device id with ':' as '-'>/<time>.jpg``.

    Returns:
        The matching agent, or None when the photo isn't in an agent's folder
        or no agent matches.
    """
    try:
        parts = image.relative_to(image_root).parts
    except ValueError:
        return None
    if len(parts) < 2:
        return None
    folder = parts[0]
    for agent in await store.list_agents():
        if image_dir_name(agent.device_id) == folder:
            return agent
    return None
