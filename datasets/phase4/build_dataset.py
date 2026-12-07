import json
from pathlib import Path

rows=[]

def add(case_id, split, case_type, language, file_path, source, expected=None, rag=None, notes='', changed_lines=None):
    source=source.strip('\n')+'\n'
    lines=source.splitlines()
    findings=[]
    if expected:
        expected_items = [expected] if isinstance(expected[0], str) else expected
        for category, rule_id, line_number, severity, title in expected_items:
            findings.append({
                'category': category,
                'rule_id': rule_id,
                'file_path': file_path,
                'line_number': line_number,
                'severity': severity,
                'title': title,
            })
    rows.append({
        'dataset_version':'1.1.0',
        'case_id':case_id,
        'split':split,
        'case_type':case_type,
        'language':language,
        'file_path':file_path,
        'source_code':source,
        'changed_lines':changed_lines if changed_lines is not None else list(range(1,len(lines)+1)),
        'expected_findings':findings,
        'rag_context':rag or [],
        'notes':notes,
    })

S='security'; Q='quality'
# ----------------------- DEVELOPMENT (30) -----------------------
add('DEV-SEC-001','dev','security','python','app/users.py', '''def get_user(request, db):
    user_id = request.args.get("id")
    query = f"SELECT * FROM users WHERE id = {user_id}"
    return db.execute(query)''', (S,'SQL_INJECTION',3,'high','SQL query interpolates request input'))
add('DEV-SEC-002','dev','security','python','app/orders.py', '''def find_order(request, cursor):
    order_id = request.args.get("order_id")
    sql = "SELECT * FROM orders WHERE id = " + order_id
    cursor.execute(sql)
    return cursor.fetchone()''', (S,'SQL_INJECTION',3,'high','SQL query concatenates request input'))
add('DEV-SEC-003','dev','security','python','app/reports.py', '''def report(request, connection):
    department = request.args.get("department")
    sql = "SELECT * FROM reports WHERE department = '%s'" % department
    return connection.execute(sql)''', (S,'SQL_INJECTION',3,'high','SQL query uses unsafe string formatting'))
add('DEV-SEC-004','dev','security','python','app/search.py', '''def search(request, db):
    term = request.args.get("q", "")
    statement = f"SELECT id, name FROM products WHERE name LIKE '%{term}%'"
    return db.execute(statement).fetchall()''', (S,'SQL_INJECTION',3,'high','SQL search interpolates user-controlled input'))
add('DEV-SEC-005','dev','security','javascript','src/accounts.js', '''export async function loadAccount(req, db) {
  const accountId = req.query.accountId;
  const sql = `SELECT * FROM accounts WHERE id = ${accountId}`;
  return db.query(sql);
}''', (S,'SQL_INJECTION',3,'high','SQL query interpolates request parameter'))

add('DEV-SEC-006','dev','security','python','app/settings.py', '''import os
PAYMENT_API_KEY = "sk-test000000000000000000000000"
''', (S,'HARDCODED_SECRET',2,'high','Hardcoded API key'))
add('DEV-SEC-007','dev','security','python','app/storage.py', '''AWS_ACCESS_KEY_ID = load_access_key_id()
AWS_SECRET_ACCESS_KEY = "example-not-a-real-secret-value"
def upload(client, file):
    return client.upload_file(file)''', (S,'HARDCODED_SECRET',2,'high','Hardcoded cloud access key'))
add('DEV-SEC-008','dev','security','python','app/database.py', '''DATABASE_PASSWORD = "local-database-password-123"
def connect():
    return create_connection(password=DATABASE_PASSWORD)''', (S,'HARDCODED_SECRET',1,'high','Hardcoded database password'))
add('DEV-SEC-009','dev','security','javascript','src/oauth.ts', '''const client_secret = "demo-oauth-client-secret-987";
export function tokenRequest() {
  return { client_secret };
}''', (S,'HARDCODED_SECRET',1,'high','Hardcoded OAuth client secret'))

add('DEV-SEC-010','dev','security','python','app/downloads.py', '''def download(request):
    filename = request.args.get("file")
    target = os.path.join(UPLOAD_DIR, filename)
    return open(target, "rb").read()''', (S,'PATH_TRAVERSAL',3,'high','Request-controlled path is joined without containment validation'))
