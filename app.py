from flask import Flask, request, render_template_string, redirect, abort, send_from_directory
from werkzeug.utils import secure_filename
import os
import json
import uuid
import urllib.request
import urllib.error
from urllib.parse import quote

app = Flask(__name__)

# Set these in Vercel -> Project -> Settings -> Environment Variables.
# Do not commit real secrets to GitHub.
ADMIN_KEY = os.environ.get("ADMIN_KEY", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
SUPABASE_TABLE = "bot_links"
SUPABASE_BUCKET = "bot-assets"

# Static files such as back.jpeg can remain in the deployed project.
# Uploaded profile pictures are stored in Supabase Storage, NOT /tmp.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def require_config():
    missing = [
        name for name, value in (
            ("ADMIN_KEY", ADMIN_KEY),
            ("SUPABASE_URL", SUPABASE_URL),
            ("SUPABASE_SERVICE_ROLE_KEY", SUPABASE_SERVICE_ROLE_KEY),
        ) if not value
    ]
    if missing:
        raise RuntimeError(
            "Missing Vercel environment variables: " + ", ".join(missing)
        )


def supabase_request(path, method="GET", payload=None, content_type="application/json",
                     extra_headers=None):
    require_config()
    url = SUPABASE_URL + path
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": "Bearer " + SUPABASE_SERVICE_ROLE_KEY,
    }
    if content_type:
        headers["Content-Type"] = content_type
    if extra_headers:
        headers.update(extra_headers)

    body = payload
    if isinstance(payload, (dict, list)):
        body = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read()
            if not raw:
                return None
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Supabase error ({exc.code}): {details}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not connect to Supabase: {exc.reason}") from exc


def load_data():
    rows = supabase_request(
        f"/rest/v1/{SUPABASE_TABLE}?select=slug,data",
        method="GET",
    ) or []
    return {row["slug"]: row["data"] for row in rows}


def save_bot(slug, data):
    supabase_request(
        f"/rest/v1/{SUPABASE_TABLE}",
        method="POST",
        payload={"slug": slug, "data": data},
        extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
    )


def delete_bot(slug):
    supabase_request(
        f"/rest/v1/{SUPABASE_TABLE}?slug=eq.{quote(slug, safe='')}",
        method="DELETE",
        extra_headers={"Prefer": "return=minimal"},
    )


def upload_profile_image(file_storage):
    if not file_storage or not file_storage.filename:
        return None

    original_name = secure_filename(file_storage.filename)
    extension = os.path.splitext(original_name)[1].lower()
    allowed = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    if extension not in allowed:
        raise ValueError("Please upload a JPG, PNG, WEBP or GIF image.")

    filename = f"{uuid.uuid4().hex}{extension}"
    content = file_storage.read()
    if len(content) > 5 * 1024 * 1024:
        raise ValueError("Profile image must be 5 MB or smaller.")

    mime = file_storage.mimetype or "application/octet-stream"
    object_path = f"/storage/v1/object/{SUPABASE_BUCKET}/{filename}"
    supabase_request(
        object_path,
        method="POST",
        payload=content,
        content_type=mime,
        extra_headers={"x-upsert": "false"},
    )
    return f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_BUCKET}/{filename}"


