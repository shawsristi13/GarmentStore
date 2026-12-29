VYNTORA - Industry-neutral Exchange UI hotfix

Purpose
-------
Removes garment-specific wording from the exchange page and displays generic
variant attributes. It does not change the exchange service, database schema,
transaction rules, or historical exchange records.

Files
-----
pages/8_Exchanges.py

Installation
------------
1. Stop Streamlit with Ctrl+C.
2. Back up the current pages/8_Exchanges.py file.
3. Extract this ZIP into the project root:
   C:\Users\SRISTI SHAW\OneDrive\Desktop\GarmentStorePython
4. Replace only pages/8_Exchanges.py.
5. Run:
   python -m py_compile pages\8_Exchanges.py
6. Restart:
   python -m streamlit run app.py

Scope and limitations
---------------------
This is a presentation/UI wording hotfix. The existing exchange workflow
continues to exchange stocked product variants and uses the existing integer
quantity model. It does not add service exchanges, fractional quantities,
refund payment processing, or new database functionality. Existing exchange
reason text in historical records is not modified.
