"""
Command API endpoints
"""

import logging
import asyncio
import json
import re
import time
from pathlib import Path
from datetime import datetime
from flask import jsonify, request, current_app, Response
from . import api_bp
from broadlink_code import parse_code, set_repeat_count

logger = logging.getLogger(__name__)


def get_web_server():
    """Get web server instance from Flask app context"""
    return current_app.config.get("web_server")


async def verify_command_in_storage(
    web_server,
    device_name: str,
    command_name: str,
    max_retries: int = 10,
    delay: float = 1.0,
) -> bool:
    """
    Verify that a command exists in Broadlink storage by polling.

    Args:
        web_server: BroadlinkWebServer instance
        device_name: Device name (storage key)
        command_name: Command name to verify
        max_retries: Maximum number of retry attempts (default: 10)
        delay: Delay in seconds between retries (default: 1.0)
    """
    import asyncio

    try:
        for attempt in range(max_retries):
            # Get all Broadlink commands from storage
            all_commands = await web_server._get_all_broadlink_commands()

            # Check if the device has commands
            device_commands = all_commands.get(device_name, {})

            # Check if the specific command exists
            if command_name in device_commands:
                if attempt > 0:
                    logger.info(
                        f"✅ Verified command '{command_name}' exists for device '{device_name}' (after {attempt + 1} attempts)"
                    )
                else:
                    logger.info(
                        f"✅ Verified command '{command_name}' exists for device '{device_name}'"
                    )
                return True

            # Command not found yet, wait and retry
            if attempt < max_retries - 1:
                logger.debug(
                    f"Command '{command_name}' not found yet, retrying in {delay}s... (attempt {attempt + 1}/{max_retries})"
                )
                await asyncio.sleep(delay)

        # All retries exhausted
        logger.warning(
            f"⚠️ Command '{command_name}' not found in storage for device '{device_name}' after {max_retries} attempts"
        )
        return False

    except Exception as e:
        logger.error(f"Error verifying command: {e}")
        return False


@api_bp.route("/commands/learn", methods=["POST"])
def learn_command():
    """Start learning a new command (synchronous call to HA)"""
    try:
        data = request.json
        logger.info(f"Learn command request data: {data}")

        entity_id = data.get("entity_id")
        device = data.get("device")
        command = data.get("command")
        command_type = data.get("command_type", "ir")
        device_id = data.get("device_id")  # For managed devices
        save_destination = data.get(
            "save_destination", "manager_only"
        )  # manager_only, integration_only, both

        logger.info(
            f"Parsed: entity_id={entity_id}, device={device}, "
            f"command={command}, type={command_type}, "
            f"device_id={device_id}, save_destination={save_destination}"
        )

        # If device is not provided, try to derive it from device_id
        if not device and device_id:
            # For managed devices, use the device_id as the device name
            # Remove entity_type prefix if present (e.g., "switch.office_lamp" -> "office_lamp")
            device = device_id.split(".")[-1] if "." in device_id else device_id
            logger.info(f"Derived device name from device_id: {device}")

        if not all([entity_id, device, command]):
            missing = []
            if not entity_id:
                missing.append("entity_id")
            if not device:
                missing.append("device (or device_id)")
            if not command:
                missing.append("command")

            error_msg = f'Missing required fields: {", ".join(missing)}'
            logger.error(error_msg)
            return jsonify({"success": False, "error": error_msg}), 400

        # Update data with derived device name if it was derived
        if device and not data.get("device"):
            data["device"] = device
            logger.info(f"Updated data with derived device: {device}")

        # Get web server instance to use its _learn_command method
        web_server = get_web_server()
        if not web_server:
            return jsonify({"error": "Web server not available"}), 500

        # Call the existing async learn_command method synchronously
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(web_server._learn_command(data))

        # If HA API returned success, handle based on save destination
        if result.get("success"):
            logger.info(
                f"✅ Learn command API call succeeded for '{command}' on device '{device}'"
            )

            # Initialize learned_code variable
            learned_code = None

            # For RF commands, keep the original notification message
            if command_type == "rf":
                # Use the message from _learn_command which tells user to check HA notifications
                logger.info(
                    f"RF command - using notification message from _learn_command"
                )
                # RF commands are always "pending" since they require multi-step process
                learned_code = "pending"
                # Add to cache only for integration_only (not both, since HA will save to storage)
                if save_destination == "integration_only":
                    web_server._add_to_storage_cache(device, command, "pending")
                    logger.info(f"✅ Added {device}/{command} to storage cache")
            # For IR commands with integration_only: Add to cache immediately and trust it
            elif save_destination == "integration_only":
                web_server._add_to_storage_cache(device, command, "pending")
                logger.info(
                    f"✅ Added {device}/{command} to storage cache - will appear as untracked immediately"
                )
                learned_code = "pending"
                result["code"] = "pending"
                result["message"] = (
                    f"✅ Command '{command}' learned and added to storage!"
                )
            else:
                # For manager_only: Save as pending and schedule background update
                # Don't block the user waiting for storage file to be written
                learned_code = "pending"
                result["code"] = "pending"
                result["message"] = (
                    f"✅ Command '{command}' learned! Code will be updated automatically in background."
                )

                # Schedule background task to poll for the actual code
                # Pass entity_id so it can delete after fetching
                # For SmartIR devices, also pass profile metadata
                smartir_metadata = None

                # Try to detect SmartIR device from devices.json first
                device_manager = current_app.config.get("device_manager")
                if device_manager and device_id:
                    managed_device = device_manager.get_device(device_id)
                    if (
                        managed_device
                        and managed_device.get("device_type") == "smartir"
                    ):
                        # This is a SmartIR device - add metadata for profile update
                        device_code = managed_device.get("device_code")
                        entity_type = managed_device.get("entity_type", "climate")
                        if device_code:
                            config_path = current_app.config.get(
                                "config_path", "/config"
                            )

                            profile_path = (
                                Path(config_path)
                                / "custom_components"
                                / "smartir"
                                / "custom_codes"
                                / entity_type
                                / f"{device_code}.json"
                            )
                            smartir_metadata = {
                                "smartir_profile": str(profile_path),
                                "device_code": device_code,
                                "platform": entity_type,
                            }
                            logger.info(
                                f"📋 SmartIR device detected from devices.json - will update profile {device_code}.json"
                            )

                # If not found in devices.json, scan SmartIR profiles by device name
                if not smartir_metadata:
                    try:
                        config_path = current_app.config.get("config_path", "/config")
                        from pathlib import Path

                        smartir_path = (
                            Path(config_path) / "custom_components" / "smartir"
                        )
                        custom_codes_path = smartir_path / "custom_codes"
                        codes_path = smartir_path / "codes"

                        # Scan both custom_codes/ and codes/ for matching profile
                        # custom_codes/ is checked first; codes/ is a fallback for
                        # built-in profiles that haven't been copied yet.
                        for base_path, base_label in [
                            (custom_codes_path, "custom_codes"),
                            (codes_path, "codes"),
                        ]:
                            if not base_path.exists() or smartir_metadata:
                                continue

                            for platform_dir in base_path.iterdir():
                                if platform_dir.is_dir():
                                    platform = platform_dir.name
                                    for profile_file in platform_dir.glob("*.json"):
                                        try:
                                            import json

                                            with open(
                                                profile_file, "r", encoding="utf-8"
                                            ) as f:
                                                profile_data = json.load(f)

                                            # Generate device name from manufacturer/model
                                            import re

                                            manufacturer = profile_data.get(
                                                "manufacturer", ""
                                            )
                                            model = profile_data.get(
                                                "supportedModels", [""]
                                            )[0]
                                            profile_device_name = f"{manufacturer.lower()}_{model.lower()}"
                                            profile_device_name = re.sub(
                                                r"[^a-z0-9]+", "_", profile_device_name
                                            )

                                            # Check if this profile matches the device being learned
                                            if profile_device_name == device.lower():
                                                device_code = profile_file.stem

                                                # If found in codes/, copy to
                                                # custom_codes/ so learning/polling
                                                # can update it there.
                                                target_path = profile_file
                                                if base_label == "codes":
                                                    custom_dir = (
                                                        custom_codes_path / platform
                                                    )
                                                    custom_dir.mkdir(
                                                        parents=True, exist_ok=True
                                                    )
                                                    target_path = (
                                                        custom_dir / profile_file.name
                                                    )
                                                    with open(
                                                        target_path,
                                                        "w",
                                                        encoding="utf-8",
                                                    ) as wf:
                                                        json.dump(
                                                            profile_data,
                                                            wf,
                                                            indent=2,
                                                            ensure_ascii=False,
                                                        )
                                                    logger.info(
                                                        f"📋 Copied builtin profile "
                                                        f"{device_code}.json from "
                                                        f"codes/ to custom_codes/ "
                                                        f"for learning"
                                                    )

                                                smartir_metadata = {
                                                    "smartir_profile": str(target_path),
                                                    "device_code": device_code,
                                                    "platform": platform,
                                                }
                                                logger.info(
                                                    f"📋 SmartIR device detected by profile scan - "
                                                    f"will update profile {device_code}.json"
                                                )
                                                break
                                        except Exception as e:
                                            logger.debug(
                                                f"Error checking profile {profile_file}: {e}"
                                            )
                                    if smartir_metadata:
                                        break
                    except Exception as e:
                        logger.debug(f"Error scanning SmartIR profiles: {e}")

                logger.info(
                    f"Scheduling background poll for command '{command}' on device '{device}'"
                )
                web_server.schedule_command_poll(
                    device_id,
                    device,
                    command,
                    entity_id if save_destination == "manager_only" else None,
                    smartir_metadata,
                )

                # NOTE: We DON'T add to storage cache for manager_only commands
                # because we want to fetch the actual code from storage files

            # Handle save destination logic
            if device_id:
                device_manager = current_app.config.get("device_manager")

                # Save to devices.json if destination allows it
                if save_destination in ["manager_only", "both"]:
                    try:
                        if device_manager:
                            managed_device = device_manager.get_device(device_id)
                            if managed_device:
                                # Add the new command to the device's commands
                                if "commands" not in managed_device:
                                    managed_device["commands"] = {}

                                # Store the learned code so we don't depend on .storage files
                                managed_device["commands"][command] = {
                                    "data": learned_code if learned_code else "pending",
                                    "type": command_type,
                                    "name": command,
                                }

                                # Save updated device
                                device_manager.update_device(device_id, managed_device)
                                logger.info(
                                    f"✅ Updated devices.json for {device_id} "
                                    f"with new command '{command}' "
                                    f"(save_destination={save_destination})"
                                )
                            else:
                                logger.warning(
                                    f"⚠️ Device {device_id} not found in device manager"
                                )
                        else:
                            logger.warning("⚠️ Device manager not available")
                    except Exception as save_error:
                        logger.error(f"❌ Error updating devices.json: {save_error}")
                        # Don't fail the request if devices.json update fails

                # For manager_only, deletion will happen in background AFTER fetching the code
                # This is handled by the polling thread (see schedule_command_poll above)
                if save_destination == "manager_only":
                    logger.info(
                        f"ℹ️ Deletion of '{command}' from integration storage will happen after code is fetched"
                    )

                # Log if integration_only (no devices.json update)
                if save_destination == "integration_only":
                    logger.info(
                        f"ℹ️ Skipping devices.json update for '{command}' - save_destination=integration_only"
                    )

            # Close the event loop
            loop.close()

            return jsonify(result)
        else:
            loop.close()
            return jsonify(result), 400

    except Exception as e:
        logger.error(f"Error learning command: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/send-raw", methods=["POST"])
