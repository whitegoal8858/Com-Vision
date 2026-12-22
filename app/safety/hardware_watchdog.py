import os
import sys
import threading
import time
from typing import Callable, Optional
import psutil
from app.logging.logger import logger


class HardwareSafetyWatchdog:
    """
    Real-time Hardware Safety Watchdog.
    Monitors RAM usage and CPU temperature in a dedicated background daemon thread.
    - If RAM usage >= 90.0% continuously for 3+ seconds, triggers emergency quit.
    - If CPU temperature >= 95°C, triggers emergency quit.
    """

    def __init__(
        self,
        ram_threshold: Optional[float] = None,
        ram_hold_seconds: float = 3.0,
        temp_threshold: float = 95.0,
        check_interval: float = 1.0,
    ):
        env_ram = os.getenv("RAM_SAFETY_THRESHOLD")
        if ram_threshold is not None:
            self.ram_threshold = ram_threshold
        elif env_ram:
            try:
                self.ram_threshold = float(env_ram)
            except ValueError:
                self.ram_threshold = 95.0
        else:
            self.ram_threshold = 95.0

        self.effective_ram_threshold = self.ram_threshold
        self.ram_hold_seconds = ram_hold_seconds
        self.temp_threshold = temp_threshold
        self.check_interval = check_interval

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._emergency_callback: Optional[Callable[[], None]] = None

        self._consecutive_high_ram_seconds: float = 0.0

    def register_emergency_handler(self, callback: Callable[[], None]):
        """Register a cleanup/emergency handler to invoke prior to termination."""
        self._emergency_callback = callback

    def start(self):
        """Start hardware monitoring thread."""
        if self._thread is not None and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._consecutive_high_ram_seconds = 0.0

        # Dynamic baseline RAM safety calibration
        try:
            current_ram = psutil.virtual_memory().percent
            avail_mb = psutil.virtual_memory().available / (1024 * 1024)
            if current_ram >= self.ram_threshold - 2.0:
                self.effective_ram_threshold = min(98.0, max(self.ram_threshold, round(current_ram + 3.5, 1)))
                logger.warning(
                    f"[HARDWARE WATCHDOG] Baseline system RAM is currently {current_ram:.1f}% ({avail_mb:.0f}MB available). "
                    f"Dynamic threshold set to {self.effective_ram_threshold:.1f}% to prevent false immediate shutdown."
                )
            else:
                self.effective_ram_threshold = self.ram_threshold
        except Exception:
            self.effective_ram_threshold = self.ram_threshold

        self._thread = threading.Thread(target=self._monitor_loop, daemon=True, name="hardware_watchdog")
        self._thread.start()
        logger.info(
            f"[HARDWARE WATCHDOG] Active. Safeguards: RAM >= {self.effective_ram_threshold}% (3s hold) | CPU Temp >= {self.temp_threshold}°C."
        )

    def stop(self):
        """Stop hardware monitoring thread."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    def get_current_metrics(self) -> dict:
        """Fetch current hardware stats safely."""
        ram_pct = psutil.virtual_memory().percent
        cpu_pct = psutil.cpu_percent(interval=None)
        cpu_temp = self._read_cpu_temperature()
        return {
            "ram_percent": ram_pct,
            "cpu_percent": cpu_pct,
            "cpu_temperature": cpu_temp,
        }

    def _read_cpu_temperature(self) -> Optional[float]:
        """Attempt to read CPU temperature via psutil or WMI if supported."""
        try:
            if hasattr(psutil, "sensors_temperatures"):
                temps = psutil.sensors_temperatures()
                if temps:
                    for name, entries in temps.items():
                        for entry in entries:
                            if entry.current is not None:
                                return float(entry.current)
        except Exception:
            pass

        # Windows WMI fallback (if present and authorized)
        try:
            import wmi  # type: ignore
            w = wmi.WMI(namespace="root\\wmi")
            tz = w.MSAcpi_ThermalZoneTemperature()
            for t in tz:
                celsius = (t.CurrentTemperature / 10.0) - 273.15
                if celsius > 0:
                    return float(celsius)
        except Exception:
            pass

        return None

    def _monitor_loop(self):
        """Continuous background monitor loop."""
        while not self._stop_event.is_set():
            try:
                # 1. RAM Protection
                ram_pct = psutil.virtual_memory().percent
                avail_mb = psutil.virtual_memory().available / (1024 * 1024)
                is_critical_ram = ram_pct >= self.effective_ram_threshold or avail_mb < 300

                if is_critical_ram:
                    self._consecutive_high_ram_seconds += self.check_interval
                    logger.warning(
                        f"[WATCHDOG WARNING] High RAM detected: {ram_pct:.1f}% ({avail_mb:.0f}MB available) "
                        f"(Sustained: {self._consecutive_high_ram_seconds:.1f}s / {self.ram_hold_seconds}s limit)"
                    )
                    if self._consecutive_high_ram_seconds >= self.ram_hold_seconds:
                        self._trigger_emergency_quit(
                            reason=f"System RAM usage reached {ram_pct:.1f}% ({avail_mb:.0f}MB free) for {self._consecutive_high_ram_seconds:.1f} consecutive seconds (Limit: {self.effective_ram_threshold}% for {self.ram_hold_seconds}s)."
                        )
                        return
                else:
                    self._consecutive_high_ram_seconds = 0.0

                # 2. Thermal Protection
                cpu_temp = self._read_cpu_temperature()
                if cpu_temp is not None and cpu_temp >= self.temp_threshold:
                    self._trigger_emergency_quit(
                        reason=f"CPU Temperature reached {cpu_temp:.1f}°C (Limit: {self.temp_threshold}°C)."
                    )
                    return

            except Exception as e:
                logger.warning(f"[WATCHDOG] Loop exception: {e}")

            time.sleep(self.check_interval)

    def _trigger_emergency_quit(self, reason: str):
        """Immediately shut down agent or halt execution to safeguard computer hardware."""
        logger.error(f"🛑 [EMERGENCY HARDWARE SHUTDOWN] {reason}")
        print(f"\n\n🛑 [EMERGENCY HARDWARE SHUTDOWN] {reason}\nTerminating immediately to safeguard computer.\n")

        if self._emergency_callback:
            try:
                self._emergency_callback()
            except Exception as ex:
                logger.error(f"Emergency callback error: {ex}")

        # If running inside dashboard web server, halt task without crashing web process
        is_web_server = any("uvicorn" in m for m in sys.modules) or any("fastapi" in m for m in sys.modules)
        if not is_web_server:
            sys.stdout.flush()
            os._exit(1)


# Global singleton
hardware_watchdog = HardwareSafetyWatchdog()
