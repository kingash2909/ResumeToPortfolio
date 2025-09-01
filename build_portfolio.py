#!/usr/bin/env python3
"""
Build static portfolio websites from resumes (PDF/DOCX/TXT) using the existing extractor.

Usage examples:
  python build_portfolio.py --input ./resumes/candidate.pdf --out-dir ./site_output --theme modern --template cards --open
  python build_portfolio.py --input ./resumes --out-dir ./sites --theme timeline --template timeline --serve

Requires:
  - pdfminer.six, PyPDF2, python-docx (for reading resumes)

This script will generate static files:
  - index.html
  - style.css
in the output directory for each resume.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import textwrap
import time
import webbrowser
from http.server import SimpleHTTPRequestHandler
from socketserver import TCPServer
from typing import List, Optional

# Reuse resume extraction
from extract_resumes import (
    read_text,
    parse_resume_text,
    SUPPORTED_EXTS,
)

# ------------- Utilities -------------

def find_files(input_path: str) -> List[str]:
    if os.path.isdir(input_path):
        out: List[str] = []
        for root, _dirs, files in os.walk(input_path):
            for fn in files:
                ext = os.path.splitext(fn)[1].lower()
                if ext in SUPPORTED_EXTS:
                    out.append(os.path.join(root, fn))
        return sorted(out)
    else:
        if os.path.splitext(input_path)[1].lower() in SUPPORTED_EXTS:
            return [input_path]
        else:
            raise ValueError("Input file has unsupported extension. Use .pdf, .docx, or .txt")


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[\s_]+", "-", value)
    value = re.sub(r"[^a-z0-9\-]", "", value)
    value = re.sub(r"-+", "-", value).strip('-')
    return value or f"site-{int(time.time())}"


# ------------- CSS (themes + templates) -------------

BASE_CSS = """
/* Modern Portfolio CSS with Enhanced Design */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

:root {
  --bg-primary: #0a0a0b;
  --bg-secondary: #0f1114;
  --bg-tertiary: #1a1d23;
  --card-bg: linear-gradient(145deg, #1a1d23, #0f1114);
  --text-primary: #ffffff;
  --text-secondary: #b0b3b8;
  --text-muted: #8a8d91;
  --accent-primary: #3b82f6;
  --accent-secondary: #06b6d4;
  --accent-tertiary: #8b5cf6;
  --success: #10b981;
  --warning: #f59e0b;
  --error: #ef4444;
  --border-primary: rgba(255, 255, 255, 0.08);
  --border-secondary: rgba(255, 255, 255, 0.12);
  --shadow-sm: 0 2px 4px rgba(0, 0, 0, 0.1);
  --shadow-md: 0 4px 12px rgba(0, 0, 0, 0.15);
  --shadow-lg: 0 8px 24px rgba(0, 0, 0, 0.2);
  --shadow-xl: 0 12px 32px rgba(0, 0, 0, 0.25);
  --radius-sm: 8px;
  --radius-md: 12px;
  --radius-lg: 16px;
  --radius-xl: 20px;
}

* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}

html, body {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  background: var(--bg-primary);
  color: var(--text-primary);
  line-height: 1.6;
  font-size: 16px;
  scroll-behavior: smooth;
}

body {
  background-image: 
    radial-gradient(circle at 20% 80%, rgba(120, 119, 198, 0.1) 0%, transparent 50%),
    radial-gradient(circle at 80% 20%, rgba(255, 119, 198, 0.1) 0%, transparent 50%);
  min-height: 100vh;
}

.container {
  max-width: 1200px;
  margin: 0 auto;
  padding: 2rem;
}

/* Enhanced Header */
.header {
  display: flex;
  flex-wrap: wrap;
  gap: 2rem;
  align-items: flex-start;
  justify-content: space-between;
  margin: 2rem 0 3rem;
  padding: 0;
}

.title {
  display: flex;
  gap: 1.5rem;
  align-items: center;
  flex: 1;
}

