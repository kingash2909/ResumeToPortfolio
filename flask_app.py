#!/usr/bin/env python3
import os
import json
import base64
import time
from dataclasses import asdict
from typing import List, Dict, Any

from flask import (
    Flask, request, redirect, url_for, send_from_directory, render_template, flash
)
from werkzeug.utils import secure_filename
import requests
import io
import zipfile
from dotenv import load_dotenv

# Use existing extractor and portfolio builder
from extract_resumes import read_text, parse_resume_text, ResumeData
from build_portfolio import slugify, render_portfolio_html, write_site
from analytics import PortfolioAnalyzer, save_analytics

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'uploads')
SITES_DIR = os.path.join(BASE_DIR, 'portfolio_sites')

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(SITES_DIR, exist_ok=True)

ALLOWED_EXTS = {'.pdf', '.docx', '.txt'}

app = Flask(__name__)
app.config['SECRET_KEY'] = 'dev-secret-key-change-me'
app.config['MAX_CONTENT_LENGTH'] = 30 * 1024 * 1024  # 30MB per file


# -------------------- Helpers --------------------

def allowed_file(filename: str) -> bool:
    return os.path.splitext(filename)[1].lower() in ALLOWED_EXTS


def unique_slug(name: str) -> str:
    base = slugify(name)
    slug = base
    i = 1
    while os.path.exists(os.path.join(SITES_DIR, slug)):
        slug = f"{base}-{i}"
        i += 1
    return slug


# -------------------- GitHub Pages Publisher --------------------

# Load environment variables from .env if present
try:
    load_dotenv(os.path.join(BASE_DIR, '.env'))
    load_dotenv()
except Exception:
    pass

# GitHub Pages credentials (optional)
GH_USERNAME = os.environ.get('GH_USERNAME')
GH_TOKEN = os.environ.get('GH_TOKEN')
API_ROOT = "https://api.github.com"

# Vercel credentials (optional)
VERCEL_TOKEN = os.environ.get('VERCEL_TOKEN')
VERCEL_TEAM_ID = os.environ.get('VERCEL_TEAM_ID')

# Netlify credentials (optional)
NETLIFY_TOKEN = os.environ.get('NETLIFY_TOKEN')
NETLIFY_SITE_ID = os.environ.get('NETLIFY_SITE_ID')  # if set, reuse one site; otherwise we'll create per slug
NETLIFY_ACCOUNT_SLUG = os.environ.get('NETLIFY_ACCOUNT_SLUG')  # optional: team slug when creating sites under a team
NETLIFY_API = "https://api.netlify.com/api/v1" 




def _gh_headers():
    if not GH_TOKEN:
        raise RuntimeError('Missing GH_TOKEN environment variable')
    return {
        'Authorization': f'token {GH_TOKEN}',
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
    }


def _gh_get(path):
    return requests.get(f"{API_ROOT}{path}", headers=_gh_headers())


def _gh_post(path, json=None):
    return requests.post(f"{API_ROOT}{path}", headers=_gh_headers(), json=json)


def _gh_put(path, json=None):
    return requests.put(f"{API_ROOT}{path}", headers=_gh_headers(), json=json)


def ensure_repo(owner: str, repo: str):
    r = _gh_get(f"/repos/{owner}/{repo}")
    if r.status_code == 200:
        return r.json()
    # create new repo
    r = _gh_post('/user/repos', json={'name': repo, 'private': False, 'auto_init': True})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Failed to create repo: {r.status_code} {r.text}")
    return r.json()


def ensure_branch(owner: str, repo: str, branch: str, from_branch: str):
    # check branch
    r = _gh_get(f"/repos/{owner}/{repo}/git/ref/heads/{branch}")
    if r.status_code == 200:
        return r.json()
    # get base branch sha
    base = _gh_get(f"/repos/{owner}/{repo}/git/ref/heads/{from_branch}")
    if base.status_code != 200:
        raise RuntimeError(f"Failed to get base branch: {base.status_code} {base.text}")
    sha = base.json()['object']['sha']
    # create ref
    r = _gh_post(f"/repos/{owner}/{repo}/git/refs", json={'ref': f'refs/heads/{branch}', 'sha': sha})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Failed to create branch: {r.status_code} {r.text}")
    return r.json()


