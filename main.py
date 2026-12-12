#!/usr/bin/env python3
"""
SkillForge - Personal Skill Growth Tracker
Terminal application with JSON persistence. Python 3.9+, standard library only.
"""
from __future__ import annotations
import csv
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import shutil
import sys
import uuid
from collections import defaultdict
from datetime import datetime, date, timedelta
from pathlib import Path
from urllib.parse import urlparse

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
EXPORT_DIR = APP_DIR / "exports"
DB_PATH = DATA_DIR / "skillforge.json"
ALPHA = 15.0
BETA = 0.50
LAMBDA = 0.015
INTENSITY = {
    "HANDS_ON_PROJECT": 1.5,
    "DEBUGGING": 1.3,
    "CODE_KATA": 1.1,
    "THEORY_READING": 0.8,
}
TIERS = [
    (0, 25, "Beginner"),
    (26, 60, "Intermediate"),
    (61, 85, "Advanced"),
    (86, 100, "Expert"),
]
DEFAULT_DB = {
    "schema_version": 1,
    "users": [],
    "domains": [],
    "categories": [],
    "skills": [],
    "micro_competencies": [],
    "milestones": [],
    "activities": [],
    "notifications": [],
    "audit_log": [],
}

def now_iso():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")

def uid():
    return str(uuid.uuid4())

def prompt(label, default=None):
    suffix = f" [{default}]" if default not in (None, "") else ""
    value = input(f"{label}{suffix}: ").strip()
    return value if value else (str(default) if default is not None else "")

def pause():
    input("\nPress Enter to continue...")

def line():
    print("-" * 72)

def title(text):
    print("\n" + "=" * 72)
    print(f"  {text}")
    print("=" * 72)

def yes_no(label, default=False):
    d = "Y/n" if default else "y/N"
    v = input(f"{label} ({d}): ").strip().lower()
    return default if not v else v in ("y", "yes")

def parse_float(value, label, minimum=None, maximum=None):
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number.")
    if minimum is not None and n < minimum:
        raise ValueError(f"{label} must be at least {minimum}.")
    if maximum is not None and n > maximum:
        raise ValueError(f"{label} must be at most {maximum}.")
    return n

def valid_url(value):
    if not value:
        return True
    p = urlparse(value)
    return p.scheme in ("http", "https") and bool(p.netloc)

def password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return {"salt": salt.hex(), "hash": digest.hex(), "algorithm": "scrypt"}

def verify_password(password, record):
    try:
        salt = bytes.fromhex(record["salt"])
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1).hex()
        return hmac.compare_digest(actual, record["hash"])
    except (KeyError, ValueError, TypeError):
        return False

class Store:
    def __init__(self, path=DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.data = json.loads(json.dumps(DEFAULT_DB))
            self.save()
        else:
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
                for key, value in DEFAULT_DB.items():
                    self.data.setdefault(key, json.loads(json.dumps(value)))
            except (json.JSONDecodeError, OSError) as exc:
                raise RuntimeError(f"Cannot read JSON database {self.path}: {exc}")
    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.path)
    def rows(self, table, user_id=None):
        items = self.data[table]
        if user_id is None:
            return items
        return [x for x in items if x.get("user_id") == user_id]
    def add(self, table, record):
        self.data[table].append(record)
        self.save()
        return record
    def get(self, table, record_id, user_id):
        return next((x for x in self.data[table]
                     if x.get("id") == record_id and x.get("user_id") == user_id), None)
    def update(self, table, record_id, user_id, changes):
        item = self.get(table, record_id, user_id)
        if not item:
            return False
        item.update(changes)
        item["updated_at"] = now_iso()
        self.save()
        return True
    def delete(self, table, record_id, user_id):
        before = len(self.data[table])
        self.data[table] = [x for x in self.data[table]
                            if not (x.get("id") == record_id and x.get("user_id") == user_id)]
        if len(self.data[table]) != before:
            self.save()
            return True
        return False

def tier_for(score):
    score = max(0, min(100, score))
    for low, high, name in TIERS:
        if low <= score <= high:
            return name
    return "Expert"

