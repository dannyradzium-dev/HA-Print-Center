#!/usr/bin/env python3
"""Local 3D print ledger for Home Assistant. No external dependencies."""
import base64
import datetime as dt
import json
import math
from decimal import Decimal, ROUND_HALF_UP
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(os.environ.get("HA_PRINT_CENTER_CONFIG", "/config"))
DB = ROOT / "ha_print_center.sqlite3"
IMAGES = ROOT / "www" / "ha_print_center"

# Illustrative public defaults (EUR); change for your own workshop.
MACHINE_PER_HOUR = Decimal("0.25")
CARE_PER_HOUR = Decimal("0.35")
PREP_LOW = Decimal("2.00")
PREP_HIGH = Decimal("4.00")
PREP_THRESHOLD = Decimal("6.00")
PROFIT_FRACTION = Decimal("0.20")

def number(x):
    try:
        n = float(x)
        return n if math.isfinite(n) and n >= 0 else None
    except (ValueError, TypeError):
        return None

def clean(x, fallback=""):
    s = str(x or "").strip()
    return fallback if s.lower() in ("", "unknown", "unavailable", "none") else s[:200]

def rounded(x, digits=3):
    return round(x, digits) if x is not None else None

def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")

def connect():
    ROOT.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY, token TEXT NOT NULL, status TEXT NOT NULL, data TEXT NOT NULL)")
    conn.execute("CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status)")
    conn.execute("CREATE TABLE IF NOT EXISTS spools (id INTEGER PRIMARY KEY, name TEXT NOT NULL, material TEXT NOT NULL, color TEXT NOT NULL, grams REAL NOT NULL, price_kg REAL NOT NULL, slot INTEGER NOT NULL)")
    return conn

def spools(conn):
    keys = ("id", "name", "material", "color", "grams", "price_kg", "slot")
    return [dict(zip(keys, row)) for row in conn.execute(
        "SELECT id,name,material,color,grams,price_kg,slot FROM spools ORDER BY id")]

def spool_set(conn, payload):
    sid = number(payload.get("id"))
    grams = number(payload.get("grams"))
    price = number(payload.get("price_kg"))
    slot = number(payload.get("slot"))
    name = clean(payload.get("name"))
    if not name or sid is None or not sid.is_integer() or not 1 <= sid <= 99999 or grams is None or price is None or slot not in (0,1,2,3,4):
        raise ValueError("Invalid spool: provide ID, name, grams, price and slot")
    color = clean(payload.get("color"), "999999").lstrip("#").upper()
    if len(color) != 6 or not all(c in "0123456789ABCDEF" for c in color):
        raise ValueError("Color must have six hex digits")
    if slot:
        conn.execute("UPDATE spools SET slot=0 WHERE slot=? AND id<>?", (int(slot), int(sid)))
    conn.execute("INSERT INTO spools VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,material=excluded.material,color=excluded.color,grams=excluded.grams,price_kg=excluded.price_kg,slot=excluded.slot", (int(sid),name,clean(payload.get("material"),"PLA"),color,grams,price,int(slot)))
    return {"result":"saved","id":int(sid)}

def records(conn, where="", params=()):
    return [dict({"historical":False,"estimated_energy":None,"estimated_electricity":None,"filaments":[]}, **json.loads(data), id=i, status=status) for i, status, data in conn.execute(
        "SELECT id,status,data FROM jobs " + where + " ORDER BY id DESC", params)]

def save(conn, job, status):
    item = dict(job)
    i = item.pop("id")
    item.pop("status", None)
    conn.execute("UPDATE jobs SET status=?,data=? WHERE id=?", (status, json.dumps(item, ensure_ascii=False), i))

def money(x, digits=2):
    if x is None:
        return None
    return float(Decimal(str(x)).quantize(Decimal("0.000000001"), rounding=ROUND_HALF_UP).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))

def pricing(job, status):
    job["pricing_version"] = 2
    job["machine_h"] = float(MACHINE_PER_HOUR)
    job["markup"] = float(PROFIT_FRACTION * 100)
    h = number(job.get("hours"))
    mat = number(job.get("material"))
    elec = number(job.get("estimated_electricity") if job.get("historical") else job.get("electricity"))
    extras = number(job.get("extras"))
    job["machine"] = money(Decimal(str(h)) * MACHINE_PER_HOUR) if h is not None else None
    job["prep"] = float(PREP_LOW if Decimal(str(mat)) < PREP_THRESHOLD else PREP_HIGH) if mat is not None else None
    job["care"] = money(Decimal(str(h)) * CARE_PER_HOUR) if h is not None else None
    job["cost"] = job["profit"] = job["quote_raw"] = job["quote"] = job["margin"] = None
    if status != "fertig" or job.get("partial") or any(x is None for x in (h, mat, elec, extras)):
        return
    ek = sum(Decimal(str(money(x))) for x in (mat,elec,job["machine"]))
    profit = (ek * PROFIT_FRACTION).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
    raw = ek + Decimal(str(job["prep"])) + Decimal(str(job["care"])) + profit + Decimal(str(money(extras)))
    job["cost"] = float(ek)
    job["profit"] = float(profit)
    job["quote_raw"] = money(raw)
    job["quote"] = money(raw,0)
    # This is the calculated profit component, not turnover or actual profit.
    job["margin"] = float(profit)

