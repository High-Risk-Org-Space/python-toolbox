"""Scans directories for files containing sensitive information.

This script recursively searches through all files in a selected directory to
identify potential security risks. It flags common patterns associated with
sensitive data, such as API keys, private credentials, and personal information,
helping to secure the codebase before deployment.
"""

import os
import re
from tkinter import messagebox
from utils.path_utils import normalize_path, iter_files

# Patterns for common sensitive information
PATTERNS = {
    'api_key': r'api[_-]?key[\s:=]\s*[\'"]([a-zA-Z0-9_]+)[\'"]',
    'aws_access_key': r'AKIA[0-9A-Z]{16}',
    'private_key': r'-----BEGIN ((RSA|OPENSSH) )?PRIVATE KEY-----',
    'email': r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}',
}

def scan_directory(directory, include_subfolders=True):
    findings = []
    for file_path in iter_files(normalize_path(directory), include_subfolders=include_subfolders):
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                for line_num, line in enumerate(f, 1):
                    for key, pattern in PATTERNS.items():
                        match = re.search(pattern, line)
                        if match:
                            findings.append({
                                'file': file_path,
                                'line': line_num,
                                'match': match.group(0),
                                'type': key,
                                'context': line.strip()
                            })
        except Exception:
            pass
    return findings
