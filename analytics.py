#!/usr/bin/env python3
"""
Portfolio Analytics and Scoring System

Provides comprehensive analysis of portfolio completeness, ATS optimization,
and suggestions for improvement.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Tuple, Any
from extract_resumes import ResumeData


@dataclass
class AnalyticsResult:
    overall_score: float
    completeness_score: float
    ats_score: float
    presentation_score: float
    sections_analysis: Dict[str, Dict[str, Any]]
    suggestions: List[str]
    strengths: List[str]
    industry_insights: Dict[str, Any]
    keyword_density: Dict[str, float]
    estimated_ats_compatibility: str


class PortfolioAnalyzer:
    
    def __init__(self):
        # Industry-specific keywords for better analysis
        self.industry_keywords = {
            'technology': [
                'software', 'development', 'programming', 'coding', 'algorithm', 'database',
                'api', 'framework', 'architecture', 'cloud', 'devops', 'agile', 'scrum',
                'machine learning', 'ai', 'data science', 'analytics', 'automation'
            ],
            'data_science': [
                'python', 'r', 'sql', 'statistics', 'machine learning', 'deep learning',
                'tensorflow', 'pytorch', 'pandas', 'numpy', 'visualization', 'modeling',
                'analysis', 'insights', 'predictive', 'algorithms', 'big data'
            ],
            'business': [
                'management', 'strategy', 'operations', 'analysis', 'planning', 'leadership',
                'project', 'stakeholder', 'communication', 'process', 'optimization',
                'revenue', 'growth', 'market', 'customer', 'business intelligence'
            ],
            'design': [
                'design', 'user experience', 'ux', 'ui', 'interface', 'visual', 'creative',
                'adobe', 'figma', 'prototype', 'wireframe', 'branding', 'typography',
                'color', 'layout', 'responsive', 'accessibility'
            ]
        }
        
        # ATS-friendly formatting criteria
        self.ats_criteria = {
            'clear_contact_info': 'Email and phone clearly provided',
            'standard_sections': 'Standard resume sections (Experience, Education, Skills)',
            'keyword_usage': 'Relevant industry keywords present',
            'quantified_achievements': 'Measurable results and achievements',
            'relevant_skills': 'Technical and soft skills listed',
            'professional_summary': 'Clear professional summary/objective'
        }
    
    def analyze_portfolio(self, data: ResumeData) -> AnalyticsResult:
        """Perform comprehensive analysis of portfolio data."""
        
        # Calculate individual scores
        completeness_score = self._calculate_completeness_score(data)
        ats_score = self._calculate_ats_score(data)
        presentation_score = self._calculate_presentation_score(data)
        
        # Overall score (weighted average)
        overall_score = (completeness_score * 0.4 + ats_score * 0.35 + presentation_score * 0.25)
        
        # Detailed section analysis
        sections_analysis = self._analyze_sections(data)
        
        # Generate suggestions and strengths
        suggestions = self._generate_suggestions(data, completeness_score, ats_score, presentation_score)
        strengths = self._identify_strengths(data)
        
        # Industry insights
        industry_insights = self._analyze_industry_fit(data)
        
        # Keyword analysis
        keyword_density = self._analyze_keyword_density(data)
        
        # ATS compatibility estimate
        ats_compatibility = self._estimate_ats_compatibility(ats_score)
        
        return AnalyticsResult(
            overall_score=round(overall_score, 1),
            completeness_score=round(completeness_score, 1),
            ats_score=round(ats_score, 1),
            presentation_score=round(presentation_score, 1),
            sections_analysis=sections_analysis,
            suggestions=suggestions,
            strengths=strengths,
            industry_insights=industry_insights,
            keyword_density=keyword_density,
            estimated_ats_compatibility=ats_compatibility
        )
    
    def _calculate_completeness_score(self, data: ResumeData) -> float:
        """Calculate how complete the portfolio is (0-100)."""
        score = 0
        max_score = 100
        
        # Essential information (40 points)
        if data.name: score += 10
        if data.designation: score += 10
        if data.emails: score += 10
        if data.phones: score += 10
        
        # Professional content (40 points)
        if data.summary: score += 15
        if data.experience: score += 15
        if data.skills: score += 10
        
        # Additional content (20 points)
        if data.projects: score += 8
        if data.education: score += 7
        if data.certifications: score += 3
        if data.linkedin or data.github: score += 2
        
        return min(score, max_score)
    
    def _calculate_ats_score(self, data: ResumeData) -> float:
        """Calculate ATS (Applicant Tracking System) compatibility (0-100)."""
        score = 0
        
        # Contact information clarity (20 points)
        if data.emails and '@' in data.emails[0]: score += 10
        if data.phones: score += 10
        
        # Standard sections presence (30 points)
        if data.experience: score += 10
        if data.skills: score += 10
        if data.education: score += 10
        
        # Keyword usage (25 points)
        all_text = self._get_all_text(data).lower()
        keyword_count = 0
        total_keywords = 0
        
        for industry, keywords in self.industry_keywords.items():
            for keyword in keywords:
                total_keywords += 1
                if keyword in all_text:
                    keyword_count += 1
        
        if total_keywords > 0:
            keyword_ratio = keyword_count / total_keywords
            score += min(25, keyword_ratio * 100)
        
        # Quantified achievements (15 points)
        if self._has_quantified_achievements(data):
            score += 15
        
        # Professional summary (10 points)
        if data.summary and len(data.summary) > 50:
            score += 10
        
        return min(score, 100)
    
    def _calculate_presentation_score(self, data: ResumeData) -> float:
        """Calculate how well the information is presented (0-100)."""
        score = 0
        
        # Name and title clarity (20 points)
        if data.name and len(data.name.split()) >= 2: score += 10
        if data.designation and len(data.designation) > 5: score += 10
        
        # Content quality (40 points)
        if data.summary and len(data.summary) > 100: score += 15
        if data.skills and len(data.skills) >= 5: score += 15
        if data.experience and len(data.experience) >= 3: score += 10
        
        # Professional details (25 points)
        if data.total_experience_years and data.total_experience_years > 0: score += 10
        if data.projects and len(data.projects) >= 2: score += 10
        if data.linkedin or data.github: score += 5
        
        # Additional value (15 points)
        if data.certifications: score += 8
        if data.languages and len(data.languages) > 1: score += 4
        if data.location: score += 3
        
        return min(score, 100)
    
    def _analyze_sections(self, data: ResumeData) -> Dict[str, Dict[str, Any]]:
        """Analyze each section of the portfolio."""
        sections = {}
        
        # Contact Information
        contact_score = 0
        if data.emails: contact_score += 30
        if data.phones: contact_score += 25
        if data.linkedin: contact_score += 20
        if data.github: contact_score += 15
        if data.location: contact_score += 10
        
        sections['contact'] = {
            'score': min(contact_score, 100),
            'status': 'Complete' if contact_score >= 80 else 'Needs Improvement' if contact_score >= 50 else 'Incomplete',
            'items_count': sum(1 for x in [data.emails, data.phones, data.linkedin, data.github, data.location] if x)
        }
        
        # Professional Summary
        summary_score = 0
        if data.summary:
            if len(data.summary) > 200: summary_score = 100
            elif len(data.summary) > 100: summary_score = 80
            elif len(data.summary) > 50: summary_score = 60
            else: summary_score = 30
        
        sections['summary'] = {
            'score': summary_score,
            'status': 'Excellent' if summary_score >= 80 else 'Good' if summary_score >= 60 else 'Needs Work' if summary_score > 0 else 'Missing',
            'word_count': len(data.summary.split()) if data.summary else 0
        }
        
        # Skills
        skills_score = 0
        if data.skills:
            skill_count = len(data.skills)
            if skill_count >= 15: skills_score = 100
            elif skill_count >= 10: skills_score = 80
            elif skill_count >= 5: skills_score = 60
            else: skills_score = 40
        
        sections['skills'] = {
            'score': skills_score,
            'status': 'Strong' if skills_score >= 80 else 'Moderate' if skills_score >= 60 else 'Limited' if skills_score > 0 else 'Missing',
            'count': len(data.skills) if data.skills else 0
        }
        
        # Experience
        exp_score = 0
        if data.experience:
            exp_count = len(data.experience)
            if exp_count >= 10: exp_score = 100
            elif exp_count >= 5: exp_score = 80
            elif exp_count >= 3: exp_score = 60
            else: exp_score = 40
        
        sections['experience'] = {
            'score': exp_score,
            'status': 'Comprehensive' if exp_score >= 80 else 'Adequate' if exp_score >= 60 else 'Basic' if exp_score > 0 else 'Missing',
            'entries_count': len(data.experience) if data.experience else 0
        }
        
        # Projects
        projects_score = 0
        if data.projects:
            project_count = len(data.projects)
            if project_count >= 5: projects_score = 100
            elif project_count >= 3: projects_score = 80
            elif project_count >= 1: projects_score = 60
        
        sections['projects'] = {
            'score': projects_score,
            'status': 'Excellent' if projects_score >= 80 else 'Good' if projects_score >= 60 else 'Basic' if projects_score > 0 else 'Missing',
            'count': len(data.projects) if data.projects else 0
        }
        
        return sections
    
    def _generate_suggestions(self, data: ResumeData, comp_score: float, ats_score: float, pres_score: float) -> List[str]:
        """Generate specific suggestions for improvement."""
        suggestions = []
        
        # Completeness suggestions
        if comp_score < 80:
            if not data.summary:
                suggestions.append("Add a professional summary to highlight your key strengths and career objectives")
            if not data.skills or len(data.skills) < 5:
                suggestions.append("Expand your skills section with more technical and soft skills relevant to your field")
            if not data.projects or len(data.projects) < 2:
                suggestions.append("Include 2-3 significant projects that demonstrate your capabilities")
        
        # ATS suggestions
        if ats_score < 75:
            if not data.phones:
                suggestions.append("Add a phone number for better contact accessibility")
            if not data.linkedin and not data.github:
                suggestions.append("Include LinkedIn profile or GitHub link to enhance professional presence")
            
            # Check for quantified achievements
            if not self._has_quantified_achievements(data):
                suggestions.append("Add quantified achievements (numbers, percentages, results) to your experience entries")
        
        # Presentation suggestions
        if pres_score < 70:
            if not data.designation:
                suggestions.append("Add a clear job title or professional designation")
            if not data.total_experience_years:
                suggestions.append("Specify your total years of experience")
            if data.summary and len(data.summary) < 100:
                suggestions.append("Expand your professional summary to be more comprehensive (aim for 150-200 words)")
        
        # General suggestions
        if not data.certifications:
            suggestions.append("Consider adding relevant certifications to strengthen your professional credentials")
        
        if not data.location:
            suggestions.append("Include your location (city, state) to help with local opportunities")
        
        return suggestions[:8]  # Limit to top 8 suggestions
    
    def _identify_strengths(self, data: ResumeData) -> List[str]:
        """Identify portfolio strengths."""
        strengths = []
        
        if data.total_experience_years and data.total_experience_years >= 5:
            strengths.append(f"Experienced professional with {data.total_experience_years} years in the field")
        
        if data.skills and len(data.skills) >= 10:
            strengths.append(f"Diverse skill set with {len(data.skills)} technical competencies")
        
        if data.projects and len(data.projects) >= 3:
            strengths.append(f"Strong project portfolio showcasing {len(data.projects)} significant works")
        
        if data.certifications and len(data.certifications) >= 2:
            strengths.append(f"Professionally certified with {len(data.certifications)} credentials")
        
        if data.summary and len(data.summary) > 150:
            strengths.append("Comprehensive professional summary clearly articulating value proposition")
        
        if data.linkedin and data.github:
            strengths.append("Strong online professional presence with both LinkedIn and GitHub profiles")
        
        if data.education and any('degree' in edu.lower() or 'bachelor' in edu.lower() or 'master' in edu.lower() for edu in data.education):
            strengths.append("Strong educational foundation with relevant degree credentials")
        
        return strengths[:6]  # Limit to top 6 strengths
    
    def _analyze_industry_fit(self, data: ResumeData) -> Dict[str, Any]:
        """Analyze which industry the profile best fits."""
        all_text = self._get_all_text(data).lower()
        
        industry_scores = {}
        for industry, keywords in self.industry_keywords.items():
            score = 0
            matched_keywords = []
            for keyword in keywords:
                if keyword in all_text:
                    score += 1
                    matched_keywords.append(keyword)
            
            industry_scores[industry] = {
                'score': score,
                'percentage': round((score / len(keywords)) * 100, 1),
                'matched_keywords': matched_keywords
            }
        
        # Find best fit
        best_industry = max(industry_scores.keys(), key=lambda k: industry_scores[k]['score'])
        
        return {
            'best_fit': best_industry,
            'confidence': industry_scores[best_industry]['percentage'],
            'all_scores': industry_scores
        }
    
    def _analyze_keyword_density(self, data: ResumeData) -> Dict[str, float]:
        """Analyze density of important keywords."""
        all_text = self._get_all_text(data).lower()
        word_count = len(all_text.split())
        
        important_keywords = [
            'experience', 'project', 'development', 'management', 'analysis',
            'design', 'implementation', 'leadership', 'collaboration', 'innovation'
        ]
        
        density = {}
        for keyword in important_keywords:
            count = all_text.count(keyword)
            density[keyword] = round((count / word_count) * 100, 2) if word_count > 0 else 0
        
        return density
    
    def _estimate_ats_compatibility(self, ats_score: float) -> str:
        """Estimate ATS compatibility level."""
        if ats_score >= 85:
            return "Excellent - Highly ATS-friendly"
        elif ats_score >= 70:
            return "Good - Generally ATS-compatible"
        elif ats_score >= 55:
            return "Fair - Some ATS optimization needed"
        else:
            return "Poor - Significant ATS improvements required"
    
    def _get_all_text(self, data: ResumeData) -> str:
        """Get all text content from the resume data."""
        parts = []
        
        if data.name: parts.append(data.name)
        if data.designation: parts.append(data.designation)
        if data.summary: parts.append(data.summary)
        if data.experience: parts.extend(data.experience)
        if data.projects: parts.extend(data.projects)
        if data.skills: parts.extend(data.skills)
        if data.education: parts.extend(data.education)
        if data.certifications: parts.extend(data.certifications)
        
        return ' '.join(parts)
    
    def _has_quantified_achievements(self, data: ResumeData) -> bool:
        """Check if the resume contains quantified achievements."""
        all_text = self._get_all_text(data)
        
        # Look for numbers, percentages, and quantified terms
        patterns = [
            r'\d+%',  # percentages
            r'\$\d+',  # money amounts
            r'\d+\+?\s*(years?|months?|weeks?)',  # time periods
            r'\d+\+?\s*(million|thousand|k|m)',  # large numbers
            r'increased?\s+.*?\s+\d+',  # increased by X
            r'reduced?\s+.*?\s+\d+',  # reduced by X
            r'improved?\s+.*?\s+\d+',  # improved by X
            r'\d+\+?\s*(users?|customers?|clients?|projects?|teams?)',  # quantities
        ]
        
        for pattern in patterns:
            if re.search(pattern, all_text, re.IGNORECASE):
                return True
        
        return False


def generate_analytics_json(data: ResumeData) -> str:
    """Generate analytics JSON for a portfolio."""
    analyzer = PortfolioAnalyzer()
    result = analyzer.analyze_portfolio(data)
    return json.dumps(asdict(result), ensure_ascii=False, indent=2)


def save_analytics(data: ResumeData, output_path: str) -> AnalyticsResult:
    """Save analytics to a JSON file and return the result."""
    analyzer = PortfolioAnalyzer()
    result = analyzer.analyze_portfolio(data)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(asdict(result), f, ensure_ascii=False, indent=2)
    
    return result


if __name__ == '__main__':
    # Example usage
    import sys
    if len(sys.argv) > 1:
        from extract_resumes import process_file
        
        file_path = sys.argv[1]
        data = process_file(file_path)
        if data:
            result = generate_analytics_json(data)
            print(result)
        else:
            print("Failed to process file")
    else:
        print("Usage: python analytics.py <resume_file>")