.avatar {
  width: 96px;
  height: 96px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--accent-primary), var(--accent-secondary));
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
  font-size: 2rem;
  font-weight: 700;
  box-shadow: var(--shadow-lg);
  border: 3px solid var(--border-secondary);
  position: relative;
}

.avatar::before {
  content: '';
  position: absolute;
  inset: -2px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--accent-primary), var(--accent-secondary), var(--accent-tertiary));
  z-index: -1;
  animation: rotate 8s linear infinite;
}

@keyframes rotate {
  to { transform: rotate(360deg); }
}

.hgroup h1 {
  margin: 0;
  font-size: 2.5rem;
  font-weight: 800;
  background: linear-gradient(135deg, var(--text-primary), var(--text-secondary));
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}

.hgroup .role {
  margin: 0.5rem 0 0;
  color: var(--accent-secondary);
  font-size: 1.125rem;
  font-weight: 500;
}

.contact {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

/* Enhanced Chips */
.chip {
  padding: 0.5rem 1rem;
  border-radius: 50px;
  background: var(--bg-tertiary);
  color: var(--text-secondary);
  font-size: 0.875rem;
  font-weight: 500;
  text-decoration: none;
  border: 1px solid var(--border-primary);
  transition: all 0.3s ease;
  backdrop-filter: blur(10px);
}

.chip:hover {
  background: var(--accent-primary);
  color: white;
  transform: translateY(-2px);
  box-shadow: var(--shadow-md);
  border-color: var(--accent-primary);
}

/* Enhanced Cards */
.card {
  background: var(--card-bg);
  border: 1px solid var(--border-primary);
  border-radius: var(--radius-lg);
  padding: 2rem;
  box-shadow: var(--shadow-lg);
  backdrop-filter: blur(10px);
  transition: all 0.3s ease;
  position: relative;
  overflow: hidden;
}

.card::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 2px;
  background: linear-gradient(90deg, var(--accent-primary), var(--accent-secondary), var(--accent-tertiary));
  transform: scaleX(0);
  transition: transform 0.3s ease;
}

.card:hover::before {
  transform: scaleX(1);
}

.card:hover {
  border-color: var(--border-secondary);
  box-shadow: var(--shadow-xl);
  transform: translateY(-4px);
}

.card h2 {
  margin: 0 0 1.5rem 0;
  font-size: 1.375rem;
  font-weight: 600;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.card h2::before {
  content: '';
  width: 4px;
  height: 1.5rem;
  background: linear-gradient(135deg, var(--accent-primary), var(--accent-secondary));
  border-radius: 2px;
}

/* Enhanced Lists */
.list {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.item {
  line-height: 1.6;
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--border-primary);
  transition: all 0.2s ease;
  position: relative;
  padding-left: 1.5rem;
}

.item::before {
  content: '▶';
  position: absolute;
  left: 0;
  color: var(--accent-secondary);
  font-size: 0.75rem;
  transform: translateY(2px);
}

.item:last-child {
  border-bottom: none;
}

.item:hover {
  color: var(--text-primary);
  padding-left: 2rem;
}

/* Company Separator */
.company-separator {
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--accent-primary), transparent);
  margin: 1.5rem 0;
  opacity: 0.4;
}

.company-separator + .item {
  border-left: 3px solid var(--accent-secondary);
  font-weight: 600;
  background: rgba(6, 182, 212, 0.05);
}

