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
import historical_backfill as hist
import family_access as access
import family_catalog as catalog
import family_planner as planner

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

async def backfill_command(path,manifest,data,max_calls):
    email=input("Courriel Cookidoo : ").strip()
    password=getpass.getpass("Mot de passe Cookidoo : ")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        api=Cookidoo(session,cfg=CookidooConfig(email=email,password=password,localization=CookidooLocalizationConfig(country_code="ca",language="fr-CA",url="https://cookidoo.ca/foundation/fr-CA")))
        del email,password
        await api.login()
        result=await hist.backfill(path,api,manifest,data,max_calls=max_calls)
        print("COUVERTURE:",json.dumps(result,ensure_ascii=False))
        return 0 if result["complete"] else 1

async def catalog_command(args):
    email = input("Courriel Cookidoo : ").strip()
    password = getpass.getpass("Mot de passe Cookidoo : ")
    localization = CookidooLocalizationConfig(country_code="ca", language="fr-CA",
                                               url="https://cookidoo.ca/foundation/fr-CA")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        api = Cookidoo(session, cfg=CookidooConfig(email=email,password=password,localization=localization))
        del email, password
        await api.login()
        reader = Reader(api, session)
        if args.command == "collections-import":
            result = await catalog.import_collections(args.db, api, args.source, args.pages, args.restart)
        elif args.command == "enrich":
            result = await catalog.enrich(args.db, reader, args.limit)
        else:
            discovery = await reader.discovery(args.source, args.id, args.limit)
            result = {key: val for key, val in discovery.items() if key != "recipes"}
            result["recipe_count"] = len(discovery.get("recipes", []))
        print(json.dumps(result, ensure_ascii=False))
        return int(result.get("status") not in (None, "pending", "observed", "partial", "snapshot_unverified")
                   or bool(result.get("failed")))


def main():
    logging.disable(logging.CRITICAL)
    p=argparse.ArgumentParser()
    p.add_argument("--db",type=Path,default=mem.default_path())
    subs=p.add_subparsers(dest="command",required=True)
    subs.add_parser("init")
    subs.add_parser("status")
    subs.add_parser("verify")
    h=subs.add_parser("backfill");h.add_argument("--days",type=int,default=730);h.add_argument("--max-calls",type=int,default=110);h.add_argument("--end",type=dt.date.fromisoformat)
    subs.add_parser("backfill-status")
    subs.add_parser("backfill-reset")
    s=subs.add_parser("sync");s.add_argument("--days",type=int,choices=range(1,91),default=90,metavar="1..90")
    b=subs.add_parser("backup");b.add_argument("--output",type=Path)
    f=subs.add_parser("feedback");f.add_argument("day");f.add_argument("kind",choices=["official","created"]);f.add_argument("id");f.add_argument("title");f.add_argument("outcome",choices=["prepared","not_prepared"]);f.add_argument("--appreciation",type=int,choices=range(1,6))
    collections = subs.add_parser("collections-import")
    collections.add_argument("source", choices=catalog.SOURCES)
    collections.add_argument("--pages", type=int, choices=range(1,11), default=5)
    collections.add_argument("--restart", action="store_true")
    enrichment = subs.add_parser("enrich")
    enrichment.add_argument("--limit", type=int, choices=range(1,51), default=10)
    subs.add_parser("enrichment-status")
    discovery = subs.add_parser("discover")
    discovery.add_argument("source", choices=("recommendations","similar","bookmarks"))
    discovery.add_argument("--id")
    discovery.add_argument("--limit", type=int, choices=range(1,21), default=10)
    traits = subs.add_parser("recipe-traits")
    traits.add_argument("kind", choices=("official","created","unknown"))
    traits.add_argument("id")
    traits.add_argument("file", type=Path)
    account = subs.add_parser("account-set")
    account.add_argument("username")
    account.add_argument("role", choices=("admin","planner"))
    revoke = subs.add_parser("account-revoke")
    revoke.add_argument("username")
    revoke.add_argument("--delete", action="store_true")
    scenarios = subs.add_parser("scenarios")
    scenarios.add_argument("start")
    scenarios.add_argument("--days", type=int, default=7)
    args=p.parse_args()
    try:
        if args.command=="init":
            print("BASE:",mem.initialize(args.db))
        elif args.command=="sync":
            mem.initialize(args.db)
            asyncio.run(sync(args.db,args.days))
        elif args.command=="backfill":
            if not 1<=args.max_calls<=600:raise ValueError("Limite appels invalide")
            manifest,data=hist.prepare(args.db,args.days,args.end)
            print("SAUVEGARDE PREALABLE VERIFIEE:",data["backup"])
            print("PERIODE:",data["start"],data["end"])
            return asyncio.run(backfill_command(args.db,manifest,data,args.max_calls))
        elif args.command=="backfill-status":
            manifest=Path(args.db).resolve().with_name(Path(args.db).name+".backfill.json")
            data=json.loads(manifest.read_text(encoding="utf-8"))
            print("COUVERTURE:",json.dumps(hist.coverage(args.db,dt.date.fromisoformat(data["start"]),dt.date.fromisoformat(data["end"])),ensure_ascii=False))
            print("BLOCS:",json.dumps({k:sum(x["status"]==k for x in data["windows"].values()) for k in ("observed","empty_unverified","failed")}))
        elif args.command=="backfill-reset":
            print("SESSION ARCHIVEE:",hist.reset(args.db))
        elif args.command=="status":
            print("MEMOIRE:",json.dumps(mem.summary(args.db),ensure_ascii=False))
        elif args.command in ("collections-import","enrich","discover"):
            if args.command != "discover":
                mem.verify(args.db)
            return asyncio.run(catalog_command(args))
        elif args.command == "enrichment-status":
            print(json.dumps(catalog.detail_progress(args.db)))
        elif args.command == "recipe-traits":
            planner.save_traits(args.db, args.kind, args.id, json.loads(args.file.read_text(encoding="utf-8")))
            print("Métadonnées locales enregistrées.")
        elif args.command == "account-set":
            password = getpass.getpass("Nouveau mot de passe local : ")
            if password != getpass.getpass("Confirmer : "):
                raise ValueError("Confirmation différente")
            access.set_account(args.db, args.username, password, args.role)
            print("Compte enregistré. Anciennes sessions révoquées.")
        elif args.command == "account-revoke":
            access.revoke_user(args.db, args.username, args.delete)
            print("Sessions révoquées.")
        elif args.command == "scenarios":
            print(json.dumps(planner.generate(args.db, args.start, args.days), ensure_ascii=False))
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
    except KeyboardInterrupt:
        print("Interruption: les blocs valides sont conserves. Relancer la meme commande.")
        return 130
    except Exception as exc:
        print("Echec:",type(exc).__name__)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
