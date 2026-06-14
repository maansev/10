"""
HelpDesk Pro — Система учёта заявок на техническую поддержку
Тема 10 | Специальность 09.02.07
Разработано на Python + CustomTkinter + SQLite
"""

import customtkinter as ctk
import sqlite3
import hashlib
import os
import csv
from datetime import datetime
from tkinter import messagebox, ttk, filedialog
import tkinter as tk

# ─────────────────────────────────────────
#  КОНСТАНТЫ / ПАЛИТРА
# ─────────────────────────────────────────
APP_TITLE  = "HelpDesk Pro"
DB_FILE    = "helpdesk.db"
APP_W, APP_H = 1280, 780

ROLES      = ["admin", "support", "user"]
STATUSES   = ["Новая", "В работе", "Ожидание", "Закрыта"]
PRIORITIES = ["Низкий", "Средний", "Высокий", "Критический"]
CATEGORIES = ["Оборудование", "Программное обеспечение", "Сеть", "Безопасность", "Другое"]

PRIORITY_COLOR = {
    "Низкий":      "#4CAF50",
    "Средний":     "#FF9800",
    "Высокий":     "#F44336",
    "Критический": "#9C27B0",
}
STATUS_COLOR = {
    "Новая":    "#2196F3",
    "В работе": "#FF9800",
    "Ожидание": "#9E9E9E",
    "Закрыта":  "#4CAF50",
}

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


