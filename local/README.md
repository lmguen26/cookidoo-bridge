# Cookidoo Bridge local — qualification 0.6.0

Run in the existing Windows virtual environment:
```powershell
cd "$HOME\cookidoo-test"
.\.venv\Scripts\python.exe -m pip install cookidoo-api==0.19.0
Invoke-WebRequest -Uri "https://raw.githubusercontent.com/lmguen26/cookidoo-bridge/feat/local-cookidoo-ui/local/local_cookidoo.py" -OutFile local_cookidoo.py
.\.venv\Scripts\python.exe local_cookidoo.py
```

Enter credentials only at the terminal prompt. Local browser opens at http://127.0.0.1:8765/. Ctrl+C stops the process. No credentials or results are written to disk by the script. Browser data is rendered as text, not HTML from Cookidoo. The API is unofficial. This version does not write to Cookidoo. Pagination is bounded; repeated page or limit is reported as incomplete. Search result and detail shape still require live qualification. Created recipes and calendar display raw structured data for inspection. No integration with family-food-mvp yet. Test without sharing credentials or private recipe data in public GitHub. Do not expose this service to LAN/internet.

## V0.6.6

Voir [installation, planification locale et protocole de qualification](../docs/BRIDGE_V066.md).

## V0.8.0

Le point d’entrée est `local/unified_bridge.py`. Voir le [guide V0.8.0](../docs/BRIDGE_V080.md).
