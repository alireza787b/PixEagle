# src/main.py
import os
import logging

# Disable Ultralytics runtime auto-installs in production runtime.
# Dependencies should be installed during init/setup, not during live inference.
os.environ.setdefault("YOLO_AUTOINSTALL", "False")

from classes.flow_controller import FlowController
from classes.aircraft_role import aircraft_start_transaction
from classes.runtime_logging import configure_runtime_logging

def main():
    """
    Main function to initialize the application and run the main loop.
    """
    logging.basicConfig(level=logging.INFO)
    manifest = configure_runtime_logging(level=logging.INFO)
    logging.info("PixEagle runtime logging session active: %s", manifest["run_id"])
    logging.debug("Starting main application...")

    with aircraft_start_transaction():
        flow_controller = FlowController()
    flow_controller.main_loop()
    return flow_controller.get_process_exit_code(default=0)

if __name__ == "__main__":
    raise SystemExit(main())
 
