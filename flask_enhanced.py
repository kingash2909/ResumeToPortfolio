#!/usr/bin/env python3
import os
import json
import re
from dataclasses import asdict
from typing import List, Dict, Any

from flask import (
    Flask, request, redirect, url_for, send_from_directory, render_template_string, flash, jsonify
)
from werkzeug.utils import secure_filename
import requests
import io
import zipfile
from dotenv import load_dotenv

# Use existing extractor and portfolio builder
from extract_resumes import read_text, parse_resume_text, ResumeData
from build_portfolio import slugify, render_portfolio_html, write_site

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'uploads')
SITES_DIR = os.path.join(BASE_DIR, 'portfolio_sites')

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(SITES_DIR, exist_ok=True)

ALLOWED_EXTS = {'.pdf', '.docx', '.txt'}

app = Flask(__name__)
app.config['SECRET_KEY'] = 'dev-secret-key-change-me'
app.config['MAX_CONTENT_LENGTH'] = 30 * 1024 * 1024  # 30MB per file

# Load environment variables from .env if present
try:
    load_dotenv(os.path.join(BASE_DIR, '.env'))
    load_dotenv()
except Exception:
    pass

# Netlify credentials
NETLIFY_TOKEN = os.environ.get('NETLIFY_TOKEN')
NETLIFY_SITE_ID = os.environ.get('NETLIFY_SITE_ID')
NETLIFY_ACCOUNT_SLUG = os.environ.get('NETLIFY_ACCOUNT_SLUG')

# -------------------- Helper Functions --------------------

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

# -------------------- Feature Functions --------------------

def calculate_completeness_score(data):
    """Calculate portfolio completeness score (0-100) with suggestions"""
    score = 0
    suggestions = []
    
    # Basic info (30 points)
    if data.name:
        score += 10
    else:
        suggestions.append("Add your full name")
    
    if data.designation:
        score += 10
    else:
        suggestions.append("Add your job title/designation")
    
    if data.summary and len(data.summary) > 50:
        score += 10
    else:
        suggestions.append("Add a professional summary (50+ characters)")
    
    # Contact info (20 points)
    if data.emails:
        score += 10
    else:
        suggestions.append("Add your email address")
    
    if data.phones or data.linkedin or data.github:
        score += 10
    else:
        suggestions.append("Add contact info (phone, LinkedIn, or GitHub)")
    
    # Experience & Skills (30 points)
    if data.experience and len(data.experience) >= 2:
        score += 15
    elif data.experience:
        score += 8
        suggestions.append("Add more work experience entries (at least 2)")
    else:
        suggestions.append("Add your work experience")
    
    if data.skills and len(data.skills) >= 5:
        score += 15
    elif data.skills:
        score += 8
        suggestions.append("Add more skills (at least 5)")
    else:
        suggestions.append("Add your technical skills")
    
    # Projects & Education (20 points)
    if data.projects and len(data.projects) >= 2:
        score += 10
    elif data.projects:
        score += 5
        suggestions.append("Add more projects (at least 2)")
    else:
        suggestions.append("Add your projects")
    
    if data.education:
        score += 10
    else:
        suggestions.append("Add your education background")
    
    return score, suggestions

def analyze_ats_readiness(data):
    """Analyze ATS (Applicant Tracking System) readiness"""
    score = 0
    issues = []
    recommendations = []
    
    # Contact information
    if data.emails:
        score += 15
    else:
        issues.append("Missing email address")
    
    if data.phones:
        score += 10
    else:
        recommendations.append("Add phone number for better ATS parsing")
    
    # Keywords and content
    total_content = ' '.join([
        data.summary or '',
        ' '.join(data.experience or []),
        ' '.join(data.skills or []),
        ' '.join(data.projects or [])
    ])
    
    word_count = len(total_content.split())
    if word_count >= 200:
        score += 20
    elif word_count >= 100:
        score += 10
        recommendations.append("Add more detailed descriptions (aim for 200+ words total)")
    else:
        issues.append("Content too brief for effective ATS parsing")
    
    # Skills section
    if data.skills and len(data.skills) >= 8:
        score += 15
    elif data.skills:
        score += 8
        recommendations.append("Add more skills (ATS systems look for 8+ skills)")
    else:
        issues.append("Missing skills section")
    
    # Experience section
    if data.experience and len(data.experience) >= 3:
        score += 15
    elif data.experience:
        score += 8
        recommendations.append("Add more experience details")
    else:
        issues.append("Missing work experience")
    
    # Education
    if data.education:
        score += 10
    else:
        recommendations.append("Add education information")
    
    # Professional links
    if data.linkedin:
        score += 10
    else:
        recommendations.append("Add LinkedIn profile")
    
    # Quantifiable achievements
    numbers_found = len(re.findall(r'\d+%|\d+\+|\$\d+|\d+x', total_content))
    if numbers_found >= 3:
        score += 5
    else:
        recommendations.append("Add more quantifiable achievements (numbers, percentages, metrics)")
    
    return {
        'score': min(score, 100),
        'issues': issues,
        'recommendations': recommendations,
        'word_count': word_count,
        'skills_count': len(data.skills or []),
        'quantifiable_achievements': numbers_found
    }

