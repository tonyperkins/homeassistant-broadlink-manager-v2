"""
Device API endpoints
"""

import logging
import re
import json
import io
import zipfile
from flask import jsonify, request, current_app, send_file
from . import api_bp

logger = logging.getLogger(__name__)


def get_storage_manager():
    """Get storage manager from Flask app context"""
    return current_app.config.get("storage_manager")


def get_device_manager():
    """Get device manager from Flask app context"""
    return current_app.config.get("device_manager")


def normalize_device_name(name):
    """
    Convert display name to storage-safe name
    Examples:
        "Living Room TV" -> "living_room_tv"
        "Tony's Office" -> "tonys_office"
        "Master Bedroom!" -> "master_bedroom"
    """
    # Remove or replace special characters (keep only alphanumeric and spaces)
    name = re.sub(r"[^\w\s]", "", name)
    # Collapse multiple spaces into single space
    name = re.sub(r"\s+", " ", name)
    # Replace spaces with underscores and convert to lowercase
    return name.strip().replace(" ", "_").lower()


@api_bp.route("/devices", methods=["GET"])
def get_devices():
    """Get all managed devices"""
    try:
        storage = get_storage_manager()
        if not storage:
            return jsonify({"error": "Storage manager not available"}), 500

        # Get all entities from storage (reload from disk to get latest data)
        entities = storage.get_all_entities(reload=True)

        # Convert entities to device format for frontend
        devices = []
        for entity_id, entity_data in entities.items():
            try:
                # Extract device name safely
                device_name = entity_data.get("device")
                if not device_name:
                    # Fallback: extract from entity_id
                    device_name = (
                        entity_id.split(".")[1] if "." in entity_id else entity_id
                    )

                device = {
                    "id": entity_id,
                    "name": entity_data.get("name")
                    or entity_data.get("friendly_name", entity_id),
                    "entity_type": entity_data.get("entity_type", "switch"),
                    "area": entity_data.get("area", ""),
                    "icon": entity_data.get("icon", ""),
                    "broadlink_entity": entity_data.get("broadlink_entity", ""),
                    "device": device_name,  # Add device field for command learning
                    "commands": entity_data.get("commands", {}),
                    "enabled": entity_data.get("enabled", True),
                }
                devices.append(device)
            except Exception as e:
                logger.error(f"Error processing entity {entity_id}: {e}")
                continue

        return jsonify({"devices": devices})

    except Exception as e:
        logger.error(f"Error getting devices: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/<device_id>", methods=["GET"])
def get_device(device_id):
    """Get a specific device"""
    try:
        storage = get_storage_manager()
        if not storage:
            return jsonify({"error": "Storage manager not available"}), 500

        entity_data = storage.get_entity(device_id)
        if not entity_data:
            return jsonify({"error": "Device not found"}), 404

        device = {
            "id": device_id,
            "name": entity_data.get("name")
            or entity_data.get("friendly_name", device_id),
            "entity_type": entity_data.get("entity_type", "switch"),
            "area": entity_data.get("area", ""),
            "icon": entity_data.get("icon", ""),
            "broadlink_entity": entity_data.get("broadlink_entity", ""),
            "commands": entity_data.get("commands", {}),
            "enabled": entity_data.get("enabled", True),
            "stateless": entity_data.get("stateless", False),
        }

        return jsonify({"device": device})

    except Exception as e:
        logger.error(f"Error getting device {device_id}: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices", methods=["POST"])
def create_device():
    """Create a new managed device"""
    try:
        data = request.json
        storage = get_storage_manager()
        if not storage:
            return jsonify({"error": "Storage manager not available"}), 500

        # Generate entity_id from name
        name = data.get("name", "")
        entity_type = data.get("entity_type", "switch")

        # If device field is provided (e.g., from adoption), use it as-is
        # Otherwise, normalize the name for the device field
        device_name = data.get("device")
        if not device_name:
            device_name = normalize_device_name(name)

        # Use device_name as entity_id (without entity type prefix)
        # The entity generator will use this as the key in the YAML
        entity_id = device_name

        # Check if already exists
        if storage.get_entity(entity_id):
            return jsonify({"error": "Device with this name already exists"}), 400

        # Create entity data
        entity_data = {
            "entity_type": entity_type,
            "device": device_name,  # Broadlink storage device name (must match .storage file)
            "broadlink_entity": data.get("broadlink_entity", ""),
            "area": data.get("area", ""),
            "friendly_name": name,  # Display name
            "name": name,  # Display name
            "icon": data.get("icon", ""),
            "commands": data.get("commands", {}),  # Include commands if provided
            "enabled": True,
            "stateless": data.get(
                "stateless", False
            ),  # Stateless mode (no state tracking)
        }

        # Save to storage
        storage.save_entity(entity_id, entity_data)

        return (
            jsonify({"success": True, "device": {"id": entity_id, **entity_data}}),
            201,
        )

    except Exception as e:
        logger.error(f"Error creating device: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/<device_id>", methods=["PUT"])
