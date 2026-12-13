from datetime import datetime
from functools import wraps
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from auth_logic import AuthStore
from flask import (
    Flask,
    flash,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)
from token_logic import TokenEngine

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "tokenflow-dev-secret-key")

DEFAULT_RECORDS_DIR = os.path.join(BASE_DIR, "records")
auth = AuthStore(users_path=os.path.join(DEFAULT_RECORDS_DIR, "users.json"))
engines = {}
user_folders = {}


def resolve_user_folder(mobile: str) -> str:
    clean_mob = auth.clean_mobile(mobile)
    chosen = user_folders.get(clean_mob) or session.get(f"folder_{clean_mob}")
    if chosen:
        if os.path.isabs(chosen):
            return chosen
        return os.path.abspath(os.path.join(BASE_DIR, chosen))
    return DEFAULT_RECORDS_DIR


def get_engine_for_user(mobile: str) -> TokenEngine:
    clean_mob = auth.clean_mobile(mobile)
    target_dir = resolve_user_folder(clean_mob)
    os.makedirs(target_dir, exist_ok=True)

    if clean_mob not in engines:
        csv_file = os.path.join(target_dir, f"token_log_{clean_mob}.csv")
        engines[clean_mob] = TokenEngine(
            default_service_mins=5.0,
            window_size=20,
            csv_path=csv_file,
            records_dir=target_dir,
            user_tag=clean_mob,
        )
    else:
        if os.path.abspath(engines[clean_mob].records_dir) != os.path.abspath(
            target_dir
        ):
            engines[clean_mob].set_records_dir(target_dir, base_dir=BASE_DIR)
        else:
            engines[clean_mob].check_date_rollover()
    return engines[clean_mob]


def login_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        mob = session.get("user_mobile")
        if not mob:
            return redirect(url_for("login"))
        user = auth.get_user(mob)
        if not user:
            session.clear()
            return redirect(url_for("login"))
        return view_func(user, *args, **kwargs)

    return wrapper


BASE_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{{ org_name if org_name else "TokenFlow" }} — Smart Queue System</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
  {% block head %}{% endblock %}
</head>
<body class="bg-light">
  <nav class="navbar navbar-expand-lg navbar-dark bg-dark mb-4 shadow-sm">
    <div class="container">
      <a class="navbar-brand fw-bold" href="/">{{ org_name if org_name else "TokenFlow DS" }}</a>
      <div class="navbar-nav ms-auto align-items-center gap-2">
        <span class="badge bg-secondary text-light px-2 py-2" id="liveClockBadge">
          {{ now_str if now_str else "" }}
        </span>
        {% if user %}
          <a class="nav-link" href="/">Counter Desk</a>
          <a class="nav-link" href="/board" target="_blank">Status Board</a>
          <span class="text-light small px-2">{{ user.org_name }} ({{ user.mobile }})</span>
          <form action="/logout" method="POST" class="d-inline">
            <button type="submit" class="btn btn-sm btn-outline-light">Logout</button>
          </form>
        {% else %}
          <a class="nav-link" href="/login">Login</a>
          <a class="nav-link" href="/register">Create Account</a>
        {% endif %}
      </div>
    </div>
  </nav>

  <div class="container pb-5">
    {% with messages = get_flashed_messages(with_categories=true) %}
      {% if messages %}
        {% for category, message in messages %}
          <div class="alert alert-{{ category }} alert-dismissible fade show" role="alert">
            {{ message }}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
          </div>
        {% endfor %}
      {% endif %}
    {% endwith %}

    {% block content %}{% endblock %}
  </div>

  <script>
    function updateLiveDateTime() {
      const el = document.getElementById("liveClockBadge");
      if (!el) return;
      const now = new Date();
      const yyyy = now.getFullYear();
      const mm = String(now.getMonth() + 1).padStart(2, "0");
      const dd = String(now.getDate()).padStart(2, "0");
      const hh = String(now.getHours()).padStart(2, "0");
      const min = String(now.getMinutes()).padStart(2, "0");
      const ss = String(now.getSeconds()).padStart(2, "0");
      el.textContent = `Auto Date & Time: ${yyyy}-${mm}-${dd} ${hh}:${min}:${ss}`;
    }
    updateLiveDateTime();
    setInterval(updateLiveDateTime, 1000);
  </script>
  <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"></script>
