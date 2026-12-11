import os, sqlite3, secrets, hashlib, hmac, json, calendar
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

import requests
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv
from sklearn.ensemble import RandomForestRegressor
import pandas as pd

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
app = Flask(__name__, static_folder=None)
CORS(app)
DB = ROOT / "agriconnect.db"
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")

def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
          email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
          role TEXT NOT NULL, location TEXT DEFAULT 'West Bengal', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS products(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT, price REAL NOT NULL,
          unit TEXT, emoji TEXT, farmer TEXT, location TEXT, stock INTEGER DEFAULT 100,
          created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS orders(
          id INTEGER PRIMARY KEY AUTOINCREMENT, public_id TEXT UNIQUE NOT NULL,
          user_id INTEGER NOT NULL, total REAL NOT NULL, status TEXT NOT NULL,
          razorpay_order_id TEXT, razorpay_payment_id TEXT, created_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS order_items(
          id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
          product_id INTEGER NOT NULL, product_name TEXT NOT NULL,
          quantity INTEGER NOT NULL, unit_price REAL NOT NULL);
        """)
        # Demo accounts retained for the credentials already displayed in the original login modal.
        demo_users = [
          ("Arjun Farmer","farmer@demo.com","farmer123","farmer","Nadia, West Bengal"),
          ("Priya Consumer","consumer@demo.com","consumer123","consumer","Kolkata, West Bengal")
        ]
        for name,email,password,role,location in demo_users:
            if not c.execute("SELECT 1 FROM users WHERE email=?",(email,)).fetchone():
                salt=secrets.token_hex(16)
                hashed=salt+"$"+hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),240000).hex()
                c.execute("INSERT INTO users(name,email,password_hash,role,location,created_at) VALUES(?,?,?,?,?,?)",
                  (name,email,hashed,role,location,datetime.utcnow().isoformat()))
        count=c.execute("SELECT COUNT(*) n FROM products").fetchone()["n"]
        if not count:
            seeds=[
              (1,"Fresh Tomatoes","Vegetables",38,"kg","🍅","Arjun Farmer","Nadia"),
              (2,"Organic Broccoli","Vegetables",85,"kg","🥦","Maya Farms","Hooghly"),
              (3,"Alphonso Mango","Fruits",145,"kg","🥭","Green Valley Farm","Malda"),
              (4,"Farm Fresh Spinach","Leafy Greens",30,"bunch","🥬","Arjun Farmer","Nadia"),
              (5,"Natural Honey","Pantry",260,"500g","🍯","Sundar Apiary","Birbhum"),
              (6,"Fresh Potatoes","Vegetables",32,"kg","🥔","Maya Farms","Hooghly"),
              (7,"Farm Eggs","Dairy & Eggs",9,"piece","🥚","Sunrise Farm","Bardhaman"),
              (8,"Green Chillies","Vegetables",55,"kg","🌶️","Arjun Farmer","Nadia")]
            c.executemany("""INSERT INTO products
              (id,name,category,price,unit,emoji,farmer,location,stock,created_at)
              VALUES(?,?,?,?,?,?,?,?,100,?)""",[x+(datetime.utcnow().isoformat(),) for x in seeds])

def token_for(user_id):
    # Random opaque token; server stores only its hash in a lightweight token table.
    token=secrets.token_urlsafe(32)
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,user_id INTEGER,expires_at TEXT)")
        c.execute("INSERT INTO sessions VALUES(?,?,?)",(hashlib.sha256(token.encode()).hexdigest(),user_id,(datetime.utcnow()+timedelta(days=7)).isoformat()))
    return token

def auth_required(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        raw=request.headers.get("Authorization","")
        token=raw[7:] if raw.startswith("Bearer ") else ""
        if not token: return jsonify(error="Please log in again."),401
        with db() as c:
            row=c.execute("""SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
              WHERE s.token_hash=? AND s.expires_at>?""",(hashlib.sha256(token.encode()).hexdigest(),datetime.utcnow().isoformat())).fetchone()
        if not row:return jsonify(error="Session expired. Please log in again."),401
        request.user=dict(row)
        return fn(*args,**kwargs)
    return wrapped

def public_user(u):
    return {"id":u["id"],"name":u["name"],"email":u["email"],"role":u["role"],"location":u["location"]}

@app.get("/")
def home():
    return send_from_directory(ROOT,"index.html")

@app.get("/api/health")
def health():
    return jsonify(status="ok",service="AgriConnect API")

@app.post("/api/auth/signup")
def signup():
    d=request.get_json(silent=True) or {}
    name=str(d.get("name","")).strip(); email=str(d.get("email","")).strip().lower()
    password=str(d.get("password","")); role=d.get("role","consumer")
    location=str(d.get("location","West Bengal")).strip()
    if not name or "@" not in email or len(password)<8 or role not in ("farmer","consumer"):
        return jsonify(error="Enter a valid name/email, choose an account type and use a password of at least 8 characters."),400
    salt=secrets.token_hex(16)
    pw=salt+"$"+hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),240000).hex()
    try:
        with db() as c:
            cur=c.execute("INSERT INTO users(name,email,password_hash,role,location,created_at) VALUES(?,?,?,?,?,?)",
              (name,email,pw,role,location,datetime.utcnow().isoformat()))
            uid=cur.lastrowid
            row=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
        return jsonify(token=token_for(uid),user=public_user(row)),201
    except sqlite3.IntegrityError:
        return jsonify(error="An account with this email already exists."),409

@app.post("/api/auth/login")
def login():
    d=request.get_json(silent=True) or {}
    email=str(d.get("email","")).strip().lower(); password=str(d.get("password",""))
    role=str(d.get("role","consumer"))
    with db() as c:
        u=c.execute("SELECT * FROM users WHERE email=? AND role=?",(email,role)).fetchone()
    if not u:return jsonify(error="Invalid email, password or account type."),401
    try:
        salt,stored=u["password_hash"].split("$",1)
        check=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),240000).hex()
    except Exception:return jsonify(error="Invalid login."),401
    if not hmac.compare_digest(check,stored):return jsonify(error="Invalid email, password or account type."),401
    return jsonify(token=token_for(u["id"]),user=public_user(u))

@app.get("/api/products")
def list_products():
    with db() as c: rows=c.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return jsonify(products=[dict(r) for r in rows])

@app.post("/api/products")
@auth_required
def add_product():
    if request.user["role"]!="farmer":return jsonify(error="Only farmer accounts can add products."),403
    d=request.get_json(silent=True) or {}
    try: price=float(d.get("price")); stock=max(0,int(d.get("stock",100)))
    except (TypeError,ValueError):return jsonify(error="Price and stock must be valid numbers."),400
    name=str(d.get("name","")).strip()
    if not name or price<=0:return jsonify(error="Enter a product name and positive price."),400
    with db() as c:
        cur=c.execute("""INSERT INTO products(name,category,price,unit,emoji,farmer,location,stock,created_at)
          VALUES(?,?,?,?,?,?,?,?,?)""",(name,str(d.get("category","Vegetables")),price,str(d.get("unit","kg")),
          str(d.get("emoji","🌱")),request.user["name"],request.user["location"],stock,datetime.utcnow().isoformat()))
        row=c.execute("SELECT * FROM products WHERE id=?",(cur.lastrowid,)).fetchone()
    return jsonify(product=dict(row)),201

@app.post("/api/orders")
@auth_required
def create_order():
    if request.user["role"]!="consumer":return jsonify(error="Only consumer accounts can place orders."),403
    d=request.get_json(silent=True) or {}; items=d.get("items") or []
    if not items:return jsonify(error="Your basket is empty."),400
    lines=[]; total=0
    with db() as c:
        for item in items:
            try: pid=int(item["product_id"]); qty=int(item.get("quantity",1))
            except Exception:return jsonify(error="Invalid basket item."),400
            if qty<1 or qty>100:return jsonify(error="Quantity must be between 1 and 100."),400
            p=c.execute("SELECT * FROM products WHERE id=?",(pid,)).fetchone()
            if not p:return jsonify(error=f"Product {pid} is not available in the server catalogue."),400
            if p["stock"]<qty:return jsonify(error=f"Insufficient stock for {p['name']}."),400
            lines.append((p,qty)); total+=float(p["price"])*qty
        public_id="AG-"+secrets.token_hex(4).upper()
        cur=c.execute("INSERT INTO orders(public_id,user_id,total,status,created_at) VALUES(?,?,?,?,?)",
          (public_id,request.user["id"],round(total,2),"PAYMENT_PENDING",datetime.utcnow().isoformat()))
        oid=cur.lastrowid
        for p,qty in lines:
            c.execute("INSERT INTO order_items(order_id,product_id,product_name,quantity,unit_price) VALUES(?,?,?,?,?)",
              (oid,p["id"],p["name"],qty,p["price"]))
    return jsonify(order={"id":oid,"public_id":public_id,"total":round(total,2),"status":"PAYMENT_PENDING"}),201

@app.post("/api/payments/create-order")
@auth_required
def payment_create():
    if not RAZORPAY_KEY_ID or not RAZORPAY_KEY_SECRET:
        return jsonify(error="Payment gateway is not configured yet. Add Razorpay TEST keys to .env first."),503
    d=request.get_json(silent=True) or {}
    try: oid=int(d.get("order_id"))
    except Exception:return jsonify(error="Invalid order."),400
    with db() as c:
        order=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(oid,request.user["id"])).fetchone()
    if not order:return jsonify(error="Order not found."),404
    if order["status"]!="PAYMENT_PENDING":return jsonify(error="This order is not awaiting payment."),409
    payload={"amount":int(round(order["total"]*100)),"currency":"INR","receipt":order["public_id"],
             "notes":{"agriconnect_order_id":str(oid)}}
    try:
        resp=requests.post("https://api.razorpay.com/v1/orders",auth=(RAZORPAY_KEY_ID,RAZORPAY_KEY_SECRET),
                           json=payload,timeout=20)
        data=resp.json()
        if resp.status_code>=400:return jsonify(error=data.get("error",{}).get("description","Gateway order creation failed.")),502
    except requests.RequestException:return jsonify(error="Could not reach the payment gateway."),502
    with db() as c:c.execute("UPDATE orders SET razorpay_order_id=? WHERE id=?",(data["id"],oid))
    return jsonify(key_id=RAZORPAY_KEY_ID,razorpay_order_id=data["id"],amount=payload["amount"],currency="INR")

@app.post("/api/payments/verify")
@auth_required
def payment_verify():
    d=request.get_json(silent=True) or {}
    payid=str(d.get("razorpay_payment_id","")); r_order=str(d.get("razorpay_order_id",""))
    signature=str(d.get("razorpay_signature",""))
    try: oid=int(d.get("order_id"))
    except Exception:return jsonify(error="Invalid order."),400
    with db() as c:
        order=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(oid,request.user["id"])).fetchone()
    if not order or not order["razorpay_order_id"] or order["razorpay_order_id"]!=r_order:
        return jsonify(error="Payment/order details do not match."),400
    message=f"{r_order}|{payid}".encode()
    expected=hmac.new(RAZORPAY_KEY_SECRET.encode(),message,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,signature):return jsonify(error="Payment signature verification failed."),400
    # Signature proves checkout response integrity; also query Razorpay for captured status.
    try:
        resp=requests.get(f"https://api.razorpay.com/v1/payments/{payid}",
                          auth=(RAZORPAY_KEY_ID,RAZORPAY_KEY_SECRET),timeout=20)
        payment=resp.json()
        if resp.status_code>=400 or payment.get("status")!="captured":
            return jsonify(error="Payment is not captured yet. Order remains pending."),409
        if payment.get("order_id")!=r_order:return jsonify(error="Payment is linked to a different order."),400
    except requests.RequestException:return jsonify(error="Could not confirm payment status. Please retry."),502
    with db() as c:
        c.execute("UPDATE orders SET status='PAID',razorpay_payment_id=? WHERE id=?",(payid,oid))
        rows=c.execute("SELECT product_id,quantity FROM order_items WHERE order_id=?",(oid,)).fetchall()
        for row in rows:c.execute("UPDATE products SET stock=MAX(0,stock-?) WHERE id=?",(row["quantity"],row["product_id"]))
    return jsonify(status="PAID",message="Payment verified and order confirmed.")

@app.get("/api/orders")
@auth_required
def my_orders():
    with db() as c:
        rows=c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC",(request.user["id"],)).fetchall()
        result=[]
        for o in rows:
            its=c.execute("SELECT product_name,quantity,unit_price FROM order_items WHERE order_id=?",(o["id"],)).fetchall()
            result.append({**dict(o),"items":[dict(i) for i in its]})
    return jsonify(orders=result)

def build_models():
    data=pd.read_csv(ROOT/"data"/"market_history.csv")
    price_model=RandomForestRegressor(n_estimators=160,random_state=42)
    demand_model=RandomForestRegressor(n_estimators=160,random_state=42)
    # crop encoded with a stable mapping derived from the bundled training file
    crops=sorted(data.crop.unique().tolist()); mapping={name:i for i,name in enumerate(crops)}
    X=data[["crop","month","year"]].copy(); X["crop"]=X["crop"].map(mapping)
    price_model.fit(X,data["price_per_kg"])
    demand_model.fit(X,data["demand_kg"])
    return price_model,demand_model,mapping

PRICE_MODEL,DEMAND_MODEL,CROP_MAP=build_models()

@app.get("/api/ai/forecast")
def forecast():
    crop=str(request.args.get("crop","Tomato")).title()
    if crop not in CROP_MAP:return jsonify(error="No sample training data for this crop."),404
    now=datetime.now(); forecasts=[]
    for offset in (1,2,3):
        month=now.month+offset; year=now.year+(month-1)//12; month=(month-1)%12+1
        x=[[CROP_MAP[crop],month,year]]
        forecasts.append({"month":calendar.month_abbr[month],"year":year,
          "price_per_kg":round(max(1,float(PRICE_MODEL.predict(x)[0])),2),
          "demand_kg":int(max(0,round(float(DEMAND_MODEL.predict(x)[0]))))})
    return jsonify(crop=crop,next_month_price=forecasts[0]["price_per_kg"],
      next_month_demand=forecasts[0]["demand_kg"],forecasts=forecasts,
      model="RandomForestRegressor",dataset="Bundled synthetic demonstration data")

@app.get("/api/ai/recommendations")
def ai_recommendations():
    """Return catalogue recommendations, personalized from a signed-in consumer's paid order history."""
    token=request.headers.get("Authorization","")
    user_id=None
    if token.startswith("Bearer "):
        token_hash=hashlib.sha256(token[7:].encode()).hexdigest()
        with db() as c:
            session=c.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires_at>?",
                (token_hash,datetime.utcnow().isoformat())).fetchone()
            if session: user_id=session["user_id"]
    with db() as c:
        rows=c.execute("SELECT p.*, COALESCE(SUM(CASE WHEN o.status='PAID' THEN oi.quantity ELSE 0 END),0) sold FROM products p "
          "LEFT JOIN order_items oi ON oi.product_id=p.id "
          "LEFT JOIN orders o ON o.id=oi.order_id AND o.status='PAID' "
          "WHERE p.stock>0 GROUP BY p.id ORDER BY sold DESC, p.created_at DESC").fetchall()
        purchased_categories=[]
        if user_id:
            hist=c.execute("SELECT p.category, SUM(oi.quantity) qty FROM order_items oi "
              "JOIN orders o ON o.id=oi.order_id JOIN products p ON p.id=oi.product_id "
              "WHERE o.user_id=? AND o.status='PAID' GROUP BY p.category ORDER BY qty DESC",(user_id,)).fetchall()
            purchased_categories=[r["category"] for r in hist]
    products=[dict(r) for r in rows]
    if purchased_categories:
        rank={cat:i for i,cat in enumerate(purchased_categories)}
        products.sort(key=lambda p:(rank.get(p.get("category"),999),-int(p.get("sold",0))))
        reason="Based on categories in your completed purchases"
    else:
        reason="Popular and recently listed products; recommendations become personalized after purchases"
    category=request.args.get("category","").strip()
    if category and category.lower()!="all":
        products=[p for p in products if str(p.get("category","")).lower()==category.lower()]
    return jsonify(recommendations=products[:6],reason=reason,
      personalized=bool(purchased_categories),history_available=bool(purchased_categories))

@app.get("/<path:path>")
def static_files(path):
    return send_from_directory(ROOT,path)

if __name__=="__main__":
    init_db()
    app.run(host="127.0.0.1",port=int(os.getenv("PORT","5000")),debug=False)