def update_device(device_id):
    """Update an existing device"""
    try:
        data = request.json
        storage = get_storage_manager()
        if not storage:
            return jsonify({"error": "Storage manager not available"}), 500

        # Get existing entity
        entity_data = storage.get_entity(device_id)
        if not entity_data:
            return jsonify({"error": "Device not found"}), 404

        # Check if we need to rename the entity_id (only if no commands learned)
        new_entity_id = device_id
        if "name" in data:
            # Check if commands exist in metadata (this includes optimistically added commands)
            # This is more reliable than checking storage files which update slowly in standalone mode
            current_commands = entity_data.get("commands", {})
            has_commands = current_commands and len(current_commands) > 0

            if has_commands:
                logger.info(
                    f"Device '{device_id}' has {len(current_commands)} commands in metadata - rename blocked"
                )

            if not has_commands:
                # No commands in metadata yet - safe to rename entity_id
                new_device_name = normalize_device_name(data["name"])
                # Use device_name as entity_id (without entity type prefix)
                new_entity_id = new_device_name

                # If entity_id is changing, we need to delete old and create new
                if new_entity_id != device_id:
                    logger.info(
                        f"Renaming entity from '{device_id}' to '{new_entity_id}' (no commands learned yet)"
                    )
                    # Delete old entity
                    storage.delete_entity(device_id)
                    # Update device field
                    entity_data["device"] = new_device_name

        # Update fields
        if "name" in data:
            entity_data["name"] = data["name"]
            entity_data["friendly_name"] = data["name"]
        if "entity_type" in data:
            entity_data["entity_type"] = data["entity_type"]
        if "area" in data:
            entity_data["area"] = data["area"]
        if "icon" in data:
            entity_data["icon"] = data["icon"]
        if "broadlink_entity" in data:
            old_entity = entity_data.get("broadlink_entity", "")
            new_entity = data["broadlink_entity"]
            entity_data["broadlink_entity"] = new_entity
            # If blaster changed, clear stale connection info so it refreshes for the new blaster
            if old_entity and new_entity and old_entity != new_entity:
                entity_data.pop("connection", None)
                logger.info(
                    f"Blaster changed for '{device_id}': {old_entity} -> {new_entity}, cleared stale connection info"
                )
        if "enabled" in data:
            entity_data["enabled"] = data["enabled"]
        if "commands" in data:
            entity_data["commands"] = data["commands"]
        if "stateless" in data:
            entity_data["stateless"] = data["stateless"]

        # Update SmartIR-specific fields
        device_type = entity_data.get("device_type", "broadlink")
        if device_type == "smartir":
            # Support both direct fields and smartir_config object
            smartir_config = data.get("smartir_config", {})

            if "manufacturer" in data or "manufacturer" in smartir_config:
                entity_data["manufacturer"] = data.get(
                    "manufacturer"
                ) or smartir_config.get("manufacturer", "")
            if "model" in data or "model" in smartir_config:
                entity_data["model"] = data.get("model") or smartir_config.get(
                    "model", ""
                )
            if "device_code" in data or "code_id" in smartir_config:
                entity_data["device_code"] = data.get(
                    "device_code"
                ) or smartir_config.get("code_id", "")
            if "controller_device" in data or "controller_device" in smartir_config:
                old_controller = entity_data.get("controller_device", "")
                new_controller = data.get("controller_device") or smartir_config.get(
                    "controller_device", ""
                )
                entity_data["controller_device"] = new_controller
                if (
                    old_controller
                    and new_controller
                    and old_controller != new_controller
                ):
                    entity_data.pop("connection", None)
                    logger.info(
                        f"Controller changed for SmartIR device '{device_id}': "
                        f"{old_controller} -> {new_controller}, "
                        "cleared stale connection info"
                    )

            # Optional climate-specific fields
            if "temperature_sensor" in data:
                entity_data["temperature_sensor"] = data["temperature_sensor"]
            if "humidity_sensor" in data:
                entity_data["humidity_sensor"] = data["humidity_sensor"]
            if "power_sensor" in data:
                entity_data["power_sensor"] = data["power_sensor"]

        # Save entity (with new ID if renamed, or same ID if not)
        storage.save_entity(new_entity_id, entity_data)

        return jsonify(
            {"success": True, "device": {"id": new_entity_id, **entity_data}}
        )

    except Exception as e:
        logger.error(f"Error updating device {device_id}: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/<device_id>", methods=["DELETE"])