</body>
</html>
"""

LOGIN_PAGE = """
<div class="row justify-content-center">
  <div class="col-md-5">
    <div class="card shadow-sm border-0">
      <div class="card-header bg-white fw-bold fs-5">Operator Login</div>
      <div class="card-body">
        <form action="/login" method="POST">
          <div class="mb-3">
            <label class="form-label">Mobile Number (User ID)</label>
            <input type="text" name="mobile" value="{{ mobile }}" class="form-control" maxlength="10" placeholder="10-digit mobile number" required>
          </div>
          <div class="mb-3">
            <label class="form-label">Password</label>
            <input type="password" name="password" class="form-control" placeholder="Enter password" required>
          </div>
          <button type="submit" class="btn btn-primary w-100 fw-bold">Login</button>
        </form>
        <hr>
        <div class="text-center">
          <span class="text-muted small">नवीन अकाउंट बनवायचे आहे?</span>
          <a href="/register" class="fw-bold text-decoration-none">Create Account (Hospital + OTP)</a>
        </div>
      </div>
    </div>
  </div>
</div>
"""

REGISTER_PAGE = """
<div class="row justify-content-center">
  <div class="col-md-6">
    <div class="card shadow-sm border-0">
      <div class="card-header bg-white fw-bold fs-5">Create User Account (Hospital + Mobile OTP + Password)</div>
      <div class="card-body">

        {% if demo_otp %}
          <div class="alert alert-warning">
            <strong>Demo OTP:</strong> <code>{{ demo_otp }}</code> (हा OTP खालील बॉक्समध्ये टाकून Verify करा)
          </div>
        {% endif %}

        <form action="/register" method="POST" class="mb-4">
          <input type="hidden" name="action" value="send_otp">
          <div class="mb-3">
            <label class="form-label">User Name (Hospital / Clinic / Center Name)</label>
            <input type="text" name="org_name" value="{{ org_name }}" class="form-control" placeholder="e.g., Sanjeevani Hospital Jalgaon" {% if otp_sent %}readonly{% endif %} required>
          </div>
          <div class="mb-3">
            <label class="form-label">Mobile Number (User ID - 10 digits)</label>
            <input type="text" name="mobile" value="{{ mobile }}" class="form-control" maxlength="10" placeholder="98XXXXXXXX" {% if otp_sent %}readonly{% endif %} required>
          </div>
          {% if not otp_sent %}
            <button type="submit" class="btn btn-outline-primary w-100 fw-bold">Send OTP</button>
          {% endif %}
        </form>

        {% if otp_sent and not otp_verified %}
          <form action="/register" method="POST" class="mb-4 border-top pt-3">
            <input type="hidden" name="action" value="verify_otp">
            <input type="hidden" name="mobile" value="{{ mobile }}">
            <div class="mb-3">
              <label class="form-label">Enter 6-digit OTP</label>
              <input type="text" name="otp" class="form-control" maxlength="6" placeholder="123456" required>
            </div>
            <button type="submit" class="btn btn-success w-100 fw-bold">Verify OTP</button>
          </form>
        {% endif %}

        {% if otp_verified %}
          <form action="/register" method="POST" class="border-top pt-3">
            <input type="hidden" name="action" value="create_account">
            <input type="hidden" name="mobile" value="{{ mobile }}">
            <input type="hidden" name="org_name" value="{{ org_name }}">
            <div class="mb-3">
              <label class="form-label">Set Password (min 4 chars)</label>
              <input type="password" name="password" class="form-control" required>
            </div>
            <div class="mb-3">
              <label class="form-label">Confirm Password</label>
              <input type="password" name="confirm_password" class="form-control" required>
            </div>
            <button type="submit" class="btn btn-primary w-100 fw-bold">Create Account &amp; Go to Login</button>
          </form>
        {% endif %}

        {% if otp_sent %}
          <form action="/register" method="POST" class="mt-2">
            <input type="hidden" name="action" value="reset_reg">
            <button type="submit" class="btn btn-sm btn-link text-secondary w-100">Change Hospital Name / Mobile Number</button>
          </form>
        {% endif %}

        <hr>
        <div class="text-center">
          <span class="text-muted small">आधीच अकाउंट आहे?</span>
          <a href="/login" class="fw-bold text-decoration-none">Login</a>
        </div>
      </div>
    </div>
  </div>
