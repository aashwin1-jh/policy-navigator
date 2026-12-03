"""Entry file for a second deployment that runs the Medicaid and CHIP repository (hhs_medicaid).

    streamlit run app_medicaid.py

It only selects the repository, then runs the same app. Leave the deployment's Secrets empty for browse mode.
"""
import os
import runpy
from pathlib import Path

os.environ["NAV_REPO"] = "hhs_medicaid"   # must be set before the app imports its settings
runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__")