def delete_device(device_id):
    """Delete a device"""
    try:
        storage = get_storage_manager()
        if not storage:
            return jsonify({"error": "Storage manager not available"}), 500

        # Check if exists
        if not storage.get_entity(device_id):
            return jsonify({"error": "Device not found"}), 404

        # Delete the device
        storage.delete_entity(device_id)

        return jsonify({"success": True, "message": f"Device {device_id} deleted"})

    except Exception as e:
        logger.error(f"Error deleting device {device_id}: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/find-broadlink-owner", methods=["POST"])
def find_broadlink_owner():
    """Find which Broadlink device owns a specific device's commands"""
    try:
        import asyncio

        data = request.json
        device_name = data.get("device_name")

        if not device_name:
            return jsonify({"error": "device_name is required"}), 400

        web_server = current_app.config.get("web_server")
        if not web_server:
            return jsonify({"error": "Web server not available"}), 500

        # Use the existing method to find the Broadlink entity
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        broadlink_entity = loop.run_until_complete(
            web_server._find_broadlink_entity_for_device(device_name)
        )
        loop.close()

        return jsonify(
            {"broadlink_entity": broadlink_entity, "device_name": device_name}
        )

    except Exception as e:
        logger.error(f"Error finding Broadlink owner: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/discover/debug", methods=["GET"])
def debug_discovery():
    """Debug endpoint to check paths and discovery logic"""
    try:
        import asyncio
        import time

        web_server = current_app.config.get("web_server")
        device_manager = get_device_manager()

        debug_info = {
            "storage_path": str(web_server.storage_path) if web_server else "N/A",
            "storage_path_exists": (
                web_server.storage_path.exists() if web_server else False
            ),
        }

        # Get broadlink commands
        if web_server:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            broadlink_commands = loop.run_until_complete(
                web_server._get_all_broadlink_commands()
            )
            loop.close()
            debug_info["broadlink_devices"] = list(broadlink_commands.keys())
            debug_info["broadlink_device_count"] = len(broadlink_commands)

            # Check deletion cache
            deletion_cache = {}
            current_time = time.time()
            for device_name, commands in web_server.recently_deleted_commands.items():
                deletion_cache[device_name] = {}
                for cmd_name, deletion_time in commands.items():
                    age = current_time - deletion_time
                    deletion_cache[device_name][cmd_name] = {
                        "age_seconds": round(age, 1),
                        "expires_in": round(web_server.DELETION_CACHE_TTL - age, 1),
                    }
            debug_info["deletion_cache"] = deletion_cache

        # Get tracked devices
        tracked = set()
        if device_manager:
            devices = device_manager.get_all_devices()
            for device_id, device_data in devices.items():
                if device_data.get("device_type") == "broadlink":
                    tracked.add(device_id)
        debug_info["tracked_devices"] = list(tracked)
        debug_info["tracked_device_count"] = len(tracked)

        return jsonify(debug_info)
    except Exception as e:
        logger.error(f"Debug error: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/discover", methods=["GET"])
def discover_untracked_devices():
    """Discover devices that exist in Broadlink storage but are not tracked"""
    try:
        import asyncio

        web_server = current_app.config.get("web_server")
        device_manager = get_device_manager()

        if not device_manager or not web_server:
            return jsonify({"error": "Device manager or web server not available"}), 500

        # Get all commands from Broadlink storage
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        broadlink_commands = loop.run_until_complete(
            web_server._get_all_broadlink_commands()
        )
        loop.close()

        # Get all tracked devices from device manager
        tracked_device_names = set()
        devices = device_manager.get_all_devices()
        for device_id, device_data in devices.items():
            # For Broadlink devices, the device_id IS the storage name
            if device_data.get("device_type") == "broadlink":
                tracked_device_names.add(device_id)

        # Cleanup expired deletion cache entries
        web_server._cleanup_deletion_cache()

        # Find untracked devices (filter out devices where ALL commands are recently deleted)
        untracked_devices = []
        for device_name, commands in broadlink_commands.items():
            if device_name not in tracked_device_names:
                # Filter out recently deleted commands
                remaining_commands = [
                    cmd
                    for cmd in commands.keys()
                    if not web_server._is_recently_deleted(device_name, cmd)
                ]

                # Debug logging
                if len(remaining_commands) != len(commands):
                    logger.info(
                        f"Device '{device_name}': {len(commands)} total commands, "
                        f"{len(remaining_commands)} after filtering deleted commands"
                    )

                # Only include device if it has commands that aren't recently deleted
                if remaining_commands:
                    untracked_devices.append(
                        {
                            "device_name": device_name,
                            "command_count": len(remaining_commands),
                            "commands": remaining_commands,
                        }
                    )
                else:
                    logger.info(
                        f"Device '{device_name}' excluded: all {len(commands)} commands recently deleted"
                    )

        return jsonify(
            {"untracked_devices": untracked_devices, "count": len(untracked_devices)}
        )

    except Exception as e:
        logger.error(f"Error discovering untracked devices: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/untracked/<broadlink_name:device_name>", methods=["DELETE"])
