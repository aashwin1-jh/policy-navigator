"""Entry file for the Medicaid & CHIP Policy Navigator (repository hhs_medicaid).

    streamlit run app_medicaid.py

It only selects the repository, then runs the shared app. This product has no AI features and needs no Secrets.
"""
import os
import runpy
from pathlib import Path

os.environ["NAV_REPO"] = "hhs_medicaid"   # must be set before the app imports its settings
runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__")
