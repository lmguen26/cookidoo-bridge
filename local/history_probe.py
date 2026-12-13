"""Local live qualification, prints counts/status only, never titles or notes."""
import asyncio
import getpass
import json
import logging
import aiohttp
from cookidoo_api import Cookidoo
from cookidoo_api.types import CookidooConfig,CookidooLocalizationConfig
from history_readonly import HistoryReader,OFFICIAL

async def main():
    logging.disable(logging.CRITICAL)
    email=input("Courriel Cookidoo : ").strip()
    password=getpass.getpass("Mot de passe Cookidoo : ")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        api=Cookidoo(session,cfg=CookidooConfig(email=email,password=password,localization=CookidooLocalizationConfig(country_code="ca",language="fr-CA",url="https://cookidoo.ca/foundation/fr-CA")))
        del email,password
        try:
            await api.login()
        except Exception as exc:
            print("Connexion non qualifiee :",type(exc).__name__)
            return 2
        print("Connexion OK")
        reader=HistoryReader(api,session)
        history=await reader.history(100)
        report={k:v for k,v in history.items() if k!="entries"}
        report["returned_count"]=len(history.get("entries",[]))
        print("HISTORIQUE:",json.dumps(report,ensure_ascii=False))
        rid=next((r["id"] for r in history.get("entries",[]) if r["kind"]=="official"),None)
        if rid is None:
            rid=input("ID officiel r... pour tester les evaluations (Entree pour passer) : ").strip()
        if not rid or not OFFICIAL.fullmatch(rid):
            print("INTERACTIONS: non testees")
            return 1
        include_note=input("Tester aussi la lecture d'une note personnelle? [o/N] : ").strip().lower()=="o"
        result=await reader.interactions(rid,include_note)
        summary={}
        for key in ("personal_rating","community_rating","personal_note"):
            row=result[key]
            summary[key]={k:v for k,v in row.items() if k in ("status","http_status","present","error_type")}
            if "rating" in row: summary[key]["value_present"]=True
            if "average" in row: summary[key]["value_present"]=True
        print("INTERACTIONS:",json.dumps(summary,ensure_ascii=False))
        print("Qualification: une reponse observed signifie structure reconnue; not_found reste ambigu; aucun changement Cookidoo.")
        return 0 if history.get("status")=="observed" and all(result[k]["status"]=="observed" for k in ("personal_rating","community_rating")) and (not include_note or result["personal_note"]["status"]=="observed") else 1

if __name__=="__main__":
    raise SystemExit(asyncio.run(main()))