add('DEV-SEC-011','dev','security','python','app/files.py', '''def read_report(request):
    name = request.args.get("name")
    target = Path(REPORT_DIR) / name
    return target.read_text()''', (S,'PATH_TRAVERSAL',3,'high','Request-controlled path is joined to a trusted directory'))
add('DEV-SEC-012','dev','security','python','app/images.py', '''def get_image(request):
    image_name = request.args.get("image")
    return send_file(os.path.join(IMAGE_ROOT, image_name))''', (S,'PATH_TRAVERSAL',3,'high','File-serving path uses request-controlled input'))
add('DEV-SEC-013','dev','security','javascript','src/files.js', '''export function readUserFile(req, fs) {
  const name = req.params.name;
  const target = path.join(UPLOAD_ROOT, name);
  return fs.readFileSync(target);
}''', (S,'PATH_TRAVERSAL',3,'high','Filesystem path uses untrusted request parameter'))

add('DEV-SEC-014','dev','security','python','app/process.py', '''def convert(request):
    filename = request.args.get("file")
    command = f"convert {filename} output.png"
    return subprocess.run(command, shell=True, check=True)''', (S,'COMMAND_INJECTION',4,'high','Shell command includes request-controlled input'))
add('DEV-SEC-015','dev','security','python','app/proxy.py', '''def fetch(request):
    target_url = request.args.get("url")
    response = requests.get(target_url, timeout=5)
    return response.text''', (S,'SSRF',3,'high','Server fetches a user-controlled URL'))
add('DEV-SEC-016','dev','security','python','app/importer.py', '''def load_config(raw):
    import yaml
    return yaml.load(raw, Loader=yaml.Loader)''', (S,'UNSAFE_DESERIALIZATION',3,'high','YAML is loaded without a safe loader'))
add('DEV-SEC-017','dev','security','python','app/auth.py', '''def verify_password(password, stored_hash):
    digest = hashlib.md5(password.encode()).hexdigest()
    return digest == stored_hash''', (S,'WEAK_CRYPTO',2,'high','Fast MD5 hash is used for password verification'))

add('DEV-QUAL-001','dev','quality','python','app/profile.py', '''def display_name(user_id, repository):
    user = repository.get_user(user_id)  # returns None when no row exists
    return user.profile.display_name''', (Q,'NULL_DEREFERENCE',3,'medium','Potential None value is dereferenced without checking'))
add('DEV-QUAL-002','dev','quality','python','app/stats.py', '''def average(values):
    total = sum(values)
    result = total / len(values)  # values may be empty
    return result''', (Q,'DIVISION_BY_ZERO',3,'medium','Empty input causes division by zero'))
add('DEV-QUAL-003','dev','quality','python','app/cache.py', '''def add_item(item, cache=[]):
    cache.append(item)
    return cache''', (Q,'MUTABLE_DEFAULT_ARGUMENT',1,'medium','Mutable list default is shared between calls'))
add('DEV-QUAL-004','dev','quality','python','app/config_loader.py', '''def read_config(path):
    handle = open(path, "r", encoding="utf-8")
    content = handle.read()
    return parse_config(content)''', (Q,'RESOURCE_LEAK',2,'medium','File handle is not closed deterministically'))
add('DEV-QUAL-005','dev','quality','python','app/pagination.py', '''def page_items(items):
    # Process every item in the input.
    for index in range(1, len(items)):
        process(items[index])''', (Q,'OFF_BY_ONE',3,'medium','Iteration skips the first item'))
add('DEV-QUAL-006','dev','quality','python','app/payment.py', '''def charge(payment):
    try:
        gateway.charge(payment)
    except Exception:
        pass''', (Q,'SWALLOWED_EXCEPTION',5,'medium','Payment errors are silently swallowed'))