def delete_untracked_device(device_name):
    """Delete all commands for an untracked device from Broadlink storage"""
    try:
        import asyncio

        web_server = current_app.config.get("web_server")

        if not web_server:
            return jsonify({"error": "Web server not available"}), 500

        # Get the device's commands from Broadlink storage
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        broadlink_commands = loop.run_until_complete(
            web_server._get_all_broadlink_commands()
        )

        # Check if device exists
        if device_name not in broadlink_commands:
            loop.close()
            return jsonify({"error": f"Device {device_name} not found"}), 404

        commands = broadlink_commands[device_name]

        # Find which Broadlink entity owns these commands
        broadlink_entity = loop.run_until_complete(
            web_server._find_broadlink_entity_for_device(device_name)
        )

        if not broadlink_entity:
            loop.close()
            return (
                jsonify(
                    {
                        "error": f"Could not determine Broadlink entity for device {device_name}"
                    }
                ),
                400,
            )

        # Delete all commands
        deleted_count = 0
        failed_commands = []

        for command_name in commands.keys():
            delete_data = {
                "entity_id": broadlink_entity,
                "device": device_name,
                "command": command_name,
            }

            result = loop.run_until_complete(web_server._delete_command(delete_data))

            if result.get("success"):
                deleted_count += 1
                # Add to deletion cache to prevent re-discovery during storage lag
                web_server._add_to_deletion_cache(device_name, command_name)
                logger.info(f"Added {device_name}/{command_name} to deletion cache")
            else:
                failed_commands.append(command_name)

        loop.close()

        if failed_commands:
            return (
                jsonify(
                    {
                        "success": False,
                        "deleted_count": deleted_count,
                        "failed_commands": failed_commands,
                        "error": f"Failed to delete {len(failed_commands)} command(s)",
                    }
                ),
                207,
            )  # Multi-Status

        return jsonify(
            {
                "success": True,
                "deleted_count": deleted_count,
                "message": f"Successfully deleted {deleted_count} command(s) from device {device_name}",
            }
        )

    except Exception as e:
        logger.error(f"Error deleting untracked device: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/managed", methods=["POST"])
