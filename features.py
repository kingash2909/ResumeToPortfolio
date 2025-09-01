#!/usr/bin/env python3
"""
Free and easy-to-implement features for the resume portfolio project
"""
import re
import math
from typing import Dict, List, Tuple, Optional

# -------------------- Portfolio Completeness Score --------------------

def calculate_completeness_score(data) -> Tuple[int, List[str]]:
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


# -------------------- Content Enhancement --------------------

def enhance_bullet_points(text: str) -> str:
    """Enhance bullet points with action verbs and better formatting"""
    action_verbs = [
        'Achieved', 'Developed', 'Implemented', 'Led', 'Managed', 'Created',
        'Designed', 'Optimized', 'Improved', 'Built', 'Delivered', 'Launched',
        'Collaborated', 'Streamlined', 'Automated', 'Reduced', 'Increased'
    ]
    
    # Simple enhancement: ensure bullets start with action verbs
    lines = text.split('\n')
    enhanced_lines = []
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        # Remove existing bullet points
        line = re.sub(r'^[\-\*\•]\s*', '', line)
        
        # Check if starts with action verb
        starts_with_action = any(line.startswith(verb) for verb in action_verbs)
        
        if not starts_with_action and line:
            # Try to add an appropriate action verb
            if 'develop' in line.lower() or 'build' in line.lower():
                line = f"Developed {line.lower()}"
            elif 'manage' in line.lower() or 'lead' in line.lower():
                line = f"Led {line.lower()}"
            elif 'create' in line.lower():
                line = f"Created {line.lower()}"
            else:
                line = f"Implemented {line.lower()}"
        
        enhanced_lines.append(line)
    
    return '\n'.join(enhanced_lines)


def suggest_quantifications(text: str) -> List[str]:
    """Suggest where to add quantifiable metrics"""
    suggestions = []
    
    vague_terms = [
        'improved', 'increased', 'reduced', 'enhanced', 'optimized',
        'many', 'several', 'various', 'multiple', 'large', 'significant'
    ]
    
    lines = text.split('\n')
    for i, line in enumerate(lines, 1):
        for term in vague_terms:
            if term in line.lower():
                suggestions.append(f"Line {i}: Consider adding specific numbers/percentages to '{term}'")
                break
    
    return suggestions


# -------------------- Skill Analysis --------------------

def categorize_skills(skills: List[str]) -> Dict[str, List[str]]:
    """Categorize skills into different domains"""
    categories = {
        'Programming Languages': [],
        'Frameworks & Libraries': [],
        'Databases': [],
        'Cloud & DevOps': [],
        'Tools & Software': [],
        'Soft Skills': [],
        'Other': []
    }
    
    # Skill mappings
    programming = ['python', 'javascript', 'java', 'c++', 'c#', 'php', 'ruby', 'go', 'rust', 'swift', 'kotlin', 'typescript', 'scala', 'r', 'matlab']
    frameworks = ['react', 'angular', 'vue', 'django', 'flask', 'spring', 'express', 'laravel', 'rails', 'bootstrap', 'tailwind', 'jquery']
    databases = ['mysql', 'postgresql', 'mongodb', 'redis', 'sqlite', 'oracle', 'cassandra', 'elasticsearch']
    cloud_devops = ['aws', 'azure', 'gcp', 'docker', 'kubernetes', 'jenkins', 'git', 'github', 'gitlab', 'terraform', 'ansible']
    tools = ['photoshop', 'illustrator', 'figma', 'sketch', 'jira', 'confluence', 'slack', 'trello', 'notion']
    soft_skills = ['leadership', 'communication', 'teamwork', 'problem solving', 'project management', 'agile', 'scrum']
    
    for skill in skills:
        skill_lower = skill.lower()
        categorized = False
        
        for prog in programming:
            if prog in skill_lower:
                categories['Programming Languages'].append(skill)
                categorized = True
                break
        
        if not categorized:
            for fw in frameworks:
                if fw in skill_lower:
                    categories['Frameworks & Libraries'].append(skill)
                    categorized = True
                    break
        
        if not categorized:
            for db in databases:
                if db in skill_lower:
                    categories['Databases'].append(skill)
                    categorized = True
                    break
        
        if not categorized:
            for cloud in cloud_devops:
                if cloud in skill_lower:
                    categories['Cloud & DevOps'].append(skill)
                    categorized = True
                    break
        
        if not categorized:
            for tool in tools:
                if tool in skill_lower:
                    categories['Tools & Software'].append(skill)
                    categorized = True
                    break
        
        if not categorized:
            for soft in soft_skills:
                if soft in skill_lower:
                    categories['Soft Skills'].append(skill)
                    categorized = True
                    break
        
        if not categorized:
            categories['Other'].append(skill)
    
    # Remove empty categories
    return {k: v for k, v in categories.items() if v}


# -------------------- ATS Optimization --------------------

def analyze_ats_readiness(data) -> Dict[str, any]:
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


# -------------------- Social Media Preview --------------------

def generate_social_preview_data(data) -> Dict[str, str]:
    """Generate data for social media preview cards"""
    name = data.name or "Professional Portfolio"
    title = data.designation or "Professional"
    
    # Create a brief description
    description_parts = []
    if data.designation:
        description_parts.append(data.designation)
    if data.total_experience_years:
        years = int(data.total_experience_years)
        description_parts.append(f"{years}+ years experience")
    if data.skills:
        top_skills = data.skills[:3]
        description_parts.append(f"Skills: {', '.join(top_skills)}")
    
    description = " | ".join(description_parts) if description_parts else "Professional Portfolio"
    
    return {
        'title': f"{name} - {title}",
        'description': description[:160],  # Meta description limit
        'keywords': ', '.join((data.skills or [])[:10]),  # Top 10 skills as keywords
        'author': name,
        'og_title': name,
        'og_description': description[:300],
        'twitter_title': f"{name} - Portfolio",
        'twitter_description': description[:200]
    }


# -------------------- Content Suggestions --------------------

def generate_content_suggestions(data) -> List[str]:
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
        
        # Check for skill categories
        categories = categorize_skills(data.skills)
        if len(categories) < 3:
            suggestions.append("🎯 Diversify your skills across different categories (technical, tools, soft skills)")
    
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


# -------------------- Industry Detection --------------------

def detect_industry(data) -> str:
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


# -------------------- Export Functions --------------------

def export_to_json_resume(data) -> Dict:
    """Export to JSON Resume format (jsonresume.org)"""
    json_resume = {
        "basics": {
            "name": data.name or "",
            "label": data.designation or "",
            "email": data.emails[0] if data.emails else "",
            "phone": data.phones[0] if data.phones else "",
            "summary": data.summary or "",
            "location": {
                "address": data.location or ""
            },
            "profiles": []
        },
        "work": [],
        "education": [],
        "skills": [],
        "projects": []
    }
    
    # Add profiles
    if data.linkedin:
        json_resume["basics"]["profiles"].append({
            "network": "LinkedIn",
            "url": data.linkedin
        })
    
    if data.github:
        json_resume["basics"]["profiles"].append({
            "network": "GitHub",
            "url": data.github
        })
    
    # Add skills
    if data.skills:
        categories = categorize_skills(data.skills)
        for category, skills in categories.items():
            json_resume["skills"].append({
                "name": category,
                "keywords": skills
            })
    
    # Add projects
    for i, project in enumerate(data.projects or []):
        json_resume["projects"].append({
            "name": f"Project {i+1}",
            "description": project,
            "highlights": [project]
        })
    
    return json_resume