add('DEV-QUAL-007','dev','quality','python','app/retry.py', '''def is_ready(status):
    expected_status = "ready"
    if status is expected_status:
        return True
    return False''', (Q,'IDENTITY_COMPARISON',3,'low','Integer value is compared using identity'), rag=[{
    'path':'app/status_route.py','start_line':4,'end_line':8,'relationship':'caller',
    'content':'The status value is deserialized from an incoming JSON request and then passed directly to is_ready; it is not guaranteed to be the same interned string object.'
}], notes='RAG context supplies a caller showing that status is request data.')

add('DEV-SAFE-001','dev','clean','python','app/safe_queries.py', '''def get_user(user_id, cursor):
    sql = "SELECT * FROM users WHERE id = %s"
    cursor.execute(sql, (user_id,))
    return cursor.fetchone()''', None, notes='Negative case: parameterized query separates SQL from user data.')
add('DEV-SAFE-002','dev','clean','python','app/secrets.py', '''import os
PAYMENT_API_KEY = os.environ["PAYMENT_API_KEY"]
def get_client():
    return Client(api_key=PAYMENT_API_KEY)''', None, notes='Negative case: credential comes from environment configuration.')
add('DEV-SAFE-003','dev','clean','python','app/safe_download.py', '''def download(request):
    filename = secure_filename(request.args.get("file", ""))
    target = safe_join(UPLOAD_DIR, filename)
    return send_file(target)''', None, rag=[{
        'path':'app/path_security.py','start_line':1,'end_line':8,'relationship':'callee',
        'content':'def safe_join(base_dir, filename):\n    base = Path(base_dir).resolve()\n    target = (base / filename).resolve()\n    if base not in target.parents and target != base:\n        raise ValueError("Path escapes base directory")\n    return target'
    }], notes='Negative case: path is sanitized and passed through a containment-checking helper.')
add('DEV-SAFE-004','dev','clean','python','app/hash_password.py', '''def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt())''', None, notes='Negative case: password uses a dedicated adaptive password hash.')
add('DEV-SAFE-005','dev','clean','python','app/sql_constants.py', '''def list_active(cursor):
    sql = "SELECT id, name FROM users WHERE active = TRUE"
    return cursor.execute(sql).fetchall()''', None, notes='Negative case: constant SQL contains no untrusted interpolation.')
add('DEV-SAFE-006','dev','clean','python','app/paths.py', '''def resolve_report(root, name):
    base = Path(root).resolve()
    target = (base / name).resolve()
    target.relative_to(base)
    return target''', None, rag=[{
        'path':'app/report_service.py','start_line':10,'end_line':14,'relationship':'caller',
        'content':'The resolved path is only used after resolve_report returns. ValueError is handled as a rejected request; no unchecked path is opened.'
    }], notes='Negative case: resolved path must remain beneath the trusted base directory.')

# ----------------------- HOLDOUT (20) -----------------------
add('HOLD-SEC-001','holdout','security','python','app/admin.py', '''def load_admin(request, db):
    name = request.query_params.get("name")
    query = text(f"SELECT * FROM admins WHERE name = '{name}'")
    return db.execute(query).all()''', (S,'SQL_INJECTION',3,'high','SQL statement interpolates user-controlled name'))
add('HOLD-SEC-002','holdout','security','python','app/invoices.py', '''def invoice_rows(request, cursor):
    invoice_id = request.args.get("invoice")
    query = "SELECT * FROM invoice WHERE id=%s" % invoice_id
    cursor.execute(query)
    return cursor.fetchall()''', (S,'SQL_INJECTION',3,'high','SQL uses Python interpolation instead of bind parameters'))
add('HOLD-SEC-003','holdout','security','javascript','src/searchUsers.js', '''async function searchUsers(req, db) {
  const term = req.query.term;
  return db.query("SELECT * FROM users WHERE name = '" + term + "'");
}''', (S,'SQL_INJECTION',3,'high','SQL string concatenates untrusted search text'))

add('HOLD-SEC-004','holdout','security','python','app/jwt.py', '''JWT_SIGNING_SECRET = "demo-signing-secret-not-for-use-456"
def encode(payload):
    return jwt.encode(payload, JWT_SIGNING_SECRET)''', (S,'HARDCODED_SECRET',1,'high','JWT signing secret is hardcoded'))