def send_raw_command():
    """Send a raw IR/RF code directly to Broadlink device"""
    try:
        data = request.json
        logger.info(f"Send raw command request data: {data}")

        entity_id = data.get("entity_id")
        command = data.get("command")  # Raw base64 IR/RF code
        command_type = data.get("command_type", "ir")  # 'ir' or 'rf'

        if not entity_id or not command:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": "Missing required fields: entity_id, command",
                    }
                ),
                400,
            )

        # Check if the command is a placeholder (e.g., "pending")
        if command.lower() in ["pending", "null", "none", ""]:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": f"Command has not been learned yet (status: {command})",
                    }
                ),
                400,
            )

        # Get web server for HA API calls
        web_server = get_web_server()
        if not web_server:
            return jsonify({"success": False, "error": "Web server not available"}), 500

        # Send raw code directly to Home Assistant
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        # For raw codes, prefix with 'b64:' to tell Broadlink it's a base64-encoded raw command
        # This allows sending raw codes without learning them first
        service_payload = {
            "entity_id": entity_id,
            "command": f"b64:{command}",
        }  # Prefix with b64: for raw codes

        # Log what we're sending
        if command_type == "rf":
            logger.info(
                f"Sending raw RF code to HA (code length: {len(command)} chars)"
            )
        else:
            logger.info(
                f"Sending raw IR code to HA (code length: {len(command)} chars)"
            )

        logger.info(f"Service payload: {service_payload}")

        result = loop.run_until_complete(
            web_server._make_ha_request(
                "POST", "services/remote/send_command", service_payload
            )
        )
        loop.close()

        # HA service calls return empty dict/list on success, None on failure
        logger.info(f"HA API result: {result} (type: {type(result)})")
        if result is not None:
            logger.info("✅ Raw command sent successfully")
            return jsonify({"success": True, "message": "Command sent successfully"})
        else:
            logger.error("❌ HA API returned None - command failed")
            return jsonify({"success": False, "error": "Failed to send command"}), 400

    except Exception as e:
        logger.error(f"Error sending raw command: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/test", methods=["POST"])
