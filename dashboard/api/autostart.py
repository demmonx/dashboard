"""Start the web API at login.

    python -m dashboard.api.autostart install [--lan] | status | uninstall

The logic is in dashboard/utils/autostart.py (Windows) and autostart_linux.py (Linux); this
module only names the API as the service to register. Options given after install (for example
--lan) are passed to the API.
"""

import sys

from dashboard.utils import autostart
from dashboard.utils.service import API

if __name__ == "__main__":
    sys.exit(autostart.main(service=API))
