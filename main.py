import sys, os, sqlite3, hashlib, secrets, shutil, csv
from datetime import datetime, date
from pathlib import Path
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont, QAction
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,
    QLabel,QLineEdit,QPushButton,QMessageBox,QTableWidget,QTableWidgetItem,QTabWidget,QComboBox,
    QSpinBox,QDoubleSpinBox,QTextEdit,QHeaderView,QInputDialog,QFileDialog,QGroupBox,QGridLayout)
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtGui import QTextDocument

APP_DIR = Path(os.getenv('APPDATA', str(Path.home()))) / 'RestaurantPOS'
APP_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = APP_DIR / 'restaurant.db'
IMG_DIR = APP_DIR / 'images'; IMG_DIR.mkdir(exist_ok=True)

def now(): return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
def money(v): return f'{float(v):,.0f}'
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), 240000).hex()
    return salt, digest

class Store:
    def __init__(self):
        self.db=sqlite3.connect(DB_PATH); self.db.row_factory=sqlite3.Row; self.db.execute('PRAGMA foreign_keys=ON')
        self.init()
    def init(self):
        c=self.db.cursor()
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, salt TEXT, pw_hash TEXT, role TEXT, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, category_id INTEGER, price REAL, active INTEGER DEFAULT 1, image TEXT, FOREIGN KEY(category_id) REFERENCES categories(id));
        CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT, phone TEXT UNIQUE, email TEXT, address TEXT, birthday TEXT);
        CREATE TABLE IF NOT EXISTS dining_tables(id INTEGER PRIMARY KEY, name TEXT UNIQUE, status TEXT DEFAULT 'آزاد');
        CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, order_no INTEGER, created_at TEXT, order_type TEXT, table_name TEXT, customer_id INTEGER, subtotal REAL, discount REAL, tax REAL, service REAL, total REAL, payment_method TEXT, status TEXT, notes TEXT);
        CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER, product_name TEXT, qty INTEGER, unit_price REAL, note TEXT, FOREIGN KEY(order_id) REFERENCES orders(id));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        ''')
        if not c.execute('SELECT id FROM users LIMIT 1').fetchone():
            salt,d=hash_pw('admin1234'); c.execute('INSERT INTO users(username,salt,pw_hash,role) VALUES(?,?,?,?)',('admin',salt,d,'مدیر'))
        for k,v in [('restaurant_name','رستوران من'),('next_order','1001'),('tax_percent','0'),('service_percent','0')]:
            c.execute('INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)',(k,v))
        self.db.commit()
    def setting(self,k,default=''):
        r=self.db.execute('SELECT value FROM settings WHERE key=?',(k,)).fetchone(); return r['value'] if r else default
    def set_setting(self,k,v): self.db.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)',(k,str(v))); self.db.commit()
    def verify(self,u,p):
        r=self.db.execute('SELECT * FROM users WHERE username=? AND active=1',(u,)).fetchone()
        if not r:return None
        return r if hash_pw(p,r['salt'])[1]==r['pw_hash'] else None

class Login(QDialog):
    def __init__(self,store):
        super().__init__(); self.store=store; self.user=None; self.setWindowTitle('ورود به صندوق رستوران'); self.setFixedWidth(360)
        l=QVBoxLayout(self); l.addWidget(QLabel('<h2>صندوق رستوران</h2>'))
        f=QFormLayout(); self.u=QLineEdit('admin'); self.p=QLineEdit(); self.p.setEchoMode(QLineEdit.Password)
        f.addRow('نام کاربری',self.u); f.addRow('رمز عبور',self.p); l.addLayout(f)
        b=QPushButton('ورود'); b.clicked.connect(self.login); l.addWidget(b); self.p.returnPressed.connect(self.login)
        l.addWidget(QLabel('ورود اولیه: admin / admin1234  — پس از ورود رمز را تغییر دهید.'))
    def login(self):
        self.user=self.store.verify(self.u.text().strip(),self.p.text())
        if self.user:self.accept()
        else: QMessageBox.warning(self,'خطا','نام کاربری یا رمز عبور اشتباه است.')

class POS(QMainWindow):
    def __init__(self,store,user):
        super().__init__(); self.s=store; self.user=user; self.cart=[]
        self.setWindowTitle('سامانه صندوق رستوران'); self.resize(1250,780); self.setLayoutDirection(Qt.RightToLeft)
        self.tabs=QTabWidget(); self.setCentralWidget(self.tabs)
        self.tabs.addTab(self.make_cashier(),'صندوق و سفارش')
        self.tabs.addTab(self.make_products(),'منو و محصولات')
        self.tabs.addTab(self.make_customers(),'مشتریان')
        self.tabs.addTab(self.make_tables(),'میزها')
        self.tabs.addTab(self.make_orders(),'سفارش‌ها')
        self.tabs.addTab(self.make_reports(),'گزارش‌ها')
        self.tabs.addTab(self.make_settings(),'تنظیمات و پشتیبان')
        self.statusBar().showMessage(f"کاربر: {user['username']} | نقش: {user['role']} | اطلاعات محلی روی همین رایانه ذخیره می‌شود")
    def table(self, headers):
        t=QTableWidget(0,len(headers)); t.setHorizontalHeaderLabels(headers); t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); t.setSelectionBehavior(QTableWidget.SelectRows); t.setEditTriggers(QTableWidget.NoEditTriggers); return t
    def make_cashier(self):
        w=QWidget(); root=QHBoxLayout(w); left=QVBoxLayout(); right=QVBoxLayout(); root.addLayout(left,3); root.addLayout(right,2)
        top=QHBoxLayout(); self.order_type=QComboBox(); self.order_type.addItems(['حضوری','بیرون‌بر','ارسال']); self.table_pick=QComboBox(); self.refresh_tables_combo()
        self.customer_phone=QLineEdit(); self.customer_phone.setPlaceholderText('شماره همراه مشتری (اختیاری)'); self.customer_phone.editingFinished.connect(self.lookup_customer)
        top.addWidget(QLabel('نوع سفارش')); top.addWidget(self.order_type); top.addWidget(QLabel('میز')); top.addWidget(self.table_pick); left.addLayout(top); left.addWidget(self.customer_phone)
        self.product_grid=QGridLayout(); self.product_box=QGroupBox('انتخاب محصول'); self.product_box.setLayout(self.product_grid); left.addWidget(self.product_box)
        self.cart_table=self.table(['محصول','تعداد','قیمت واحد','جمع','']) ; right.addWidget(self.cart_table)
        form=QFormLayout(); self.discount=QDoubleSpinBox(); self.discount.setMaximum(1e9); self.discount.valueChanged.connect(self.update_total)
        self.payment=QComboBox(); self.payment.addItems(['نقدی','کارت‌خوان','انتقال بانکی','آنلاین']); self.note=QLineEdit()
        form.addRow('تخفیف (تومان)',self.discount); form.addRow('روش پرداخت',self.payment); form.addRow('توضیحات',self.note); right.addLayout(form)
        self.total_label=QLabel('مبلغ قابل پرداخت: ۰ تومان'); self.total_label.setStyleSheet('font-size:20px;font-weight:bold'); right.addWidget(self.total_label)
        buttons=QHBoxLayout(); clear=QPushButton('خالی کردن سبد'); clear.clicked.connect(self.clear_cart); pay=QPushButton('ثبت سفارش و چاپ فیش'); pay.clicked.connect(self.checkout); buttons.addWidget(clear); buttons.addWidget(pay); right.addLayout(buttons)
        self.load_product_buttons(); return w
    def refresh_tables_combo(self):
        if not hasattr(self,'table_pick'): return
        self.table_pick.clear(); self.table_pick.addItem('بدون میز')
        self.table_pick.addItems([r['name'] for r in self.s.db.execute("SELECT name FROM dining_tables WHERE status='آزاد'")])
    def load_product_buttons(self):
        while self.product_grid.count():
            item=self.product_grid.takeAt(0); widget=item.widget()
            if widget: widget.deleteLater()
        rows=self.s.db.execute('SELECT p.*,c.name cat FROM products p LEFT JOIN categories c ON c.id=p.category_id WHERE p.active=1 ORDER BY p.name').fetchall()
        for i,r in enumerate(rows):
            b=QPushButton(f"{r['name']}\n{money(r['price'])} تومان"); b.setMinimumSize(140,72); b.clicked.connect(lambda _,x=dict(r):self.add_cart(x)); self.product_grid.addWidget(b,i//3,i%3)
    def add_cart(self,p):
        for x in self.cart:
            if x['id']==p['id']: x['qty']+=1; break
        else:self.cart.append({'id':p['id'],'name':p['name'],'price':p['price'],'qty':1,'note':''})
        self.refresh_cart()
    def refresh_cart(self):
        self.cart_table.setRowCount(len(self.cart))
        for i,x in enumerate(self.cart):
            vals=[x['name'],str(x['qty']),money(x['price']),money(x['qty']*x['price'])]
            for j,v in enumerate(vals): self.cart_table.setItem(i,j,QTableWidgetItem(v))
            b=QPushButton('−'); b.clicked.connect(lambda _,n=i:self.dec_cart(n)); self.cart_table.setCellWidget(i,4,b)
        self.update_total()
    def dec_cart(self,i):
        self.cart[i]['qty']-=1
        if self.cart[i]['qty']<=0:self.cart.pop(i)
        self.refresh_cart()
    def update_total(self):
        sub=sum(x['qty']*x['price'] for x in self.cart); disc=min(self.discount.value(),sub)
        tax=(sub-disc)*float(self.s.setting('tax_percent','0'))/100; serv=(sub-disc)*float(self.s.setting('service_percent','0'))/100
        self.total_label.setText(f'مبلغ قابل پرداخت: {money(sub-disc+tax+serv)} تومان')
    def clear_cart(self): self.cart=[]; self.refresh_cart()
    def lookup_customer(self):
        p=self.customer_phone.text().strip()
        if p:
            r=self.s.db.execute('SELECT name FROM customers WHERE phone=?',(p,)).fetchone()
            if r:self.statusBar().showMessage('مشتری شناسایی شد: '+r['name'],4000)
    def checkout(self):
        if not self.cart: QMessageBox.information(self,'سبد خالی','ابتدا محصولی انتخاب کنید.'); return
        sub=sum(x['qty']*x['price'] for x in self.cart); disc=min(self.discount.value(),sub); base=sub-disc
        tax=base*float(self.s.setting('tax_percent','0'))/100; serv=base*float(self.s.setting('service_percent','0'))/100; total=base+tax+serv
        phone=self.customer_phone.text().strip(); customer=self.s.db.execute('SELECT id FROM customers WHERE phone=?',(phone,)).fetchone() if phone else None
        no=int(self.s.setting('next_order','1001')); table=self.table_pick.currentText(); table=None if table=='بدون میز' else table
        cur=self.s.db.execute('INSERT INTO orders(order_no,created_at,order_type,table_name,customer_id,subtotal,discount,tax,service,total,payment_method,status,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(no,now(),self.order_type.currentText(),table,customer['id'] if customer else None,sub,disc,tax,serv,total,self.payment.currentText(),'ثبت‌شده',self.note.text()))
        oid=cur.lastrowid
        for x in self.cart:self.s.db.execute('INSERT INTO order_items(order_id,product_id,product_name,qty,unit_price,note) VALUES(?,?,?,?,?,?)',(oid,x['id'],x['name'],x['qty'],x['price'],x['note']))
        if table:self.s.db.execute("UPDATE dining_tables SET status='اشغال' WHERE name=?",(table,))
        self.s.set_setting('next_order',no+1); self.s.db.commit()
        self.print_receipt(no, self.cart, sub,disc,tax,serv,total,table)
        QMessageBox.information(self,'ثبت شد',f'سفارش شماره {no} ثبت شد.')
        self.clear_cart(); self.discount.setValue(0); self.note.clear(); self.refresh_tables_combo()
    def print_receipt(self,no,items,sub,disc,tax,serv,total,table):
        name=self.s.setting('restaurant_name','رستوران من')
        customer=f"<h2 align='center'>{name}</h2><p align='center'>فیش مشتری | سفارش {no}</p><p>تاریخ: {now()}<br>نوع سفارش: {self.order_type.currentText()}<br>میز: {table or '—'}</p><hr>"
        kitchen=f"<h2 align='center'>{name}</h2><p align='center'>فیش آشپزخانه | سفارش {no}</p><p>تاریخ: {now()}<br>نوع سفارش: {self.order_type.currentText()}</p><hr>"
        rows=''.join(f"<tr><td>{x['name']}</td><td>{x['qty']}</td><td>{money(x['price']*x['qty'])}</td></tr>" for x in items)
        rowsk=''.join(f"<tr><td>{x['name']}</td><td>{x['qty']}</td></tr>" for x in items)
        html=customer+f"<table width='100%' dir='rtl'>{rows}</table><hr><p>جمع: {money(sub)}<br>تخفیف: {money(disc)}<br>مالیات: {money(tax)}<br>خدمات: {money(serv)}<br><b>قابل پرداخت: {money(total)} تومان</b></p><hr style='border-top:1px dashed'>"+kitchen+f"<table width='100%' dir='rtl'>{rowsk}</table>"
        doc=QTextDocument(); doc.setDefaultFont(QFont('B Nazanin',10)); doc.setHtml(html)
        printer=QPrinter(QPrinter.HighResolution); printer.setDocName(f'Order-{no}')
        dlg=QPrintDialog(printer,self); dlg.setWindowTitle('چاپ فیش ۸۰ میلی‌متری')
        if dlg.exec()==QDialog.Accepted: doc.print_(printer)
    def make_products(self):
        w=QWidget(); l=QVBoxLayout(w); form=QHBoxLayout(); self.cat_name=QLineEdit(); self.cat_name.setPlaceholderText('نام دسته جدید'); b=QPushButton('افزودن دسته'); b.clicked.connect(self.add_category); form.addWidget(self.cat_name); form.addWidget(b); l.addLayout(form)
        f=QHBoxLayout(); self.prod_name=QLineEdit(); self.prod_name.setPlaceholderText('نام محصول'); self.prod_price=QDoubleSpinBox(); self.prod_price.setMaximum(1e9); self.prod_cat=QComboBox(); self.prod_active=QComboBox(); self.prod_active.addItems(['فعال','غیرفعال']); add=QPushButton('ثبت محصول'); add.clicked.connect(self.add_product)
        for x in [self.prod_name,self.prod_price,self.prod_cat,self.prod_active,add]:f.addWidget(x)
        l.addLayout(f); self.prod_table=self.table(['شناسه','نام','دسته','قیمت','وضعیت']); l.addWidget(self.prod_table); self.refresh_products(); return w
    def add_category(self):
        n=self.cat_name.text().strip()
        if n:
            try:self.s.db.execute('INSERT INTO categories(name) VALUES(?)',(n,)); self.s.db.commit(); self.cat_name.clear(); self.refresh_products()
            except sqlite3.IntegrityError: QMessageBox.warning(self,'تکراری','این دسته قبلاً ثبت شده است.')
    def add_product(self):
        n=self.prod_name.text().strip(); cat=self.prod_cat.currentData(); price=self.prod_price.value()
        if not n or cat is None: QMessageBox.warning(self,'اطلاعات ناقص','نام محصول و دسته را مشخص کنید.'); return
        self.s.db.execute('INSERT INTO products(name,category_id,price,active) VALUES(?,?,?,?)',(n,cat,price,1 if self.prod_active.currentIndex()==0 else 0)); self.s.db.commit(); self.prod_name.clear(); self.refresh_products(); self.load_product_buttons()
    def refresh_products(self):
        cats=self.s.db.execute('SELECT * FROM categories ORDER BY name').fetchall(); self.prod_cat.clear()
        for c in cats:self.prod_cat.addItem(c['name'],c['id'])
        rows=self.s.db.execute('SELECT p.*,c.name cat FROM products p LEFT JOIN categories c ON c.id=p.category_id ORDER BY p.id DESC').fetchall(); self.prod_table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,v in enumerate([r['id'],r['name'],r['cat'] or '',money(r['price']),'فعال' if r['active'] else 'غیرفعال']):self.prod_table.setItem(i,j,QTableWidgetItem(str(v)))
    def make_customers(self):
        w=QWidget(); l=QVBoxLayout(w); f=QHBoxLayout(); self.c_name=QLineEdit(); self.c_name.setPlaceholderText('نام'); self.c_phone=QLineEdit(); self.c_phone.setPlaceholderText('موبایل'); self.c_email=QLineEdit(); self.c_email.setPlaceholderText('ایمیل'); self.c_address=QLineEdit(); self.c_address.setPlaceholderText('آدرس'); self.c_bday=QLineEdit(); self.c_bday.setPlaceholderText('تولد'); b=QPushButton('ثبت مشتری'); b.clicked.connect(self.add_customer)
        for x in [self.c_name,self.c_phone,self.c_email,self.c_address,self.c_bday,b]:f.addWidget(x)
        l.addLayout(f); self.c_table=self.table(['نام','موبایل','ایمیل','آدرس','تولد']); l.addWidget(self.c_table); self.refresh_customers(); return w
    def add_customer(self):
        if not self.c_name.text().strip() or not self.c_phone.text().strip(): QMessageBox.warning(self,'ناقص','نام و موبایل الزامی است.'); return
        try:self.s.db.execute('INSERT INTO customers(name,phone,email,address,birthday) VALUES(?,?,?,?,?)',(self.c_name.text(),self.c_phone.text(),self.c_email.text(),self.c_address.text(),self.c_bday.text())); self.s.db.commit(); self.refresh_customers()
        except sqlite3.IntegrityError: QMessageBox.warning(self,'تکراری','این شماره همراه قبلاً ثبت شده است.')
    def refresh_customers(self):
        rows=self.s.db.execute('SELECT * FROM customers ORDER BY id DESC').fetchall(); self.c_table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,k in enumerate(['name','phone','email','address','birthday']):self.c_table.setItem(i,j,QTableWidgetItem(r[k] or ''))
    def make_tables(self):
        w=QWidget(); l=QVBoxLayout(w); f=QHBoxLayout(); self.table_name=QLineEdit(); self.table_name.setPlaceholderText('نام میز'); b=QPushButton('افزودن میز'); b.clicked.connect(self.add_table); refresh=QPushButton('به‌روزرسانی'); refresh.clicked.connect(self.refresh_dining); free=QPushButton('آزاد کردن میز انتخاب‌شده'); free.clicked.connect(self.free_table); f.addWidget(self.table_name); f.addWidget(b); f.addWidget(refresh); f.addWidget(free); l.addLayout(f); self.d_table=self.table(['شناسه','میز','وضعیت']); l.addWidget(self.d_table); self.refresh_dining(); return w
    def add_table(self):
        try:self.s.db.execute('INSERT INTO dining_tables(name) VALUES(?)',(self.table_name.text().strip(),)); self.s.db.commit(); self.refresh_dining(); self.refresh_tables_combo()
        except sqlite3.IntegrityError: QMessageBox.warning(self,'خطا','نام میز تکراری یا خالی است.')
    def refresh_dining(self):
        rows=self.s.db.execute('SELECT * FROM dining_tables').fetchall(); self.d_table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,v in enumerate([r['id'],r['name'],r['status']]):self.d_table.setItem(i,j,QTableWidgetItem(str(v)))
    def free_table(self):
        row=self.d_table.currentRow()
        if row<0:return
        name=self.d_table.item(row,1).text(); self.s.db.execute("UPDATE dining_tables SET status='آزاد' WHERE name=?",(name,)); self.s.db.commit(); self.refresh_dining(); self.refresh_tables_combo()
    def make_orders(self):
        w=QWidget(); l=QVBoxLayout(w); b=QPushButton('به‌روزرسانی فهرست'); b.clicked.connect(self.refresh_orders); l.addWidget(b); self.o_table=self.table(['شماره','تاریخ','نوع','میز','مبلغ','پرداخت','وضعیت']); l.addWidget(self.o_table); self.refresh_orders(); return w
    def refresh_orders(self):
        rows=self.s.db.execute('SELECT * FROM orders ORDER BY id DESC LIMIT 500').fetchall(); self.o_table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,v in enumerate([r['order_no'],r['created_at'],r['order_type'],r['table_name'] or '',money(r['total']),r['payment_method'],r['status']]):self.o_table.setItem(i,j,QTableWidgetItem(str(v)))
    def make_reports(self):
        w=QWidget(); l=QVBoxLayout(w); b=QPushButton('محاسبه گزارش امروز'); b.clicked.connect(self.report_today); l.addWidget(b); self.report_text=QTextEdit(); self.report_text.setReadOnly(True); l.addWidget(self.report_text); return w
    def report_today(self):
        d=date.today().isoformat(); rows=self.s.db.execute("SELECT COUNT(*) n,COALESCE(SUM(total),0) total FROM orders WHERE substr(created_at,1,10)=? AND status!='لغو'",(d,)).fetchone()
        pay=self.s.db.execute("SELECT payment_method, SUM(total) total FROM orders WHERE substr(created_at,1,10)=? AND status!='لغو' GROUP BY payment_method",(d,)).fetchall()
        best=self.s.db.execute("SELECT product_name,SUM(qty) q FROM order_items i JOIN orders o ON o.id=i.order_id WHERE substr(o.created_at,1,10)=? GROUP BY product_name ORDER BY q DESC LIMIT 10",(d,)).fetchall()
        self.report_text.setText(f"گزارش روز {d}\nتعداد سفارش: {rows['n']}\nفروش کل: {money(rows['total'])} تومان\n\nفروش بر اساس روش پرداخت:\n"+'\n'.join(f"{r['payment_method']}: {money(r['total'])}" for r in pay)+'\n\nپرفروش‌ها:\n'+'\n'.join(f"{r['product_name']}: {r['q']} عدد" for r in best))
    def make_settings(self):
        w=QWidget(); l=QVBoxLayout(w); f=QFormLayout(); self.rest_name=QLineEdit(self.s.setting('restaurant_name')); self.tax=QDoubleSpinBox(); self.tax.setMaximum(100); self.tax.setValue(float(self.s.setting('tax_percent','0'))); self.service=QDoubleSpinBox(); self.service.setMaximum(100); self.service.setValue(float(self.s.setting('service_percent','0'))); self.nextno=QSpinBox(); self.nextno.setMaximum(999999999); self.nextno.setValue(int(self.s.setting('next_order','1001')))
        f.addRow('نام رستوران',self.rest_name); f.addRow('مالیات (%)',self.tax); f.addRow('حق خدمات (%)',self.service); f.addRow('شماره سفارش بعدی',self.nextno); l.addLayout(f); b=QPushButton('ذخیره تنظیمات'); b.clicked.connect(self.save_settings); l.addWidget(b)
        backup=QPushButton('تهیه نسخه پشتیبان'); backup.clicked.connect(self.backup); restore=QPushButton('بازیابی نسخه پشتیبان'); restore.clicked.connect(self.restore); passwd=QPushButton('تغییر رمز عبور مدیر'); passwd.clicked.connect(self.change_password)
        l.addWidget(backup); l.addWidget(restore); l.addWidget(passwd); l.addWidget(QLabel(f'مسیر پایگاه داده: {DB_PATH}')); return w
    def save_settings(self):
        for k,v in [('restaurant_name',self.rest_name.text()),('tax_percent',self.tax.value()),('service_percent',self.service.value()),('next_order',self.nextno.value())]:self.s.set_setting(k,v)
        QMessageBox.information(self,'ذخیره شد','تنظیمات ذخیره شد.')
    def backup(self):
        p,_=QFileDialog.getSaveFileName(self,'ذخیره پشتیبان','restaurant_backup.db','SQLite DB (*.db)')
        if p: self.s.db.commit(); shutil.copy2(DB_PATH,p); QMessageBox.information(self,'پشتیبان','نسخه پشتیبان تهیه شد.')
    def restore(self):
        p,_=QFileDialog.getOpenFileName(self,'انتخاب فایل پشتیبان','','SQLite DB (*.db)')
        if p and QMessageBox.question(self,'تأیید','اطلاعات فعلی با نسخه پشتیبان جایگزین شود؟')==QMessageBox.Yes:
            self.s.db.close(); shutil.copy2(p,DB_PATH); self.s.db=sqlite3.connect(DB_PATH); self.s.db.row_factory=sqlite3.Row; self.s.db.execute('PRAGMA foreign_keys=ON'); QMessageBox.information(self,'بازیابی','بازیابی انجام شد. برنامه را ببندید و دوباره اجرا کنید.')
    def change_password(self):
        old,ok=QInputDialog.getText(self,'تغییر رمز','رمز فعلی:',QLineEdit.Password)
        if not ok:return
        if not self.s.verify(self.user['username'],old): QMessageBox.warning(self,'خطا','رمز فعلی اشتباه است.'); return
        new,ok=QInputDialog.getText(self,'تغییر رمز','رمز جدید:',QLineEdit.Password)
        if not ok or len(new)<8: QMessageBox.warning(self,'خطا','رمز جدید باید حداقل ۸ نویسه باشد.'); return
        salt,d=hash_pw(new); self.s.db.execute('UPDATE users SET salt=?,pw_hash=? WHERE id=?',(salt,d,self.user['id'])); self.s.db.commit(); QMessageBox.information(self,'انجام شد','رمز عبور تغییر کرد.')

def main():
    app=QApplication(sys.argv); app.setLayoutDirection(Qt.RightToLeft); app.setFont(QFont('Segoe UI',10))
    store=Store(); login=Login(store)
    if login.exec()!=QDialog.Accepted: return
    win=POS(store,login.user); win.show(); sys.exit(app.exec())
if __name__=='__main__': main()