def skill_score(store, skill, user_id, as_of=None):
    as_of = as_of or datetime.now().astimezone()
    acts = [a for a in store.rows("activities", user_id) if a.get("skill_id") == skill["id"]]
    milestones = [m for m in store.rows("milestones", user_id)
                  if m.get("skill_id") == skill["id"] and m.get("status") == "COMPLETED"]
    effective_hours = sum(
        (float(a.get("duration_ms", 0)) / 3_600_000) * INTENSITY.get(a.get("activity_type"), 1.0)
        for a in acts
    )
    weight_sum = sum(float(m.get("weight", 0)) for m in milestones)
    last = None
    for a in acts:
        try:
            dt = datetime.fromisoformat(a["end_at"])
            if last is None or dt > last:
                last = dt
        except (ValueError, KeyError, TypeError):
            pass
    if last is None:
        decay_days = 0
        raw = 0.0
    else:
        if last.tzinfo is None:
            last = last.astimezone()
        decay_days = max(0, (as_of - last).total_seconds() / 86400)
        raw = ALPHA * math.log2(effective_hours + 1) + BETA * weight_sum
    score = min(100.0, raw * math.exp(-LAMBDA * decay_days))
    return {
        "score": round(score, 2),
        "tier": tier_for(score),
        "effective_hours": round(effective_hours, 2),
        "milestone_weight": round(weight_sum, 2),
        "decay_days": round(decay_days, 1),
        "last_practice": last.isoformat(timespec="minutes") if last else None,
    }

def user_skills(store, user_id):
    return store.rows("skills", user_id)

def analytics(store, user_id):
    activities = store.rows("activities", user_id)
    today = date.today()
    week_start = today - timedelta(days=6)
    total_ms = sum(int(a.get("duration_ms", 0)) for a in activities)
    week_ms = 0
    days = set()
    for a in activities:
        try:
            d = datetime.fromisoformat(a["start_at"]).date()
            days.add(d)
            if d >= week_start and d <= today:
                week_ms += int(a.get("duration_ms", 0))
        except (ValueError, KeyError, TypeError):
            continue
    streak = 0
    cursor = today if today in days else today - timedelta(days=1)
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    completed = [m for m in store.rows("milestones", user_id) if m.get("status") == "COMPLETED"]
    pending = [m for m in store.rows("milestones", user_id) if m.get("status") != "COMPLETED"]
    skill_scores = [skill_score(store, s, user_id)["score"] for s in user_skills(store, user_id)]
    avg_score = sum(skill_scores) / len(skill_scores) if skill_scores else 0
    return {
        "total_hours": total_ms / 3_600_000,
        "week_hours": week_ms / 3_600_000,
        "streak": streak,
        "active_days": len(days),
        "completed_milestones": len(completed),
        "pending_milestones": len(pending),
        "average_score": avg_score,
        "activity_count": len(activities),
    }

def estimate_target(store, skill, user_id, target=86):
    stats = skill_score(store, skill, user_id)
    acts = store.rows("activities", user_id)
    cutoff = datetime.now().astimezone() - timedelta(days=28)
    recent_hours = 0.0
    for a in acts:
        if a.get("skill_id") != skill["id"]:
            continue
        try:
            if datetime.fromisoformat(a["start_at"]) >= cutoff:
                recent_hours += int(a.get("duration_ms", 0)) / 3_600_000
        except (ValueError, KeyError):
            pass
    weekly = recent_hours / 4
    gap = max(0, target - stats["score"])
    if gap == 0:
        return "Target already reached"
    if weekly <= 0:
        return "Insufficient recent activity to estimate"
    # A transparent planning estimate based on the recent weekly pace.
    required_hours = max(0, (2 ** (target / ALPHA) - 1) - stats["effective_hours"])
    weeks = required_hours / weekly
    if weeks > 520:
        return "More than 10 years at current pace"
    return f"Approximately {max(1, math.ceil(weeks))} week(s) at {weekly:.1f} h/week (rough estimate)"