def test_command():
    """Test a learned command by sending it"""
    try:
        data = request.json
        logger.info(f"Test command request data: {data}")

        entity_id = data.get("entity_id")
        device = data.get("device")
        command = data.get("command")
        device_id = data.get("device_id")  # Entity ID to look up command mapping

        logger.info(
            f"Parsed - entity_id: {entity_id}, device: {device}, command: {command}, device_id: {device_id}"
        )

        # If device is not provided, try to derive it from device_id
        if not device and device_id:
            # For managed devices, use the device_id as the device name
            # Remove entity_type prefix if present (e.g., "switch.office_lamp" -> "office_lamp")
            device = device_id.split(".")[-1] if "." in device_id else device_id
            logger.info(f"Derived device name from device_id: {device}")

        if not all([entity_id, device, command]):
            missing = []
            if not entity_id:
                missing.append("entity_id")
            if not device:
                missing.append("device")
            if not command:
                missing.append("command")

            error_msg = f'Missing required fields: {", ".join(missing)}'
            logger.error(f"{error_msg}. Received data: {data}")
            return jsonify({"success": False, "error": error_msg}), 400

        # Get device manager to look up command mapping and device type
        device_manager = current_app.config.get("device_manager")
        is_smartir = False
        entity_data = None

        if device_id and device_manager:
            entity_data = device_manager.get_device(device_id)
            if entity_data:
                logger.info(f"Found device in device_manager: {device_id}")

        if entity_data:
            is_smartir = entity_data.get("device_type") == "smartir"
            logger.info(
                f"Device type detected: {'SmartIR' if is_smartir else 'Broadlink'}"
            )
            commands_mapping = entity_data.get("commands", {})

            # Look up the actual command code from the mapping
            command_data = commands_mapping.get(command, command)

            # If command_data is a dict (metadata), extract the actual code
            if isinstance(command_data, dict):
                # Command stored with metadata: {'code': 'JgBQAAA...', 'command_type': 'ir', ...}
                actual_command = command_data.get(
                    "code", command_data.get("data", command)
                )
                logger.info(
                    f"Command mapping: '{command}' -> extracted code from metadata"
                )
            else:
                # Command stored as string directly
                actual_command = command_data
                logger.info(f"Command mapping: '{command}' -> '{actual_command}'")

            command = actual_command
        else:
            logger.warning(f"Entity data not found for device_id: {device_id}")

        # Get web server instance
        web_server = get_web_server()
        if not web_server:
            return jsonify({"error": "Web server not available"}), 500

        # Call HA service to send the command
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        # For SmartIR devices, we need to look up the raw IR code from the SmartIR code file
        if is_smartir:
            logger.info(
                f"SmartIR device detected - looking up raw IR code for command '{command}'"
            )

            # Get SmartIR code service to look up the raw code
            smartir_code_service = current_app.config.get("smartir_code_service")
            if not smartir_code_service:
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": "SmartIR code service not available",
                        }
                    ),
                    500,
                )

            # Get device code and entity type
            device_code = entity_data.get("device_code")
            entity_type = entity_data.get("entity_type", "climate")

            if not device_code:
                return (
                    jsonify(
                        {"success": False, "error": "SmartIR device_code not found"}
                    ),
                    400,
                )

            # Look up the raw IR code from SmartIR code file
            try:
                code_data = smartir_code_service.fetch_full_code(
                    entity_type, device_code
                )
                if not code_data:
                    return (
                        jsonify(
                            {
                                "success": False,
                                "error": f"SmartIR code file {device_code} not found",
                            }
                        ),
                        404,
                    )

                # Extract the raw code for this command
                commands_data = code_data.get("commands", {})

                # Check if command is in format "mode_temp_fan[_swing][_preset]"
                if "_" in command:
                    parts = command.split("_")
                    # The mode is everything before the temperature, as it can
                    # contain underscores (fan_only)
                    for i, part in enumerate(parts):
                        if i > 0 and part.isdigit():
                            parts = ["_".join(parts[:i])] + parts[i:]
                            break
                    if len(parts) >= 2:
                        mode = parts[0]
                        temp = parts[1] if parts[1].isdigit() else None
                        fan = parts[2] if len(parts) > 2 else None
                        swing = parts[3] if len(parts) > 3 else None

                        logger.info(
                            f"Parsing command: mode='{mode}', temp='{temp}', "
                            f"fan='{fan}', swing='{swing}'"
                        )

                        # SmartIR nesting: mode → fan → swing → temp
                        # Temperature is always the leaf string value
                        mode_data = commands_data.get(mode)
                        if isinstance(mode_data, dict):
                            if fan and fan in mode_data:
                                fan_data = mode_data[fan]
                                if isinstance(fan_data, dict):
                                    if swing and swing in fan_data:
                                        # mode → fan → swing → temp
                                        swing_data = fan_data[swing]
                                        if isinstance(swing_data, dict) and temp:
                                            raw_code = swing_data.get(temp)
                                            logger.info(
                                                f"Found code for {mode}/{fan}/"
                                                f"{swing}/{temp}°C"
                                            )
                                        elif isinstance(swing_data, str):
                                            raw_code = swing_data
                                            logger.info(
                                                f"Found code for {mode}/{fan}/"
                                                f"{swing}"
                                            )
                                        else:
                                            # No temp match, try first
                                            raw_code = (
                                                next(iter(swing_data.values()))
                                                if swing_data
                                                else None
                                            )
                                    elif temp and temp in fan_data:
                                        # mode → fan → temp (no swing)
                                        raw_code = fan_data[temp]
                                        logger.info(
                                            f"Found code for {mode}/{fan}/" f"{temp}°C"
                                        )
                                    else:
                                        # No specific temp, use default
                                        default_temp = "24"
                                        if default_temp in fan_data:
                                            raw_code = fan_data[default_temp]
                                        else:
                                            raw_code = (
                                                next(iter(fan_data.values()))
                                                if fan_data
                                                else None
                                            )
                                        logger.info(
                                            f"Using default/first temp "
                                            f"for {mode}/{fan}"
                                        )
                                else:
                                    raw_code = fan_data
                            else:
                                # No fan match, try first fan mode
                                if mode_data:
                                    first_fan = next(iter(mode_data.values()))
                                    if isinstance(first_fan, dict):
                                        raw_code = (
                                            next(iter(first_fan.values()))
                                            if first_fan
                                            else None
                                        )
                                    else:
                                        raw_code = first_fan
                                else:
                                    raw_code = None
                        else:
                            raw_code = mode_data
                    else:
                        raw_code = commands_data.get(command)
                else:
                    # Direct command lookup
                    raw_code = commands_data.get(command)

                # For climate devices, commands may still be nested
                if isinstance(raw_code, dict):
                    logger.info(
                        f"Command '{command}' has additional nesting, "
                        f"extracting first value"
                    )
                    raw_code = next(iter(raw_code.values())) if raw_code else None

                    if isinstance(raw_code, dict):
                        logger.info(
                            f"Command '{command}' has multiple levels of "
                            f"nesting, extracting first value again"
                        )
                        raw_code = next(iter(raw_code.values())) if raw_code else None

                if not raw_code or not isinstance(raw_code, str):
                    return (
                        jsonify(
                            {
                                "success": False,
                                "error": f'Command "{command}" not found or invalid in SmartIR code file {device_code}',
                            }
                        ),
                        404,
                    )

                # Check if the code is a placeholder (e.g., "pending")
                if raw_code.lower() in ["pending", "null", "none", ""]:
                    return (
                        jsonify(
                            {
                                "success": False,
                                "error": f'Command "{command}" has not been learned yet (status: {raw_code})',
                            }
                        ),
                        400,
                    )

                logger.info(
                    f"Found raw IR code for command '{command}' in SmartIR code file {device_code}"
                )

                # Send the raw code directly with b64: prefix
                # The b64: prefix tells Broadlink it's a base64-encoded raw command
                service_payload = {
                    "entity_id": entity_id,
                    "command": f"b64:{raw_code}",
                }  # Prefix with b64: for raw codes
                logger.info(
                    f"Sending SmartIR raw code to HA (code length: {len(raw_code)} chars)"
                )

            except Exception as e:
                logger.error(f"Error looking up SmartIR code: {e}")
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": f"Failed to look up SmartIR code: {str(e)}",
                        }
                    ),
                    500,
                )
        else:
            # Broadlink device - send raw code with b64: prefix OR command name if pending
            # This allows us to control commands in devices.json without relying on .storage files

            # If command is "pending" or "error", send command name instead of raw code
            if command in ["pending", "error"]:
                logger.info(
                    f"Command is '{command}' - sending command name to HA instead of raw code"
                )
                # Send the command name - HA will look it up from its storage
                service_payload = {
                    "entity_id": entity_id,
                    "command": data.get("command"),  # Use original command name
                }
                logger.info(
                    f"Sending command name '{data.get('command')}' to HA (will be looked up from storage)"
                )
            else:
                # Send raw code with b64: prefix
                service_payload = {
                    "entity_id": entity_id,
                    "command": f"b64:{command}",
                }
                logger.info(
                    f"Sending Broadlink raw code to HA (code length: {len(command)} chars)"
                )

        result = loop.run_until_complete(
            web_server._make_ha_request(
                "POST", "services/remote/send_command", service_payload
            )
        )
        loop.close()

        # HA service calls return empty dict/list on success, None on failure
        logger.info(f"HA API result: {result} (type: {type(result)})")
        if result is not None:
            logger.info("✅ Command sent successfully")
            return jsonify({"success": True, "message": "Command sent successfully"})
        else:
            logger.error("❌ HA API returned None - command failed")
            return jsonify({"success": False, "error": "Failed to send command"}), 400

    except Exception as e:
        logger.error(f"Error testing command: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/<device_id>/<command_name>", methods=["DELETE"])
def delete_command(device_id, command_name):
    """Delete a command from a device"""
    try:
        device_manager = current_app.config.get("device_manager")
        web_server = current_app.config.get("web_server")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        # Get device
        device = device_manager.get_device(device_id)
        if not device:
            return jsonify({"error": "Device not found"}), 404

        # Check command exists
        commands = device.get("commands", {})
        if command_name not in commands:
            return jsonify({"error": "Command not found"}), 404

        logger.info(f"Delete command request:")
        logger.info(f"  device_id: {device_id}")
        logger.info(f"  command_name: {command_name}")

        # Check if we should regenerate entities after deletion (from query parameter)
        regenerate_entities = (
            request.args.get("regenerate_entities", "false").lower() == "true"
        )
        logger.info(f"  regenerate_entities: {regenerate_entities}")

        # Delete from devices.json
        if not device_manager.delete_command(device_id, command_name):
            return jsonify({"success": False, "error": "Failed to delete command"}), 500

        logger.info(f"✅ Command '{command_name}' deleted successfully")

        # If requested, regenerate entities to update entity configurations
        entities_regenerated = False
        if regenerate_entities and web_server:
            try:
                logger.info(
                    f"🔄 Regenerating entities after deleting command '{command_name}'..."
                )
                # Get all devices
                all_devices = device_manager.get_all_devices()
                broadlink_devices = {
                    k: v
                    for k, v in all_devices.items()
                    if v.get("device_type", "broadlink") == "broadlink"
                }

                if broadlink_devices:
                    from entity_generator_v2 import EntityGeneratorV2

                    generator = EntityGeneratorV2(
                        device_manager=device_manager,
                        config_path=str(web_server.config_loader.get_config_path()),
                        package_output_path=web_server.config_loader.get_package_output_path(),
                    )
                    result = generator.generate_all_devices(broadlink_devices)
                    if result.get("success"):
                        entities_regenerated = True
                        logger.info(
                            f"✅ Regenerated {result.get('entities_count', 0)} entities"
                        )
                    else:
                        logger.warning(
                            f"⚠️ Entity regeneration failed: {result.get('message')}"
                        )

            except Exception as regen_error:
                logger.error(f"Error regenerating entities: {regen_error}")

        return jsonify(
            {
                "success": True,
                "message": f"Command '{command_name}' deleted successfully",
                "entities_regenerated": entities_regenerated,
            }
        )

    except Exception as e:
        logger.error(f"Error deleting command: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/<device_id>/<command_name>/rename", methods=["POST"])
def rename_command(device_id, command_name):
    """Rename a tracked command on a device (fixes typos without relearning)"""
    try:
        device_manager = current_app.config.get("device_manager")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        data = request.json or {}
        new_name = (data.get("new_name") or "").strip()

        # Get device
        device = device_manager.get_device(device_id)
        if not device:
            return jsonify({"error": "Device not found"}), 404

        # Check command exists
        commands = device.get("commands", {})
        if command_name not in commands:
            return jsonify({"error": "Command not found"}), 404

        # Validate the new name
        if not new_name:
            return jsonify({"error": "New command name is required"}), 400
        if not re.fullmatch(r"[A-Za-z0-9_-]+", new_name):
            return (
                jsonify(
                    {
                        "error": "Command name may only contain letters, numbers, underscores, and dashes"
                    }
                ),
                400,
            )
        if new_name == command_name:
            return jsonify(
                {"success": True, "message": "Command name unchanged", "renamed": False}
            )
        if new_name in commands:
            return (
                jsonify(
                    {
                        "error": f"A command named '{new_name}' already exists on this device"
                    }
                ),
                409,
            )

        if not device_manager.rename_command(device_id, command_name, new_name):
            return jsonify({"error": "Failed to rename command"}), 500

        logger.info(f"✅ Command '{command_name}' renamed to '{new_name}'")
        return jsonify(
            {
                "success": True,
                "message": f"Command '{command_name}' renamed to '{new_name}'",
                "renamed": True,
            }
        )

    except Exception as e:
        logger.error(f"Error renaming command: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/commands/<device_id>/<command_name>/repeat", methods=["GET"])
