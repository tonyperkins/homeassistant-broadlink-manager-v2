"""Exercise untracked device requests as sent by the Vue discovery dialog."""

import json
from unittest.mock import AsyncMock, call
from urllib.parse import quote

import pytest

pytestmark = pytest.mark.regression

SHADE = "MBR B/O shade"
COMMANDS = {"open": "code1", "close": "code2"}


@pytest.fixture
def server(flask_app):
    """Use actual storage, discovery, deletion cache and routes. Stub HA only."""
    server = flask_app.config["web_server"]
    storage = server.storage_path / "broadlink_remote_abc123_codes"
    storage.write_text(
        json.dumps({"data": {SHADE: COMMANDS, "MBR B": {"power": "other"}}})
    )
    server._get_broadlink_devices = AsyncMock(
        return_value=[{"unique_id": "abc123", "entity_id": "remote.bedroom"}]
    )
    server._make_ha_request = AsyncMock(return_value=[])
    return server


def test_adopt_slash_name_and_manage_it(client, server):
    # Adopt fetches the commands before showing the form.
    response = client.get("/api/commands/broadlink/MBR%20B/O%20shade")
    assert response.status_code == 200
    assert response.json == {"device_name": SHADE, "commands": COMMANDS}

    saved = client.post(
        "/api/devices/managed",
        json={
            "device": SHADE,
            "device_name": "Bedroom shade",
            "broadlink_entity": "remote.bedroom",
            "entity_type": "cover",
            "commands": {k: {"data": v} for k, v in COMMANDS.items()},
        },
    )
    assert saved.status_code == 201
    assert saved.json["device"]["device"] == SHADE
    remaining = client.get("/api/devices/discover").json["untracked_devices"]
    assert [d["device_name"] for d in remaining] == ["MBR B"]

    device_id = quote(saved.json["device"]["id"], safe="")
    url = f"/api/devices/managed/{device_id}"
    assert client.get(url).json["device"]["device"] == SHADE
    assert client.put(url, json={"name": "Renamed"}).status_code == 200
    assert (
        client.get(f"/api/commands/{device_id}").json["commands"]["open"]["data"]
        == "code1"
    )
    assert client.delete(url).status_code == 200


def test_delete_encoded_slash_targets_only_exact_name(client, server):
    response = client.delete("/api/devices/untracked/MBR%20B%2FO%20shade")
    assert response.status_code == 200
    assert response.json["deleted_count"] == 2
    assert server._make_ha_request.await_args_list == [
        call(
            "POST",
            "services/remote/delete_command",
            {"entity_id": "remote.bedroom", "device": SHADE, "command": command},
        )
        for command in COMMANDS
    ]
    remaining = client.get("/api/devices/discover").json["untracked_devices"]
    assert [d["device_name"] for d in remaining] == ["MBR B"]


def test_delete_missing_name_does_not_fall_back_to_prefix(client, server):
    response = client.delete("/api/devices/untracked/MBR%20B%2Funknown")
    assert response.status_code == 404
    assert "MBR B/unknown" in response.json["error"]
    server._make_ha_request.assert_not_awaited()


def test_ordinary_device_name(client, server):
    response = client.get("/api/commands/broadlink/MBR%20B")
    assert response.json["commands"] == {"power": "other"}
    assert client.delete("/api/devices/untracked/MBR%20B").status_code == 200
    server._make_ha_request.assert_awaited_once_with(
        "POST",
        "services/remote/delete_command",
        {"entity_id": "remote.bedroom", "device": "MBR B", "command": "power"},
    )


def test_leading_slash_never_redirects_delete_to_another_device(client, server):
    storage = server.storage_path / "broadlink_remote_abc123_codes"
    storage.write_text(
        json.dumps({"data": {"/shade": {"open": "a"}, "shade": {"close": "b"}}})
    )
    commands = client.get("/api/commands/broadlink//shade")
    assert commands.status_code == 200
    assert commands.json["commands"] == {"open": "a"}
    response = client.delete("/api/devices/untracked/%2Fshade")
    assert response.status_code == 200
    server._make_ha_request.assert_awaited_once_with(
        "POST",
        "services/remote/delete_command",
        {"entity_id": "remote.bedroom", "device": "/shade", "command": "open"},
    )