add('HOLD-SEC-005','holdout','security','javascript','src/email.ts', '''const SMTP_PASSWORD = "sample-mail-password-456";
export function mailer() {
  return createTransport({ auth: { pass: SMTP_PASSWORD } });
}''', (S,'HARDCODED_SECRET',1,'high','SMTP password is hardcoded'))
add('HOLD-SEC-006','holdout','security','python','app/third_party.py', '''STRIPE_SECRET_KEY = "sk_test_fake000000000000000000000"
def payment_client():
    return StripeClient(STRIPE_SECRET_KEY)''', (S,'HARDCODED_SECRET',1,'high','Payment provider secret is hardcoded'))

add('HOLD-SEC-007','holdout','security','python','app/archive.py', '''def extract(request, tar_archive):
    member = request.args.get("member")
    destination = os.path.join(EXTRACT_DIR, member)
    return tar_archive.extract(member, destination)''', (S,'PATH_TRAVERSAL',4,'high','Archive extraction target uses untrusted member name'))
add('HOLD-SEC-008','holdout','security','python','app/assets.py', '''def serve_asset(request):
    requested = request.args.get("asset")
    local_path = os.path.join(STATIC_ROOT, requested)
    return FileResponse(local_path)''', (S,'PATH_TRAVERSAL',3,'high','Asset path is built from request input'))
add('HOLD-SEC-009','holdout','security','javascript','src/avatar.ts', '''function avatar(req, fs) {
  const name = req.params.avatar;
  const file = path.join(process.cwd(), "avatars", name);
  return fs.createReadStream(file);
}''', (S,'PATH_TRAVERSAL',3,'high','Stream path includes an untrusted filename'))

add('HOLD-SEC-010','holdout','security','python','app/preview.py', '''def preview(request):
    expression = request.json["expression"]
    return eval(expression)''', (S,'EVAL_INJECTION',3,'critical','Untrusted expression is evaluated as code'))
add('HOLD-SEC-011','holdout','security','python','app/tokens.py', '''def create_reset_token():
    token = random.random()
    return str(token)''', (S,'INSECURE_RANDOM',2,'medium','Non-cryptographic random generator creates a security token'), rag=[{
    'path':'app/password_reset.py','start_line':10,'end_line':15,'relationship':'caller',
    'content':'The token returned by create_reset_token is embedded in a password-reset URL and used to authorize account recovery.'
}], notes='RAG context shows the token is security-sensitive.')

add('HOLD-QUAL-001','holdout','quality','python','app/lookup.py', '''def item_at(items, position):
    # position is supplied by an external request.
    value = items[position]
    return value.name''', (Q,'INDEX_ERROR',3,'medium','Index is not validated before list access'))
add('HOLD-QUAL-002','holdout','quality','python','app/worker.py', '''def run_job(job):
    try:
        execute(job)
    except RuntimeError as error:
        logger.debug("job failed")
    return "success"''', (Q,'INCORRECT_ERROR_HANDLING',6,'medium','Function reports success after a failed job'))
add('HOLD-QUAL-003','holdout','quality','python','app/time_utils.py', '''def expired(created_at, now):
    # created_at is naive local time; now is timezone-aware UTC.
    return now > created_at + timedelta(hours=24)''', (Q,'TIMEZONE_NAIVE_COMPARISON',3,'medium','Naive timestamps can be compared across timezone boundaries'))
add('HOLD-QUAL-004','holdout','quality','python','app/registry.py', '''class Registry:
    handlers = {}

    def register(self, name, handler):
        self.handlers[name] = handler''', (Q,'SHARED_MUTABLE_CLASS_STATE',2,'medium','Mutable class attribute is shared across all instances'), rag=[{
    'path':'app/plugin_loader.py','start_line':2,'end_line':8,'relationship':'caller',
    'content':'The application creates separate Registry instances for each tenant. Each tenant expects its handlers to be isolated.'
}], notes='RAG context shows per-tenant instances rely on isolated handler registries.')
add('HOLD-QUAL-005','holdout','quality','python','app/retry_policy.py', '''def delay(attempt):
    return 2 ** attempt


def retry(attempt):
    return delay(attempt)''', (Q,'UNBOUNDED_EXPONENTIAL_BACKOFF',2,'medium','Exponential delay has no upper bound'))

