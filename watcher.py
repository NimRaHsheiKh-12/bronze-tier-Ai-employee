import os
import time
import uuid
from datetime import datetime
from pathlib import Path
from skills import process_inbox, update_dashboard


VAULT_PATH = "."  # Adjust this path to your vault location
INBOX_DIR = os.path.join(VAULT_PATH, "Inbox")
CAPTURE_DIR = os.path.join(VAULT_PATH, "Capture")  # Alternative folder name
WATCH_DIRS = [INBOX_DIR, CAPTURE_DIR]

def ensure_directories():
    """Create necessary directories if they don't exist"""
    for dir_path in WATCH_DIRS:
        os.makedirs(dir_path, exist_ok=True)
        print(f"[INFO] Directory ensured: {dir_path}")

def generate_unique_id():
    """Generate a unique ID for each file"""
    return str(uuid.uuid4())

def add_markdown_header(file_path):
    """Add metadata header to the markdown file"""
    with open(file_path, 'r+', encoding='utf-8') as f:
        content = f.read()
        f.seek(0, 0)
        header = f"""---
id: {generate_unique_id()}
created: {datetime.now().isoformat()}
status: Inbox
priority: Medium
---
"""
        f.write(header + content)
        f.truncate()

def move_to_inbox(file_path):
    """Move file to the Inbox folder and add header"""
    filename = os.path.basename(file_path)
    destination = os.path.join(INBOX_DIR, filename)

    # Handle duplicate filenames
    counter = 1
    original_destination = destination
    while os.path.exists(destination):
        name, ext = os.path.splitext(original_destination)
        destination = f"{name}_{counter}{ext}"
        counter += 1

    os.rename(file_path, destination)
    add_markdown_header(destination)
    print(f"[LOG] File moved to Inbox: {destination}")

def is_valid_file(filepath):
    """Check if file is a valid .md or .txt file"""
    return filepath.lower().endswith(('.md', '.txt'))

def monitor_folders():
    """Monitor Capture and Inbox folders for new files"""
    print("[INFO] Starting file system watcher...")
    print(f"[INFO] Monitoring folders: {WATCH_DIRS}")

    # Track initial files to avoid processing existing ones
    initial_files = {}
    for watch_dir in WATCH_DIRS:
        if os.path.exists(watch_dir):
            initial_files[watch_dir] = set(os.listdir(watch_dir))
        else:
            initial_files[watch_dir] = set()

    try:
        while True:
            for watch_dir in WATCH_DIRS:
                if not os.path.exists(watch_dir):
                    continue

                current_files = set(os.listdir(watch_dir))
                new_files = current_files - initial_files[watch_dir]

                for filename in new_files:
                    filepath = os.path.join(watch_dir, filename)

                    # Skip directories
                    if os.path.isdir(filepath):
                        continue

                    # Process new files
                    if is_valid_file(filename):
                        if watch_dir == CAPTURE_DIR:
                            # Move from Capture to Inbox
                            move_to_inbox(filepath)
                        elif watch_dir == INBOX_DIR:
                            # Files directly added to Inbox still get header
                            add_markdown_header(filepath)
                            print(f"[LOG] Header added to file in Inbox: {filepath}")

                            process_inbox()
                            update_dashboard()

                        else:
                            # For any other watched directory, move to Inbox
                            move_to_inbox(filepath)
                    else:
                        print(f"[SKIPPED] Invalid file type: {filepath}")

                # Update the initial files list
                initial_files[watch_dir] = current_files

            time.sleep(1)  # Check every second

    except KeyboardInterrupt:
        print("\n[INFO] File watcher stopped by user")
    except Exception as e:
        print(f"[ERROR] An error occurred: {str(e)}")

if __name__ == "__main__":
    ensure_directories()
    monitor_folders()