def get_command_repeat(device_id, command_name):
    """Get the repeat count stored in a command's learned code"""
    try:
        device_manager = current_app.config.get("device_manager")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        device = device_manager.get_device(device_id)
        if not device:
            return jsonify({"error": "Device not found"}), 404

        command = device.get("commands", {}).get(command_name)
        if not command:
            return jsonify({"error": "Command not found"}), 404

        try:
            info = parse_code(command.get("data", ""))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify(
            {
                "device_id": device_id,
                "command_name": command_name,
                "repeat": info["repeat"],
                "type_byte": info["type_byte"],
                "type": info["type"],
                "min": 0,
                "max": 255,
            }
        )

    except Exception as e:
        logger.error(f"Error getting command repeat count: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/commands/<device_id>/<command_name>/repeat", methods=["POST"])
def set_command_repeat(device_id, command_name):
    """
    Set the repeat count stored in a command's learned code.

    The repeat byte tells the Broadlink hardware how many extra times to
    transmit the frame back-to-back, so a single send can behave like a
    held button (TV lifts, RF motors). The stored code is patched in place;
    regenerate entities to propagate the change to Home Assistant.
    """
    try:
        device_manager = current_app.config.get("device_manager")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        data = request.json or {}
        repeat = data.get("repeat")

        device = device_manager.get_device(device_id)
        if not device:
            return jsonify({"error": "Device not found"}), 404

        command = device.get("commands", {}).get(command_name)
        if not command:
            return jsonify({"error": "Command not found"}), 404

        try:
            new_code = set_repeat_count(command.get("data", ""), repeat)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        if not device_manager.update_command_data(device_id, command_name, new_code):
            return jsonify({"error": "Failed to save command"}), 500

        logger.info(
            f"✅ Set repeat count for '{command_name}' on '{device_id}' to {repeat}"
        )
        return jsonify(
            {
                "success": True,
                "message": f"Repeat count for '{command_name}' set to {repeat}",
                "repeat": repeat,
                "data": new_code,
            }
        )

    except Exception as e:
        logger.error(f"Error setting command repeat count: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/commands/delete-from-storage", methods=["POST"])
def delete_command_from_storage():
    """Delete a command from Broadlink Integration storage (.storage files)"""
    try:
        data = request.json
        logger.info(f"🗑️ Delete from storage request: {data}")

        device = data.get("device")
        command = data.get("command")

        if not device or not command:
            error_msg = f"Missing device or command parameter: device={device}, command={command}"
            logger.error(f"❌ {error_msg}")
            return (
                jsonify({"success": False, "error": error_msg}),
                400,
            )

        logger.info(
            f"🗑️ Deleting command '{command}' from Broadlink storage for device '{device}'"
        )

        # Get web server instance
        web_server = get_web_server()
        if not web_server:
            logger.error("❌ Web server not available")
            return jsonify({"success": False, "error": "Web server not available"}), 500

        # Call HA API to delete the command
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        # Use HA's remote.delete_command service
        # The device parameter should be the storage key (e.g., "tony_s_office_workbench_lamp")
        # We need to find the corresponding entity_id
        device_manager = current_app.config.get("device_manager")
        entity_id = None

        if device_manager:
            # Try to find the device by its storage name
            all_devices = device_manager.get_all_devices()
            for dev_id, dev_data in all_devices.items():
                # Check if device field matches, or if device_id matches (when device field is missing)
                storage_key = dev_data.get("device") or dev_id
                if storage_key == device:
                    entity_id = dev_data.get("broadlink_entity")
                    logger.info(
                        f"🔍 Found entity_id '{entity_id}' for storage key '{device}' (device_id: {dev_id})"
                    )
                    break

        if not entity_id:
            # Fallback: assume device is already the entity name part
            entity_id = f"remote.{device}"
            logger.warning(f"⚠️ Could not find entity_id, using fallback: {entity_id}")

        # HA's remote.delete_command requires: entity_id, device (storage key), and command (list)
        service_payload = {
            "entity_id": entity_id,
            "device": device,  # The storage key (e.g., "tony_s_office_workbench_lamp")
            "command": [command],  # Must be a list
        }
        logger.info(f"🔧 Calling HA service with payload: {service_payload}")

        result = loop.run_until_complete(
            web_server._make_ha_request(
                "POST", "services/remote/delete_command", service_payload
            )
        )
        loop.close()

        logger.info(f"📥 HA API response: {result}")

        if result is not None:
            logger.info(
                f"✅ Command '{command}' deleted from Broadlink storage via {entity_id}"
            )

            # Add to deletion cache for optimistic UI update
            # This prevents the command from showing as "untracked" during storage file update lag
            web_server._add_to_deletion_cache(device, command)
            logger.info(f"Added {device}/{command} to deletion cache for optimistic UI")

            # Also remove from storage cache immediately
            web_server._remove_from_storage_cache(device, command)
            logger.info(f"Removed {device}/{command} from storage cache")

            return jsonify(
                {
                    "success": True,
                    "message": f"Command '{command}' deleted from Broadlink storage",
                }
            )
        else:
            logger.error("❌ HA API returned None - delete failed")
            return (
                jsonify({"success": False, "error": "Failed to delete from storage"}),
                400,
            )

    except Exception as e:
        logger.error(f"Error deleting command from storage: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/<device_id>", methods=["GET"])
def get_device_commands(device_id):
    """Get all commands for a device"""
    try:
        device_manager = current_app.config.get("device_manager")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        device = device_manager.get_device(device_id)
        if not device:
            logger.warning(f"Device '{device_id}' not found")
            return jsonify({"error": "Device not found"}), 404

        commands = device.get("commands", {})
        logger.info(f"Returning {len(commands)} commands for device '{device_id}'")

        return jsonify({"commands": commands, "device_id": device_id})

    except Exception as e:
        logger.error(f"Error getting commands: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/commands/broadlink/<device_name>", methods=["GET"])
def get_broadlink_commands(device_name):
    """Get learned commands from Broadlink storage files"""
    try:
        web_server = get_web_server()
        if not web_server:
            return jsonify({"error": "Web server not available"}), 500

        # Get all Broadlink commands
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        all_commands = loop.run_until_complete(web_server._get_all_broadlink_commands())
        loop.close()

        # Get commands for specific device
        device_commands = all_commands.get(device_name, {})

        return jsonify({"commands": device_commands, "device_name": device_name})

    except Exception as e:
        logger.error(f"Error getting Broadlink commands: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/commands/untracked", methods=["GET"])
def get_untracked_commands():
    """Get commands that exist in Broadlink storage but not in metadata"""
    try:
        web_server = get_web_server()
        device_manager = current_app.config.get("device_manager")

        if not device_manager or not web_server:
            return jsonify({"error": "Device manager or web server not available"}), 500

        # Get all commands from Broadlink storage
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        broadlink_commands = loop.run_until_complete(
            web_server._get_all_broadlink_commands()
        )
        loop.close()

        # Get all tracked commands from devices.json
        all_devices = device_manager.get_all_devices()
        tracked_commands = {}

        # Build a map of device_name -> tracked command names
        for device_id, device_data in all_devices.items():
            # Use the 'device' field which is the Broadlink storage key
            # This is what's used when learning commands via HA API
            device_name = device_data.get("device", device_id)

            logger.debug(f"Mapping device {device_id} -> storage key {device_name}")

            # Commands is a dict like {"turn_on": {"data": "...", "type": "rf"}}
            commands_dict = device_data.get("commands", {})
            tracked_commands[device_name] = set(commands_dict.keys())

            logger.debug(
                f"  Tracked commands for {device_name}: {tracked_commands[device_name]}"
            )

        # Cleanup expired deletion cache entries
        web_server._cleanup_deletion_cache()

        # Find untracked commands (excluding recently deleted ones)
        untracked = {}
        logger.info(f"🔍 Checking for untracked commands...")
        logger.info(f"📦 Broadlink storage devices: {list(broadlink_commands.keys())}")
        logger.info(f"📋 Tracked devices: {list(tracked_commands.keys())}")

        for device_name, commands in broadlink_commands.items():
            tracked = tracked_commands.get(device_name, set())
            logger.info(f"🔍 Device '{device_name}':")
            logger.info(f"  Storage commands: {list(commands.keys())}")
            logger.info(f"  Tracked commands: {list(tracked)}")

            untracked_for_device = {
                cmd: data
                for cmd, data in commands.items()
                if cmd not in tracked
                and not web_server._is_recently_deleted(device_name, cmd)
            }

            if untracked_for_device:
                logger.info(
                    f"  ⚠️ Untracked commands: {list(untracked_for_device.keys())}"
                )
            else:
                logger.info(f"  ✅ All commands tracked")

            if untracked_for_device:
                untracked[device_name] = {
                    "commands": untracked_for_device,
                    "count": len(untracked_for_device),
                }

        return jsonify(
            {
                "untracked": untracked,
                "total_count": sum(d["count"] for d in untracked.values()),
            }
        )

    except Exception as e:
        logger.error(f"Error getting untracked commands: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/commands/import", methods=["POST"])