def create_managed_device():
    """Create a new managed device (supports both Broadlink and SmartIR types)"""
    try:
        data = request.json
        logger.info(f"Received device creation request: {data}")
        device_manager = get_device_manager()

        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        # Extract device data - support both 'name' and 'device_name' for compatibility
        name = data.get("device_name") or data.get("name", "")
        storage_name = data.get("device")  # Storage name for adopted devices
        entity_type = data.get("entity_type", "switch")
        device_type = data.get("device_type", "broadlink")
        area = data.get("area_name") or data.get("area", "")
        area_id = data.get("area_id", "")
        icon = data.get("icon", "")

        if not name:
            return jsonify({"error": "Device name is required"}), 400

        # Block unsupported Broadlink + Climate combination
        if device_type == "broadlink" and entity_type == "climate":
            return (
                jsonify(
                    {
                        "error": (
                            "Climate entities are not supported for Broadlink devices. "
                            "Home Assistant removed the template climate platform. "
                            "Please create a SmartIR device instead."
                        )
                    }
                ),
                400,
            )

        # Use storage name as device ID if provided (adopted device)
        # Otherwise generate new ID from area + device name
        if storage_name:
            device_id = storage_name
        else:
            # Generate device_id (includes area to allow same device name in different areas)
            area_id_for_gen = area_id or (
                area.lower().replace(" ", "_") if area else ""
            )
            device_id = device_manager.generate_device_id(area_id_for_gen, name)

        # Check if device already exists
        existing_device = device_manager.get_device(device_id)
        if existing_device:
            # Provide helpful error message
            area_name = area if area else "No Area"
            return (
                jsonify(
                    {
                        "error": (
                            f'A device named "{name}" already exists in {area_name}. '
                            "Please use a different name or choose a different area."
                        ),
                        "existing_device_id": device_id,
                        "suggestion": 'Try adding a room identifier to the name (e.g., "Stereo - Living Room")',
                    }
                ),
                409,
            )  # 409 Conflict is more appropriate than 400

        # Build device data based on type
        device_data = {
            "name": name,
            "entity_type": entity_type,
            "device_type": device_type,
            "area": area,
            "icon": icon,
        }

        if device_type == "smartir":
            # SmartIR device - validate and add SmartIR-specific fields
            # Support both direct fields and smartir_config object
            smartir_config = data.get("smartir_config", {})
            device_data.update(
                {
                    "manufacturer": data.get("manufacturer")
                    or smartir_config.get("manufacturer", ""),
                    "model": data.get("model") or smartir_config.get("model", ""),
                    "device_code": data.get("device_code")
                    or smartir_config.get("code_id", ""),
                    "controller_device": data.get("controller_device")
                    or smartir_config.get("controller_device", ""),
                }
            )

            # Optional fields for climate entities
            if entity_type == "climate":
                if data.get("temperature_sensor"):
                    device_data["temperature_sensor"] = data["temperature_sensor"]
                if data.get("humidity_sensor"):
                    device_data["humidity_sensor"] = data["humidity_sensor"]

            # Validate SmartIR device data
            is_valid, error_msg = device_manager.validate_smartir_device(device_data)
            if not is_valid:
                return jsonify({"error": error_msg}), 400

        else:
            # Broadlink device - add Broadlink-specific fields
            broadlink_entity = data.get("broadlink_entity", "")
            if not broadlink_entity:
                return (
                    jsonify(
                        {"error": "broadlink_entity is required for Broadlink devices"}
                    ),
                    400,
                )

            device_data["broadlink_entity"] = broadlink_entity

            # Store stateless mode (no state tracking, generates buttons instead)
            device_data["stateless"] = bool(data.get("stateless", False))

            # Store brightness_steps for light entities (default 100)
            if entity_type == "light":
                device_data["brightness_steps"] = int(
                    data.get("brightness_steps") or 100
                )

            # Store the Broadlink storage device name (normalized name without area)
            # This is used for looking up commands in Broadlink storage files
            if storage_name:
                # Adopted device - use the storage name as-is
                device_data["device"] = storage_name
            else:
                # New device - use normalized name without area
                device_data["device"] = normalize_device_name(name)

            # Include commands if provided (for adopted devices)
            commands = data.get("commands", {})
            if commands:
                device_data["commands"] = commands

        # Create the device
        if device_manager.create_device(device_id, device_data):
            return (
                jsonify({"success": True, "device": {"id": device_id, **device_data}}),
                201,
            )
        else:
            return jsonify({"error": "Failed to create device"}), 500

    except Exception as e:
        logger.error(f"Error creating managed device: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/managed", methods=["GET"])
def get_managed_devices():
    """Get all managed devices from device manager"""
    try:
        device_manager = get_device_manager()

        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        # Get all devices
        devices = device_manager.get_all_devices()

        # Convert to list format for frontend
        device_list = []
        for device_id, device_data in devices.items():
            device_list.append({"id": device_id, **device_data})

        return jsonify(
            {"success": True, "devices": device_list, "count": len(device_list)}
        )

    except Exception as e:
        logger.error(f"Error getting managed devices: {e}")
        return jsonify({"error": str(e)}), 500


# Adopted IDs are exact storage names, which can contain slashes. Keep the
# single-segment rules ahead of the legacy routes registered in web_server.
@api_bp.route("/devices/managed/<device_id>", methods=["GET"])
@api_bp.route("/devices/managed/<broadlink_name:device_id>", methods=["GET"])
def get_managed_device(device_id):
    """Get a specific managed device"""
    try:
        device_manager = get_device_manager()

        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        device = device_manager.get_device(device_id)

        if not device:
            return jsonify({"error": "Device not found"}), 404

        return jsonify({"success": True, "device": {"id": device_id, **device}})

    except Exception as e:
        logger.error(f"Error getting managed device: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/managed/<device_id>", methods=["PUT"])