# ─────────────────────────────────────────
#  БАЗА ДАННЫХ
# ─────────────────────────────────────────
class Database:
    def __init__(self, path=DB_FILE):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._migrate()
        self._seed()

    def _migrate(self):
        c = self.conn
        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role     TEXT NOT NULL DEFAULT 'user',
                fullname TEXT DEFAULT '',
                email    TEXT DEFAULT '',
                created  TEXT DEFAULT (datetime('now','localtime'))
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT NOT NULL,
                description TEXT DEFAULT '',
                status      TEXT NOT NULL DEFAULT 'Новая',
                priority    TEXT NOT NULL DEFAULT 'Средний',
                category    TEXT NOT NULL DEFAULT 'Другое',
                author_id   INTEGER REFERENCES users(id),
                assigned_id INTEGER REFERENCES users(id),
                created     TEXT DEFAULT (datetime('now','localtime')),
                updated     TEXT DEFAULT (datetime('now','localtime')),
                closed      TEXT
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS comments (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER REFERENCES tickets(id),
                user_id   INTEGER REFERENCES users(id),
                text      TEXT NOT NULL,
                created   TEXT DEFAULT (datetime('now','localtime'))
            )""")
        c.commit()

    def _seed(self):
        """Создаём дефолтных пользователей если БД пустая"""
        if self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            for uname, pwd, role, full in [
                ("admin",   "admin123",   "admin",   "Администратор"),
                ("support", "support123", "support", "Иванов Иван"),
                ("user",    "user123",    "user",    "Петров Пётр"),
            ]:
                self.add_user(uname, pwd, role, full, "")
            # несколько тестовых заявок
            u = self.get_user_by_name("user")
            s = self.get_user_by_name("support")
            samples = [
                ("Не работает принтер", "HP LaserJet не печатает, мигает красный индикатор",
                 "Новая", "Высокий", "Оборудование", u["id"], None),
                ("Не открывается 1С", "При запуске вылетает ошибка лицензии",
                 "В работе", "Критический", "Программное обеспечение", u["id"], s["id"]),
                ("Медленный интернет", "Скорость упала до 1 Мбит после перезагрузки роутера",
                 "Ожидание", "Средний", "Сеть", u["id"], s["id"]),
                ("Забыл пароль от почты", "Нужен сброс пароля corporate@mail.ru",
                 "Закрыта", "Низкий", "Другое", u["id"], s["id"]),
                ("Вирус на ПК", "Антивирус нашёл угрозу, ПК зависает",
                 "Новая", "Критический", "Безопасность", u["id"], None),
            ]
            for t in samples:
                self.conn.execute(
                    "INSERT INTO tickets(title,description,status,priority,category,author_id,assigned_id) VALUES(?,?,?,?,?,?,?)",
                    t)
            self.conn.commit()

    # ── Users ──
    def _hash(self, pwd): return hashlib.sha256(pwd.encode()).hexdigest()

    def add_user(self, username, password, role, fullname, email):
        try:
            self.conn.execute(
                "INSERT INTO users(username,password,role,fullname,email) VALUES(?,?,?,?,?)",
                (username, self._hash(password), role, fullname, email))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def authenticate(self, username, password):
        row = self.conn.execute(
            "SELECT * FROM users WHERE username=? AND password=?",
            (username, self._hash(password))).fetchone()
        return dict(row) if row else None

    def get_user_by_name(self, username):
        row = self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(row) if row else None

    def get_all_users(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM users ORDER BY id").fetchall()]

    def get_support_users(self):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM users WHERE role IN ('support','admin') ORDER BY fullname").fetchall()]

    def delete_user(self, uid):
        self.conn.execute("DELETE FROM users WHERE id=?", (uid,))
        self.conn.commit()

    def update_user_role(self, uid, role):
        self.conn.execute("UPDATE users SET role=? WHERE id=?", (role, uid))
        self.conn.commit()

    # ── Tickets ──
    def get_tickets(self, author_id=None, assigned_id=None,
                    status=None, priority=None, category=None, search=None):
        q = """SELECT t.*, u1.fullname as author_name, u1.username as author_uname,
                      u2.fullname as assigned_name
               FROM tickets t
               LEFT JOIN users u1 ON t.author_id=u1.id
               LEFT JOIN users u2 ON t.assigned_id=u2.id
               WHERE 1=1"""
        p = []
        if author_id:   q += " AND t.author_id=?";   p.append(author_id)
        if assigned_id: q += " AND t.assigned_id=?"; p.append(assigned_id)
        if status:      q += " AND t.status=?";       p.append(status)
        if priority:    q += " AND t.priority=?";     p.append(priority)
        if category:    q += " AND t.category=?";     p.append(category)
        if search:      q += " AND (t.title LIKE ? OR t.description LIKE ?)"; p += [f"%{search}%"]*2
        q += " ORDER BY t.id DESC"
        return [dict(r) for r in self.conn.execute(q, p).fetchall()]

    def get_ticket(self, tid):
        row = self.conn.execute("""
            SELECT t.*, u1.fullname as author_name, u2.fullname as assigned_name
            FROM tickets t
            LEFT JOIN users u1 ON t.author_id=u1.id
            LEFT JOIN users u2 ON t.assigned_id=u2.id
            WHERE t.id=?""", (tid,)).fetchone()
        return dict(row) if row else None

    def create_ticket(self, title, desc, priority, category, author_id):
        cur = self.conn.execute(
            "INSERT INTO tickets(title,description,priority,category,author_id) VALUES(?,?,?,?,?)",
            (title, desc, priority, category, author_id))
        self.conn.commit()
        return cur.lastrowid

    def update_ticket(self, tid, **kw):
        kw["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if kw.get("status") == "Закрыта":
            kw.setdefault("closed", kw["updated"])
        sets = ", ".join(f"{k}=?" for k in kw)
        self.conn.execute(f"UPDATE tickets SET {sets} WHERE id=?", (*kw.values(), tid))
        self.conn.commit()

    def delete_ticket(self, tid):
        self.conn.execute("DELETE FROM comments WHERE ticket_id=?", (tid,))
        self.conn.execute("DELETE FROM tickets WHERE id=?", (tid,))
        self.conn.commit()

    def stats(self):
        total   = self.conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        by_stat = {r[0]: r[1] for r in self.conn.execute(
            "SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall()}
        by_pri  = {r[0]: r[1] for r in self.conn.execute(
            "SELECT priority, COUNT(*) FROM tickets GROUP BY priority").fetchall()}
        return {"total": total, "by_status": by_stat, "by_priority": by_pri}

    # ── Comments ──
    def get_comments(self, ticket_id):
        return [dict(r) for r in self.conn.execute("""
            SELECT c.*, u.fullname, u.username FROM comments c
            LEFT JOIN users u ON c.user_id=u.id
            WHERE c.ticket_id=? ORDER BY c.id""", (ticket_id,)).fetchall()]

    def add_comment(self, ticket_id, user_id, text):
        self.conn.execute(
            "INSERT INTO comments(ticket_id,user_id,text) VALUES(?,?,?)",
            (ticket_id, user_id, text))
        self.conn.execute(
            "UPDATE tickets SET updated=datetime('now','localtime') WHERE id=?", (ticket_id,))
        self.conn.commit()


# ─────────────────────────────────────────
#  УТИЛИТЫ UI
# ─────────────────────────────────────────
def badge(parent, text, color, width=90):
    f = ctk.CTkFrame(parent, fg_color=color, corner_radius=6, width=width, height=22)
    f.pack_propagate(False)
    ctk.CTkLabel(f, text=text, text_color="white",
                 font=ctk.CTkFont(size=11, weight="bold")).pack(expand=True)
    return f


def section_label(parent, text):
    ctk.CTkLabel(parent, text=text,
                 font=ctk.CTkFont(size=13, weight="bold"),
                 text_color="#90CAF9").pack(anchor="w", pady=(10, 2))


# ─────────────────────────────────────────
#  ЭКРАН ВХОДА
# ─────────────────────────────────────────
class LoginWindow(ctk.CTkToplevel):
    def __init__(self, master, db: Database, on_success):
        super().__init__(master)
        self.db, self.on_success = db, on_success
        self.title("HelpDesk Pro — Вход")
        self.geometry("420x480")
        self.resizable(False, False)
        self.grab_set()
        self._build()

    def _build(self):
        ctk.CTkLabel(self, text="🛠 HelpDesk Pro",
                     font=ctk.CTkFont(size=26, weight="bold")).pack(pady=(40, 4))
        ctk.CTkLabel(self, text="Система учёта заявок",
                     text_color="gray").pack(pady=(0, 30))

        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(padx=40, fill="x")

        ctk.CTkLabel(frame, text="Логин").pack(anchor="w")
        self.e_user = ctk.CTkEntry(frame, placeholder_text="username", height=38)
        self.e_user.pack(fill="x", pady=(2, 12))

        ctk.CTkLabel(frame, text="Пароль").pack(anchor="w")
        self.e_pass = ctk.CTkEntry(frame, placeholder_text="password", show="•", height=38)
        self.e_pass.pack(fill="x", pady=(2, 20))
        self.e_pass.bind("<Return>", lambda e: self._login())

        ctk.CTkButton(frame, text="Войти", height=42,
                      command=self._login).pack(fill="x")

        self.lbl_err = ctk.CTkLabel(frame, text="", text_color="#EF5350")
        self.lbl_err.pack(pady=8)

        ctk.CTkLabel(self,
                     text="admin/admin123 · support/support123 · user/user123",
                     text_color="gray", font=ctk.CTkFont(size=10)).pack(pady=(10, 0))

    def _login(self):
        u = self.e_user.get().strip()
        p = self.e_pass.get()
        if not u or not p:
            self.lbl_err.configure(text="Заполните все поля"); return
        user = self.db.authenticate(u, p)
        if user:
            self.destroy()
            self.on_success(user)
        else:
            self.lbl_err.configure(text="Неверный логин или пароль")
            self.e_pass.delete(0, "end")


# ─────────────────────────────────────────
#  ДИАЛОГ СОЗДАНИЯ / РЕДАКТИРОВАНИЯ ЗАЯВКИ
# ─────────────────────────────────────────
class TicketDialog(ctk.CTkToplevel):
    def __init__(self, master, db: Database, current_user, ticket=None, on_save=None):
        super().__init__(master)
        self.db, self.cu, self.ticket, self.on_save = db, current_user, ticket, on_save
        edit = ticket is not None
        self.title("Редактировать заявку" if edit else "Новая заявка")
        self.geometry("600x580")
        self.resizable(False, False)
        self.grab_set()
        self._build(edit)

    def _build(self, edit):
        t = self.ticket or {}
        pad = {"padx": 24}

        ctk.CTkLabel(self, text="Редактирование заявки" if edit else "Создание заявки",
                     font=ctk.CTkFont(size=17, weight="bold")).pack(pady=(20, 4), **pad, anchor="w")

        frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=20, pady=4)

        # Заголовок
        ctk.CTkLabel(frame, text="Заголовок *").pack(anchor="w")
        self.e_title = ctk.CTkEntry(frame, height=36)
        self.e_title.pack(fill="x", pady=(2, 10))
        if t.get("title"): self.e_title.insert(0, t["title"])

        # Описание
        ctk.CTkLabel(frame, text="Описание").pack(anchor="w")
        self.e_desc = ctk.CTkTextbox(frame, height=90)
        self.e_desc.pack(fill="x", pady=(2, 10))
        if t.get("description"): self.e_desc.insert("0.0", t["description"])

        # Приоритет / Категория
        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x", pady=(0, 10))

        lf = ctk.CTkFrame(row, fg_color="transparent")
        lf.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkLabel(lf, text="Приоритет").pack(anchor="w")
        self.cmb_pri = ctk.CTkComboBox(lf, values=PRIORITIES, state="readonly")
        self.cmb_pri.pack(fill="x")
        self.cmb_pri.set(t.get("priority", "Средний"))

        rf = ctk.CTkFrame(row, fg_color="transparent")
        rf.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(rf, text="Категория").pack(anchor="w")
        self.cmb_cat = ctk.CTkComboBox(rf, values=CATEGORIES, state="readonly")
        self.cmb_cat.pack(fill="x")
        self.cmb_cat.set(t.get("category", "Другое"))

        # Статус + исполнитель (только для admin/support)
        if self.cu["role"] in ("admin", "support"):
            row2 = ctk.CTkFrame(frame, fg_color="transparent")
            row2.pack(fill="x", pady=(0, 10))

            sf = ctk.CTkFrame(row2, fg_color="transparent")
            sf.pack(side="left", fill="x", expand=True, padx=(0, 6))
            ctk.CTkLabel(sf, text="Статус").pack(anchor="w")
            self.cmb_stat = ctk.CTkComboBox(sf, values=STATUSES, state="readonly")
            self.cmb_stat.pack(fill="x")
            self.cmb_stat.set(t.get("status", "Новая"))

            af = ctk.CTkFrame(row2, fg_color="transparent")
            af.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(af, text="Исполнитель").pack(anchor="w")
            sup = self.db.get_support_users()
            self._sup_map = {(u["fullname"] or u["username"]): u["id"] for u in sup}
            sup_names = ["— Не назначен —"] + list(self._sup_map.keys())
            self.cmb_assign = ctk.CTkComboBox(af, values=sup_names, state="readonly")
            self.cmb_assign.pack(fill="x")
            # текущий исполнитель
            cur_assigned = t.get("assigned_name") or t.get("assigned_id")
            if cur_assigned:
                name = next((n for n, i in self._sup_map.items() if i == t.get("assigned_id")), None)
                if name: self.cmb_assign.set(name)
            else:
                self.cmb_assign.set("— Не назначен —")
        else:
            self.cmb_stat    = None
            self.cmb_assign  = None
            self._sup_map    = {}

        # Кнопки
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=12)
        ctk.CTkButton(btn_row, text="Отмена", fg_color="gray40", width=120,
                      command=self.destroy).pack(side="right", padx=(6, 0))
        ctk.CTkButton(btn_row, text="Сохранить", width=140,
                      command=self._save).pack(side="right")

    def _save(self):
        title = self.e_title.get().strip()
        if not title:
            messagebox.showerror("Ошибка", "Заголовок обязателен", parent=self); return
        desc = self.e_desc.get("0.0", "end").strip()
        pri  = self.cmb_pri.get()
        cat  = self.cmb_cat.get()

        if self.ticket:
            kw = dict(title=title, description=desc, priority=pri, category=cat)
            if self.cmb_stat:
                kw["status"] = self.cmb_stat.get()
                sel = self.cmb_assign.get()
                kw["assigned_id"] = self._sup_map.get(sel) if sel != "— Не назначен —" else None
            self.db.update_ticket(self.ticket["id"], **kw)
        else:
            tid = self.db.create_ticket(title, desc, pri, cat, self.cu["id"])
            if self.cmb_stat and self.cmb_assign:
                kw2 = {"status": self.cmb_stat.get()}
                sel = self.cmb_assign.get()
                kw2["assigned_id"] = self._sup_map.get(sel) if sel != "— Не назначен —" else None
                self.db.update_ticket(tid, **kw2)

        if self.on_save: self.on_save()
        self.destroy()


# ─────────────────────────────────────────
#  ДЕТАЛЬНЫЙ ВИД ЗАЯВКИ
# ─────────────────────────────────────────
class TicketDetailWindow(ctk.CTkToplevel):
    def __init__(self, master, db: Database, current_user, ticket_id, on_close=None):
        super().__init__(master)
        self.db, self.cu, self.tid, self.on_close = db, current_user, ticket_id, on_close
        self.title(f"Заявка #{ticket_id}")
        self.geometry("700x620")
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._build()

    def _close(self):
        if self.on_close: self.on_close()
        self.destroy()

    def _build(self):
        t = self.db.get_ticket(self.tid)
        if not t: self.destroy(); return

        # ── Шапка ──
        hdr = ctk.CTkFrame(self, fg_color=("#1A2332", "#1A2332"), corner_radius=0, height=70)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text=f"#{t['id']}  {t['title']}",
                     font=ctk.CTkFont(size=16, weight="bold")).pack(side="left", padx=20, pady=14)
        p_b = badge(hdr, t["priority"], PRIORITY_COLOR.get(t["priority"], "gray"))
        p_b.pack(side="right", padx=4, pady=22)
        s_b = badge(hdr, t["status"], STATUS_COLOR.get(t["status"], "gray"))
        s_b.pack(side="right", padx=4, pady=22)

        scroll = ctk.CTkScrollableFrame(self)
        scroll.pack(fill="both", expand=True, padx=16, pady=8)

        # ── Мета ──
        meta = ctk.CTkFrame(scroll, fg_color=("#1E2A3A", "#1E2A3A"), corner_radius=8)
        meta.pack(fill="x", pady=(0, 10))
        grid = [
            ("Категория",    t["category"]),
            ("Автор",        t.get("author_name") or "—"),
            ("Исполнитель",  t.get("assigned_name") or "—"),
            ("Создана",      t["created"]),
            ("Обновлена",    t["updated"]),
            ("Закрыта",      t.get("closed") or "—"),
        ]
        for i, (lbl, val) in enumerate(grid):
            r, c = divmod(i, 2)
            f = ctk.CTkFrame(meta, fg_color="transparent")
            f.grid(row=r, column=c, padx=16, pady=6, sticky="w")
            ctk.CTkLabel(f, text=lbl+":", text_color="gray",
                         font=ctk.CTkFont(size=11)).pack(anchor="w")
            ctk.CTkLabel(f, text=val, font=ctk.CTkFont(size=12)).pack(anchor="w")

        # ── Описание ──
        section_label(scroll, "📋 Описание")
        desc_box = ctk.CTkTextbox(scroll, height=100, state="normal")
        desc_box.pack(fill="x")
        desc_box.insert("0.0", t["description"] or "—")
        desc_box.configure(state="disabled")

        # ── Комментарии ──
        section_label(scroll, "💬 Комментарии")
        self._cmts_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self._cmts_frame.pack(fill="x")
        self._render_comments()

        # Добавить комментарий
        section_label(scroll, "Добавить комментарий")
        self.e_cmt = ctk.CTkTextbox(scroll, height=60)
        self.e_cmt.pack(fill="x", pady=(2, 6))
        ctk.CTkButton(scroll, text="Отправить", height=34, width=130,
                      command=self._add_comment).pack(anchor="e")

        # ── Кнопки управления ──
        if self.cu["role"] in ("admin", "support"):
            btn_row = ctk.CTkFrame(scroll, fg_color="transparent")
            btn_row.pack(fill="x", pady=(10, 0))
            for stat, color in [("В работе","#FF9800"),("Ожидание","#607D8B"),("Закрыта","#4CAF50")]:
                ctk.CTkButton(btn_row, text=f"→ {stat}", fg_color=color,
                              width=130, height=32,
                              command=lambda s=stat: self._set_status(s)).pack(side="left", padx=3)

    def _render_comments(self):
        for w in self._cmts_frame.winfo_children(): w.destroy()
        cmts = self.db.get_comments(self.tid)
        if not cmts:
            ctk.CTkLabel(self._cmts_frame, text="Комментариев пока нет",
                         text_color="gray").pack(anchor="w", pady=4)
        for c in cmts:
            cf = ctk.CTkFrame(self._cmts_frame, fg_color=("#1E2A3A","#1E2A3A"), corner_radius=6)
            cf.pack(fill="x", pady=3)
            ctk.CTkLabel(cf, text=f"{c['fullname'] or c['username']}  ·  {c['created']}",
                         text_color="gray", font=ctk.CTkFont(size=10)).pack(anchor="w", padx=10, pady=(6,0))
            ctk.CTkLabel(cf, text=c["text"], wraplength=580, justify="left").pack(anchor="w", padx=10, pady=(2,8))

    def _add_comment(self):
        text = self.e_cmt.get("0.0", "end").strip()
        if not text: return
        self.db.add_comment(self.tid, self.cu["id"], text)
        self.e_cmt.delete("0.0", "end")
        self._render_comments()

    def _set_status(self, status):
        self.db.update_ticket(self.tid, status=status)
        self._close()


# ─────────────────────────────────────────
#  ПАНЕЛЬ СТАТИСТИКИ
# ─────────────────────────────────────────
class StatsPanel(ctk.CTkFrame):
    def __init__(self, master, db: Database, **kw):
        super().__init__(master, **kw)
        self.db = db
        self._build()

    def _build(self):
        st = self.db.stats()
        ctk.CTkLabel(self, text="📊 Дашборд",
                     font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(14, 10), padx=16, anchor="w")

        # Карточки общих цифр
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.pack(fill="x", padx=12, pady=4)
        total_statuses = [(s, st["by_status"].get(s, 0)) for s in STATUSES]
        all_info = [("Всего заявок", st["total"], "#2196F3")] + \
                   [(s, n, STATUS_COLOR[s]) for s, n in total_statuses]
        for label, val, color in all_info:
            card = ctk.CTkFrame(cards, fg_color=color, corner_radius=10, width=120, height=74)
            card.pack(side="left", padx=5, pady=4)
            card.pack_propagate(False)
            ctk.CTkLabel(card, text=str(val),
                         font=ctk.CTkFont(size=26, weight="bold"), text_color="white").pack(pady=(10,0))
            ctk.CTkLabel(card, text=label,
                         font=ctk.CTkFont(size=10), text_color="white").pack()

        # По приоритетам
        ctk.CTkLabel(self, text="По приоритетам:",
                     font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="#90CAF9").pack(anchor="w", padx=16, pady=(12, 4))
        pri_row = ctk.CTkFrame(self, fg_color="transparent")
        pri_row.pack(fill="x", padx=12)
        for pri in PRIORITIES:
            cnt = st["by_priority"].get(pri, 0)
            color = PRIORITY_COLOR[pri]
            pf = ctk.CTkFrame(pri_row, fg_color=color, corner_radius=8, width=110, height=56)
            pf.pack(side="left", padx=5)
            pf.pack_propagate(False)
            ctk.CTkLabel(pf, text=str(cnt), font=ctk.CTkFont(size=20, weight="bold"),
                         text_color="white").pack(pady=(6,0))
            ctk.CTkLabel(pf, text=pri, font=ctk.CTkFont(size=10),
                         text_color="white").pack()

        # Прогресс-бар закрытых
        closed = st["by_status"].get("Закрыта", 0)
        total  = max(st["total"], 1)
        pct    = closed / total
        ctk.CTkLabel(self, text=f"Закрыто: {closed}/{total} ({pct:.0%})",
                     font=ctk.CTkFont(size=11), text_color="gray").pack(anchor="w", padx=16, pady=(14,2))
        ctk.CTkProgressBar(self, width=380, height=14,
                           progress_color="#4CAF50").pack(anchor="w", padx=16)
        pb = self.winfo_children()[-1]
        pb.set(pct)


# ─────────────────────────────────────────
#  ПАНЕЛЬ АДМИНИСТРАТОРА (управление пользователями)
# ─────────────────────────────────────────
class AdminPanel(ctk.CTkToplevel):
    def __init__(self, master, db: Database):
        super().__init__(master)
        self.db = db
        self.title("Управление пользователями")
        self.geometry("760x520")
        self.grab_set()
        self._build()

    def _build(self):
        ctk.CTkLabel(self, text="👥 Пользователи",
                     font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(16, 4), padx=20, anchor="w")

        # Таблица пользователей
        cols = ("ID","Логин","Полное имя","Роль","Email","Создан")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=12)
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=105 if c != "Полное имя" else 150)
        self.tree.pack(fill="both", expand=True, padx=16, pady=4)
        self._reload()

        # Форма добавления
        ctk.CTkLabel(self, text="Добавить пользователя",
                     font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", padx=16, pady=(8,2))
        form = ctk.CTkFrame(self, fg_color="transparent")
        form.pack(fill="x", padx=16, pady=4)
        self.e_un   = ctk.CTkEntry(form, placeholder_text="Логин",    width=130)
        self.e_pw   = ctk.CTkEntry(form, placeholder_text="Пароль",   width=130, show="•")
        self.e_fn   = ctk.CTkEntry(form, placeholder_text="Имя",      width=150)
        self.e_em   = ctk.CTkEntry(form, placeholder_text="Email",     width=150)
        self.cmb_r  = ctk.CTkComboBox(form, values=ROLES, width=110, state="readonly")
        self.cmb_r.set("user")
        for w in [self.e_un, self.e_pw, self.e_fn, self.e_em, self.cmb_r]:
            w.pack(side="left", padx=3)
        ctk.CTkButton(form, text="➕ Добавить", width=110,
                      command=self._add).pack(side="left", padx=6)

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=8)
        ctk.CTkButton(btn_row, text="🗑 Удалить выбранного", fg_color="red",
                      width=180, command=self._delete).pack(side="left")

    def _reload(self):
        for row in self.tree.get_children(): self.tree.delete(row)
        for u in self.db.get_all_users():
            self.tree.insert("", "end", iid=str(u["id"]),
                             values=(u["id"], u["username"], u["fullname"],
                                     u["role"], u["email"], u["created"]))

    def _add(self):
        un, pw, fn, em, r = (self.e_un.get().strip(), self.e_pw.get(),
                             self.e_fn.get().strip(), self.e_em.get().strip(), self.cmb_r.get())
        if not un or not pw:
            messagebox.showerror("Ошибка", "Логин и пароль обязательны", parent=self); return
        if self.db.add_user(un, pw, r, fn, em):
            self._reload()
            for e in [self.e_un, self.e_pw, self.e_fn, self.e_em]: e.delete(0, "end")
        else:
            messagebox.showerror("Ошибка", "Такой логин уже существует", parent=self)

    def _delete(self):
        sel = self.tree.selection()
        if not sel: return
        if messagebox.askyesno("Удалить", "Удалить выбранного пользователя?", parent=self):
            self.db.delete_user(int(sel[0]))
            self._reload()


# ─────────────────────────────────────────
#  ГЛАВНОЕ ОКНО
# ─────────────────────────────────────────
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.db   = Database()
        self.user = None
        self.title(APP_TITLE)
        self.geometry(f"{APP_W}x{APP_H}")
        self.minsize(1024, 640)

        # Показываем экран входа при старте
        self.withdraw()
        self.after(100, self._show_login)

    def _show_login(self):
        LoginWindow(self, self.db, self._on_login)

    def _on_login(self, user):
        self.user = user
        self.title(f"{APP_TITLE}  —  {user['fullname'] or user['username']}  [{user['role']}]")
        self.deiconify()
        self._build_main()

    # ── Главный интерфейс ──
    def _build_main(self):
        for w in self.winfo_children(): w.destroy()

        # Боковое меню
        sidebar = ctk.CTkFrame(self, width=220, corner_radius=0,
                               fg_color=("#12192A","#12192A"))
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        ctk.CTkLabel(sidebar, text="🛠 HelpDesk",
                     font=ctk.CTkFont(size=18, weight="bold")).pack(pady=(24,4))
        ctk.CTkLabel(sidebar,
                     text=f"{self.user['fullname'] or self.user['username']}\n{self.user['role']}",
                     text_color="gray", font=ctk.CTkFont(size=11)).pack(pady=(0,20))

        self._content = ctk.CTkFrame(self, corner_radius=0)
        self._content.pack(side="left", fill="both", expand=True)

        menu_items = [
            ("📊 Дашборд",      self._show_stats),
            ("📋 Все заявки",   lambda: self._show_tickets(None)),
        ]
        if self.user["role"] == "user":
            menu_items.append(("📝 Мои заявки", lambda: self._show_tickets(author_only=True)))
        if self.user["role"] in ("admin","support"):
            menu_items.append(("🔧 Назначены мне", lambda: self._show_tickets(assigned_only=True)))
        if self.user["role"] == "admin":
            menu_items.append(("👥 Пользователи", self._show_admin))

        menu_items.append(("➕ Новая заявка", self._new_ticket))
        menu_items.append(("📥 Экспорт CSV",  self._export_csv))
        menu_items.append(("🚪 Выйти",        self._logout))

        for label, cmd in menu_items:
            is_exit = "Выйти" in label
            btn = ctk.CTkButton(sidebar, text=label, anchor="w",
                                width=200, height=38, corner_radius=6,
                                fg_color=("#c0392b","#c0392b") if is_exit else "transparent",
                                hover_color=("#922b21","#922b21") if is_exit else "#1E3050",
                                command=cmd)
            btn.pack(padx=10, pady=2)

        # По умолчанию дашборд
        self._show_stats()

    def _clear_content(self):
        for w in self._content.winfo_children(): w.destroy()

    # ── Страницы ──
    def _show_stats(self):
        self._clear_content()
        StatsPanel(self._content, self.db, fg_color="transparent").pack(fill="both", expand=True)

    def _show_tickets(self, author_only=False, assigned_only=False):
        self._clear_content()
        TicketListPanel(self._content, self.db, self.user,
                        author_only=author_only,
                        assigned_only=assigned_only,
                        on_refresh=lambda: self._show_tickets(author_only, assigned_only)
                        ).pack(fill="both", expand=True)

    def _new_ticket(self):
        TicketDialog(self, self.db, self.user,
                     on_save=lambda: self._show_tickets())

    def _show_admin(self):
        win = AdminPanel(self, self.db)
        win.lift()
        win.focus_force()

    def _export_csv(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV","*.csv")],
            initialfile="helpdesk_export.csv")
        if not path: return
        rows = self.db.get_tickets()
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys() if rows else [])
            w.writeheader(); w.writerows(rows)
        messagebox.showinfo("Готово", f"Экспортировано {len(rows)} записей\n{path}")

    def _logout(self):
        self.user = None
        for w in self.winfo_children(): w.destroy()
        self.after(100, self._show_login)


# ─────────────────────────────────────────
#  СПИСОК ЗАЯВОК
# ─────────────────────────────────────────
class TicketListPanel(ctk.CTkFrame):
    def __init__(self, master, db, user, author_only=False, assigned_only=False, on_refresh=None):
        super().__init__(master, fg_color="transparent")
        self.db, self.user   = db, user
        self.author_only     = author_only
        self.assigned_only   = assigned_only
        self.on_refresh      = on_refresh
        self._build()

    def _build(self):
        # Фильтры
        fil = ctk.CTkFrame(self, fg_color=("#12192A","#12192A"), corner_radius=0, height=54)
        fil.pack(fill="x")
        fil.pack_propagate(False)

        ctk.CTkLabel(fil, text="Поиск:").pack(side="left", padx=(12,4), pady=14)
        self.e_search = ctk.CTkEntry(fil, width=180, placeholder_text="Поиск по заявкам...")
        self.e_search.pack(side="left", pady=10)

        ctk.CTkLabel(fil, text="Статус:").pack(side="left", padx=(12,4))
        self.cmb_stat = ctk.CTkComboBox(fil, values=["Все"]+STATUSES, width=130, state="readonly")
        self.cmb_stat.set("Все"); self.cmb_stat.pack(side="left")

        ctk.CTkLabel(fil, text="Приоритет:").pack(side="left", padx=(10,4))
        self.cmb_pri = ctk.CTkComboBox(fil, values=["Все"]+PRIORITIES, width=130, state="readonly")
        self.cmb_pri.set("Все"); self.cmb_pri.pack(side="left")

        ctk.CTkButton(fil, text="🔍 Найти", width=80, height=30,
                      command=self._reload).pack(side="left", padx=10)

        # Таблица
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview",
                        background="#1A2332", foreground="white",
                        rowheight=30, fieldbackground="#1A2332",
                        font=("Segoe UI", 10))
        style.configure("Treeview.Heading", background="#12192A", foreground="#90CAF9",
                        font=("Segoe UI", 10, "bold"))
        style.map("Treeview", background=[("selected","#2E4A6E")])

        cols = ("ID","Заголовок","Статус","Приоритет","Категория","Автор","Исполнитель","Создана")
        self.tree = ttk.Treeview(self, columns=cols, show="headings")
        widths = {"ID":40,"Заголовок":280,"Статус":90,"Приоритет":90,
                  "Категория":120,"Автор":110,"Исполнитель":120,"Создана":130}
        for c in cols:
            self.tree.heading(c, text=c, command=lambda col=c: self._sort(col))
            self.tree.column(c, width=widths[c])

        sb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=0, pady=0)
        sb.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", self._open_ticket)
        self._reload()

        # Нижняя панель кнопок
        bottom = ctk.CTkFrame(self, fg_color="transparent", height=42)
        bottom.pack(fill="x", padx=12, pady=4)
        if self.user["role"] in ("admin","support"):
            ctk.CTkButton(bottom, text="✏ Редактировать", width=150,
                          command=self._edit_ticket).pack(side="left", padx=4)
            ctk.CTkButton(bottom, text="🗑 Удалить", fg_color="red", width=120,
                          command=self._delete_ticket).pack(side="left", padx=4)
        ctk.CTkButton(bottom, text="🔄 Обновить", width=120,
                      command=self._reload).pack(side="right", padx=4)

    def _reload(self):
        for row in self.tree.get_children(): self.tree.delete(row)
        kw = {}
        if self.author_only:   kw["author_id"]   = self.user["id"]
        if self.assigned_only: kw["assigned_id"] = self.user["id"]
        stat = self.cmb_stat.get()
        pri  = self.cmb_pri.get()
        srch = self.e_search.get().strip()
        if stat != "Все":  kw["status"]   = stat
        if pri  != "Все":  kw["priority"] = pri
        if srch:           kw["search"]   = srch

        for t in self.db.get_tickets(**kw):
            self.tree.insert("", "end", iid=str(t["id"]),
                             values=(t["id"], t["title"], t["status"], t["priority"],
                                     t["category"],
                                     t.get("author_name") or t.get("author_uname") or "—",
                                     t.get("assigned_name") or "—",
                                     t["created"]))

    def _sort(self, col):
        data = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        data.sort()
        for i, (_, k) in enumerate(data):
            self.tree.move(k, "", i)

    def _selected_id(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def _open_ticket(self, event=None):
        tid = self._selected_id()
        if tid: TicketDetailWindow(self, self.db, self.user, tid, on_close=self._reload)

    def _edit_ticket(self):
        tid = self._selected_id()
        if tid:
            t = self.db.get_ticket(tid)
            TicketDialog(self, self.db, self.user, ticket=t, on_save=self._reload)

    def _delete_ticket(self):
        tid = self._selected_id()
        if tid and messagebox.askyesno("Удалить", f"Удалить заявку #{tid}?"):
            self.db.delete_ticket(tid)
            self._reload()


# ─────────────────────────────────────────
#  ЗАПУСК
# ─────────────────────────────────────────
if __name__ == "__main__":
    app = App()
    app.mainloop()