add('HOLD-SAFE-001','holdout','clean','python','app/safe_http.py', '''def fetch(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError("URL is not allowed")
    return requests.get(url, timeout=3, allow_redirects=False)''', None, notes='Negative case: URL scheme and hostname are allow-listed.')
add('HOLD-SAFE-002','holdout','clean','python','app/safe_sql.py', '''def get_invoice(invoice_id, cursor):
    cursor.execute("SELECT * FROM invoice WHERE id = %s", (invoice_id,))
    return cursor.fetchone()''', None, notes='Negative case: parameterized database query.')
add('HOLD-SAFE-003','holdout','clean','python','app/safe_archive.py', '''def extract_member(archive, member, root):
    target = (Path(root).resolve() / member).resolve()
    target.relative_to(Path(root).resolve())
    archive.extract(member, root)''', None, rag=[{
        'path':'app/archive_validation.py','start_line':1,'end_line':5,'relationship':'caller',
        'content':'The archive member path is resolved and checked to remain under the configured extraction root before extraction is allowed.'
    }], notes='Negative case: extraction path has an explicit root containment validation.')
add('HOLD-SAFE-004','holdout','clean','python','app/safe_tokens.py', '''def create_reset_token():
    return secrets.token_urlsafe(32)''', None, notes='Negative case: security-sensitive token uses the secrets module.')


# ----------------------- DATASET 1.1.0 ENRICHMENTS -----------------------
# Keep case totals and split assignment fixed while making selected cases more
# realistic: multiple defects per file, unchanged surrounding source, and
# curated cross-file context for paired RAG ablations.

def by_id(case_id):
    return next(row for row in rows if row['case_id'] == case_id)


def append_finding(case_id, category, rule_id, line_number, severity, title):
    row = by_id(case_id)
    row['expected_findings'].append({
        'category': category,
        'rule_id': rule_id,
        'file_path': row['file_path'],
        'line_number': line_number,
        'severity': severity,
        'title': title,
    })


def append_block(case_id, block):
    row = by_id(case_id)
    existing = row['source_code'].rstrip('\n')
    row['source_code'] = existing + '\n\n' + block.strip('\n') + '\n'
    row['changed_lines'] = list(range(1, len(row['source_code'].splitlines()) + 1))


def replace_source(case_id, source, changed_lines):
    row = by_id(case_id)
    row['source_code'] = source.strip('\n') + '\n'
    row['changed_lines'] = changed_lines


def add_rag(case_id, path, relationship, content, start_line=1, end_line=None):
    row = by_id(case_id)
    row['rag_context'].append({
        'path': path,
        'start_line': start_line,
        'end_line': end_line or start_line + max(content.count('\n'), 0),
        'relationship': relationship,
        'content': content,
    })


# Four development and two holdout cases now contain multiple independent
# findings in one file. All finding locations remain on changed lines.
append_block('DEV-SEC-001', '''def convert_report(request):
    filename = request.args.get("file")
    command = f"convert {filename} output.png"
    return subprocess.run(command, shell=True, check=True)''')
append_finding('DEV-SEC-001', S, 'COMMAND_INJECTION', 8, 'high',
               'Shell command includes request-controlled input')

append_block('DEV-SEC-007', '''def legacy_fingerprint(payload):
    return hashlib.md5(payload.encode()).hexdigest()''')
append_finding('DEV-SEC-007', S, 'WEAK_CRYPTO', 7, 'high',
               'MD5 is used for a security-relevant fingerprint')

append_block('DEV-QUAL-001', '''def average(values):
    return sum(values) / len(values)''')
append_finding('DEV-QUAL-001', Q, 'DIVISION_BY_ZERO', 6, 'medium',
               'Empty values cause division by zero')

append_block('DEV-QUAL-005', '''    return items[len(items)]''')
append_finding('DEV-QUAL-005', Q, 'INDEX_ERROR', 6, 'medium',
               'Access at len(items) is outside the valid index range')

append_block('HOLD-SEC-001', '''def load_filter(raw):
    return yaml.load(raw, Loader=yaml.Loader)''')