@api_bp.route("/devices/managed/<broadlink_name:device_id>", methods=["PUT"])
def update_managed_device(device_id):
    """Update a managed device"""
    try:
        device_manager = get_device_manager()

        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        data = request.get_json()
        if not data:
            return jsonify({"error": "No data provided"}), 400

        # Get existing device
        existing_device = device_manager.get_device(device_id)
        if not existing_device:
            return jsonify({"error": f"Device {device_id} not found"}), 404

        # Update device data (preserve device_type - it cannot be changed)
        updated_data = {
            **existing_device,
            **data,
            "device_type": existing_device.get(
                "device_type", "broadlink"
            ),  # Preserve device_type
        }

        # If broadlink_entity changed, clear stale connection info
        old_broadlink = existing_device.get("broadlink_entity", "")
        new_broadlink = data.get("broadlink_entity", old_broadlink)
        if old_broadlink and new_broadlink and old_broadlink != new_broadlink:
            updated_data.pop("connection", None)
            logger.info(
                f"Blaster changed for managed device '{device_id}': "
                f"{old_broadlink} -> {new_broadlink}, cleared stale connection info"
            )

        # Handle SmartIR config if present
        if "smartir_config" in data and existing_device.get("device_type") == "smartir":
            smartir_config = data["smartir_config"]
            # Extract SmartIR fields from nested config to top level
            if "manufacturer" in smartir_config:
                updated_data["manufacturer"] = smartir_config["manufacturer"]
            if "model" in smartir_config:
                updated_data["model"] = smartir_config["model"]
            if "code_id" in smartir_config:
                updated_data["device_code"] = smartir_config["code_id"]
            if "controller_device" in smartir_config:
                old_controller = existing_device.get("controller_device", "")
                new_controller = smartir_config["controller_device"]
                updated_data["controller_device"] = new_controller
                if (
                    old_controller
                    and new_controller
                    and old_controller != new_controller
                ):
                    updated_data.pop("connection", None)
                    logger.info(
                        f"Controller changed for SmartIR managed device "
                        f"'{device_id}': {old_controller} -> "
                        f"{new_controller}, cleared stale connection info"
                    )
            # Remove the nested config object
            del updated_data["smartir_config"]

        # Update the device
        if device_manager.update_device(device_id, updated_data):
            return jsonify(
                {
                    "success": True,
                    "message": f"Device {device_id} updated",
                    "device": device_manager.get_device(device_id),
                }
            )
        else:
            return jsonify({"error": "Failed to update device"}), 500

    except Exception as e:
        logger.error(f"Error updating managed device: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/managed/<device_id>", methods=["DELETE"])
@api_bp.route("/devices/managed/<broadlink_name:device_id>", methods=["DELETE"])
def delete_managed_device(device_id):
    """Delete a managed device and optionally its commands from Broadlink storage"""
    try:
        import asyncio
        import time

        device_manager = get_device_manager()
        web_server = current_app.config.get("web_server")

        if not device_manager:
            return jsonify({"error": "Device manager not available"}), 500

        # Check options from query parameters (more RESTful for DELETE)
        delete_commands = request.args.get("delete_commands", "false").lower() == "true"
        regenerate_entities = (
            request.args.get("regenerate_entities", "false").lower() == "true"
        )

        logger.info(
            f"Delete device options: delete_commands={delete_commands}, regenerate_entities={regenerate_entities}"
        )

        # Get device info before deleting (to know which commands to delete)
        device = device_manager.get_device(device_id)
        if not device:
            return jsonify({"error": "Device not found"}), 404

        # Delete the device from metadata
        if not device_manager.delete_device(device_id):
            return jsonify({"error": "Failed to delete device"}), 500

        # If requested, also delete commands from Broadlink storage
        if delete_commands and device.get("device_type") == "broadlink" and web_server:
            commands = device.get("commands", {})
            broadlink_entity = device.get("broadlink_entity")

            if commands and broadlink_entity:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)

                for command_name in commands.keys():
                    try:
                        loop.run_until_complete(
                            web_server._delete_command(
                                {
                                    "entity_id": broadlink_entity,
                                    "device": device_id,
                                    "command": command_name,
                                }
                            )
                        )
                        logger.info(
                            f"Deleted command '{command_name}' from Broadlink storage"
                        )

                        # Mark command as recently deleted to filter from discovery
                        web_server._add_to_deletion_cache(device_id, command_name)
                    except Exception as cmd_error:
                        logger.warning(
                            f"Failed to delete command '{command_name}': {cmd_error}"
                        )

                loop.close()

                # Small delay to allow HA storage to sync (reduce race condition)
                time.sleep(0.5)

        # If requested, regenerate entities to remove orphaned entity entries
        entities_regenerated = False
        if regenerate_entities and web_server:
            try:
                logger.info(
                    f"🔄 Regenerating entities after deleting device '{device_id}'..."
                )
                # Get all remaining devices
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
                else:
                    # No devices left, create empty files
                    from pathlib import Path

                    config_path = Path(web_server.config_loader.get_config_path())
                    broadlink_manager_dir = config_path / "broadlink_manager"
                    broadlink_manager_dir.mkdir(parents=True, exist_ok=True)

                    package_file = broadlink_manager_dir / "package.yaml"
                    helpers_file = broadlink_manager_dir / "helpers.yaml"

                    for file_path in [package_file, helpers_file]:
                        with open(file_path, "w") as f:
                            f.write("# Auto-generated by Broadlink Manager\n")
                            f.write("# No devices configured\n")
                    entities_regenerated = True
                    logger.info("✅ Created empty entity files (no devices remaining)")

            except Exception as regen_error:
                logger.error(f"Error regenerating entities: {regen_error}")

        return jsonify(
            {
                "success": True,
                "message": f"Device {device_id} deleted",
                "commands_deleted": delete_commands,
                "entities_regenerated": entities_regenerated,
            }
        )

    except Exception as e:
        logger.error(f"Error deleting managed device: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/devices/<device_id>/sync-area", methods=["POST"])