/* Enhanced Skills */
.skills {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.badge {
  display: inline-flex;
  align-items: center;
  padding: 0.5rem 1rem;
  border-radius: 25px;
  font-size: 0.875rem;
  font-weight: 500;
  background: linear-gradient(135deg, var(--bg-tertiary), var(--bg-secondary));
  color: var(--text-secondary);
  border: 1px solid var(--border-primary);
  transition: all 0.3s ease;
  cursor: pointer;
}

.badge:hover {
  background: linear-gradient(135deg, var(--accent-primary), var(--accent-secondary));
  color: white;
  transform: scale(1.05);
  box-shadow: var(--shadow-md);
}

/* Enhanced Sections */
.section {
  margin-bottom: 2rem;
}

.small {
  font-size: 0.875rem;
  color: var(--text-muted);
  font-style: italic;
}

hr {
  border: none;
  border-top: 1px solid var(--border-primary);
  margin: 2rem 0;
  background: linear-gradient(90deg, transparent, var(--border-primary), transparent);
}

/* Footer */
.footer {
  margin: 3rem 0 1rem;
  color: var(--text-muted);
  font-size: 0.875rem;
  text-align: center;
  padding: 2rem;
  border-top: 1px solid var(--border-primary);
}

/* Theme Variants */
body.theme-light {
  --bg-primary: #f8fafc;
  --bg-secondary: #f1f5f9;
  --bg-tertiary: #e2e8f0;
  --card-bg: linear-gradient(145deg, #ffffff, #f8fafc);
  --text-primary: #1e293b;
  --text-secondary: #475569;
  --text-muted: #64748b;
  --border-primary: rgba(0, 0, 0, 0.08);
  --border-secondary: rgba(0, 0, 0, 0.12);
}

body.theme-timeline {
  --accent-primary: #8b5cf6;
  --accent-secondary: #a855f7;
}

/* Template: Cards (Enhanced Grid) */
.tpl-cards .grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 2rem;
  margin-top: 2rem;
}

@media(min-width: 1024px) {
  .tpl-cards .grid {
    grid-template-columns: 2fr 1fr;
  }
}

/* Template: Sidebar (Enhanced Layout) */
.tpl-sidebar .layout {
  display: grid;
  grid-template-columns: 1fr;
  gap: 2rem;
  margin-top: 2rem;
}

@media(min-width: 1024px) {
  .tpl-sidebar .layout {
    grid-template-columns: 320px 1fr;
  }
}

.tpl-sidebar .sidebar .avatar {
  width: 120px;
  height: 120px;
  font-size: 2.5rem;
}

.tpl-sidebar .sidebar .section {
  margin-bottom: 2rem;
}

/* Template: Timeline (Enhanced Visual Timeline) */
.tpl-timeline .timeline {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
  position: relative;
}

.tpl-timeline .timeline::before {
  content: '';
  position: absolute;
  left: 1rem;
  top: 0;
  bottom: 0;
  width: 2px;
  background: linear-gradient(180deg, var(--accent-primary), var(--accent-secondary));
}

.tpl-timeline .timeline .titem {
  position: relative;
  padding-left: 3rem;
  padding: 1.5rem 1.5rem 1.5rem 3rem;
  background: var(--card-bg);
  border-radius: var(--radius-md);
  border: 1px solid var(--border-primary);
  transition: all 0.3s ease;
}

.tpl-timeline .timeline .titem::before {
  content: '';
  position: absolute;
  left: -0.5rem;
  top: 1.5rem;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: var(--accent-primary);
  border: 3px solid var(--bg-primary);
  box-shadow: 0 0 0 3px var(--accent-primary);
}

.tpl-timeline .timeline .titem:hover {
  transform: translateX(8px);
  box-shadow: var(--shadow-lg);
  border-color: var(--accent-primary);
}

/* Quick Facts Enhancement */
.quick-facts {
  background: linear-gradient(135deg, var(--accent-primary), var(--accent-secondary));
  color: white;
  border: none;
}

.quick-facts h2 {
  color: white;
}

.quick-facts .item {
  border-bottom-color: rgba(255, 255, 255, 0.2);
  color: rgba(255, 255, 255, 0.9);
}

.quick-facts .item:hover {
  color: white;
}

/* Responsive Design */
@media (max-width: 768px) {
  .container {
    padding: 1rem;
  }
  
  .header {
    flex-direction: column;
    text-align: center;
    gap: 1.5rem;
  }
  
  .avatar {
    width: 80px;
    height: 80px;
    font-size: 1.75rem;
  }
  
  .hgroup h1 {
    font-size: 2rem;
  }
  
  .card {
    padding: 1.5rem;
  }
  
  .tpl-timeline .timeline .titem {
    padding-left: 2.5rem;
  }
}

/* Loading Animation */
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

.loading {
  animation: pulse 2s ease-in-out infinite;
}

/* Scroll Animations */
@media (prefers-reduced-motion: no-preference) {
  .card {
    animation: fadeInUp 0.6s ease-out;
  }
  
  .card:nth-child(2) { animation-delay: 0.1s; }
  .card:nth-child(3) { animation-delay: 0.2s; }
  .card:nth-child(4) { animation-delay: 0.3s; }
}

@keyframes fadeInUp {
  from {
    opacity: 0;
    transform: translateY(30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
""".strip()


# ------------- Template renderers -------------

def _initials(name: Optional[str]) -> str:
    if not name:
        return "?"
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][:1] + parts[-1][:1]).upper()


def _chips(data) -> str:
    chips = []
    if data.location:
        chips.append(f"<span class='chip'>📍 {html.escape(data.location)}</span>")
    if data.emails:
        chips.append(f"<a class='chip' href='mailto:{html.escape(data.emails[0])}'>✉️ {html.escape(data.emails[0])}</a>")
    if data.phones:
        phone_disp = data.phones[0]
        tel = re.sub(r"[^\d+]", "", phone_disp)
        chips.append(f"<a class='chip' href='tel:{tel}'>☎️ {html.escape(phone_disp)}</a>")
    if data.linkedin:
        chips.append(f"<a class='chip' href='{html.escape(data.linkedin)}' target='_blank' rel='noopener'>in LinkedIn</a>")
    if data.github:
        chips.append(f"<a class='chip' href='{html.escape(data.github)}' target='_blank' rel='noopener'> GitHub</a>")
    if data.websites:
        chips.append(f"<a class='chip' href='{html.escape(data.websites[0])}' target='_blank' rel='noopener'>🌐 Website</a>")
    return "".join(chips)


def _skills_html(data) -> str:
    if not data.skills:
        return "<div class='small'>No technical skills parsed. Consider adding a Skills section to your resume.</div>"
    
    # Categorize skills for better presentation
    skill_categories = {
        'Programming': ['python', 'java', 'javascript', 'typescript', 'c++', 'c#', 'php', 'ruby', 'go', 'rust', 'swift', 'kotlin'],
        'Web Technologies': ['html', 'css', 'react', 'angular', 'vue', 'node.js', 'express', 'django', 'flask', 'laravel'],
        'Databases': ['sql', 'mysql', 'postgresql', 'mongodb', 'redis', 'oracle', 'sqlite'],
        'Cloud & DevOps': ['aws', 'azure', 'gcp', 'docker', 'kubernetes', 'jenkins', 'git', 'linux', 'ci/cd'],
        'Data & Analytics': ['pandas', 'numpy', 'tensorflow', 'pytorch', 'machine learning', 'data science', 'tableau', 'powerbi'],
        'Other': []
    }
    
    categorized_skills = {cat: [] for cat in skill_categories}
    
    for skill in data.skills[:60]:
        skill_lower = skill.lower()
        placed = False
        for category, keywords in skill_categories.items():
            if category == 'Other':
                continue
            if any(keyword in skill_lower for keyword in keywords):
                categorized_skills[category].append(skill)
                placed = True
                break
        if not placed:
            categorized_skills['Other'].append(skill)
    
    # Generate HTML with categories
    html_parts = []
    for category, skills in categorized_skills.items():
        if skills:
            if len(categorized_skills) > 1 and any(categorized_skills.values()):
                html_parts.append(f"<div style='margin-bottom: 1rem;'><small style='color: var(--text-muted); font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;'>{category}</small></div>")
            skills_html = "".join(f"<span class='badge'>{html.escape(s)}</span>" for s in skills)
            html_parts.append(f"<div class='skills' style='margin-bottom: 1.5rem;'>{skills_html}</div>")
    
    if not html_parts:
        return "<div class='skills'>" + "".join(f"<span class='badge'>{html.escape(s)}</span>" for s in data.skills[:60]) + "</div>"
    
    return "".join(html_parts)


def _list_items(items, limit=None) -> str:
    if not items:
        return "<div class='small'>No entries.</div>"
    if limit is not None:
        items = items[:limit]
    
    result = []
    for item in items:
        if item == "---":  # Company separator
            result.append("<div class='company-separator'></div>")
        else:
            result.append(f"<div class='item'>• {html.escape(item)}</div>")
    
    return "".join(result)


def _timeline_items(items, limit=None) -> str:
    if not items:
        return "<div class='small'>No entries.</div>"
    if limit is not None:
        items = items[:limit]
    return "<div class='timeline'>" + "".join(
        f"<div class='titem'>{html.escape(x)}</div>" for x in items
    ) + "</div>"


def _cards_template(data, theme_class: str) -> str:
    name = data.name or "Your Name"
    role = data.designation or "Professional Title"
    initials = _initials(data.name)
    summary_html = f"<p class='item'>{html.escape(data.summary) if data.summary else 'Add a short professional summary here to showcase your expertise and career objectives.'}</p>"
    
    # Enhanced certifications with better presentation
    cert_html = ""
    if data.certifications:
        cert_html = f"""
        <div class='card section'>
            <h2>🏆 Certifications</h2>
            <div class='list'>
                {_list_items(data.certifications, 20)}
            </div>
        </div>
        """
    
    # Enhanced languages with flag-like presentation
    lang_html = ""
    if data.languages:
        lang_html = f"""
        <div class='card section'>
            <h2>🌐 Languages</h2>
            <div class='skills'>
                {''.join(f"<span class='badge'>{html.escape(l)}</span>" for l in data.languages[:15])}
            </div>
        </div>
        """
    
    # Calculate experience level for visual indicator
    exp_years = data.total_experience_years or 0
    exp_level = "Entry Level" if exp_years < 2 else "Mid Level" if exp_years < 5 else "Senior Level" if exp_years < 10 else "Expert Level"
    
    html_out = f"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(name)} - Professional Portfolio</title>
  <meta name="description" content="Professional portfolio of {html.escape(name)}, {html.escape(role)}" />
  <meta name="keywords" content="{', '.join(data.skills[:10]) if data.skills else 'professional, portfolio'}" />
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="style.css" />
</head>
<body class="{theme_class} tpl-cards">
  <div class="container">
    <header class="header">
      <div class="title">
        <div class="avatar">{html.escape(initials)}</div>
        <div class="hgroup">
          <h1>{html.escape(name)}</h1>
          <div class="role">{html.escape(role)}</div>
        </div>
      </div>
      <div class="contact">{_chips(data)}</div>
    </header>

    <div class="grid">
      <main>
        <div class='card section'>
          <h2>👋 About Me</h2>
          {summary_html}
        </div>
        
        <div class='card section'>
          <h2>🚀 Featured Projects</h2>
          <div class='list'>
            {_list_items(data.projects, 20) if data.projects else "<div class='small'>No projects available.</div>"}
          </div>
        </div>
        
        <div class='card section'>
          <h2>💼 Professional Experience</h2>
          <div class='list'>
            {_list_items(data.experience, 50) if data.experience else "<div class='small'>No experience entries available.</div>"}
          </div>
        </div>
        
        <div class='card section'>
          <h2>🎓 Education</h2>
          <div class='list'>
            {_list_items(data.education, 10) if data.education else "<div class='small'>No education information available.</div>"}
          </div>
        </div>
        
        {cert_html}
        {lang_html}
      </main>
      
      <aside>
        <div class='card quick-facts'>
          <h2>⚡ Quick Facts</h2>
          <div class='list'>
            <div class='item'><strong>Experience Level:</strong> {exp_level}</div>
            <div class='item'><strong>Total Experience:</strong> {exp_years} years</div>
            <div class='item'><strong>Skills Count:</strong> {len(data.skills)} technical skills</div>
            <div class='item'><strong>Projects:</strong> {len(data.projects)} featured projects</div>
            {f"<div class='item'><strong>Email:</strong> {html.escape(data.emails[0])}</div>" if data.emails else ''}
            {f"<div class='item'><strong>Phone:</strong> {html.escape(data.phones[0])}</div>" if data.phones else ''}
          </div>
        </div>
        
        <div class='card'>
          <h2>🛠️ Technical Skills</h2>
          {_skills_html(data)}
        </div>
      </aside>
    </div>

    <footer class="footer">
      <p>Generated with ❤️ by Portfolio Builder • Last updated: <span id="current-date"></span></p>
    </footer>
  </div>
  
  <script>
    document.getElementById('current-date').textContent = new Date().toLocaleDateString();
  </script>
</body>
</html>
"""
    return textwrap.dedent(html_out).strip()


def _sidebar_template(data, theme_class: str) -> str:
    name = data.name or "Your Name"
    role = data.designation or "Professional Title"
    initials = _initials(data.name)
    summary_html = f"<p class='item'>{html.escape(data.summary) if data.summary else 'Add a short professional summary here.'}</p>"

    html_out = f"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(name)} - Portfolio</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="style.css" />
</head>
<body class="{theme_class} tpl-sidebar">
  <div class="container">
    <header class="header">
      <div class="title">
        <div class="avatar">{html.escape(initials)}</div>
        <div class="hgroup">
          <h1>{html.escape(name)}</h1>
          <div class="role">{html.escape(role)}</div>
        </div>
      </div>
      <div class="contact">{_chips(data)}</div>
    </header>

    <div class="layout">
      <aside class="sidebar">
        <div class='card section'>
          <h2>About</h2>
          {summary_html}
        </div>
        <div class='card section'>
          <h2>Skills</h2>
          {_skills_html(data)}
        </div>
        <div class='card section'>
          <h2>Education</h2>
          {_list_items(data.education, 10)}
        </div>
      </aside>

      <main>
        <div class='card section'>
          <h2>Experience</h2>
          {_list_items(data.experience, 50)}
        </div>
        <div class='card section'>
          <h2>Projects</h2>
          {_list_items(data.projects, 20)}
        </div>
        {"<div class='card section'><h2>Certifications</h2>" + _list_items(data.certifications, 20) + "</div>" if data.certifications else ''}
        {"<div class='card section'><h2>Languages</h2>" + "".join(f"<span class='badge' style='margin-right:6px'>{html.escape(l)}</span>" for l in data.languages[:15]) + "</div>" if data.languages else ''}
      </main>
    </div>

    <footer class="footer">Generated automatically from a resume.</footer>
  </div>
</body>
</html>
"""
    return textwrap.dedent(html_out).strip()


def _timeline_template(data, theme_class: str) -> str:
    name = data.name or "Your Name"
    role = data.designation or "Professional Title"
    initials = _initials(data.name)
    summary_html = f"<p class='item'>{html.escape(data.summary) if data.summary else 'Add a short professional summary here.'}</p>"

    html_out = f"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(name)} - Portfolio</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="style.css" />
</head>
<body class="{theme_class} tpl-timeline">
  <div class="container">
    <header class="header">
      <div class="title">
        <div class="avatar">{html.escape(initials)}</div>
        <div class="hgroup">
          <h1>{html.escape(name)}</h1>
          <div class="role">{html.escape(role)}</div>
        </div>
      </div>
      <div class="contact">{_chips(data)}</div>
    </header>

    <div class='card section'>
      <h2>Summary</h2>
      {summary_html}
    </div>

    <div class='card section'>
      <h2>Experience</h2>
      {_timeline_items(data.experience, 50)}
    </div>

    <div class='card section'>
      <h2>Projects</h2>
      {_timeline_items(data.projects, 20)}
    </div>

    <div class='card section'>
      <h2>Education</h2>
      {_list_items(data.education, 10)}
    </div>

    {"<div class='card section'><h2>Certifications</h2>" + _list_items(data.certifications, 20) + "</div>" if data.certifications else ''}
    {"<div class='card section'><h2>Languages</h2>" + "".join(f"<span class='badge' style='margin-right:6px'>{html.escape(l)}</span>" for l in data.languages[:15]) + "</div>" if data.languages else ''}

    <footer class="footer">Generated automatically from a resume.</footer>
  </div>
</body>
</html>
"""
    return textwrap.dedent(html_out).strip()


# ------------- Public API -------------

def render_portfolio_html(data, theme: str = 'modern', template: str = 'cards') -> str:
    theme = theme if theme in ('modern','light','timeline') else 'modern'
    template = template if template in ('cards','sidebar','timeline') else 'cards'
    theme_class = f"theme-{theme}"
    if template == 'sidebar':
        return _sidebar_template(data, theme_class)
    if template == 'timeline':
        return _timeline_template(data, theme_class)
    return _cards_template(data, theme_class)


def write_site(output_dir: str, html_content: str):
    os.makedirs(output_dir, exist_ok=True)
    # Write HTML
    with open(os.path.join(output_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(html_content)
    # Write CSS (includes all theme/template variants)
    with open(os.path.join(output_dir, "style.css"), "w", encoding="utf-8") as f:
        f.write(BASE_CSS)


# ------------- Serve (optional) -------------

class CwdHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        # Use default implementation (serves from cwd)
        return super().translate_path(path)


def serve_dir(directory: str, port: int = 8000):
    cwd = os.getcwd()
    os.chdir(directory)
    try:
        handler = CwdHandler
        with TCPServer(("127.0.0.1", port), handler) as httpd:
            sa = httpd.socket.getsockname()
            print(f"Serving {directory} at http://{sa[0]}:{sa[1]}")
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                print("Stopping server...")
    finally:
        os.chdir(cwd)


# ------------- Main -------------

def process_single_file(path: str, out_dir: str, theme: str = 'modern', template: str = 'cards') -> Optional[str]:
    try:
        text = read_text(path)
        data = parse_resume_text(text, source_path=path)
        # Determine directory name
        base = os.path.splitext(os.path.basename(path))[0]
        folder_name = slugify(data.name) if data.name else slugify(base)
        site_dir = os.path.join(out_dir, folder_name)
        html_out = render_portfolio_html(data, theme=theme, template=template)
        write_site(site_dir, html_out)
        return site_dir
    except Exception as e:
        sys.stderr.write(f"Error processing {path}: {e}\n")
        return None


def main():
    parser = argparse.ArgumentParser(description="Build static portfolio website(s) from resume(s)")
    parser.add_argument('--input', required=True, help='Path to a resume file or a folder containing resumes')
    parser.add_argument('--out-dir', default='./portfolio_sites', help='Output directory for the generated site(s)')
    parser.add_argument('--open', action='store_true', help='Open the generated site (single input) in a browser')
    parser.add_argument('--serve', action='store_true', help='Serve the generated site directory (single input) at http://127.0.0.1:8000')
    parser.add_argument('--port', type=int, default=8000, help='Port for local server when using --serve')
    parser.add_argument('--theme', choices=['modern','light','timeline'], default='modern', help='Portfolio theme colors')
    parser.add_argument('--template', choices=['cards','sidebar','timeline'], default='cards', help='Portfolio layout template')
    args = parser.parse_args()

    input_path = os.path.abspath(args.input)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    files = find_files(input_path)
    if not files:
        print("No input files found.")
        sys.exit(1)

    generated_dirs: List[str] = []
    for fp in files:
        site_dir = process_single_file(fp, out_dir, theme=args.theme, template=args.template)
        if site_dir:
            generated_dirs.append(site_dir)

    if not generated_dirs:
        print("No sites generated.")
        sys.exit(2)

    print(f"Generated {len(generated_dirs)} site(s) under: {out_dir}")
    for d in generated_dirs:
        print(f" - {d}")

    # If single file and requested, open or serve
    if len(generated_dirs) == 1:
        index_path = os.path.join(generated_dirs[0], 'index.html')
        if args.open:
            webbrowser.open(f"file://{index_path}")
        if args.serve:
            serve_dir(generated_dirs[0], port=args.port)


if __name__ == '__main__':
    main()
