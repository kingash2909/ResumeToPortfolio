#!/usr/bin/env python3
"""
Resume/Biodata Data Extractor

- Supports PDF, DOCX, and TXT files
- Extracts: name, designation, total experience, projects, skills, education, certifications, summary, contact info, links
- CLI usage to process a single file or an entire folder and export JSON or CSV

Dependencies (install via pip):
  - pdfminer.six (better PDF text extraction)
  - PyPDF2 (fallback PDF extraction)
  - python-docx (DOCX parsing)

Example:
  python extract_resumes.py --input ./resumes --output output.json --format json
  python extract_resumes.py --input ./resumes/candidate.pdf --output output.csv --format csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple

# ------------- File readers -------------

def _try_import_pdfminer():
    try:
        from pdfminer.high_level import extract_text  # type: ignore
        return extract_text
    except Exception:
        return None


def _try_import_pypdf2():
    try:
        import PyPDF2  # type: ignore
        return PyPDF2
    except Exception:
        return None


def _try_import_docx():
    try:
        import docx  # type: ignore
        return docx
    except Exception:
        return None


def read_text_from_pdf(path: str) -> str:
    extract_text = _try_import_pdfminer()
    if extract_text:
        try:
            return extract_text(path) or ""
        except Exception:
            pass

    PyPDF2 = _try_import_pypdf2()
    if PyPDF2:
        try:
            text_parts: List[str] = []
            with open(path, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                for page in reader.pages:
                    try:
                        text_parts.append(page.extract_text() or "")
                    except Exception:
                        continue
            return "\n".join(text_parts)
        except Exception:
            pass

    raise RuntimeError("Unable to read PDF. Please install pdfminer.six or PyPDF2.")


def read_text_from_docx(path: str) -> str:
    docx = _try_import_docx()
    if not docx:
        raise RuntimeError("Unable to read DOCX. Please install python-docx.")
    try:
        document = docx.Document(path)
        lines: List[str] = []
        for p in document.paragraphs:
            lines.append(p.text)
        # also read tables (common in resumes)
        for table in document.tables:
            for row in table.rows:
                row_text = [cell.text for cell in row.cells]
                if any(x.strip() for x in row_text):
                    lines.append(" \u2502 ".join(row_text))
        return "\n".join(lines)
    except Exception as e:
        raise RuntimeError(f"Failed reading DOCX: {e}")


def read_text_from_txt(path: str) -> str:
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        return f.read()


SUPPORTED_EXTS = {'.pdf', '.docx', '.txt'}


def read_text(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext == '.pdf':
        return read_text_from_pdf(path)
    elif ext == '.docx':
        return read_text_from_docx(path)
    elif ext == '.txt':
        return read_text_from_txt(path)
    else:
        raise ValueError(f"Unsupported file type: {ext}")


# ------------- Parsers -------------

SECTION_MAP: Dict[str, List[str]] = {
    'summary': ['summary', 'professional summary', 'profile', 'objective'],
    'experience': ['experience', 'work experience', 'professional experience', 'employment history', 'relevant experience'],
    'projects': ['projects', 'project experience', 'selected projects', 'notable projects', 'featured projects'],
    'skills': ['skills', 'technical skills', 'skills & tools', 'tools', 'technologies', 'skills summary'],
    'education': ['education', 'academic qualifications', 'qualifications', 'academic background', 'academics'],
    'certifications': ['certifications', 'certificates', 'licenses'],
    'achievements': ['achievements', 'accomplishments', 'awards', 'honors'],
    'languages': ['languages', 'spoken languages', 'language proficiency'],
}

# Common job titles to help infer designation near the header - expanded list
COMMON_TITLES = [
    'software engineer', 'senior software engineer', 'principal software engineer', 'lead software engineer',
    'full stack developer', 'frontend developer', 'front end developer', 'backend developer', 'back end developer',
    'data scientist', 'machine learning engineer', 'ml engineer', 'data engineer', 'data analyst',
    'devops engineer', 'site reliability engineer', 'sre', 'cloud engineer', 'platform engineer',
    'product manager', 'project manager', 'program manager', 'business analyst', 'qa engineer', 'test engineer',
    'android developer', 'ios developer', 'mobile developer', 'web developer', 'ui developer', 'ui/ux designer',
    'database administrator', 'dba', 'system administrator', 'network administrator', 'it administrator',
    'software architect', 'technical architect', 'solution architect', 'enterprise architect',
    'consultant', 'technical consultant', 'business consultant', 'it consultant',
    'analyst', 'systems analyst', 'financial analyst', 'research analyst',
    'engineer', 'technical lead', 'team lead', 'tech lead', 'engineering manager',
    'director', 'vice president', 'vp', 'cto', 'ceo', 'cfo', 'head of engineering',
    'intern', 'trainee', 'associate', 'junior', 'senior', 'principal', 'staff',
    'cybersecurity analyst', 'security engineer', 'penetration tester', 'ethical hacker',
    'game developer', 'blockchain developer', 'ai engineer', 'robotics engineer',
    'sales engineer', 'technical writer', 'scrum master', 'agile coach',
    'designer', 'graphic designer', 'ux designer', 'ui designer', 'product designer'
]

# Words that commonly appear in titles/sections but not in a personal name
COMMON_NON_NAME_WORDS = set([
    'resume','curriculum','vitae','cv','objective','summary','profile','experience','skills','education','projects','contact',
    'engineer','developer','manager','scientist','analyst','consultant','architect','lead','senior','junior','principal','intern',
    'project','product','program','qa','sre','devops','cloud','platform'
])

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# permissive phone regex (captures country code, separators); returns sequences 10-15 digits
PHONE_RE = re.compile(r"(?:(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3}[\s.-]?\d{4,5})")
# for normalization we also grab long digit sequences
DIGIT_SEQ_RE = re.compile(r"[+]?\d[\d\s().-]{7,}\d")
LINKEDIN_RE = re.compile(r"(https?://)?(www\.)?linkedin\.com/[A-Za-z0-9_\-/]+", re.I)
GITHUB_RE = re.compile(r"(https?://)?(www\.)?github\.com/[A-Za-z0-9_\-/]+", re.I)
URL_RE = re.compile(r"https?://[^\s)]+", re.I)
YEARS_RE = re.compile(r"(?i)(\b\d{1,2}(?:\.\d+)?\+?\s*(?:years?|yrs?)\b.*?(?:experience|exp)?)")
YEARS_NUMBER_RE = re.compile(r"(?i)\b(\d{1,2}(?:\.\d+)?)\+?\s*(?:years?|yrs?)\b")
BULLET_RE = re.compile(r"^\s*[\-\*\u2022\u2023\u25E6\u2043\u2219]\s+")
HEADER_JUNK = {"resume", "curriculum vitae", "cv"}


@dataclass
class ResumeData:
    source_path: str
    name: Optional[str]
    designation: Optional[str]
    total_experience_years: Optional[float]
    summary: Optional[str]
    experience: List[str]
    projects: List[str]
    skills: List[str]
    education: List[str]
    certifications: List[str]
    languages: List[str]
    emails: List[str]
    phones: List[str]
    linkedin: Optional[str]
    github: Optional[str]
    websites: List[str]
    location: Optional[str]


# ------------ Helpers ------------

def normalize_text(text: str) -> str:
    # unify line breaks and spaces
    t = text.replace('\r\n', '\n').replace('\r', '\n')
    t = t.replace('\u00A0', ' ')
    # normalize bullet characters
    t = t.replace('\u2022', '•').replace('\u2023', '•').replace('\u25E6', '•').replace('\u2043', '•')
    # collapse multiple blank lines
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t


def to_lines(text: str) -> List[str]:
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split('\n')]
    # drop empty lines at extremes but keep internal empties for section breaks
    return [ln for ln in lines if ln is not None]


def detect_sections(lines: List[str]) -> Dict[str, List[str]]:
    # map canonical section key -> content lines
    sections: Dict[str, List[str]] = {k: [] for k in SECTION_MAP.keys()}

    # Build reverse lookup for headings
    heading_lookup: Dict[str, str] = {}
    for key, variants in SECTION_MAP.items():
        for v in variants:
            heading_lookup[v] = key

    current_key: Optional[str] = None

    def is_heading(line: str) -> Optional[str]:
        clean = re.sub(r"[:\-\s]+$", "", line.strip()).lower()
        if clean in heading_lookup:
            return heading_lookup[clean]
        
        # Enhanced heading detection - but avoid false positives like "Programming Languages:"
        # Check for partial matches with section keywords, but be more strict
        for key, variants in SECTION_MAP.items():
            for variant in variants:
                # For exact word boundaries to avoid "Programming Languages:" matching "languages"
                if variant == clean:
                    return key
                # Only allow partial matches for very specific cases
                elif len(variant) > 3 and variant in clean and clean.startswith(variant):
                    return key
                    
        # heuristic: ALL CAPS short words may be a heading
        if len(line) <= 40 and line.isupper():
            # map some generic caps to closest section
            for key, variants in SECTION_MAP.items():
                root = variants[0]
                if root.split()[0].upper() in line:
                    return key
        return None

    for ln in lines:
        if not ln.strip():  # Skip empty lines
            continue
        sec = is_heading(ln)
        if sec:
            current_key = sec
            continue
        if current_key:
            sections[current_key].append(ln)
        else:
            # If no section detected yet, try to categorize based on content
            lower_line = ln.lower()
            if any(skill_word in lower_line for skill_word in ['programming', 'frontend', 'backend', 'database', 'cloud', 'devops']):
                sections['skills'].append(ln)
            elif 'contact information:' in lower_line:
                # Skip the contact info header
                continue

    return sections


def extract_emails(text: str) -> List[str]:
    return sorted(set(EMAIL_RE.findall(text)))


def extract_links(text: str) -> Tuple[Optional[str], Optional[str], List[str]]:
    linkedin = None
    github = None
    websites: List[str] = []
    for m in LINKEDIN_RE.findall(text):
        # m is a tuple due to groups; rebuild by searching URL_RE around
        pass
    # Simpler: just find all URLs then classify
    urls = sorted(set(URL_RE.findall(text)))
    for u in urls:
        if 'linkedin.com/' in u and linkedin is None:
            linkedin = u
        elif 'github.com/' in u and github is None:
            github = u
        else:
            websites.append(u)
    return linkedin, github, websites


def extract_phones(text: str) -> List[str]:
    # Find digit sequences, normalize to keep digits and leading +
    raw = set(DIGIT_SEQ_RE.findall(text))
    phones: List[str] = []
    for s in raw:
        # normalize
        digits = re.sub(r"[^\d+]", "", s)
        # Ensure reasonable length 10-15 digits (allow +)
        num_digits = len(re.sub(r"\D", "", digits))
        if 10 <= num_digits <= 15:
            phones.append(digits)
    # Deduplicate preserving order
    seen = set()
    out = []
    for p in phones:
        if p not in seen:
            out.append(p)
            seen.add(p)
    return out


def extract_name(
    lines: List[str],
    emails: Optional[List[str]] = None,
    linkedin: Optional[str] = None,
    text: Optional[str] = None,
) -> Optional[str]:
    emails = emails or []

    def clean_segment(seg: str) -> str:
        seg = seg.strip().strip('|/,;').strip()
        seg = re.sub(r"\s+", " ", seg)
        return seg

    def smart_title(s: str) -> str:
        # Title-case tokens while preserving hyphens/apostrophes
        def tt(tok: str) -> str:
            if not tok:
                return tok
            parts = re.split(r"([-'])", tok)
            return "".join(p.capitalize() if i % 2 == 0 else p for i, p in enumerate(parts))
        return " ".join(tt(t) for t in re.split(r"\s+", s))

    def plausible_name(s: str) -> bool:
        if not s:
            return False
        s = s.strip()
        if len(s) < 2 or len(s) > 60:
            return False
        if '@' in s or any(ch.isdigit() for ch in s):
            return False
        # Skip lines that contain URLs or contact keywords
        if any(keyword in s.lower() for keyword in ['http', 'linkedin', 'github', 'email', 'phone', 'contact']):
            return False
        low = s.lower()
        if any(w in low for w in COMMON_NON_NAME_WORDS):
            return False
        toks = [t for t in re.split(r"\s+", s) if t]
        if not (1 <= len(toks) <= 5):
            return False
        # Prefer 2-4 tokens; allow single token if long enough (rare)
        cap = sum(1 for t in toks if t[:1].isupper() or t.isupper())
        if cap < max(1, len(toks) - 1) and not all(t.isupper() for t in toks):
            return False
        return True

    # 0) Look for the very first line that's just a name (most common case)
    if lines and lines[0].strip():
        first_line = lines[0].strip()
        if plausible_name(first_line):
            return smart_title(first_line)

    # 1) Explicit label like "Name: John Doe"
    for ln in lines[:30]:
        m = re.match(r"(?i)^(?:full\s*)?name\s*[:\-]\s*(.+)$", ln.strip())
        if m:
            cand = clean_segment(m.group(1))
            # Stop at separators if title follows
            cand = re.split(r"\s*[|/\-]\s*", cand)[0].strip()
            cand = smart_title(cand)
            if plausible_name(cand):
                return cand

    # 2) Headers like "Resume of John Doe" or "CV - John Doe"
    for ln in lines[:10]:
        m = re.match(r"(?i)^(?:resume|curriculum vitae|cv)\s*(?:of|\-|:)\s*(.+)$", ln.strip())
        if m:
            cand = clean_segment(m.group(1))
            cand = re.split(r"\s*[|/\-]\s*", cand)[0].strip()
            cand = smart_title(cand)
            if plausible_name(cand):
                return cand

    # 3) Split top header lines by separators and pick plausible side as name
    for ln in lines[:8]:
        if any(sym in ln for sym in ['|', '-', '/', '•']):
            parts = [clean_segment(p) for p in re.split(r"[|/\-\u2022]", ln) if p.strip()]
            parts = [p for p in parts if p and p.lower() not in HEADER_JUNK]
            best = [p for p in parts if plausible_name(p)]
            if best:
                # Choose the leftmost plausible part
                cand = best[0]
                return smart_title(cand)

    # 4) Heuristic: first lines that look like a person name
    candidates: List[str] = []
    for ln in [ln for ln in lines[:15] if ln]:
        if '@' in ln or URL_RE.search(ln) or DIGIT_SEQ_RE.search(ln):
            continue
        low = ln.strip().lower().strip(':')
        if low in HEADER_JUNK:
            continue
        words = [w for w in re.split(r"\s+", ln) if w]
        if 1 <= len(words) <= 5:
            cand = re.sub(r"[,/|]+$", "", ln).strip()
            if re.search(r"[A-Za-z]", cand):
                titled = sum(1 for w in words if w[:1].isupper() or w.isupper())
                if titled >= max(1, len(words)-1) or ln.isupper():
                    cand = smart_title(cand)
                    if plausible_name(cand):
                        candidates.append(cand)
    if candidates:
        return sorted(candidates, key=lambda s: (-len(s.split()), -len(s)))[0]

    # 5) LinkedIn URL fallback
    if linkedin:
        try:
            path = linkedin.split('linkedin.com/')[-1]
            path = path.strip('/')
            # handle /in/firstname-lastname or similar
            toks = path.split('/')
            seg = toks[1] if len(toks) > 1 else toks[0]
            seg = re.sub(r"[-_]+", " ", seg)
            seg = re.sub(r"\d+", "", seg).strip()
            cand = smart_title(seg)
            if plausible_name(cand):
                return cand
        except Exception:
            pass

    # 6) Email local-part fallback
    for e in emails:
        local = e.split('@')[0]
        parts = re.split(r"[._\-]+", local)
        parts = [p for p in parts if p and not any(ch.isdigit() for ch in p)]
        if 1 <= len(parts) <= 4:
            cand = smart_title(" ".join(parts))
            if plausible_name(cand):
                return cand

    return None


def extract_designation(lines: List[str]) -> Optional[str]:
    search_area = " \n ".join(lines[:25]).lower()
    
    # Look for explicit keys first
    for idx, line in enumerate(lines[:30]):
        m = re.search(r"(?i)(?:designation|title|role|position|job\s*title)\s*[:\-]\s*(.+)", line)
        if m:
            v = m.group(1).strip()
            # stop at separators
            v = re.split(r"[|/\u2502]", v)[0].strip()
            if v:
                return v
    
    # Enhanced pattern matching for designations
    designation_patterns = [
        r"(?i)^\s*([a-z\s]+(?:engineer|developer|analyst|manager|director|architect|consultant|administrator|lead|specialist))\s*$",
        r"(?i)\b((?:senior|junior|lead|principal|staff)\s+[a-z\s]+(?:engineer|developer|analyst|manager))\b",
        r"(?i)\b([a-z\s]*(?:software|data|system|network|security|cloud|mobile|web|full\s*stack)[\s-]*(?:engineer|developer|analyst|architect))\b",
    ]
    
    # Look for patterns in header area
    for idx, ln in enumerate(lines[:20]):
        if '@' in ln or any(char.isdigit() for char in ln):  # Skip contact info
            continue
        
        for pattern in designation_patterns:
            matches = re.findall(pattern, ln.lower())
            if matches:
                designation = matches[0].strip()
                # Clean and title case
                designation = ' '.join(word.capitalize() for word in designation.split())
                return designation
    
    # Look for known titles near top lines with better context
    found: List[Tuple[int, str, str]] = []  # (index, title, context)
    for idx, ln in enumerate(lines[:25]):
        low = ln.lower()
        # Skip lines with obvious non-designation content
        if any(skip in low for skip in ['email', 'phone', 'address', 'linkedin', 'github', 'resume', 'cv']):
            continue
            
        for t in COMMON_TITLES:
            if t in low:
                # Get more context around the match
                start = max(0, low.find(t) - 20)
                end = min(len(low), low.find(t) + len(t) + 20)
                context = low[start:end]
                found.append((idx, t, context))
                break
    
    if found:
        # Choose the best match based on position and context
        found.sort(key=lambda x: (x[0], len(x[2])))
        best_title = found[0][1]
        # Enhance the title with common prefixes/suffixes if found in context
        context = found[0][2]
        prefixes = ['senior', 'junior', 'lead', 'principal', 'staff', 'associate']
        suffixes = ['i', 'ii', 'iii', '1', '2', '3']
        
        enhanced_title = best_title
        for prefix in prefixes:
            if prefix in context and prefix not in best_title:
                enhanced_title = f"{prefix} {enhanced_title}"
                break
        
        return " ".join(w.capitalize() for w in enhanced_title.split())
    
    # Fallback: look for lines that might be designations based on structure
    for idx, line in enumerate(lines[:15]):
        if '@' in line or any(char.isdigit() for char in line):  # Skip contact info
            continue
        
        words = line.strip().split()
        if 2 <= len(words) <= 6:  # Reasonable length for a job title
            # Check if it looks like a title (contains professional keywords)
            professional_keywords = ['engineer', 'developer', 'manager', 'analyst', 'specialist', 'coordinator', 
                                  'administrator', 'consultant', 'architect', 'director', 'officer', 'assistant']
            if any(keyword in line.lower() for keyword in professional_keywords):
                return ' '.join(word.capitalize() for word in words)
    
    return None


def extract_years_of_experience(text: str) -> Optional[float]:
    # Try to capture numeric years; pick the maximum reasonable number in 0-50 range
    numbers: List[float] = []
    for m in YEARS_NUMBER_RE.finditer(text):
        try:
            n = float(m.group(1))
            if 0.0 < n < 50.0:
                numbers.append(n)
        except Exception:
            continue
    if numbers:
        return max(numbers)
    return None


def collect_section_list(sec_lines: List[str]) -> List[str]:
    # split bullets or comma-separated lines into items
    items: List[str] = []
    for ln in sec_lines:
        if not ln:
            continue
        if BULLET_RE.match(ln):
            ln = BULLET_RE.sub('', ln).strip()
        # split on bullets or commas for skills
        parts = re.split(r"\s*[\u2022\u2219•\-]\s+|,\s*|;\s*", ln)
        parts = [p.strip() for p in parts if p.strip()]
        if parts:
            if len(parts) == 1:
                items.append(parts[0])
            else:
                items.extend(parts)
    # dedupe preserving order
    seen = set()
    out: List[str] = []
    for it in items:
        norm = re.sub(r"\s+", " ", it).strip()
        if norm and norm.lower() not in seen:
            out.append(norm)
            seen.add(norm.lower())
    return out


def extract_skills(sec_lines: List[str]) -> List[str]:
    items = collect_section_list(sec_lines)
    # Enhanced skills extraction with better filtering
    bad = {"skills", "technical skills", "skill", "technologies", "tools", "programming"}
    
    # Additional skill detection from free text
    skill_keywords = [
        'python', 'java', 'javascript', 'typescript', 'c++', 'c#', 'sql', 'mysql', 'postgresql',
        'mongodb', 'react', 'angular', 'vue', 'node.js', 'express', 'django', 'flask', 'spring',
        'aws', 'azure', 'gcp', 'docker', 'kubernetes', 'git', 'linux', 'windows', 'html', 'css',
        'rest api', 'graphql', 'machine learning', 'data science', 'pandas', 'numpy', 'tensorflow',
        'pytorch', 'excel', 'powerbi', 'tableau', 'photoshop', 'figma', 'sketch', 'agile', 'scrum'
    ]
    
    # Look for skills in free text if no structured skills found
    if not items:
        all_text = ' '.join(sec_lines).lower()
        for keyword in skill_keywords:
            if keyword in all_text:
                items.append(keyword.title())
    
    # Clean and deduplicate
    filtered_items = []
    seen = set()
    for item in items:
        clean_item = item.strip()
        if clean_item and clean_item.lower() not in bad and clean_item.lower() not in seen:
            filtered_items.append(clean_item)
            seen.add(clean_item.lower())
    
    return filtered_items


def extract_projects(sec_lines: List[str]) -> List[str]:
    items: List[str] = []
    cur: List[str] = []
    
    def flush():
        nonlocal cur
        if cur:
            text = " ".join(cur).strip()
            text = re.sub(r"\s+", " ", text)
            # Remove table separators and duplicates
            text = re.sub(r"\s*\|\s*", " ", text)
            text = re.sub(r"\s*│\s*", " ", text)
            if text and text not in items:
                items.append(text)
            cur = []
    
    # Pattern to detect project titles (usually shorter lines that are project names)
    project_title_pattern = r"^[A-Z][A-Za-z\s&-]{5,50}$"  # Capitalized words, reasonable length
    
    for ln in sec_lines:
        if not ln.strip():
            flush()
            continue
        
        # Skip obvious duplicates and table separators
        if "│" in ln and len([item for item in items if ln.strip() in item]) > 0:
            continue
            
        # Check if this looks like a new project title
        if re.match(project_title_pattern, ln.strip()) and not ln.startswith('-'):
            flush()  # Flush previous project
            cur = [ln]
        elif BULLET_RE.match(ln):
            flush()
            ln = BULLET_RE.sub('', ln).strip()
            cur = [ln]
        else:
            if not cur:
                # This might be a project title
                cur = [ln]
            else:
                cur.append(ln)
    flush()
    
    # Remove duplicates and limit length
    unique_items = []
    seen = set()
    for item in items:
        clean_item = item[:500].strip()
        # Check for substantial duplicates
        is_duplicate = False
        for existing in seen:
            if len(set(clean_item.lower().split()) & set(existing.lower().split())) > 0.7 * min(len(clean_item.split()), len(existing.split())):
                is_duplicate = True
                break
        if not is_duplicate and clean_item:
            unique_items.append(clean_item)
            seen.add(clean_item)
    
    return unique_items[:20]


def extract_education(sec_lines: List[str]) -> List[str]:
    items: List[str] = []
    degree_keywords = r"(?i)(B\.?E\.?|B\.?Tech\.?|B\.?Sc\.?|M\.?E\.?|M\.?Tech\.?|M\.?Sc\.?|M\.?S\.?|MBA|Ph\.?D\.?|Diploma)"
    for ln in sec_lines:
        if re.search(degree_keywords, ln):
            items.append(ln)
    if not items:
        # fallback to generic list parsing
        items = collect_section_list(sec_lines)
    # dedupe
    seen = set()
    out = []
    for it in items:
        low = it.lower()
        if low not in seen:
            out.append(it)
            seen.add(low)
    return out[:10]


def extract_experience_section(sec_lines: List[str]) -> List[str]:
    # Keep the section content as bullets/entries with better deduplication and company separation
    items: List[str] = []
    cur: List[str] = []
    
    def flush():
        nonlocal cur
        if cur:
            text = re.sub(r"\s+", " ", " ".join(cur)).strip()
            # Remove table separators
            text = re.sub(r"\s*\|\s*", " ", text)
            text = re.sub(r"\s*│\s*", " ", text)
            if text and text not in items:
                items.append(text)
            cur = []
    
    # Pattern to detect company/position headers (like "Senior Software Engineer at TechCorp Inc. (2020 - Present)")
    company_pattern = r"^[A-Za-z][^\n]*(?:at|@)\s+[A-Za-z][^\n]*\(?\d{4}\s*[\-–]\s*(?:\d{4}|Present|Current)\)?\s*$"
    
    for ln in sec_lines:
        if not ln.strip():
            flush()
            continue
        
        # Skip lines that are obviously duplicates (contain table separators and match existing)
        if "│" in ln and any(ln.strip().replace("│", "").strip() in item for item in items):
            continue
            
        # Check if this is a company/position header
        if re.match(company_pattern, ln.strip()):
            flush()  # Flush previous company's info
            # Add a visual separator for the new company
            if items:  # Only add separator if there are already items
                items.append("---")  # Company separator
            cur = [ln]
        elif BULLET_RE.match(ln):
            ln = BULLET_RE.sub('', ln).strip()
            cur.append(ln)
        else:
            if not cur:
                # This might be a company header without bullets
                if any(keyword in ln.lower() for keyword in ['engineer', 'developer', 'manager', 'analyst', 'at ', '(20']):
                    if items:  # Only add separator if there are already items
                        items.append("---")  # Company separator
                    cur = [ln]
                else:
                    cur = [ln]
            else:
                cur.append(ln)
    flush()
    
    # Remove near-duplicates but preserve company separators
    unique_items = []
    for item in items:
        if item == "---":
            unique_items.append(item)
            continue
            
        is_duplicate = False
        for existing in unique_items:
            if existing == "---":
                continue
            # Check if items are substantially similar
            item_words = set(item.lower().split())
            existing_words = set(existing.lower().split())
            overlap = len(item_words & existing_words)
            min_words = min(len(item_words), len(existing_words))
            if min_words > 0 and overlap / min_words > 0.8:
                is_duplicate = True
                break
        if not is_duplicate:
            unique_items.append(item)
    
    return unique_items[:50]


def extract_summary(sec_lines: List[str]) -> Optional[str]:
    text = " ".join(sec_lines).strip()
    text = re.sub(r"\s+", " ", text)
    return text[:1000] if text else None


def infer_location(lines: List[str]) -> Optional[str]:
    # Look for a line with explicit label or a city-like line near header
    for ln in lines[:20]:
        m = re.search(r"(?i)(?:location|address)\s*[:\-]\s*(.+)", ln)
        if m:
            val = m.group(1).strip()
            return re.split(r"[|/\u2502]", val)[0].strip()
    # Maybe the line with commas and without numbers near the top
    for ln in lines[:10]:
        if '@' in ln or URL_RE.search(ln) or DIGIT_SEQ_RE.search(ln):
            continue
        if ln.count(',') >= 1 and len(ln) <= 60 and not re.search(r"\d", ln):
            return ln.strip()
    return None


def parse_resume_text(text: str, source_path: str, debug: bool = False) -> ResumeData:
    text_n = normalize_text(text)
    lines = [ln for ln in to_lines(text_n) if ln is not None]
    sections = detect_sections(lines)

    emails = extract_emails(text_n)
    phones = extract_phones(text_n)
    linkedin, github, websites = extract_links(text_n)

    name = extract_name(lines, emails=emails, linkedin=linkedin, text=text_n)
    designation = extract_designation(lines)
    years = extract_years_of_experience(text_n)
    summary = extract_summary(sections.get('summary', []))
    projects = extract_projects(sections.get('projects', []))
    skills = extract_skills(sections.get('skills', []))
    education = extract_education(sections.get('education', []))
    experience_entries = extract_experience_section(sections.get('experience', []))
    certifications = collect_section_list(sections.get('certifications', []))[:20]
    languages = collect_section_list(sections.get('languages', []))[:20]
    location = infer_location(lines)

    data = ResumeData(
        source_path=source_path,
        name=name,
        designation=designation,
        total_experience_years=years,
        summary=summary,
        experience=experience_entries,
        projects=projects,
        skills=skills,
        education=education,
        certifications=certifications,
        languages=languages,
        emails=emails,
        phones=phones,
        linkedin=linkedin,
        github=github,
        websites=websites,
        location=location,
    )
    if debug:
        # Nothing extra added to object; could print diagnostics if needed
        pass
    return data


# ------------- CLI -------------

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


def process_file(path: str, debug: bool = False) -> Optional[ResumeData]:
    try:
        text = read_text(path)
        data = parse_resume_text(text, source_path=path, debug=debug)
        return data
    except Exception as e:
        sys.stderr.write(f"Error processing {path}: {e}\n")
        return None


def write_json(output_path: str, items: List[ResumeData]):
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump([asdict(x) for x in items], f, ensure_ascii=False, indent=2)


def write_csv(output_path: str, items: List[ResumeData]):
    # Flatten list fields with semicolons
    fieldnames = [
        'source_path', 'name', 'designation', 'total_experience_years', 'summary',
        'experience', 'projects', 'skills', 'education', 'certifications', 'languages',
        'emails', 'phones', 'linkedin', 'github', 'websites', 'location'
    ]
    with open(output_path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for item in items:
            row = asdict(item)
            for key in ['experience', 'projects', 'skills', 'education', 'certifications', 'languages', 'emails', 'phones', 'websites']:
                row[key] = "; ".join(row.get(key) or [])
            writer.writerow(row)


def main():
    parser = argparse.ArgumentParser(description="Extract structured data from resumes (PDF/DOCX/TXT)")
    parser.add_argument('--input', required=True, help='Path to a single file or a folder containing resumes')
    parser.add_argument('--output', required=True, help='Path to output file (.json or .csv)')
    parser.add_argument('--format', choices=['json', 'csv'], help='Output format (defaults by output extension)')
    parser.add_argument('--debug', action='store_true', help='Enable debug mode')
    args = parser.parse_args()

    input_path = os.path.abspath(args.input)
    out_path = os.path.abspath(args.output)

    files = find_files(input_path)
    if not files:
        print("No input files found.")
        sys.exit(1)

    results: List[ResumeData] = []
    for fp in files:
        data = process_file(fp, debug=args.debug)
        if data:
            results.append(data)

    if not results:
        print("No data extracted.")
        sys.exit(2)

    fmt = args.format
    if not fmt:
        if out_path.lower().endswith('.json'):
            fmt = 'json'
        elif out_path.lower().endswith('.csv'):
            fmt = 'csv'
        else:
            raise ValueError("Specify --format json|csv or use .json/.csv extension for output file")

    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)

    if fmt == 'json':
        write_json(out_path, results)
    else:
        write_csv(out_path, results)

    print(f"Processed {len(results)} file(s). Output written to {out_path}")


if __name__ == '__main__':
    main()

