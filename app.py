import os, sqlite3, secrets
from datetime import datetime, date, timedelta
from pathlib import Path
import requests
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_from_directory, abort, session
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

load_dotenv()
BASE = Path(__file__).resolve().parent
DB = BASE / "lifeflow.db"
UPLOADS = BASE / "uploads"
UPLOADS.mkdir(exist_ok=True)
ALLOWED = {"pdf","png","jpg","jpeg","gif","webp","doc","docx","txt","xlsx","pptx","csv"}

app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY","dev-secret-change-me"), MAX_CONTENT_LENGTH=10*1024*1024)
login_manager = LoginManager(app)
login_manager.login_view = "login"

class User(UserMixin):
    def __init__(self, row):
        self.id, self.name, self.email, self.password_hash, self.created_at = row

@login_manager.user_loader
def load_user(uid):
    row = query_one("SELECT id,name,email,password_hash,created_at FROM users WHERE id=?", (uid,))
    return User(tuple(row)) if row else None

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con

def query(sql, args=(), one=False):
    con = db()
    rows = con.execute(sql,args).fetchall()
    con.close()
    return (rows[0] if rows else None) if one else rows

def query_one(sql,args=()):
    return query(sql,args,True)

def exec_sql(sql,args=()):
    con=db()
    cur=con.execute(sql,args)
    con.commit()
    value=cur.lastrowid
    con.close()
    return value

