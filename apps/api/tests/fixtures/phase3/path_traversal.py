"""Intentionally vulnerable test fixture. Never use this pattern in production."""


def download_file(request, send_file, os):
    filename = request.args.get("file")
    target = os.path.join("/srv/app/uploads", filename)
    return send_file(target)
