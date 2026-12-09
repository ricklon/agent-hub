"""An agent's conversations, photos and controls are its owner's.

On a hub with verified sign-in, a maker's robot goes home and hears their
household. Other signed-in people must not read it or drive it; admins can.
A hub without sign-in has nobody to tell apart and is unchanged.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from agent_hub.dashboard.access_identity import OperatorIdentity
from agent_hub.dashboard.app import make_router
from agent_hub.dashboard.authorization import DashboardAuthorization
from agent_hub.registry.models import AgentKind, OperatorRole
from agent_hub.registry.store import RegistryStore

_RICK = OperatorIdentity(email="rick@example.com", subject="sub-rick")
_ADA = OperatorIdentity(email="ada@example.com", subject="sub-ada")
_ADMIN = OperatorIdentity(email="admin@example.com", subject="sub-admin")

_SECRET = "the spare key is under the mat"

# Read routes that carry what an agent heard, said or saw.
_PRIVATE_READS = [
    "/dashboard/agents/{id}/history",
    "/dashboard/agents/{id}/conversations",
    "/dashboard/agents/{id}/conversations.json",
    "/dashboard/agents/{id}/context",
    "/dashboard/agents/{id}/transcript.txt",
    "/dashboard/agents/{id}/conversation",
]

# Actions that would take a photo, speak, or answer from the agent's memory.
_PRIVATE_ACTIONS = [
    ("/dashboard/agents/{id}/ask", {"question": "what did they say?"}),
    ("/dashboard/agents/{id}/capture", {}),
    ("/dashboard/agents/{id}/speak", {"text": "hello"}),
    ("/dashboard/agents/{id}/call_tool", {"tool": "self.camera.take_photo"}),
    ("/dashboard/agents/{id}/clear_history", {}),
]


class _FakeAuth(DashboardAuthorization):
    """Authorization that asserts a chosen identity instead of verifying a JWT."""

    def __init__(self, store: RegistryStore, identity: OperatorIdentity | None, role: str) -> None:
        super().__init__(store, {})
        self._identity = identity
        self._role = role

    async def authenticate(self, request: Request) -> None:
        request.state.operator_identity = self._identity
        request.state.operator_role = self._role


@pytest.fixture()
def image_root(tmp_path: Path) -> Path:
    root = tmp_path / "images"
    (root / "robot-ada").mkdir(parents=True)
    (root / "robot-ada" / "20261208T120000.jpg").write_bytes(b"\xff\xd8ada-photo")
    (root / "loose.jpg").write_bytes(b"\xff\xd8loose")
    return root


def _client(
    store: RegistryStore,
    image_root: Path,
    identity: OperatorIdentity | None,
    role: str = OperatorRole.OPERATOR.value,
) -> AsyncClient:
    config = {"server": {"dashboard_image_root": str(image_root)}}
    app = FastAPI()
    app.include_router(make_router(store, config, _FakeAuth(store, identity, role)))
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture()
async def agents(store: RegistryStore) -> RegistryStore:
    for device_id, owner in (
        ("robot-ada", _ADA),
        ("robot-rick", _RICK),
        ("robot-unclaimed", None),
    ):
        await store.get_or_create_agent(device_id, kind=AgentKind.MCP, label=device_id)
        await store.append_history(device_id, "user", f"{device_id}: {_SECRET}")
        if owner is not None:
            await store.claim_agent(device_id, owner.subject, owner.email)
    return store


@pytest.mark.parametrize("route", _PRIVATE_READS)
async def test_someone_elses_agent_is_not_readable(
    agents: RegistryStore, image_root: Path, route: str
) -> None:
    async with _client(agents, image_root, _RICK) as c:
        theirs = await c.get(route.format(id="robot-ada"))
        mine = await c.get(route.format(id="robot-rick"))
    assert theirs.status_code == 403
    assert "belongs to someone else" in theirs.text
    assert _SECRET not in theirs.text
    assert mine.status_code == 200


@pytest.mark.parametrize(("route", "form"), _PRIVATE_ACTIONS)
async def test_someone_elses_agent_cannot_be_driven(
    agents: RegistryStore, image_root: Path, route: str, form: dict[str, str]
) -> None:
    async with _client(agents, image_root, _RICK) as c:
        resp = await c.post(route.format(id="robot-ada"), data=form)
    assert resp.status_code == 403
    assert "belongs to someone else" in resp.text
    # Refused before anything ran: Ada's history is still there.
    assert await agents.load_history("robot-ada", limit=10)


async def test_the_owner_can_still_drive_their_own_agent(
    agents: RegistryStore, image_root: Path
) -> None:
    async with _client(agents, image_root, _RICK) as c:
        resp = await c.post("/dashboard/agents/robot-rick/clear_history")
    assert resp.status_code == 200
    assert not await agents.load_history("robot-rick", limit=10)


async def test_a_viewer_cannot_read_someone_elses_agent_either(
    agents: RegistryStore, image_root: Path
) -> None:
    async with _client(agents, image_root, _RICK, OperatorRole.VIEWER.value) as c:
        resp = await c.get("/dashboard/agents/robot-ada/history")
    assert resp.status_code == 403


async def test_an_admin_reads_every_agent(agents: RegistryStore, image_root: Path) -> None:
    async with _client(agents, image_root, _ADMIN, OperatorRole.ADMIN.value) as c:
        for device_id in ("robot-ada", "robot-rick", "robot-unclaimed"):
            resp = await c.get(f"/dashboard/agents/{device_id}/history")
            assert resp.status_code == 200
            assert _SECRET in resp.text


async def test_a_hub_without_sign_in_is_unchanged(agents: RegistryStore, image_root: Path) -> None:
    async with _client(agents, image_root, None, OperatorRole.ADMIN.value) as c:
        history = await c.get("/dashboard/agents/robot-ada/history")
        photo = await c.get(
            "/dashboard/image", params={"path": str(image_root / "robot-ada/20261208T120000.jpg")}
        )
    assert history.status_code == 200
    assert photo.status_code == 200


async def test_an_unclaimed_agent_is_claimed_before_it_is_read(
    agents: RegistryStore, image_root: Path
) -> None:
    async with _client(agents, image_root, _RICK) as c:
        before = await c.get("/dashboard/agents/robot-unclaimed/history")
        page = await c.get("/dashboard/agents/robot-unclaimed")
        claim = await c.post("/dashboard/agents/robot-unclaimed/claim")
        after = await c.get("/dashboard/agents/robot-unclaimed/history")
    assert before.status_code == 403
    assert "Nobody has claimed" in before.text
    assert page.status_code == 200
    assert "Claim as rick@example.com" in page.text
    assert _SECRET not in page.text
    assert claim.status_code == 200
    assert after.status_code == 200


async def test_someone_elses_agent_page_shows_only_who_owns_it(
    agents: RegistryStore, image_root: Path
) -> None:
    async with _client(agents, image_root, _RICK) as c:
        page = await c.get("/dashboard/agents/robot-ada")
    assert page.status_code == 200
    assert "Claimed by ada@example.com" in page.text
    assert "belongs to someone else" in page.text
    assert "Claim as" not in page.text
    assert _SECRET not in page.text
    assert "/dashboard/agents/robot-ada/history" not in page.text


async def test_someone_elses_agent_cannot_be_claimed(
    agents: RegistryStore, image_root: Path
) -> None:
    async with _client(agents, image_root, _RICK) as c:
        resp = await c.post("/dashboard/agents/robot-ada/claim")
    assert resp.status_code == 403
    agent = await agents.get_agent("robot-ada")
    assert agent is not None and agent.owner_subject == _ADA.subject


async def test_an_admin_may_still_claim_someone_elses_agent(
    agents: RegistryStore, image_root: Path
) -> None:
    async with _client(agents, image_root, _ADMIN, OperatorRole.ADMIN.value) as c:
        resp = await c.post("/dashboard/agents/robot-ada/claim")
    assert resp.status_code == 200


async def test_photos_are_their_robots_owners(agents: RegistryStore, image_root: Path) -> None:
    photo = {"path": str(image_root / "robot-ada" / "20261208T120000.jpg")}
    loose = {"path": str(image_root / "loose.jpg")}
    async with _client(agents, image_root, _RICK) as c:
        rick_sees_ada = await c.get("/dashboard/image", params=photo)
        rick_sees_loose = await c.get("/dashboard/image", params=loose)
    async with _client(agents, image_root, _ADA) as c:
        ada_sees_ada = await c.get("/dashboard/image", params=photo)
    async with _client(agents, image_root, _ADMIN, OperatorRole.ADMIN.value) as c:
        admin_sees_loose = await c.get("/dashboard/image", params=loose)
    assert rick_sees_ada.status_code == 403
    assert rick_sees_loose.status_code == 403  # in no agent's folder: admins only
    assert ada_sees_ada.status_code == 200
    assert ada_sees_ada.content == b"\xff\xd8ada-photo"
    assert admin_sees_loose.status_code == 200


async def test_relative_photo_paths_are_checked_too(
    agents: RegistryStore, image_root: Path
) -> None:
    async with _client(agents, image_root, _RICK) as c:
        resp = await c.get("/dashboard/image", params={"path": "robot-ada/20261208T120000.jpg"})
    assert resp.status_code == 403


async def test_the_agent_list_still_shows_every_agent(
    agents: RegistryStore, image_root: Path
) -> None:
    """Names and owners stay visible, so people can find and claim theirs."""
    async with _client(agents, image_root, _RICK) as c:
        resp = await c.get("/dashboard/agents")
    assert resp.status_code == 200
    for device_id in ("robot-ada", "robot-rick", "robot-unclaimed"):
        assert device_id in resp.text
    assert _SECRET not in resp.text