def init_db():
    con=db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,notes TEXT,deadline TEXT,priority TEXT DEFAULT "Medium",completed INTEGER DEFAULT 0,created_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS subjects(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,name TEXT NOT NULL,color TEXT DEFAULT "#a879ff",hours_target REAL DEFAULT 10,hours_done REAL DEFAULT 0,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS study_sessions(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,subject_id INTEGER,title TEXT NOT NULL,session_date TEXT NOT NULL,start_time TEXT,duration INTEGER DEFAULT 60,notes TEXT,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,kind TEXT NOT NULL,amount REAL NOT NULL,category TEXT NOT NULL,note TEXT,transaction_date TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,category TEXT DEFAULT "Personal",target REAL DEFAULT 100,current REAL DEFAULT 0,unit TEXT DEFAULT "%",target_date TEXT,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,original_name TEXT NOT NULL,stored_name TEXT NOT NULL,category TEXT DEFAULT "Personal",size INTEGER,uploaded_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS chat_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,role TEXT NOT NULL,content TEXT NOT NULL,created_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,content TEXT NOT NULL,color TEXT DEFAULT '#a78bfa',pinned INTEGER DEFAULT 0,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
    """)
    con.commit(); con.close()
init_db()

def csrf():
    if "csrf" not in session: session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]

@app.context_processor
def inject():
    return {"csrf_token":csrf,"now":datetime.now(),"app_name":"LifeFlow"}

@app.template_filter("ascii_safe")
def ascii_safe(value):
    return "".join(ch for ch in str(value) if ord(ch) < 128)

@app.before_request
def protect():
    if request.method=="POST" and request.path != "/assistant" and request.form.get("_csrf") != session.get("csrf"):
        abort(400, "Invalid security token")

def owns(table,item_id):
    row=query_one(f"SELECT * FROM {table} WHERE id=? AND user_id=?", (item_id,current_user.id))
    if not row: abort(404)
    return row

@app.route("/")
def landing():
    return redirect(url_for("dashboard")) if current_user.is_authenticated else render_template("landing.html")

@app.route("/register",methods=["GET","POST"])
def register():
    if current_user.is_authenticated: return redirect(url_for("dashboard"))
    if request.method=="POST":
        name=request.form.get("name","").strip(); email=request.form.get("email","").strip().lower(); password=request.form.get("password","")
        if len(name)<2 or "@" not in email or len(password)<8: flash("Use a name, valid email, and password of at least 8 characters.","error")
        elif query_one("SELECT id FROM users WHERE email=?", (email,)): flash("That email is already registered.","error")
        else:
            uid=exec_sql("INSERT INTO users(name,email,password_hash,created_at) VALUES(?,?,?,?)",(name,email,generate_password_hash(password),datetime.now().isoformat()))
            login_user(load_user(uid)); flash("Welcome to LifeFlow!","success"); return redirect(url_for("dashboard"))
    return render_template("auth.html",mode="register")

@app.route("/login",methods=["GET","POST"])
def login():
    if current_user.is_authenticated: return redirect(url_for("dashboard"))
    if request.method=="POST":
        row=query_one("SELECT id,name,email,password_hash,created_at FROM users WHERE email=?", (request.form.get("email","").strip().lower(),))
        if row and check_password_hash(row["password_hash"],request.form.get("password","")):
            login_user(User(tuple(row))); return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.","error")
    return render_template("auth.html",mode="login")

@app.get("/logout")
@login_required
def logout():
    logout_user(); return redirect(url_for("landing"))

def dashboard_data():
    uid=current_user.id; month=date.today().strftime("%Y-%m")
    tasks=query("SELECT * FROM tasks WHERE user_id=? ORDER BY completed, deadline IS NULL, deadline LIMIT 8",(uid,))
    inc=query_one("SELECT COALESCE(SUM(amount),0) v FROM transactions WHERE user_id=? AND kind='income' AND transaction_date LIKE ?",(uid,month+"%"))["v"]
    exp=query_one("SELECT COALESCE(SUM(amount),0) v FROM transactions WHERE user_id=? AND kind='expense' AND transaction_date LIKE ?",(uid,month+"%"))["v"]
    goals=query("SELECT * FROM goals WHERE user_id=? ORDER BY target_date LIMIT 5",(uid,))
    sessions=query("SELECT s.*,sub.name subject FROM study_sessions s LEFT JOIN subjects sub ON sub.id=s.subject_id WHERE s.user_id=? AND s.session_date>=? ORDER BY s.session_date,s.start_time LIMIT 5",(uid,date.today().isoformat()))
    week=[(date.today()-timedelta(days=i)).isoformat() for i in range(6,-1,-1)]
    productivity=[query_one("SELECT COUNT(*) v FROM tasks WHERE user_id=? AND completed=1 AND date(created_at)=?",(uid,d))["v"] for d in week]
    cats=query("SELECT category,SUM(amount) total FROM transactions WHERE user_id=? AND kind='expense' AND transaction_date LIKE ? GROUP BY category ORDER BY total DESC",(uid,month+"%"))
    return dict(tasks=tasks,income=inc,expenses=exp,savings=inc-exp,goals=goals,sessions=sessions,week=week,productivity=productivity,categories=cats,pending=sum(not x["completed"] for x in tasks),completed=sum(x["completed"] for x in tasks))

@app.get("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html",data=dashboard_data())

@app.post("/demo-data")
@login_required
def demo_data():
    uid=current_user.id; now=datetime.now().isoformat(); today=date.today()
    if not query_one("SELECT id FROM tasks WHERE user_id=?",(uid,)):
        for t,p,d,c in [("Review project brief","High",today.isoformat(),0),("30 minute deep work block","Medium",today.isoformat(),1),("Plan tomorrow","Low",(today+timedelta(days=1)).isoformat(),0)]:
            exec_sql("INSERT INTO tasks(user_id,title,priority,deadline,completed,created_at) VALUES(?,?,?,?,?,?)",(uid,t,p,d,c,now))
        for kind,amt,cat,note in [("income",85000,"Salary","Monthly salary"),("expense",24000,"Home","Rent and utilities"),("expense",4200,"Food","Groceries"),("expense",1800,"Learning","Books")]:
            exec_sql("INSERT INTO transactions(user_id,kind,amount,category,note,transaction_date) VALUES(?,?,?,?,?,?)",(uid,kind,amt,cat,note,today.replace(day=1).isoformat()))
        for title,cat,target,current,unit,td in [("Emergency fund","Savings",150000,62000,"₹",(today+timedelta(days=180)).isoformat()),("Ship portfolio site","Personal",100,64,"%",(today+timedelta(days=45)).isoformat())]:
            exec_sql("INSERT INTO goals(user_id,title,category,target,current,unit,target_date) VALUES(?,?,?,?,?,?,?)",(uid,title,cat,target,current,unit,td))
    flash("Your LifeFlow starter data is ready.","success"); return redirect(url_for("dashboard"))

@app.route("/tasks",methods=["GET","POST"])
@login_required
def tasks():
    if request.method=="POST":
        exec_sql("INSERT INTO tasks(user_id,title,notes,deadline,priority,created_at) VALUES(?,?,?,?,?,?)",(current_user.id,request.form["title"].strip(),request.form.get("notes"),request.form.get("deadline") or None,request.form.get("priority","Medium"),datetime.now().isoformat()))
        flash("Task added.","success"); return redirect(url_for("tasks"))
    return render_template("module.html",module="tasks",rows=query("SELECT * FROM tasks WHERE user_id=? ORDER BY completed,deadline IS NULL,deadline",(current_user.id,)))

@app.post("/tasks/<int:item_id>/toggle")
@login_required
def task_toggle(item_id):
    owns("tasks",item_id); exec_sql("UPDATE tasks SET completed=1-completed WHERE id=?",(item_id,)); return redirect(request.referrer or url_for("tasks"))

@app.post("/tasks/<int:item_id>/delete")
@login_required
def task_delete(item_id):
    owns("tasks",item_id); exec_sql("DELETE FROM tasks WHERE id=?",(item_id,)); return redirect(request.referrer or url_for("tasks"))

@app.route("/tasks/<int:item_id>/edit",methods=["GET","POST"])
@login_required
def task_edit(item_id):
    task=owns("tasks",item_id)
    if request.method=="POST":
        exec_sql("UPDATE tasks SET title=?,notes=?,deadline=?,priority=? WHERE id=?",(request.form["title"].strip(),request.form.get("notes"),request.form.get("deadline") or None,request.form.get("priority","Medium"),item_id)); flash("Task updated.","success"); return redirect(url_for("tasks"))
    return render_template("edit_record.html",kind="task",record=task)

@app.route("/study",methods=["GET","POST"])
@login_required
def study():
    uid=current_user.id
    if request.method=="POST":
        if request.form.get("form_type")=="subject":
            exec_sql("INSERT INTO subjects(user_id,name,color,hours_target) VALUES(?,?,?,?)",(uid,request.form["name"],request.form.get("color","#a879ff"),request.form.get("hours_target",10)))
        else:
            exec_sql("INSERT INTO study_sessions(user_id,subject_id,title,session_date,start_time,duration,notes) VALUES(?,?,?,?,?,?,?)",(uid,request.form.get("subject_id") or None,request.form["title"],request.form["session_date"],request.form.get("start_time"),request.form.get("duration",60),request.form.get("notes")))
        flash("Study plan updated.","success"); return redirect(url_for("study"))
    return render_template("study.html",subjects=query("SELECT * FROM subjects WHERE user_id=?",(uid,)),sessions=query("SELECT s.*,sub.name subject,sub.color FROM study_sessions s LEFT JOIN subjects sub ON sub.id=s.subject_id WHERE s.user_id=? ORDER BY s.session_date,s.start_time",(uid,)))

@app.route("/study/sessions/<int:item_id>/edit",methods=["GET","POST"])
@login_required
def study_edit(item_id):
    session_row=owns("study_sessions",item_id); subjects=query("SELECT * FROM subjects WHERE user_id=?",(current_user.id,))
    if request.method=="POST":
        exec_sql("UPDATE study_sessions SET subject_id=?,title=?,session_date=?,start_time=?,duration=?,notes=? WHERE id=?",(request.form.get("subject_id") or None,request.form["title"],request.form["session_date"],request.form.get("start_time"),request.form.get("duration",60),request.form.get("notes"),item_id)); flash("Study session updated.","success"); return redirect(url_for("study"))
    return render_template("edit_record.html",kind="study",record=session_row,subjects=subjects)

@app.route("/finance",methods=["GET","POST"])
@login_required
def finance():
    if request.method=="POST":
        exec_sql("INSERT INTO transactions(user_id,kind,amount,category,note,transaction_date) VALUES(?,?,?,?,?,?)",(current_user.id,request.form["kind"],float(request.form["amount"]),request.form["category"],request.form.get("note"),request.form["transaction_date"]))
        flash("Transaction saved.","success"); return redirect(url_for("finance"))
    rows=query("SELECT * FROM transactions WHERE user_id=? ORDER BY transaction_date DESC,id DESC",(current_user.id,)); month=date.today().strftime("%Y-%m")
    inc=sum(r["amount"] for r in rows if r["kind"]=="income" and r["transaction_date"].startswith(month)); exp=sum(r["amount"] for r in rows if r["kind"]=="expense" and r["transaction_date"].startswith(month))
    cats=query("SELECT category,SUM(amount) total FROM transactions WHERE user_id=? AND kind='expense' GROUP BY category",(current_user.id,))
    return render_template("finance.html",rows=rows,income=inc,expenses=exp,balance=inc-exp,categories=cats)

@app.post("/finance/<int:item_id>/delete")
@login_required
def finance_delete(item_id):
    owns("transactions",item_id); exec_sql("DELETE FROM transactions WHERE id=?",(item_id,)); return redirect(url_for("finance"))

@app.route("/finance/<int:item_id>/edit",methods=["GET","POST"])
@login_required
def finance_edit(item_id):
    transaction=owns("transactions",item_id)
    if request.method=="POST":
        exec_sql("UPDATE transactions SET kind=?,amount=?,category=?,note=?,transaction_date=? WHERE id=?",(request.form["kind"],float(request.form["amount"]),request.form["category"],request.form.get("note"),request.form["transaction_date"],item_id)); flash("Transaction updated.","success"); return redirect(url_for("finance"))
    return render_template("edit_record.html",kind="finance",record=transaction)

@app.route("/goals",methods=["GET","POST"])
@login_required
def goals():
    if request.method=="POST":
        exec_sql("INSERT INTO goals(user_id,title,category,target,current,unit,target_date) VALUES(?,?,?,?,?,?,?)",(current_user.id,request.form["title"],request.form.get("category","Personal"),float(request.form["target"]),float(request.form.get("current",0)),request.form.get("unit","%"),request.form.get("target_date") or None))
        flash("Goal created.","success"); return redirect(url_for("goals"))
    return render_template("goals.html",goals=query("SELECT * FROM goals WHERE user_id=? ORDER BY target_date",(current_user.id,)))

@app.post("/goals/<int:item_id>/progress")
@login_required
def goal_progress(item_id):
    owns("goals",item_id); exec_sql("UPDATE goals SET current=? WHERE id=?",(float(request.form["current"]),item_id)); return redirect(url_for("goals"))

@app.route("/goals/<int:item_id>/edit",methods=["GET","POST"])
@login_required
def goal_edit(item_id):
    goal=owns("goals",item_id)
    if request.method=="POST":
        exec_sql("UPDATE goals SET title=?,category=?,target=?,current=?,unit=?,target_date=? WHERE id=?",(request.form["title"],request.form.get("category","Personal"),float(request.form["target"]),float(request.form.get("current",0)),request.form.get("unit","%"),request.form.get("target_date") or None,item_id)); flash("Goal updated.","success"); return redirect(url_for("goals"))
    return render_template("edit_record.html",kind="goal",record=goal)

@app.route("/locker",methods=["GET","POST"])
@login_required
def locker():
    if request.method=="POST":
        f=request.files.get("file"); ext=f.filename.rsplit(".",1)[-1].lower() if f and "." in f.filename else ""
        if not f or ext not in ALLOWED: flash("Choose a supported file type.","error")
        else:
            stored=secrets.token_hex(12)+"_"+secure_filename(f.filename); f.save(UPLOADS/stored)
            exec_sql("INSERT INTO files(user_id,original_name,stored_name,category,size,uploaded_at) VALUES(?,?,?,?,?,?)",(current_user.id,secure_filename(f.filename),stored,request.form.get("category","Personal"),(UPLOADS/stored).stat().st_size,datetime.now().isoformat()))
            flash("File secured in your locker.","success")
        return redirect(url_for("locker"))
    return render_template("locker.html",files=query("SELECT * FROM files WHERE user_id=? ORDER BY uploaded_at DESC",(current_user.id,)))

@app.get("/locker/<int:item_id>/download")
@login_required
def download(item_id):
    f=owns("files",item_id); return send_from_directory(UPLOADS,f["stored_name"],as_attachment=True,download_name=f["original_name"])

@app.post("/locker/<int:item_id>/delete")
@login_required
def locker_delete(item_id):
    f=owns("files",item_id); (UPLOADS/f["stored_name"]).unlink(missing_ok=True); exec_sql("DELETE FROM files WHERE id=?",(item_id,)); return redirect(url_for("locker"))

@app.route("/locker/<int:item_id>/edit",methods=["GET","POST"])
@login_required
def locker_edit(item_id):
    file_row=owns("files",item_id)
    if request.method=="POST":
        exec_sql("UPDATE files SET category=? WHERE id=?",(request.form.get("category","Personal"),item_id)); flash("File details updated.","success"); return redirect(url_for("locker"))
    return render_template("edit_record.html",kind="locker",record=file_row)

@app.route("/notes",methods=["GET","POST"])
@login_required
def notes():
    if request.method=="POST":
        title=request.form.get("title","").strip(); content=request.form.get("content","").strip()
        if not title or not content: flash("Add a title and some note content.","error")
        else:
            now=datetime.now().isoformat(); exec_sql("INSERT INTO notes(user_id,title,content,color,pinned,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",(current_user.id,title,content,request.form.get("color","#a78bfa"),1 if request.form.get("pinned") else 0,now,now)); flash("Note saved.","success")
        return redirect(url_for("notes"))
    search=request.args.get("q","").strip(); sql="SELECT * FROM notes WHERE user_id=?"; args=[current_user.id]
    if search: sql+=" AND (title LIKE ? OR content LIKE ?)"; args += [f"%{search}%",f"%{search}%"]
    sql += " ORDER BY pinned DESC,updated_at DESC"
    return render_template("notes.html",notes=query(sql,tuple(args)),search=search)

@app.post("/notes/<int:item_id>/pin")
@login_required
def note_pin(item_id):
    note=owns("notes",item_id); exec_sql("UPDATE notes SET pinned=1-pinned,updated_at=? WHERE id=?",(datetime.now().isoformat(),item_id)); return redirect(request.referrer or url_for("notes"))

@app.route("/notes/<int:item_id>/edit",methods=["GET","POST"])
@login_required
def note_edit(item_id):
    note=owns("notes",item_id)
    if request.method=="POST":
        title=request.form.get("title","").strip(); content=request.form.get("content","").strip()
        if not title or not content: flash("Add a title and some note content.","error")
        else:
            exec_sql("UPDATE notes SET title=?,content=?,color=?,pinned=?,updated_at=? WHERE id=?",(title,content,request.form.get("color",note["color"]),1 if request.form.get("pinned") else 0,datetime.now().isoformat(),item_id)); flash("Note updated.","success"); return redirect(url_for("notes"))
    return render_template("note_edit.html",note=note)

@app.post("/notes/<int:item_id>/delete")
@login_required
def note_delete(item_id):
    owns("notes",item_id); exec_sql("DELETE FROM notes WHERE id=?",(item_id,)); flash("Note deleted.","success"); return redirect(request.referrer or url_for("notes"))

@app.route("/assistant",methods=["GET","POST"])
@login_required
def assistant():
    if request.method=="POST":
        msg=request.form.get("message","").strip(); answer=ai_answer(msg)
        exec_sql("INSERT INTO chat_messages(user_id,role,content,created_at) VALUES(?,?,?,?)",(current_user.id,"user",msg,datetime.now().isoformat()))
        exec_sql("INSERT INTO chat_messages(user_id,role,content,created_at) VALUES(?,?,?,?)",(current_user.id,"assistant",answer,datetime.now().isoformat()))
        return jsonify({"answer":answer})
    return render_template("assistant.html",messages=query("SELECT * FROM chat_messages WHERE user_id=? ORDER BY id DESC LIMIT 20",(current_user.id,))[::-1])

def ai_answer(msg):
    key=os.getenv("AI_API_KEY"); endpoint=os.getenv("AI_API_URL")
    if key and endpoint:
        try:
            r=requests.post(endpoint,headers={"Authorization":f"Bearer {key}","Content-Type":"application/json"},json={"model":"gpt-4o-mini","messages":[{"role":"system","content":"You are LifeFlow, a concise supportive personal productivity assistant."},{"role":"user","content":msg}]},timeout=20)
            return r.json()["choices"][0]["message"]["content"]
        except Exception: pass
    low=msg.lower()
    if "priorit" in low or "task" in low: return "Try the 1–3–5 method: one important task, three medium tasks, and five small wins. Put the important task on your dashboard first, then protect a 25-minute focus block."
    if "study" in low or "schedule" in low or "exam" in low: return "Choose one subject, schedule two 45-minute blocks with a 10-minute break, and end with a five-minute recall quiz. Add the blocks in Study Planner so they stay visible."
    if "money" in low or "budget" in low or "saving" in low: return "Start with your monthly balance, then give every rupee a job: essentials, future-you savings, and flexible spending. Review the Expense Tracker once a week."
    return "I’m in local smart mode because no AI API key is configured. I can still help you turn a vague intention into a next action: what would make today feel meaningfully better?"

if __name__=="__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)