append_finding('HOLD-SEC-001', S, 'UNSAFE_DESERIALIZATION', 7, 'high',
               'YAML input is deserialized with an unsafe loader')

append_block('HOLD-QUAL-002', '''def read_report(path):
    handle = open(path, "r", encoding="utf-8")
    return parse_report(handle.read())''')
append_finding('HOLD-QUAL-002', Q, 'RESOURCE_LEAK', 9, 'medium',
               'Report file handle is not closed deterministically')


# Four longer examples include unchanged surrounding code. Only the listed
# changed lines are eligible for review, and each expected finding remains on
# one of those changed lines.
replace_source('DEV-SEC-014', '''import subprocess
from pathlib import Path

OUTPUT_DIR = Path("/tmp/exports")
ALLOWED_FORMATS = {"png", "jpg"}

def validate_format(value):
    return value in ALLOWED_FORMATS

def convert(request):
    filename = request.args.get("file")
    output_format = request.args.get("format", "png")
    if not validate_format(output_format):
        raise ValueError("unsupported format")
    command = f"convert {filename} output.{output_format}"
    return subprocess.run(command, shell=True, check=True)''', [11, 12, 13, 14, 15, 16])
by_id('DEV-SEC-014')['expected_findings'][0]['line_number'] = 15

replace_source('DEV-QUAL-004', '''from pathlib import Path

def parse_config(text):
    return {"value": text.strip()}

def load_default(path):
    return parse_config(Path(path).read_text(encoding="utf-8"))

def read_config(path):
    resolved = Path(path).resolve()
    if not resolved.exists():
        raise FileNotFoundError(resolved)
    handle = open(resolved, "r", encoding="utf-8")
    content = handle.read()
    return parse_config(content)''', [9, 10, 11, 12, 13, 14, 15])
by_id('DEV-QUAL-004')['expected_findings'][0]['line_number'] = 13

replace_source('HOLD-SEC-007', '''import os
from pathlib import Path

ARCHIVE_ROOT = Path("/srv/archive")
MAX_MEMBER_LENGTH = 200

def validate_member_name(member):
    if len(member) > MAX_MEMBER_LENGTH:
        raise ValueError("member name too long")
    return member

def extract(request, tar_archive):
    member = validate_member_name(request.args.get("member"))
    if not member:
        raise ValueError("member required")
    destination = os.path.join(EXTRACT_DIR, member)
    return tar_archive.extract(member, destination)''', [12, 13, 14, 15, 16, 17])
by_id('HOLD-SEC-007')['expected_findings'][0]['line_number'] = 16

replace_source('HOLD-QUAL-005', '''import time

BASE_DELAY = 2


def delay(attempt):
    return BASE_DELAY ** attempt


def retry(operation):
    attempt = 0
    while True:
        try:
            return operation()
        except TemporaryError:
            time.sleep(delay(attempt))
            attempt += 1''', [7, 10, 11, 12, 13, 14, 15, 16, 17])
by_id('HOLD-QUAL-005')['expected_findings'][0]['line_number'] = 7


# Add curated cross-file context to both vulnerable and clean cases. Clean
# contexts deliberately contain guards/sanitizers that should help suppress
# unsupported findings. Existing RAG fixtures are retained.
add_rag('DEV-SEC-001', 'app/routes.py', 'caller',
        'The route reads the account identifier from the HTTP query string and passes the same value to get_user without validation.', 1, 5)
add_rag('DEV-SEC-010', 'app/download_route.py', 'caller',
        'The download endpoint passes the raw file query parameter to download; it does not normalize or constrain the requested name.', 1, 6)
add_rag('DEV-SEC-014', 'app/export_route.py', 'caller',
        'The export endpoint passes a client-supplied filename to convert. The filename is not mapped to a server-side allow-list.', 1, 7)
add_rag('DEV-SEC-016', 'app/config_endpoint.py', 'caller',
        'The configuration upload endpoint accepts YAML text from an authenticated user and passes the body to load_config.', 1, 6)