def _file_sha(owner: str, repo: str, path: str, ref: str):
    r = _gh_get(f"/repos/{owner}/{repo}/contents/{path}?ref={ref}")
    if r.status_code == 200:
        return r.json().get('sha')
    return None


def upload_directory_to_branch(owner: str, repo: str, directory: str, branch: str):
    # walk files
    for root, _dirs, files in os.walk(directory):
        for fn in files:
            local_path = os.path.join(root, fn)
            rel_path = os.path.relpath(local_path, directory).replace('\\', '/')
            with open(local_path, 'rb') as f:
                content_b64 = base64.b64encode(f.read()).decode('utf-8')
            sha = _file_sha(owner, repo, rel_path, branch)
            body = {
                'message': f'Publish {rel_path}',
                'content': content_b64,
                'branch': branch,
            }
            if sha:
                body['sha'] = sha
            r = _gh_put(f"/repos/{owner}/{repo}/contents/{rel_path}", json=body)
            if r.status_code not in (200, 201):
                raise RuntimeError(f"Failed to upload {rel_path}: {r.status_code} {r.text}")


def enable_pages(owner: str, repo: str, branch: str = 'gh-pages', path: str = '/'):
    # Attempt to create/enable pages; ignore if already enabled
    r = _gh_post(f"/repos/{owner}/{repo}/pages", json={'source': {'branch': branch, 'path': path}})
    if r.status_code in (200, 201, 202):
        return r.json()
    # If already exists, status can be 409; attempt to update source
    if r.status_code == 409:
        # try update (PUT)
        r2 = _gh_put(f"/repos/{owner}/{repo}/pages", json={'source': {'branch': branch, 'path': path}})
        if r2.status_code not in (200, 201, 202):
            # Best effort; many accounts auto-publish gh-pages without explicit API
            pass
        return None
    # else raise to surface issue
    raise RuntimeError(f"Failed to enable Pages: {r.status_code} {r.text}")