</div>
"""

COUNTER_PAGE = """
<div class="card shadow-sm border-0 mb-3">
  <div class="card-body py-2 d-flex flex-wrap justify-content-between align-items-center gap-2">
    <form action="/update-org" method="POST" class="row g-2 align-items-center flex-grow-1">
      <div class="col-auto">
        <span class="fw-bold text-secondary">Hospital / Center Name:</span>
      </div>
      <div class="col-md-5">
        <input type="text" name="org_name" value="{{ org_name }}" class="form-control form-control-sm" required>
      </div>
      <div class="col-auto">
        <button type="submit" class="btn btn-sm btn-dark">Update Name</button>
      </div>
    </form>
    <span class="badge bg-primary fs-6">Active Day: {{ stats.date }} (Auto Reset T-001 Daily)</span>
  </div>
</div>

<div class="card shadow-sm border-0 mb-4">
  <div class="card-body py-2">
    <form action="/set-history-folder" method="POST" class="row g-2 align-items-center">
      <div class="col-auto">
        <span class="fw-bold text-secondary">History Save Folder:</span>
      </div>
      <div class="col-md-6">
        <input type="text" id="historyFolderInput" name="history_folder" value="{{ history_folder }}" class="form-control form-control-sm" placeholder="e.g., records or E:\\NOTES\\project\\smart-queue-system\\history_data" required>
      </div>
      <div class="col-auto">
        <input type="file" id="folderPicker" webkitdirectory directory style="display:none">
        <button type="button" class="btn btn-sm btn-outline-secondary" onclick="document.getElementById('folderPicker').click()">Browse Folder</button>
      </div>
      <div class="col-auto">
        <button type="submit" class="btn btn-sm btn-primary">Set Folder</button>
      </div>
    </form>
  </div>
</div>

<script>
const picker = document.getElementById('folderPicker');
if (picker) {
  picker.addEventListener('change', function () {
    if (this.files && this.files.length > 0) {
      const rel = this.files[0].webkitRelativePath || '';
      const topFolder = rel.split('/')[0];
      if (topFolder) {
        document.getElementById('historyFolderInput').value = topFolder;
      }
    }
  });
}
</script>

<div class="row g-3 mb-4">
  <div class="col-md-3">
    <div class="card shadow-sm border-0">
      <div class="card-body">
        <small class="text-muted">Now Serving</small>
        <h3 class="fw-bold text-primary mb-0">{{ current.token_id if current else "None" }}</h3>
        <small>{{ current.name ~ " (" ~ current.service_type ~ ")" if current else "Counter Idle" }}</small>
      </div>
    </div>
  </div>
  <div class="col-md-3">
    <div class="card shadow-sm border-0">
      <div class="card-body">
        <small class="text-muted">Waiting in Queue</small>
        <h3 class="fw-bold mb-0">{{ stats.waiting }}</h3>
        <small>Issued Today: {{ stats.total_issued }}</small>
      </div>
    </div>
  </div>
  <div class="col-md-3">
    <div class="card shadow-sm border-0">
      <div class="card-body">
        <small class="text-muted">Rolling Avg Service Time</small>
        <h3 class="fw-bold text-success mb-0">{{ stats.avg_service_mins }} min</h3>
        <small>Completed Today: {{ stats.completed }}</small>
      </div>
    </div>
  </div>
  <div class="col-md-3 d-flex flex-column gap-2">
    {% if current %}
      <form action="/complete-current" method="POST" class="w-100">
        <button type="submit" class="btn btn-dark w-100 fw-bold shadow-sm">
          &#10003; Complete ({{ current.token_id }})
        </button>
      </form>
    {% endif %}
    <form action="/call-next" method="POST" class="w-100 flex-grow-1">
      <button type="submit" class="btn btn-success w-100 h-100 fs-5 fw-bold shadow-sm">
        Call Next Token &rarr;
      </button>
    </form>
  </div>