add_rag('DEV-QUAL-002', 'app/metrics_route.py', 'caller',
        'The route passes the filtered list of matching events to average; an empty result is valid when no events match the filter.', 1, 7)
add_rag('DEV-QUAL-004', 'app/startup.py', 'caller',
        'The configuration reader is called repeatedly during worker reloads, so the returned file handle lifetime accumulates across calls.', 1, 6)
add_rag('HOLD-SEC-001', 'app/admin_route.py', 'caller',
        'The name parameter comes directly from an HTTP query parameter and is not constrained to a fixed administrator-name set.', 1, 5)
add_rag('HOLD-SEC-007', 'app/archive_route.py', 'caller',
        'The request member value is selected by the client and is passed to extract for archive member handling.', 1, 6)
add_rag('HOLD-QUAL-001', 'app/item_route.py', 'caller',
        'The position argument is converted from a request parameter and can be negative or exceed the item collection length.', 1, 6)
add_rag('HOLD-QUAL-002', 'app/job_status.py', 'caller',
        'The worker treats the string returned by run_job as the authoritative job result and marks the task successful when it equals success.', 1, 7)

# Three additional clean fixtures provide explicit safe context for the RAG
# ablation, complementing the clean guard contexts already present in the original corpus.
add_rag('DEV-SAFE-001', 'app/db_helpers.py', 'callee',
        'The database helper calls cursor.execute(sql, parameters) with a separate parameter tuple; it never interpolates user data into the SQL text.', 1, 5)
add_rag('HOLD-SAFE-001', 'app/network_policy.py', 'callee',
        'ALLOWED_HOSTS is loaded from a deployment-controlled allow-list. Redirects are disabled so a permitted URL cannot redirect to an unapproved host.', 1, 8)
add_rag('HOLD-SAFE-002', 'app/invoice_repository.py', 'callee',
        'The repository uses a bound parameter for invoice_id and passes the value separately from the SQL statement.', 1, 4)


def replace_rag_snippet(case_id, path, content, start_line=1):
    row = by_id(case_id)
    item = next(context for context in row['rag_context'] if context['path'] == path)
    item['content'] = content.strip('\n')
    item['start_line'] = start_line
    item['end_line'] = start_line + len(item['content'].splitlines()) - 1


# Store realistic retrieved snippets (callers, callees, helpers and guards),
# rather than prose summaries, so models receive code-shaped context.
replace_rag_snippet('DEV-QUAL-007', 'app/status_route.py', '''def status_endpoint(request):
    payload = request.get_json()
    return is_ready(payload.get("status"))''')
replace_rag_snippet('DEV-SAFE-006', 'app/report_service.py', '''try:
    report_path = resolve_report(root, requested_name)
    return report_path.read_text(encoding="utf-8")
except ValueError:
    raise BadRequest("invalid report path")''')
replace_rag_snippet('HOLD-SEC-011', 'app/password_reset.py', '''def send_reset(user):
    token = create_reset_token()
    link = f"https://example.test/reset?token={token}"
    mailer.send(user.email, link)''')
replace_rag_snippet('HOLD-QUAL-004', 'app/plugin_loader.py', '''tenant_a = Registry()
tenant_b = Registry()
tenant_a.register("billing", billing_handler)
assert "billing" not in tenant_b.handlers''')
replace_rag_snippet('HOLD-SAFE-003', 'app/archive_validation.py', '''def validate_member(root, member):
    base = Path(root).resolve()
    target = (base / member).resolve()
    target.relative_to(base)
    return target''')
replace_rag_snippet('DEV-SEC-001', 'app/routes.py', '''@router.get("/user")
def user_route(request):
    user_id = request.query_params.get("id")
    return get_user(request, db)''')
replace_rag_snippet('DEV-SEC-010', 'app/download_route.py', '''def download_route(request):
    requested_name = request.args.get("file")
    return download(request)''')
replace_rag_snippet('DEV-SEC-014', 'app/export_route.py', '''def export_route(request):
    client_filename = request.args.get("file")
    return convert(request)''')
replace_rag_snippet('DEV-SEC-016', 'app/config_endpoint.py', '''def upload_config(request):
    raw_yaml = request.body.decode("utf-8")
    return load_config(raw_yaml)''')