def sync_device_area(device_id):
    """Sync area from Home Assistant entity registry"""
    import asyncio

    try:
        device_manager = get_device_manager()
        storage_manager = get_storage_manager()
        area_manager = current_app.config.get("area_manager")

        if not area_manager:
            return jsonify({"error": "Area manager not available"}), 500

        # Try to find device in device_manager first (SmartIR devices)
        device_data = None
        use_device_manager = False

        try:
            if device_manager:
                device_data = device_manager.get_device(device_id)
                if device_data:
                    use_device_manager = True
                    logger.info(f"Found device '{device_id}' in device_manager")
        except Exception as e:
            logger.warning(f"Error checking device_manager: {e}")

        # If not found, try storage_manager (Broadlink devices)
        try:
            if not device_data and storage_manager:
                device_data = storage_manager.get_entity(device_id)
                if device_data:
                    use_device_manager = False
                    logger.info(f"Found device '{device_id}' in storage_manager")
        except Exception as e:
            logger.warning(f"Error checking storage_manager: {e}")

        if not device_data:
            logger.warning(f"Device '{device_id}' not found in either manager")
            return jsonify({"error": "Device not found"}), 404

        # Build full entity_id - check if device_id already includes entity type
        if "." in device_id:
            # Already a full entity ID (e.g., "light.testrf")
            full_entity_id = device_id
            logger.info(f"Using provided entity_id: {full_entity_id}")
        else:
            # Just the device ID, need to add entity type
            # Sanitize device_id for HA entity ID format (lowercase, underscores only)
            import re

            sanitized_id = re.sub(r"[^a-z0-9_]", "_", device_id.lower())
            sanitized_id = re.sub(
                r"_+", "_", sanitized_id
            )  # Remove duplicate underscores
            sanitized_id = sanitized_id.strip(
                "_"
            )  # Remove leading/trailing underscores

            entity_type = device_data.get("entity_type", "switch")
            full_entity_id = f"{entity_type}.{sanitized_id}"
            logger.info(
                f"Built entity_id: {full_entity_id} (from device_id: {device_id})"
            )

        # Get entity details from HA (includes area_id)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            entity_details = loop.run_until_complete(
                area_manager.get_entity_details(full_entity_id)
            )

            if not entity_details:
                loop.close()
                logger.info(
                    f"Entity {full_entity_id} not found in HA registry yet "
                    "(entities not generated or HA not restarted)"
                )
                return (
                    jsonify(
                        {
                            "success": True,
                            "message": (
                                "Entity not found in HA registry yet. "
                                "This is normal for newly created devices. "
                                "Area will sync after entity generation and HA restart."
                            ),
                            "area": None,
                            "pending": True,
                        }
                    ),
                    200,
                )

            area_id = entity_details.get("area_id")

            if area_id:
                # Get area name from area_id
                areas = loop.run_until_complete(
                    area_manager._send_ws_command("config/area_registry/list")
                )

                area_name = next(
                    (a["name"] for a in areas if a["area_id"] == area_id), None
                )

                # Update device data using appropriate manager
                device_data["area"] = area_name
                device_data["area_id"] = area_id

                if use_device_manager:
                    # Only pass the fields we want to update
                    updates = {"area": area_name, "area_id": area_id}
                    result = device_manager.update_device(device_id, updates)
                    logger.info(f"Device manager update result: {result}")
                else:
                    storage_manager.save_entity(device_id, device_data)

                manager_type = (
                    "device_manager" if use_device_manager else "storage_manager"
                )
                logger.info(
                    f"Synced area '{area_name}' for device '{device_id}' (using {manager_type})"
                )

                return jsonify(
                    {
                        "success": True,
                        "area": area_name,
                        "area_id": area_id,
                        "message": f"Area synced: {area_name}",
                    }
                )
            else:
                # No area assigned in HA
                device_data["area"] = ""
                device_data["area_id"] = None

                if use_device_manager:
                    # Only pass the fields we want to update
                    updates = {"area": "", "area_id": None}
                    result = device_manager.update_device(device_id, updates)
                    logger.info(f"Device manager update result: {result}")
                else:
                    storage_manager.save_entity(device_id, device_data)

                manager_type = (
                    "device_manager" if use_device_manager else "storage_manager"
                )
                logger.info(
                    f"No area assigned for device '{device_id}' in HA (using {manager_type})"
                )

                return jsonify(
                    {
                        "success": True,
                        "area": None,
                        "message": "No area assigned in Home Assistant",
                    }
                )
        finally:
            loop.close()

    except Exception as e:
        logger.error(f"Error syncing area for device {device_id}: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/diagnostics", methods=["GET"])