class SkillForge:
    def __init__(self):
        self.store = Store()
        self.user = None
    @property
    def user_id(self):
        return self.user["id"]
    def register(self):
        title("CREATE SKILLFORGE ACCOUNT")
        name = prompt("Full name")
        username = prompt("Username").lower()
        email = prompt("Email").lower()
        password = prompt("Password (minimum 8 characters)")
        if not name or not re.fullmatch(r"[a-z0-9_.-]{3,30}", username):
            print("Enter a name and a username of 3–30 letters/numbers/._-")
            return
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            print("Enter a valid email address.")
            return
        if len(password) < 8:
            print("Password must contain at least 8 characters.")
            return
        if any(u["username"] == username or u["email"] == email for u in self.store.rows("users")):
            print("Username or email is already registered.")
            return
        role = "admin" if not self.store.data["users"] else "learner"
        user = {
            "id": uid(), "full_name": name, "username": username, "email": email,
            "password": password_hash(password), "role": role,
            "created_at": now_iso(), "updated_at": now_iso(),
            "profile": {"headline": "", "bio": "", "learning_goal": "", "weekly_target_hours": 10}
        }
        self.store.add("users", user)
        print(f"Account created. Assigned role: {role}. You can now log in.")
    def login(self):
        title("LOGIN")
        ident = prompt("Username or email").lower()
        password = prompt("Password")
        found = next((u for u in self.store.rows("users")
                      if u["username"] == ident or u["email"] == ident), None)
        if not found or not verify_password(password, found.get("password", {})):
            print("Invalid username/email or password.")
            return False
        self.user = found
        self.store.add("audit_log", {"id": uid(), "user_id": found["id"], "event": "LOGIN",
                                     "timestamp": now_iso(), "details": "Successful login"})
        print(f"Welcome, {found['full_name']}!")
        return True
    def logout(self):
        self.store.add("audit_log", {"id": uid(), "user_id": self.user_id,
                                     "event": "LOGOUT", "timestamp": now_iso(), "details": "User logout"})
        self.user = None
    def dashboard(self):
        title("SKILLFORGE DASHBOARD")
        s = analytics(self.store, self.user_id)
        print(f"Welcome back, {self.user['full_name']} ({self.user['role']})")
        line()
        print(f"Total deliberate practice : {s['total_hours']:.2f} hours")
        print(f"Study time - last 7 days  : {s['week_hours']:.2f} hours")
        print(f"Current learning streak  : {s['streak']} day(s)")
        print(f"Average proficiency      : {s['average_score']:.2f}%")
        print(f"Milestones completed     : {s['completed_milestones']}")
        print(f"Milestones pending       : {s['pending_milestones']}")
        print(f"Activity sessions        : {s['activity_count']}")
        line()
        self.show_alerts()
        print("\nSkill snapshot:")
        for sk in user_skills(self.store, self.user_id)[:8]:
            p = skill_score(self.store, sk, self.user_id)
            print(f"  • {sk['name']}: {p['score']:.1f}% ({p['tier']})")
    def profile_menu(self):
        while True:
            title("USER PROFILE")
            p = self.user.get("profile", {})
            print(f"Name: {self.user['full_name']} | Username: {self.user['username']}")
            print(f"Email: {self.user['email']} | Role: {self.user['role']}")
            print(f"Headline: {p.get('headline','')}")
            print(f"Bio: {p.get('bio','')}")
            print(f"Learning goal: {p.get('learning_goal','')}")
            print(f"Weekly target: {p.get('weekly_target_hours',10)} hours")
            print("1. Update profile  2. Change password  0. Back")
            c = prompt("Choose")
            if c == "0": return
            if c == "1":
                self.user["full_name"] = prompt("Full name", self.user["full_name"])
                p["headline"] = prompt("Headline", p.get("headline", ""))
                p["bio"] = prompt("Bio", p.get("bio", ""))
                p["learning_goal"] = prompt("Learning goal", p.get("learning_goal", ""))
                try:
                    p["weekly_target_hours"] = parse_float(prompt("Weekly target hours", p.get("weekly_target_hours",10)), "Weekly target", 0, 168)
                except ValueError as e:
                    print(e); continue
                self.user["profile"] = p
                self.user["updated_at"] = now_iso()
                self.store.save()
                print("Profile updated.")
            elif c == "2":
                old = prompt("Current password")
                if not verify_password(old, self.user["password"]):
                    print("Current password is incorrect."); continue
                new = prompt("New password (minimum 8 characters)")
                if len(new) < 8:
                    print("Password must contain at least 8 characters."); continue
                self.user["password"] = password_hash(new)
                self.store.save()
                print("Password changed.")
    def taxonomy_menu(self):
        while True:
            title("SKILL TAXONOMY & CATALOG")
            print("1. Add domain  2. Add category  3. Add skill")
            print("4. Add micro-competency  5. List taxonomy")
            print("6. Add learning material to a skill  7. Delete taxonomy item  0. Back")
            c = prompt("Choose")
            if c == "0": return
            if c == "1":
                name = prompt("Domain name"); desc = prompt("Description")
                if name: self.store.add("domains", {"id":uid(),"user_id":self.user_id,"name":name,"description":desc,"created_at":now_iso()})
            elif c == "2":
                domains = self.store.rows("domains", self.user_id)
                self.list_simple(domains, "Domains")
                parent = prompt("Domain ID")
                if not self.store.get("domains", parent, self.user_id): print("Invalid domain."); continue
                name = prompt("Category name"); desc = prompt("Description")
                if name: self.store.add("categories", {"id":uid(),"user_id":self.user_id,"domain_id":parent,"name":name,"description":desc,"created_at":now_iso()})
            elif c == "3":
                self.list_simple(self.store.rows("categories", self.user_id), "Categories")
                cat = prompt("Category ID")
                if not self.store.get("categories", cat, self.user_id): print("Invalid category."); continue
                name = prompt("Skill name"); desc = prompt("Skill description")
                target = prompt("Target proficiency (0-100)", "86")
                try: target = parse_float(target, "Target", 0, 100)
                except ValueError as e: print(e); continue
                deps = [x.strip() for x in prompt("Dependency skill IDs (comma separated, optional)").split(",") if x.strip()]
                if any(not self.store.get("skills", x, self.user_id) for x in deps):
                    print("One or more dependency skill IDs are invalid."); continue
                if name:
                    self.store.add("skills", {"id":uid(),"user_id":self.user_id,"category_id":cat,"name":name,
                        "description":desc,"target_score":target,"dependencies":deps,"learning_materials":[],
                        "created_at":now_iso(),"updated_at":now_iso()})
                    print("Skill added.")
            elif c == "4":
                self.list_simple(self.store.rows("skills", self.user_id), "Skills")
                sk = prompt("Parent skill ID")
                if not self.store.get("skills", sk, self.user_id): print("Invalid skill."); continue
                name = prompt("Micro-competency name"); desc = prompt("Description")
                if name: self.store.add("micro_competencies", {"id":uid(),"user_id":self.user_id,"skill_id":sk,
                    "name":name,"description":desc,"created_at":now_iso()})
            elif c == "5": self.print_taxonomy()
            elif c == "6":
                self.list_simple(self.store.rows("skills", self.user_id), "Skills")
                sk = prompt("Skill ID"); skill = self.store.get("skills", sk, self.user_id)
                if not skill: print("Invalid skill."); continue
                label = prompt("Resource title"); url = prompt("Resource URL")
                if not label or not valid_url(url): print("A title and valid http(s) URL are required."); continue
                skill.setdefault("learning_materials", []).append({"title":label,"url":url,"added_at":now_iso()})
                self.store.save(); print("Learning resource saved.")
            elif c == "7":
                self.print_taxonomy()
                table = prompt("Delete type (domain/category/skill/micro)")
                rid = prompt("Record ID")
                mapping = {"domain":"domains","category":"categories","skill":"skills","micro":"micro_competencies"}
                if table not in mapping: print("Invalid type."); continue
                if table == "domain":
                    cat_ids = [x["id"] for x in self.store.rows("categories",self.user_id) if x["domain_id"] == rid]
                    skill_ids = [x["id"] for x in self.store.rows("skills",self.user_id) if x["category_id"] in cat_ids]
                    for sk in skill_ids: self.store.delete("skills",sk,self.user_id)
                    for cat in cat_ids: self.store.delete("categories",cat,self.user_id)
                if table == "category":
                    skill_ids = [x["id"] for x in self.store.rows("skills",self.user_id) if x["category_id"] == rid]
                    for sk in skill_ids: self.store.delete("skills",sk,self.user_id)
                if table == "skill":
                    for t in ("activities","milestones","micro_competencies"):
                        for x in list(self.store.rows(t,self.user_id)):
                            if x.get("skill_id") == rid: self.store.delete(t,x["id"],self.user_id)
                print("Deleted." if self.store.delete(mapping[table],rid,self.user_id) else "Record not found.")
    def list_simple(self, items, label):
        print(f"\n{label}:")
        if not items: print("  (none)")
        for x in items: print(f"  {x['id']} | {x.get('name','')}")
    def print_taxonomy(self):
        title("YOUR SKILL TAXONOMY")
        for d in self.store.rows("domains", self.user_id):
            print(f"\nDOMAIN: {d['name']} [{d['id']}]")
            for c in [x for x in self.store.rows("categories",self.user_id) if x["domain_id"] == d["id"]]:
                print(f"  CATEGORY: {c['name']} [{c['id']}]")
                for s in [x for x in user_skills(self.store,self.user_id) if x["category_id"] == c["id"]]:
                    p = skill_score(self.store,s,self.user_id)
                    print(f"    SKILL: {s['name']} [{s['id']}] - {p['score']}% / {p['tier']}")
                    for m in [x for x in self.store.rows("micro_competencies",self.user_id) if x["skill_id"] == s["id"]]:
                        print(f"      MICRO: {m['name']} [{m['id']}]")
    def skills_menu(self):
        while True:
            title("SKILL CATALOG & PROFICIENCY MATRIX")
            self.print_taxonomy()
            print("\n1. View skill details  2. Update skill  3. Back")
            c = prompt("Choose")
            if c == "3" or c == "": return
            if c == "1":
                sk = self.store.get("skills",prompt("Skill ID"),self.user_id)
                if not sk: print("Skill not found."); continue
                p = skill_score(self.store,sk,self.user_id)
                print(json.dumps({"skill":sk,"mastery":p},indent=2))
            elif c == "2":
                sk = self.store.get("skills",prompt("Skill ID"),self.user_id)
                if not sk: print("Skill not found."); continue
                sk["name"] = prompt("Skill name",sk["name"])
                sk["description"] = prompt("Description",sk.get("description",""))
                try: sk["target_score"] = parse_float(prompt("Target score",sk.get("target_score",86)),"Target",0,100)
                except ValueError as e: print(e); continue
                sk["updated_at"] = now_iso(); self.store.save(); print("Skill updated.")
    def milestones_menu(self):
        while True:
            title("MILESTONE & TARGET MANAGEMENT")
            print("1. Create milestone  2. List milestones  3. Complete/verify milestone")
            print("4. Update milestone  5. Delete milestone  0. Back")
            c = prompt("Choose")
            if c == "0": return
            if c == "1":
                self.list_simple(user_skills(self.store,self.user_id),"Skills")
                sk = prompt("Skill ID")
                if not self.store.get("skills",sk,self.user_id): print("Invalid skill."); continue
                name = prompt("Milestone title"); desc = prompt("Acceptance/verification criteria")
                due = prompt("Target date YYYY-MM-DD")
                try: datetime.strptime(due,"%Y-%m-%d")
                except ValueError: print("Invalid date."); continue
                try: weight = parse_float(prompt("Competency weight (0-100)"),"Weight",0,100)
                except ValueError as e: print(e); continue
                self.store.add("milestones",{"id":uid(),"user_id":self.user_id,"skill_id":sk,"title":name,
                    "description":desc,"due_date":due,"weight":weight,"status":"PENDING",
                    "artifact_url":"","completed_at":None,"created_at":now_iso(),"updated_at":now_iso()})
                print("Milestone created.")
            elif c == "2": self.print_milestones()
            elif c == "3":
                self.print_milestones(); mid = prompt("Milestone ID")
                m = self.store.get("milestones",mid,self.user_id)
                if not m: print("Milestone not found."); continue
                print("Criteria:",m["description"])
                if not yes_no("Have you satisfied the acceptance criteria and verified the deliverable?"): continue
                url = prompt("Verification artifact URL (GitHub/paper/project; optional)")
                if not valid_url(url): print("Invalid URL."); continue
                self.store.update("milestones",mid,self.user_id,{"status":"COMPLETED","artifact_url":url,"completed_at":now_iso()})
                self.store.add("audit_log",{"id":uid(),"user_id":self.user_id,"event":"MILESTONE_COMPLETED",
                    "timestamp":now_iso(),"details":mid})
                print("Milestone verified and completed.")
            elif c == "4":
                self.print_milestones(); m = self.store.get("milestones",prompt("Milestone ID"),self.user_id)
                if not m: print("Milestone not found."); continue
                m["title"] = prompt("Title",m["title"])
                m["description"] = prompt("Criteria",m["description"])
                try: m["weight"] = parse_float(prompt("Weight",m["weight"]),"Weight",0,100)
                except ValueError as e: print(e); continue
                due = prompt("Due date YYYY-MM-DD",m["due_date"])
                try: datetime.strptime(due,"%Y-%m-%d")
                except ValueError: print("Invalid date."); continue
                m["due_date"] = due; m["updated_at"] = now_iso(); self.store.save()
                print("Milestone updated.")
            elif c == "5":
                self.print_milestones(); mid = prompt("Milestone ID")
                print("Deleted." if self.store.delete("milestones",mid,self.user_id) else "Not found.")
    def print_milestones(self):
        items = self.store.rows("milestones",self.user_id)
        if not items: print("No milestones created.")
        for m in sorted(items,key=lambda x:x.get("due_date","")):
            sk = self.store.get("skills",m["skill_id"],self.user_id)
            print(f"{m['id']} | {m['title']} | {sk['name'] if sk else 'Unknown skill'} | "
                  f"{m['status']} | due {m['due_date']} | weight {m['weight']} | artifact {m.get('artifact_url','-')}")
    def activity_menu(self):
        while True:
            title("ACTIVITY LOGGING & BOOKING")
            print("1. Log completed session  2. List activity history  3. Delete activity  0. Back")
            c = prompt("Choose")
            if c == "0": return
            if c == "1":
                self.list_simple(user_skills(self.store,self.user_id),"Skills")
                sk = prompt("Skill ID")
                if not self.store.get("skills",sk,self.user_id): print("Invalid skill."); continue
                print("Activity types:",", ".join(INTENSITY))
                kind = prompt("Activity type").upper()
                if kind not in INTENSITY: print("Choose one of the listed activity types."); continue
                start = prompt("Start timestamp ISO format (blank = now)")
                try:
                    start_dt = datetime.fromisoformat(start) if start else datetime.now().astimezone()
                    duration = parse_float(prompt("Duration in minutes"),"Duration",0.01,100000)
                    end_dt = start_dt + timedelta(minutes=duration)
                except ValueError as e: print(f"Invalid time/duration: {e}"); continue
                reflection = prompt("Reflection / learning notes")
                url = prompt("Source or artifact URL (optional)")
                if not valid_url(url): print("URL must begin with http:// or https://."); continue
                rec = {"id":uid(),"user_id":self.user_id,"skill_id":sk,"activity_type":kind,
                    "start_at":start_dt.isoformat(timespec="milliseconds"),
                    "end_at":end_dt.isoformat(timespec="milliseconds"),
                    "duration_ms":int((end_dt-start_dt).total_seconds()*1000),
                    "reflection":reflection,"source_url":url,"created_at":now_iso()}
                self.store.add("activities",rec)
                self.store.add("audit_log",{"id":uid(),"user_id":self.user_id,"event":"ACTIVITY_LOGGED",
                    "timestamp":now_iso(),"details":rec["id"]})
                print(f"Session saved: {rec['duration_ms']} milliseconds.")
            elif c == "2":
                acts = sorted(self.store.rows("activities",self.user_id),key=lambda x:x["start_at"],reverse=True)
                if not acts: print("No activities recorded.")
                for a in acts:
                    sk = self.store.get("skills",a["skill_id"],self.user_id)
                    print(f"{a['id']} | {a['start_at']} | {sk['name'] if sk else 'Unknown'} | "
                          f"{a['activity_type']} | {a['duration_ms']/60000:.1f} min | {a.get('source_url','')}")
                    if a.get("reflection"): print("   Notes:",a["reflection"])
            elif c == "3":
                mid = prompt("Activity ID")
                print("Deleted." if self.store.delete("activities",mid,self.user_id) else "Not found.")
    def analytics_menu(self):
        while True:
            title("VISUAL ANALYTICS & COMPETENCY ENGINE")
            print("1. Skill proficiency matrix  2. Learning velocity & streak")
            print("3. Time-to-mastery forecast  4. Milestone burn-up  0. Back")
            c = prompt("Choose")
            if c == "0": return
            if c == "1":
                print(f"{'SKILL':28} {'SCORE':>8} {'TIER':16} {'HOURS':>8} {'DECAY DAYS':>11}")
                line()
                for sk in user_skills(self.store,self.user_id):
                    p=skill_score(self.store,sk,self.user_id)
                    print(f"{sk['name'][:28]:28} {p['score']:7.2f}% {p['tier']:16} {p['effective_hours']:8.2f} {p['decay_days']:11.1f}")
            elif c == "2":
                s=analytics(self.store,self.user_id)
                print(f"Last 7 days: {s['week_hours']:.2f} study hours")
                print(f"Current streak: {s['streak']} day(s); all-time active days: {s['active_days']}")
                print(f"Completed milestones: {s['completed_milestones']}")
                target=self.user.get("profile",{}).get("weekly_target_hours",10)
                print(f"Weekly target: {target} hours | ", end="")
                print("ON TRACK" if s["week_hours"] >= target else f"{target-s['week_hours']:.2f} hours remaining")
            elif c == "3":
                self.list_simple(user_skills(self.store,self.user_id),"Skills")
                sk=self.store.get("skills",prompt("Skill ID"),self.user_id)
                if not sk: print("Skill not found."); continue
                target=parse_float(prompt("Target score",sk.get("target_score",86)),"Target",0,100)
                print(estimate_target(self.store,sk,self.user_id,target))
            elif c == "4":
                ms=self.store.rows("milestones",self.user_id)
                total=sum(float(m["weight"]) for m in ms)
                done=sum(float(m["weight"]) for m in ms if m["status"]=="COMPLETED")
                pct=(done/total*100) if total else 0
                print(f"Milestone burn-up: {done:.1f}/{total:.1f} weighted points ({pct:.1f}%)")
                print(f"Completed: {sum(m['status']=='COMPLETED' for m in ms)} / {len(ms)}")
    def show_alerts(self):
        today=date.today()
        alerts=[]
        for m in self.store.rows("milestones",self.user_id):
            if m["status"] == "COMPLETED": continue
            due=date.fromisoformat(m["due_date"])
            days=(due-today).days
            if days < 0: alerts.append(f"OVERDUE: {m['title']} ({abs(days)} day(s) late)")
            elif days <= 7: alerts.append(f"DEADLINE: {m['title']} due in {days} day(s)")
        acts=self.store.rows("activities",self.user_id)
        if acts:
            latest=max(datetime.fromisoformat(a["end_at"]) for a in acts)
            if latest.tzinfo is None: latest=latest.astimezone()
            inactive=(datetime.now().astimezone()-latest).days
            if inactive >= 3: alerts.append(f"STREAK WARNING: no practice logged for {inactive} days.")
        else:
            alerts.append("GET STARTED: Log your first deliberate practice session.")
        target=self.user.get("profile",{}).get("weekly_target_hours",10)
        stats=analytics(self.store,self.user_id)
        if stats["week_hours"] < target and (date.today().weekday() >= 4):
            alerts.append(f"WEEKLY TARGET: {target-stats['week_hours']:.1f} hour(s) remaining this week.")
        print("AUTOMATED ALERTS:")
        if alerts:
            for a in alerts: print("  !",a)
        else: print("  No active alerts. Keep up the good work!")
        # Persist generated alerts, avoiding repeated duplicates on each dashboard load.
        existing={(x.get("message"),x.get("date")) for x in self.store.rows("notifications",self.user_id)}
        for message in alerts:
            if (message,today.isoformat()) not in existing:
                self.store.add("notifications",{"id":uid(),"user_id":self.user_id,"message":message,
                    "date":today.isoformat(),"created_at":now_iso(),"read":False})
    def reports_menu(self):
        while True:
            title("REPORTING & EXPORT")
            print("1. View progress transcript  2. Export JSON backup")
            print("3. Export CSV activity report  4. Export text portfolio report  0. Back")
            c=prompt("Choose")
            if c=="0": return
            EXPORT_DIR.mkdir(exist_ok=True)
            stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
            if c=="1": self.print_transcript()
            elif c=="2":
                path=EXPORT_DIR/f"skillforge_backup_{stamp}.json"
                payload={k:[x for x in v if x.get("user_id")==self.user_id] if isinstance(v,list) else v
                         for k,v in self.store.data.items()}
                path.write_text(json.dumps(payload,indent=2,ensure_ascii=False),encoding="utf-8")
                print(f"Exported: {path}")
            elif c=="3":
                path=EXPORT_DIR/f"activity_report_{stamp}.csv"
                with path.open("w",newline="",encoding="utf-8") as f:
                    w=csv.writer(f); w.writerow(["activity_id","skill","type","start_at","end_at","duration_ms","reflection","source_url"])
                    for a in self.store.rows("activities",self.user_id):
                        sk=self.store.get("skills",a["skill_id"],self.user_id)
                        w.writerow([a["id"],sk["name"] if sk else "",a["activity_type"],a["start_at"],a["end_at"],a["duration_ms"],a.get("reflection",""),a.get("source_url","")])
                print(f"Exported: {path}")
            elif c=="4":
                path=EXPORT_DIR/f"skillforge_portfolio_{stamp}.txt"
                old=sys.stdout
                with path.open("w",encoding="utf-8") as f:
                    sys.stdout=f; self.print_transcript(); sys.stdout=old
                print(f"Exported: {path}")
    def print_transcript(self):
        stats=analytics(self.store,self.user_id)
        print("\nSKILLFORGE - PERSONAL SKILL GROWTH TRANSCRIPT")
        line()
        print(f"Learner: {self.user['full_name']} | Username: {self.user['username']}")
        print(f"Generated: {now_iso()}")
        print(f"Total practice: {stats['total_hours']:.2f} hours | Weekly: {stats['week_hours']:.2f} hours")
        print(f"Current streak: {stats['streak']} day(s) | Average proficiency: {stats['average_score']:.2f}%")
        print("\nSKILL PROFICIENCY")
        for sk in user_skills(self.store,self.user_id):
            p=skill_score(self.store,sk,self.user_id)
            print(f"- {sk['name']}: {p['score']}% ({p['tier']}); effective practice {p['effective_hours']} h")
        print("\nMILESTONES")
        for m in self.store.rows("milestones",self.user_id):
            print(f"- {m['title']} [{m['status']}] due {m['due_date']} weight {m['weight']} artifact {m.get('artifact_url','')}")
        print("\nVERIFIED ARTIFACTS")
        for m in self.store.rows("milestones",self.user_id):
            if m.get("status")=="COMPLETED" and m.get("artifact_url"):
                print(f"- {m['title']}: {m['artifact_url']}")
        print("\nACTIVITY SUMMARY")
        for a in self.store.rows("activities",self.user_id):
            sk=self.store.get("skills",a["skill_id"],self.user_id)
            print(f"- {a['start_at']} | {sk['name'] if sk else ''} | {a['activity_type']} | {a['duration_ms']/3600000:.2f} h")
    def notifications_menu(self):
        title("NOTIFICATIONS & REMINDERS")
        self.show_alerts()
        items=sorted(self.store.rows("notifications",self.user_id),key=lambda x:x["created_at"],reverse=True)
        print("\nNotification history:")
        if not items: print("  No notifications.")
        for n in items[:30]:
            print(f"  {n['date']} | {n['message']}")
        if yes_no("Mark all notifications as read?"):
            for n in self.store.rows("notifications",self.user_id): n["read"]=True
            self.store.save()
    def main_menu(self):
        while self.user:
            title("SKILLFORGE - MAIN MENU")
            print("1. Dashboard")
            print("2. Profile & account settings")
            print("3. Skill taxonomy & catalog")
            print("4. Skill proficiency matrix")
            print("5. Milestones & targets")
            print("6. Activity logging & booking")
            print("7. Analytics & mastery forecasts")
            print("8. Notifications & reminders")
            print("9. Reports & exports")
            print("10. Logout")
            c=prompt("Select module")
            try:
                if c=="1": self.dashboard(); pause()
                elif c=="2": self.profile_menu()
                elif c=="3": self.taxonomy_menu()
                elif c=="4": self.skills_menu()
                elif c=="5": self.milestones_menu()
                elif c=="6": self.activity_menu()
                elif c=="7": self.analytics_menu()
                elif c=="8": self.notifications_menu(); pause()
                elif c=="9": self.reports_menu()
                elif c=="10": self.logout(); print("Logged out.")
                else: print("Choose a valid menu option.")
            except (KeyboardInterrupt, EOFError):
                print("\nReturning to main menu.")
            except Exception as exc:
                print(f"Operation could not be completed: {exc}")
    def run(self):
        while True:
            title("SKILLFORGE - PERSONAL SKILL GROWTH TRACKER")
            print("1. Login  2. Register  3. Exit")
            c=prompt("Choose")
            if c=="1":
                if self.login(): self.main_menu()
            elif c=="2": self.register()
            elif c=="3":
                print("Your records are saved in data/skillforge.json. Goodbye!")
                return
            else: print("Choose 1, 2 or 3.")

if __name__ == "__main__":
    try:
        SkillForge().run()
    except KeyboardInterrupt:
        print("\nSkillForge closed. Saved records remain in the JSON database.")
