"""Explicit local writes only. No account mutation; no private titles in default output."""
import argparse
import asyncio
import datetime as dt
import getpass
import json
import logging
from pathlib import Path
import aiohttp
from cookidoo_api import Cookidoo
from cookidoo_api.types import CookidooConfig,CookidooLocalizationConfig
from mcp_readonly import Reader
import family_memory as mem

async def sync(path,days):
    email=input("Courriel Cookidoo : ").strip()
    password=getpass.getpass("Mot de passe Cookidoo : ")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        api=Cookidoo(session,cfg=CookidooConfig(email=email,password=password,localization=CookidooLocalizationConfig(country_code="ca",language="fr-CA",url="https://cookidoo.ca/foundation/fr-CA")))
        del email,password
        await api.login()
        reader=Reader(api,session)
        today=dt.date.today()
        start=today-dt.timedelta(days=days)
        rows=[]
        for offset in range(0,days,30):
            anchor=start+dt.timedelta(days=offset)
            payload=await reader.calendar(anchor.isoformat(),min(30,days-offset))
            rows.extend(payload["days"])
        dates=[(start+dt.timedelta(days=i)).isoformat() for i in range(days)]
        print("CALENDRIER:",json.dumps(mem.import_calendar(path,{"days":rows},dates),ensure_ascii=False))
        history=await reader.history(100)
        print("HISTORIQUE:",json.dumps(mem.import_history(path,history),ensure_ascii=False))

def main():
    logging.disable(logging.CRITICAL)
    p=argparse.ArgumentParser()
    p.add_argument("--db",type=Path,default=mem.default_path())
    subs=p.add_subparsers(dest="command",required=True)
    subs.add_parser("init")
    subs.add_parser("status")
    subs.add_parser("verify")
    s=subs.add_parser("sync");s.add_argument("--days",type=int,choices=range(1,91),default=90,metavar="1..90")
    b=subs.add_parser("backup");b.add_argument("--output",type=Path)
    f=subs.add_parser("feedback");f.add_argument("day");f.add_argument("kind",choices=["official","created"]);f.add_argument("id");f.add_argument("title");f.add_argument("outcome",choices=["prepared","not_prepared"]);f.add_argument("--appreciation",type=int,choices=range(1,6))
    args=p.parse_args()
    try:
        if args.command=="init":
            print("BASE:",mem.initialize(args.db))
        elif args.command=="sync":
            mem.initialize(args.db)
            asyncio.run(sync(args.db,args.days))
        elif args.command=="status":
            print("MEMOIRE:",json.dumps(mem.summary(args.db),ensure_ascii=False))
        elif args.command=="verify":
            mem.verify(args.db);print("PASS: integrite SQLite et cles etrangeres")
        elif args.command=="backup":
            name="family-"+dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".sqlite3"
            target=args.output or args.db.parent/"backups"/name
            print("SAUVEGARDE VERIFIEE:",mem.backup(args.db,target))
        else:
            mem.record_feedback(args.db,args.day,{"kind":args.kind,"id":args.id,"title":args.title},args.outcome,args.appreciation)
            print("Retour familial enregistre")
        return 0
    except Exception as exc:
        print("Echec:",type(exc).__name__)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