FRONTEND_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>{{ bot_name }}</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&display=swap" rel="stylesheet">
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Inter', sans-serif; }
        body {
            background-color: #0f172a;
            background-image: url('/back.jpeg');
            background-size: cover; background-position: center; background-repeat: no-repeat;
            background-attachment: fixed; min-height: 100vh;
            display: flex; justify-content: center; align-items: center;
            flex-direction: column; color: white; padding: 20px; position: relative;
        }
        body::before {
            content: ''; position: fixed; inset: 0;
            background: rgba(15, 23, 42, 0.75); z-index: 1;
        }
        .card {
            background: rgba(15, 23, 42, 0.95); border: 1px solid rgba(255,255,255,.1);
            border-radius: 24px; padding: 40px 20px; width: 100%; max-width: 380px;
            text-align: center; box-shadow: 0 25px 50px -12px rgba(0,0,0,.7);
            backdrop-filter: blur(10px); z-index: 10;
        }
        .profile-container {
            width: 100px; height: 100px; margin: 0 auto 20px; border-radius: 50%;
            border: 3px solid #1e293b; padding: 3px; background: #0f172a;
        }
        .profile-img { width: 100%; height: 100%; border-radius: 50%; object-fit: cover; }
        h1 { font-size: 24px; font-weight: 800; margin-bottom: 5px; letter-spacing: .5px; }
        .username { color: #94a3b8; font-size: 14px; margin-bottom: 25px; font-weight: 600; }
        .sub-text { font-size: 14px; font-weight: 600; margin-bottom: 8px; line-height: 1.4; }
        .trust-text { font-size: 14px; font-weight: 600; margin-bottom: 30px; }
        .start-btn {
            display: block; width: 100%; background: #0ea5e9; color: white;
            text-decoration: none; padding: 16px; border-radius: 12px; font-size: 16px;
            font-weight: 800; letter-spacing: 1px; box-shadow: 0 0 20px rgba(14,165,233,.4);
            transition: all .3s ease; border: none; cursor: pointer;
        }
        .start-btn:hover { background: #0284c7; transform: translateY(-2px); }
        .powered-by { color: #64748b; font-size: 12px; margin-top: 25px; font-weight: 500; }
    </style>
</head>
<body>
    <div class="card">
        <div class="profile-container">
            <img src="{{ profile_pic }}" alt="Profile" class="profile-img"
                 onerror="this.src='https://cdn-icons-png.flaticon.com/512/149/149071.png';">
        </div>
        <h1>{{ bot_name }}</h1>
        <div class="username">{{ bot_username }}</div>
        <div class="sub-text">{{ sub_text_1 }}</div>
        <div class="trust-text">{{ sub_text_2 }}</div>
        <a href="{{ redirect_url }}" target="_blank" rel="noopener noreferrer" class="start-btn">START BOT</a>
        <div class="powered-by">Powered by Telegram</div>
    </div>
</body>
</html>
"""

ADMIN_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Admin Control</title>
<style>
    * { box-sizing: border-box; }
    body { background:#0f172a; color:white; font-family:Arial,sans-serif; padding:20px; }
    .container { max-width:850px; margin:auto; }
    .box { background:#1e293b; padding:20px; border-radius:12px; margin:18px 0; }
    input { width:100%; padding:11px; margin:8px 0 15px; border-radius:6px; border:0; background:#334155; color:white; }
    button { padding:12px; background:#0ea5e9; color:white; border:0; border-radius:6px; font-weight:bold; cursor:pointer; width:100%; }
    table { width:100%; border-collapse:collapse; margin-top:16px; }
    th,td { padding:10px; text-align:left; border-bottom:1px solid #334155; overflow-wrap:anywhere; }
    a { color:#38bdf8; }
    .action { display:inline-block; padding:6px 9px; border-radius:5px; color:white; text-decoration:none; margin:2px; }
    .edit { background:#ca8a04; } .delete { background:#dc2626; }
    .hint { color:#cbd5e1; font-size:13px; line-height:1.5; }
    .message { background:#7f1d1d; padding:12px; border-radius:8px; margin:12px 0; }
    @media(max-width:600px) { body{padding:10px} .box{padding:14px} th,td{padding:7px;font-size:12px} }
</style>
</head>
<body>
<div class="container">
    <h1>Admin Control Panel</h1>
    {% if error %}<div class="message">{{ error }}</div>{% endif %}
    <div class="box">
        <h2>Create / Edit Bot Link</h2>
        <form method="POST" enctype="multipart/form-data">
            <input type="hidden" name="action" value="save">
            <input type="hidden" name="old_slug" id="old_slug">
            <label>Custom Slug (Link name)</label>
            <input name="custom_slug" id="custom_slug" required placeholder="e.g. bot1">
            <label>Bot Name</label>
            <input name="bot_name" id="bot_name" required placeholder="Bot name">
            <label>Bot Username</label>
            <input name="bot_username" id="bot_username" required placeholder="@your_bot">
            <label>Redirect URL (Start Button)</label>
            <input type="url" name="redirect_url" id="redirect_url" required placeholder="https://t.me/...">
            <label>Sub Text 1</label>
            <input name="sub_text_1" id="sub_text_1" value="START BOT AND WATCH FREE DEMO">
            <label>Sub Text 2</label>
            <input name="sub_text_2" id="sub_text_2" value="WELCOME">
            <label>Profile Pic (optional: upload replacement)</label>
            <input type="file" name="profile_pic" accept="image/jpeg,image/png,image/webp,image/gif">
            <p class="hint">Uploaded pictures are stored permanently in Supabase Storage. Leave blank to keep the existing picture while editing.</p>
            <br><button type="submit">Save Bot Link</button>
        </form>
    </div>
    <div class="box">
        <h2>Your Links</h2>
        <div style="overflow-x:auto">
        <table>
            <tr><th>Slug</th><th>Bot Name</th><th>Actions</th></tr>
            {% for slug, data in bots.items() %}
            <tr>
                <td><a href="/{{ slug }}" target="_blank">/{{ slug }}</a></td>
                <td>{{ data.get('bot_name','') }}</td>
                <td>
                    <a href="#" class="action edit"
                       data-slug="{{ slug }}"
                       data-name="{{ data.get('bot_name','') }}"
                       data-username="{{ data.get('bot_username','') }}"
                       data-url="{{ data.get('redirect_url','') }}"
                       data-sub1="{{ data.get('sub_text_1','') }}"
                       data-sub2="{{ data.get('sub_text_2','') }}"
                       onclick="editBot(this);return false;">Edit</a>
                    <a class="action delete" href="/?admin={{ admin_key }}&delete={{ slug }}"
                       onclick="return confirm('Delete this link?')">Delete</a>
                </td>
            </tr>
            {% else %}
            <tr><td colspan="3">No links created yet.</td></tr>
            {% endfor %}
        </table>
        </div>
    </div>
</div>
<script>
function editBot(el) {
    const d = el.dataset;
    document.getElementById('old_slug').value = d.slug || '';
    document.getElementById('custom_slug').value = d.slug || '';
    document.getElementById('bot_name').value = d.name || '';
    document.getElementById('bot_username').value = d.username || '';
    document.getElementById('redirect_url').value = d.url || '';
    document.getElementById('sub_text_1').value = d.sub1 || '';
    document.getElementById('sub_text_2').value = d.sub2 || '';
    window.scrollTo({top:0,behavior:'smooth'});
}
</script>
</body>
</html>
"""


@app.route("/", methods=["GET", "POST"])
def admin():
    if request.args.get("admin") != ADMIN_KEY or not ADMIN_KEY:
        abort(404)

    error = None
    try:
        bots = load_data()

        delete_slug = request.args.get("delete")
        if delete_slug:
            if delete_slug in bots:
                delete_bot(delete_slug)
            return redirect(f"/?admin={ADMIN_KEY}")

        if request.method == "POST" and request.form.get("action") == "save":
            slug = request.form.get("custom_slug", "").strip().lower().replace(" ", "-")
            old_slug = request.form.get("old_slug", "").strip()

            if not slug or len(slug) > 60 or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in slug):
                raise ValueError("Slug can contain only a-z, 0-9, hyphen and underscore (max 60 characters).")

            existing = bots.get(old_slug or slug, {})
            profile_pic = existing.get("profile_pic") or "/Image.jpeg"

            uploaded = request.files.get("profile_pic")
            if uploaded and uploaded.filename:
                profile_pic = upload_profile_image(uploaded)

            redirect_url = request.form.get("redirect_url", "").strip()
            if not (redirect_url.startswith("https://t.me/") or redirect_url.startswith("http://t.me/")):
                raise ValueError("Please enter a valid Telegram URL beginning with https://t.me/")

            data = {
                "bot_name": request.form.get("bot_name", "").strip(),
                "bot_username": request.form.get("bot_username", "").strip(),
                "redirect_url": redirect_url,
                "sub_text_1": request.form.get("sub_text_1", "").strip(),
                "sub_text_2": request.form.get("sub_text_2", "").strip(),
                "profile_pic": profile_pic,
            }
            save_bot(slug, data)
            if old_slug and old_slug != slug:
                delete_bot(old_slug)
            return redirect(f"/?admin={ADMIN_KEY}")

        return render_template_string(ADMIN_HTML, bots=bots, admin_key=ADMIN_KEY, error=error)

    except Exception as exc:
        error = str(exc)
        try:
            bots = load_data()
        except Exception:
            bots = {}
        return render_template_string(ADMIN_HTML, bots=bots, admin_key=ADMIN_KEY, error=error), 500


@app.route("/<path:path>")
def show_or_static(path):
    # Serve only files that are actually part of the deployed project.
    safe_path = os.path.normpath(path)
    if safe_path == path and not path.startswith(".."):
        full_path = os.path.join(BASE_DIR, path)
        if os.path.isfile(full_path):
            return send_from_directory(BASE_DIR, path)

    if "/" in path:
        abort(404)

    try:
        bots = load_data()
    except Exception:
        abort(503, description="Database is not configured. Set the Supabase environment variables.")
    data = bots.get(path)
    if not data:
        abort(404, description="Bot Link Not Found")

    return render_template_string(
        FRONTEND_HTML,
        bot_name=data.get("bot_name", ""),
        bot_username=data.get("bot_username", ""),
        redirect_url=data.get("redirect_url", "https://t.me/"),
        sub_text_1=data.get("sub_text_1", ""),
        sub_text_2=data.get("sub_text_2", ""),
        profile_pic=data.get("profile_pic", "/Image.jpeg"),
    )


@app.errorhandler(500)
def internal_error(error):
    return "Something went wrong. Check the Vercel Function logs and Supabase configuration.", 500


if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
