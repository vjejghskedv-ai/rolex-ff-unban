import os, sqlite3, uuid, secrets, logging, requests
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from flask import Flask, request, redirect, url_for, session, flash, render_template, send_from_directory, abort
from werkzeug.utils import secure_filename
from cryptography.fernet import Fernet, InvalidToken

BASE = Path(__file__).resolve().parent
UPLOAD_DIR = BASE / 'uploads'
UPLOAD_DIR.mkdir(exist_ok=True)
DB_PATH = BASE / 'rolex.db'
ALLOWED = {'png','jpg','jpeg','webp','pdf'}
app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET', '')
if not app.secret_key:
    app.secret_key = secrets.token_urlsafe(48)
    logging.warning('FLASK_SECRET is not set; sessions will reset on restart. Set it in production.')
ADMIN_ID = os.environ.get('ADMIN_ID', '7538021889')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', '')
PUBLIC_BASE_URL = os.environ.get('PUBLIC_BASE_URL', '').rstrip('/')
BOT_SETUP_FEE = int(os.environ.get('BOT_SETUP_FEE', '150'))
APP_FEE = int(os.environ.get('APP_FEE', '0'))
UPI_ID = os.environ.get('UPI_ID', '')
UPI_NAME = os.environ.get('UPI_NAME', 'ROLEX FF UNBAN')
ENC_KEY = os.environ.get('APP_ENCRYPTION_KEY', '')
fernet = None
if ENC_KEY:
    try: fernet = Fernet(ENC_KEY.encode())
    except Exception: logging.exception('Invalid APP_ENCRYPTION_KEY')


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS applications (
          id TEXT PRIMARY KEY, uid TEXT NOT NULL, utr TEXT NOT NULL, receipt TEXT NOT NULL,
          amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING', note TEXT DEFAULT '', created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS bot_requests (
          id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, bot_token_enc TEXT NOT NULL, bot_username TEXT DEFAULT '',
          utr TEXT NOT NULL, receipt TEXT NOT NULL, amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
          note TEXT DEFAULT '', webhook_secret TEXT NOT NULL, created TEXT NOT NULL);
        ''')
        defaults = {'upi_id': UPI_ID, 'upi_name': UPI_NAME, 'app_fee': str(APP_FEE), 'bot_fee': str(BOT_SETUP_FEE), 'qr_file': ''}
        for k,v in defaults.items(): c.execute('INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)',(k,v))


def setting(key, default=''):
    with db() as c:
        r=c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
        return r['value'] if r else default


def save_setting(key, value):
    with db() as c: c.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,str(value)))


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get('admin_ok'): return redirect(url_for('admin_login'))
        return fn(*a, **kw)
    return wrapper


def allowed_file(name): return '.' in name and name.rsplit('.',1)[1].lower() in ALLOWED


def store_upload(file, prefix):
    if not file or not file.filename: return None
    if not allowed_file(file.filename): raise ValueError('Allowed formats: PNG, JPG, WEBP, PDF')
    ext=file.filename.rsplit('.',1)[1].lower()
    name=f'{prefix}_{uuid.uuid4().hex}.{ext}'
    file.save(UPLOAD_DIR/name)
    return name


def payment_uri(amount):
    upi=setting('upi_id')
    if not upi: return ''
    from urllib.parse import urlencode
    return 'upi://pay?'+urlencode({'pa':upi,'pn':setting('upi_name'),'am':str(amount),'cu':'INR','tn':'ROLEX FF UNBAN'})


def encrypt_token(token):
    if not fernet: raise RuntimeError('Admin has not configured APP_ENCRYPTION_KEY. Bot requests are temporarily unavailable.')
    return fernet.encrypt(token.encode()).decode()


def activate_bot(bot_request):
    """Register a Telegram webhook. Customer bot responds with a link to its portal."""
    if not PUBLIC_BASE_URL: raise RuntimeError('PUBLIC_BASE_URL must be configured before activating bots.')
    token=fernet.decrypt(bot_request['bot_token_enc'].encode()).decode()
    secret=bot_request['webhook_secret']
    webhook=f"{PUBLIC_BASE_URL}/telegram/{bot_request['id']}/{secret}"
    r=requests.post(f'https://api.telegram.org/bot{token}/setWebhook',json={'url':webhook,'secret_token':secret},timeout=15)
    data=r.json()
    if not data.get('ok'): raise RuntimeError(data.get('description','Telegram webhook setup failed'))


def telegram_send(token, chat_id, text, keyboard=None):
    payload={'chat_id':chat_id,'text':text}
    if keyboard: payload['reply_markup']={'inline_keyboard':keyboard}
    requests.post(f'https://api.telegram.org/bot{token}/sendMessage',json=payload,timeout=10)


@app.get('/')
def home():
    return render_template('home.html', app_fee=int(setting('app_fee','0')), bot_fee=int(setting('bot_fee','150')), upi=setting('upi_id'), payment_uri=payment_uri(int(setting('app_fee','0'))), qr_file=setting('qr_file'))

@app.post('/apply')
def apply():
    uid=request.form.get('uid','').strip()
    utr=request.form.get('utr','').strip()
    if not uid or len(uid)>40 or not utr:
        flash('UID aur UTR dono bharna zaroori hai.'); return redirect(url_for('home'))
    try: receipt=store_upload(request.files.get('receipt'),'app_receipt')
    except ValueError as e: flash(str(e)); return redirect(url_for('home'))
    if not receipt: flash('Payment screenshot upload karein.'); return redirect(url_for('home'))
    rid=uuid.uuid4().hex[:12]
    with db() as c: c.execute('INSERT INTO applications(id,uid,utr,receipt,amount,status,created) VALUES(?,?,?,?,?,?,?)',(rid,uid,utr,receipt,int(setting('app_fee','0')),'PENDING',datetime.now(timezone.utc).isoformat()))
    flash(f'Application submit ho gayi. Reference: {rid}. Status page par check karein.')
    return redirect(url_for('status', rid=rid))

@app.get('/status/<rid>')
def status(rid):
    with db() as c: row=c.execute('SELECT id,uid,status,note,created FROM applications WHERE id=?',(rid,)).fetchone()
    if not row: abort(404)
    return render_template('status.html', row=row)

@app.get('/make-bot')
def make_bot():
    return render_template('make_bot.html', fee=int(setting('bot_fee','150')), upi=setting('upi_id'), payment_uri=payment_uri(int(setting('bot_fee','150'))), qr_file=setting('qr_file'))

@app.post('/make-bot')
def submit_bot():
    owner=request.form.get('owner_id','').strip()
    token=request.form.get('bot_token','').strip()
    utr=request.form.get('utr','').strip()
    if not owner.isdigit() or not token or not utr:
        flash('Telegram Admin ID, Bot Token aur UTR sahi bharein.'); return redirect(url_for('make_bot'))
    try:
        enc=encrypt_token(token)
        # Validate token with Telegram without exposing it in logs or pages.
        check=requests.get(f'https://api.telegram.org/bot{token}/getMe',timeout=12).json()
        if not check.get('ok'): raise ValueError('Bot Token valid nahi hai. BotFather se dobara check karein.')
        username=check['result'].get('username','')
        receipt=store_upload(request.files.get('receipt'),'bot_receipt')
        if not receipt: raise ValueError('Payment screenshot upload karein.')
    except (RuntimeError, ValueError, requests.RequestException) as e:
        flash(str(e)); return redirect(url_for('make_bot'))
    rid=uuid.uuid4().hex[:12]
    with db() as c: c.execute('INSERT INTO bot_requests(id,owner_id,bot_token_enc,bot_username,utr,receipt,amount,status,webhook_secret,created) VALUES(?,?,?,?,?,?,?,?,?,?)',(rid,owner,enc,username,utr,receipt,int(setting('bot_fee','150')),'PENDING',secrets.token_urlsafe(24),datetime.now(timezone.utc).isoformat()))
    flash(f'Bot request submit ho gayi. Reference: {rid}. Admin payment verify karke approve karega.')
    return redirect(url_for('bot_status',rid=rid))

@app.get('/bot-status/<rid>')
def bot_status(rid):
    with db() as c: row=c.execute('SELECT id,owner_id,bot_username,status,note,created FROM bot_requests WHERE id=?',(rid,)).fetchone()
    if not row: abort(404)
    return render_template('status.html', row=row, bot=True)

@app.get('/admin')
def admin_login(): return render_template('admin_login.html')

@app.post('/admin/login')
def admin_login_post():
    if not ADMIN_PASSWORD:
        flash('ADMIN_PASSWORD environment variable set nahi hai.'); return redirect(url_for('admin_login'))
    if secrets.compare_digest(request.form.get('password',''),ADMIN_PASSWORD):
        session['admin_ok']=True; return redirect(url_for('admin_panel'))
    flash('Password galat hai.'); return redirect(url_for('admin_login'))

@app.get('/admin/panel')
@admin_required
def admin_panel():
    with db() as c:
        apps=c.execute('SELECT * FROM applications ORDER BY created DESC LIMIT 100').fetchall()
        bots=c.execute('SELECT * FROM bot_requests ORDER BY created DESC LIMIT 100').fetchall()
    return render_template('admin.html', apps=apps,bots=bots,upi=setting('upi_id'),upi_name=setting('upi_name'),app_fee=setting('app_fee'),bot_fee=setting('bot_fee'))

@app.post('/admin/review/<kind>/<rid>/<action>')
@admin_required
def review(kind,rid,action):
    if action not in {'approve','reject'} or kind not in {'app','bot'}: abort(404)
    table='applications' if kind=='app' else 'bot_requests'
    with db() as c: row=c.execute(f'SELECT * FROM {table} WHERE id=?',(rid,)).fetchone()
    if not row: abort(404)
    note=request.form.get('note','').strip()[:300]
    if kind=='bot' and action=='approve':
        try: activate_bot(row)
        except Exception as e:
            logging.exception('Bot activation failed')
            flash('Approval nahi hua: '+str(e)); return redirect(url_for('admin_panel'))
    with db() as c: c.execute(f'UPDATE {table} SET status=?,note=? WHERE id=?',('APPROVED' if action=='approve' else 'REJECTED',note,rid))
    flash('Request '+('approved' if action=='approve' else 'rejected')+'.')
    return redirect(url_for('admin_panel'))

@app.post('/admin/settings')
@admin_required
def admin_settings():
    save_setting('upi_id',request.form.get('upi_id','').strip())
    save_setting('upi_name',request.form.get('upi_name','ROLEX FF UNBAN').strip())
    for k in ('app_fee','bot_fee'):
        try: val=max(0,min(100000,int(request.form.get(k,'0'))))
        except ValueError: val=0
        save_setting(k,val)
    try:
        qr=store_upload(request.files.get('qr'),'payment_qr')
        if qr: save_setting('qr_file',qr)
    except ValueError as e: flash(str(e)); return redirect(url_for('admin_panel'))
    flash('Payment settings saved.'); return redirect(url_for('admin_panel'))

@app.get('/uploads/<name>')
@admin_required
def private_upload(name):
    # Receipt images are admin-only. Never publish them as public URLs.
    return send_from_directory(UPLOAD_DIR,name,as_attachment=False)

@app.get('/payment-qr')
def payment_qr():
    name=setting('qr_file')
    if not name: abort(404)
    return send_from_directory(UPLOAD_DIR,name)

@app.get('/logout')
def logout(): session.clear(); return redirect(url_for('admin_login'))

@app.post('/telegram/<rid>/<secret>')
def telegram_webhook(rid,secret):
    with db() as c: row=c.execute('SELECT * FROM bot_requests WHERE id=?',(rid,)).fetchone()
    if not row or row['status']!='APPROVED' or not secrets.compare_digest(row['webhook_secret'],secret): abort(404)
    try:
        data=request.get_json(force=True)
        msg=data.get('message') or data.get('edited_message') or {}
        chat=msg.get('chat',{}).get('id'); text_in=(msg.get('text') or '').strip()
        if chat and text_in:
            token=fernet.decrypt(row['bot_token_enc'].encode()).decode()
            portal=f"{PUBLIC_BASE_URL}/customer/{rid}" if PUBLIC_BASE_URL else url_for('customer_portal',rid=rid,_external=True)
            keyboard=[[{'text':'Open UID Application & Payment','url':portal}]]
            telegram_send(token,chat,'Welcome! ROLEX FF UNBAN independent application portal. Yahan UID application aur payment status submit/check kar sakte hain. Unban ka koi guarantee nahi hai.',keyboard)
    except Exception: logging.exception('Telegram webhook handling failed')
    return {'ok':True}

@app.get('/customer/<rid>')
def customer_portal(rid):
    with db() as c: row=c.execute("SELECT id,status FROM bot_requests WHERE id=?",(rid,)).fetchone()
    if not row or row['status']!='APPROVED': abort(404)
    return redirect(url_for('home'))

@app.errorhandler(413)
def too_large(e): return 'File too large. Maximum upload size is 5 MB.',413

app.config['MAX_CONTENT_LENGTH']=5*1024*1024
init_db()

if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.environ.get('PORT','5000')))
