from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import sqlite3
from functools import wraps
from flask import Flask, flash, redirect, render_template, request, session, url_for

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "purchase_approval.db"
app = Flask(__name__)
app.secret_key = "change-this-development-secret"

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def init_db():
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
          password TEXT NOT NULL, full_name TEXT NOT NULL, role TEXT NOT NULL,
          department TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS budgets(
          id INTEGER PRIMARY KEY AUTOINCREMENT, department TEXT UNIQUE NOT NULL,
          allocated REAL NOT NULL DEFAULT 0, used REAL NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS vendors(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
          contact TEXT, email TEXT, address TEXT);
        CREATE TABLE IF NOT EXISTS purchase_requests(
          id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL REFERENCES users(id),
          department TEXT NOT NULL, request_date TEXT NOT NULL, purpose TEXT NOT NULL,
          item_name TEXT NOT NULL, quantity INTEGER NOT NULL, unit_price REAL NOT NULL,
          total_amount REAL NOT NULL, vendor_id INTEGER REFERENCES vendors(id),
          status TEXT NOT NULL DEFAULT 'Draft', purchase_status TEXT NOT NULL DEFAULT 'Not Started',
          created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS approvals(
          id INTEGER PRIMARY KEY AUTOINCREMENT, request_id INTEGER NOT NULL REFERENCES purchase_requests(id) ON DELETE CASCADE,
          approver_id INTEGER NOT NULL REFERENCES users(id), decision TEXT NOT NULL,
          remarks TEXT, approval_date TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS payments(
          id INTEGER PRIMARY KEY AUTOINCREMENT, request_id INTEGER NOT NULL REFERENCES purchase_requests(id) ON DELETE CASCADE,
          amount REAL NOT NULL, payment_date TEXT NOT NULL, mode TEXT NOT NULL, reference TEXT);
        """)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            conn.executemany("INSERT INTO users(username,password,full_name,role,department) VALUES(?,?,?,?,?)", [
              ("employee","demo123","Asha Employee","Employee","CSE-AIML"),
              ("approver","demo123","Ravi Approver","Approver","CSE-AIML"),
              ("finance","demo123","Meena Finance","Finance Officer","CSE-AIML"),
              ("purchase","demo123","Kiran Purchase","Purchase Officer","CSE-AIML"),
              ("admin","demo123","System Administrator","Administrator","Administration")])
            conn.executemany("INSERT INTO budgets(department,allocated,used) VALUES(?,?,?)",
                             [("CSE-AIML",500000,0),("Administration",250000,0)])
            conn.executemany("INSERT INTO vendors(name,contact,email,address) VALUES(?,?,?,?)", [
              ("Sri Sai Technologies","9876543210","sales@srisai.example","Guntur"),
              ("ABC Office Supplies","9123456780","orders@abc.example","Vijayawada")])

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        ensure_default_session()
        return fn(*args, **kwargs)
    return wrapped

def ensure_default_session():
    if session.get("user_id"):
        return
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE username='employee'").fetchone()
    if user:
        session.update(user_id=user["id"], username=user["username"],
                       full_name=user["full_name"], role=user["role"],
                       department=user["department"])

def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            if session.get("role") not in roles:
                flash("You do not have permission to access that page.", "error")
                return redirect(url_for("index"))
            return fn(*args, **kwargs)
        return decorator_wrapper(wrapped)
    return decorator

def decorator_wrapper(fn):
    return fn

@app.context_processor
def inject_user():
    return {"current_user": session.get("full_name"), "current_role": session.get("role")}

@app.route("/role/<role_name>")
def switch_role(role_name):
    role_map = {
        "employee": "Employee",
        "approver": "Approver",
        "finance": "Finance Officer",
        "purchase": "Purchase Officer",
        "admin": "Administrator"
    }
    role = role_map.get(role_name.lower())
    if not role:
        flash("Unknown role selected.", "error")
        return redirect(url_for("index"))
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE role=? ORDER BY id LIMIT 1", (role,)).fetchone()
    if user:
        session.clear()
        session.update(user_id=user["id"], username=user["username"],
                       full_name=user["full_name"], role=user["role"],
                       department=user["department"])
    return redirect(url_for("index"))

@app.route("/")
@login_required
def index():
    role = session["role"]
    with db() as conn:
        clause, params = ("WHERE r.employee_id=?", [session["user_id"]]) if role == "Employee" else ("", [])
        rows = conn.execute(f"""SELECT r.*,u.full_name AS employee,v.name AS vendor,
          COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.request_id=r.id),0) AS paid
          FROM purchase_requests r JOIN users u ON u.id=r.employee_id
          LEFT JOIN vendors v ON v.id=r.vendor_id {clause} ORDER BY r.id DESC""",params).fetchall()
        statuses = ["Draft","Pending Approval","Approved","Budget Verified","On Hold","Rejected","Completed"]
        counts = {}
        for s in statuses:
            if role == "Employee":
                counts[s] = conn.execute("SELECT COUNT(*) FROM purchase_requests WHERE employee_id=? AND status=?",(session["user_id"],s)).fetchone()[0]
            else:
                counts[s] = conn.execute("SELECT COUNT(*) FROM purchase_requests WHERE status=?",(s,)).fetchone()[0]
        budget = conn.execute("SELECT * FROM budgets WHERE department=?",(session["department"],)).fetchone()
    return render_template("index.html", requests=rows, counts=counts, budget=budget)

@app.route("/request/new", methods=["GET","POST"])
@roles_required("Employee")
def new_request():
    with db() as conn:
        vendors = conn.execute("SELECT * FROM vendors ORDER BY name").fetchall()
    if request.method == "POST":
        try:
            purpose=request.form.get("purpose","").strip(); item=request.form.get("item_name","").strip()
            qty=int(request.form.get("quantity","0")); price=money(request.form.get("unit_price","0"))
            vendor=request.form.get("vendor_id") or None
            if not purpose or not item or qty < 1 or price <= 0: raise ValueError()
            with db() as conn:
                cur=conn.execute("""INSERT INTO purchase_requests
                  (employee_id,department,request_date,purpose,item_name,quantity,unit_price,total_amount,vendor_id,status,created_at)
                  VALUES(?,?,?,?,?,?,?,?,?,'Pending Approval',?)""",
                  (session["user_id"],session["department"],date.today().isoformat(),purpose,item,qty,float(price),float(money(qty*price)),int(vendor) if vendor else None,datetime.now().isoformat(timespec="seconds")))
                rid=cur.lastrowid
            flash("Purchase request submitted for approval.","success")
            return redirect(url_for("request_detail",request_id=rid))
        except (ValueError,TypeError,InvalidOperation):
            flash("Enter a valid purpose, item, quantity and unit price.","error")
    return render_template("request_form.html",vendors=vendors,today=date.today().isoformat())

def get_request(request_id):
    with db() as conn:
        r=conn.execute("""SELECT r.*,u.full_name AS employee,v.name AS vendor FROM purchase_requests r
          JOIN users u ON u.id=r.employee_id LEFT JOIN vendors v ON v.id=r.vendor_id WHERE r.id=?""",(request_id,)).fetchone()
    return r

@app.route("/request/<int:request_id>")
@login_required
def request_detail(request_id):
    r=get_request(request_id)
    if not r:
        flash("Purchase request not found.","error"); return redirect(url_for("index"))
    if session["role"]=="Employee" and r["employee_id"]!=session["user_id"]:
        flash("You cannot view another employee's request.","error"); return redirect(url_for("index"))
    with db() as conn:
        approvals=conn.execute("SELECT a.*,u.full_name AS approver FROM approvals a JOIN users u ON u.id=a.approver_id WHERE a.request_id=? ORDER BY a.id DESC",(request_id,)).fetchall()
        payments=conn.execute("SELECT * FROM payments WHERE request_id=? ORDER BY payment_date DESC,id DESC",(request_id,)).fetchall()
        budget=conn.execute("SELECT * FROM budgets WHERE department=?",(r["department"],)).fetchone()
        vendors=conn.execute("SELECT * FROM vendors ORDER BY name").fetchall()
    paid=sum(p["amount"] for p in payments)
    return render_template("request_detail.html",r=r,approvals=approvals,payments=payments,budget=budget,vendors=vendors,paid=paid,today=date.today().isoformat())

@app.route("/request/<int:request_id>/decision",methods=["POST"])
@roles_required("Approver","Administrator")
def decision(request_id):
    choice=request.form.get("decision")
    if choice not in ("Approved","Rejected"):
        flash("Choose approve or reject.","error"); return redirect(url_for("request_detail",request_id=request_id))
    with db() as conn:
        r=conn.execute("SELECT * FROM purchase_requests WHERE id=?",(request_id,)).fetchone()
        if not r or r["status"]!="Pending Approval":
            flash("This request is not awaiting approval.","error")
        else:
            conn.execute("UPDATE purchase_requests SET status=? WHERE id=?",(choice,request_id))
            conn.execute("INSERT INTO approvals(request_id,approver_id,decision,remarks,approval_date) VALUES(?,?,?,?,?)",
              (request_id,session["user_id"],choice,request.form.get("remarks","").strip(),date.today().isoformat()))
            flash("Decision saved.","success")
    return redirect(url_for("request_detail",request_id=request_id))

@app.route("/request/<int:request_id>/budget",methods=["POST"])
@roles_required("Finance Officer","Administrator")
def verify_budget(request_id):
    with db() as conn:
        r=conn.execute("SELECT * FROM purchase_requests WHERE id=?",(request_id,)).fetchone()
        if not r or r["status"]!="Approved":
            flash("Only approved requests can be budget-verified.","error")
        else:
            b=conn.execute("SELECT * FROM budgets WHERE department=?",(r["department"],)).fetchone()
            available=(b["allocated"]-b["used"]) if b else 0
            if available>=r["total_amount"]:
                conn.execute("UPDATE budgets SET used=used+? WHERE department=?",(r["total_amount"],r["department"]))
                conn.execute("UPDATE purchase_requests SET status='Budget Verified' WHERE id=?",(request_id,))
                flash("Budget verified; amount reserved.","success")
            else:
                conn.execute("UPDATE purchase_requests SET status='On Hold' WHERE id=?",(request_id,))
                flash("Insufficient budget. Request placed on hold.","error")
    return redirect(url_for("request_detail",request_id=request_id))

@app.route("/request/<int:request_id>/payment",methods=["POST"])
@roles_required("Finance Officer","Administrator")
def add_payment(request_id):
    try:
        amount=money(request.form.get("amount","0")); mode=request.form.get("mode","").strip()
        pdate=date.fromisoformat(request.form.get("payment_date") or date.today().isoformat())
        if amount<=0 or not mode: raise ValueError()
        with db() as conn:
            r=conn.execute("SELECT * FROM purchase_requests WHERE id=?",(request_id,)).fetchone()
            paid=conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE request_id=?",(request_id,)).fetchone()[0]
            if not r or r["status"] not in ("Budget Verified","Purchased","Completed") or paid+float(amount)>r["total_amount"]+0.001: raise ValueError()
            conn.execute("INSERT INTO payments(request_id,amount,payment_date,mode,reference) VALUES(?,?,?,?,?)",
              (request_id,float(amount),pdate.isoformat(),mode,request.form.get("reference","").strip()))
        flash("Payment record saved.","success")
    except (ValueError,InvalidOperation):
        flash("Payment could not be saved. Check the amount and request status.","error")
    return redirect(url_for("request_detail",request_id=request_id))

@app.route("/request/<int:request_id>/purchase",methods=["POST"])
@roles_required("Purchase Officer","Administrator")
def update_purchase(request_id):
    state=request.form.get("purchase_status")
    if state not in ("Order Placed","Partially Received","Purchased","Completed"):
        flash("Select a valid purchase status.","error")
    else:
        with db() as conn:
            r=conn.execute("SELECT * FROM purchase_requests WHERE id=?",(request_id,)).fetchone()
            if not r or r["status"] not in ("Budget Verified","Purchased","Completed"):
                flash("Budget verification is required before purchase processing.","error")
            else:
                overall="Completed" if state=="Completed" else "Purchased"
                conn.execute("UPDATE purchase_requests SET purchase_status=?,status=? WHERE id=?",(state,overall,request_id))
                flash("Purchase status updated.","success")
    return redirect(url_for("request_detail",request_id=request_id))

@app.route("/vendors",methods=["GET","POST"])
@roles_required("Purchase Officer","Administrator")
def vendors():
    if request.method=="POST":
        name=request.form.get("name","").strip()
        if not name: flash("Vendor name is required.","error")
        else:
            with db() as conn:
                conn.execute("INSERT INTO vendors(name,contact,email,address) VALUES(?,?,?,?)",
                  (name,request.form.get("contact","").strip(),request.form.get("email","").strip(),request.form.get("address","").strip()))
            flash("Vendor added.","success")
        return redirect(url_for("vendors"))
    with db() as conn: rows=conn.execute("SELECT * FROM vendors ORDER BY name").fetchall()
    return render_template("vendors.html",vendors=rows)

@app.route("/admin/budgets",methods=["GET","POST"])
@roles_required("Administrator")
def budgets():
    if request.method=="POST":
        try:
            dept=request.form.get("department","").strip(); amount=money(request.form.get("allocated","0"))
            if not dept or amount<0: raise ValueError()
            with db() as conn:
                conn.execute("""INSERT INTO budgets(department,allocated,used) VALUES(?,?,0)
                  ON CONFLICT(department) DO UPDATE SET allocated=excluded.allocated""",(dept,float(amount)))
            flash("Department budget saved.","success")
        except (ValueError,InvalidOperation): flash("Enter a valid department and amount.","error")
        return redirect(url_for("budgets"))
    with db() as conn: rows=conn.execute("SELECT * FROM budgets ORDER BY department").fetchall()
    return render_template("budgets.html",budgets=rows)

@app.errorhandler(404)
def not_found(_):
    return render_template("not_found.html"),404

@app.before_request
def initialize_and_enter_directly():
    if not getattr(app, "_database_initialized", False):
        init_db()
        app._database_initialized = True
    ensure_default_session()

if __name__=="__main__":
    init_db()
    app._database_initialized = True
    app.run(debug=True)