</div>

<div class="row g-4">
  <div class="col-md-4">
    <div class="card shadow-sm border-0 mb-4">
      <div class="card-header bg-white fw-bold">Issue New Patient Token</div>
      <div class="card-body">
        <form action="/new-token" method="POST">
          <div class="mb-3">
            <label class="form-label">Patient / Visitor Name</label>
            <input type="text" name="name" class="form-control" placeholder="e.g., Rahul Patil" required>
          </div>
          <div class="mb-3">
            <label class="form-label">Department / Counter</label>
            <select name="service_type" class="form-select">
              <option value="Patient Entry">Patient Entry (OPD)</option>
              <option value="Billing">Billing / Cash Counter</option>
              <option value="Diagnostics / Lab">Diagnostics / Lab</option>
              <option value="Pharmacy">Pharmacy / Medicine</option>
            </select>
          </div>
          <div class="mb-3">
            <label class="form-label">Priority Level</label>
            <select name="priority" class="form-select">
              <option value="1">1 - Emergency / Urgent</option>
              <option value="2">2 - Senior Citizen / Priority</option>
              <option value="3" selected>3 - Regular Patient</option>
            </select>
          </div>
          <button type="submit" class="btn btn-primary w-100">Generate Token (Auto Date &amp; Time)</button>
        </form>
      </div>
    </div>

    <div class="card shadow-sm border-0">
      <div class="card-header bg-white fw-bold">Instant Token Lookup</div>
      <div class="card-body">
        <form action="/" method="GET" class="d-flex gap-2">
          {% if selected_date %}<input type="hidden" name="history_date" value="{{ selected_date }}">{% endif %}
          <input type="text" name="search_id" value="{{ search_id }}" class="form-control" placeholder="e.g., T-001">
          <button type="submit" class="btn btn-outline-dark">Find</button>
        </form>
        {% if search_id %}
          <div class="mt-3 p-2 rounded bg-light border">
            {% if searched_token %}
              <strong>{{ searched_token.token_id }}</strong> ({{ searched_token.name }})<br>
              Department: {{ searched_token.service_type }}<br>
              Status: <span class="badge bg-info text-dark">{{ searched_token.status }}</span><br>
              Est. Wait: <strong>{{ searched_token.est_wait_mins }} mins</strong>
            {% else %}
              <span class="text-danger">Token not found.</span>
            {% endif %}
          </div>
        {% endif %}
      </div>
    </div>
  </div>

  <div class="col-md-8">
    <div class="card shadow-sm border-0 mb-4">
      <div class="card-header bg-white fw-bold d-flex justify-content-between">
        <span>Active Patient Queue</span>
        <span class="text-muted small">Estimated Wait Time</span>
      </div>
      <div class="table-responsive">
        <table class="table table-hover align-middle mb-0">
          <thead class="table-light">
            <tr>
              <th>Token</th>
              <th>Patient Name</th>
              <th>Department</th>
              <th>Priority</th>
              <th>Arrived At</th>
              <th>Est. Wait</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {% for item in queue %}
            <tr>
              <td class="fw-bold">{{ item.token_id }}</td>
              <td>{{ item.name }}</td>
              <td><span class="badge bg-light text-dark border">{{ item.service_type }}</span></td>
              <td>
                {% if item.priority == 1 %}
                  <span class="badge bg-danger">1 - Emergency</span>
                {% elif item.priority == 2 %}
                  <span class="badge bg-warning text-dark">2 - Priority</span>
                {% else %}
                  <span class="badge bg-secondary">3 - Regular</span>
                {% endif %}
              </td>
              <td class="small">{{ item.arrived_time_str or "-" }}</td>
              <td>{{ item.est_wait_mins }} min</td>
              <td>
                <form action="/cancel/{{ item.token_id }}" method="POST">
                  <button class="btn btn-sm btn-outline-danger">Cancel</button>
                </form>
              </td>
            </tr>
            {% else %}
            <tr>
              <td colspan="7" class="text-center text-muted py-4">No patients waiting in queue.</td>
            </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    </div>

    <div class="card shadow-sm border-0">
      <div class="card-header bg-white fw-bold d-flex flex-wrap justify-content-between align-items-center gap-2">
        <span>Saved Patient History ({{ selected_date }})</span>
        <form action="/" method="GET" class="d-flex align-items-center gap-2">
          {% if search_id %}<input type="hidden" name="search_id" value="{{ search_id }}">{% endif %}
          <select name="history_date" class="form-select form-select-sm" onchange="this.form.submit()">
            {% if stats.date not in history_dates %}
              <option value="{{ stats.date }}" selected>{{ stats.date }} (Today)</option>
            {% endif %}
            {% for d in history_dates %}
              <option value="{{ d }}" {% if d == selected_date %}selected{% endif %}>
                {{ d }}{% if d == stats.date %} (Today){% endif %}
              </option>
            {% endfor %}
          </select>
        </form>
      </div>
      <div class="table-responsive">
        <table class="table table-sm table-striped align-middle mb-0">
          <thead class="table-light">
            <tr>
              <th>Token</th>
              <th>Name</th>
              <th>Department</th>
              <th>Completed At</th>
              <th>Wait</th>
              <th>Service</th>
            </tr>
          </thead>
          <tbody>
            {% for h in history_rows %}
            <tr>
              <td class="fw-bold">{{ h.token_id }}</td>
              <td>{{ h.name }}</td>
              <td>{{ h.service_type }}</td>
              <td class="small">{{ h.completed_at_str or "-" }}</td>
              <td>{{ h.wait_mins }}m</td>
              <td>{{ h.service_mins }}m</td>
            </tr>
            {% else %}
            <tr>
              <td colspan="6" class="text-center text-muted py-3">या तारखेसाठी अजून पूर्ण झालेली हिस्टरी नाही.</td>
            </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
  </div>