def import_commands():
    """Import untracked commands into a device's metadata"""
    try:
        data = request.json
        logger.info(f"📥 Import request data: {data}")

        device_id = data.get("device_id")  # Target device to import into
        source_device = data.get("source_device")  # Broadlink device name
        commands = data.get("commands", [])  # List of command names to import

        logger.info(
            f"📥 Parsed: device_id={device_id}, source_device={source_device}, commands={commands}"
        )

        if not device_id or not source_device or not commands:
            error_msg = f"Missing required fields: device_id={device_id}, source_device={source_device}, commands={commands}"
            logger.error(f"❌ {error_msg}")
            return (
                jsonify(
                    {
                        "success": False,
                        "error": error_msg,
                    }
                ),
                400,
            )

        device_manager = current_app.config.get("device_manager")
        web_server = get_web_server()

        if not device_manager or not web_server:
            logger.error("❌ Device manager or web server not available")
            return jsonify({"error": "Required services not available"}), 500

        # Get device from device_manager
        entity_data = device_manager.get_device(device_id)

        if not entity_data:
            logger.error(f"❌ Device '{device_id}' not found")
            return (
                jsonify({"error": f"Device '{device_id}' not found in device manager"}),
                404,
            )

        # Get commands from Broadlink storage
        logger.info(
            f"📦 Fetching commands from Broadlink storage for device '{source_device}'..."
        )
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        broadlink_commands = loop.run_until_complete(
            web_server._get_all_broadlink_commands()
        )
        loop.close()

        storage_commands = broadlink_commands.get(source_device, {})
        logger.info(
            f"📦 Found {len(storage_commands)} commands in storage for '{source_device}'"
        )

        # Add commands to device metadata with proper data
        device_commands = entity_data.get("commands", {})
        imported_count = 0

        for cmd in commands:
            if cmd in storage_commands:
                cmd_data = storage_commands[cmd]
                cmd_type = detect_command_type(cmd_data)
                device_commands[cmd] = {
                    "data": cmd_data,
                    "type": cmd_type,
                    "command_type": cmd_type,
                    "name": cmd,
                }
                imported_count += 1
                logger.info(f"  ✅ Imported '{cmd}' ({cmd_type})")
            else:
                logger.warning(f"  ⚠️ Command '{cmd}' not found in storage")

        entity_data["commands"] = device_commands

        # Save to device_manager
        device_manager.update_device(device_id, entity_data)

        logger.info(
            f"✅ Imported {imported_count} commands from '{source_device}' to device '{device_id}'"
        )

        return jsonify(
            {
                "success": True,
                "message": f"Imported {imported_count} commands successfully",
                "imported_count": imported_count,
            }
        )

    except Exception as e:
        logger.error(f"❌ Error importing commands: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/sync", methods=["POST"])
