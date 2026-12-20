from unittest.mock import Mock, patch

import pytest
from flask import Flask

from api import api_bp


@pytest.mark.parametrize("suffix", ["", "/stream"])
@pytest.mark.parametrize("entity,mac,valid", [
    ("remote.bar", "001122334455", True),
    ("remote.other", "001122334455", False),
    ("remote.bar", "abcd", False),
])
def test_learning_without_ha_connection_details(suffix, entity, mac, valid):
    app = Flask(__name__)
    app.register_blueprint(api_bp)
    server = app.config["web_server"] = Mock()
    server.get_cached_connection_info.return_value = None
    server.device_manager.get_device.return_value = {
        "broadlink_entity": entity,
        "connection": {"host": "192.0.2.1", "mac": mac, "type": 10141},
    }
    with patch("broadlink_device_manager.BroadlinkDeviceManager") as manager, patch(
        "broadlink_learner.BroadlinkLearner"
    ) as learner:
        manager.return_value.get_device_connection_info.return_value = None
        learner.return_value.authenticate.return_value = False
        response = app.test_client().post(
            "/api/commands/learn/direct" + suffix,
            json={"device_id": "player", "entity_id": "remote.bar", "command_name": "next_track"},
        )
        if valid:
            assert b"Failed to authenticate" in response.data
            learner.assert_called_once_with(
                host="192.0.2.1", mac=bytes.fromhex(mac), device_type=10141
            )
        else:
            assert b"Could not get connection info" in response.data
            learner.assert_not_called()