</div>
"""

BOARD_PAGE = """
<meta http-equiv="refresh" content="5">
<div class="text-center p-5 mb-4 bg-dark text-white rounded-3 shadow">
  <h6 class="text-uppercase text-warning mb-2">{{ org_name }} ({{ stats.date }})</h6>
  <h5 class="text-uppercase text-info">Now Serving</h5>
  <h1 class="display-1 fw-bold">{{ current.token_id if current else "---" }}</h1>
  <p class="fs-4 mb-0">{{ current.name ~ " — " ~ current.service_type if current else "Waiting for next patient" }}</p>
</div>

<div class="card shadow-sm border-0">
  <div class="card-header bg-white fw-bold d-flex justify-content-between">
    <span>Up Next</span>
    <span>Avg Service Time: {{ stats.avg_service_mins }} mins</span>
  </div>
  <ul class="list-group list-group-flush">
    {% for item in queue[:6] %}
    <li class="list-group-item d-flex justify-content-between align-items-center fs-5">
      <span><strong>{{ item.token_id }}</strong> — {{ item.name }} <small class="text-muted">({{ item.service_type }})</small></span>
      <span class="badge bg-primary rounded-pill">~{{ item.est_wait_mins }} min wait</span>
    </li>
    {% else %}
    <li class="list-group-item text-center text-muted py-4">Queue is empty.</li>
    {% endfor %}
  </ul>