def stamp(value):
    try:
        v=dt.datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return v.astimezone() if v.tzinfo else v.astimezone()
    except (ValueError,TypeError):
        return None

def same_or_refresh(conn, job, task, started, payload):
    oldstamp=stamp(job.get("printer_start")) or stamp(job.get("start"))
    newstamp=stamp(started)
    cur=stamp(now())
    # Running can be reported again during a pause or connection dropout.
    # A new independently identified print needs a later printer start close to now.
    confirmed_new=(task!="Unbekanntes Modell" and job["model"]!="Unbekanntes Modell" and newstamp and oldstamp and
        (newstamp-oldstamp).total_seconds()>300 and
        -60 <= (cur-newstamp).total_seconds() <= 180)
    if confirmed_new:
        return False
    if job["model"]=="Unbekanntes Modell" and task!="Unbekanntes Modell":
        job["model"]=task
        if job.get("plate")=="Unbekanntes Modell": job["plate"]=task
    if not stamp(job.get("printer_start")) and newstamp:
        job["printer_start"]=started
    grams=number(payload.get("grams"))
    if not job.get("planned_g") and grams:job["planned_g"]=grams
    save(conn,job,"running")
    return True

def start(conn, payload):
    task = clean(payload.get("model"), "Unbekanntes Modell")
    started = clean(payload.get("start"))
    # Startzeit des Druckers ist die Deduplizierungsbasis, nicht der HA-Ereigniszeitpunkt.
    token = (started + "|" + task) if started else ""
    active = records(conn, "WHERE status='running'")
    if active and same_or_refresh(conn,active[0],task,started,payload):
        return {"result":"existing", "id":active[0]["id"]}
    if token and conn.execute("SELECT id FROM jobs WHERE token=?", (token,)).fetchone():
        return {"result":"duplicate"}
    for old in active:
        old["end"] = now()
        old["partial"] = True
        old["note"] = "Druckende nicht empfangen."
        save(conn, old, "unvollstaendig")
    stamp = now()
    project = clean(payload.get("project"))
    job = {
        "token":token, "model":task, "start":stamp, "printer_start":started,
        "project":project, "project_confirmed":bool(project), "plate":clean(payload.get("plate"), task),
        "energy_base":number(payload.get("energy")), "tariff":number(payload.get("tariff")),
        "planned_g":number(payload.get("grams")), "price_kg":number(payload.get("price_kg")),
        "price_source":clean(payload.get("price_source"), "Nicht zugeordnet"),
        "material_mode":clean(payload.get("material_mode"), "Manuell"), "observed_slots":[], "material_ambiguous":False,
        "machine_h":float(MACHINE_PER_HOUR), "extras":number(payload.get("extras")),
        "markup":float(PROFIT_FRACTION * 100), "pricing_version":2,
        "partial": bool(payload.get("partial")) or number(payload.get("energy")) is None,
        "end":None, "hours":None, "energy":None, "electricity":None,
        "material":None, "machine":None, "cost":None, "quote":None, "margin":None
    }
    if job["material_mode"] == "Automatisch (einfarbig)":
        job["price_kg"]=None
        job["price_source"]="Automatik – warte auf aktiven AMS-Platz"
    next_id = conn.execute("SELECT COALESCE(MAX(id),0)+1 FROM jobs WHERE id>0").fetchone()[0]
    cursor = conn.execute("INSERT INTO jobs(id,token,status,data) VALUES(?,?, 'running', ?)", (next_id, token, json.dumps(job, ensure_ascii=False)))
    i = cursor.lastrowid
    IMAGES.mkdir(parents=True, exist_ok=True)
    return {"result":"new", "id":i}

AUTO_MODE = "Automatisch (einfarbig)"