def sync_commands():
    """Sync all device commands with Broadlink storage"""
    try:
        logger.info("🔄 Starting command sync...")
        device_manager = current_app.config.get("device_manager")
        web_server = get_web_server()

        if not all([device_manager, web_server]):
            logger.error("❌ Required services not available")
            return jsonify({"error": "Required services not available"}), 500

        # Get all commands from Broadlink storage
        logger.info("📦 Fetching commands from Broadlink storage...")
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        broadlink_commands = loop.run_until_complete(
            web_server._get_all_broadlink_commands()
        )
        loop.close()

        logger.info(f"📦 Found commands for devices: {list(broadlink_commands.keys())}")

        synced_devices = []
        total_added = 0
        total_removed = 0
        total_updated = 0  # Track commands that had type updated

        # Sync managed devices (from device_manager - devices.json)
        managed_devices = device_manager.get_all_devices()
        logger.info(
            f"📋 Found {len(managed_devices)} managed devices: {list(managed_devices.keys())}"
        )

        for device_id, device_data in managed_devices.items():
            device_name = device_data.get("device") or device_id
            logger.info(
                f"🔍 Checking managed device '{device_id}' (storage name: '{device_name}')"
            )

            storage_commands = broadlink_commands.get(device_name, {})
            tracked_commands = device_data.get("commands", {})

            commands_to_add = {}
            commands_to_update = {}

            # Get recently deleted commands for this device to skip during sync
            recently_deleted = web_server.recently_deleted_commands.get(device_name, {})

            for cmd_name, cmd_data in storage_commands.items():
                # Skip commands that were recently deleted (optimistic UI)
                if cmd_name in recently_deleted:
                    logger.debug(
                        f"  ⏭️ Skipping recently deleted command '{cmd_name}' during sync"
                    )
                    continue

                cmd_type = detect_command_type(cmd_data)

                if cmd_name not in tracked_commands:
                    # New command - add it
                    commands_to_add[cmd_name] = {
                        "command_type": cmd_type,
                        "type": cmd_type,
                    }
                else:
                    # Existing command - check if type needs updating
                    existing_cmd = tracked_commands[cmd_name]
                    if isinstance(existing_cmd, dict):
                        existing_type = existing_cmd.get(
                            "command_type"
                        ) or existing_cmd.get("type")
                    else:
                        existing_type = None

                    if existing_type != cmd_type:
                        # Type mismatch - update it
                        commands_to_update[cmd_name] = {
                            "command_type": cmd_type,
                            "type": cmd_type,
                        }

            commands_to_remove = [
                cmd_name
                for cmd_name in tracked_commands.keys()
                if cmd_name not in storage_commands
            ]

            if commands_to_add or commands_to_remove or commands_to_update:
                updated_commands = {**tracked_commands}

                for cmd_name, cmd_data in commands_to_add.items():
                    updated_commands[cmd_name] = cmd_data
                    total_added += 1

                for cmd_name, cmd_data in commands_to_update.items():
                    updated_commands[cmd_name] = cmd_data
                    total_updated += 1
                    logger.info(
                        f"  ✏️ Updated type for '{cmd_name}' to {cmd_data['type']}"
                    )

                for cmd_name in commands_to_remove:
                    del updated_commands[cmd_name]
                    total_removed += 1

                device_data["commands"] = updated_commands
                device_manager.update_device(device_id, device_data)

                synced_devices.append(
                    {
                        "device_id": device_id,
                        "device_name": device_name,
                        "added": len(commands_to_add),
                        "updated": len(commands_to_update),
                        "removed": len(commands_to_remove),
                    }
                )

        logger.info(
            f"✅ Command sync complete: {len(synced_devices)} devices updated, "
            f"{total_added} added, {total_updated} updated, {total_removed} removed"
        )

        return jsonify(
            {
                "success": True,
                "synced_devices": synced_devices,
                "total_devices": len(synced_devices),
                "total_added": total_added,
                "total_updated": total_updated,
                "total_removed": total_removed,
            }
        )

    except Exception as e:
        logger.error(f"Error syncing commands: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


def detect_command_type(command_data):
    """
    Detect command type (IR/RF) from Broadlink command data.

    RF commands can start with various byte patterns:
    - 0x26 0x01+ (base64: Jg but NOT JgA) - Standard RF
    - 0xb2 (base64: sg, sc, etc.) - RF 433MHz
    - 0xd7 (base64: 1w, 10, etc.) - RF 315MHz

    IR commands:
    - 0x26 0x00 (base64: JgA) - Standard IR

    More reliable detection based on byte analysis.
    """
    if isinstance(command_data, str):
        import base64

        try:
            # Decode base64 to get raw bytes
            raw_bytes = base64.b64decode(command_data)

            if len(raw_bytes) < 2:
                return "ir"  # Too short, default to IR

            # Check first byte
            first_byte = raw_bytes[0]
            second_byte = raw_bytes[1] if len(raw_bytes) > 1 else 0x00

            # RF command patterns
            # 0xb0-0xbf range = RF 433MHz (base64 starts with 's')
            if 0xB0 <= first_byte <= 0xBF:
                logger.debug(f"Detected RF 433MHz command (0x{first_byte:02x} prefix)")
                return "rf"
            # 0xd7 = RF 315MHz
            elif first_byte == 0xD7:
                logger.debug(f"Detected RF 315MHz command (0xd7 prefix)")
                return "rf"
            elif first_byte == 0x26:
                if second_byte == 0x00:
                    # IR command (0x26 0x00)
                    return "ir"
                else:
                    # RF command (0x26 followed by non-zero)
                    logger.debug(
                        f"Detected RF command (0x26 0x{second_byte:02x} prefix)"
                    )
                    return "rf"

            # Fallback: check base64 prefix patterns
            # IR: Starts with 'JgA'
            if command_data.startswith("JgA"):
                return "ir"
            # RF: Various patterns
            elif (
                command_data.startswith("Jg")
                or command_data.startswith("Jh")
                or command_data.startswith("sg")
                or command_data.startswith("sc")
                or command_data.startswith("1w")
                or command_data.startswith("10")
            ):
                return "rf"

            # Additional heuristic: RF commands are typically longer
            if len(command_data) > 200:
                return "rf"

        except Exception as e:
            logger.debug(f"Error decoding command for type detection: {e}")
            # Fallback to simple heuristic
            if command_data.startswith("JgA"):
                return "ir"
            elif (
                command_data.startswith("Jg")
                or command_data.startswith("Jh")
                or command_data.startswith("sg")
                or command_data.startswith("sc")
                or command_data.startswith("1w")
                or command_data.startswith("10")
            ):
                return "rf"

    return "ir"  # Default to IR if we can't determine


@api_bp.route("/commands/check-pending", methods=["POST"])
def check_pending_commands():
    """Manually trigger a check for pending commands and start polling if needed"""
    try:
        web_server = get_web_server()
        if not web_server:
            return jsonify({"success": False, "error": "Web server not available"}), 500

        # Trigger the file watcher's check method
        web_server._check_and_start_polling_for_pending()

        return jsonify({"success": True, "message": "Polling check triggered"})
    except Exception as e:
        logger.error(f"Error checking pending commands: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


# Direct Learning Endpoints (New Hybrid Approach)


def _learning_connection(server, device_id, entity_id):
    """Recover saved details after HA lookup fails, only for the selected remote."""
    device = server.device_manager.get_device(device_id)
    if not device or device.get("broadlink_entity") != entity_id:
        return None
    saved = device.get("connection")
    if not isinstance(saved, dict) or not saved.get("host"):
        return None
    mac = saved.get("mac")
    kind = saved.get("type")
    if not isinstance(mac, str) or type(kind) is not int or not 0 < kind <= 0xFFFF:
        return None
    try:
        raw = bytes.fromhex(mac.replace(":", ""))
    except ValueError:
        return None
    if len(raw) != 6:
        return None
    return {
        **saved,
        "mac_bytes": raw,
        "type_hex": hex(kind),
        "model": saved.get("model", "Unknown"),
    }


@api_bp.route("/commands/learn/direct/stream", methods=["POST"])
def learn_command_direct_stream():
    """Learn a command with SSE progress updates"""
    from flask import Response, stream_with_context

    data = request.json
    device_id = data.get("device_id")
    entity_id = data.get("entity_id")
    command_name = data.get("command_name")
    command_type = data.get("command_type", "ir")
    rf_frequency = data.get("rf_frequency")  # Optional fixed RF frequency in MHz
    if rf_frequency is not None:
        try:
            rf_frequency = float(rf_frequency)
        except (ValueError, TypeError):
            rf_frequency = None

    def generate():
        try:
            from broadlink_learner import BroadlinkLearner
            from broadlink_device_manager import BroadlinkDeviceManager
            from device_manager import DeviceManager

            yield f"data: {json.dumps({'status': 'starting', 'message': 'Initializing...'})}\n\n"

            if not all([device_id, entity_id, command_name]):
                yield f"data: {json.dumps({'status': 'error', 'message': 'Missing required fields'})}\n\n"
                return

            # Get HA config
            web_server = get_web_server()
            ha_url = web_server.ha_url
            ha_token = web_server.ha_token

            # Get device connection info (try cache first)
            connection_info = web_server.get_cached_connection_info(entity_id)

            if connection_info and "mac" not in connection_info:
                # Sending can cache only the fields needed for transmission.
                connection_info = None
            if not connection_info:
                yield f"data: {json.dumps({'status': 'connecting', 'message': 'Connecting to device...'})}\n\n"
                device_manager_bl = BroadlinkDeviceManager(
                    ha_url, ha_token, str(web_server.config_loader.get_config_path())
                )
                connection_info = device_manager_bl.get_device_connection_info(
                    entity_id
                )

                if connection_info:
                    # Cache for future use
                    web_server.cache_connection_info(entity_id, connection_info)
                else:
                    connection_info = _learning_connection(
                        web_server, device_id, entity_id
                    )
            else:
                yield f"data: {json.dumps({'status': 'connecting', 'message': 'Using cached connection...'})}\n\n"

            if not connection_info:
                yield f"data: {json.dumps({'status': 'error', 'message': 'Could not get connection info'})}\n\n"
                return

            # Create learner
            learner = BroadlinkLearner(
                host=connection_info["host"],
                mac=connection_info["mac_bytes"],
                device_type=connection_info["type"],
            )

            # Authenticate
            if not learner.authenticate():
                yield f"data: {json.dumps({'status': 'error', 'message': 'Failed to authenticate'})}\n\n"
                return

            # Only report ready once the device has actually accepted IR learning
            # mode; the UI tells the user to press the button at this point.
            if command_type != "rf" and not learner.start_ir_learning():
                error_data = {
                    "status": "error",
                    "message": learner.last_error,
                    "error_type": "learn_failed",
                }
                yield f"data: {json.dumps(error_data)}\n\n"
                return

            yield f"data: {json.dumps({'status': 'ready', 'message': f'Ready to learn {command_type.upper()} command'})}\n\n"

            # Learn command with progress
            if command_type == "rf":
                # Create a list to capture progress messages
                progress_messages = []

                def progress_handler(message, step):
                    progress_messages.append((message, step))

                # Start RF learning in a thread so we can yield progress
                import threading

                result_container = [None]

                if rf_frequency is not None:
                    msg = f"Using fixed frequency {rf_frequency} MHz - press your remote button now..."
                    yield f"data: {json.dumps({'status': 'learning', 'message': msg, 'step': 'capture'})}\n\n"

                    def learn_thread():
                        result_container[0] = learner.learn_rf_command_fixed_frequency(
                            frequency=rf_frequency,
                            timeout=30,
                            progress_callback=progress_handler,
                        )

                else:

                    def learn_thread():
                        result_container[0] = learner.learn_rf_command_with_progress(
                            timeout=30, progress_callback=progress_handler
                        )

                thread = threading.Thread(target=learn_thread)
                thread.start()

                # Poll for progress updates
                last_message_count = 0
                while thread.is_alive():
                    time.sleep(0.5)
                    if len(progress_messages) > last_message_count:
                        for msg, step in progress_messages[last_message_count:]:
                            yield f"data: {json.dumps({'status': 'learning', 'message': msg, 'step': step})}\n\n"
                        last_message_count = len(progress_messages)

                thread.join()
                result = result_container[0]

                if result:
                    base64_data, frequency = result
                    data = {
                        "status": "captured",
                        "message": f"RF command captured at {frequency} MHz",
                        "frequency": frequency,
                    }
                    yield f"data: {json.dumps(data)}\n\n"
                else:
                    error_message = (
                        learner.last_error or "Timeout - no RF signal detected"
                    )
                    error_data = {
                        "status": "error",
                        "message": error_message,
                        "error_type": (
                            "learn_failed" if learner.last_error else "timeout"
                        ),
                    }
                    yield f"data: {json.dumps(error_data)}\n\n"
                    return
            else:
                data = {
                    "status": "learning",
                    "message": "Waiting for IR signal...",
                    "step": "capture",
                }
                yield f"data: {json.dumps(data)}\n\n"
                result = learner.capture_ir_command(timeout=30)
                if result:
                    base64_data = result
                    frequency = None
                    yield f"data: {json.dumps({'status': 'captured', 'message': 'IR command captured'})}\n\n"
                else:
                    error_message = (
                        learner.last_error or "Timeout - no IR signal detected"
                    )
                    yield f"data: {json.dumps({'status': 'error', 'message': error_message})}\n\n"
                    return

            # Save command
            yield f"data: {json.dumps({'status': 'saving', 'message': 'Saving command...'})}\n\n"

            device_manager = DeviceManager(
                storage_path=str(web_server.broadlink_manager_path)
            )
            success = device_manager.add_learned_command(
                device_id=device_id,
                command_name=command_name,
                command_data=base64_data,
                command_type=command_type,
                frequency=frequency,
            )

            if not success:
                yield f"data: {json.dumps({'status': 'error', 'message': 'Failed to save command'})}\n\n"
                return

            # Update connection info
            device_manager.update_device_connection_info(
                device_id,
                {
                    "host": connection_info["host"],
                    "mac": connection_info["mac"],
                    "type": connection_info["type"],
                    "type_hex": connection_info["type_hex"],
                    "model": connection_info["model"],
                },
            )

            data = {
                "status": "complete",
                "message": "Command learned successfully!",
                "command_name": command_name,
            }
            yield f"data: {json.dumps(data)}\n\n"

        except Exception as e:
            logger.error(f"Error in SSE learning: {e}", exc_info=True)
            yield f"data: {json.dumps({'status': 'error', 'message': str(e)})}\n\n"

    return Response(stream_with_context(generate()), mimetype="text/event-stream")


@api_bp.route("/commands/learn/direct", methods=["POST"])
def learn_command_direct():
    """
    Learn a command directly from Broadlink device

    Request body:
    {
        "device_id": "living_room_tv",
        "entity_id": "remote.living_room_rm4_pro",
        "command_name": "power",
        "command_type": "ir"  // or "rf"
    }

    Returns:
    {
        "success": true,
        "command_name": "power",
        "command_type": "ir",
        "data": "scBIAdieBgALFgsXFwsXDAoXFwsXCwoXGAoL...",
        "data_length": 444,
        "frequency": 433.92  // RF only
    }
    """
    try:
        from broadlink_learner import BroadlinkLearner
        from broadlink_device_manager import BroadlinkDeviceManager
        from device_manager import DeviceManager

        data = request.get_json()
        device_id = data.get("device_id")
        entity_id = data.get("entity_id")
        command_name = data.get("command_name")
        command_type = data.get("command_type", "ir")

        if not all([device_id, entity_id, command_name]):
            return (
                jsonify(
                    {
                        "success": False,
                        "error": "Missing required fields: device_id, entity_id, command_name",
                    }
                ),
                400,
            )

        if command_type not in ["ir", "rf"]:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": 'Invalid command_type. Must be "ir" or "rf"',
                    }
                ),
                400,
            )

        # Get HA config
        web_server = get_web_server()
        ha_url = web_server.ha_url
        ha_token = web_server.ha_token

        # Get device connection info (try cache first)
        connection_info = web_server.get_cached_connection_info(entity_id)

        if connection_info and "mac" not in connection_info:
            # Sending can cache only the fields needed for transmission.
            connection_info = None
        if not connection_info:
            device_manager_bl = BroadlinkDeviceManager(
                ha_url, ha_token, str(web_server.config_loader.get_config_path())
            )
            connection_info = device_manager_bl.get_device_connection_info(entity_id)

            if connection_info:
                # Cache for future use
                web_server.cache_connection_info(entity_id, connection_info)
            else:
                connection_info = _learning_connection(web_server, device_id, entity_id)

        if not connection_info:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": f"Could not get connection info for {entity_id}",
                    }
                ),
                404,
            )

        # Create learner
        learner = BroadlinkLearner(
            host=connection_info["host"],
            mac=connection_info["mac_bytes"],
            device_type=connection_info["type"],
        )

        # Authenticate
        if not learner.authenticate():
            return (
                jsonify(
                    {"success": False, "error": "Failed to authenticate with device"}
                ),
                500,
            )

        # Learn command
        logger.info(
            f"Learning {command_type} command '{command_name}' for device {device_id}"
        )

        if command_type == "ir":
            result = learner.learn_ir_command(timeout=30)
            if result:
                base64_data = result
                frequency = None
            else:
                if learner.last_error:
                    return (
                        jsonify({"success": False, "error": learner.last_error}),
                        500,
                    )
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": "Timeout - no IR signal detected within 30 seconds",
                        }
                    ),
                    408,
                )
        else:  # RF
            result = learner.learn_rf_command(timeout=30)
            if result:
                base64_data, frequency = result
            else:
                if learner.last_error:
                    return (
                        jsonify({"success": False, "error": learner.last_error}),
                        500,
                    )
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": "Timeout - no RF signal detected within 30 seconds",
                        }
                    ),
                    408,
                )

        # Save to devices.json
        device_manager = DeviceManager(
            storage_path=str(web_server.broadlink_manager_path)
        )
        success = device_manager.add_learned_command(
            device_id=device_id,
            command_name=command_name,
            command_data=base64_data,
            command_type=command_type,
            frequency=frequency,
        )

        if not success:
            return (
                jsonify(
                    {"success": False, "error": "Failed to save command to storage"}
                ),
                500,
            )

        # Also update connection info in device
        device_manager.update_device_connection_info(
            device_id,
            {
                "host": connection_info["host"],
                "mac": connection_info["mac"],
                "type": connection_info["type"],
                "type_hex": connection_info["type_hex"],
                "model": connection_info["model"],
            },
        )

        response = {
            "success": True,
            "command_name": command_name,
            "command_type": command_type,
            "data": base64_data,
            "data_length": len(base64_data),
        }

        if frequency:
            response["frequency"] = frequency

        logger.info(
            f"Successfully learned command '{command_name}' ({len(base64_data)} chars)"
        )
        return jsonify(response)

    except Exception as e:
        logger.error(f"Error learning command: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/test/direct", methods=["POST"])
