"""
Direct Broadlink device learning using python-broadlink

This module handles learning IR and RF commands directly from Broadlink devices
without relying on Home Assistant's Broadlink integration.
"""

import broadlink
import base64
import time
import logging
from typing import Optional, Tuple, Callable

logger = logging.getLogger(__name__)


class BroadlinkLearner:
    """
    Direct learning from Broadlink devices

    Implements the same approach as Home Assistant's Broadlink integration:
    - Catches StorageError and ReadError, continues looping
    - 30 second timeout for all operations
    - 1 second sleep between polling attempts
    - Returns base64 encoded command data
    """

    RF_LEARNING_BLOCKED_MESSAGE = (
        "This Broadlink device rejected RF learning (error -4: Command not "
        "supported). Newer Broadlink firmware blocks RF learning from "
        "third-party clients like this add-on and Home Assistant - only the "
        "official Broadlink app can learn RF codes on this device, and those "
        "codes cannot be exported back to Home Assistant. IR learning may "
        "still work. Note that RF codes learned on a different Broadlink "
        "device/model may transmit but not be received correctly - RF codes "
        "should be re-learned on the device that will transmit them, which "
        "this firmware unfortunately prevents."
    )

    def __init__(self, host: str, mac: bytes, device_type: str):
        """
        Initialize learner with device connection info

        Args:
            host: Device IP address
            mac: Device MAC address as bytes
            device_type: Device type code (e.g., 0x2787 for RM4 Pro)
        """
        self.host = host
        self.mac = mac
        self.device_type = device_type
        self.device = None
        self._authenticated = False
        self.last_error = None

    def _classify_learn_error(self, context: str, e: Exception) -> str:
        """Build a user-facing error message from a learning failure"""
        msg = str(e)
        if "-4" in msg or "Command not supported" in msg:
            logger.error(f"{context}: device rejected the command ({msg})")
            return self.RF_LEARNING_BLOCKED_MESSAGE
        logger.error(f"{context}: {e}")
        return f"{context}: {e}"

    def authenticate(self) -> bool:
        """
        Connect and authenticate with the device

        Returns:
            True if authentication successful, False otherwise
        """
        try:
            logger.info(f"Connecting to device at {self.host}")
            self.device = broadlink.gendevice(
                self.device_type, (self.host, 80), self.mac
            )

            logger.info("Authenticating with device")
            self.device.auth()
            self._authenticated = True
            logger.info("Authentication successful")
            return True

        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            self._authenticated = False
            return False

    def start_ir_learning(self) -> bool:
        """
        Put the device into IR learning mode

        Returns:
            True once the device has accepted the request. On failure returns
            False and sets last_error to a user-facing message.
        """
        self.last_error = None

        if not self._authenticated:
            logger.error("Device not authenticated")
            self.last_error = "Device not authenticated"
            return False

        logger.info(f"Entering IR learning mode (device type {self.device_type:#06x})")
        try:
            self.device.enter_learning()
        except Exception as e:
            logger.error(f"Device did not enter IR learning mode: {e}", exc_info=True)
            self.last_error = f"Device did not enter IR learning mode: {e}"
            return False

        logger.info("Device accepted IR learning mode")
        return True

    def learn_ir_command(self, timeout: int = 30) -> Optional[str]:
        """
        Learn an IR command (1-step process)

        Process:
        1. Enter learning mode
        2. Wait for user to press button
        3. Poll check_data() until command received
        4. Return base64 encoded data

        Args:
            timeout: Maximum seconds to wait for command

        Returns:
            Base64 encoded command data, or None if timeout/error. last_error
            is set for errors and left as None for a plain timeout.
        """
        if not self.start_ir_learning():
            return None
        return self.capture_ir_command(timeout)

    def capture_ir_command(self, timeout: int = 30) -> Optional[str]:
        """Poll for an IR command after start_ir_learning() has succeeded"""
        self.last_error = None

        try:
            start_time = time.time()
            storage_errors = 0
            check_count = 0

            while time.time() - start_time < timeout:
                time.sleep(1)
                elapsed = int(time.time() - start_time)
                check_count += 1

                if check_count % 5 == 0:
                    logger.debug(
                        f"Still waiting for IR signal... ({elapsed}s elapsed, {storage_errors} storage errors)"
                    )

                try:
                    packet = self.device.check_data()
                except (
                    broadlink.exceptions.ReadError,
                    broadlink.exceptions.StorageError,
                ):
                    # Ignore errors from old commands in buffer (like HA does)
                    storage_errors += 1
                    if storage_errors == 1:
                        logger.debug(
                            "Ignoring storage errors from old commands in buffer"
                        )
                    continue

                if packet:
                    logger.info(f"IR command captured ({len(packet)} bytes)")
                    if storage_errors > 0:
                        logger.debug(f"Ignored {storage_errors} storage errors")

                    # Convert to base64
                    base64_data = base64.b64encode(packet).decode("utf-8")
                    logger.info(f"Command encoded to base64 ({len(base64_data)} chars)")
                    return base64_data

            logger.warning(
                f"Timeout - no IR signal detected after {timeout} seconds "
                f"({check_count} checks, {storage_errors} storage errors)"
            )
            return None

        except Exception as e:
            logger.error(f"Error during IR learning: {e}", exc_info=True)
            self.last_error = f"Error during IR learning: {e}"
            return None

    def learn_rf_command_with_progress(
        self, timeout: int = 30, progress_callback: Callable[[str, str], None] = None
    ) -> Optional[Tuple[str, float]]:
        """
        Learn an RF command with progress callbacks

        3. Sleep 1 second (let user release)
        4. Find RF packet (user presses again)
        5. Poll check_data() until command received
        6. Return base64 encoded data

        Args:
            timeout: Maximum seconds to wait for each step

        Returns:
            Tuple of (base64 data, frequency in MHz), or None if timeout/error
        """
        if not self._authenticated:
            logger.error("Device not authenticated")
            return None

        self.last_error = None

        try:
            # Step 1: Sweep frequency
            logger.info("Starting RF frequency sweep")
            if progress_callback:
                progress_callback(
                    "Ready! Press and HOLD your remote button now...", "sweep"
                )
            self.device.sweep_frequency()

            start_time = time.time()
            frequency = None

            while time.time() - start_time < timeout:
                time.sleep(1)

                # Check if frequency was found (returns tuple: is_found, frequency)
                is_found, freq = self.device.check_frequency()
                if is_found:
                    frequency = freq
                    logger.info(f"RF frequency locked: {frequency} MHz")
                    if progress_callback:
                        progress_callback(
                            f"Signal detected at {frequency} MHz! Keep holding...",
                            "locked",
                        )
                    break

            if frequency is None:
                logger.warning(
                    f"Timeout - no RF frequency found after {timeout} seconds"
                )
                self.device.cancel_sweep_frequency()
                return None

            # Sleep 1 second (let user release button, like HA does)
            time.sleep(1)

            # Step 2: Find and capture RF packet
            logger.info("Capturing RF packet")
            if progress_callback:
                progress_callback(
                    "Frequency locked! Now PRESS the button again to capture", "capture"
                )

            # Give user time to see the message and prepare
            time.sleep(2)

            self.device.find_rf_packet()

            start_time = time.time()
            storage_errors = 0

            while time.time() - start_time < timeout:
                time.sleep(1)

                try:
                    packet = self.device.check_data()
                except (
                    broadlink.exceptions.ReadError,
                    broadlink.exceptions.StorageError,
                ):
                    # Ignore errors from old commands in buffer (like HA does)
                    storage_errors += 1
                    if storage_errors == 1:
                        logger.debug(
                            "Ignoring storage errors from old commands in buffer"
                        )
                    continue

                if packet:
                    logger.info(f"RF command captured ({len(packet)} bytes)")
                    if progress_callback:
                        progress_callback("RF command captured!", "captured")
                    if storage_errors > 0:
                        logger.debug(f"Ignored {storage_errors} storage errors")

                    # Convert to base64
                    base64_data = base64.b64encode(packet).decode("utf-8")
                    logger.info(f"Command encoded to base64 ({len(base64_data)} chars)")
                    return (base64_data, frequency)

            logger.warning(f"Timeout - no RF signal detected after {timeout} seconds")
            return None

        except Exception as e:
            self.last_error = self._classify_learn_error("Error during RF learning", e)
            return None

    def learn_rf_command_fixed_frequency(
        self,
        frequency: float,
        timeout: int = 30,
        progress_callback: Callable[[str, str], None] = None,
    ) -> Optional[Tuple[str, float]]:
        """
        Learn an RF command at a fixed (manually specified) frequency.

        Skips the sweep phase entirely by passing the frequency directly to
        find_rf_packet().  This is the workaround for devices whose frequency
        is mis-detected during auto-sweep (e.g. 433.92 MHz reported as 433.00).

        Args:
            frequency: RF frequency in MHz (e.g. 433.92)
            timeout: Maximum seconds to wait for the capture step
            progress_callback: Optional callback(message, step)

        Returns:
            Tuple of (base64 data, frequency in MHz), or None if timeout/error
        """
        if not self._authenticated:
            logger.error("Device not authenticated")
            return None

        self.last_error = None

        try:
            logger.info(f"Starting RF learning at fixed frequency {frequency} MHz")
            if progress_callback:
                progress_callback(
                    f"Fixed frequency {frequency} MHz set. Press your remote button now...",
                    "capture",
                )

            # Pass frequency directly - skips the sweep phase entirely
            self.device.find_rf_packet(frequency)

            start_time = time.time()
            storage_errors = 0

            while time.time() - start_time < timeout:
                time.sleep(1)

                try:
                    packet = self.device.check_data()
                except (
                    broadlink.exceptions.ReadError,
                    broadlink.exceptions.StorageError,
                ):
                    storage_errors += 1
                    if storage_errors == 1:
                        logger.debug(
                            "Ignoring storage errors from old commands in buffer"
                        )
                    continue

                if packet:
                    logger.info(f"RF command captured ({len(packet)} bytes)")
                    if progress_callback:
                        progress_callback("RF command captured!", "captured")
                    if storage_errors > 0:
                        logger.debug(f"Ignored {storage_errors} storage errors")

                    base64_data = base64.b64encode(packet).decode("utf-8")
                    logger.info(f"Command encoded to base64 ({len(base64_data)} chars)")
                    return (base64_data, frequency)

            logger.warning(
                f"Timeout - no RF signal detected after {timeout} seconds "
                f"at fixed frequency {frequency} MHz"
            )
            return None

        except Exception as e:
            self.last_error = self._classify_learn_error(
                "Error during fixed-frequency RF learning", e
            )
            return None

    def learn_rf_command(self, timeout: int = 30) -> Optional[Tuple[str, float]]:
        """
        Learn an RF command (without progress callbacks)

        This is a wrapper around learn_rf_command_with_progress for backward compatibility.

        Args:
            timeout: Maximum seconds to wait for each step

        Returns:
            Tuple of (base64 data, frequency in MHz), or None if timeout/error
        """
        return self.learn_rf_command_with_progress(
            timeout=timeout, progress_callback=None
        )

    def test_command(self, base64_data: str) -> bool:
        """
        Test a command by sending it directly to the device

        Args:
            base64_data: Base64 encoded command data

        Returns:
            True if command sent successfully, False otherwise
        """
        if not self._authenticated:
            logger.error("Device not authenticated")
            return False

        try:
            # Decode base64 to bytes
            packet = base64.b64decode(base64_data)

            logger.info(f"Sending test command ({len(packet)} bytes)")
            self.device.send_data(packet)
            logger.info("Command sent successfully")
            return True

        except Exception as e:
            logger.error(f"Error sending command: {e}")
            return False