def detect_ams(conn, payload):
    active=records(conn,"WHERE status='running'")
    if not active:return {"result":"no_start"}
    job=active[0]
    if job.get("material_mode")!=AUTO_MODE:return {"result":"manual"}
    model=clean(payload.get("model"))
    if not model or job["model"]=="Unbekanntes Modell" or model!=job["model"]:
        return {"result":"waiting_model"}
    current=stamp(payload.get("start"))
    original=stamp(job.get("printer_start"))
    if current and original and abs((current-original).total_seconds())>180:
        return {"result":"different_start"}
    entries=payload.get("slots",[])
    if not isinstance(entries,list):return {"result":"invalid"}
    before=json.dumps(job,sort_keys=True,ensure_ascii=False)
    seen={x["slot"]:x for x in job.get("observed_slots",[]) if x.get("slot") in (1,2,3,4)}
    for entry in entries:
        if not isinstance(entry,dict):continue
        slot=entry.get("slot")
        if type(slot) is not int or slot not in (1,2,3,4):continue
        sid=number(entry.get("spool_id"))
        sid=int(sid) if sid and sid.is_integer() else None
        price=number(entry.get("price_kg")) if sid else None
        color=clean(entry.get("color")).lstrip("#")[:6].upper()
        if len(color)!=6 or not all(c in "0123456789ABCDEF" for c in color):color="999999"
        item=dict(slot=slot,spool_id=sid,price_kg=price,type=clean(entry.get("type"),"Filament"),color=color)
        if slot not in seen:
            seen[slot]=item
        else:
            old=seen[slot]
            if old.get("spool_id") is not None and sid is not None and old["spool_id"]!=sid:
                job["material_ambiguous"]=True
            elif old.get("price_kg") is None and price is not None:
                seen[slot]=item
    job["observed_slots"]=list(sorted(seen.values(),key=lambda x:x["slot"]))
    if len(seen)>1 or job.get("material_ambiguous"):
        job["material_ambiguous"]=True
        job["price_kg"]=None
        job["price_source"]="Mehrere AMS-Plätze / Rollen erkannt – Mischpreis erforderlich"
        job["material_model_note"]="Keine Grammverteilung je AMS-Platz verfügbar."
    elif len(seen)==1:
        item=next(iter(seen.values()))
        job["price_kg"]=item.get("price_kg")
        job["price_source"]="Automatisch AMS "+str(item["slot"])
        if item.get("spool_id"):job["price_source"]+=" / ID "+str(item["spool_id"])
        if job["price_kg"] is None:job["price_source"]+=" – Preis fehlt"
    if json.dumps(job,sort_keys=True,ensure_ascii=False)!=before:
        save(conn,job,"running")
        return {"result":"updated","id":job["id"],"slots":list(seen)}
    return {"result":"unchanged","id":job["id"]}

def finish(conn, payload):
    active = records(conn, "WHERE status='running'")
    if not active:
        return {"result":"no_start"}
    job = active[0]
    model = clean(payload.get("model"))
    if model and job["model"] == "Unbekanntes Modell":
        job["model"] = model
        if job.get("plate") == "Unbekanntes Modell": job["plate"] = model
    elif model and job["model"] != model:
        return {"result":"different_model"}
    if payload.get("slots"):
        detect_ams(conn, payload)
        job = records(conn, "WHERE status='running'")[0]
    status = "fertig" if payload.get("status") == "finish" else "fehler"
    job["end"] = now()
    # The printer supplies elapsed time in hours. Fall back to measured wall time only for a complete session.
    hours = number(payload.get("hours"))
    if hours is None and not job["partial"]:
        hours = (dt.datetime.fromisoformat(job["end"]) - dt.datetime.fromisoformat(job["start"])).total_seconds() / 3600
    job["hours"] = rounded(hours)
    grams = number(payload.get("grams"))
    if grams is not None and grams > 0:
        job["planned_g"] = grams
    end = number(payload.get("energy"))
    base = job["energy_base"]
    energy = end - base if end is not None and base is not None and end >= base else None
    job["energy_end"] = end
    job["energy"] = rounded(energy, 4)
    job["electricity"] = rounded(energy * job["tariff"], 4) if energy is not None and job["tariff"] is not None else None
    job["partial"] = job["partial"] or energy is None
    # Planned grams are a material estimate even for finished prints. Never debit Spoolman.
    grams = job["planned_g"]
    price = job["price_kg"]
    job["material"] = rounded(grams * price / 1000, 4) if status == "fertig" and grams is not None and grams > 0 and price is not None else None
    if job.get("material_mode")==AUTO_MODE:
        items=job.get("observed_slots",[])
        if len(items)==1 and not job.get("material_ambiguous") and grams is not None and grams>0:
            it=items[0]
            job["filaments"]=[dict(type=it["type"],color=it["color"],ams=it["slot"],grams=grams)]
        elif job.get("material_ambiguous"):
            job["note"]="Mehrere AMS-Plätze erkannt; keine verlässliche Materialaufteilung, VK bleibt offen."
        elif not items:
            job["note"]="Kein aktiver AMS-Platz erkannt; Materialkosten fehlen."
    pricing(job,status)
    save(conn, job, status)
    return {"result":"finished","id":job["id"]}

