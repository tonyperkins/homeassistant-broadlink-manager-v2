"""
API module for Broadlink Manager v2
Provides RESTful API endpoints for the Vue frontend
"""

from flask import Blueprint
from werkzeug.routing import PathConverter

# Create API blueprint
api_bp = Blueprint("api", __name__, url_prefix="/api")


class DeviceNameConverter(PathConverter):
    """Match an exact storage key, including a leading slash.

    Werkzeug decodes %2F before routing. The standard path converter rejects a
    leading slash, which can redirect DELETE for "/shade" to "shade".
    """

    part_isolating = False
    regex = ".+?"


@api_bp.record_once
def register_device_name_converter(state):
    state.app.url_map.converters["broadlink_name"] = DeviceNameConverter


# Register the converter before Flask binds the routes below.
from . import devices, commands, config, areas  # noqa: E402

__all__ = ["api_bp"]