</div>
"""


def render_page(body_html: str, **context):
    full_template = BASE_PAGE.replace("{% block content %}{% endblock %}", body_html)
    context.setdefault("now_str", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    return render_template_string(full_template, **context)


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_mobile") and auth.get_user(session["user_mobile"]):
        return redirect(url_for("counter_desk"))

    prefill_mobile = session.pop("login_prefill_mobile", "")

    if request.method == "POST":
        mob = auth.clean_mobile(request.form.get("mobile", ""))
        password = request.form.get("password", "")
        user = auth.get_user(mob)

        if not user:
            flash("हा मोबाइल नंबर नोंदणीकृत नाही. आधी Create Account करा.", "warning")
            return render_page(LOGIN_PAGE, mobile=mob)

        if auth.verify_password(mob, password):
            session["user_mobile"] = mob
            get_engine_for_user(mob)
            flash(f"स्वागत आहे, {user['org_name']}!", "success")
            return redirect(url_for("counter_desk"))

        flash("चुकीचा पासवर्ड! पुन्हा प्रयत्न करा.", "danger")
        return render_page(LOGIN_PAGE, mobile=mob)

    return render_page(LOGIN_PAGE, mobile=prefill_mobile)


@app.route("/register", methods=["GET", "POST"])
def register():
    otp_sent = session.get("reg_otp_sent", False)
    otp_verified = session.get("reg_otp_verified", False)
    draft_mobile = session.get("reg_mobile", "")
    draft_org = session.get("reg_org", "")
    demo_otp = session.get("demo_otp_display", "")

    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "reset_reg":
            for key in (
                "reg_mobile",
                "reg_org",
                "reg_otp_sent",
                "reg_otp_verified",
                "demo_otp_display",
            ):
                session.pop(key, None)
            return redirect(url_for("register"))

        if action == "send_otp":
            mob = auth.clean_mobile(request.form.get("mobile", ""))
            org_name = request.form.get("org_name", "").strip()

            if not org_name:
                flash("कृपया हॉस्पिटल / सेंटरचे नाव टाका.", "danger")
                return render_page(
                    REGISTER_PAGE,
                    mobile=mob,
                    org_name=org_name,
                    otp_sent=False,
                    otp_verified=False,
                )

            if len(mob) != 10:
                flash("कृपया वैध १० अंकी मोबाइल नंबर टाका.", "danger")
                return render_page(
                    REGISTER_PAGE,
                    mobile=mob,
                    org_name=org_name,
                    otp_sent=False,
                    otp_verified=False,
                )

            if auth.user_exists(mob):
                flash("हा मोबाइल नंबर आधीच नोंदणीकृत आहे. थेट Login करा.", "info")
                session["login_prefill_mobile"] = mob
                return redirect(url_for("login"))

            code, sent_ok, status_msg = auth.create_otp(mob)
            session["reg_mobile"] = mob
            session["reg_org"] = org_name
            session["reg_otp_sent"] = True
            session["reg_otp_verified"] = False
            session["demo_otp_display"] = "" if sent_ok else code
            flash(status_msg, "success" if sent_ok else "info")
            return redirect(url_for("register"))

        if action == "verify_otp":
            mob = auth.clean_mobile(
                request.form.get("mobile") or session.get("reg_mobile", "")
            )
            otp_input = request.form.get("otp", "").strip()
            if auth.verify_otp(mob, otp_input):
                session["reg_mobile"] = mob
                session["reg_otp_verified"] = True
                session.pop("demo_otp_display", None)
                flash(
                    "मोबाइल नंबर व्हेरिफाय झाला! आता तुमचा पासवर्ड सेट करा.",
                    "success",
                )
            else:
                flash("चुकीचा किंवा मुदत संपलेला OTP.", "danger")
            return redirect(url_for("register"))

        if action == "create_account":
            mob = auth.clean_mobile(
                request.form.get("mobile") or session.get("reg_mobile", "")
            )
            org_name = (
                request.form.get("org_name") or session.get("reg_org", "")
            ).strip()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            if not session.get("reg_otp_verified"):
                flash("अकाउंट तयार करण्यापूर्वी OTP व्हेरिफाय करा.", "warning")
                return redirect(url_for("register"))

            if password != confirm_password:
                flash("दोन्ही पासवर्ड सारखे नाहीत.", "danger")
                return redirect(url_for("register"))

            ok, msg = auth.register_user(mob, org_name, password)
            if ok:
                for key in (
                    "reg_mobile",
                    "reg_org",
                    "reg_otp_sent",
                    "reg_otp_verified",
                    "demo_otp_display",
                ):
                    session.pop(key, None)
                get_engine_for_user(mob)
                session.pop("user_mobile", None)
                session["login_prefill_mobile"] = mob
                flash(msg, "success")
                return redirect(url_for("login"))

            flash(msg, "danger")
            return redirect(url_for("register"))

    return render_page(
        REGISTER_PAGE,
        mobile=draft_mobile,
        org_name=draft_org,
        otp_sent=otp_sent,
        otp_verified=otp_verified,
        demo_otp=demo_otp,
    )


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("तुम्ही लॉगआउट झाले आहात.", "info")
    return redirect(url_for("login"))


@app.route("/set-history-folder", methods=["POST"])
@login_required
def set_history_folder(user):
    mob = auth.clean_mobile(user["mobile"])
    chosen = request.form.get("history_folder", "").strip()
    if chosen:
        if os.path.isabs(chosen):
            resolved = chosen
        else:
            resolved = os.path.abspath(os.path.join(BASE_DIR, chosen))
        os.makedirs(resolved, exist_ok=True)
        user_folders[mob] = resolved
        session[f"folder_{mob}"] = resolved
        get_engine_for_user(mob)
        flash(f"History Save Folder सेट झाले: {resolved}", "success")
    return redirect(url_for("counter_desk"))


@app.route("/", methods=["GET"])
@login_required
def counter_desk(user):
    engine = get_engine_for_user(user["mobile"])
    stats = engine.get_stats()
    search_id = request.args.get("search_id", "").strip()
    searched_token = engine.lookup_token(search_id) if search_id else None
    current = (
        engine.tokens.get(engine.current_token) if engine.current_token else None
    )

    history_dates = engine.list_history_dates()
    selected_date = request.args.get("history_date", "").strip() or stats["date"]
    history_rows = engine.get_history_by_date(selected_date)

    return render_page(
        COUNTER_PAGE,
        user=user,
        org_name=user["org_name"],
        current=current,
        queue=engine.get_queue_snapshot(),
        stats=stats,
        search_id=search_id,
        searched_token=searched_token,
        history_folder=engine.records_dir,
        history_dates=history_dates,
        selected_date=selected_date,
        history_rows=history_rows,
    )


@app.route("/update-org", methods=["POST"])
@login_required
def update_org(user):
    new_name = request.form.get("org_name", "").strip()
    if new_name:
        auth.update_org_name(user["mobile"], new_name)
        flash("हॉस्पिटल / सेंटरचे नाव अपडेट झाले.", "success")
    return redirect(url_for("counter_desk"))


@app.route("/new-token", methods=["POST"])
@login_required
def new_token(user):
    engine = get_engine_for_user(user["mobile"])
    name = request.form.get("name", "Walk-in")
    service_type = request.form.get("service_type", "Patient Entry")
    try:
        priority = int(request.form.get("priority", 3))
    except ValueError:
        priority = 3
    engine.add_token(name=name, service_type=service_type, priority=priority)
    return redirect(url_for("counter_desk"))


@app.route("/complete-current", methods=["POST"])
@login_required
def complete_current(user):
    engine = get_engine_for_user(user["mobile"])
    completed = engine.complete_current()
    if completed:
        flash(
            f"{completed['token_id']} ({completed['name']}) — Complete झाला आणि हिस्टरी सेव्ह झाली.",
            "success",
        )
    return redirect(url_for("counter_desk"))


@app.route("/call-next", methods=["POST"])
@login_required
def call_next(user):
    engine = get_engine_for_user(user["mobile"])
    engine.serve_next()
    return redirect(url_for("counter_desk"))


@app.route("/cancel/<token_id>", methods=["POST"])
@login_required
def cancel_token(user, token_id):
    engine = get_engine_for_user(user["mobile"])
    engine.cancel_token(token_id)
    return redirect(url_for("counter_desk"))


@app.route("/board", methods=["GET"])
@login_required
def status_board(user):
    engine = get_engine_for_user(user["mobile"])
    current = (
        engine.tokens.get(engine.current_token) if engine.current_token else None
    )
    return render_page(
        BOARD_PAGE,
        user=user,
        org_name=user["org_name"],
        current=current,
        queue=engine.get_queue_snapshot(),
        stats=engine.get_stats(),
    )


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=debug_mode)