def publish_to_github_pages(slug: str) -> str:
    if not GH_USERNAME or not GH_TOKEN:
        raise RuntimeError('Publishing requires GH_USERNAME and GH_TOKEN env variables')
    site_dir = os.path.join(SITES_DIR, slug)
    if not os.path.isdir(site_dir):
        raise RuntimeError('Portfolio not found')

    repo_name = f"portfolio-{slug}"
    repo = ensure_repo(GH_USERNAME, repo_name)
    default_branch = repo.get('default_branch', 'main')
    ensure_branch(GH_USERNAME, repo_name, 'gh-pages', default_branch)
    upload_directory_to_branch(GH_USERNAME, repo_name, site_dir, 'gh-pages')
    try:
        enable_pages(GH_USERNAME, repo_name, 'gh-pages', '/')
    except Exception:
        # continue even if enabling explicitly fails
        pass
    url = f"https://{GH_USERNAME}.github.io/{repo_name}/"
    # Save into meta.json
    meta_path = os.path.join(site_dir, 'meta.json')
    try:
        meta = {}
        if os.path.exists(meta_path):
            with open(meta_path, 'r', encoding='utf-8') as mf:
                meta = json.load(mf)
        meta['published_url'] = url
        meta['host'] = 'github_pages'
        with open(meta_path, 'w', encoding='utf-8') as mf:
            json.dump(meta, mf, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return url

def publish_to_vercel(slug: str) -> str:
    if not VERCEL_TOKEN:
        raise RuntimeError('Publishing to Vercel requires VERCEL_TOKEN env variable')
    site_dir = os.path.join(SITES_DIR, slug)
    if not os.path.isdir(site_dir):
        raise RuntimeError('Portfolio not found')

    files = []
    for root, _dirs, fs in os.walk(site_dir):
        for fn in fs:
            local_path = os.path.join(root, fn)
            rel_path = os.path.relpath(local_path, site_dir).replace('\\', '/')
            with open(local_path, 'rb') as f:
                content = f.read()
            files.append({
                'file': rel_path,
                'data': base64.b64encode(content).decode('utf-8'),
                'encoding': 'base64',
            })

    payload = {
        'name': f'portfolio-{slug}',
        'files': files,
        'target': 'production',
    }
    headers = {
        'Authorization': f'Bearer {VERCEL_TOKEN}',
        'Content-Type': 'application/json',
    }
    params = {'teamId': VERCEL_TEAM_ID} if VERCEL_TEAM_ID else None
    r = requests.post('https://api.vercel.com/v13/deployments', headers=headers, params=params, json=payload)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Vercel deploy failed: {r.status_code} {r.text}")
    dep = r.json()
    dep_id = dep.get('id')
    url = dep.get('url')
    if url and not url.startswith('http'):
        url = f'https://{url}'

    # Poll until ready or timeout
    if dep_id:
        for _ in range(30):
            dr = requests.get(f'https://api.vercel.com/v13/deployments/{dep_id}', headers=headers, params=params)
            if dr.status_code == 200:
                state = dr.json().get('readyState')
                if state in ('READY', 'ERROR', 'CANCELED'):
                    break
            time.sleep(1)

    # Save to meta
    meta_path = os.path.join(site_dir, 'meta.json')
    try:
        meta = {}
        if os.path.exists(meta_path):
            with open(meta_path, 'r', encoding='utf-8') as mf:
                meta = json.load(mf)
        meta['published_url'] = url
        meta['host'] = 'vercel'
        with open(meta_path, 'w', encoding='utf-8') as mf:
            json.dump(meta, mf, ensure_ascii=False, indent=2)
    except Exception:
        pass

    return url or 'https://vercel.com/'

# -------------------- Netlify Publisher --------------------

def _netlify_headers():
    if not NETLIFY_TOKEN:
        raise RuntimeError('Missing NETLIFY_TOKEN environment variable')
    return {
        'Authorization': f'Bearer {NETLIFY_TOKEN}',
    }


def _zip_dir_bytes(directory: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for root, _dirs, files in os.walk(directory):
            for fn in files:
                local_path = os.path.join(root, fn)
                rel = os.path.relpath(local_path, directory).replace('\\', '/')
                zf.write(local_path, rel)
    buf.seek(0)
    return buf.getvalue()


def _netlify_validate_token():
    headers = _netlify_headers()
    r = requests.get('https://api.netlify.com/api/v1/user', headers=headers)
    if r.status_code != 200:
        raise RuntimeError(f"Netlify token invalid or lacks access: {r.status_code} {r.text}")


def ensure_netlify_site(desired_name: str) -> dict:
    # Try to create a site with the desired name; if taken, append a numeric suffix
    headers = {**_netlify_headers(), 'Content-Type': 'application/json'}
    for i in range(6):
        name = desired_name if i == 0 else f"{desired_name}-{i}"
        payload = {'name': name}
        if NETLIFY_ACCOUNT_SLUG:
            payload['account_slug'] = NETLIFY_ACCOUNT_SLUG
        r = requests.post('https://api.netlify.com/api/v1/sites', headers=headers, json=payload)
        if r.status_code in (200, 201):
            return r.json()
        # Name conflict yields 422
        if r.status_code == 422 and 'name' in r.text:
            continue
        raise RuntimeError(f"Failed to create Netlify site: {r.status_code} {r.text}")
    raise RuntimeError('Unable to allocate Netlify site name')


def publish_to_netlify(slug: str) -> str:
    if not NETLIFY_TOKEN:
        raise RuntimeError('Publishing to Netlify requires NETLIFY_TOKEN env variable')
    _netlify_validate_token()
    site_dir = os.path.join(SITES_DIR, slug)
    if not os.path.isdir(site_dir):
        raise RuntimeError('Portfolio not found')

    # Ensure or reuse site id
    site_id = NETLIFY_SITE_ID
    if not site_id:
        site = ensure_netlify_site(f"portfolio-{slug}")
        site_id = site.get('id')
        if not site_id:
            raise RuntimeError('Netlify site creation failed (no id)')

    zip_bytes = _zip_dir_bytes(site_dir)
    headers = {**_netlify_headers(), 'Content-Type': 'application/zip'}
    r = requests.post(f'https://api.netlify.com/api/v1/sites/{site_id}/deploys', headers=headers, data=zip_bytes)
    if r.status_code not in (200, 201):
        if r.status_code == 401:
            raise RuntimeError("Netlify 401 Unauthorized. Ensure NETLIFY_TOKEN is valid and has sites:write and deploys:write scopes, and that NETLIFY_SITE_ID (if set) is accessible. For team sites, set NETLIFY_ACCOUNT_SLUG when creating.")
        raise RuntimeError(f"Netlify deploy failed: {r.status_code} {r.text}")
    dep = r.json()
    url = dep.get('deploy_ssl_url') or dep.get('deploy_url') or dep.get('url')

    # Save to meta
    meta_path = os.path.join(site_dir, 'meta.json')
    try:
        meta = {}
        if os.path.exists(meta_path):
            with open(meta_path, 'r', encoding='utf-8') as mf:
                meta = json.load(mf)
        meta['published_url'] = url
        meta['host'] = 'netlify'
        with open(meta_path, 'w', encoding='utf-8') as mf:
            json.dump(meta, mf, ensure_ascii=False, indent=2)
    except Exception:
        pass

    return url or 'https://app.netlify.com/'

# -------------------- Routes --------------------

INDEX_TPL = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Resume -> Portfolio</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root{--bg:#0b0f1a;--card:#111827;--muted:#9ca3af;--fg:#e5e7eb;--accent:#60a5fa;--chip:#1f2937;--chip-fg:#d1d5db}
    *{box-sizing:border-box}
    html,body{margin:0;padding:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,'Helvetica Neue',Arial,'Noto Sans',sans-serif;background:var(--bg);color:var(--fg)}
    a{color:var(--accent);text-decoration:none}
    .container{max-width:900px;margin:0 auto;padding:24px}
    .card{background:var(--card);border:1px solid #111827;border-radius:14px;padding:18px}
    .title{font-size:22px;margin:0 0 10px}
    .muted{color:var(--muted)}
    input[type=file]{display:block;padding:10px;margin:10px 0;background:#0f172a;border:1px solid #1f2937;border-radius:8px;color:#cbd5e1;width:100%}
    button{padding:10px 16px;border-radius:10px;border:1px solid #1f2937;background:#1f2937;color:#e5e7eb;cursor:pointer}
    .note{font-size:13px;color:var(--muted)}
    .footer{margin-top:24px;color:var(--muted);font-size:13px}
    .flash{background:#1f2937;border:1px solid #334155;border-radius:8px;padding:10px;margin:10px 0}
  </style>
</head>
<body>
  <div class="container">
    <h1 class="title">Resume → Portfolio</h1>
    <p class="muted">Upload one or more resumes (PDF, DOCX, TXT). The app will extract structured info and generate a portfolio site for each.</p>

    {% with messages = get_flashed_messages() %}
      {% if messages %}
        {% for m in messages %}
          <div class="flash">{{ m }}</div>
        {% endfor %}
      {% endif %}
    {% endwith %}

    <div class="card">
      <form method="post" action="{{ url_for('upload') }}" enctype="multipart/form-data">
        <label>Upload resumes</label>
        <input type="file" name="files" accept=".pdf,.docx,.txt" multiple required />
        <div style="height:8px"></div>
        <label>Theme</label>
        <select name="theme" style="display:block;padding:10px;margin:10px 0;background:#0f172a;border:1px solid #1f2937;border-radius:8px;color:#cbd5e1;width:100%">
          <option value="modern">Modern (Dark)</option>
          <option value="light">Light</option>
          <option value="timeline">Timeline</option>
        </select>
        <label>Template</label>
        <select name="template" style="display:block;padding:10px;margin:10px 0;background:#0f172a;border:1px solid #1f2937;border-radius:8px;color:#cbd5e1;width:100%">
          <option value="cards">Cards (default)</option>
          <option value="sidebar">Sidebar</option>
          <option value="timeline">Timeline</option>
        </select>
        <button type="submit">Build Portfolio</button>
        <div class="note">Max 30MB per file. Supported: PDF, DOCX, TXT.</div>
      </form>
    </div>

    {% if recent %}
      <div style="height:16px"></div>
      <div class="card">
        <h3 class="title">Recently generated</h3>
        <ul>
          {% for item in recent %}
            <li><a href="{{ url_for('portfolio_index', slug=item) }}">/portfolio/{{ item }}/</a> — <a href="{{ url_for('edit_portfolio', slug=item) }}">Edit</a></li>
          {% endfor %}
        </ul>
      </div>
    {% endif %}

    <div class="footer">Powered by Flask · Uses local parsing (no external services)</div>
  </div>
</body>
</html>
"""


RESULT_TPL = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Portfolio Generated</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root{--bg:#0b0f1a;--card:#111827;--muted:#9ca3af;--fg:#e5e7eb;--accent:#60a5fa}
    *{box-sizing:border-box}
    html,body{margin:0;padding:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,'Helvetica Neue',Arial,'Noto Sans',sans-serif;background:var(--bg);color:var(--fg)}
    a{color:var(--accent);text-decoration:none}
    .container{max-width:1000px;margin:0 auto;padding:24px}
    .grid{display:grid;grid-template-columns:1fr;gap:18px}
    @media(min-width:900px){.grid{grid-template-columns:1fr 1fr}}
    .card{background:var(--card);border:1px solid #111827;border-radius:14px;padding:18px}
    .title{font-size:22px;margin:0 0 8px}
    pre{white-space:pre-wrap;background:#0f172a;border:1px solid #1f2937;border-radius:8px;padding:12px;color:#cbd5e1}
  </style>
</head>
<body>
  <div class="container">
    <h1 class="title">Generated {{ results|length }} portfolio(s)</h1>
    <p>Open the portfolio, or review the parsed JSON.</p>
    <div class="grid">
      {% for r in results %}
        <div class="card">
          <div><strong>File:</strong> {{ r.filename }}</div>
          <div><strong>Name:</strong> {{ r.data.name or '' }} | <strong>Role:</strong> {{ r.data.designation or '' }}</div>
          <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
            <a href="{{ url_for('portfolio_index', slug=r.slug) }}" target="_blank">View Portfolio →</a>
            <a href="{{ url_for('edit_portfolio', slug=r.slug) }}">Edit</a>
            <form method="post" action="{{ url_for('publish', slug=r.slug) }}" style="margin:0;display:inline">
              <button type="submit">Publish (Netlify)</button>
            </form>
          </div>
          <details>
            <summary>Show parsed JSON</summary>
            <pre>{{ r.json }}</pre>
          </details>
        </div>
      {% endfor %}
    </div>
    <div style="height:16px"></div>
    <a href="{{ url_for('index') }}">← Back</a>
  </div>
</body>
</html>
"""

# Edit form template
EDIT_TPL = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Edit Portfolio</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root{--bg:#0b0f1a;--card:#111827;--muted:#9ca3af;--fg:#e5e7eb;--accent:#60a5fa}
    *{box-sizing:border-box}
    html,body{margin:0;padding:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,'Helvetica Neue',Arial,'Noto Sans',sans-serif;background:var(--bg);color:var(--fg)}
    a{color:var(--accent);text-decoration:none}
    .container{max-width:1000px;margin:0 auto;padding:24px}
    .card{background:var(--card);border:1px solid #111827;border-radius:14px;padding:18px}
    .title{font-size:22px;margin:0 0 8px}
    input, textarea, select{width:100%;padding:10px;margin:6px 0 14px;background:#0f172a;border:1px solid #1f2937;border-radius:8px;color:#cbd5e1}
    textarea{min-height:90px}
    button{padding:10px 16px;border-radius:10px;border:1px solid #1f2937;background:#1f2937;color:#e5e7eb;cursor:pointer}
    .row{display:grid;grid-template-columns:1fr 1fr;gap:16px}
    @media(max-width:900px){.row{grid-template-columns:1fr}}
    .note{font-size:13px;color:var(--muted)}
  </style>
</head>
<body>
  <div class="container">
    <h1 class="title">Edit Portfolio: {{ slug }}</h1>
    <div class="card">
      <form method="post" action="{{ url_for('save_edit_portfolio', slug=slug) }}">
        <div class="row">
          <div>
            <label>Name</label>
            <input type="text" name="name" value="{{ p.name or '' }}" />
          </div>
          <div>
            <label>Designation</label>
            <input type="text" name="designation" value="{{ p.designation or '' }}" />
          </div>
        </div>
        <div class="row">
          <div>
            <label>Total Experience (years)</label>
            <input type="number" step="0.1" name="total_experience_years" value="{{ p.total_experience_years or '' }}" />
          </div>
          <div>
            <label>Location</label>
            <input type="text" name="location" value="{{ p.location or '' }}" />
          </div>
        </div>
        <label>Summary</label>
        <textarea name="summary">{{ p.summary or '' }}</textarea>

        <div class="row">
          <div>
            <label>Emails (one per line)</label>
            <textarea name="emails">{{ (p.emails or []) | join('\n') }}</textarea>
          </div>
          <div>
            <label>Phones (one per line)</label>
            <textarea name="phones">{{ (p.phones or []) | join('\n') }}</textarea>
          </div>
        </div>

        <div class="row">
          <div>
            <label>LinkedIn</label>
            <input type="text" name="linkedin" value="{{ p.linkedin or '' }}" />
          </div>
          <div>
            <label>GitHub</label>
            <input type="text" name="github" value="{{ p.github or '' }}" />
          </div>
        </div>

        <label>Websites (one per line)</label>
        <textarea name="websites">{{ (p.websites or []) | join('\n') }}</textarea>

        <label>Skills (one per line)</label>
        <textarea name="skills">{{ (p.skills or []) | join('\n') }}</textarea>

        <label>Projects (one per line)</label>
        <textarea name="projects">{{ (p.projects or []) | join('\n') }}</textarea>

        <label>Experience entries (one per line)</label>
        <textarea name="experience">{{ (p.experience or []) | join('\n') }}</textarea>

        <label>Education (one per line)</label>
        <textarea name="education">{{ (p.education or []) | join('\n') }}</textarea>

        <label>Certifications (one per line)</label>
        <textarea name="certifications">{{ (p.certifications or []) | join('\n') }}</textarea>

        <label>Languages (one per line)</label>
        <textarea name="languages">{{ (p.languages or []) | join('\n') }}</textarea>

        <div class="row">
          <div>
            <label>Theme</label>
            <select name="theme">
              <option value="modern" {{ 'selected' if theme=='modern' else '' }}>Modern (Dark)</option>
              <option value="light" {{ 'selected' if theme=='light' else '' }}>Light</option>
              <option value="timeline" {{ 'selected' if theme=='timeline' else '' }}>Timeline</option>
            </select>
          </div>
          <div>
            <label>Template</label>
            <select name="template">
              <option value="cards" {{ 'selected' if template=='cards' else '' }}>Cards</option>
              <option value="sidebar" {{ 'selected' if template=='sidebar' else '' }}>Sidebar</option>
              <option value="timeline" {{ 'selected' if template=='timeline' else '' }}>Timeline</option>
            </select>
          </div>
        </div>

        <input type="hidden" name="source_path" value="{{ p.source_path or '' }}" />
        <button type="submit">Save and Regenerate</button>
        <span class="note">Tip: Use one item per line for list fields.</span>
      </form>
    </div>
    <div style="height:12px"></div>
    <a href="{{ url_for('portfolio_index', slug=slug) }}">View portfolio</a> ·
    <a href="{{ url_for('index') }}">Back to Home</a>
  </div>
</body>
</html>
"""


@app.get('/')
def index():
    # list last few generated slugs
    try:
        recent = [d for d in os.listdir(SITES_DIR) if os.path.isdir(os.path.join(SITES_DIR, d))]
        recent.sort(key=lambda s: os.path.getmtime(os.path.join(SITES_DIR, s)), reverse=True)
        recent = recent[:10]
    except Exception:
        recent = []
    return render_template('index.html', recent=recent)


@app.post('/upload')
def upload():
    files = request.files.getlist('files')
    if not files:
        flash('No files uploaded', 'error')
        return redirect(url_for('index'))

    results: List[Dict[str, Any]] = []

    theme = request.form.get('theme', 'modern')
    template = request.form.get('template', 'cards')

    for f in files:
        if f and f.filename and allowed_file(f.filename):
            fname = secure_filename(f.filename)
            save_path = os.path.join(UPLOAD_DIR, fname)
            f.save(save_path)

            try:
                text = read_text(save_path)
                data = parse_resume_text(text, source_path=fname)

                # Determine unique slug and write site
                base_name = data.name or os.path.splitext(fname)[0]
                slug = unique_slug(base_name)
                site_dir = os.path.join(SITES_DIR, slug)
                html_out = render_portfolio_html(data, theme=theme, template=template)
                write_site(site_dir, html_out)

                # Persist parsed JSON and metadata (theme/template)
                with open(os.path.join(site_dir, 'parsed.json'), 'w', encoding='utf-8') as jf:
                    json.dump(asdict(data), jf, ensure_ascii=False, indent=2)
                with open(os.path.join(site_dir, 'meta.json'), 'w', encoding='utf-8') as mf:
                    json.dump({'theme': theme, 'template': template, 'source_file': fname}, mf, ensure_ascii=False, indent=2)

                # Generate analytics
                try:
                    analytics_path = os.path.join(site_dir, 'analytics.json')
                    save_analytics(data, analytics_path)
                except Exception as e:
                    print(f"Analytics generation failed for {slug}: {e}")

                results.append({
                    'filename': fname,
                    'slug': slug,
                    'data': data,
                    'json': json.dumps(asdict(data), ensure_ascii=False, indent=2)
                })
            except Exception as e:
                flash(f"Failed to process {fname}: {e}", 'error')
        else:
            flash(f"Unsupported file type: {f.filename}", 'error')

    if not results:
        return redirect(url_for('index'))

    return render_template('results.html', results=results)


@app.get('/edit/<slug>')
def edit_portfolio(slug: str):
    site_dir = os.path.join(SITES_DIR, slug)
    parsed_path = os.path.join(site_dir, 'parsed.json')
    meta_path = os.path.join(site_dir, 'meta.json')
    if not os.path.exists(parsed_path):
        flash('No parsed data found for this portfolio', 'error')
        return redirect(url_for('index'))
    with open(parsed_path, 'r', encoding='utf-8') as f:
        p = json.load(f)
    meta = {}
    if os.path.exists(meta_path):
        try:
            with open(meta_path, 'r', encoding='utf-8') as mf:
                meta = json.load(mf)
        except Exception:
            meta = {}
    theme = meta.get('theme', 'modern')
    template = meta.get('template', 'cards')
    return render_template('edit.html', slug=slug, p=p, meta=meta, theme=theme, template=template)

@app.post('/edit/<slug>')
def save_edit_portfolio(slug: str):
    def parse_lines(name: str):
        return [ln.strip() for ln in (request.form.get(name, '')).splitlines() if ln.strip()]
    p = {
        'source_path': request.form.get('source_path', ''),
        'name': request.form.get('name') or None,
        'designation': request.form.get('designation') or None,
        'total_experience_years': None,
        'summary': request.form.get('summary') or None,
        'experience': parse_lines('experience'),
        'projects': parse_lines('projects'),
        'skills': parse_lines('skills'),
        'education': parse_lines('education'),
        'certifications': parse_lines('certifications'),
        'languages': parse_lines('languages'),
        'emails': parse_lines('emails'),
        'phones': parse_lines('phones'),
        'linkedin': request.form.get('linkedin') or None,
        'github': request.form.get('github') or None,
        'websites': parse_lines('websites'),
        'location': request.form.get('location') or None,
    }
    years = request.form.get('total_experience_years')
    if years:
        try:
            p['total_experience_years'] = float(years)
        except Exception:
            p['total_experience_years'] = None

    site_dir = os.path.join(SITES_DIR, slug)
    os.makedirs(site_dir, exist_ok=True)
    with open(os.path.join(site_dir, 'parsed.json'), 'w', encoding='utf-8') as jf:
        json.dump(p, jf, ensure_ascii=False, indent=2)

    meta_path = os.path.join(site_dir, 'meta.json')
    meta = {}
    if os.path.exists(meta_path):
        try:
            with open(meta_path, 'r', encoding='utf-8') as mf:
                meta = json.load(mf)
        except Exception:
            meta = {}
    theme = request.form.get('theme') or meta.get('theme', 'modern')
    template = request.form.get('template') or meta.get('template', 'cards')
    meta['theme'] = theme
    meta['template'] = template
    with open(meta_path, 'w', encoding='utf-8') as mf:
        json.dump(meta, mf, ensure_ascii=False, indent=2)

    data = ResumeData(
        source_path=p.get('source_path') or '',
        name=p.get('name'),
        designation=p.get('designation'),
        total_experience_years=p.get('total_experience_years'),
        summary=p.get('summary'),
        experience=p.get('experience') or [],
        projects=p.get('projects') or [],
        skills=p.get('skills') or [],
        education=p.get('education') or [],
        certifications=p.get('certifications') or [],
        languages=p.get('languages') or [],
        emails=p.get('emails') or [],
        phones=p.get('phones') or [],
        linkedin=p.get('linkedin'),
        github=p.get('github'),
        websites=p.get('websites') or [],
        location=p.get('location'),
    )
    html_out = render_portfolio_html(data, theme=theme, template=template)
    write_site(site_dir, html_out)
    
    # Regenerate analytics
    try:
        analytics_path = os.path.join(site_dir, 'analytics.json')
        save_analytics(data, analytics_path)
    except Exception as e:
        print(f"Analytics regeneration failed for {slug}: {e}")
    
    flash('Portfolio updated successfully!', 'success')
    return redirect(url_for('portfolio_index', slug=slug))

# Analytics route
@app.get('/analytics/<slug>')
def analytics(slug: str):
    site_dir = os.path.join(SITES_DIR, slug)
    analytics_path = os.path.join(site_dir, 'analytics.json')
    
    analytics_data = None
    if os.path.exists(analytics_path):
        try:
            with open(analytics_path, 'r', encoding='utf-8') as f:
                analytics_data = json.load(f)
        except Exception as e:
            print(f"Failed to load analytics for {slug}: {e}")
    
    # If no analytics data, try to generate it
    if not analytics_data:
        parsed_path = os.path.join(site_dir, 'parsed.json')
        if os.path.exists(parsed_path):
            try:
                with open(parsed_path, 'r', encoding='utf-8') as f:
                    parsed_data = json.load(f)
                
                # Convert dict back to ResumeData object
                data = ResumeData(**parsed_data)
                save_analytics(data, analytics_path)
                
                with open(analytics_path, 'r', encoding='utf-8') as f:
                    analytics_data = json.load(f)
            except Exception as e:
                print(f"Failed to generate analytics for {slug}: {e}")
    
    return render_template('analytics.html', slug=slug, analytics=analytics_data)

# Publish generated portfolio to GitHub Pages
@app.post('/publish/<slug>')
def publish(slug: str):
    try:
        url = publish_to_netlify(slug)
        flash(f"Published to: {url}")
    except Exception as e:
        flash(f"Publish failed (netlify): {e}")
    return redirect(url_for('index'))

# Serve generated portfolio
@app.get('/portfolio/<slug>/')
def portfolio_index(slug: str):
    site_dir = os.path.join(SITES_DIR, slug)
    return send_from_directory(site_dir, 'index.html')


@app.get('/portfolio/<slug>/<path:filename>')
def portfolio_static(slug: str, filename: str):
    site_dir = os.path.join(SITES_DIR, slug)
    return send_from_directory(site_dir, filename)


if __name__ == '__main__':
    # Run with: python flask_app.py
    # Or: flask --app flask_app run --reload
    app.run(host='127.0.0.1', port=5000, debug=True)
