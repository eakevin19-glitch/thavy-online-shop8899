import os, json, base64, hmac, hashlib, sqlite3, secrets, uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urljoin
import requests
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, jsonify, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-before-deploy-" + secrets.token_hex(16))
# Vercel serverless functions have a read-only deployment filesystem; /tmp is writable but ephemeral.
ON_VERCEL = os.getenv("VERCEL", "").lower() in ("1", "true")
DB = os.getenv("DATABASE_PATH", "/tmp/thavy.db" if ON_VERCEL else "thavy.db")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "/tmp/thavy_uploads" if ON_VERCEL else os.path.join(app.root_path, "static", "uploads"))
os.makedirs(os.path.dirname(DB) or ".", exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS products(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, category TEXT NOT NULL,
          description TEXT DEFAULT '', price REAL NOT NULL, stock INTEGER NOT NULL DEFAULT 0,
          image TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS orders(
          id INTEGER PRIMARY KEY AUTOINCREMENT, order_code TEXT UNIQUE NOT NULL,
          customer_name TEXT NOT NULL, phone TEXT NOT NULL, address TEXT NOT NULL,
          items_json TEXT NOT NULL, total REAL NOT NULL, shipping REAL NOT NULL DEFAULT 0,
          payment_method TEXT NOT NULL, payment_status TEXT NOT NULL DEFAULT 'PENDING',
          order_status TEXT NOT NULL DEFAULT 'NEW', tran_id TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, password_hash TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        """)
        if not c.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
            c.execute("INSERT INTO admins(username,password_hash) VALUES(?,?)",
                      (os.getenv("ADMIN_USERNAME","admin"), generate_password_hash(os.getenv("ADMIN_PASSWORD","ChangeMe123!"))))
        if not c.execute("SELECT 1 FROM products LIMIT 1").fetchone():
            c.executemany("INSERT INTO products(name,category,description,price,stock,image) VALUES(?,?,?,?,?,?)", [
                ("Classic Oversized Tee","Clothing","Comfortable everyday oversized T-shirt.",12.00,25,""),
                ("Daily Moisturizing Cream","Skincare","Lightweight daily face moisturizer.",9.50,30,""),
            ])

def admin_required(fn):
    @wraps(fn)
    def wrapped(*a, **kw):
        if not session.get("admin_id"):
            return redirect(url_for("admin_login", next=request.path))
        return fn(*a, **kw)
    return wrapped

def money(v):
    try: return float(Decimal(str(v)).quantize(Decimal("0.01")))
    except (InvalidOperation, ValueError): raise ValueError("Invalid amount")

def cfg(key, default=""):
    return os.getenv(key, default).strip()

def telegram_send(message):
    token, chat = cfg("TELEGRAM_BOT_TOKEN"), cfg("TELEGRAM_CHAT_ID")
    if not token or not chat: return False, "Telegram credentials are not configured"
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": message}, timeout=15)
        r.raise_for_status()
        return True, "sent"
    except requests.RequestException as e:
        app.logger.exception("Telegram notification failed")
        return False, str(e)

def payway_hash(fields):
    api_key = cfg("PAYWAY_API_KEY")
    if not api_key: raise RuntimeError("PAYWAY_API_KEY is missing")
    # ABA PayWay's documented concatenation order for Purchase API.
    keys = ["req_time","merchant_id","tran_id","amount","items","shipping","firstname",
            "lastname","email","phone","type","payment_option","return_url","cancel_url",
            "continue_success_url","return_deeplink","currency","custom_fields","return_params",
            "payout","lifetime","additional_params","google_pay_token","skip_success_page"]
    raw = "".join(str(fields.get(k, "")) for k in keys)
    return base64.b64encode(hmac.new(api_key.encode(), raw.encode(), hashlib.sha512).digest()).decode()

def payway_base():
    return "https://checkout.payway.com.kh" if cfg("PAYWAY_ENV","sandbox").lower()=="production" else "https://checkout-sandbox.payway.com.kh"

@app.context_processor
def inject_globals():
    return {"store_name":"Thavy", "currency":cfg("STORE_CURRENCY","USD")}

@app.route("/")
def home():
    category = request.args.get("category","")
    with db() as c:
        if category:
            products = c.execute("SELECT * FROM products WHERE active=1 AND category=? ORDER BY id DESC",(category,)).fetchall()
        else:
            products = c.execute("SELECT * FROM products WHERE active=1 ORDER BY id DESC").fetchall()
    return render_template("store.html", products=products, category=category)

@app.route("/product/<int:pid>")
def product(pid):
    with db() as c: p=c.execute("SELECT * FROM products WHERE id=? AND active=1",(pid,)).fetchone()
    if not p: abort(404)
    return render_template("product.html", p=p)

@app.route("/checkout", methods=["GET","POST"])
def checkout():
    if request.method=="GET": return render_template("checkout.html")
    name=request.form.get("name","").strip()
    phone=request.form.get("phone","").strip()
    address=request.form.get("address","").strip()
    method=request.form.get("payment_method","cod")
    raw=request.form.get("cart","[]")
    try: cart=json.loads(raw)
    except Exception: cart=[]
    if not name or not phone or not address or not isinstance(cart,list) or not cart:
        flash("សូមបំពេញព័ត៌មាន និងជ្រើសរើសទំនិញ។","error"); return redirect(url_for("home"))
    items=[]; total=0
    with db() as c:
        for item in cart:
            try: pid=int(item.get("id")); qty=int(item.get("qty"))
            except Exception: continue
            p=c.execute("SELECT * FROM products WHERE id=? AND active=1",(pid,)).fetchone()
            if not p or qty<1 or qty>p["stock"]: 
                flash("ទំនិញមួយចំនួនអស់ស្តុក ឬចំនួនមិនត្រឹមត្រូវ។","error"); return redirect(url_for("home"))
            items.append({"id":pid,"name":p["name"],"price":float(p["price"]),"qty":qty})
            total += float(p["price"])*qty
        if not items: flash("កន្ត្រកទំនិញទទេ។","error"); return redirect(url_for("home"))
        code="THV-"+uuid.uuid4().hex[:10].upper()
        tran=code.replace("-","")[:20]
        c.execute("""INSERT INTO orders(order_code,customer_name,phone,address,items_json,total,payment_method,tran_id)
                     VALUES(?,?,?,?,?,?,?,?)""",(code,name,phone,address,json.dumps(items,ensure_ascii=False),round(total,2),method,tran))
        oid=c.execute("SELECT last_insert_rowid()").fetchone()[0]
        if method=="cod":
            for it in items: c.execute("UPDATE products SET stock=stock-? WHERE id=?",(it["qty"],it["id"]))
            c.execute("UPDATE orders SET payment_status='UNPAID',order_status='PROCESSING' WHERE id=?",(oid,))
    if method=="payway":
        try:
            fields={
              "req_time":datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"),
              "merchant_id":cfg("PAYWAY_MERCHANT_ID"),"tran_id":tran,"amount":f"{total:.2f}",
              "firstname":name.split()[0][:100],"lastname":" ".join(name.split()[1:])[:100],
              "phone":phone[:20],"type":"purchase","payment_option":"",
              "items":base64.b64encode(json.dumps(items,ensure_ascii=False).encode()).decode(),
              "shipping":"0.00","currency":cfg("STORE_CURRENCY","USD"),
              "return_url":base64.b64encode(url_for("payway_callback",_external=True).encode()).decode(),
              "cancel_url":url_for("payment_cancelled",code=code,_external=True),
              "continue_success_url":url_for("order_success",code=code,_external=True),
              "return_params":json.dumps({"order_code":code}),
              "skip_success_page":"0","view_type":"hosted_view"
            }
            fields["hash"]=payway_hash(fields)
            if not fields["merchant_id"]: raise RuntimeError("PAYWAY_MERCHANT_ID is missing")
            return render_template("payway_submit.html", fields=fields, endpoint=payway_base()+"/api/payment-gateway/v1/payments/purchase")
        except Exception as e:
            app.logger.exception("PayWay setup error")
            flash("ABA PayWay មិនទាន់កំណត់ត្រឹមត្រូវ៖ "+str(e),"error")
            return redirect(url_for("home"))
    ok,_=telegram_send(f"🛍️ NEW THAVY ORDER\nOrder: {code}\nCustomer: {name}\nPhone: {phone}\nAddress: {address}\nItems: {json.dumps(items,ensure_ascii=False)}\nTotal: {total:.2f} {cfg('STORE_CURRENCY','USD')}\nPayment: COD")
    return redirect(url_for("order_success",code=code))

@app.route("/payway/callback", methods=["POST"])
def payway_callback():
    data=request.get_json(silent=True) or request.form.to_dict()
    tran=str(data.get("tran_id",""))
    if not tran: return "missing tran_id",400
    # Confirm with PayWay's Check Transaction API; never trust the browser redirect alone.
    try:
        merchant=cfg("PAYWAY_MERCHANT_ID"); key=cfg("PAYWAY_API_KEY")
        req_time=datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        raw=req_time+merchant+tran
        sig=base64.b64encode(hmac.new(key.encode(),raw.encode(),hashlib.sha512).digest()).decode()
        r=requests.post(payway_base()+"/api/payment-gateway/v1/payments/check-transaction-2",
                        json={"req_time":req_time,"merchant_id":merchant,"tran_id":tran,"hash":sig},timeout=20)
        r.raise_for_status(); result=r.json()
        paid=(str(result.get("data",{}).get("payment_status_code"))=="0" or
              str(result.get("data",{}).get("payment_status","")).upper()=="APPROVED")
        if paid:
            with db() as c:
                order=c.execute("SELECT * FROM orders WHERE tran_id=?",(tran,)).fetchone()
                if order and order["payment_status"]!="PAID":
                    items=json.loads(order["items_json"])
                    # Atomic stock validation/decrement; idempotent because payment_status is checked.
                    for it in items:
                        p=c.execute("SELECT stock FROM products WHERE id=?",(it["id"],)).fetchone()
                        if not p or p["stock"]<it["qty"]:
                            c.execute("UPDATE orders SET payment_status='PAID_STOCK_REVIEW' WHERE id=?",(order["id"],))
                            return "paid; stock review required",200
                    for it in items: c.execute("UPDATE products SET stock=stock-? WHERE id=?",(it["qty"],it["id"]))
                    c.execute("UPDATE orders SET payment_status='PAID',order_status='PROCESSING' WHERE id=?",(order["id"],))
                    telegram_send(f"✅ ABA PAYMENT CONFIRMED\nOrder: {order['order_code']}\nCustomer: {order['customer_name']}\nPhone: {order['phone']}\nTotal: {order['total']:.2f} {cfg('STORE_CURRENCY','USD')}")
        return "OK",200
    except Exception:
        app.logger.exception("PayWay callback verification failed")
        return "verification failed",500

@app.route("/payment-cancelled/<code>")
def payment_cancelled(code):
    flash("ការទូទាត់ត្រូវបានបោះបង់។ អ្នកអាចទាក់ទងហាងដើម្បីបន្តការបញ្ជាទិញ។","error")
    return redirect(url_for("order_success",code=code))

@app.route("/order/<code>")
def order_success(code):
    with db() as c: order=c.execute("SELECT * FROM orders WHERE order_code=?",(code,)).fetchone()
    if not order: abort(404)
    return render_template("order.html", order=order)

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method=="POST":
        with db() as c: a=c.execute("SELECT * FROM admins WHERE username=?",(request.form.get("username",""),)).fetchone()
        if a and check_password_hash(a["password_hash"],request.form.get("password","")):
            session["admin_id"]=a["id"]; return redirect(url_for("admin_dashboard"))
        flash("ឈ្មោះអ្នកប្រើ ឬពាក្យសម្ងាត់មិនត្រឹមត្រូវ។","error")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    with db() as c:
        products=c.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
        orders=c.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 100").fetchall()
        stats=c.execute("SELECT COUNT(*) n, COALESCE(SUM(CASE WHEN payment_status='PAID' THEN total ELSE 0 END),0) revenue FROM orders").fetchone()
    return render_template("admin.html",products=products,orders=orders,stats=stats)

@app.route("/admin/product/save",methods=["POST"])
@admin_required
def save_product():
    try:
        pid=request.form.get("id","").strip()
        name=request.form.get("name","").strip(); cat=request.form.get("category","Clothing")
        price=money(request.form.get("price")); stock=int(request.form.get("stock","0"))
        if not name or price<0 or stock<0: raise ValueError("Invalid product fields")
        image=request.form.get("image","").strip()
        f=request.files.get("image_file")
        if f and f.filename:
            ext=os.path.splitext(secure_filename(f.filename))[1].lower()
            if ext not in [".jpg",".jpeg",".png",".webp"]: raise ValueError("Image must be JPG, PNG, or WEBP")
            fname=secrets.token_hex(12)+ext; f.save(os.path.join(UPLOAD_DIR,fname)); image=("/uploads/" if ON_VERCEL else "/static/uploads/")+fname
        with db() as c:
            if pid:
                c.execute("UPDATE products SET name=?,category=?,description=?,price=?,stock=?,image=?,active=? WHERE id=?",
                          (name,cat,request.form.get("description",""),price,stock,image,1 if request.form.get("active") else 0,int(pid)))
            else:
                c.execute("INSERT INTO products(name,category,description,price,stock,image) VALUES(?,?,?,?,?,?)",
                          (name,cat,request.form.get("description",""),price,stock,image))
        flash("បានរក្សាទុកទំនិញ។","success")
    except Exception as e: flash("មិនអាចរក្សាទុកបាន៖ "+str(e),"error")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/product/delete/<int:pid>",methods=["POST"])
@admin_required
def delete_product(pid):
    with db() as c: c.execute("DELETE FROM products WHERE id=?",(pid,))
    flash("បានលុបទំនិញ។","success"); return redirect(url_for("admin_dashboard"))

@app.route("/admin/order/<int:oid>",methods=["POST"])
@admin_required
def update_order(oid):
    status=request.form.get("status","NEW")
    allowed={"NEW","PROCESSING","SHIPPED","COMPLETED","CANCELLED"}
    if status not in allowed: abort(400)
    with db() as c: c.execute("UPDATE orders SET order_status=? WHERE id=?",(status,oid))
    flash("បានធ្វើបច្ចុប្បន្នភាពការបញ្ជាទិញ។","success")
    return redirect(url_for("admin_dashboard"))

@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)

@app.route("/health")
def health(): return jsonify({"ok":True,"store":"Thavy"})

@app.errorhandler(404)
def not_found(e): return render_template("404.html"),404

init_db()
if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(cfg("PORT","5000")),debug=cfg("FLASK_DEBUG","0")=="1")
