"""
daedalus/assembler.py

Parses the final combined markdown output, extracts code blocks into real files,
deduplicates file paths (keeping the last occurrence), and packages them into a ZIP archive.
"""
import os
import re
import zipfile
from rich.console import Console
from daedalus.state import RunState

console = Console()


def parse_and_zip(run_id: str, state: RunState, output_base: str = "outputs/builds") -> str:
    """
    Parses the combined result from the RunState, extracts files, writes them
    to a build directory, and creates a ZIP archive.
    Returns the path to the ZIP file.
    """
    console.print("\n[bold magenta]📦 Assembling final deliverable...[/]")
    combined = state.get("combined_result", "")
    if not combined:
        print("[yellow]No combined result to assemble.[/]")
        return ""

    build_dir = os.path.join(output_base, run_id)
    os.makedirs(build_dir, exist_ok=True)

    # We will use a more resilient approach: split by ```
    blocks = combined.split("```")

    extracted_files = {}  # path -> content (dict ensures deduplication, last writer wins)

    for i in range(1, len(blocks), 2):
        block = blocks[i].strip()
        lines = block.split("\n")
        if not lines:
            continue

        # First line is usually the language tag e.g., 'python'
        lang_line = lines[0].strip()
        content_lines = lines[1:]

        filename = None
        # We'll build the actual content lines, skipping the line that contains the file directive
        actual_content_lines = []

        # Check if filename is in the first few lines of the code block
        for idx_line, line in enumerate(content_lines[:5]):
            line_str = line.strip()
            # Check for various comment styles that may contain a file directive
            if line_str.startswith("# file:") or line_str.startswith("// file:") or line_str.startswith("/* file:"):
                # Extract the filename part after the colon
                parts = line_str.split(":", 1)
                if len(parts) == 2:
                    filename = parts[1].strip()
                    # Remove possible trailing */ from /* ... */ comments
                    if filename.endswith("*/"):
                        filename = filename[:-2].strip()
                    # Do not add this line to actual_content
                    continue
            # If we haven't found a filename yet, or even if we have, we add the line to content?
            # We'll add all lines that are not the file directive line (but we only skip the first occurrence)
            actual_content_lines.append(line)

        # If we didn't find a filename in the first few lines, check the line before the block
        if not filename:
            # Maybe the file directive was immediately BEFORE the triple backticks?
            # Let's check the text block before this code block.
            prev_block = blocks[i - 1].strip().split("\n")
            if prev_block:
                last_line = prev_block[-1].strip()
                if last_line.startswith("# file:") or last_line.startswith("// file:") or last_line.startswith("/* file:"):
                    parts = last_line.split(":", 1)
                    if len(parts) == 2:
                        filename = parts[1].strip()
                        if filename.endswith("*/"):
                            filename = filename[:-2].strip()
                        # In this case, we don't have a line to remove from content_lines, so we keep all
                        actual_content_lines = content_lines  # no line to skip

        # If we still haven't found a filename, we'll treat the whole block as content and use a default name later
        if not filename:
            # No filename found, we'll use a placeholder and keep all content lines
            actual_content_lines = content_lines

        if filename:
            # Clean up filename paths
            filename = filename.lstrip("/\\")
            # Join the actual content lines (excluding the file directive line)
            extracted_files[filename] = "\n".join(actual_content_lines)
        else:
            # Should not happen because we have a fallback in the assembler, but just in case
            extracted_files[filename or "UNKNOWN.txt"] = "\n".join(actual_content_lines)

    if not extracted_files:
        console.print("[yellow]No file definitions found in the markdown output. Packaging raw output.[/]")
        extracted_files["FINAL.md"] = combined

    # Write files to disk
    console.print(f"  [cyan]Writing {len(extracted_files)} files to {build_dir}...[/]")
    for relative_path, content in extracted_files.items():
        # Prevent path traversal attacks
        safe_path = os.path.normpath(relative_path)
        if safe_path.startswith("..") or os.path.isabs(safe_path):
            console.print(f"  [yellow]Skipping unsafe path: {relative_path}[/]")
            continue

        full_path = os.path.join(build_dir, safe_path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)

    # Zip it up
    zip_path = f"{build_dir}.zip"
    console.print(f"  [cyan]Zipping to {zip_path}...[/]")
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, _, files in os.walk(build_dir):
            for file in files:
                file_path = os.path.join(root, file)
                arcname = os.path.relpath(file_path, build_dir)
                zipf.write(file_path, arcname)

    console.print(f"[bold green]✅ Assembly complete: {zip_path}[/]")
    return zip_path