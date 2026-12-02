"""Start the USB screen daemon at login.

    python -m dashboard.usb.autostart install | status | uninstall

The logic is in dashboard/utils/autostart.py (Windows) and autostart_linux.py (Linux); this
module only names the USB screen as the service to register.
"""

import sys

from dashboard.utils import autostart
from dashboard.utils.service import USB

if __name__ == "__main__":
    sys.exit(autostart.main(service=USB))