def detect_industry(data):
    """Detect likely industry based on skills and experience"""
    all_text = ' '.join([
        data.designation or '',
        data.summary or '',
        ' '.join(data.skills or []),
        ' '.join(data.experience or []),
        ' '.join(data.projects or [])
    ]).lower()
    
    industry_keywords = {
        'Software Development': ['python', 'javascript', 'react', 'node', 'api', 'frontend', 'backend', 'fullstack', 'software engineer', 'developer'],
        'Data Science': ['python', 'machine learning', 'data science', 'pandas', 'numpy', 'tensorflow', 'pytorch', 'sql', 'analytics', 'data analyst'],
        'DevOps/Cloud': ['aws', 'azure', 'docker', 'kubernetes', 'jenkins', 'terraform', 'devops', 'cloud', 'infrastructure'],
        'Design': ['figma', 'photoshop', 'illustrator', 'ui/ux', 'design', 'creative', 'visual', 'branding'],
        'Marketing': ['marketing', 'seo', 'social media', 'content', 'campaigns', 'analytics', 'digital marketing'],
        'Finance': ['finance', 'accounting', 'excel', 'financial', 'investment', 'banking', 'analyst'],
        'Project Management': ['project manager', 'agile', 'scrum', 'jira', 'project management', 'coordination']
    }
    
    industry_scores = {}
    for industry, keywords in industry_keywords.items():
        score = sum(1 for keyword in keywords if keyword in all_text)
        if score > 0:
            industry_scores[industry] = score
    
    if industry_scores:
        return max(industry_scores, key=industry_scores.get)
    return 'General'

def generate_content_suggestions(data):
    """Generate personalized content improvement suggestions"""
    suggestions = []
    
    # Summary suggestions
    if not data.summary:
        suggestions.append("💡 Add a professional summary highlighting your key strengths and career goals")
    elif len(data.summary) < 100:
        suggestions.append("📝 Expand your summary to 100-150 words for better impact")
    
    # Skills suggestions
    if data.skills:
        skill_count = len(data.skills)
        if skill_count < 8:
            suggestions.append(f"🔧 Add more skills (you have {skill_count}, aim for 8-12)")
    
    # Experience suggestions
    if data.experience:
        exp_with_numbers = [exp for exp in data.experience if re.search(r'\d+', exp)]
        if len(exp_with_numbers) < len(data.experience) // 2:
            suggestions.append("📊 Add quantifiable results to more of your experience bullets (numbers, percentages, metrics)")
    
    # Project suggestions
    if not data.projects:
        suggestions.append("🚀 Add 2-3 key projects to showcase your practical skills")
    elif len(data.projects) < 2:
        suggestions.append("🚀 Add more projects to demonstrate your range of abilities")
    
    # Contact suggestions
    contact_methods = sum([
        bool(data.emails),
        bool(data.phones),
        bool(data.linkedin),
        bool(data.github),
        bool(data.websites)
    ])
    
    if contact_methods < 3:
        suggestions.append("📞 Add more contact methods (LinkedIn, GitHub, phone) for better networking")
    
    # Professional presence
    if not data.linkedin:
        suggestions.append("💼 Add your LinkedIn profile to boost professional credibility")
    
    if not data.github and any(skill.lower() in ['python', 'javascript', 'java', 'react', 'node'] for skill in (data.skills or [])):
        suggestions.append("💻 Add your GitHub profile to showcase your code")
    
    return suggestions[:8]  # Limit to top 8 suggestions

# -------------------- Netlify Publisher --------------------

def _netlify_headers():
    if not NETLIFY_TOKEN:
        raise RuntimeError('Missing NETLIFY_TOKEN environment variable')
    return {'Authorization': f'Bearer {NETLIFY_TOKEN}'}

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

def ensure_netlify_site(desired_name: str) -> dict:
    headers = {**_netlify_headers(), 'Content-Type': 'application/json'}
    for i in range(6):
        name = desired_name if i == 0 else f"{desired_name}-{i}"
        payload = {'name': name}
        if NETLIFY_ACCOUNT_SLUG:
            payload['account_slug'] = NETLIFY_ACCOUNT_SLUG
        r = requests.post('https://api.netlify.com/api/v1/sites', headers=headers, json=payload)
        if r.status_code in (200, 201):
            return r.json()
        if r.status_code == 422 and 'name' in r.text:
            continue
        raise RuntimeError(f"Failed to create Netlify site: {r.status_code} {r.text}")
    raise RuntimeError('Unable to allocate Netlify site name')

