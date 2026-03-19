#!/usr/bin/env python3
"""Entry point for the NetConfigWizard package.

This small wrapper exists so that users can run the script directly from
source (``python NetConfigWizard.py``) even after the code has been
reorganized into a package.  The real implementation lives in
``netconfigwizard.core``.
"""

from netconfigwizard.core import main


if __name__ == "__main__":
    main()
