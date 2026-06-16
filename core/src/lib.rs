//! Codely core — performance-critical helpers exposed to the Python backend via PyO3.
//!
//! Kept deliberately small and dependency-light. Everything here is hot-path work
//! the agent loop does a lot of: estimating context size, mapping a repo, and
//! rendering diffs for the approval UI.

use globset::Glob;
use ignore::WalkBuilder;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use regex::Regex;
use similar::TextDiff;
use std::fs;

/// Heuristic token estimate that needs no model/tokenizer download.
///
/// Blends a char-based and a word-based estimate; close enough to cl100k/o200k
/// for budgeting context. Returns 0 for empty input.
#[pyfunction]
fn estimate_tokens(text: &str) -> usize {
    if text.is_empty() {
        return 0;
    }
    let chars = text.chars().count();
    let words = text.split_whitespace().count();
    let by_chars = (chars as f64 / 4.0).ceil() as usize;
    let by_words = (words as f64 * 1.33).ceil() as usize;
    by_chars.max(by_words).max(1)
}

/// Walk a repository, honoring .gitignore and skipping heavy build dirs.
///
/// Returns up to `max_files` repo-relative file paths, sorted. Directories that
/// are almost always noise (node_modules, target, .venv, dist, build, .git) are
/// pruned even when not gitignored.
#[pyfunction]
#[pyo3(signature = (root, max_files = 5000))]
fn walk_repo(root: &str, max_files: usize) -> PyResult<Vec<String>> {
    const SKIP_DIRS: [&str; 8] = [
        ".git",
        "node_modules",
        "target",
        ".venv",
        "venv",
        "dist",
        "build",
        ".codely",
    ];

    let mut out: Vec<String> = Vec::new();
    let walker = WalkBuilder::new(root)
        .hidden(false)
        .git_ignore(true)
        .git_global(true)
        .git_exclude(true)
        .filter_entry(|entry| {
            if entry.file_type().map_or(false, |ft| ft.is_dir()) {
                if let Some(name) = entry.file_name().to_str() {
                    return !SKIP_DIRS.contains(&name);
                }
            }
            true
        })
        .build();

    for result in walker {
        if out.len() >= max_files {
            break;
        }
        if let Ok(entry) = result {
            if entry.file_type().map_or(false, |ft| ft.is_file()) {
                if let Ok(rel) = entry.path().strip_prefix(root) {
                    out.push(rel.to_string_lossy().replace('\\', "/"));
                }
            }
        }
    }
    out.sort();
    Ok(out)
}

/// Produce a `git`-style unified diff between two strings, for the approval UI.
#[pyfunction]
#[pyo3(signature = (old, new, path, context = 3))]
fn unified_diff(old: &str, new: &str, path: &str, context: usize) -> String {
    let diff = TextDiff::from_lines(old, new);
    diff.unified_diff()
        .context_radius(context)
        .header(&format!("a/{path}"), &format!("b/{path}"))
        .to_string()
}

/// Number of lines added/removed between two strings: returns (added, removed).
#[pyfunction]
fn diff_stats(old: &str, new: &str) -> (usize, usize) {
    let diff = TextDiff::from_lines(old, new);
    let mut added = 0;
    let mut removed = 0;
    for change in diff.iter_all_changes() {
        match change.tag() {
            similar::ChangeTag::Insert => added += 1,
            similar::ChangeTag::Delete => removed += 1,
            similar::ChangeTag::Equal => {}
        }
    }
    (added, removed)
}

const SKIP_DIRS: [&str; 8] = [
    ".git", "node_modules", "target", ".venv", "venv", "dist", "build", ".codely",
];

fn pruned_walker(root: &str) -> ignore::Walk {
    WalkBuilder::new(root)
        .hidden(false)
        .git_ignore(true)
        .git_global(true)
        .git_exclude(true)
        .filter_entry(|entry| {
            if entry.file_type().map_or(false, |ft| ft.is_dir()) {
                if let Some(name) = entry.file_name().to_str() {
                    return !SKIP_DIRS.contains(&name);
                }
            }
            true
        })
        .build()
}

/// Search file contents with a regex (gitignore-aware). Returns "path:line:text".
#[pyfunction]
#[pyo3(signature = (root, pattern, max_results = 200))]
fn grep_files(root: &str, pattern: &str, max_results: usize) -> PyResult<Vec<String>> {
    let re = Regex::new(pattern).map_err(|e| PyValueError::new_err(format!("bad regex: {e}")))?;
    let mut out: Vec<String> = Vec::new();
    'outer: for result in pruned_walker(root) {
        let entry = match result {
            Ok(e) => e,
            Err(_) => continue,
        };
        if !entry.file_type().map_or(false, |ft| ft.is_file()) {
            continue;
        }
        let rel = entry
            .path()
            .strip_prefix(root)
            .map(|p| p.to_string_lossy().replace('\\', "/"))
            .unwrap_or_default();
        if let Ok(content) = fs::read_to_string(entry.path()) {
            for (i, line) in content.lines().enumerate() {
                if re.is_match(line) {
                    let trimmed: String = line.chars().take(300).collect();
                    out.push(format!("{}:{}:{}", rel, i + 1, trimmed));
                    if out.len() >= max_results {
                        break 'outer;
                    }
                }
            }
        }
    }
    Ok(out)
}

/// Find files whose repo-relative path matches a glob (e.g. "**/*.py").
#[pyfunction]
#[pyo3(signature = (root, pattern, max_results = 1000))]
fn glob_files(root: &str, pattern: &str, max_results: usize) -> PyResult<Vec<String>> {
    let matcher = Glob::new(pattern)
        .map_err(|e| PyValueError::new_err(format!("bad glob: {e}")))?
        .compile_matcher();
    let mut out: Vec<String> = Vec::new();
    for result in pruned_walker(root) {
        if out.len() >= max_results {
            break;
        }
        if let Ok(entry) = result {
            if entry.file_type().map_or(false, |ft| ft.is_file()) {
                if let Ok(rel) = entry.path().strip_prefix(root) {
                    let rel = rel.to_string_lossy().replace('\\', "/");
                    if matcher.is_match(&rel) {
                        out.push(rel);
                    }
                }
            }
        }
    }
    out.sort();
    Ok(out)
}

#[pymodule]
fn codely_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", "0.2.0")?;
    m.add_function(wrap_pyfunction!(estimate_tokens, m)?)?;
    m.add_function(wrap_pyfunction!(walk_repo, m)?)?;
    m.add_function(wrap_pyfunction!(unified_diff, m)?)?;
    m.add_function(wrap_pyfunction!(diff_stats, m)?)?;
    m.add_function(wrap_pyfunction!(grep_files, m)?)?;
    m.add_function(wrap_pyfunction!(glob_files, m)?)?;
    Ok(())
}
