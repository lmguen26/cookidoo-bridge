import sys, tempfile, threading, datetime as dt
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/"local"))
import unified_bridge as u, family_memory as m, family_calendar as cal
import family_planner as p, family_cooklang as cook
import family_needs as needs, family_supply as supply

with tempfile.TemporaryDirectory() as root:
 db=m.initialize(Path(root)/"demo.sqlite3")
 names=["Saumon rôti, citron et herbes","Poulet aux tomates et olives","Soupe de lentilles au cumin","Tacos aux haricots noirs","Pâtes aux champignons","Curry de légumes et pois chiches","Salade tiède de quinoa","Gratin de courge"]
 recipes=[{"kind":"official","id":f"r{i}","title":name} for i,name in enumerate(names,1)]
 with m.write(db) as c:
  for recipe in recipes:m.upsert_recipe(c,recipe)
 for i,ref in enumerate(recipes):
  p.save_traits(db,ref["kind"],ref["id"],{"category":"main","complete_meal":True,"minutes":25+i*3,"portions":4,"equipment":["Four"]})
 today=dt.date.today()
 day=today.isoformat()
 locked_day=(today+dt.timedelta(days=1)).isoformat()
 cal.edit(db,locked_day,cal.read(db,locked_day,locked_day)["days"][0]["etag"],None,None,True,preparations=[recipes[0]])
 past=(today-dt.timedelta(days=28)).isoformat()
 m.import_calendar(db,{"days":[{"date":past,"known":True,"entries":[recipes[0],recipes[1]]}]},[past])
 ingredient=needs.save_ingredient(db,{"name":"Farine","category":"Garde-manger","store":"Costco"})
 supply.save_stock(db,{"ingredient_id":ingredient,"mode":"pantry","level":"sufficient"})
 ingredient=needs.save_ingredient(db,{"name":"Saumon","category":"Poissons","unit":"g"})
 supply.save_stock(db,{"ingredient_id":ingredient,"mode":"frozen","quantity":500,"unit":"g","pieces":2})
 supply.save_item(db,{"start":day,"days":7,"name":"Citrons","store":"Maxi","override_quantity":3,"display_unit":"unités"})
 doc,=cook.ingest(db,[{"filename":"Salade.cook","content":"---\ntitle: Salade de pois chiches\nservings: 4\n---\nMélanger @pois chiches{400%g} et @citron{1}."}])
 cook.approval(db,{"id":doc["id"],"version":1,"revision":1,"reviewed":True})
 class Demo:
  connected=True
  def run(self,action,args):
   if action=="details": return {"recipe":next(r for r in recipes if r["id"]==args["id"]),"data":{}}
   if action=="search":return {"recipes":[dict(r,name=r["title"]) for r in recipes]}
   if action in ("collections","managed"):return {"items":[{"name":"Souper en famille","recipes":[dict(r,name=r["title"]) for r in recipes[:4]]}],"complete":True}
   if action=="created":return {"items":[]}
   if action=="week":
    d=dt.date.fromisoformat(args["date"]);a=d-dt.timedelta(days=(d.weekday()+1)%7)
    ds=[(a+dt.timedelta(days=i)).isoformat() for i in range(7)]
    return {"start":ds[0],"end":ds[-1],"complete":True,"days":[{"date":x,"known":True,"entries":[]} for x in ds]}
   return {}
 demo=Demo()
 with u.analytics.dashboard_server(db,"127.0.0.1",0,handler_factory=lambda port:u.handler(db,demo,port,"fixture")) as server:
  print(server.server_port,flush=True)
  threading.Thread(target=lambda:(sys.stdin.read(),server.shutdown()),daemon=True).start()
  server.serve_forever()
