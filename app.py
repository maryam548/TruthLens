import json
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from functools import wraps

from dotenv import load_dotenv
from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from ml.text_utils import extract_keywords, first_sentence, style_signals
from services.factcheck import FactChecker
from services.gdelt import GdeltClient
from services.predictor import Predictor, highlight_html

load_dotenv()
MIN_WORDS, MAX_CHARS = 30, 20000


def create_app(config=None, store=None, predictor=None, factchecker=None, news=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        ADMIN_EMAIL=(os.getenv("ADMIN_EMAIL") or "").lower(),
        MODEL_DIR=os.getenv("MODEL_DIR", "models"),
    )
    app.config.update(config or {})

    if store is None:
        backend = (os.getenv("STORE_BACKEND") or "").lower()
        has_supabase = os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_KEY")
        if backend == "sqlite" or not has_supabase:      # OFFLINE mode: local database file, no internet needed
            from services.sqlite_store import SQLiteStore
            os.makedirs("data", exist_ok=True)
            store = SQLiteStore(os.getenv("SQLITE_PATH", "data/truthlens.db"))
            app.logger.warning("Using local SQLite database (offline mode).")
        else:
            from services.store import SupabaseStore
            store = SupabaseStore(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    predictor = predictor or Predictor(app.config["MODEL_DIR"])
    factchecker = factchecker or FactChecker(os.getenv("FACT_CHECK_API_KEY"))
    news = news or GdeltClient()
    app.store, app.predictor = store, predictor

    # ---------- security / session helpers ----------
    @app.before_request
    def load_user_and_csrf():
        session.setdefault("csrf", secrets.token_hex(16))
        g.user = store.get_user(session["uid"]) if session.get("uid") else None
        if request.method == "POST":
            token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
            if not secrets.compare_digest(token, session["csrf"]):
                abort(400, "Invalid CSRF token")

    @app.context_processor
    def inject():
        return {"csrf_token": session.get("csrf", ""), "current_user": g.get("user")}

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        return resp

    def login_required(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("login", next=request.path))
            return f(*a, **k)
        return w

    def admin_required(f):
        @wraps(f)
        @login_required
        def w(*a, **k):
            if g.user.get("role") != "admin":
                abort(403)
            return f(*a, **k)
        return w

    # ---------- auth ----------
    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            pw = request.form.get("password", "")
            if not name or "@" not in email or len(pw) < 8:
                flash("Enter your name, a valid email and a password of at least 8 characters.", "danger")
            elif store.get_user_by_email(email):
                flash("An account with this email already exists.", "danger")
            else:
                role = "admin" if email == app.config["ADMIN_EMAIL"] else "user"
                user = store.create_user(email, name, generate_password_hash(pw), role)
                session.clear()
                session["uid"] = user["id"]
                flash("Welcome to TruthLens.", "success")
                return redirect(url_for("index"))
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = store.get_user_by_email(request.form.get("email", "").strip())
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                session.clear()
                session["uid"] = user["id"]
                nxt = request.args.get("next", "")
                return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("index"))
            flash("Incorrect email or password.", "danger")
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("index"))

    # ---------- analyzer ----------
    @app.route("/")
    def index():
        return render_template("index.html", model_ready=predictor.ready)

    @app.route("/analyze", methods=["POST"])
    @login_required
    def analyze():
        headline = request.form.get("headline", "").strip()[:300]
        body = request.form.get("body", "").strip()[:MAX_CHARS]
        if len(body.split()) < MIN_WORDS:
            flash(f"Paste the article text (at least {MIN_WORDS} words) – the model needs enough text to judge.", "danger")
            return redirect(url_for("index"))
        if not predictor.ready:
            flash("The fake-news model has not been trained yet. See README.", "danger")
            return redirect(url_for("index"))

        title = headline or first_sentence(body)
        with ThreadPoolExecutor(max_workers=2) as pool:        # external APIs in parallel
            fc_f = pool.submit(factchecker.search, title)
            news_f = pool.submit(news.search, extract_keywords(title))
            fake = predictor.predict_fake(headline, body)
            click = predictor.predict_clickbait(title)
            fc, nw = fc_f.result(), news_f.result()

        result = {
            "verdict": fake["verdict"], "fake_prob": fake["fake_prob"], "real_prob": fake["real_prob"],
            "clickbait_prob": click["prob"], "clickbait_is": click["is_clickbait"],
            "clickbait_method": click["method"], "clickbait_signals": click["signals"],
            "explanation": fake["explanation"], "style": style_signals(headline + " " + body),
            "fact_checks": fc["claims"], "fact_check_error": fc["error"],
            "related_news": nw["articles"], "news_error": nw["error"],
            "model_version": "fake-tfidf-lr-v1",
        }
        aid = store.save_analysis(g.user["id"], headline, body, result)
        return redirect(url_for("result", analysis_id=aid))

    def _owned(analysis_id):
        a = store.get_analysis(analysis_id)
        if not a:
            abort(404)
        if a["user_id"] != g.user["id"] and g.user.get("role") != "admin":
            abort(403)
        return a

    @app.route("/result/<analysis_id>")
    @login_required
    def result(analysis_id):
        a = _owned(analysis_id)
        ex = a.get("explanation") or {}
        marked = highlight_html(a["body"], ex.get("fake_terms", []), ex.get("real_terms", []))
        return render_template("result.html", a=a, marked=marked)

    @app.route("/history")
    @login_required
    def history():
        return render_template("history.html", items=store.list_analyses(g.user["id"]))

    # ---------- model transparency ----------
    @app.route("/model")
    def model_page():
        def load(name):
            p = os.path.join(app.config["MODEL_DIR"], name)
            return json.load(open(p)) if os.path.exists(p) else None
        return render_template("model.html", fake=load("fake_news_metrics.json"), click=load("clickbait_metrics.json"))

    # ---------- admin ----------
    @app.route("/admin")
    @admin_required
    def admin():
        return render_template("admin.html", stats=store.admin_stats(),
                               analyses=store.list_analyses(limit=100), users=store.list_users())

    @app.route("/admin/delete/<analysis_id>", methods=["POST"])
    @admin_required
    def admin_delete(analysis_id):
        store.delete_analysis(analysis_id)
        flash("Analysis deleted.", "success")
        return redirect(url_for("admin"))

    @app.route("/health")
    def health():
        return jsonify(status="ok", model_ready=predictor.ready)

    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(400)
    def err(e):
        return render_template("error.html", e=e), e.code

    return app


if __name__ == "__main__":
    create_app().run(debug=os.getenv("FLASK_DEBUG") == "1", port=5000)