def test_command_direct():
    """
    Test a command by sending it directly to the device

    Request body:
    {
        "device_id": "living_room_tv",
        "entity_id": "remote.living_room_rm4_pro",
        "command_name": "power"
    }

    Returns:
    {
        "success": true,
        "message": "Command sent successfully"
    }
    """
    try:
        from broadlink_learner import BroadlinkLearner
        from broadlink_device_manager import BroadlinkDeviceManager
        from device_manager import DeviceManager

        data = request.get_json()
        device_id = data.get("device_id")
        entity_id = data.get("entity_id")
        command_name = data.get("command_name")

        if not all([device_id, entity_id, command_name]):
            return jsonify({"success": False, "error": "Missing required fields"}), 400

        # Get web server for storage path
        web_server = get_web_server()

        # Get command data and device info
        device_manager = DeviceManager(
            storage_path=str(web_server.broadlink_manager_path)
        )
        command_data = device_manager.get_command_data(device_id, command_name)

        if not command_data:
            return (
                jsonify(
                    {"success": False, "error": f"Command {command_name} not found"}
                ),
                404,
            )

        # Try cache first, then stored connection, then discovery
        connection_info = web_server.get_cached_connection_info(entity_id)

        if not connection_info:
            # Check if device has stored connection info
            device_info = device_manager.get_device(device_id)
            stored_connection = device_info.get("connection") if device_info else None

            if stored_connection and stored_connection.get("host"):
                # Use stored connection info
                logger.info(f"Using stored connection info for device {device_id}")
                connection_info = {
                    "host": stored_connection["host"],
                    "mac_bytes": bytes.fromhex(
                        stored_connection["mac"].replace(":", "")
                    ),
                    "type": stored_connection.get("type", 0x2712),  # Default RM type
                }
            else:
                # Fall back to discovery
                logger.info(f"No stored connection, discovering device for {entity_id}")
                device_manager_bl = BroadlinkDeviceManager(
                    web_server.ha_url,
                    web_server.ha_token,
                    str(web_server.config_loader.get_config_path()),
                )
                connection_info = device_manager_bl.get_device_connection_info(
                    entity_id
                )

            if connection_info:
                # Cache for future use
                web_server.cache_connection_info(entity_id, connection_info)

        if not connection_info:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": f"Could not get connection info for {entity_id}",
                    }
                ),
                404,
            )

        # Create learner and test
        learner = BroadlinkLearner(
            host=connection_info["host"],
            mac=connection_info["mac_bytes"],
            device_type=connection_info["type"],
        )

        if not learner.authenticate():
            return (
                jsonify(
                    {"success": False, "error": "Failed to authenticate with device"}
                ),
                500,
            )

        if learner.test_command(command_data):
            # Update test status
            device_manager.update_command_test_status(device_id, command_name, "direct")

            return jsonify(
                {
                    "success": True,
                    "message": "Command sent successfully via direct connection",
                }
            )
        else:
            return jsonify({"success": False, "error": "Failed to send command"}), 500

    except Exception as e:
        logger.error(f"Error testing command: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/paste", methods=["POST"])
def paste_command():
    """
    Save a command by pasting its code directly (for importing existing RF/IR codes)
    """
    try:
        data = request.json
        logger.info(f"📋 Paste command request: {data.keys()}")

        device_id = data.get("device_id")
        command_name = data.get("command_name")
        command_data = data.get("command_data")  # Base64 encoded IR/RF code
        command_type = data.get("command_type", "ir")  # ir or rf

        logger.info(
            f"📋 Paste command: device_id={device_id}, command_name={command_name}, command_type={command_type}"
        )
        logger.info(
            f"📋 Command data length: {len(command_data) if command_data else 0}"
        )

        if not all([device_id, command_name, command_data]):
            missing = []
            if not device_id:
                missing.append("device_id")
            if not command_name:
                missing.append("command_name")
            if not command_data:
                missing.append("command_data")

            error_msg = f'Missing required fields: {", ".join(missing)}'
            logger.error(error_msg)
            return jsonify({"success": False, "error": error_msg}), 400

        device_manager = current_app.config.get("device_manager")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        # Get device
        device = device_manager.get_device(device_id)
        if not device:
            return jsonify({"error": f"Device '{device_id}' not found"}), 404

        # Clean and validate command data format (should be base64)
        # Strip whitespace, newlines, and common prefixes
        import base64
        import re

        # Remove whitespace and newlines
        cleaned_data = re.sub(r"\s+", "", command_data)

        # Remove common prefixes if present
        if cleaned_data.startswith("b64:"):
            cleaned_data = cleaned_data[4:]
        elif cleaned_data.startswith("base64:"):
            cleaned_data = cleaned_data[7:]

        # Fix base64 padding if needed
        # Base64 strings must be a multiple of 4 characters
        padding_needed = len(cleaned_data) % 4
        if padding_needed:
            cleaned_data += "=" * (4 - padding_needed)
            logger.info(f"📋 Added {4 - padding_needed} padding character(s)")

        logger.info(
            f"📋 Cleaned data length: {len(cleaned_data)}, first 50 chars: {cleaned_data[:50]}"
        )

        try:
            # Try to decode to validate it's valid base64
            decoded = base64.b64decode(cleaned_data)
            logger.info(
                f"✅ Successfully decoded base64, decoded length: {len(decoded)} bytes"
            )
        except Exception as e:
            logger.error(f"❌ Invalid base64 data: {e}")
            logger.error(f"❌ Data preview: {cleaned_data[:100]}")
            return (
                jsonify(
                    {
                        "success": False,
                        "error": f"Invalid command data format. Must be base64 encoded. Error: {str(e)}",
                    }
                ),
                400,
            )

        # Use the cleaned data
        command_data = cleaned_data

        # Add command to device
        commands = device.get("commands", {})
        commands[command_name] = {
            "data": command_data,
            "type": command_type,
            "command_type": command_type,
            "name": command_name,
            "storage_device": device.get("device", device_id),
        }
        device["commands"] = commands

        # Save to device manager
        if not device_manager.update_device(device_id, device):
            return jsonify({"success": False, "error": "Failed to save command"}), 500

        logger.info(
            f"✅ Pasted command '{command_name}' ({command_type}) to device '{device_id}'"
        )

        return jsonify(
            {
                "success": True,
                "message": f"Command '{command_name}' saved successfully",
                "command": {"name": command_name, "type": command_type},
            }
        )

    except Exception as e:
        logger.error(f"Error pasting command: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/test/ha", methods=["POST"])
