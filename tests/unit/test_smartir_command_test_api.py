"""
Unit tests for sending SmartIR climate commands with the test endpoint
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from flask import Flask

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "app"))

from api import api_bp

CODES = {
    "commands": {
        "off": "OFF",
        "cool": {
            "auto": {"18": "COOL_18", "18.5": "COOL_18_5", "24": "COOL_24"},
            "low": {"18": "COOL_LOW_18"},
        },
        # Left behind by exports from before #67 was fixed
        "fan": {"18": {"auto": {"only": "OLD_FAN_ONLY_18"}}},
        "fan_only": {
            "auto": {"18": "FAN_ONLY_18", "19": "FAN_ONLY_19"},
            "low": {"swing": {"18": "FAN_ONLY_LOW_SWING_18"}},
            "high": {"swing": {"18": {"eco": "FAN_ONLY_HIGH_ECO_18"}}},
        },
        "volume_up": "VOLUME_UP",
    }
}


@pytest.mark.unit
@pytest.mark.parametrize(
    "command, code",
    [
        ("off", "OFF"),
        ("cool_24_auto", "COOL_24"),
        ("fan_only_19_auto", "FAN_ONLY_19"),
        ("fan_only_18_low_swing", "FAN_ONLY_LOW_SWING_18"),
        ("fan_only_18_high_swing_eco", "FAN_ONLY_HIGH_ECO_18"),
        ("cool_18.5_auto", "COOL_18_5"),
        # The Test button sends the mode and fan speed without a temperature
        ("cool_auto", "COOL_24"),
        ("cool_low", "COOL_LOW_18"),
        ("fan_only_auto", "FAN_ONLY_18"),
        ("fan_only_low", "FAN_ONLY_LOW_SWING_18"),
        ("volume_up", "VOLUME_UP"),
    ],
)
def test_smartir_command_is_looked_up(command, code):
    response, web_server = send_test_command(command)

    assert response.status_code == 200
    payload = web_server._make_ha_request.call_args[0][2]
    assert payload["command"] == f"b64:{code}"


@pytest.mark.unit
@pytest.mark.parametrize("command", ["heat_auto", "cool_turbo", "cool_30_auto"])
def test_smartir_command_missing_from_file_is_not_sent(command):
    response, web_server = send_test_command(command)

    assert response.status_code == 404
    web_server._make_ha_request.assert_not_called()


def send_test_command(command):
    web_server = Mock()
    web_server._make_ha_request = AsyncMock(return_value=[])

    app = Flask(__name__)
    app.register_blueprint(api_bp, url_prefix="/api")
    app.config["web_server"] = web_server
    app.config["device_manager"] = Mock(
        get_device=Mock(
            return_value={
                "device_type": "smartir",
                "device_code": "10000",
                "entity_type": "climate",
            }
        )
    )
    app.config["smartir_code_service"] = Mock(fetch_full_code=Mock(return_value=CODES))

    response = app.test_client().post(
        "/api/commands/test",
        json={
            "entity_id": "remote.test",
            "device_id": "climate.test",
            "command": command,
        },
    )
    return response, web_server