def presented(job):
    item = {k:v for k,v in job.items() if k not in ("token","energy_base","printer_start")}
    item["image"] = None
    for ext in ("png","jpg","webp"):
        img = IMAGES / f'{job["id"]}.{ext}'
        if img.is_file() and img.stat().st_size > 0:
            item["image"] = f'/local/ha_print_center/{job["id"]}.{ext}'
            break
    return item

def stats(jobs):
    good = [j for j in jobs if j["status"] == "fertig"]
    return dict(count=len(jobs), finished=len(good), failed=sum(j["status"]=="fehler" for j in jobs),
                imported=sum(bool(j.get("historical")) for j in jobs),
                estimated_energy=rounded(sum(j.get("estimated_energy") or 0 for j in jobs),3),
                estimated_electricity=rounded(sum(j.get("estimated_electricity") or 0 for j in jobs),3),
                historical_cost=rounded(sum(j.get("cost") or 0 for j in jobs if j.get("historical")),2),
                incomplete=sum(j["status"]=="unvollstaendig" or j.get("partial",False) or j.get("cost") is None for j in jobs),
                **{k:rounded(sum(j.get(k) or 0 for j in jobs), 3) for k in ("hours","energy","electricity","cost")},
                grams=rounded(sum(j.get("planned_g") or 0 for j in good),1),
                quote=rounded(sum(j.get("quote") or 0 for j in good),2),
                margin=rounded(sum(j.get("margin") or 0 for j in good),2))

def grouped_quote(group):
    good=[j for j in group if j["status"]=="fertig"]
    if not good or len(good) != len(group) or any(j.get("cost") is None or j.get("material") is None or j.get("care") is None for j in good):return None
    ek=sum(Decimal(str(j["cost"])) for j in good)
    material=sum(Decimal(str(money(j["material"]))) for j in good)
    prep=PREP_LOW if material<PREP_THRESHOLD else PREP_HIGH
    care=sum(Decimal(str(j["care"])) for j in good)
    extra=sum(Decimal(str(money(j.get("extras") or 0))) for j in good)
    profit=(ek*PROFIT_FRACTION).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
    total=ek+prep+care+extra+profit
    return dict(cost=float(ek),prep=float(prep),care=float(care),profit=float(profit),raw=money(total),quote=money(total,0))

def project_confirmed(group):
    return all(j["status"] == "fertig" and not j.get("partial") for j in group)

def price_totals(groups, prefix=""):
    # Group VK attributed to the latest ended plate; one calculation per confirmed product.
    total=profit=0.0
    known=uncertain=0
    for group in groups:
        end=max((j.get("end") or "") for j in group)
        if not end.startswith(prefix):continue
        q=grouped_quote(group)
        if project_confirmed(group) and q is not None:
            total+=q["quote"];profit+=q["profit"];known+=1
        else:uncertain+=1
    return dict(project_quote=money(total),project_profit=money(profit),
                priced_units=known,open_units=uncertain)

def summary(conn):
    alljobs = records(conn)
    closed = sorted((j for j in alljobs if j["status"] != "running"),
                    key=lambda j:j.get("end") or "",reverse=True)
    active = next((presented(j) for j in alljobs if j["status"] == "running"), None)
    date = dt.date.today().isoformat()
    period = {k:stats([j for j in closed if (j.get("end") or "").startswith(p)]) for k,p in
              (("today",date),("month",date[:7]),("year",date[:4]))}
    period["all"] = stats(closed)
    groups = {}
    for j in closed:
        key = ("project",j["project"]) if j["project"] else ("single",j["id"])
        groups.setdefault(key, []).append(j)
    projects=[]
    for group in groups.values():
        members=[presented(j) for j in group]
        projects.append(dict(name=group[0]["project"] or group[0]["model"], standalone=not bool(group[0]["project"]),
                             stats=stats(group), grouped_quote=grouped_quote(group), confirmed=project_confirmed(group), plates=members[:20], plate_count=len(members),
                             image=next((x["image"] for x in members if x["image"]),None)))
    for key,prefix in (("today",date),("month",date[:7]),("year",date[:4]),("all","")):
        period[key].update(price_totals(groups.values(),prefix))
    return dict(count=len(closed), active=active, last=presented(closed[0]) if closed else None,
                recent=[presented(j) for j in closed[:25]], statistics=period, projects=projects[:15],
                project_count=len(projects), spools=spools(conn)[:100], spool_count=len(spools(conn)))


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "summary"
    with connect() as conn:
        if action == "summary":
            result = summary(conn)
        else:
            payload = json.loads(base64.b64decode(sys.argv[2]).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Invalid payload")
            conn.execute("BEGIN IMMEDIATE")
            result = {"start": start, "finish": finish, "detect_ams": detect_ams, "spool_set": spool_set}.get(action, lambda *_: None)(conn, payload)
            if result is None:
                raise ValueError("Unknown action")
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",",":")))

if __name__ == "__main__":
    main()

