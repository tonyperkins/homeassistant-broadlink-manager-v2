#!/usr/bin/env python3
"""
Unit tests for media_player custom button filtering and stateless mode in EntityGenerator.
"""

from unittest.mock import Mock
import pytest

from app.entity_generator import EntityGenerator


class TestMediaPlayerEntityGeneration:
    """Verify standard media_player commands don't spawn duplicate custom buttons."""

    @pytest.fixture
    def generator(self):
        return EntityGenerator(Mock(), "remote.hubd")

    def test_standard_media_player_commands_do_not_create_duplicate_buttons(
        self, generator
    ):
        entities = {
            "jbl": {
                "entity_type": "media_player",
                "device": "jbl",
                "friendly_name": "JBL",
                "broadlink_entity": "remote.hubd",
                "enabled": True,
                "stateless": False,
                "commands": {
                    "turn_on": "turn_on",
                    "turn_off": "turn_off",
                    "volume_up": "volume_up",
                    "volume_down": "volume_down",
                    "volume_mute": "volume_mute",
                    "play_pause": "play_pause",
                    "next_track": "next_track",
                    "previous_track": "previous_track",
                    "bass_up": "bass_up",
                    "bass_down": "bass_down",
                },
            }
        }
        broadlink_commands = {
            "jbl": {cmd: f"code_{cmd}" for cmd in entities["jbl"]["commands"]}
        }

        result = generator._build_entities_yaml(entities, broadlink_commands)

        assert "media_player" in result
        assert len(result["media_player"]) == 1
        mp = result["media_player"][0]
        assert "volume_mute" in mp["commands"]
        assert "media_play_pause" in mp["commands"]
        assert "media_next_track" in mp["commands"]
        assert "media_previous_track" in mp["commands"]

        buttons = []
        for entry in result.get("template", []):
            if "button" in entry:
                buttons.extend(entry["button"])

        button_ids = {b["unique_id"] for b in buttons}
        assert button_ids == {"jbl_bass_up_button", "jbl_bass_down_button"}

    def test_stateless_media_player_creates_buttons_for_all_commands(self, generator):
        entities = {
            "jbl": {
                "entity_type": "media_player",
                "device": "jbl",
                "friendly_name": "JBL",
                "broadlink_entity": "remote.hubd",
                "enabled": True,
                "stateless": True,
                "commands": {
                    "turn_on": "turn_on",
                    "turn_off": "turn_off",
                    "volume_up": "volume_up",
                    "bass_up": "bass_up",
                },
            }
        }
        broadlink_commands = {
            "jbl": {cmd: f"code_{cmd}" for cmd in entities["jbl"]["commands"]}
        }

        result = generator._build_entities_yaml(entities, broadlink_commands)

        assert "media_player" not in result
        buttons = []
        for entry in result.get("template", []):
            if "button" in entry:
                buttons.extend(entry["button"])

        button_ids = {b["unique_id"] for b in buttons}
        assert button_ids == {
            "jbl_turn_on",
            "jbl_turn_off",
            "jbl_volume_up",
            "jbl_bass_up",
        }