def get_diagnostics():
    """Get diagnostic information as JSON"""
    try:
        from diagnostics import DiagnosticsCollector

        device_manager = get_device_manager()
        storage_manager = get_storage_manager()
        area_manager = current_app.config.get("area_manager")
        web_server = current_app.config.get("web_server")
        storage_path = current_app.config.get(
            "storage_path", "/config/broadlink_manager"
        )

        collector = DiagnosticsCollector(
            storage_path, device_manager, storage_manager, area_manager, web_server
        )
        data = collector.collect_all()
        sanitized = collector.sanitize_data(data)

        return jsonify({"success": True, "diagnostics": sanitized})

    except Exception as e:
        logger.error(f"Error collecting diagnostics: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/diagnostics/markdown", methods=["GET"])
def get_diagnostics_markdown():
    """Get diagnostic information as markdown"""
    try:
        from diagnostics import DiagnosticsCollector

        device_manager = get_device_manager()
        storage_manager = get_storage_manager()
        area_manager = current_app.config.get("area_manager")
        web_server = current_app.config.get("web_server")
        storage_path = current_app.config.get(
            "storage_path", "/config/broadlink_manager"
        )

        collector = DiagnosticsCollector(
            storage_path, device_manager, storage_manager, area_manager, web_server
        )
        data = collector.collect_all()
        sanitized = collector.sanitize_data(data)
        markdown = collector.generate_markdown_report(sanitized)

        return jsonify({"success": True, "markdown": markdown})

    except Exception as e:
        logger.error(f"Error generating markdown diagnostics: {e}")
        return jsonify({"error": str(e)}), 500


@api_bp.route("/diagnostics/download", methods=["GET"])
def download_diagnostics():
    """Download diagnostic bundle as ZIP file"""
    try:
        from diagnostics import DiagnosticsCollector
        from datetime import datetime

        device_manager = get_device_manager()
        storage_manager = get_storage_manager()
        area_manager = current_app.config.get("area_manager")
        web_server = current_app.config.get("web_server")
        storage_path = current_app.config.get(
            "storage_path", "/config/broadlink_manager"
        )

        collector = DiagnosticsCollector(
            storage_path, device_manager, storage_manager, area_manager, web_server
        )
        data = collector.collect_all()
        sanitized = collector.sanitize_data(data)
        markdown = collector.generate_markdown_report(sanitized)

        # Create ZIP file in memory
        memory_file = io.BytesIO()
        with zipfile.ZipFile(memory_file, "w", zipfile.ZIP_DEFLATED) as zf:
            # Add diagnostics JSON
            zf.writestr("diagnostics.json", json.dumps(sanitized, indent=2))

            # Add markdown report
            zf.writestr("README.md", markdown)

            # Add sanitized device data if available
            if device_manager:
                devices = device_manager.get_all_devices()
                # Remove sensitive command data
                sanitized_devices = {}
                for device_id, device_data in devices.items():
                    sanitized_device = device_data.copy()
                    if "commands" in sanitized_device:
                        sanitized_device["commands"] = {
                            cmd_name: {"type": cmd_data.get("command_type", "unknown")}
                            for cmd_name, cmd_data in sanitized_device[
                                "commands"
                            ].items()
                        }
                    sanitized_devices[device_id] = sanitized_device

                zf.writestr(
                    "devices_sanitized.json", json.dumps(sanitized_devices, indent=2)
                )

            # Add command structure (names only, no codes)
            if sanitized.get("command_structure"):
                zf.writestr(
                    "command_structure.json",
                    json.dumps(sanitized["command_structure"], indent=2),
                )

            # Add log entries if available
            if sanitized.get("errors") and (
                sanitized["errors"].get("errors") or sanitized["errors"].get("warnings")
            ):
                log_content = "# Recent Log Entries\n\n"
                if sanitized["errors"].get("errors"):
                    log_content += "## Errors\n\n"
                    for error in sanitized["errors"]["errors"]:
                        log_content += f"{error}\n"
                    log_content += "\n"
                if sanitized["errors"].get("warnings"):
                    log_content += "## Warnings\n\n"
                    for warning in sanitized["errors"]["warnings"]:
                        log_content += f"{warning}\n"
                zf.writestr("recent_logs.txt", log_content)

        memory_file.seek(0)

        # Generate filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"broadlink_manager_diagnostics_{timestamp}.zip"

        return send_file(
            memory_file,
            mimetype="application/zip",
            as_attachment=True,
            download_name=filename,
        )

    except Exception as e:
        logger.error(f"Error creating diagnostic bundle: {e}")
        return jsonify({"error": str(e)}), 500