def test_command_ha():
    """
    Test a command via HA remote.send_command service

    Request body:
    {
        "device_id": "living_room_tv",
        "entity_id": "remote.living_room_rm4_pro",
        "command_name": "power"
    }

    Returns:
    {
        "success": true,
        "message": "Command sent successfully"
    }
    """
    try:
        from device_manager import DeviceManager
        import requests

        data = request.get_json()
        device_id = data.get("device_id")
        entity_id = data.get("entity_id")
        command_name = data.get("command_name")

        if not all([device_id, entity_id, command_name]):
            return jsonify({"success": False, "error": "Missing required fields"}), 400

        # Get web server for storage path
        web_server = get_web_server()

        # Get command data
        device_manager = DeviceManager(
            storage_path=str(web_server.broadlink_manager_path)
        )
        command_data = device_manager.get_command_data(device_id, command_name)

        if not command_data:
            return (
                jsonify(
                    {"success": False, "error": f"Command {command_name} not found"}
                ),
                404,
            )

        # Send via HA
        web_server = get_web_server()
        ha_url = web_server.ha_url
        ha_token = web_server.ha_token

        headers = {
            "Authorization": f"Bearer {ha_token}",
            "Content-Type": "application/json",
        }

        payload = {
            "entity_id": entity_id,
            "command": command_data,  # Raw base64, no prefix
        }

        response = requests.post(
            f"{ha_url}/api/services/remote/send_command",
            headers=headers,
            json=payload,
            timeout=10,
        )

        if response.status_code == 200:
            # Update test status
            device_manager.update_command_test_status(device_id, command_name, "ha")

            return jsonify(
                {
                    "success": True,
                    "message": "Command sent successfully via Home Assistant",
                }
            )
        else:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": f"HA API returned status {response.status_code}",
                    }
                ),
                response.status_code,
            )

    except Exception as e:
        logger.error(f"Error testing command via HA: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/export/<device_id>", methods=["GET"])
def export_device_commands(device_id):
    """Export a device's commands as a JSON file for backup/transfer"""
    try:
        device_manager = current_app.config.get("device_manager")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        device = device_manager.get_device(device_id)
        if not device:
            return jsonify({"error": f"Device '{device_id}' not found"}), 404

        commands = device.get("commands", {})
        if not commands:
            return jsonify({"error": "No commands to export"}), 400

        export_data = {
            "export_format": "broadlink_manager_v2",
            "export_version": 1,
            "exported_at": datetime.now().isoformat(),
            "device": {
                "id": device_id,
                "name": device.get("name", ""),
                "entity_type": device.get("entity_type", ""),
                "device_type": device.get("device_type", "broadlink"),
                "broadlink_entity": device.get("broadlink_entity", ""),
                "area": device.get("area", ""),
                "icon": device.get("icon", ""),
            },
            "commands": {},
        }

        for cmd_name, cmd_data in commands.items():
            if isinstance(cmd_data, dict):
                export_data["commands"][cmd_name] = {
                    "data": cmd_data.get("data", ""),
                    "type": cmd_data.get("type", cmd_data.get("command_type", "ir")),
                }
                if cmd_data.get("frequency"):
                    export_data["commands"][cmd_name]["frequency"] = cmd_data[
                        "frequency"
                    ]
            else:
                export_data["commands"][cmd_name] = {
                    "data": cmd_data,
                    "type": "ir",
                }

        json_str = json.dumps(export_data, indent=2)
        filename = f"{device_id}_commands.json"

        return Response(
            json_str,
            mimetype="application/json",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    except Exception as e:
        logger.error(f"Error exporting commands: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/export-all", methods=["GET"])
def export_all_commands():
    """Export all devices and their commands as a single JSON file"""
    try:
        device_manager = current_app.config.get("device_manager")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        all_devices = device_manager.get_all_devices()

        export_data = {
            "export_format": "broadlink_manager_v2",
            "export_version": 1,
            "exported_at": datetime.now().isoformat(),
            "devices": [],
        }

        for device_id, device in all_devices.items():
            commands = device.get("commands", {})
            if not commands:
                continue

            device_export = {
                "id": device_id,
                "name": device.get("name", ""),
                "entity_type": device.get("entity_type", ""),
                "device_type": device.get("device_type", "broadlink"),
                "broadlink_entity": device.get("broadlink_entity", ""),
                "area": device.get("area", ""),
                "icon": device.get("icon", ""),
                "commands": {},
            }

            for cmd_name, cmd_data in commands.items():
                if isinstance(cmd_data, dict):
                    device_export["commands"][cmd_name] = {
                        "data": cmd_data.get("data", ""),
                        "type": cmd_data.get(
                            "type", cmd_data.get("command_type", "ir")
                        ),
                    }
                    if cmd_data.get("frequency"):
                        device_export["commands"][cmd_name]["frequency"] = cmd_data[
                            "frequency"
                        ]
                else:
                    device_export["commands"][cmd_name] = {
                        "data": cmd_data,
                        "type": "ir",
                    }

            export_data["devices"].append(device_export)

        json_str = json.dumps(export_data, indent=2)

        return Response(
            json_str,
            mimetype="application/json",
            headers={
                "Content-Disposition": "attachment; filename=broadlink_manager_export.json"
            },
        )

    except Exception as e:
        logger.error(f"Error exporting all commands: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@api_bp.route("/commands/import-json", methods=["POST"])
def import_json_commands():
    """Import commands from a JSON file (single device or multi-device export)"""
    try:
        data = request.json
        if not data:
            return jsonify({"success": False, "error": "No data provided"}), 400

        device_manager = current_app.config.get("device_manager")
        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        # Determine if this is a single-device or multi-device export
        is_multi = "devices" in data
        is_single = "device" in data and "commands" in data

        if not is_multi and not is_single:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": "Invalid export format. Expected 'device' + 'commands' or 'devices' array.",
                    }
                ),
                400,
            )

        results = {"imported": 0, "skipped": 0, "errors": [], "devices": []}

        if is_single:
            devices_to_import = [data]
        else:
            devices_to_import = data["devices"]

        for entry in devices_to_import:
            dev_info = entry.get("device", entry)
            commands = entry.get("commands", {})
            device_id = dev_info.get("id", "")

            if not device_id:
                results["errors"].append("Missing device ID in export entry")
                results["skipped"] += 1
                continue

            if not commands:
                results["errors"].append(
                    f"Device '{device_id}' has no commands to import"
                )
                results["skipped"] += 1
                continue

            existing = device_manager.get_device(device_id)

            if existing:
                # Merge commands into existing device
                existing_commands = existing.get("commands", {})
                for cmd_name, cmd_data in commands.items():
                    existing_commands[cmd_name] = {
                        "data": cmd_data.get("data", ""),
                        "type": cmd_data.get("type", "ir"),
                        "command_type": cmd_data.get("type", "ir"),
                        "name": cmd_name,
                    }
                    if cmd_data.get("frequency"):
                        existing_commands[cmd_name]["frequency"] = cmd_data["frequency"]

                existing["commands"] = existing_commands
                device_manager.update_device(device_id, existing)
                results["imported"] += len(commands)
                results["devices"].append(
                    {
                        "id": device_id,
                        "name": existing.get("name", device_id),
                        "commands_imported": len(commands),
                        "action": "merged",
                    }
                )
                logger.info(
                    f"Imported {len(commands)} commands into existing device '{device_id}'"
                )
            else:
                # Create new device with imported commands
                new_commands = {}
                for cmd_name, cmd_data in commands.items():
                    new_commands[cmd_name] = {
                        "data": cmd_data.get("data", ""),
                        "type": cmd_data.get("type", "ir"),
                        "command_type": cmd_data.get("type", "ir"),
                        "name": cmd_name,
                    }
                    if cmd_data.get("frequency"):
                        new_commands[cmd_name]["frequency"] = cmd_data["frequency"]

                device_data = {
                    "name": dev_info.get("name", device_id),
                    "entity_type": dev_info.get("entity_type", "switch"),
                    "device_type": dev_info.get("device_type", "broadlink"),
                    "broadlink_entity": dev_info.get("broadlink_entity", ""),
                    "area": dev_info.get("area", ""),
                    "icon": dev_info.get("icon", ""),
                    "commands": new_commands,
                }

                success = device_manager.create_device(device_id, device_data)
                if success:
                    results["imported"] += len(commands)
                    results["devices"].append(
                        {
                            "id": device_id,
                            "name": device_data["name"],
                            "commands_imported": len(commands),
                            "action": "created",
                        }
                    )
                    logger.info(
                        f"Created new device '{device_id}' with {len(commands)} imported commands"
                    )
                else:
                    results["errors"].append(f"Failed to create device '{device_id}'")
                    results["skipped"] += 1

        results["success"] = True
        return jsonify(results)

    except Exception as e:
        logger.error(f"Error importing commands: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500