def publish_to_netlify(slug: str) -> str:
    if not NETLIFY_TOKEN:
        raise RuntimeError('Publishing to Netlify requires NETLIFY_TOKEN env variable')
    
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

# -------------------- Templates --------------------

INDEX_TPL = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Resume → Portfolio Builder</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root{--bg:#0b0f1a;--card:#111827;--muted:#9ca3af;--fg:#e5e7eb;--accent:#60a5fa;--success:#10b981;--warning:#f59e0b}
    *{box-sizing:border-box}
    html,body{margin:0;padding:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,'Helvetica Neue',Arial,'Noto Sans',sans-serif;background:var(--bg);color:var(--fg)}
    a{color:var(--accent);text-decoration:none}
    .container{max-width:900px;margin:0 auto;padding:24px}
    .card{background:var(--card);border:1px solid #111827;border-radius:14px;padding:18px;margin-bottom:16px}
    .title{font-size:22px;margin:0 0 10px}
    .muted{color:var(--muted)}
    input[type=file]{display:block;padding:10px;margin:10px 0;background:#0f172a;border:1px solid #1f2937;border-radius:8px;color:#cbd5e1;width:100%}
    button{padding:10px 16px;border-radius:10px;border:1px solid #1f2937;background:#1f2937;color:#e5e7eb;cursor:pointer}
    .note{font-size:13px;color:var(--muted)}
    .footer{margin-top:24px;color:var(--muted);font-size:13px}
    .flash{background:#1f2937;border:1px solid #334155;border-radius:8px;padding:10px;margin:10px 0}
    .feature-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px;margin:20px 0}
    .feature-card{background:#0f172a;border:1px solid #1f2937;border-radius:10px;padding:16px}
    .feature-icon{font-size:24px;margin-bottom:8px}
    .feature-title{font-weight:600;margin-bottom:4px}
    .feature-desc{font-size:14px;color:var(--muted)}
  </style>
</head>
<body>
  <div class="container">
    <h1 class="title">🚀 Resume → Portfolio Builder</h1>
    <p class="muted">Transform your resume into a stunning portfolio website with AI-powered insights and one-click publishing.</p>

    {% with messages = get_flashed_messages() %}
      {% if messages %}
        {% for m in messages %}
          <div class="flash">{{ m }}</div>
        {% endfor %}
      {% endif %}
    {% endwith %}

    <div class="card">
      <form method="post" action="{{ url_for('upload') }}" enctype="multipart/form-data">
        <label>📄 Upload Resume(s)</label>
        <input type="file" name="files" accept=".pdf,.docx,.txt" multiple required />
        <div style="height:8px"></div>
        <label>🎨 Theme</label>
        <select name="theme" style="display:block;padding:10px;margin:10px 0;background:#0f172a;border:1px solid #1f2937;border-radius:8px;color:#cbd5e1;width:100%">
          <option value="modern">Modern (Dark)</option>
          <option value="light">Light</option>
          <option value="timeline">Timeline</option>
        </select>
        <label>📐 Template</label>
        <select name="template" style="display:block;padding:10px;margin:10px 0;background:#0f172a;border:1px solid #1f2937;border-radius:8px;color:#cbd5e1;width:100%">
          <option value="cards">Cards (default)</option>
          <option value="sidebar">Sidebar</option>
          <option value="timeline">Timeline</option>
        </select>
        <button type="submit">✨ Build Portfolio</button>
        <div class="note">Max 30MB per file. Supported: PDF, DOCX, TXT.</div>
      </form>
    </div>

    <div class="card">
      <h3 class="title">✨ New Features</h3>
      <div class="feature-grid">
        <div class="feature-card">
          <div class="feature-icon">📊</div>
          <div class="feature-title">Portfolio Score</div>
          <div class="feature-desc">Get completeness score with actionable suggestions</div>
        </div>
        <div class="feature-card">
          <div class="feature-icon">🤖</div>
          <div class="feature-title">ATS Analysis</div>
          <div class="feature-desc">Optimize for Applicant Tracking Systems</div>
        </div>
        <div class="feature-card">
          <div class="feature-icon">🎯</div>
          <div class="feature-title">Industry Detection</div>
          <div class="feature-desc">Auto-detect your industry and optimize accordingly</div>
        </div>
        <div class="feature-card">
          <div class="feature-icon">💡</div>
          <div class="feature-title">Smart Suggestions</div>
          <div class="feature-desc">AI-powered content improvement recommendations</div>
        </div>
      </div>
    </div>

    {% if recent %}
      <div class="card">
        <h3 class="title">📁 Recently Generated</h3>
        <ul>
          {% for item in recent %}
            <li><a href="{{ url_for('portfolio_index', slug=item) }}">/portfolio/{{ item }}/</a> — <a href="{{ url_for('edit_portfolio', slug=item) }}">Edit</a> — <a href="{{ url_for('analytics', slug=item) }}">Analytics</a></li>
          {% endfor %}
        </ul>
      </div>
    {% endif %}

    <div class="footer">Powered by Flask · Enhanced with AI insights · Free & Open Source</div>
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
    :root{--bg:#0b0f1a;--card:#111827;--muted:#9ca3af;--fg:#e5e7eb;--accent:#60a5fa;--success:#10b981;--warning:#f59e0b}
    *{box-sizing:border-box}
    html,body{margin:0;padding:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,'Helvetica Neue',Arial,'Noto Sans',sans-serif;background:var(--bg);color:var(--fg)}
    a{color:var(--accent);text-decoration:none}
    .container{max-width:1200px;margin:0 auto;padding:24px}
    .grid{display:grid;grid-template-columns:1fr;gap:18px}
    @media(min-width:900px){.grid{grid-template-columns:1fr 1fr}}
    .card{background:var(--card);border:1px solid #111827;border-radius:14px;padding:18px}
    .title{font-size:22px;margin:0 0 8px}
    pre{white-space:pre-wrap;background:#0f172a;border:1px solid #1f2937;border-radius:8px;padding:12px;color:#cbd5e1;font-size:12px}
    .score-badge{display:inline-block;padding:4px 8px;border-radius:6px;font-size:12px;font-weight:600}
    .score-high{background:var(--success);color:white}
    .score-medium{background:var(--warning);color:white}
    .score-low{background:#ef4444;color:white}
    .suggestions{background:#0f172a;border:1px solid #1f2937;border-radius:8px;padding:12px;margin:8px 0}
    .suggestions ul{margin:0;padding-left:16px}
    .suggestions li{margin:4px 0;font-size:14px}
    .industry-tag{background:#1f2937;color:#cbd5e1;padding:2px 6px;border-radius:4px;font-size:12px}
  </style>
</head>
<body>
  <div class="container">
    <h1 class="title">✅ Generated {{ results|length }} portfolio(s)</h1>
    <p>Review your portfolio analytics, make edits, or publish to the web.</p>
    <div class="grid">
      {% for r in results %}
        <div class="card">
          <div><strong>📄 File:</strong> {{ r.filename }}</div>
          <div><strong>👤 Name:</strong> {{ r.data.name or 'Unknown' }} | <strong>💼 Role:</strong> {{ r.data.designation or 'Not specified' }}</div>
          <div><strong>🏭 Industry:</strong> <span class="industry-tag">{{ r.industry }}</span></div>
          <div><strong>📊 Completeness:</strong> 
            <span class="score-badge {% if r.completeness_score >= 80 %}score-high{% elif r.completeness_score >= 60 %}score-medium{% else %}score-low{% endif %}">
              {{ r.completeness_score }}%
            </span>
          </div>
          <div><strong>🤖 ATS Score:</strong> 
            <span class="score-badge {% if r.ats_score >= 80 %}score-high{% elif r.ats_score >= 60 %}score-medium{% else %}score-low{% endif %}">
              {{ r.ats_score }}%
            </span>
          </div>
          
          {% if r.suggestions %}
          <div class="suggestions">
            <strong>💡 Suggestions:</strong>
            <ul>
              {% for suggestion in r.suggestions[:5] %}
                <li>{{ suggestion }}</li>
              {% endfor %}
            </ul>
          </div>
          {% endif %}
          
          <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:12px">
            <a href="{{ url_for('portfolio_index', slug=r.slug) }}" target="_blank">👀 View Portfolio</a>
            <a href="{{ url_for('edit_portfolio', slug=r.slug) }}">✏️ Edit</a>
            <a href="{{ url_for('analytics', slug=r.slug) }}">📊 Analytics</a>
            <form method="post" action="{{ url_for('publish', slug=r.slug) }}" style="margin:0;display:inline">
              <button type="submit">🚀 Publish (Netlify)</button>
            </form>
          </div>
          <details style="margin-top:12px">
            <summary>Show parsed JSON</summary>
            <pre>{{ r.json }}</pre>
          </details>
        </div>
      {% endfor %}
    </div>
    <div style="height:16px"></div>
    <a href="{{ url_for('index') }}">← Back to Home</a>
  </div>
</body>
</html>
"""

ANALYTICS_TPL = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Portfolio Analytics - {{ slug }}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root{--bg:#0b0f1a;--card:#111827;--muted:#9ca3af;--fg:#e5e7eb;--accent:#60a5fa;--success:#10b981;--warning:#f59e0b}
    *{box-sizing:border-box}
    html,body{margin:0;padding:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,'Helvetica Neue',Arial,'Noto Sans',sans-serif;background:var(--bg);color:var(--fg)}
    a{color:var(--accent);text-decoration:none}
    .container{max-width:1000px;margin:0 auto;padding:24px}
    .card{background:var(--card);border:1px solid #111827;border-radius:14px;padding:18px;margin-bottom:16px}
    .title{font-size:22px;margin:0 0 8px}
    .score-circle{width:80px;height:80px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:18px;font-weight:600;margin:0 auto}
    .score-high{background:var(--success);color:white}
    .score-medium{background:var(--warning);color:white}
    .score-low{background:#ef4444;color:white}
    .metrics-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px;margin:16px 0}
    .metric{text-align:center;padding:16px;background:#0f172a;border-radius:8px}
    .metric-value{font-size:24px;font-weight:600;color:var(--accent)}
    .metric-label{font-size:14px;color:var(--muted);margin-top:4px}
    .suggestions{background:#0f172a;border:1px solid #1f2937;border-radius:8px;padding:16px}
    .suggestions ul{margin:8px 0;padding-left:20px}
    .suggestions li{margin:8px 0;font-size:14px}
    .industry-tag{background:#1f2937;color:#cbd5e1;padding:4px 8px;border-radius:6px;font-size:14px}
  </style>
</head>
<body>
  <div class="container">
    <h1 class="title">📊 Portfolio Analytics: {{ slug }}</h1>
    
    <div class="card">
      <h3>🎯 Overall Scores</h3>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:32px;text-align:center">
        <div>
          <h4>Portfolio Completeness</h4>
          <div class="score-circle {% if completeness_score >= 80 %}score-high{% elif completeness_score >= 60 %}score-medium{% else %}score-low{% endif %}">
            {{ completeness_score }}%
          </div>
        </div>
        <div>
          <h4>ATS Readiness</h4>
          <div class="score-circle {% if ats_analysis.score >= 80 %}score-high{% elif ats_analysis.score >= 60 %}score-medium{% else %}score-low{% endif %}">
            {{ ats_analysis.score }}%
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <h3>📈 Key Metrics</h3>
      <div class="metrics-grid">
        <div class="metric">
          <div class="metric-value">{{ ats_analysis.word_count }}</div>
          <div class="metric-label">Total Words</div>
        </div>
        <div class="metric">
          <div class="metric-value">{{ ats_analysis.skills_count }}</div>
          <div class="metric-label">Skills Listed</div>
        </div>
        <div class="metric">
          <div class="metric-value">{{ ats_analysis.quantifiable_achievements }}</div>
          <div class="metric-label">Quantified Results</div>
        </div>
        <div class="metric">
          <div class="metric-value">{{ industry }}</div>
          <div class="metric-label">Detected Industry</div>
        </div>
      </div>
    </div>

    {% if completeness_suggestions %}
    <div class="card">
      <h3>💡 Completeness Suggestions</h3>
      <div class="suggestions">
        <ul>
          {% for suggestion in completeness_suggestions %}
            <li>{{ suggestion }}</li>
          {% endfor %}
        </ul>
      </div>
    </div>
    {% endif %}

    {% if content_suggestions %}
    <div class="card">
      <h3>✨ Content Improvement Ideas</h3>
      <div class="suggestions">
        <ul>
          {% for suggestion in content_suggestions %}
            <li>{{ suggestion }}</li>
          {% endfor %}
        </ul>
      </div>
    </div>
    {% endif %}

    {% if ats_analysis.issues %}
    <div class="card">
      <h3>⚠️ ATS Issues to Fix</h3>
      <div class="suggestions">
        <ul>
          {% for issue in ats_analysis.issues %}
            <li style="color:#ef4444">{{ issue }}</li>
          {% endfor %}
        </ul>
      </div>
    </div>
    {% endif %}

    {% if ats_analysis.recommendations %}
    <div class="card">
      <h3>🤖 ATS Recommendations</h3>
      <div class="suggestions">
        <ul>
          {% for rec in ats_analysis.recommendations %}
            <li>{{ rec }}</li>
          {% endfor %}
        </ul>
      </div>
    </div>
    {% endif %}

    <div style="margin-top:24px">
      <a href="{{ url_for('edit_portfolio', slug=slug) }}">✏️ Edit Portfolio</a> ·
      <a href="{{ url_for('portfolio_index', slug=slug) }}">👀 View Portfolio</a> ·
      <a href="{{ url_for('index') }}">🏠 Back to Home</a>
    </div>
  </div>
</body>
</html>
"""

# -------------------- Routes --------------------

@app.get('/')
def index():
    try:
        recent = [d for d in os.listdir(SITES_DIR) if os.path.isdir(os.path.join(SITES_DIR, d))]
        recent.sort(key=lambda s: os.path.getmtime(os.path.join(SITES_DIR, s)), reverse=True)
        recent = recent[:10]
    except Exception:
        recent = []
    return render_template_string(INDEX_TPL, recent=recent)

@app.post('/upload')
def upload():
    files = request.files.getlist('files')
    if not files:
        flash('No files uploaded')
        return redirect(url_for('index'))

    results = []
    theme = request.form.get('theme', 'modern')
    template = request.form.get('template', 'cards')

    for f in files:
        if f and allowed_file(f.filename):
            fname = secure_filename(f.filename)
            save_path = os.path.join(UPLOAD_DIR, fname)
            f.save(save_path)

            try:
                text = read_text(save_path)
                data = parse_resume_text(text, source_path=fname)

                # Generate analytics
                completeness_score, completeness_suggestions = calculate_completeness_score(data)
                ats_analysis = analyze_ats_readiness(data)
                industry = detect_industry(data)
                content_suggestions = generate_content_suggestions(data)

                # Determine unique slug and write site
                base_name = data.name or os.path.splitext(fname)[0]
                slug = unique_slug(base_name)
                site_dir = os.path.join(SITES_DIR, slug)
                html_out = render_portfolio_html(data, theme=theme, template=template)
                write_site(site_dir, html_out)

                # Persist data and analytics
                with open(os.path.join(site_dir, 'parsed.json'), 'w', encoding='utf-8') as jf:
                    json.dump(asdict(data), jf, ensure_ascii=False, indent=2)
                
                analytics_data = {
                    'completeness_score': completeness_score,
                    'completeness_suggestions': completeness_suggestions,
                    'ats_analysis': ats_analysis,
                    'industry': industry,
                    'content_suggestions': content_suggestions
                }
                
                with open(os.path.join(site_dir, 'analytics.json'), 'w', encoding='utf-8') as af:
                    json.dump(analytics_data, af, ensure_ascii=False, indent=2)
                
                with open(os.path.join(site_dir, 'meta.json'), 'w', encoding='utf-8') as mf:
                    json.dump({
                        'theme': theme, 
                        'template': template, 
                        'source_file': fname,
                        'industry': industry,
                        'completeness_score': completeness_score,
                        'ats_score': ats_analysis['score']
                    }, mf, ensure_ascii=False, indent=2)

                results.append({
                    'filename': fname,
                    'slug': slug,
                    'data': data,
                    'json': json.dumps(asdict(data), ensure_ascii=False, indent=2),
                    'completeness_score': completeness_score,
                    'ats_score': ats_analysis['score'],
                    'industry': industry,
                    'suggestions': completeness_suggestions + content_suggestions
                })
            except Exception as e:
                flash(f"Failed to process {fname}: {e}")
        else:
            flash(f"Unsupported file type: {f.filename}")

    if not results:
        return redirect(url_for('index'))

    return render_template_string(RESULT_TPL, results=results)

@app.get('/analytics/<slug>')
def analytics(slug: str):
    site_dir = os.path.join(SITES_DIR, slug)
    analytics_path = os.path.join(site_dir, 'analytics.json')
    
    if not os.path.exists(analytics_path):
        flash('No analytics data found for this portfolio')
        return redirect(url_for('index'))
    
    with open(analytics_path, 'r', encoding='utf-8') as f:
        analytics_data = json.load(f)
    
    return render_template_string(ANALYTICS_TPL, 
                                slug=slug,
                                completeness_score=analytics_data['completeness_score'],
                                completeness_suggestions=analytics_data['completeness_suggestions'],
                                ats_analysis=analytics_data['ats_analysis'],
                                industry=analytics_data['industry'],
                                content_suggestions=analytics_data['content_suggestions'])

@app.get('/edit/<slug>')
def edit_portfolio(slug: str):
    # Use the existing edit template from the original app
    site_dir = os.path.join(SITES_DIR, slug)
    parsed_path = os.path.join(site_dir, 'parsed.json')
    meta_path = os.path.join(site_dir, 'meta.json')
    if not os.path.exists(parsed_path):
        flash('No parsed data found for this portfolio')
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
    
    # Enhanced edit template with analytics
    EDIT_TPL = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Edit Portfolio - {{ slug }}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root{--bg:#0b0f1a;--card:#111827;--muted:#9ca3af;--fg:#e5e7eb;--accent:#60a5fa}
    *{box-sizing:border-box}
    html,body{margin:0;padding:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,'Helvetica Neue',Arial,'Noto Sans',sans-serif;background:var(--bg);color:var(--fg)}
    a{color:var(--accent);text-decoration:none}
    .container{max-width:1000px;margin:0 auto;padding:24px}
    .card{background:var(--card);border:1px solid #111827;border-radius:14px;padding:18px;margin-bottom:16px}
    .title{font-size:22px;margin:0 0 8px}
    input, textarea, select{width:100%;padding:10px;margin:6px 0 14px;background:#0f172a;border:1px solid #1f2937;border-radius:8px;color:#cbd5e1}
    textarea{min-height:90px}
    button{padding:10px 16px;border-radius:10px;border:1px solid #1f2937;background:#1f2937;color:#e5e7eb;cursor:pointer}
    .row{display:grid;grid-template-columns:1fr 1fr;gap:16px}
    @media(max-width:900px){.row{grid-template-columns:1fr}}
    .note{font-size:13px;color:var(--muted)}
    .quick-actions{display:flex;gap:8px;margin:16px 0;flex-wrap:wrap}
    .quick-btn{padding:6px 12px;background:#1f2937;border:1px solid #374151;border-radius:6px;font-size:12px;cursor:pointer}
  </style>
</head>
<body>
  <div class="container">
    <h1 class="title">✏️ Edit Portfolio: {{ slug }}</h1>
    
    <div class="quick-actions">
      <a href="{{ url_for('analytics', slug=slug) }}" class="quick-btn">📊 View Analytics</a>
      <a href="{{ url_for('portfolio_index', slug=slug) }}" class="quick-btn">👀 Preview Portfolio</a>
    </div>
    
    <div class="card">
      <form method="post" action="{{ url_for('save_edit_portfolio', slug=slug) }}">
        <div class="row">
          <div>
            <label>👤 Name</label>
            <input type="text" name="name" value="{{ p.name or '' }}" />
          </div>
          <div>
            <label>💼 Designation</label>
            <input type="text" name="designation" value="{{ p.designation or '' }}" />
          </div>
        </div>
        <div class="row">
          <div>
            <label>⏱️ Total Experience (years)</label>
            <input type="number" step="0.1" name="total_experience_years" value="{{ p.total_experience_years or '' }}" />
          </div>
          <div>
            <label>📍 Location</label>
            <input type="text" name="location" value="{{ p.location or '' }}" />
          </div>
        </div>
        <label>📝 Summary</label>
        <textarea name="summary" placeholder="Write a compelling professional summary...">{{ p.summary or '' }}</textarea>

        <div class="row">
          <div>
            <label>📧 Emails (one per line)</label>
            <textarea name="emails">{{ (p.emails or []) | join('\n') }}</textarea>
          </div>
          <div>
            <label>📱 Phones (one per line)</label>
            <textarea name="phones">{{ (p.phones or []) | join('\n') }}</textarea>
          </div>
        </div>

        <div class="row">
          <div>
            <label>💼 LinkedIn</label>
            <input type="text" name="linkedin" value="{{ p.linkedin or '' }}" placeholder="https://linkedin.com/in/yourprofile" />
          </div>
          <div>
            <label>💻 GitHub</label>
            <input type="text" name="github" value="{{ p.github or '' }}" placeholder="https://github.com/yourusername" />
          </div>
        </div>

        <label>🌐 Websites (one per line)</label>
        <textarea name="websites">{{ (p.websites or []) | join('\n') }}</textarea>

        <label>🔧 Skills (one per line)</label>
        <textarea name="skills" placeholder="Python&#10;JavaScript&#10;React&#10;Node.js">{{ (p.skills or []) | join('\n') }}</textarea>

        <label>🚀 Projects (one per line)</label>
        <textarea name="projects" placeholder="E-commerce Platform - Built with React and Node.js&#10;Data Analytics Dashboard - Python and D3.js">{{ (p.projects or []) | join('\n') }}</textarea>

        <label>💼 Experience entries (one per line)</label>
        <textarea name="experience" placeholder="Senior Developer at TechCorp (2020-2024) - Led team of 5 developers&#10;Junior Developer at StartupXYZ (2018-2020) - Built mobile applications">{{ (p.experience or []) | join('\n') }}</textarea>

        <label>🎓 Education (one per line)</label>
        <textarea name="education" placeholder="Bachelor of Computer Science - University Name (2018)&#10;AWS Certified Solutions Architect (2022)">{{ (p.education or []) | join('\n') }}</textarea>

        <label>🏆 Certifications (one per line)</label>
        <textarea name="certifications">{{ (p.certifications or []) | join('\n') }}</textarea>

        <label>🌍 Languages (one per line)</label>
        <textarea name="languages" placeholder="English (Native)&#10;Spanish (Conversational)">{{ (p.languages or []) | join('\n') }}</textarea>

        <div class="row">
          <div>
            <label>🎨 Theme</label>
            <select name="theme">
              <option value="modern" {{ 'selected' if theme=='modern' else '' }}>Modern (Dark)</option>
              <option value="light" {{ 'selected' if theme=='light' else '' }}>Light</option>
              <option value="timeline" {{ 'selected' if theme=='timeline' else '' }}>Timeline</option>
            </select>
          </div>
          <div>
            <label>📐 Template</label>
            <select name="template">
              <option value="cards" {{ 'selected' if template=='cards' else '' }}>Cards</option>
              <option value="sidebar" {{ 'selected' if template=='sidebar' else '' }}>Sidebar</option>
              <option value="timeline" {{ 'selected' if template=='timeline' else '' }}>Timeline</option>
            </select>
          </div>
        </div>

        <input type="hidden" name="source_path" value="{{ p.source_path or '' }}" />
        <button type="submit">💾 Save and Regenerate</button>
        <span class="note">���� Tip: Use specific numbers and metrics in your experience and projects for better ATS scores!</span>
      </form>
    </div>
  </div>
</body>
</html>
"""
    
    return render_template_string(EDIT_TPL, slug=slug, p=p, meta=meta, theme=theme, template=template)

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
    
    # Save parsed data
    with open(os.path.join(site_dir, 'parsed.json'), 'w', encoding='utf-8') as jf:
        json.dump(p, jf, ensure_ascii=False, indent=2)

    # Update meta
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
    
    # Create ResumeData object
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
    
    # Regenerate analytics
    completeness_score, completeness_suggestions = calculate_completeness_score(data)
    ats_analysis = analyze_ats_readiness(data)
    industry = detect_industry(data)
    content_suggestions = generate_content_suggestions(data)
    
    # Update analytics
    analytics_data = {
        'completeness_score': completeness_score,
        'completeness_suggestions': completeness_suggestions,
        'ats_analysis': ats_analysis,
        'industry': industry,
        'content_suggestions': content_suggestions
    }
    
    with open(os.path.join(site_dir, 'analytics.json'), 'w', encoding='utf-8') as af:
        json.dump(analytics_data, af, ensure_ascii=False, indent=2)
    
    # Update meta
    meta.update({
        'theme': theme,
        'template': template,
        'industry': industry,
        'completeness_score': completeness_score,
        'ats_score': ats_analysis['score']
    })
    
    with open(meta_path, 'w', encoding='utf-8') as mf:
        json.dump(meta, mf, ensure_ascii=False, indent=2)

    # Regenerate portfolio
    html_out = render_portfolio_html(data, theme=theme, template=template)
    write_site(site_dir, html_out)
    
    flash(f'Portfolio updated! Completeness: {completeness_score}%, ATS Score: {ats_analysis["score"]}%')
    return redirect(url_for('analytics', slug=slug))

@app.post('/publish/<slug>')
def publish(slug: str):
    try:
        url = publish_to_netlify(slug)
        flash(f"🚀 Published to: {url}")
    except Exception as e:
        flash(f"❌ Publish failed (netlify): {e}")
    return redirect(url_for('index'))

@app.get('/portfolio/<slug>/')
def portfolio_index(slug: str):
    site_dir = os.path.join(SITES_DIR, slug)
    return send_from_directory(site_dir, 'index.html')

@app.get('/portfolio/<slug>/<path:filename>')
def portfolio_static(slug: str, filename: str):
    site_dir = os.path.join(SITES_DIR, slug)
    return send_from_directory(site_dir, filename)

# API endpoint for analytics data
@app.get('/api/analytics/<slug>')
def api_analytics(slug: str):
    site_dir = os.path.join(SITES_DIR, slug)
    analytics_path = os.path.join(site_dir, 'analytics.json')
    
    if not os.path.exists(analytics_path):
        return jsonify({'error': 'Analytics not found'}), 404
    
    with open(analytics_path, 'r', encoding='utf-8') as f:
        analytics_data = json.load(f)
    
    return jsonify(analytics_data)

if __name__ == '__main__':
    print("🚀 Starting Enhanced Resume Portfolio Builder...")
    print("📊 Features: Portfolio scoring, ATS analysis, industry detection, smart suggestions")
    print("🌐 Access at: http://127.0.0.1:5000")
    app.run(host='127.0.0.1', port=5000, debug=True)