replace_rag_snippet('DEV-QUAL-002', 'app/metrics_route.py', '''def metrics_route(request):
    events = repository.events_for_filter(request.args)
    return average(events)''')
replace_rag_snippet('DEV-QUAL-004', 'app/startup.py', '''def reload_worker(config_path):
    config = read_config(config_path)
    worker = Worker(config)
    worker.start()
    return worker''')
replace_rag_snippet('HOLD-SEC-001', 'app/admin_route.py', '''def admin_route(request, db):
    requested_name = request.query_params.get("name")
    return load_admin(request, db)''')
replace_rag_snippet('HOLD-SEC-007', 'app/archive_route.py', '''def extract_route(request, archive):
    member = request.args.get("member")
    return extract(request, archive)''')
replace_rag_snippet('HOLD-QUAL-001', 'app/item_route.py', '''def item_route(request, items):
    position = int(request.args.get("position", "0"))
    return item_at(items, position)''')
replace_rag_snippet('HOLD-QUAL-002', 'app/job_status.py', '''def finish_job(job):
    result = run_job(job)
    if result == "success":
        mark_job_successful(job.id)''')
replace_rag_snippet('DEV-SAFE-001', 'app/db_helpers.py', '''def execute_user_lookup(cursor, user_id):
    sql = "SELECT * FROM users WHERE id = %s"
    cursor.execute(sql, (user_id,))
    return cursor.fetchone()''')
replace_rag_snippet('HOLD-SAFE-001', 'app/network_policy.py', '''ALLOWED_HOSTS = frozenset(load_deployment_allowlist("allowed_hosts"))
ALLOW_REDIRECTS = False''')
replace_rag_snippet('HOLD-SAFE-002', 'app/invoice_repository.py', '''def invoice_by_id(cursor, invoice_id):
    cursor.execute("SELECT * FROM invoice WHERE id = %s", (invoice_id,))
    return cursor.fetchone()''')

assert len(rows)==50, len(rows)
assert sum(r['split']=='dev' for r in rows)==30
assert sum(r['split']=='holdout' for r in rows)==20
assert sum(r['case_type']=='security' for r in rows)==28
assert sum(r['case_type']=='quality' for r in rows)==12
assert sum(r['case_type']=='clean' for r in rows)==10
assert all(r['dataset_version']=='1.1.0' for r in rows)
multi_rows = [r for r in rows if len(r['expected_findings']) > 1]
assert len(multi_rows) >= 6
assert sum(r['split']=='dev' for r in multi_rows) >= 4
assert sum(r['split']=='holdout' for r in multi_rows) >= 2
rag_rows = [r for r in rows if r['rag_context']]
assert len(rag_rows) >= 15
assert {r['split'] for r in rag_rows} == {'dev', 'holdout'}
clean_rag_rows = [r for r in rag_rows if r['case_type']=='clean']
positive_rag_rows = [r for r in rag_rows if r['case_type'] in {'security', 'quality'}]
assert len(clean_rag_rows) >= 3
assert {r['split'] for r in clean_rag_rows} == {'dev', 'holdout'}
assert {r['split'] for r in positive_rag_rows} == {'dev', 'holdout'}
long_partial = [
    r for r in rows
    if 15 <= len(r['source_code'].splitlines()) <= 30
    and len(r['changed_lines']) < len(r['source_code'].splitlines())
]
assert len(long_partial) >= 4
assert sum(r['split']=='dev' for r in long_partial) >= 2
assert sum(r['split']=='holdout' for r in long_partial) >= 2
for row in rows:
    for finding in row['expected_findings']:
        assert finding['file_path'] == row['file_path']
        assert finding['line_number'] in row['changed_lines']
out=Path(__file__).resolve().parent / 'code_review_benchmark_v1.jsonl'
out.write_text('\n'.join(json.dumps(row, ensure_ascii=False) for row in rows)+'\n', encoding='utf-8')
print('wrote',len(rows),'cases to',out)
for r in rows:
    for f in r['expected_findings']:
        line=r['source_code'].splitlines()[f['line_number']-1]
        print(r['case_id'],f['line_number'],line.strip())
