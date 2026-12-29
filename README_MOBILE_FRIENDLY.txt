VYNTORA — MOBILE RESPONSIVE UI PATCH

What this patch changes
- Adds one shared responsive stylesheet at ui/mobile.py.
- Applies the stylesheet to Dashboard.py and all ten Streamlit pages.
- Stacks Streamlit columns on narrow screens so forms and metrics fit phone widths.
- Makes buttons and input controls easier to tap.
- Keeps wide tables usable with horizontal scrolling.
- Changes the dashboard sidebar's initial state from expanded to auto, so it can start collapsed on mobile.

What this patch does NOT change
- No database schema, database rows, migrations, business services, authentication, or tenant security code is modified.
- Desktop layout is left unchanged except for the Dashboard sidebar's initial state setting.

Installation
1. Extract the ZIP into the root of your VYNTORA repository (the folder containing Dashboard.py).
2. In PowerShell, with that folder as the current directory, run:

   python apply_mobile_patch.py

3. Run validation:

   python -m compileall -q Dashboard.py pages ui
   python -m unittest discover -s tests -v

4. Start locally:

   streamlit run Dashboard.py

5. Test at a narrow viewport (for example, 390px wide) and check every form, page, table, and tab.

Rollback
The installer creates a timestamped backup folder in the Windows temporary directory and prints its exact path. Restore the backed-up page files from that folder if needed. The new ui/mobile.py can be removed if reverting fully.

Deployment
After local testing, commit and push the updated Dashboard.py, pages/*.py, and ui/mobile.py to the release/vyntora-submission branch. Streamlit Community Cloud should then redeploy from that branch.
