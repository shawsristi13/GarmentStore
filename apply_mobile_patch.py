"""Install VYNTORA's responsive Streamlit layout without replacing page code."""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGE_FILES = [
    ROOT / "Dashboard.py",
    ROOT / "pages" / "1_Products.py",
    ROOT / "pages" / "2_Inventory.py",
    ROOT / "pages" / "3_Inventory_History.py",
    ROOT / "pages" / "4_Suppliers.py",
    ROOT / "pages" / "5_Purchases.py",
    ROOT / "pages" / "6_Sales.py",
    ROOT / "pages" / "7_Returns.py",
    ROOT / "pages" / "8_Exchanges.py",
    ROOT / "pages" / "9_Expenses.py",
    ROOT / "pages" / "10_Reports.py",
]
IMPORT_LINE = "from ui.mobile import inject_mobile_styles"
CALL_LINE = "inject_mobile_styles()"
CONFIG_PATTERN = re.compile(r"st\.set_page_config\([\s\S]*?\n\)")


def main() -> int:
    missing = [str(path.relative_to(ROOT)) for path in PAGE_FILES if not path.is_file()]
    if missing:
        print("Patch stopped. These expected files were not found:")
        for item in missing:
            print(f"  - {item}")
        print("Make sure the ZIP was extracted into the VYNTORA project root.")
        return 1

    ui_module = ROOT / "ui" / "mobile.py"
    if not ui_module.is_file():
        print("Patch stopped: ui/mobile.py is missing. Extract the complete ZIP first.")
        return 1

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = Path(tempfile.gettempdir()) / f"VYNTORA_Mobile_Backup_{timestamp}"
    backup_dir.mkdir(parents=True, exist_ok=False)

    changed: list[Path] = []
    for path in PAGE_FILES:
        original = path.read_text(encoding="utf-8")
        updated = original

        if CALL_LINE not in updated:
            match = CONFIG_PATTERN.search(updated)
            if not match:
                print(f"Patch stopped: could not locate st.set_page_config() in {path.name}.")
                return 1

            if IMPORT_LINE not in updated:
                streamlit_import = re.search(r"^import streamlit as st\s*$", updated, re.MULTILINE)
                if not streamlit_import:
                    print(f"Patch stopped: could not locate Streamlit import in {path.name}.")
                    return 1
                insert_at = streamlit_import.end()
                updated = updated[:insert_at] + "\n\n" + IMPORT_LINE + updated[insert_at:]
                match = CONFIG_PATTERN.search(updated)
                if not match:
                    print(f"Patch stopped: page configuration changed unexpectedly in {path.name}.")
                    return 1

            end = match.end()
            updated = updated[:end] + "\n\n" + CALL_LINE + updated[end:]

        if path.name == "Dashboard.py":
            updated = updated.replace(
                'initial_sidebar_state="expanded"',
                'initial_sidebar_state="auto"',
            )

        if updated != original:
            relative = path.relative_to(ROOT)
            backup_path = backup_dir / relative
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup_path)
            path.write_text(updated, encoding="utf-8", newline="\n")
            changed.append(relative)

    print("VYNTORA mobile layout patch installed.")
    print(f"Updated pages: {len(changed)}")
    for path in changed:
        print(f"  - {path.as_posix()}")
    print(f"Original files backed up to: {backup_dir}")
    print("No database tables, records, migrations, or business services were changed.")
    print("Run: python -m compileall -q Dashboard.py pages ui")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
